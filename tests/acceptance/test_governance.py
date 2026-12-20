"""Governança no gateway (ADR 0006): recusas acontecem antes de chegar ao provider."""
import httpx

from conftest import GATEWAY_URL

TASKS = {"reply-writer": "suggest", "ticket-classifier": "classify"}


def ask(key, model):
    body = {"model": model, "max_tokens": 2000,
            "messages": [{"role": "user", "content": f"TASK: {TASKS[model]}\nMeu pedido não chegou"}]}
    return httpx.post(f"{GATEWAY_URL}/v1/chat/completions", headers={"Authorization": f"Bearer {key}"},
                      json=body, timeout=60)


def test_chave_sem_orcamento_e_recusada_sem_chamar_o_provider(provider):
    statuses = [ask("sk-helpdesk-sandbox-0001", "reply-writer").status_code for _ in range(3)]
    # A primeira pode passar (se o orçamento ainda não tiver sido gasto); as seguintes, não.
    assert statuses[1:] == [429, 429] or statuses == [429, 429, 429]
    assert len(provider.calls()) == statuses.count(200)
    r = ask("sk-helpdesk-sandbox-0001", "reply-writer")
    assert r.json()["error"]["type"] == "budget_exceeded"


def test_chave_com_limite_de_requisicoes_e_recusada_sem_chamar_o_provider(provider):
    statuses = [ask("sk-parceiro-0001", "ticket-classifier").status_code for _ in range(4)]
    assert 429 in statuses
    assert len(provider.calls()) == statuses.count(200) <= 2
