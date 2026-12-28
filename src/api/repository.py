"""
Capa de acceso a datos (Repository) sobre el esquema GOLD de Snowflake.
Mantiene un snapshot analitico inmutable en memoria que se refresca en segundo plano
cuando detecta nuevas cargas en GOLD.FACT_SALES_LINES (cumpliendo p95 < 300 ms y frescura < 5 min).
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional

from src.snowflake_client import get_connection


@dataclass(frozen=True)
class StoreMasterRecord:
    store_code: str
    country_code: str
    currency: str
    region: str


@dataclass(frozen=True)
class StoreDayAggregate:
    tickets: int
    sales_units: int
    sales_net_local: Decimal
    sales_net_eur: Decimal
    returns_units: int
    returns_net_local: Decimal
    returns_net_eur: Decimal


@dataclass(frozen=True)
class ModelCatalogRecord:
    model_code: str
    model_name: str
    family: str


@dataclass(frozen=True)
class AnalyticsSnapshot:
    """Foto inmutable de agregados analiticos en memoria (solo modelos internos, nunca expuestos sin DTO)."""

    last_business_date: str
    loaded_at: str
    altered_marker: Optional[datetime] = None
    stores: dict[str, StoreMasterRecord] = field(default_factory=dict)
    # (store_code, date_iso) -> StoreDayAggregate
    store_days: dict[tuple[str, str], StoreDayAggregate] = field(default_factory=dict)
    # (country_code, date_iso) -> StoreDayAggregate (en EUR; local no aplica a nivel pais)
    country_days: dict[tuple[str, str], StoreDayAggregate] = field(default_factory=dict)
    # model_code -> ModelCatalogRecord
    models: dict[str, ModelCatalogRecord] = field(default_factory=dict)
    # (country_code, date_iso) -> list[(model_code, units, sales_net_eur)]
    country_day_models: dict[tuple[str, str], list[tuple[str, int, Decimal]]] = field(default_factory=dict)


def _to_utc_iso(dt_val: Optional[datetime]) -> str:
    if dt_val is None:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if dt_val.tzinfo is None:
        dt_utc = dt_val.replace(tzinfo=timezone.utc)
    else:
        dt_utc = dt_val.astimezone(timezone.utc)
    return dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ")


def _dec(val) -> Decimal:
    if val is None:
        return Decimal("0")
    if isinstance(val, Decimal):
        return val
    return Decimal(str(val))


class GoldAnalyticsRepository:
    """Repositorio de lectura sobre Snowflake GOLD con refresco periodico no bloqueante."""

    def __init__(self, refresh_interval_s: float = 60.0) -> None:
        self.refresh_interval_s = refresh_interval_s
        self._snapshot: Optional[AnalyticsSnapshot] = None
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._bg_thread: Optional[threading.Thread] = None

    def set_snapshot(self, snapshot: AnalyticsSnapshot) -> None:
        """Permite inyectar un snapshot en memoria (util para tests unitarios aislados)."""
        with self._lock:
            self._snapshot = snapshot

    def get_snapshot(self) -> AnalyticsSnapshot:
        snap = self._snapshot
        if snap is not None:
            return snap
        with self._lock:
            if self._snapshot is None:
                self._snapshot = self._load_full_snapshot_from_snowflake()
            return self._snapshot

    def start_background_refresh(self) -> None:
        """Carga el snapshot inicial y arranca el hilo demonio que comprueba cambios en Snowflake."""
        self.get_snapshot()
        if self._bg_thread is not None and self._bg_thread.is_alive():
            return
        self._stop_event.clear()
        self._bg_thread = threading.Thread(target=self._refresh_loop, name="gold-cache-refresh", daemon=True)
        self._bg_thread.start()

    def stop_background_refresh(self) -> None:
        self._stop_event.set()
        if self._bg_thread is not None and self._bg_thread.is_alive():
            self._bg_thread.join(timeout=3.0)

    def _refresh_loop(self) -> None:
        while not self._stop_event.wait(self.refresh_interval_s):
            try:
                self.refresh_if_needed()
            except Exception as exc:
                print(f"Aviso refrescando cache analitica desde Snowflake: {exc}")

    def refresh_if_needed(self, force: bool = False) -> bool:
        """Consulta metadatos ligeros de Snowflake y recarga agregados solo si hubo nueva ingesta."""
        current = self._snapshot
        if current is None or force:
            new_snap = self._load_full_snapshot_from_snowflake()
            with self._lock:
                self._snapshot = new_snap
            return True

        conn = get_connection()
        try:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT
                    (SELECT MAX(BUSINESS_DATE) FROM GOLD.V_SALES_LINES) AS LAST_BUSINESS_DATE,
                    (SELECT LAST_ALTERED FROM INFORMATION_SCHEMA.TABLES
                     WHERE TABLE_SCHEMA = 'GOLD' AND TABLE_NAME = 'FACT_SALES_LINES') AS LOADED_AT
                """
            )
            row = cur.fetchone()
            if not row:
                return False
            last_bdate, altered_dt = row[0], row[1]
            bdate_str = str(last_bdate) if last_bdate else "1970-01-01"
            if bdate_str == current.last_business_date and altered_dt == current.altered_marker:
                return False
        finally:
            conn.close()

        new_snap = self._load_full_snapshot_from_snowflake()
        with self._lock:
            self._snapshot = new_snap
        print(f"Cache analitica actualizada: last_business_date={new_snap.last_business_date}")
        return True

    def _load_full_snapshot_from_snowflake(self) -> AnalyticsSnapshot:
        print("Cargando snapshot analitico desde Snowflake GOLD...")
        conn = get_connection()
        try:
            cur = conn.cursor()

            # 1. Metadatos de frescura
            cur.execute(
                """
                SELECT
                    (SELECT MAX(BUSINESS_DATE) FROM GOLD.V_SALES_LINES) AS LAST_BUSINESS_DATE,
                    (SELECT LAST_ALTERED FROM INFORMATION_SCHEMA.TABLES
                     WHERE TABLE_SCHEMA = 'GOLD' AND TABLE_NAME = 'FACT_SALES_LINES') AS LOADED_AT
                """
            )
            meta_row = cur.fetchone()
            last_bdate_raw = meta_row[0] if meta_row else None
            altered_dt = meta_row[1] if meta_row else None
            last_bdate_str = (
                last_bdate_raw.isoformat()
                if isinstance(last_bdate_raw, date)
                else (str(last_bdate_raw) if last_bdate_raw else "1970-01-01")
            )
            loaded_at_str = _to_utc_iso(altered_dt)

            # 2. Maestro de tiendas desde GOLD.DIM_STORE
            stores: dict[str, StoreMasterRecord] = {}
            cur.execute(
                """
                SELECT STORE_CODE, COUNTRY_CODE, CURRENCY, REGION
                FROM GOLD.DIM_STORE
                """
            )
            for scode, ccode, ccy, reg in cur.fetchall():
                if not scode:
                    continue
                stores[str(scode)] = StoreMasterRecord(
                    store_code=str(scode),
                    country_code=str(ccode or str(scode)[:2]).upper(),
                    currency=str(ccy or "EUR").upper(),
                    region=str(reg or "UNKNOWN"),
                )

            # 3. Agregados diarios por tienda y fecha desde GOLD.V_SALES_LINES
            cur.execute(
                """
                SELECT
                    STORE_CODE,
                    BUSINESS_DATE,
                    MAX(CURRENCY) AS CURRENCY,
                    MAX_BY(REGION, BUSINESS_DATE) AS LATEST_REGION,
                    COUNT(DISTINCT CASE WHEN LINE_TYPE = 'SALE' THEN TICKET_ID END) AS SALE_TICKETS,
                    COALESCE(SUM(CASE WHEN LINE_TYPE = 'SALE' THEN QUANTITY ELSE 0 END), 0) AS SALES_UNITS,
                    COALESCE(SUM(CASE WHEN LINE_TYPE = 'SALE' THEN NET_AMOUNT_LOCAL ELSE 0 END), 0) AS SALES_NET_LOCAL,
                    COALESCE(SUM(CASE WHEN LINE_TYPE = 'SALE' THEN NET_AMOUNT_EUR ELSE 0 END), 0) AS SALES_NET_EUR,
                    COALESCE(SUM(CASE WHEN LINE_TYPE = 'RETURN' THEN QUANTITY ELSE 0 END), 0) AS RETURNS_UNITS,
                    COALESCE(SUM(CASE WHEN LINE_TYPE = 'RETURN' THEN NET_AMOUNT_LOCAL ELSE 0 END), 0) AS RETURNS_NET_LOCAL,
                    COALESCE(SUM(CASE WHEN LINE_TYPE = 'RETURN' THEN NET_AMOUNT_EUR ELSE 0 END), 0) AS RETURNS_NET_EUR
                FROM GOLD.V_SALES_LINES
                GROUP BY STORE_CODE, BUSINESS_DATE
                """
            )

            store_days: dict[tuple[str, str], StoreDayAggregate] = {}
            country_accum: dict[tuple[str, str], list] = {}
            fallback_store_latest: dict[str, tuple[str, str, str]] = {}

            for (
                scode_raw,
                bdate_raw,
                ccy_raw,
                reg_raw,
                tickets,
                s_units,
                s_local,
                s_eur,
                r_units,
                r_local,
                r_eur,
            ) in cur.fetchall():
                scode = str(scode_raw)
                bdate = bdate_raw.isoformat() if isinstance(bdate_raw, date) else str(bdate_raw)
                ccy = str(ccy_raw or "EUR").upper()
                reg = str(reg_raw or "UNKNOWN")

                # Guardar respaldo para tiendas con ventas que aun no tengan snapshot en DIM_STORE
                prev_fb = fallback_store_latest.get(scode)
                if prev_fb is None or bdate >= prev_fb[0]:
                    fallback_store_latest[scode] = (bdate, ccy, reg)

                agg = StoreDayAggregate(
                    tickets=int(tickets or 0),
                    sales_units=int(s_units or 0),
                    sales_net_local=_dec(s_local),
                    sales_net_eur=_dec(s_eur),
                    returns_units=int(r_units or 0),
                    returns_net_local=_dec(r_local),
                    returns_net_eur=_dec(r_eur),
                )
                store_days[(scode, bdate)] = agg

            for scode, (_bdate, ccy, reg) in fallback_store_latest.items():
                if scode not in stores:
                    stores[scode] = StoreMasterRecord(
                        store_code=scode,
                        country_code=scode[:2].upper(),
                        currency=ccy,
                        region=reg,
                    )

            for (scode, bdate), agg in store_days.items():
                ccode = stores[scode].country_code
                acc = country_accum.get((ccode, bdate))
                if acc is None:
                    country_accum[(ccode, bdate)] = [
                        agg.tickets,
                        agg.sales_units,
                        agg.sales_net_eur,
                        agg.returns_units,
                        agg.returns_net_eur,
                    ]
                else:
                    acc[0] += agg.tickets
                    acc[1] += agg.sales_units
                    acc[2] += agg.sales_net_eur
                    acc[3] += agg.returns_units
                    acc[4] += agg.returns_net_eur

            country_days: dict[tuple[str, str], StoreDayAggregate] = {
                key: StoreDayAggregate(
                    tickets=vals[0],
                    sales_units=vals[1],
                    sales_net_local=Decimal("0"),
                    sales_net_eur=vals[2],
                    returns_units=vals[3],
                    returns_net_local=Decimal("0"),
                    returns_net_eur=vals[4],
                )
                for key, vals in country_accum.items()
            }

            # 4. Ventas diarias por pais y modelo (con familia actual desde GOLD.DIM_PRODUCT)
            cur.execute(
                """
                SELECT
                    COALESCE(st.COUNTRY_CODE, LEFT(f.STORE_CODE, 2)) AS COUNTRY_CODE,
                    f.BUSINESS_DATE,
                    COALESCE(p.MODEL_CODE, SPLIT_PART(f.SKU, '-', 1)) AS MODEL_CODE,
                    MAX(COALESCE(p.MODEL_NAME, SPLIT_PART(f.SKU, '-', 1))) AS MODEL_NAME,
                    MAX(COALESCE(p.FAMILY, f.FAMILY)) AS CURRENT_FAMILY,
                    COALESCE(SUM(f.QUANTITY), 0) AS UNITS,
                    COALESCE(SUM(f.NET_AMOUNT_EUR), 0) AS SALES_NET_EUR
                FROM GOLD.V_SALES_LINES f
                LEFT JOIN GOLD.DIM_STORE st ON f.STORE_CODE = st.STORE_CODE
                LEFT JOIN GOLD.DIM_PRODUCT p ON f.SKU = p.SKU
                WHERE f.LINE_TYPE = 'SALE'
                GROUP BY 1, 2, 3
                """
            )

            models: dict[str, ModelCatalogRecord] = {}
            country_day_models: dict[tuple[str, str], list[tuple[str, int, Decimal]]] = {}

            for ccode_raw, bdate_raw, mcode_raw, mname_raw, fam_raw, units_raw, eur_raw in cur.fetchall():
                ccode = str(ccode_raw).upper()
                bdate = bdate_raw.isoformat() if isinstance(bdate_raw, date) else str(bdate_raw)
                mcode = str(mcode_raw)
                if mcode not in models:
                    models[mcode] = ModelCatalogRecord(
                        model_code=mcode,
                        model_name=str(mname_raw or mcode),
                        family=str(fam_raw or "UNKNOWN"),
                    )
                country_day_models.setdefault((ccode, bdate), []).append(
                    (mcode, int(units_raw or 0), _dec(eur_raw))
                )

            print(
                f"Snapshot analitico cargado: tiendas={len(stores)}, "
                f"store_days={len(store_days)}, modelos={len(models)}, "
                f"last_business_date={last_bdate_str}"
            )
            return AnalyticsSnapshot(
                last_business_date=last_bdate_str,
                loaded_at=loaded_at_str,
                altered_marker=altered_dt,
                stores=stores,
                store_days=store_days,
                country_days=country_days,
                models=models,
                country_day_models=country_day_models,
            )
        finally:
            conn.close()
