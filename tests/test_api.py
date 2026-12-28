"""
Tests unitarios de la Serving API (Hito 4) usando un snapshot aislado en memoria.
Verifica DTOs, relleno de calendario (has_data: false), returns_rate, desempate de
productos top y respuestas de error RFC 7807 (application/problem+json).
"""
from __future__ import annotations

from decimal import Decimal

from fastapi.testclient import TestClient

from src.api.app import create_app
from src.api.repository import (
    AnalyticsSnapshot,
    GoldAnalyticsRepository,
    ModelCatalogRecord,
    StoreDayAggregate,
    StoreMasterRecord,
)


def _make_test_client() -> TestClient:
    repo = GoldAnalyticsRepository()
    snap = AnalyticsSnapshot(
        last_business_date="2026-10-03",
        loaded_at="2026-10-04T02:00:00Z",
        stores={
            "ES-MAD-001": StoreMasterRecord("ES-MAD-001", "ES", "EUR", "IBERIA-CENTRO"),
            "ES-ZAZ-001": StoreMasterRecord("ES-ZAZ-001", "ES", "EUR", "IBERIA-ESTE"),
            "MX-MEX-001": StoreMasterRecord("MX-MEX-001", "MX", "MXN", "LATAM-MX"),
        },
        store_days={
            (
                "ES-MAD-001",
                "2026-10-01",
            ): StoreDayAggregate(
                tickets=10,
                sales_units=20,
                sales_net_local=Decimal("500.555"),
                sales_net_eur=Decimal("500.555"),
                returns_units=2,
                returns_net_local=Decimal("45.10"),
                returns_net_eur=Decimal("45.10"),
            ),
            (
                "ES-MAD-001",
                "2026-10-03",
            ): StoreDayAggregate(
                tickets=5,
                sales_units=10,
                sales_net_local=Decimal("250.00"),
                sales_net_eur=Decimal("250.00"),
                returns_units=1,
                returns_net_local=Decimal("25.00"),
                returns_net_eur=Decimal("25.00"),
            ),
        },
        country_days={
            (
                "ES",
                "2026-10-01",
            ): StoreDayAggregate(
                tickets=10,
                sales_units=20,
                sales_net_local=Decimal("0"),
                sales_net_eur=Decimal("500.555"),
                returns_units=2,
                returns_net_local=Decimal("0"),
                returns_net_eur=Decimal("45.10"),
            ),
            (
                "ES",
                "2026-10-03",
            ): StoreDayAggregate(
                tickets=5,
                sales_units=10,
                sales_net_local=Decimal("0"),
                sales_net_eur=Decimal("250.00"),
                returns_units=1,
                returns_net_local=Decimal("0"),
                returns_net_eur=Decimal("25.00"),
            ),
        },
        models={
            "200100": ModelCatalogRecord("200100", "ABRIGO LANA", "ABRIGOS"),
            "100500": ModelCatalogRecord("100500", "CAMISA OXFORD", "CAMISAS"),
            "300900": ModelCatalogRecord("300900", "PANTALON CHINO", "PANTALONES"),
        },
        country_day_models={
            ("ES", "2026-10-01"): [
                ("200100", 5, Decimal("300.00")),
                ("100500", 10, Decimal("300.00")),
            ],
            ("ES", "2026-10-03"): [
                ("300900", 8, Decimal("450.00")),
            ],
        },
    )
    repo.set_snapshot(snap)
    return TestClient(create_app(repository=repo))


