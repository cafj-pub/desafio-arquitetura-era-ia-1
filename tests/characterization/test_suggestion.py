"""F2 na main: o contrato mudou de síncrono para streaming SSE (ADR 0003).

O texto fixado na v1-coupled continua o mesmo: a concatenação dos trechos tem que ser
idêntica à sugestão que a versão síncrona devolvia (golden/suggestion_TK-00042.json).
"""
import json

from conftest import golden

ROUTE = "/tickets/reply-suggestion"


def read_sse(response):
    events, event = [], "message"
    for line in response.iter_lines():
        if line.startswith("event: "):
            event = line[len("event: "):]
        elif line.startswith("data: "):
            events.append((event, json.loads(line[len("data: "):])))
            event = "message"
    return events


def test_sugere_resposta_em_stream(api):
    body = {"ticket_id": "TK-00042", "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente"}
    with api.stream("POST", ROUTE, json=body) as r:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        events = read_sse(r)
    chunks = [data["chunk"] for name, data in events if name == "message"]
    assert len(chunks) > 1
    assert "".join(chunks) == golden("suggestion_TK-00042.json")["suggestion"]
    assert events[-1] == ("end", {"ticket_id": "TK-00042"})


def test_ticket_id_vazio_e_recusado(api):
    r = api.post(ROUTE, json={"ticket_id": "", "text": "Meu pedido não chegou"})
    assert r.status_code == 422
    erro = r.json()["detail"][0]
    assert erro["type"] == "string_too_short"
    assert erro["loc"] == ["body", "ticket_id"]
