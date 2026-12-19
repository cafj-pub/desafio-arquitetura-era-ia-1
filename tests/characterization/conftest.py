"""Testes de caracterização (Feathers): fixam o comportamento observado da v1-coupled.

Rodam contra a aplicação no compose, sempre pela borda (http://localhost:8000).
O provider simulado é determinístico, então o corpo das respostas é fixado por inteiro.
"""
import json
import os
from pathlib import Path

import httpx
import pytest

BASE_URL = os.environ.get("HELPDESK_URL", "http://localhost:8000")
PROVIDER_URL = os.environ.get("PROVIDER_URL", "http://localhost:8090")
GOLDEN = Path(__file__).parent / "golden"


@pytest.fixture(scope="session")
def api():
    with httpx.Client(base_url=BASE_URL, timeout=60) as client:
        yield client


@pytest.fixture(scope="session", autouse=True)
def provider_normal():
    """Garante o provider simulado no modo normal antes da suíte."""
    httpx.post(f"{PROVIDER_URL}/admin/reset", timeout=10).raise_for_status()


def golden(name: str):
    return json.loads((GOLDEN / name).read_text(encoding="utf-8"))
