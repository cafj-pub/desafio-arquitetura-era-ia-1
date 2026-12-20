"""Requisitos de experiência (requisito 6), com o provider em modo normal."""
import time

from conftest import TICKET, read_sse, wait_job


def test_f1_sincrono_em_ate_3s(api, provider):
    start = time.monotonic()
    r = api.post("/tickets/classification", json=TICKET)
    assert r.status_code == 200
    assert time.monotonic() - start <= 3
    assert r.json() == {"ticket_id": "TK-00042", "category": "delivery", "priority": "high"}


def test_f2_primeiro_trecho_em_ate_1_5s_e_antes_da_metade(api, provider):
    start = time.monotonic()
    with api.stream("POST", "/tickets/reply-suggestion", json=TICKET) as r:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        events = read_sse(r)
    total = time.monotonic() - start
    first = events[0][0]
    assert events[0][1] == "message" and events[0][2]["chunk"]
    assert first <= 1.5
    assert first < total / 2
    assert events[-1][1:] == ("end", {"ticket_id": "TK-00042"})


def test_f3_aceita_o_mes_em_ate_1s_e_entrega_5000(api, provider):
    start = time.monotonic()
    r = api.post("/reports/topics", json={"start": "2026-08-01", "end": "2026-08-31"})
    assert time.monotonic() - start <= 1
    assert r.status_code == 202
    assert r.headers["location"].startswith("/reports/topics/status/")
    assert r.headers["retry-after"]
    final, _ = wait_job(api, r.headers["location"], limit_s=180)
    assert final.status_code == 303
    report = api.get(final.headers["location"])
    assert report.status_code == 200
    assert report.json()["total_tickets"] == 5000
    topics_calls = [c for c in provider.calls() if c["task"] == "topics" and c["status"] == 200]
    assert len(topics_calls) == 34  # 5.000 tickets / 150 por lote
