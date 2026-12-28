"""
Capa de presentacion HTTP (Routers) en FastAPI.
Recibe parametros HTTP, delega en KpiService y serializa exclusivamente mediante DTOs.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query, Request

from src.api.dtos import (
    CountryDailyKpisDTO,
    FreshnessDTO,
    StoreKpisDTO,
    StoreListDTO,
    TopProductsDTO,
)
from src.api.services import KpiService

router = APIRouter()


def get_kpi_service(request: Request) -> KpiService:
    return request.app.state.kpi_service


@router.get("/health", include_in_schema=False)
def health(service: KpiService = Depends(get_kpi_service)) -> dict[str, str]:
    fresh = service.get_freshness()
    return {"status": "ok", "last_business_date": fresh.last_business_date}


@router.get(
    "/v1/kpis/daily",
    response_model=CountryDailyKpisDTO,
    response_model_by_alias=True,
    summary="KPIs diarios de un pais (en EUR)",
)
def get_daily_kpis(
    country: Optional[str] = Query(None, description="Codigo ISO del pais (ES, FR, MX, PT, GB)"),
    from_date: Optional[str] = Query(None, alias="from", description="Fecha inicio YYYY-MM-DD"),
    to_date: Optional[str] = Query(None, alias="to", description="Fecha fin YYYY-MM-DD"),
    service: KpiService = Depends(get_kpi_service),
) -> CountryDailyKpisDTO:
    return service.get_daily_kpis(country=country or "", from_str=from_date or "", to_str=to_date or "")


@router.get(
    "/v1/stores",
    response_model=StoreListDTO,
    summary="Listado de tiendas disponibles (util para selectores del dashboard)",
)
def list_stores(
    country: Optional[str] = Query(None, description="Filtro opcional por pais"),
    service: KpiService = Depends(get_kpi_service),
) -> StoreListDTO:
    return service.list_stores(country=country)


@router.get(
    "/v1/stores/{store_code}/kpis",
    response_model=StoreKpisDTO,
    response_model_by_alias=True,
    summary="KPIs diarios de una tienda (moneda local y EUR) y su tasa de devolucion",
)
def get_store_kpis(
    store_code: str,
    from_date: Optional[str] = Query(None, alias="from", description="Fecha inicio YYYY-MM-DD"),
    to_date: Optional[str] = Query(None, alias="to", description="Fecha fin YYYY-MM-DD"),
    service: KpiService = Depends(get_kpi_service),
) -> StoreKpisDTO:
    return service.get_store_kpis(store_code=store_code, from_str=from_date or "", to_str=to_date or "")


@router.get(
    "/v1/products/top",
    response_model=TopProductsDTO,
    response_model_by_alias=True,
    summary="Modelos mas vendidos de un pais (por ventas netas en EUR)",
)
def get_top_products(
    country: Optional[str] = Query(None, description="Codigo ISO del pais (ES, FR, MX, PT, GB)"),
    from_date: Optional[str] = Query(None, alias="from", description="Fecha inicio YYYY-MM-DD"),
    to_date: Optional[str] = Query(None, alias="to", description="Fecha fin YYYY-MM-DD"),
    limit: Optional[int] = Query(10, description="Maximo de modelos a devolver (1..50)"),
    service: KpiService = Depends(get_kpi_service),
) -> TopProductsDTO:
    return service.get_top_products(
        country=country or "",
        from_str=from_date or "",
        to_str=to_date or "",
        limit=limit,
    )


@router.get(
    "/v1/meta/freshness",
    response_model=FreshnessDTO,
    summary="Hasta que dia de negocio hay datos cargados y cuando fue la ultima carga",
)
def get_freshness(
    service: KpiService = Depends(get_kpi_service),
) -> FreshnessDTO:
    return service.get_freshness()
