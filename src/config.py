import os
from pathlib import Path
from dotenv import load_dotenv

# Cargar variables de entorno desde .env en la raíz
env_path = Path(__file__).parent.parent / ".env"
load_dotenv(dotenv_path=env_path)

class Config:
    # Snowflake
    SNOWFLAKE_ACCOUNT = os.getenv("SNOWFLAKE_ACCOUNT", "")
    SNOWFLAKE_USER = os.getenv("SNOWFLAKE_USER", "DE_CANDIDATE")
    SNOWFLAKE_PRIVATE_KEY_PATH = os.getenv("SNOWFLAKE_PRIVATE_KEY_PATH", "./secrets/rsa_key.p8")
    SNOWFLAKE_PRIVATE_KEY_PASSPHRASE = os.getenv("SNOWFLAKE_PRIVATE_KEY_PASSPHRASE", "")
    SNOWFLAKE_ROLE = os.getenv("SNOWFLAKE_ROLE", "DE_CANDIDATE")
    SNOWFLAKE_WAREHOUSE = os.getenv("SNOWFLAKE_WAREHOUSE", "DE_WH")
    SNOWFLAKE_DATABASE = os.getenv("SNOWFLAKE_DATABASE", "DE_TEST")

    # Sistema Origen HTTP
    SOURCE_BASE_URL = os.getenv("SOURCE_BASE_URL", os.getenv("SOURCE_BASE_URL_DOCKER", "http://localhost:3001"))
    SOURCE_API_KEY = os.getenv("SOURCE_API_KEY", "de-test-2026")

    # Kafka / Redpanda
    KAFKA_BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", os.getenv("KAFKA_BOOTSTRAP_SERVERS_DOCKER", "localhost:19092"))

config = Config()
