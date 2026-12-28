"""
CLI principal de la solucion para orquestar deploy, run-day y backfill.
"""
from __future__ import annotations

import argparse
from datetime import date
import uuid

from src.deploy import deploy
from src.extract_http import extract_http_for_date, extract_http_range
from src.extract_kafka import extract_kafka_for_date
from src.transform import run_transformations


def run_day_action(target_date: str) -> None:
    date.fromisoformat(target_date)
    print(f"Iniciando integracion para la fecha: {target_date}")
    batch_id = str(uuid.uuid4())[:8]

    try:
        extract_http_for_date(target_date, batch_id)
    except Exception as exc:
        print(f"Aviso en extraccion HTTP para {target_date}: {exc}")

    try:
        extract_kafka_for_date(target_date, batch_id)
    except Exception as exc:
        print(f"Aviso en extraccion Kafka para {target_date}: {exc}")

    run_transformations()
    print(f"Integracion completada para la fecha {target_date}.")


def backfill_action(from_date: str, to_date: str) -> None:
    start_dt = date.fromisoformat(from_date)
    end_dt = date.fromisoformat(to_date)
    if start_dt > end_dt:
        raise ValueError(f"La fecha inicio ({from_date}) no puede ser mayor que fin ({to_date}).")

    print(f"Iniciando backfill optimizado desde {from_date} hasta {to_date}...")
    batch_id = str(uuid.uuid4())[:8]

    # 1. Extraer en bloque todo el rango HTTP (tiendas, FX y exports POS_B)
    try:
        extract_http_range(from_date, to_date, batch_id)
    except Exception as exc:
        print(f"Aviso en extraccion HTTP de rango {from_date}..{to_date}: {exc}")

    # 2. Extraer eventos pendientes de Kafka una unica vez hasta to_date
    try:
        extract_kafka_for_date(to_date, batch_id)
    except Exception as exc:
        print(f"Aviso en extraccion Kafka hasta {to_date}: {exc}")

    # 3. Ejecutar transformaciones Medallon Bronze -> Silver -> Gold una unica vez
    run_transformations()
    print(f"Backfill finalizado de {from_date} a {to_date}.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Data Engineer Challenge Pipeline CLI")
    subparsers = parser.add_subparsers(dest="command", help="Comandos disponibles")

    subparsers.add_parser("deploy", help="Despliega esquemas, tablas y vistas en Snowflake")

    run_day_parser = subparsers.add_parser(
        "run-day", help="Ejecuta la ingesta y transformacion para un dia concreto"
    )
    run_day_parser.add_argument("--date", required=True, help="Fecha en formato YYYY-MM-DD")

    backfill_parser = subparsers.add_parser(
        "backfill", help="Ejecuta backfill para un rango de fechas"
    )
    backfill_parser.add_argument("--from", dest="from_date", required=True, help="Fecha inicio YYYY-MM-DD")
    backfill_parser.add_argument("--to", dest="to_date", required=True, help="Fecha fin YYYY-MM-DD")

    args = parser.parse_args()

    if args.command == "deploy":
        deploy()
    elif args.command == "run-day":
        run_day_action(args.date)
    elif args.command == "backfill":
        backfill_action(args.from_date, args.to_date)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
