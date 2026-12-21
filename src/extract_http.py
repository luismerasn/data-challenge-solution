import gzip
import io
import json
import time
import requests
from src.config import config
from src.snowflake_client import get_connection

def get_http_session():
    session = requests.Session()
    session.headers.update({"X-API-Key": config.SOURCE_API_KEY})
    return session

def fetch_with_retry(session, url, params=None, max_retries=5):
    for attempt in range(max_retries):
        try:
            resp = session.get(url, params=params, timeout=30)
            if resp.status_code in (429, 500, 502, 503, 504):
                time.sleep(1 * (2 ** attempt))
                continue
            resp.raise_for_status()
            return resp
        except Exception as e:
            if attempt == max_retries - 1:
                raise
            time.sleep(1 * (2 ** attempt))
    return None

def extract_http_for_date(target_date: str, batch_id: str):
    """Extrae datos HTTP (Tiendas, Tipos de cambio, Exports POS_B) para target_date hacia Bronze."""
    session = get_http_session()
    conn = get_connection()
    cursor = conn.cursor()

    try:
        # 1. Store Snapshot
        store_url = f"{config.SOURCE_BASE_URL.rstrip('/')}/v1/stores/snapshot"
        resp = fetch_with_retry(session, store_url, params={"date": target_date})
        if resp and resp.status_code == 200:
            store_data = resp.json()
            stores_list = store_data.get("stores", [])
            print(f"📦 Extraídas {len(stores_list)} tiendas para {target_date}")
            sql = "INSERT INTO BRONZE.STORES_SNAPSHOT (RAW_DATA, SNAPSHOT_DATE, BATCH_ID) SELECT PARSE_JSON(v.s), v.d, v.b FROM VALUES (%s, %s, %s) AS v(s, d, b)"
            params_list = [(json.dumps(store), target_date, batch_id) for store in stores_list]
            if params_list:
                cursor.executemany(sql, params_list)

        # 2. FX Rates
        fx_url = f"{config.SOURCE_BASE_URL.rstrip('/')}/v1/fx-rates"
        resp = fetch_with_retry(session, fx_url, params={"date": target_date})
        if resp and resp.status_code == 200:
            fx_data = resp.json()
            print(f"💱 Extraídas {len(fx_data)} lecturas de tipos de cambio para {target_date}")
            sql = "INSERT INTO BRONZE.FX_RATES (RAW_DATA, FX_DATE, BATCH_ID) SELECT PARSE_JSON(v.s), v.d, v.b FROM VALUES (%s, %s, %s) AS v(s, d, b)"
            params_list = [(json.dumps(fx), fx.get("date", target_date), batch_id) for fx in fx_data]
            if params_list:
                cursor.executemany(sql, params_list)

        # 3. POS_B Exports
        exports_url = f"{config.SOURCE_BASE_URL.rstrip('/')}/v1/exports"
        resp = fetch_with_retry(session, exports_url, params={"system": "pos-b", "date": target_date})
        if resp and resp.status_code == 200:
            exports_meta = resp.json()
            file_list = exports_meta.get("files", [])
            for file_info in file_list:
                download_path = file_info["url"]
                file_url = f"{config.SOURCE_BASE_URL.rstrip('/')}{download_path}"
                f_resp = fetch_with_retry(session, file_url)
                if f_resp and f_resp.status_code == 200:
                    compressed_content = f_resp.content
                    with gzip.GzipFile(fileobj=io.BytesIO(compressed_content), mode="rb") as gz:
                        csv_text = gz.read().decode("utf-8")

                    lines = csv_text.strip().splitlines()
                    if len(lines) > 1:
                        header = lines[0].strip().split(";")
                        pos_b_rows = []
                        for line in lines[1:]:
                            if not line.strip():
                                continue
                            parts = line.strip().split(";")
                            row_dict = {}
                            for col_idx, col_name in enumerate(header):
                                val = parts[col_idx] if col_idx < len(parts) else ""
                                if col_name in ("qty", "line_no"):
                                    try:
                                        val = int(val)
                                    except ValueError:
                                        pass
                                elif col_name in ("unit_price", "discount", "gross_amount", "net_amount", "tax_amount"):
                                    try:
                                        val = float(val.replace(",", "."))
                                    except ValueError:
                                        pass
                                row_dict[col_name] = val
                            pos_b_rows.append(row_dict)

                        print(f"📊 Extraídas {len(pos_b_rows)} líneas de export POS_B ({file_info['file']})")
                        sql = "INSERT INTO BRONZE.POS_B_EXPORTS (RAW_DATA, EXPORT_DATE, BATCH_ID) SELECT PARSE_JSON(v.s), v.d, v.b FROM VALUES (%s, %s, %s) AS v(s, d, b)"
                        params_list = [(json.dumps(r), target_date, batch_id) for r in pos_b_rows]
                        if params_list:
                            cursor.executemany(sql, params_list)
        conn.commit()
    finally:
        conn.close()
