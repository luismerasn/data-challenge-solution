"""
Motor de procesamiento de eventos en tiempo real (Hito 3):
- Sincroniza estado temporal desde la API origen (/v1/clock, /v1/stores/snapshot, /v1/fx-rates)
  y desde el topic catalog.products.
- Consume tickets de pos-a.tickets, enriquece cada linea y publica en sales.enriched
  con clave TICKET_ID-LINE_NO y confirmacion transaccional por lote.
"""
from __future__ import annotations

import json
import signal
import sys
import threading
import time
from typing import Optional

from confluent_kafka import OFFSET_BEGINNING, Consumer, Producer, TopicPartition
from confluent_kafka.admin import AdminClient, NewTopic

from src.config import config
from src.stream.enricher import TicketEnricher
from src.stream.state import ReferenceState

CATALOG_TOPIC = "catalog.products"
TICKETS_TOPIC = "pos-a.tickets"
ENRICHED_TOPIC = "sales.enriched"
CONSUMER_GROUP = "de-stream-sales-enricher-v1"


def _wait_for_kafka_and_ensure_topics(bootstrap: str, timeout_s: float = 120.0) -> dict:
    """Espera a que Kafka y los topics origen esten disponibles y asegura que exista sales.enriched."""
    deadline = time.monotonic() + timeout_s
    last_err: Optional[Exception] = None

    while time.monotonic() < deadline:
        try:
            admin = AdminClient({"bootstrap.servers": bootstrap})
            md = admin.list_topics(timeout=5.0)
            topics = md.topics

            if ENRICHED_TOPIC not in topics:
                new_topic = NewTopic(
                    ENRICHED_TOPIC,
                    num_partitions=3,
                    replication_factor=1,
                    config={"retention.ms": "-1", "cleanup.policy": "delete"},
                )
                futures = admin.create_topics([new_topic])
                for fut in futures.values():
                    try:
                        fut.result(timeout=10.0)
                    except Exception as exc:
                        if "TOPIC_ALREADY_EXISTS" not in str(exc):
                            raise
                md = admin.list_topics(timeout=5.0)
                topics = md.topics

            if CATALOG_TOPIC in topics and TICKETS_TOPIC in topics:
                return topics
        except Exception as exc:
            last_err = exc
        time.sleep(1.5)

    raise RuntimeError(f"Kafka o topics origen no disponibles en {bootstrap}: {last_err}")


def _wait_for_http_bootstrap(state: ReferenceState, timeout_s: float = 120.0) -> None:
    """Espera a que la API del sistema origen responda y realiza la carga inicial de tiendas y FX."""
    deadline = time.monotonic() + timeout_s
    last_err: Optional[Exception] = None

    while time.monotonic() < deadline:
        try:
            state.sync_http(force=True)
            if state.last_synced_as_of is not None:
                return
        except Exception as exc:
            last_err = exc
        time.sleep(1.5)

    raise RuntimeError(f"API origen no disponible en {state.base_url}: {last_err}")


def _get_topic_high_watermarks(consumer: Consumer, topic: str, partitions: list[int]) -> dict[int, int]:
    watermarks: dict[int, int] = {}
    for p in partitions:
        _low, high = consumer.get_watermark_offsets(TopicPartition(topic, p), timeout=10.0)
        watermarks[p] = high
    return watermarks


def drain_catalog_to_high_watermark(cat_consumer: Consumer, partitions: list[int], state: ReferenceState) -> int:
    """Consume catalog.products hasta alcanzar los high-watermarks actuales de todas sus particiones."""
    targets = _get_topic_high_watermarks(cat_consumer, CATALOG_TOPIC, partitions)
    if all(h <= 0 for h in targets.values()):
        return 0

    applied = 0
    empty_polls = 0
    while empty_polls < 6:
        positions = {tp.partition: tp.offset for tp in cat_consumer.position([TopicPartition(CATALOG_TOPIC, p) for p in partitions])}
        done = all(positions.get(p, -1) >= targets[p] for p in partitions if targets[p] > 0)
        if done:
            break

        msgs = cat_consumer.consume(num_messages=5000, timeout=0.5)
        if not msgs:
            empty_polls += 1
            positions = {tp.partition: tp.offset for tp in cat_consumer.position([TopicPartition(CATALOG_TOPIC, p) for p in partitions])}
            if all(positions.get(p, -1) >= targets[p] for p in partitions if targets[p] > 0):
                break
            continue

        empty_polls = 0
        for m in msgs:
            if m.error():
                continue
            val = m.value()
            if val:
                state.apply_catalog_event(val)
                applied += 1

    state.flush_catalog_index()
    return applied


def drain_catalog_nonblocking(cat_consumer: Consumer, state: ReferenceState) -> int:
    """Drena rapidamente cualquier evento nuevo disponible en catalog.products sin bloquear el bucle."""
    applied = 0
    while True:
        msgs = cat_consumer.consume(num_messages=2000, timeout=0.01)
        if not msgs:
            break
        for m in msgs:
            if m.error():
                continue
            val = m.value()
            if val:
                state.apply_catalog_event(val)
                applied += 1
    if applied > 0:
        state.flush_catalog_index()
    return applied


