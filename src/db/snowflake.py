"""
Módulo helper de base de datos que reexporta las funciones de snowflake_client.py
"""
from src.snowflake_client import get_connection as get_snowflake_connection, execute_query

__all__ = ["get_snowflake_connection", "execute_query"]
