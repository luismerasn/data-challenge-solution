"""
Capa de servicios de dominio de la API.
Aplica todas las reglas de negocio de contracts/serving-api.yaml y traduce los agregados
internos del repositorio a DTOs publicos de respuesta.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from src.api.dtos import (
    CountryDailyKpisDTO,
    CountryDayDTO,
    CountryTotalsDTO,
    FreshnessDTO,
    StoreDayDTO,
    StoreKpisDTO,
    StoreListDTO,
    StoreSummaryDTO,
    StoreTotalsDTO,
    TopProductItemDTO,
    TopProductsDTO,
)
from src.api.exceptions import InvalidParameterError, StoreNotFoundError
from src.api.repository import GoldAnalyticsRepository

VALID_COUNTRIES = frozenset({"ES", "FR", "MX", "PT", "GB"})
MAX_RANGE_DAYS = 92


def _round_2(val: Decimal) -> float:
    return float(val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _round_4(val: Decimal) -> float:
    return float(val.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))


def _parse_iso_date(raw: Optional[str], param_name: str) -> date:
    if not raw or not isinstance(raw, str) or len(raw) != 10:
        raise InvalidParameterError(f"El parametro '{param_name}' debe tener formato YYYY-MM-DD.")
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise InvalidParameterError(f"Fecha invalida en '{param_name}': {raw}.") from exc


def validate_country(country: Optional[str]) -> str:
    if not country or country not in VALID_COUNTRIES:
        allowed = ", ".join(sorted(VALID_COUNTRIES))
        raise InvalidParameterError(f"Pais '{country}' no soportado. Valores permitidos: {allowed}.")
    return country


def validate_date_range(from_str: Optional[str], to_str: Optional[str]) -> tuple[date, date]:
    d_from = _parse_iso_date(from_str, "from")
    d_to = _parse_iso_date(to_str, "to")
    if d_from > d_to:
        raise InvalidParameterError(f"El parametro 'from' ({from_str}) no puede ser posterior a 'to' ({to_str}).")
    span = (d_to - d_from).days + 1
    if span > MAX_RANGE_DAYS:
        raise InvalidParameterError(
            f"El rango solicitado ({span} dias) supera el maximo permitido de {MAX_RANGE_DAYS} dias."
        )
    return d_from, d_to


def validate_limit(limit: Optional[int]) -> int:
    if limit is None:
        return 10
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1 or limit > 50:
        raise InvalidParameterError("El parametro 'limit' debe ser un entero entre 1 y 50.")
    return limit


class KpiService:
    """Servicio de negocio desacoplado de HTTP (reutilizable por FastAPI y futuro MCP)."""

    def __init__(self, repository: GoldAnalyticsRepository) -> None:
        self.repository = repository

    def get_daily_kpis(self, country: str, from_str: str, to_str: str) -> CountryDailyKpisDTO:
        ccode = validate_country(country)
        d_from, d_to = validate_date_range(from_str, to_str)
        snap = self.repository.get_snapshot()

        days_out: list[CountryDayDTO] = []
        tot_tickets = 0
        tot_sales_units = 0
        tot_sales_eur = Decimal("0")
        tot_returns_eur = Decimal("0")

        cur = d_from
        while cur <= d_to:
            d_iso = cur.isoformat()
            agg = snap.country_days.get((ccode, d_iso))
            if agg is None:
                days_out.append(
                    CountryDayDTO(
                        date=d_iso,
                        has_data=False,
                        tickets=0,
                        sales_units=0,
                        sales_net_eur=0.0,
                        returns_net_eur=0.0,
                    )
                )
            else:
                tot_tickets += agg.tickets
                tot_sales_units += agg.sales_units
                tot_sales_eur += agg.sales_net_eur
                tot_returns_eur += agg.returns_net_eur
                days_out.append(
                    CountryDayDTO(
                        date=d_iso,
                        has_data=True,
                        tickets=agg.tickets,
                        sales_units=agg.sales_units,
                        sales_net_eur=_round_2(agg.sales_net_eur),
                        returns_net_eur=_round_2(agg.returns_net_eur),
                    )
                )
            cur += timedelta(days=1)

        return CountryDailyKpisDTO(
            country=ccode,
            currency="EUR",
            from_date=d_from.isoformat(),
            to_date=d_to.isoformat(),
            days=days_out,
            totals=CountryTotalsDTO(
                tickets=tot_tickets,
                sales_units=tot_sales_units,
                sales_net_eur=_round_2(tot_sales_eur),
                returns_net_eur=_round_2(tot_returns_eur),
            ),
        )

    def get_store_kpis(self, store_code: str, from_str: str, to_str: str) -> StoreKpisDTO:
        d_from, d_to = validate_date_range(from_str, to_str)
        snap = self.repository.get_snapshot()

        store = snap.stores.get(store_code)
        if store is None:
            raise StoreNotFoundError(store_code)

        days_out: list[StoreDayDTO] = []
        tot_tickets = 0
        tot_sales_units = 0
        tot_sales_local = Decimal("0")
        tot_sales_eur = Decimal("0")
        tot_returns_units = 0
        tot_returns_local = Decimal("0")

        cur = d_from
        while cur <= d_to:
            d_iso = cur.isoformat()
            agg = snap.store_days.get((store_code, d_iso))
            if agg is None:
                days_out.append(
                    StoreDayDTO(
                        date=d_iso,
                        has_data=False,
                        tickets=0,
                        sales_units=0,
                        sales_net_local=0.0,
                        sales_net_eur=0.0,
                        returns_units=0,
                        returns_net_local=0.0,
                    )
                )
            else:
                tot_tickets += agg.tickets
                tot_sales_units += agg.sales_units
                tot_sales_local += agg.sales_net_local
                tot_sales_eur += agg.sales_net_eur
                tot_returns_units += agg.returns_units
                tot_returns_local += agg.returns_net_local
                days_out.append(
                    StoreDayDTO(
                        date=d_iso,
                        has_data=True,
                        tickets=agg.tickets,
                        sales_units=agg.sales_units,
                        sales_net_local=_round_2(agg.sales_net_local),
                        sales_net_eur=_round_2(agg.sales_net_eur),
                        returns_units=agg.returns_units,
                        returns_net_local=_round_2(agg.returns_net_local),
                    )
                )
            cur += timedelta(days=1)

        returns_rate: Optional[float] = (
            _round_4(Decimal(tot_returns_units) / Decimal(tot_sales_units))
            if tot_sales_units > 0
            else None
        )

        return StoreKpisDTO(
            store_code=store.store_code,
            country_code=store.country_code,
            currency=store.currency,
            region=store.region,
            from_date=d_from.isoformat(),
            to_date=d_to.isoformat(),
            days=days_out,
            totals=StoreTotalsDTO(
                tickets=tot_tickets,
                sales_units=tot_sales_units,
                sales_net_local=_round_2(tot_sales_local),
                sales_net_eur=_round_2(tot_sales_eur),
                returns_units=tot_returns_units,
                returns_net_local=_round_2(tot_returns_local),
                returns_rate=returns_rate,
            ),
        )

    def get_top_products(
        self, country: str, from_str: str, to_str: str, limit: Optional[int] = 10
    ) -> TopProductsDTO:
        ccode = validate_country(country)
        d_from, d_to = validate_date_range(from_str, to_str)
        top_n = validate_limit(limit)
        snap = self.repository.get_snapshot()

        units_by_model: dict[str, int] = {}
        eur_by_model: dict[str, Decimal] = {}

        cur = d_from
        while cur <= d_to:
            d_iso = cur.isoformat()
            for mcode, u, eur in snap.country_day_models.get((ccode, d_iso), ()):
                units_by_model[mcode] = units_by_model.get(mcode, 0) + u
                eur_by_model[mcode] = eur_by_model.get(mcode, Decimal("0")) + eur
            cur += timedelta(days=1)

        # Ordenar por sales_net_eur (2 decimales) DESC, desempate exacto DESC, y model_code ASC
        ranked_codes = sorted(
            eur_by_model.keys(),
            key=lambda mc: (-_round_2(eur_by_model[mc]), -eur_by_model[mc], mc),
        )[:top_n]

        items: list[TopProductItemDTO] = []
        for idx, mcode in enumerate(ranked_codes, start=1):
            meta = snap.models.get(mcode)
            items.append(
                TopProductItemDTO(
                    rank=idx,
                    model_code=mcode,
                    model_name=meta.model_name if meta else mcode,
                    family=meta.family if meta else "UNKNOWN",
                    units=units_by_model[mcode],
                    sales_net_eur=_round_2(eur_by_model[mcode]),
                )
            )

        return TopProductsDTO(
            country=ccode,
            from_date=d_from.isoformat(),
            to_date=d_to.isoformat(),
            items=items,
        )

    def get_freshness(self) -> FreshnessDTO:
        snap = self.repository.get_snapshot()
        return FreshnessDTO(
            last_business_date=snap.last_business_date,
            loaded_at=snap.loaded_at,
        )

    def list_stores(self, country: Optional[str] = None) -> StoreListDTO:
        ccode = validate_country(country) if country is not None else None
        snap = self.repository.get_snapshot()
        records = [
            st
            for st in snap.stores.values()
            if ccode is None or st.country_code == ccode
        ]
        records.sort(key=lambda s: s.store_code)
        return StoreListDTO(
            items=[
                StoreSummaryDTO(
                    store_code=st.store_code,
                    country_code=st.country_code,
                    currency=st.currency,
                    region=st.region,
                )
                for st in records
            ]
        )

