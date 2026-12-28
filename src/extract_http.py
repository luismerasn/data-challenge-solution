"""
Extraccion HTTP resiliente hacia la capa Bronze:
- Soporta extraccion tanto de un dia individual (run-day) como de rangos completos (backfill)
  en bloque, minimizando conexiones a Snowflake y respetando el rate-limit del sistema origen.
"""
from __future__ import annotations

import gzip
import io
import json
import time
from datetime import date, timedelta
from typing import Any, Optional

import requests

from src.config import config
from src.snowflake_client import get_connection


def get_http_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({"X-API-Key": config.SOURCE_API_KEY})
    return session


def fetch_with_retry(
    session: requests.Session,
    url: str,
    params: Optional[dict[str, Any]] = None,
    max_retries: int = 6,
    allow_404: bool = False,
) -> Optional[requests.Response]:
    for attempt in range(max_retries):
        try:
            resp = session.get(url, params=params, timeout=30)
            if resp.status_code == 404 and allow_404:
                return None
            if resp.status_code == 429:
                retry_after = float(resp.headers.get("Retry-After", "1.0"))
                time.sleep(max(retry_after, 0.5))
                continue
            if resp.status_code in (500, 502, 503, 504):
                time.sleep(min(0.4 * (2 ** attempt), 5.0))
                continue
            resp.raise_for_status()
            return resp
        except requests.RequestException:
            if attempt == max_retries - 1:
                raise
            time.sleep(min(0.4 * (2 ** attempt), 5.0))
    return None


def _parse_pos_b_gzip(compressed_content: bytes, export_date_str: str, batch_id: str) -> list[tuple[str, str, str]]:
    with gzip.GzipFile(fileobj=io.BytesIO(compressed_content), mode="rb") as gz:
        csv_text = gz.read().decode("utf-8")

    lines = csv_text.strip().splitlines()
    if len(lines) <= 1:
        return []

    header = lines[0].strip().split(";")
    rows_out: list[tuple[str, str, str]] = []
    for line in lines[1:]:
        if not line.strip():
            continue
        parts = line.strip().split(";")
        row_dict: dict[str, Any] = {}
        for col_idx, col_name in enumerate(header):
            val: Any = parts[col_idx] if col_idx < len(parts) else ""
            if col_name in ("qty", "line_no"):
                try:
                    val = int(val)
                except ValueError:
                    pass
            elif col_name in ("unit_price", "discount", "gross_amount", "net_amount", "tax_amount"):
                try:
                    val = float(str(val).replace(",", "."))
                except ValueError:
                    pass
            row_dict[col_name] = val
        rows_out.append((json.dumps(row_dict), export_date_str, batch_id))
    return rows_out


def extract_http_range(from_date: str, to_date: str, batch_id: str) -> None:
    """Extrae tiendas, tipos de cambio y exports POS_B para todo el rango [from_date, to_date] en lote."""
    start_dt = date.fromisoformat(from_date)
    end_dt = date.fromisoformat(to_date)
    base_url = config.SOURCE_BASE_URL.rstrip("/")
    session = get_http_session()

    # 1. Snapshots diarios de tiendas en el rango
    store_params: list[tuple[str, str, str]] = []
    cur_dt = start_dt
    while cur_dt <= end_dt:
        d_str = cur_dt.isoformat()
        resp = fetch_with_retry(
            session,
            f"{base_url}/v1/stores/snapshot",
            params={"date": d_str},
            allow_404=True,
        )
        if resp is not None:
            stores_list = resp.json().get("stores", [])
            for st in stores_list:
                store_params.append((json.dumps(st), d_str, batch_id))
        cur_dt += timedelta(days=1)
        if cur_dt <= end_dt:
            time.sleep(0.06)

    print(f"Extraidos {len(store_params)} registros de tiendas HTTP ({from_date}..{to_date})")

    # 2. Tipos de cambio FX (incluyendo 10 dias previos para cubrir inicio en fin de semana/festivo)
    fx_from = (start_dt - timedelta(days=10)).isoformat()
    fx_params: list[tuple[str, str, str]] = []
    fx_resp = fetch_with_retry(
        session,
        f"{base_url}/v1/fx-rates",
        params={"from": fx_from, "to": to_date},
        allow_404=True,
    )
    if fx_resp is not None:
        fx_data = fx_resp.json()
        for fx in fx_data:
            fx_params.append((json.dumps(fx), fx.get("date", to_date), batch_id))
    print(f"Extraidas {len(fx_params)} lecturas de tipos de cambio ({fx_from}..{to_date})")

    # 3. Ficheros de exportacion POS_B en todo el rango mediante una sola consulta de listado
    pos_b_params: list[tuple[str, str, str]] = []
    exports_resp = fetch_with_retry(
        session,
        f"{base_url}/v1/exports",
        params={"system": "pos-b", "from": from_date, "to": to_date},
        allow_404=True,
    )
    if exports_resp is not None:
        file_list = exports_resp.json().get("files", [])
        for idx, file_info in enumerate(file_list):
            file_url = f"{base_url}{file_info['url']}"
            exp_date = str(file_info.get("export_date") or to_date)
            f_resp = fetch_with_retry(session, file_url, allow_404=True)
            if f_resp is not None:
                pos_b_params.extend(_parse_pos_b_gzip(f_resp.content, exp_date, batch_id))
            if idx + 1 < len(file_list):
                time.sleep(0.06)

    print(f"Extraidas {len(pos_b_params)} lineas de export POS_B ({from_date}..{to_date})")

    if not store_params and not fx_params and not pos_b_params:
        return

    conn = get_connection()
    try:
        cursor = conn.cursor()
        if store_params:
            cursor.executemany(
                "INSERT INTO BRONZE.STORES_SNAPSHOT (RAW_DATA, SNAPSHOT_DATE, BATCH_ID) "
                "SELECT PARSE_JSON(v.s), v.d, v.b FROM VALUES (%s, %s, %s) AS v(s, d, b)",
                store_params,
            )
        if fx_params:
            cursor.executemany(
                "INSERT INTO BRONZE.FX_RATES (RAW_DATA, FX_DATE, BATCH_ID) "
                "SELECT PARSE_JSON(v.s), v.d, v.b FROM VALUES (%s, %s, %s) AS v(s, d, b)",
                fx_params,
            )
        if pos_b_params:
            cursor.executemany(
                "INSERT INTO BRONZE.POS_B_EXPORTS (RAW_DATA, EXPORT_DATE, BATCH_ID) "
                "SELECT PARSE_JSON(v.s), v.d, v.b FROM VALUES (%s, %s, %s) AS v(s, d, b)",
                pos_b_params,
            )
        conn.commit()
    finally:
        conn.close()


def extract_http_for_date(target_date: str, batch_id: str) -> None:
    """Extrae datos HTTP para un dia concreto delegando en la extraccion por rango."""
    extract_http_range(target_date, target_date, batch_id)
