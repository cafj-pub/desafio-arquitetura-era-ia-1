import pytest

ROUTE = "/tickets/classification"


@pytest.mark.parametrize("text, category, priority", [
    ("Meu pedido #481516 não chegou e já passou do prazo, urgente", "delivery", "high"),
    ("Fui cobrado duas vezes no cartão, quero estorno", "payment", "high"),
    ("Quero trocar o tênis de corrida por outro tamanho", "exchange_return", "medium"),
    ("O smartwatch parou de funcionar depois de uma semana", "product_defect", "medium"),
    ("Gostaria de saber se vocês têm loja física", "other", "low"),
])
def test_classifica_ticket(api, text, category, priority):
    r = api.post(ROUTE, json={"ticket_id": "TK-00042", "text": text})
    assert r.status_code == 200
    assert r.json() == {"ticket_id": "TK-00042", "category": category, "priority": priority}


def test_texto_vazio_e_recusado(api):
    r = api.post(ROUTE, json={"ticket_id": "TK-00042", "text": ""})
    assert r.status_code == 422
    erro = r.json()["detail"][0]
    assert erro["type"] == "string_too_short"
    assert erro["loc"] == ["body", "text"]


def test_sem_ticket_id_e_recusado(api):
    r = api.post(ROUTE, json={"text": "Meu pedido não chegou"})
    assert r.status_code == 422
    erro = r.json()["detail"][0]
    assert erro["type"] == "missing"
    assert erro["loc"] == ["body", "ticket_id"]
