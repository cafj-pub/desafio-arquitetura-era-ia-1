"""Testes de aceite da main: os critérios do desafio, provocados pelo provider simulado.

Tudo pela borda (localhost:8000); /admin do provider-fake é o instrumento de prova.
Cada teste começa com o provider em modo normal e o registro de chamadas vazio.
"""
import json
import os
import time

import httpx
import pytest

BASE_URL = os.environ.get("HELPDESK_URL", "http://localhost:8000")
PROVIDER_URL = os.environ.get("PROVIDER_URL", "http://localhost:8090")
GATEWAY_URL = os.environ.get("GATEWAY_URL", "http://localhost:4000")
TICKET = {"ticket_id": "TK-00042", "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente"}


class Provider:
    def __init__(self):
        self.http = httpx.Client(base_url=PROVIDER_URL, timeout=10)

    def reset(self):
        self.http.post("/admin/reset").raise_for_status()

    def fail(self, provider, mode, model=None):
        body = {"provider": provider, "mode": mode} | ({"model": model} if model else {})
        self.http.post("/admin/failures", json=body).raise_for_status()

    def calls(self):
        """Chamadas da mais antiga para a mais recente."""
        return list(reversed(self.http.get("/admin/calls", params={"last": 5000}).json()))


@pytest.fixture
def provider():
    p = Provider()
    p.reset()
    yield p
    p.reset()


@pytest.fixture(scope="session")
def api():
    with httpx.Client(base_url=BASE_URL, timeout=90) as client:
        yield client


def read_sse(response):
    """Lista de (instante relativo, evento, dados)."""
    start, events, event = time.monotonic(), [], "message"
    for line in response.iter_lines():
        if line.startswith("event: "):
            event = line[len("event: "):]
        elif line.startswith("data: "):
            events.append((time.monotonic() - start, event, json.loads(line[len("data: "):])))
            event = "message"
    return events


def wait_job(api, location, limit_s):
    """Faz polling até 303 ou failed. Devolve (resposta final, segundos)."""
    start = time.monotonic()
    while time.monotonic() - start < limit_s:
        r = api.get(location, follow_redirects=False)
        assert r.status_code in (200, 303), r.text
        if r.status_code == 303 or r.json()["state"] == "failed":
            return r, time.monotonic() - start
        time.sleep(1)
    raise AssertionError(f"tarefa não terminou em {limit_s} s")