def run_stream() -> None:
    bootstrap = config.KAFKA_BOOTSTRAP_SERVERS
    print(f"Iniciando motor de streaming conectado a Kafka ({bootstrap}) y API ({config.SOURCE_BASE_URL})...")

    running = True

    def _handle_stop(_signum, _frame):
        nonlocal running
        print("Senal de parada recibida. Cerrando motor de streaming...")
        running = False

    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGINT, _handle_stop)
        if hasattr(signal, "SIGTERM"):
            signal.signal(signal.SIGTERM, _handle_stop)

    topics_md = _wait_for_kafka_and_ensure_topics(bootstrap)
    cat_partitions = sorted(topics_md[CATALOG_TOPIC].partitions.keys())
    enriched_partitions = sorted(topics_md[ENRICHED_TOPIC].partitions.keys())

    state = ReferenceState()
    _wait_for_http_bootstrap(state)
    print(f"Estado HTTP sincronizado hasta as_of={state.last_synced_as_of}.")

    # Consumidor dedicado de catalogo: siempre reconstruye historial completo desde OFFSET_BEGINNING
    cat_consumer = Consumer(
        {
            "bootstrap.servers": bootstrap,
            "group.id": f"{CONSUMER_GROUP}-catalog-{int(time.time() * 1000)}",
            "enable.auto.commit": False,
            "auto.offset.reset": "earliest",
        }
    )
    cat_consumer.assign([TopicPartition(CATALOG_TOPIC, p, OFFSET_BEGINNING) for p in cat_partitions])

    # Comprobar si sales.enriched esta vacio (p. ej. entorno limpio o topic recreado)
    enriched_watermarks = _get_topic_high_watermarks(cat_consumer, ENRICHED_TOPIC, enriched_partitions)
    reset_tickets_to_beginning = sum(enriched_watermarks.values()) == 0

    cat_count = drain_catalog_to_high_watermark(cat_consumer, cat_partitions, state)
    print(f"Catalogo inicial cargado en memoria ({cat_count} eventos procesados).")

    ticket_consumer = Consumer(
        {
            "bootstrap.servers": bootstrap,
            "group.id": CONSUMER_GROUP,
            "enable.auto.commit": False,
            "auto.offset.reset": "earliest",
        }
    )

    did_initial_reset = False

    def _on_assign(consumer: Consumer, partitions: list[TopicPartition]) -> None:
        nonlocal did_initial_reset
        if reset_tickets_to_beginning and not did_initial_reset:
            for tp in partitions:
                tp.offset = OFFSET_BEGINNING
            consumer.assign(partitions)
            did_initial_reset = True

    ticket_consumer.subscribe([TICKETS_TOPIC], on_assign=_on_assign)

    producer = Producer(
        {
            "bootstrap.servers": bootstrap,
            "enable.idempotence": True,
            "linger.ms": 10,
            "compression.type": "lz4",
        }
    )

    enricher = TicketEnricher(state)
    last_stats_log = time.monotonic()
    last_logged_emitted = 0

    print(f"Escuchando {TICKETS_TOPIC} y publicando en {ENRICHED_TOPIC}...")
    try:
        while running:
            # 1. Drenar actualizaciones recientes de catalogo y comprobar avance de reloj periodico
            drain_catalog_nonblocking(cat_consumer, state)
            if state.maybe_refresh_clock(min_interval_s=2.0):
                print(f"Reloj del origen actualizado a as_of={state.last_synced_as_of}. Sincronizando catalogo...")
                drain_catalog_to_high_watermark(cat_consumer, cat_partitions, state)

            # 2. Leer lote de tickets
            msgs = ticket_consumer.consume(num_messages=1000, timeout=0.25)
            if not msgs:
                producer.poll(0)
                continue

            # Si el reloj avanzo justo antes de recibir estos tickets, asegurar sincronia de HTTP y catalogo
            if state.maybe_refresh_clock(min_interval_s=0.2):
                print(f"Reloj del origen actualizado a as_of={state.last_synced_as_of}. Sincronizando catalogo...")
                drain_catalog_to_high_watermark(cat_consumer, cat_partitions, state)
            else:
                drain_catalog_nonblocking(cat_consumer, state)

            delivery_errors: list = []

            def _on_delivery(err, _msg):
                if err is not None:
                    delivery_errors.append(err)

            for msg in msgs:
                if msg.error():
                    continue
                raw_val = msg.value()
                if not raw_val:
                    continue

                enriched_lines = enricher.process_raw_ticket(raw_val)
                for key_str, payload in enriched_lines:
                    key_bytes = key_str.encode("utf-8")
                    val_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")
                    while True:
                        try:
                            producer.produce(
                                ENRICHED_TOPIC,
                                key=key_bytes,
                                value=val_bytes,
                                on_delivery=_on_delivery,
                            )
                            break
                        except BufferError:
                            producer.poll(0.2)
                producer.poll(0)

            remaining = producer.flush(30.0)
            if remaining > 0 or delivery_errors:
                raise RuntimeError(
                    f"Fallo confirmando mensajes en {ENRICHED_TOPIC}: pendientes={remaining}, errores={delivery_errors[:1]}"
                )

            ticket_consumer.commit(asynchronous=False)

            now = time.monotonic()
            if enricher.lines_emitted > last_logged_emitted and (now - last_stats_log >= 5.0 or last_logged_emitted == 0):
                print(
                    f"Progreso streaming: tickets={enricher.tickets_processed}, "
                    f"lineas_publicadas={enricher.lines_emitted}, "
                    f"duplicados_omitidos={enricher.duplicates_or_stale_skipped}, "
                    f"heartbeats={enricher.heartbeats_skipped}, "
                    f"corruptos={enricher.malformed_skipped}"
                )
                last_logged_emitted = enricher.lines_emitted
                last_stats_log = now
    finally:
        try:
            producer.flush(10.0)
        except Exception:
            pass
        try:
            ticket_consumer.close()
        except Exception:
            pass
        try:
            cat_consumer.close()
        except Exception:
            pass
        print("Motor de streaming detenido correctamente.")


if __name__ == "__main__":
    try:
        run_stream()
    except KeyboardInterrupt:
        sys.exit(0)