def test_daily_kpis_fills_missing_days_and_rounds():
    client = _make_test_client()
    resp = client.get("/v1/kpis/daily", params={"country": "ES", "from": "2026-10-01", "to": "2026-10-03"})
    assert resp.status_code == 200
    body = resp.json()

    assert body["country"] == "ES"
    assert body["currency"] == "EUR"
    assert body["from"] == "2026-10-01"
    assert body["to"] == "2026-10-03"
    assert len(body["days"]) == 3

    # 2026-10-01 con datos
    assert body["days"][0] == {
        "date": "2026-10-01",
        "has_data": True,
        "tickets": 10,
        "sales_units": 20,
        "sales_net_eur": 500.56,
        "returns_net_eur": 45.1,
    }
    # 2026-10-02 sin actividad -> has_data: false y ceros
    assert body["days"][1] == {
        "date": "2026-10-02",
        "has_data": False,
        "tickets": 0,
        "sales_units": 0,
        "sales_net_eur": 0.0,
        "returns_net_eur": 0.0,
    }
    assert body["totals"] == {
        "tickets": 15,
        "sales_units": 30,
        "sales_net_eur": 750.56,
        "returns_net_eur": 70.1,
    }


def test_store_kpis_returns_rate_and_zero_sales_null():
    client = _make_test_client()

    # Tienda con actividad: returns_rate = 3 / 30 = 0.1
    r1 = client.get("/v1/stores/ES-MAD-001/kpis", params={"from": "2026-10-01", "to": "2026-10-03"})
    assert r1.status_code == 200
    b1 = r1.json()
    assert b1["store_code"] == "ES-MAD-001"
    assert b1["region"] == "IBERIA-CENTRO"
    assert b1["totals"]["returns_rate"] == 0.1

    # Tienda real pero sin ventas aun en esas fechas -> 200 OK y returns_rate: null
    r2 = client.get("/v1/stores/ES-ZAZ-001/kpis", params={"from": "2026-10-01", "to": "2026-10-02"})
    assert r2.status_code == 200
    b2 = r2.json()
    assert all(d["has_data"] is False for d in b2["days"])
    assert b2["totals"]["returns_rate"] is None


def test_top_products_sorting_and_tiebreak():
    client = _make_test_client()
    resp = client.get(
        "/v1/products/top",
        params={"country": "ES", "from": "2026-10-01", "to": "2026-10-03", "limit": 3},
    )
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert len(items) == 3

    # 1º: 300900 (450.00 EUR). Empate a 300.00 EUR entre 100500 y 200100 -> gana 100500 por model_code ASC
    assert [it["model_code"] for it in items] == ["300900", "100500", "200100"]
    assert [it["rank"] for it in items] == [1, 2, 3]


def test_freshness_and_problem_details_errors():
    client = _make_test_client()

    fresh = client.get("/v1/meta/freshness")
    assert fresh.status_code == 200
    assert fresh.json() == {
        "last_business_date": "2026-10-03",
        "loaded_at": "2026-10-04T02:00:00Z",
    }

    # 404 tienda inexistente -> Problem Details
    r404 = client.get("/v1/stores/ZZ-NOPE-999/kpis", params={"from": "2026-10-01", "to": "2026-10-03"})
    assert r404.status_code == 404
    assert "application/problem+json" in r404.headers["content-type"]
    assert {"title", "status"} <= set(r404.json().keys())
    assert r404.json()["status"] == 404

    # 400 from > to
    r400_order = client.get("/v1/kpis/daily", params={"country": "ES", "from": "2026-10-10", "to": "2026-10-01"})
    assert r400_order.status_code == 400
    assert "application/problem+json" in r400_order.headers["content-type"]

    # 400 rango > 92 dias
    r400_span = client.get("/v1/kpis/daily", params={"country": "ES", "from": "2026-01-01", "to": "2026-05-01"})
    assert r400_span.status_code == 400

    # 400 pais desconocido y limit fuera de rango
    assert client.get("/v1/kpis/daily", params={"country": "IT", "from": "2026-10-01", "to": "2026-10-02"}).status_code == 400
    assert client.get("/v1/products/top", params={"country": "ES", "from": "2026-10-01", "to": "2026-10-02", "limit": 99}).status_code == 400
    assert client.get("/v1/products/top", params={"country": "ES", "from": "2026-10-01", "to": "2026-10-02", "limit": "abc"}).status_code == 400
