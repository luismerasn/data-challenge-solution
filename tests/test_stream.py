"""
Tests unitarios del motor de enriquecimiento en tiempo real (Hito 3).
Valida cumplimiento del contrato sales-enriched.schema.json, zonas horarias,
SCD2 en tiendas y catalogo, FX en fin de semana, devoluciones y anomalias.
"""
from __future__ import annotations

import json
from pathlib import Path

from src.stream.enricher import TicketEnricher
from src.stream.state import ReferenceState

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "contracts" / "sales-enriched.schema.json"
REQUIRED_FIELDS = set(json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))["required"])


def _build_sample_state() -> ReferenceState:
    state = ReferenceState(base_url="http://localhost:3001", api_key="de-test-2026")

    # Tienda MX con zona America/Mexico_City (UTC-6)
    state.upsert_store_snapshot(
        "2026-10-01",
        {
            "store_code": "MX-MEX-003",
            "currency": "MXN",
            "timezone": "America/Mexico_City",
            "region": "LATAM-NORTE",
        },
    )

    # Tienda ES que cambia de region el 2026-10-19
    state.upsert_store_snapshot(
        "2026-10-01",
        {
            "store_code": "ES-VLC-001",
            "currency": "EUR",
            "timezone": "Europe/Madrid",
            "region": "IBERIA-SUR",
        },
    )
    state.upsert_store_snapshot(
        "2026-10-19",
        {
            "store_code": "ES-VLC-001",
            "currency": "EUR",
            "timezone": "Europe/Madrid",
            "region": "IBERIA-ESTE",
        },
    )

    # Tipos de cambio: viernes 2026-10-02 (sin publicacion sabado 03 ni domingo 04) y lunes 2026-10-05
    state.upsert_fx_rate("2026-10-02", "MXN", 20.00)
    state.upsert_fx_rate("2026-10-05", "MXN", 25.00)

    # Producto con alta inicial, rebaja el 2026-10-19 y descatalogacion el 2026-11-05
    state.apply_catalog_event(
        json.dumps(
            {
                "seq": 1,
                "op": "I",
                "changed_at": "2026-08-01T00:00:00Z",
                "sku": "SKU-001",
                "after": {"sku": "SKU-001", "family": "CAMISAS", "list_price_eur": "49.95"},
            }
        ).encode("utf-8")
    )
    state.apply_catalog_event(
        json.dumps(
            {
                "seq": 2,
                "op": "U",
                "changed_at": "2026-10-19T06:00:00Z",
                "sku": "SKU-001",
                "after": {"sku": "SKU-001", "family": "SOBRECAMISAS", "list_price_eur": "29.95"},
            }
        ).encode("utf-8")
    )
    state.apply_catalog_event(
        json.dumps(
            {
                "seq": 3,
                "op": "D",
                "changed_at": "2026-11-05T04:00:00Z",
                "sku": "SKU-001",
                "after": None,
            }
        ).encode("utf-8")
    )
    state.flush_catalog_index()
    return state


def test_timezone_weekend_fx_and_contract_fields():
    state = _build_sample_state()
    enricher = TicketEnricher(state)

    # 2026-10-04T03:30:00Z en Ciudad de Mexico (UTC-6) sigue siendo sabado 2026-10-03 (21:30 local).
    # El FX vigente el sabado 2026-10-03 es el del viernes 2026-10-02 (20.00 MXN/EUR).
    ticket = {
        "ticket_id": "MX-MEX-003-20261003-00001",
        "version": 1,
        "ticket_type": "SALE",
        "store_code": "MX-MEX-003",
        "ts": "2026-10-04T03:30:00Z",
        "currency": "MXN",
        "lines": [
            {"line_no": 1, "sku": "SKU-001", "qty": 2, "net_amount": 400.0},
        ],
    }

    out = enricher.process_raw_ticket(json.dumps(ticket).encode("utf-8"))
    assert len(out) == 1
    key, val = out[0]

    assert key == "MX-MEX-003-20261003-00001-1"
    assert REQUIRED_FIELDS <= set(val.keys())
    assert val["business_date"] == "2026-10-03"
    assert val["line_type"] == "SALE"
    assert val["channel"] == "STORE"
    assert val["region"] == "LATAM-NORTE"
    assert val["family"] == "CAMISAS"
    assert val["list_price_eur"] == 49.95
    assert val["quantity"] == 2
    assert val["net_amount_local"] == 400.0
    assert val["net_amount_eur"] == 20.0
    assert val["event_ts"] == "2026-10-04T03:30:00Z"


