import os
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.backends import default_backend
import snowflake.connector
from src.config import config

def get_connection():
    """Obtiene una conexión a Snowflake usando autenticación RSA por par de claves."""
    key_path_str = config.SNOWFLAKE_PRIVATE_KEY_PATH or "./secrets/rsa_key.p8"
    key_path = Path(key_path_str)
    if not key_path.is_absolute():
        key_path = Path(__file__).parent.parent / key_path

    passphrase = config.SNOWFLAKE_PRIVATE_KEY_PASSPHRASE
    passphrase_bytes = passphrase.encode() if passphrase else None

    with open(key_path, "rb") as key_file:
        p_key = serialization.load_pem_private_key(
            key_file.read(),
            password=passphrase_bytes,
            backend=default_backend()
        )

    pkb = p_key.private_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )

    conn = snowflake.connector.connect(
        account=config.SNOWFLAKE_ACCOUNT,
        user=config.SNOWFLAKE_USER,
        private_key=pkb,
        role=config.SNOWFLAKE_ROLE,
        warehouse=config.SNOWFLAKE_WAREHOUSE,
        database=config.SNOWFLAKE_DATABASE,
    )
    return conn

def execute_query(sql: str, params=None):
    """Ejecuta una consulta SQL en Snowflake."""
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(sql, params)
            if cursor.description:
                return cursor.fetchall()
            return None
    finally:
        conn.close()
