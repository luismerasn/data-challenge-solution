"""
Estado temporal (Point-in-Time) en memoria para el enriquecimiento en tiempo real:
- Sincronizacion incremental HTTP con /v1/clock, /v1/stores/snapshot y /v1/fx-rates.
- Historial versionado en memoria para catalogo (catalog.products), tiendas y divisas.
"""
from __future__ import annotations

import bisect
import json
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional

import pytz
import requests

from src.config import config


def parse_utc_timestamp(ts_str: str) -> datetime:
    """Convierte una cadena ISO-8601 UTC en un objeto datetime consciente de zona UTC."""
    cleaned = ts_str.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class ReferenceState:
    """Mantiene las lineas de tiempo de tiendas, productos y tipos de cambio."""

    def __init__(self, base_url: Optional[str] = None, api_key: Optional[str] = None) -> None:
        self.base_url = (base_url or config.SOURCE_BASE_URL).rstrip("/")
        self.api_key = api_key or config.SOURCE_API_KEY
        self.session = requests.Session()
        self.session.headers.update({"X-API-Key": self.api_key})

        # Reloj del sistema origen
        self.last_synced_as_of: Optional[date] = None
        self.period_start: Optional[date] = None
        self.period_end: Optional[date] = None
        self.last_store_date_synced: Optional[date] = None
        self._last_clock_poll_mono: float = 0.0

        # Tiendas: store_code -> (lista ordenada de fechas ISO, lista paralela de dicts)
        self._stores_raw: dict[str, dict[str, dict[str, Any]]] = {}
        self._stores_index: dict[str, tuple[list[str], list[dict[str, Any]]]] = {}
        self._tz_cache: dict[str, Any] = {"UTC": pytz.UTC}

        # Tipos de cambio: currency -> (lista ordenada de fechas ISO, lista paralela de floats)
        self._fx_raw: dict[str, dict[str, float]] = {}
        self._fx_index: dict[str, tuple[list[str], list[float]]] = {}

        # Catalogo: sku -> dict[(epoch_ts, seq) -> (family, list_price_eur)] + indice ordenado
        self._catalog_raw: dict[str, dict[tuple[float, int], tuple[str, float]]] = {}
        self._catalog_index: dict[str, tuple[list[float], list[tuple[str, float]]]] = {}
        self._dirty_skus: set[str] = set()

        # Contadores de diagnostico
        self.catalog_events_applied: int = 0
        self.catalog_events_malformed: int = 0

    def _get_timezone(self, tz_name: str):
        tz = self._tz_cache.get(tz_name)
        if tz is None:
            try:
                tz = pytz.timezone(tz_name)
            except Exception:
                tz = pytz.UTC
            self._tz_cache[tz_name] = tz
        return tz

    def _http_get_json(self, path: str, params: Optional[dict[str, Any]] = None,
                       max_retries: int = 7, allow_404: bool = False) -> Optional[ Any ]:
        url = f"{self.base_url}{path}"
        for attempt in range(max_retries):
            try:
                resp = self.session.get(url, params=params, timeout=15)
                if resp.status_code == 404 and allow_404:
                    return None
                if resp.status_code == 429:
                    retry_after = float(resp.headers.get("Retry-After", "1.0"))
                    time.sleep(max(retry_after, 0.5))
                    continue
                if resp.status_code in (500, 502, 503, 504):
                    time.sleep(min(0.25 * (2 ** attempt), 4.0))
                    continue
                resp.raise_for_status()
                return resp.json()
            except requests.RequestException:
                if attempt == max_retries - 1:
                    raise
                time.sleep(min(0.25 * (2 ** attempt), 4.0))
        return None

    def sync_http(self, force: bool = False) -> bool:
        """Sincroniza incrementalmente tiendas y tipos de cambio hasta el reloj actual del origen.
        Devuelve True si el reloj avanzo y se descargaron datos nuevos."""
        clock = self._http_get_json("/v1/clock")
        if not clock:
            return False

        as_of = date.fromisoformat(clock["as_of"])
        p_start = date.fromisoformat(clock["period_start"])
        p_end = date.fromisoformat(clock["period_end"])
        self.period_start = p_start
        self.period_end = p_end
        self._last_clock_poll_mono = time.monotonic()

        if not force and self.last_synced_as_of is not None and as_of <= self.last_synced_as_of:
            return False

        # 1. Tipos de cambio publicados (una sola llamada trae todo el rango publicado)
        fx_list = self._http_get_json("/v1/fx-rates", allow_404=True) or []
        for entry in fx_list:
            rate_date = str(entry.get("date", ""))
            rates = entry.get("rates") or {}
            if not rate_date:
                continue
            for ccy, val in rates.items():
                ccy_up = str(ccy).upper()
                try:
                    rate_num = float(val)
                except (TypeError, ValueError):
                    continue
                if rate_num > 0:
                    self._fx_raw.setdefault(ccy_up, {})[rate_date] = rate_num

        for ccy_up, by_date in self._fx_raw.items():
            sorted_dates = sorted(by_date.keys())
            self._fx_index[ccy_up] = (sorted_dates, [by_date[d] for d in sorted_dates])

        # 2. Snapshots diarios de tiendas publicados (d < as_of)
        last_published = min(p_end, as_of - timedelta(days=1))
        if self.last_store_date_synced is None or force:
            cur_date = p_start
        else:
            cur_date = self.last_store_date_synced + timedelta(days=1)

        updated_stores: set[str] = set()
        while cur_date <= last_published:
            snap = self._http_get_json(
                "/v1/stores/snapshot",
                params={"date": cur_date.isoformat()},
                allow_404=True,
            )
            if snap and isinstance(snap.get("stores"), list):
                d_iso = cur_date.isoformat()
                for st in snap["stores"]:
                    code = st.get("store_code")
                    if not code:
                        continue
                    self._stores_raw.setdefault(code, {})[d_iso] = st
                    if st.get("timezone"):
                        self._get_timezone(st["timezone"])
                    updated_stores.add(code)
            self.last_store_date_synced = cur_date
            cur_date += timedelta(days=1)
            # Ritmo controlado (< 16 req/s) para no disparar el rate limit de 20 req/s en cargas iniciales
            if cur_date <= last_published:
                time.sleep(0.06)

        for code in updated_stores:
            by_date = self._stores_raw[code]
            sorted_dates = sorted(by_date.keys())
            self._stores_index[code] = (sorted_dates, [by_date[d] for d in sorted_dates])

        self.last_synced_as_of = as_of
        return True

    def maybe_refresh_clock(self, min_interval_s: float = 1.0) -> bool:
        """Comprueba /v1/clock como maximo cada min_interval_s segundos y sincroniza si avanzo."""
        now = time.monotonic()
        if now - self._last_clock_poll_mono < min_interval_s:
            return False
        try:
            return self.sync_http(force=False)
        except Exception as exc:
            print(f"Aviso consultando /v1/clock: {exc}")
            return False

    def upsert_store_snapshot(self, snapshot_date: str, store_info: dict[str, Any]) -> None:
        """Metodo auxiliar (util para tests) que registra manualmente el estado de una tienda."""
        code = store_info["store_code"]
        self._stores_raw.setdefault(code, {})[snapshot_date] = store_info
        if store_info.get("timezone"):
            self._get_timezone(store_info["timezone"])
        by_date = self._stores_raw[code]
        sorted_dates = sorted(by_date.keys())
        self._stores_index[code] = (sorted_dates, [by_date[d] for d in sorted_dates])

    def upsert_fx_rate(self, rate_date: str, currency: str, rate_to_eur: float) -> None:
        """Metodo auxiliar (util para tests) que registra manualmente un tipo de cambio."""
        ccy = currency.upper()
        self._fx_raw.setdefault(ccy, {})[rate_date] = float(rate_to_eur)
        by_date = self._fx_raw[ccy]
        sorted_dates = sorted(by_date.keys())
        self._fx_index[ccy] = (sorted_dates, [by_date[d] for d in sorted_dates])

    def apply_catalog_event(self, raw_bytes: bytes) -> bool:
        """Procesa un mensaje crudo de catalog.products e incorpora su version al historial en memoria."""
        try:
            payload = json.loads(raw_bytes.decode("utf-8"))
            if isinstance(payload, dict) and "publish_date" in payload and "value" in payload:
                inner = payload["value"]
                event = json.loads(inner) if isinstance(inner, str) else inner
            else:
                event = payload
            if not isinstance(event, dict):
                self.catalog_events_malformed += 1
                return False
        except Exception:
            self.catalog_events_malformed += 1
            return False

        op = str(event.get("op") or "I").upper()
        after = event.get("after")
        sku = event.get("sku") or (after.get("sku") if isinstance(after, dict) else None)
        if not sku:
            self.catalog_events_malformed += 1
            return False

        # En descatalogaciones (op == 'D', after == None), conservamos las versiones previas
        # para poder seguir enriqueciendo devoluciones posteriores con su familia y tarifa historicas.
        if op == "D" or not isinstance(after, dict):
            self.catalog_events_applied += 1
            return True

        changed_str = event.get("changed_at") or event.get("updated_at") or "1970-01-01T00:00:00Z"
        try:
            epoch_ts = parse_utc_timestamp(str(changed_str)).timestamp()
        except Exception:
            epoch_ts = 0.0

        seq = int(event.get("seq") or 0)
        family = str(after.get("family") or "UNKNOWN")
        try:
            list_price_eur = float(after.get("list_price_eur") or 0.0)
        except (TypeError, ValueError):
            list_price_eur = 0.0

        self._catalog_raw.setdefault(str(sku), {})[(epoch_ts, seq)] = (family, list_price_eur)
        self._dirty_skus.add(str(sku))
        self.catalog_events_applied += 1
        return True

    def flush_catalog_index(self) -> None:
        """Reconstruye los indices de busqueda binaria solo para los SKUs modificados en el ultimo lote."""
        if not self._dirty_skus:
            return
        for sku in self._dirty_skus:
            versions_map = self._catalog_raw[sku]
            sorted_keys = sorted(versions_map.keys())
            epochs = [k[0] for k in sorted_keys]
            vals = [versions_map[k] for k in sorted_keys]
            self._catalog_index[sku] = (epochs, vals)
        self._dirty_skus.clear()

    def resolve_store_and_business_date(
        self, store_code: str, event_dt_utc: datetime
    ) -> tuple[str, str, Optional[str]]:
        """Devuelve (business_date_iso, region, currency) vigentes en el momento de la venta."""
        # Si llega una tienda nueva o una fecha mas reciente que el ultimo sync HTTP, refrescamos reloj
        if (
            store_code not in self._stores_index
            or (self.last_store_date_synced is not None and event_dt_utc.date() > self.last_store_date_synced)
        ):
            self.maybe_refresh_clock(min_interval_s=0.5)

        entry = self._stores_index.get(store_code)
        if not entry:
            return event_dt_utc.date().isoformat(), "UNKNOWN", None

        dates, snapshots = entry
        # Usamos la zona horaria de la tienda para calcular la fecha local de negocio
        tz_name = snapshots[-1].get("timezone") or "UTC"
        local_dt = event_dt_utc.astimezone(self._get_timezone(tz_name))
        business_date = local_dt.date().isoformat()

        # Busqueda Point-in-Time: ultimo snapshot con date <= business_date
        idx = bisect.bisect_right(dates, business_date) - 1
        if idx < 0:
            idx = 0
        chosen = snapshots[idx]

        # Si el timezone cambio historicamente, recalculamos business_date con ese snapshot
        chosen_tz = chosen.get("timezone") or tz_name
        if chosen_tz != tz_name:
            business_date = event_dt_utc.astimezone(self._get_timezone(chosen_tz)).date().isoformat()
            idx = bisect.bisect_right(dates, business_date) - 1
            if idx < 0:
                idx = 0
            chosen = snapshots[idx]

        region = str(chosen.get("region") or "UNKNOWN")
        currency = chosen.get("currency")
        return business_date, region, str(currency).upper() if currency else None

    def resolve_product(self, sku: str, event_epoch: float) -> tuple[str, float]:
        """Devuelve (family, list_price_eur) vigentes en el instante event_epoch."""
        if sku in self._dirty_skus:
            self.flush_catalog_index()

        entry = self._catalog_index.get(sku)
        if not entry:
            return "UNKNOWN", 0.0

        epochs, vals = entry
        idx = bisect.bisect_right(epochs, event_epoch) - 1
        if idx < 0:
            idx = 0
        return vals[idx]

    def resolve_fx_rate(self, currency: str, business_date: str) -> float:
        """Devuelve las unidades de divisa por 1 EUR vigentes en business_date (incluye fines de semana)."""
        ccy = currency.upper()
        if ccy == "EUR":
            return 1.0

        if self.last_store_date_synced is not None and business_date > self.last_store_date_synced.isoformat():
            self.maybe_refresh_clock(min_interval_s=0.5)

        entry = self._fx_index.get(ccy)
        if not entry:
            return 1.0

        dates, rates = entry
        idx = bisect.bisect_right(dates, business_date) - 1
        if idx < 0:
            idx = 0
        return rates[idx]
