import json
import time
from confluent_kafka import Consumer, KafkaException
from src.config import config
from src.snowflake_client import get_connection

def extract_kafka_for_date(target_date: str, batch_id: str):
    """Consume topics de Kafka pos-a.tickets y catalog.products hacia la capa Bronze."""
    conf = {
        "bootstrap.servers": config.KAFKA_BOOTSTRAP_SERVERS,
        "group.id": f"de-batch-ingest-{batch_id}",
        "auto.offset.reset": "earliest",
        "enable.auto.commit": False,
    }

    try:
        consumer = Consumer(conf)
    except Exception as e:
        print(f"⚠️ No se pudo conectar a Kafka en {config.KAFKA_BOOTSTRAP_SERVERS}: {e}")
        return

    topics = ["pos-a.tickets", "catalog.products"]
    try:
        consumer.subscribe(topics)
    except Exception as e:
        print(f"⚠️ Error suscribiendo a topics de Kafka {topics}: {e}")
        consumer.close()
        return

    conn = get_connection()
    cursor = conn.cursor()

    pos_a_records = []
    catalog_records = []

    print(f"📡 Leyendo eventos de Kafka ({topics}) hasta la fecha {target_date}...")
    empty_polls = 0
    max_empty_polls = 5

    try:
        while empty_polls < max_empty_polls:
            try:
                msg = consumer.poll(timeout=1.5)
            except Exception as e:
                print(f"⚠️ Error durante poll de Kafka: {e}")
                break

            if msg is None:
                empty_polls += 1
                continue

            if msg.error():
                print(f"⚠️ Error en mensaje Kafka: {msg.error()}")
                continue

            empty_polls = 0  # Reset counter
            topic = msg.topic()
            val_bytes = msg.value()
            if not val_bytes:
                continue

            try:
                payload = json.loads(val_bytes.decode("utf-8"))
            except Exception:
                continue

            if isinstance(payload, dict) and "publish_date" in payload and "value" in payload:
                pub_date = payload["publish_date"]
                inner_val = payload["value"]
                if isinstance(inner_val, str):
                    try:
                        inner_dict = json.loads(inner_val)
                    except Exception:
                        inner_dict = {}
                else:
                    inner_dict = inner_val
                raw_to_store = inner_dict
            else:
                pub_date = target_date
                raw_to_store = payload

            if pub_date > target_date:
                continue

            if topic == "pos-a.tickets":
                pos_a_records.append((json.dumps(raw_to_store), pub_date, batch_id))
            elif topic == "catalog.products":
                catalog_records.append((json.dumps(raw_to_store), pub_date, batch_id))

        if pos_a_records:
            print(f"📨 Insertando {len(pos_a_records)} eventos POS_A en BRONZE.KAFKA_POS_A_TICKETS")
            sql = "INSERT INTO BRONZE.KAFKA_POS_A_TICKETS (RAW_DATA, PUBLISH_DATE, BATCH_ID) SELECT PARSE_JSON(v.s), v.d, v.b FROM VALUES (%s, %s, %s) AS v(s, d, b)"
            cursor.executemany(sql, pos_a_records)

        if catalog_records:
            print(f"📨 Insertando {len(catalog_records)} eventos Catalog en BRONZE.KAFKA_CATALOG_PRODUCTS")
            sql = "INSERT INTO BRONZE.KAFKA_CATALOG_PRODUCTS (RAW_DATA, PUBLISH_DATE, BATCH_ID) SELECT PARSE_JSON(v.s), v.d, v.b FROM VALUES (%s, %s, %s) AS v(s, d, b)"
            cursor.executemany(sql, catalog_records)

        conn.commit()
    finally:
        try:
            consumer.close()
        except Exception:
            pass
        conn.close()
