"""
Aplicación de streaming en tiempo real:
Lee de pos-a.tickets y catalog.products, enriquece las líneas y las publica en sales.enriched.
"""
import json
import time
from confluent_kafka import Consumer, Producer
from src.config import config

def run_stream():
    print(f"📡 Iniciando consumidor de Kafka en {config.KAFKA_BOOTSTRAP_SERVERS}...")
    # TODO: Implementar bucle de procesamiento en Hito 3
    print("Kafka Stream iniciado en segundo plano.")

if __name__ == "__main__":
    run_stream()
