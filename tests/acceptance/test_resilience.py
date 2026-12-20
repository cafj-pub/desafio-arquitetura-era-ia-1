"""Fallback técnico, fallback com modelo fraco, timeout e erro no meio do stream (requisito 5)."""
import time

import pytest

from conftest import TICKET, read_sse, wait_job

# capacidade -> (rota, tarefa, provider primário, modelo primário, provider alternativo)
CAPABILITIES = {
    "ticket-classifier": ("/tickets/classification", "classify", "openai", "gpt-fake-large", "anthropic"),
    "order-extractor": ("/tickets/extraction", "extract", "openai", "gpt-fake-large", "anthropic"),
    "reply-writer": ("/tickets/reply-suggestion", "suggest", "anthropic", "claude-fake-large", "openai"),
}
MAX_ATTEMPTS_PER_DESTINATION = 2  # declarado no README


@pytest.mark.parametrize("capability", CAPABILITIES)
def test_primario_em_500_cai_no_outro_provider(api, provider, capability):
    route, task, primary, model, other = CAPABILITIES[capability]
    provider.fail(primary, "error_500", model)
    with api.stream("POST", route, json=TICKET) as r:
        assert r.status_code == 200
        r.read()
    calls = [c for c in provider.calls() if c["task"] == task]
    on_primary = [c for c in calls if c["provider"] == primary]
    assert 1 <= len(on_primary) <= MAX_ATTEMPTS_PER_DESTINATION
    assert all(c["status"] == 500 for c in on_primary)
    assert calls[-1]["provider"] == other and calls[-1]["model"].endswith("-large")
    assert calls[-1]["status"] == 200


def test_f3_primario_em_500_cai_no_outro_provider(api, provider):
    provider.fail("anthropic", "error_500", "claude-fake-large")
    r = api.post("/reports/topics", json={"start": "2026-08-01", "end": "2026-08-01"})
    final, _ = wait_job(api, r.headers["location"], limit_s=60)
    assert final.status_code == 303
    calls = [c for c in provider.calls() if c["task"] == "topics"]
    assert [c["provider"] for c in calls] == ["anthropic", "anthropic", "openai"]
    assert calls[-1]["model"] == "gpt-fake-large" and calls[-1]["status"] == 200


def both_large_down(provider):
    provider.fail("openai", "error_500", "gpt-fake-large")
    provider.fail("anthropic", "error_500", "claude-fake-large")


def test_sem_large_f1_responde_com_mini(api, provider):
    both_large_down(provider)
    r = api.post("/tickets/classification", json=TICKET)
    assert r.status_code == 200
    assert r.json() == {"ticket_id": "TK-00042", "category": "delivery", "priority": "high"}
    assert provider.calls()[-1]["model"] == "gpt-fake-mini"


def test_sem_large_f2_responde_com_mini(api, provider):
    both_large_down(provider)
    with api.stream("POST", "/tickets/reply-suggestion", json=TICKET) as r:
        assert r.status_code == 200
        events = read_sse(r)
    assert events[-1][1] == "end"
    text = "".join(e[2]["chunk"] for e in events if e[1] == "message")
    assert 0 < len(text) < 1500  # o mini escreve ~1.000 caracteres; o large, ~2.400
    assert provider.calls()[-1]["model"] == "claude-fake-mini"


def test_sem_large_f3_responde_com_mini(api, provider):
    both_large_down(provider)
    r = api.post("/reports/topics", json={"start": "2026-08-01", "end": "2026-08-01"})
    final, _ = wait_job(api, r.headers["location"], limit_s=60)
    assert final.status_code == 303
    assert api.get(final.headers["location"]).json()["total_tickets"] == 137
    assert provider.calls()[-1]["model"] == "claude-fake-mini"


def test_sem_large_f4_falha_explicitamente(api, provider):
    both_large_down(provider)
    r = api.post("/tickets/extraction", json=TICKET)
    assert r.status_code == 503
    assert "order-extractor" in r.json()["detail"]
    assert not any("mini" in c["model"] for c in provider.calls())


def test_f3_com_os_dois_providers_fora_falha_com_motivo_em_60s(api, provider):
    provider.fail("openai", "error_500")
    provider.fail("anthropic", "error_500")
    r = api.post("/reports/topics", json={"start": "2026-08-01", "end": "2026-08-31"})
    assert r.status_code == 202
    final, elapsed = wait_job(api, r.headers["location"], limit_s=60)
    assert final.status_code == 200
    assert final.json()["state"] == "failed"
    assert final.json()["reason"]
    assert elapsed <= 60


def test_f1_com_primario_travado_responde_em_15s(api, provider):
    provider.fail("openai", "timeout", "gpt-fake-large")
    start = time.monotonic()
    r = api.post("/tickets/classification", json=TICKET)
    assert time.monotonic() - start <= 15
    assert r.status_code in (200, 503)
    assert r.status_code != 504


def test_f2_erro_no_meio_do_stream_vira_evento_error(api, provider):
    provider.fail("anthropic", "midstream_error", "claude-fake-large")
    with api.stream("POST", "/tickets/reply-suggestion", json=TICKET) as r:
        assert r.status_code == 200
        events = read_sse(r)
    assert events[0][1] == "message"
    assert events[-1][1:] == ("error", {"ticket_id": "TK-00042", "message": "A geração foi interrompida"})
