"""
Enriquecedor puro de eventos de venta (pos-a.tickets -> sales.enriched):
- Filtra mensajes corruptos (JSON truncado) y eventos de control (HEARTBEAT).
- Controla versiones por ticket_id para descartar duplicados y reentregas obsoletas (v1 tras v2).
- Enriquece cada linea con datos historicos de tienda, catalogo y tipo de cambio vigente.
"""
from __future__ import annotations

import json
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from src.stream.state import ReferenceState, parse_utc_timestamp


def _round_money(value: float) -> float:
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


class TicketEnricher:
    """Transforma mensajes crudos de pos-a.tickets en tuplas (key, payload_dict) para sales.enriched."""

    def __init__(self, state: ReferenceState) -> None:
        self.state = state
        self.seen_versions: dict[str, int] = {}

        # Contadores de observabilidad
        self.tickets_processed: int = 0
        self.lines_emitted: int = 0
        self.duplicates_or_stale_skipped: int = 0
        self.heartbeats_skipped: int = 0
        self.malformed_skipped: int = 0

    def register_existing_version(self, ticket_id: str, version: int = 1) -> None:
        """Registra una version previa conocida para un ticket (por ejemplo, al recuperar estado)."""
        if version > self.seen_versions.get(ticket_id, 0):
            self.seen_versions[ticket_id] = version

    def process_raw_ticket(self, raw_bytes: bytes) -> list[tuple[str, dict[str, Any]]]:
        """Procesa un mensaje crudo de Kafka y devuelve la lista de (clave, mensaje_enriquecido)."""
        try:
            decoded = json.loads(raw_bytes.decode("utf-8"))
            if isinstance(decoded, dict) and "publish_date" in decoded and "value" in decoded:
                inner = decoded["value"]
                ticket = json.loads(inner) if isinstance(inner, str) else inner
            else:
                ticket = decoded
        except Exception:
            self.malformed_skipped += 1
            return []

        if not isinstance(ticket, dict):
            self.malformed_skipped += 1
            return []

        # Mensajes de control (p. ej. HEARTBEAT)
        if ticket.get("type") == "HEARTBEAT" or ("ticket_id" not in ticket and "type" in ticket):
            self.heartbeats_skipped += 1
            return []

        ticket_id = ticket.get("ticket_id")
        store_code = ticket.get("store_code")
        ts_raw = ticket.get("ts")
        lines = ticket.get("lines")

        if not ticket_id or not store_code or not ts_raw or not isinstance(lines, list) or len(lines) == 0:
            self.malformed_skipped += 1
            return []

        ticket_id = str(ticket_id)
        store_code = str(store_code)
        event_ts = str(ts_raw)

        try:
            version = int(ticket.get("version") if ticket.get("version") is not None else 1)
        except (TypeError, ValueError):
            version = 1

        # Si ya procesamos esta misma version o una superior (ej. reentrega tardia de v1 tras v2), descartar
        prev_version = self.seen_versions.get(ticket_id, 0)
        if version <= prev_version:
            self.duplicates_or_stale_skipped += 1
            return []

        try:
            event_dt_utc = parse_utc_timestamp(event_ts)
            event_epoch = event_dt_utc.timestamp()
        except Exception:
            self.malformed_skipped += 1
            return []

        business_date, region, store_currency = self.state.resolve_store_and_business_date(
            store_code, event_dt_utc
        )
        if region == "UNKNOWN" and store_currency is None:
            # Excluir terminales ficticios de test (p. ej. XX-TST-999) inexistentes en el maestro de tiendas
            self.malformed_skipped += 1
            return []

        currency = str(ticket.get("currency") or store_currency or "EUR").upper()
        fx_rate = self.state.resolve_fx_rate(currency, business_date)

        raw_channel = str(ticket.get("channel") or "STORE").upper()
        channel = "ONLINE" if raw_channel == "ONLINE" else "STORE"
        ticket_type = str(ticket.get("ticket_type") or "SALE").upper()

        enriched_messages: list[tuple[str, dict[str, Any]]] = []
        try:
            for line in lines:
                if not isinstance(line, dict):
                    raise ValueError("Linea de ticket invalida")
                line_no = int(line["line_no"])
                sku = str(line["sku"])
                raw_qty = int(line["qty"])
                if raw_qty == 0:
                    continue
                raw_net = float(line["net_amount"])

                line_type = (
                    "RETURN"
                    if (ticket_type == "RETURN" or raw_qty < 0 or raw_net < 0)
                    else "SALE"
                )
                quantity = abs(raw_qty)
                net_amount_local = _round_money(abs(raw_net))

                family, list_price_eur = self.state.resolve_product(sku, event_epoch)
                list_price_clean = _round_money(list_price_eur)

                if currency == "EUR" or fx_rate <= 0:
                    net_amount_eur = net_amount_local
                else:
                    net_amount_eur = float(
                        (Decimal(str(net_amount_local)) / Decimal(str(fx_rate))).quantize(
                            Decimal("0.01"), rounding=ROUND_HALF_UP
                        )
                    )

                msg_key = f"{ticket_id}-{line_no}"
                msg_val = {
                    "ticket_id": ticket_id,
                    "line_no": line_no,
                    "line_type": line_type,
                    "business_date": business_date,
                    "store_code": store_code,
                    "region": region,
                    "sku": sku,
                    "family": family,
                    "list_price_eur": list_price_clean,
                    "channel": channel,
                    "quantity": quantity,
                    "net_amount_local": net_amount_local,
                    "currency": currency,
                    "net_amount_eur": net_amount_eur,
                    "event_ts": event_ts,
                }
                enriched_messages.append((msg_key, msg_val))
        except (KeyError, TypeError, ValueError):
            self.malformed_skipped += 1
            return []

        self.seen_versions[ticket_id] = version
        self.tickets_processed += 1
        self.lines_emitted += len(enriched_messages)
        return enriched_messages