def test_scd2_point_in_time_and_discontinued_return():
    state = _build_sample_state()
    enricher = TicketEnricher(state)

    # Venta antes de la reorganizacion y rebaja (10 de octubre)
    t_before = {
        "ticket_id": "ES-VLC-001-20261010-00010",
        "version": 1,
        "ticket_type": "SALE",
        "channel": "ONLINE",
        "store_code": "ES-VLC-001",
        "ts": "2026-10-10T12:00:00Z",
        "currency": "EUR",
        "lines": [{"line_no": 1, "sku": "SKU-001", "qty": 1, "net_amount": 41.28}],
    }
    _, v_before = enricher.process_raw_ticket(json.dumps(t_before).encode("utf-8"))[0]
    assert v_before["region"] == "IBERIA-SUR"
    assert v_before["family"] == "CAMISAS"
    assert v_before["list_price_eur"] == 49.95
    assert v_before["channel"] == "ONLINE"

    # Devolucion despues de la descatalogacion (10 de noviembre): valores en positivo e historico conservado
    t_return = {
        "ticket_id": "ES-VLC-001-20261110-00099",
        "version": 1,
        "ticket_type": "RETURN",
        "store_code": "ES-VLC-001",
        "ts": "2026-11-10T17:00:00Z",
        "currency": "EUR",
        "lines": [{"line_no": 1, "sku": "SKU-001", "qty": -1, "net_amount": -24.75}],
    }
    _, v_ret = enricher.process_raw_ticket(json.dumps(t_return).encode("utf-8"))[0]
    assert v_ret["line_type"] == "RETURN"
    assert v_ret["region"] == "IBERIA-ESTE"
    assert v_ret["family"] == "SOBRECAMISAS"
    assert v_ret["list_price_eur"] == 29.95
    assert v_ret["quantity"] == 1
    assert v_ret["net_amount_local"] == 24.75
    assert v_ret["net_amount_eur"] == 24.75


def test_version_dedup_out_of_order_and_anomalies():
    state = _build_sample_state()
    enricher = TicketEnricher(state)

    # 1. JSON truncado (poison pill) -> no lanza excepcion
    assert enricher.process_raw_ticket(b'{"ticket_id":"BROKEN","lines":[') == []
    assert enricher.malformed_skipped == 1

    # 2. Evento HEARTBEAT -> se ignora limpiamente
    hb = json.dumps({"type": "HEARTBEAT", "store_code": "ES-VLC-001", "ts": "2026-10-12T18:22:00Z"}).encode("utf-8")
    assert enricher.process_raw_ticket(hb) == []
    assert enricher.heartbeats_skipped == 1

    # 3. Ticket v1 -> se publica
    t_v1 = {
        "ticket_id": "ES-VLC-001-20261001-00050",
        "version": 1,
        "ticket_type": "SALE",
        "store_code": "ES-VLC-001",
        "ts": "2026-10-01T10:00:00Z",
        "currency": "EUR",
        "lines": [{"line_no": 1, "sku": "SKU-001", "qty": 1, "net_amount": 35.0}],
    }
    res_v1 = enricher.process_raw_ticket(json.dumps(t_v1).encode("utf-8"))
    assert len(res_v1) == 1
    assert res_v1[0][1]["net_amount_local"] == 35.0

    # 4. Duplicado exacto de v1 -> se omite
    assert enricher.process_raw_ticket(json.dumps(t_v1).encode("utf-8")) == []

    # 5. Actualizacion v2 -> se vuelve a publicar con la misma clave TICKET_ID-LINE_NO
    t_v2 = {**t_v1, "version": 2, "lines": [{"line_no": 1, "sku": "SKU-001", "qty": 1, "net_amount": 41.28}]}
    res_v2 = enricher.process_raw_ticket(json.dumps(t_v2).encode("utf-8"))
    assert len(res_v2) == 1
    assert res_v2[0][0] == "ES-VLC-001-20261001-00050-1"
    assert res_v2[0][1]["net_amount_local"] == 41.28

    # 6. Reentrega tardia de v1 despues de v2 -> se descarta para no sobrescribir v2
    assert enricher.process_raw_ticket(json.dumps(t_v1).encode("utf-8")) == []
    assert enricher.duplicates_or_stale_skipped == 2

    # 7. Terminal ficticio inexistente en maestro de tiendas (XX-TST-999) y lineas con qty=0 -> se excluyen
    t_fake_store = {
        "ticket_id": "XX-TST-999-20261001-00001",
        "version": 1,
        "ticket_type": "SALE",
        "store_code": "XX-TST-999",
        "ts": "2026-10-01T10:00:00Z",
        "currency": "EUR",
        "lines": [{"line_no": 1, "sku": "SKU-001", "qty": 1, "net_amount": 35.0}],
    }
    assert enricher.process_raw_ticket(json.dumps(t_fake_store).encode("utf-8")) == []

    t_zero_qty = {
        "ticket_id": "ES-VLC-001-20261001-00099",
        "version": 1,
        "ticket_type": "SALE",
        "store_code": "ES-VLC-001",
        "ts": "2026-10-01T11:00:00Z",
        "currency": "EUR",
        "lines": [
            {"line_no": 1, "sku": "SKU-001", "qty": 0, "net_amount": 0.0},
            {"line_no": 2, "sku": "SKU-001", "qty": 2, "net_amount": 70.0},
        ],
    }
    res_zero = enricher.process_raw_ticket(json.dumps(t_zero_qty).encode("utf-8"))
    assert len(res_zero) == 1
    assert res_zero[0][1]["line_no"] == 2
    assert res_zero[0][1]["quantity"] == 2

