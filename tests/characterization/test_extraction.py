import pytest

ROUTE = "/tickets/extraction"


@pytest.mark.parametrize("text, order_number, product", [
    # A nota fiscal aparece antes do pedido: o campo certo é o do pedido.
    ("Tenho aqui a nota fiscal 530720. O fone de ouvido bluetooth veio quebrado, pedido #605065.",
     "#605065", "fone de ouvido bluetooth"),
    ("Quero trocar o pedido #605065", "#605065", None),
    ("Gostaria de saber se vocês têm loja física", None, None),
])
def test_extrai_dados_do_pedido(api, text, order_number, product):
    r = api.post(ROUTE, json={"ticket_id": "TK-00002", "text": text})
    assert r.status_code == 200
    assert r.json() == {"ticket_id": "TK-00002", "order_number": order_number, "product": product}


def test_texto_vazio_e_recusado(api):
    r = api.post(ROUTE, json={"ticket_id": "TK-00002", "text": ""})
    assert r.status_code == 422
    erro = r.json()["detail"][0]
    assert erro["type"] == "string_too_short"
    assert erro["loc"] == ["body", "text"]
