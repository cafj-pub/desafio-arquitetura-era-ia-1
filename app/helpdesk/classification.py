import json

from fastapi import HTTPException

from .ports import LanguageModel
from .schemas import Classification, TicketInput

# Capacidade lógica: o modelo físico por trás dela é decidido no gateway.
CAPABILITY = "ticket-classifier"
# Síncrono: o cliente espera na tela (ADR 0003). Cobre a cadeia inteira do gateway
# (3 destinos x 3 s no pior caso) e fica abaixo dos 15 s exigidos.
TIMEOUT_S = 12

CATEGORIES = {"delivery", "payment", "exchange_return", "product_defect", "other"}
PRIORITIES = {"low", "medium", "high"}


def classify(ticket: TicketInput, model: LanguageModel) -> Classification:
    data = json.loads(model.complete(CAPABILITY, "classify", ticket.text, TIMEOUT_S))
    if data.get("category") not in CATEGORIES or data.get("priority") not in PRIORITIES:
        raise HTTPException(status_code=502, detail="Classificação fora dos valores permitidos")
    return Classification(ticket_id=ticket.ticket_id, **data)
