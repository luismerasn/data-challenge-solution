"""
Extraccion batch rapida de Kafka (pos-a.tickets y catalog.products) hacia Bronze:
- Usa consumo por lotes (consume) en lugar de mensaje a mensaje.
- Mantiene offsets confirmados en un consumer group dedicado de batch, reiniciando
  automaticamente a OFFSET_BEGINNING si las tablas Bronze en Snowflake estan vacias.
"""
from __future__ import annotations

import json
from confluent_kafka import OFFSET_BEGINNING, Consumer, TopicPartition

from src.config import config
from src.snowflake_client import get_connection

BATCH_CONSUMER_GROUP = "de-batch-snowflake-ingest-v1"
TOPICS = ["pos-a.tickets", "catalog.products"]


def extract_kafka_for_date(target_date: str, batch_id: str) -> None:
    """Consume los eventos pendientes de pos-a.tickets y catalog.products hacia la capa Bronze."""
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("SELECT COUNT(*) FROM BRONZE.KAFKA_POS_A_TICKETS")
        existing_tickets = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM BRONZE.KAFKA_CATALOG_PRODUCTS")
        existing_catalog = cursor.fetchone()[0]
        force_from_beginning = existing_tickets == 0 or existing_catalog == 0

        conf = {
            "bootstrap.servers": config.KAFKA_BOOTSTRAP_SERVERS,
            "group.id": BATCH_CONSUMER_GROUP,
            "auto.offset.reset": "earliest",
            "enable.auto.commit": False,
        }

        try:
            consumer = Consumer(conf)
        except Exception as exc:
            print(f"No se pudo conectar a Kafka en {config.KAFKA_BOOTSTRAP_SERVERS}: {exc}")
            return

        try:
            md = consumer.list_topics(timeout=10.0)
            available_topics = [t for t in TOPICS if t in md.topics]
            if not available_topics:
                return

            did_reset = False

            def _on_assign(c: Consumer, partitions: list[TopicPartition]) -> None:
                nonlocal did_reset
                if force_from_beginning and not did_reset:
                    for tp in partitions:
                        tp.offset = OFFSET_BEGINNING
                    c.assign(partitions)
                    did_reset = True

            consumer.subscribe(available_topics, on_assign=_on_assign)

            pos_a_records: list[tuple[str, str, str]] = []
            catalog_records: list[tuple[str, str, str]] = []

            print(f"Leyendo eventos pendientes de Kafka ({available_topics}) hasta {target_date}...")
            empty_batches = 0
            while empty_batches < 3:
                msgs = consumer.consume(num_messages=5000, timeout=1.0)
                if not msgs:
                    empty_batches += 1
                    continue

                empty_batches = 0
                for msg in msgs:
                    if msg.error():
                        continue
                    val_bytes = msg.value()
                    if not val_bytes:
                        continue

                    try:
                        payload = json.loads(val_bytes.decode("utf-8"))
                    except Exception:
                        continue

                    if isinstance(payload, dict) and "publish_date" in payload and "value" in payload:
                        pub_date = str(payload["publish_date"])
                        inner_val = payload["value"]
                        if isinstance(inner_val, str):
                            try:
                                raw_to_store = json.loads(inner_val)
                            except Exception:
                                continue
                        else:
                            raw_to_store = inner_val
                    else:
                        pub_date = target_date
                        raw_to_store = payload

                    if not isinstance(raw_to_store, dict):
                        continue

                    topic = msg.topic()
                    if topic == "pos-a.tickets":
                        pos_a_records.append((json.dumps(raw_to_store), pub_date, batch_id))
                    elif topic == "catalog.products":
                        catalog_records.append((json.dumps(raw_to_store), pub_date, batch_id))

            if pos_a_records:
                print(f"Insertando {len(pos_a_records)} eventos POS_A en BRONZE.KAFKA_POS_A_TICKETS")
                cursor.executemany(
                    "INSERT INTO BRONZE.KAFKA_POS_A_TICKETS (RAW_DATA, PUBLISH_DATE, BATCH_ID) "
                    "SELECT PARSE_JSON(v.s), v.d, v.b FROM VALUES (%s, %s, %s) AS v(s, d, b)",
                    pos_a_records,
                )

            if catalog_records:
                print(f"Insertando {len(catalog_records)} eventos Catalog en BRONZE.KAFKA_CATALOG_PRODUCTS")
                cursor.executemany(
                    "INSERT INTO BRONZE.KAFKA_CATALOG_PRODUCTS (RAW_DATA, PUBLISH_DATE, BATCH_ID) "
                    "SELECT PARSE_JSON(v.s), v.d, v.b FROM VALUES (%s, %s, %s) AS v(s, d, b)",
                    catalog_records,
                )

            conn.commit()
            if pos_a_records or catalog_records:
                consumer.commit(asynchronous=False)
        finally:
            try:
                consumer.close()
            except Exception:
                pass
    finally:
        conn.close()
