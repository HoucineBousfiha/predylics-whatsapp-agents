"""Tools exposed to the LLM. Each one is a thin wrapper over OrderService: the model decides
WHAT to do, the code does it. There is deliberately no "confirm" tool (see intents.py)."""

from __future__ import annotations

import json
import logging
from decimal import Decimal, InvalidOperation
from typing import Any

from app.ex1_orders.messages import render_error
from app.ex1_orders.orders import LineRequest, OrderError, OrderService, QuoteView
from app.ex1_orders.pricing import format_area, format_eur, to_cents
from app.ex1_orders.prompts import quote_summary

logger = logging.getLogger(__name__)

_LINE_SCHEMA = {
    "type": "object",
    "properties": {
        "ref": {"type": "string", "description": "Référence produit, ex. STD, HYD, MINI"},
        "pieces": {"type": "integer", "minimum": 1, "description": "Nombre de plaques"},
        "area_m2": {"type": "number", "exclusiveMinimum": 0, "description": "Surface en m²"},
    },
    "required": ["ref"],
}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "get_catalog",
        "description": "Liste les produits avec leur prix, la surface couverte par plaque et "
        "le stock disponible en temps réel.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "compute_quantity",
        "description": "Calcule le nombre de plaques et le prix pour une surface ou un nombre "
        "de pièces, et vérifie le stock. Ne crée pas de devis.",
        "input_schema": _LINE_SCHEMA,
    },
    {
        "name": "create_quote",
        "description": "Crée le devis du client (remplace le devis en cours) et l'envoie "
        "automatiquement au client. Donner pieces OU area_m2 pour chaque ligne.",
        "input_schema": {
            "type": "object",
            "properties": {"lines": {"type": "array", "items": _LINE_SCHEMA, "minItems": 1}},
            "required": ["lines"],
        },
    },
    {
        "name": "get_active_quote",
        "description": "Renvoie le devis en cours du client, s'il y en a un.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "cancel_quote",
        "description": "Annule le devis en cours, uniquement si le client le demande.",
        "input_schema": {"type": "object", "properties": {}},
    },
]


class ToolBox:
    """Executes tool calls for ONE customer during ONE agent turn."""

    def __init__(self, orders: OrderService, customer: str) -> None:
        self.orders = orders
        self.customer = customer
        self.created_quote: QuoteView | None = None
        self.calls: list[str] = []

    def run(self, name: str, args: dict[str, Any], tool_use_id: str) -> dict[str, Any]:
        self.calls.append(name)
        handler = getattr(self, f"_tool_{name}", None)
        try:
            if handler is None:
                raise ValueError(f"outil inconnu : {name}")
            result, is_error = handler(**(args or {})), False
        except OrderError as exc:
            result, is_error = {"error": render_error(exc)}, True
        except (TypeError, ValueError, InvalidOperation) as exc:
            result, is_error = {"error": f"arguments invalides : {exc}"}, True
        logger.info("tool %s(%s) -> %s", name, args, "error" if is_error else "ok")
        return {
            "type": "tool_result",
            "tool_use_id": tool_use_id,
            "content": json.dumps(result, ensure_ascii=False),
            "is_error": is_error,
        }

    # ---- tools

    def _tool_get_catalog(self) -> dict:
        return {
            "products": [
                {
                    "ref": p.ref,
                    "name": p.name,
                    "surface_m2": format_area(p.surface_m2),
                    "unit_price": format_eur(to_cents(p.unit_price)),
                    "stock": self.orders.stock_of(p.ref),
                }
                for p in self.orders.products.values()
            ]
        }

    def _tool_compute_quantity(self, ref: str, pieces=None, area_m2=None) -> dict:
        line = self.orders.price_line(_line_request(ref, pieces, area_m2))
        available = self.orders.stock_of(line.ref)
        return {
            "ref": line.ref,
            "plates": line.quantity,
            "total": format_eur(line.line_total_cents),
            "stock_available": available,
            "enough_stock": line.quantity <= available,
        }

    def _tool_create_quote(self, lines: list[dict]) -> dict:
        requests = [_line_request(**line) for line in lines]
        quote = self.orders.create_quote(self.customer, requests)
        self.created_quote = quote
        return {
            "quote": quote_summary(quote),
            "replaces": quote.replaces,
            "note": "Devis envoyé automatiquement au client. Ne le recopie pas.",
        }

    def _tool_get_active_quote(self) -> dict:
        return {"active_quote": quote_summary(self.orders.active_quote(self.customer))}

    def _tool_cancel_quote(self) -> dict:
        cancelled = self.orders.cancel_active_quote(self.customer)
        return {"cancelled": cancelled.number if cancelled else None}


def _line_request(ref: str, pieces=None, area_m2=None) -> LineRequest:
    if (pieces is None) == (area_m2 is None):
        raise ValueError("donner soit pieces, soit area_m2")
    return LineRequest(
        ref=str(ref).strip().upper(),
        pieces=int(pieces) if pieces is not None else None,
        area_m2=Decimal(str(area_m2)) if area_m2 is not None else None,
    )
