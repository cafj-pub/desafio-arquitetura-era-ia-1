"""F3 na main: o contrato mudou de síncrono para Asynchronous Request-Reply (ADR 0003).

O relatório fixado na v1-coupled continua o mesmo (golden/topics_2026-08-01.json); muda
só a forma de entrega: 202 + Location, polling no status, 303 para o resultado.
"""
import time

from conftest import golden

ROUTE = "/reports/topics"


def wait_report(api, location, limit_s=120):
    deadline = time.time() + limit_s
    while time.time() < deadline:
        r = api.get(location, follow_redirects=False)
        if r.status_code == 303:
            return r
        assert r.status_code == 200
        assert r.json()["state"] in {"pending", "running"}, r.json()
        time.sleep(1)
    raise AssertionError("relatório não ficou pronto")


def test_relatorio_de_um_dia(api):
    r = api.post(ROUTE, json={"start": "2026-08-01", "end": "2026-08-01"})
    assert r.status_code == 202
    assert r.headers["retry-after"] == "5"
    status = wait_report(api, r.headers["location"])
    result = api.get(status.headers["location"])
    assert result.status_code == 200
    assert result.json() == golden("topics_2026-08-01.json")


def test_periodo_invertido_e_recusado(api):
    r = api.post(ROUTE, json={"start": "2026-08-31", "end": "2026-08-01"})
    assert r.status_code == 422
    assert r.json() == {"detail": "A data inicial é posterior à data final"}


def test_data_invalida_e_recusada(api):
    r = api.post(ROUTE, json={"start": "ontem", "end": "2026-08-01"})
    assert r.status_code == 422
    erro = r.json()["detail"][0]
    assert erro["loc"] == ["body", "start"]


def test_relatorio_inexistente(api):
    assert api.get(f"{ROUTE}/status/nao-existe").status_code == 404
