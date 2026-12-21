"""
CLI principal de la solución para orquestar deploy, run-day y backfill.
"""
import argparse
from datetime import datetime, timedelta
import uuid

from src.deploy import deploy
from src.extract_http import extract_http_for_date
from src.extract_kafka import extract_kafka_for_date
from src.transform import run_transformations

def run_day_action(target_date: str):
    print(f"📅 Iniciando integración para la fecha: {target_date}")
    batch_id = str(uuid.uuid4())[:8]

    # 1. Extraer HTTP hacia Bronze
    try:
        extract_http_for_date(target_date, batch_id)
    except Exception as e:
        print(f"⚠️ Aviso en extracción HTTP para {target_date}: {e}")

    # 2. Extraer Kafka hacia Bronze
    try:
        extract_kafka_for_date(target_date, batch_id)
    except Exception as e:
        print(f"⚠️ Aviso en extracción Kafka para {target_date}: {e}")

    # 3. Transformaciones Bronze -> Silver -> Gold
    run_transformations()
    print(f"🎉 Integración completada para la fecha {target_date}.")

def backfill_action(from_date: str, to_date: str):
    print(f"🔄 Iniciando backfill desde {from_date} hasta {to_date}...")
    start_dt = datetime.strptime(from_date, "%Y-%m-%d").date()
    end_dt = datetime.strptime(to_date, "%Y-%m-%d").date()

    current_dt = start_dt
    while current_dt <= end_dt:
        dt_str = current_dt.strftime("%Y-%m-%d")
        run_day_action(dt_str)
        current_dt += timedelta(days=1)
    print(f"✅ Backfill finalizado de {from_date} a {to_date}.")

def main():
    parser = argparse.ArgumentParser(description="Data Engineer Challenge Pipeline CLI")
    subparsers = parser.add_subparsers(dest="command", help="Comandos disponibles")

    # Command deploy
    subparsers.add_parser("deploy", help="Despliega esquemas, tablas y vistas en Snowflake")

    # Command run-day
    run_day_parser = subparsers.add_parser("run-day", help="Ejecuta la ingesta y transformación para un día concreto")
    run_day_parser.add_argument("--date", required=True, help="Fecha en formato YYYY-MM-DD")

    # Command backfill
    backfill_parser = subparsers.add_parser("backfill", help="Ejecuta backfill para un rango de fechas")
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
