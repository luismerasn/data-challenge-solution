"""
DTOs (Data Transfer Objects) publicos de la API de servicios.
Aislan por completo el modelo fisico de Snowflake del contrato HTTP expuesto en serving-api.yaml.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class ProblemDetailDTO(BaseModel):
    """Formato estandar de error RFC 7807 (application/problem+json)."""

    type: str = "about:blank"
    title: str
    status: int
    detail: Optional[str] = None


class CountryDayDTO(BaseModel):
    date: str
    has_data: bool
    tickets: int
    sales_units: int
    sales_net_eur: float
    returns_net_eur: float


class CountryTotalsDTO(BaseModel):
    tickets: int
    sales_units: int
    sales_net_eur: float
    returns_net_eur: float


class CountryDailyKpisDTO(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    country: str
    currency: Literal["EUR"] = "EUR"
    from_date: str = Field(..., alias="from", serialization_alias="from")
    to_date: str = Field(..., alias="to", serialization_alias="to")
    days: list[CountryDayDTO]
    totals: CountryTotalsDTO


class StoreDayDTO(BaseModel):
    date: str
    has_data: bool
    tickets: int
    sales_units: int
    sales_net_local: float
    sales_net_eur: float
    returns_units: int
    returns_net_local: float


class StoreTotalsDTO(BaseModel):
    tickets: int
    sales_units: int
    sales_net_local: float
    sales_net_eur: float
    returns_units: int
    returns_net_local: float
    returns_rate: Optional[float] = None


class StoreKpisDTO(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    store_code: str
    country_code: str
    currency: str
    region: str
    from_date: str = Field(..., alias="from", serialization_alias="from")
    to_date: str = Field(..., alias="to", serialization_alias="to")
    days: list[StoreDayDTO]
    totals: StoreTotalsDTO


class TopProductItemDTO(BaseModel):
    rank: int
    model_code: str
    model_name: str
    family: str
    units: int
    sales_net_eur: float


class TopProductsDTO(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    country: str
    from_date: str = Field(..., alias="from", serialization_alias="from")
    to_date: str = Field(..., alias="to", serialization_alias="to")
    items: list[TopProductItemDTO]


class FreshnessDTO(BaseModel):
    last_business_date: str
    loaded_at: str


class StoreSummaryDTO(BaseModel):
    store_code: str
    country_code: str
    currency: str
    region: str


class StoreListDTO(BaseModel):
    items: list[StoreSummaryDTO]

