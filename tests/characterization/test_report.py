from conftest import golden

ROUTE = "/reports/topics"


def test_relatorio_de_um_dia(api):
    # Um dia (137 tickets) cabe num lote e responde antes da paciência da borda.
    r = api.post(ROUTE, json={"start": "2026-08-01", "end": "2026-08-01"})
    assert r.status_code == 200
    assert r.json() == golden("topics_2026-08-01.json")


def test_periodo_invertido_e_recusado(api):
    r = api.post(ROUTE, json={"start": "2026-08-31", "end": "2026-08-01"})
    assert r.status_code == 422
    assert r.json() == {"detail": "A data inicial é posterior à data final"}


def test_data_invalida_e_recusada(api):
    r = api.post(ROUTE, json={"start": "ontem", "end": "2026-08-01"})
    assert r.status_code == 422
    erro = r.json()["detail"][0]
    assert erro["loc"] == ["body", "start"]
