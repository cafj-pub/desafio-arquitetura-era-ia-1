from conftest import golden

ROUTE = "/tickets/reply-suggestion"


def test_sugere_resposta(api):
    r = api.post(ROUTE, json={"ticket_id": "TK-00042",
                              "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    assert r.json() == golden("suggestion_TK-00042.json")


def test_ticket_id_vazio_e_recusado(api):
    r = api.post(ROUTE, json={"ticket_id": "", "text": "Meu pedido não chegou"})
    assert r.status_code == 422
    erro = r.json()["detail"][0]
    assert erro["type"] == "string_too_short"
    assert erro["loc"] == ["body", "ticket_id"]
