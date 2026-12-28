import pytest
from src.config import config

def test_config():
    assert config.SOURCE_API_KEY == "de-test-2026"
    assert config.SNOWFLAKE_ROLE == "DE_CANDIDATE"

def test_snowflake_connection():
    from src.snowflake_client import execute_query
    res = execute_query("SELECT CURRENT_ROLE(), CURRENT_DATABASE();")
    assert res is not None
    assert len(res) > 0

def test_v_sales_lines_columns():
    from src.snowflake_client import execute_query
    expected_cols = [
        "TICKET_ID", "LINE_NO", "LINE_TYPE", "BUSINESS_DATE", "STORE_CODE",
        "REGION", "SKU", "FAMILY", "LIST_PRICE_EUR", "CHANNEL", "QUANTITY",
        "NET_AMOUNT_LOCAL", "CURRENCY", "NET_AMOUNT_EUR"
    ]
    res = execute_query("DESCRIBE VIEW GOLD.V_SALES_LINES;")
    if res:
        view_cols = [row[0].upper() for row in res]
        for col in expected_cols:
            assert col in view_cols, f"Falta la columna obligatoria {col} en GOLD.V_SALES_LINES"


def test_v_sales_lines_data_quality():
    from src.snowflake_client import execute_query

    rows = execute_query(
        """
        SELECT
            COUNT_IF(QUANTITY <= 0),
            COUNT_IF(NET_AMOUNT_LOCAL < 0 OR NET_AMOUNT_EUR < 0),
            COUNT_IF(LINE_TYPE NOT IN ('SALE', 'RETURN')),
            COUNT_IF(CHANNEL NOT IN ('STORE', 'ONLINE')),
            COUNT_IF(STORE_CODE LIKE 'XX-%')
        FROM GOLD.V_SALES_LINES;
        """
    )
    assert rows is not None and len(rows) == 1
    bad_qty, neg_amt, bad_type, bad_channel, fake_stores = rows[0]
    assert bad_qty == 0
    assert neg_amt == 0
    assert bad_type == 0
    assert bad_channel == 0
    assert fake_stores == 0

