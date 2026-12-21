"""
Despliegue idempotente de esquemas, tablas y vistas en Snowflake.
Ejecutado mediante `make deploy` o `python -m src.cli deploy`.
"""
from pathlib import Path
from src.snowflake_client import get_connection

def deploy():
    """Ejecuta los scripts DDL SQL en Snowflake."""
    sql_dir = Path(__file__).parent.parent / "sql"
    sql_files = ["01_bronze.sql", "02_silver.sql", "03_gold.sql"]

    print("🚀 Desplegando esquemas, tablas y vistas en Snowflake...")
    conn = get_connection()
    try:
        cursor = conn.cursor()
        for file_name in sql_files:
            file_path = sql_dir / file_name
            if not file_path.exists():
                print(f"⚠️ Archivo SQL no encontrado: {file_path}")
                continue
            
            print(f"📜 Ejecutando {file_name}...")
            sql_content = file_path.read_text(encoding="utf-8")
            for statement in sql_content.split(";"):
                stmt = statement.strip()
                if stmt:
                    cursor.execute(stmt)
        print("✅ Despliegue completado exitosamente.")
    finally:
        conn.close()

if __name__ == "__main__":
    deploy()
