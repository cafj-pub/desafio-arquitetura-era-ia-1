"""Portas da aplicação: o que as features precisam do mundo, sem saber quem entrega."""
from collections.abc import Callable, Iterator
from datetime import date
from typing import Any, Protocol


class ModelUnavailable(Exception):
    """O gateway não entregou a capacidade: primário e fallbacks esgotados, orçamento de
    latência estourado, chave recusada ou geração interrompida no meio."""


class LanguageModel(Protocol):
    """Pede uma capacidade lógica (ex.: "ticket-classifier"). Quem escolhe provider e
    modelo físico, com retry e fallback, é a infraestrutura (o AI Gateway), nunca a feature.
    `timeout` é o orçamento de latência da feature, em segundos. Falhas viram ModelUnavailable."""

    def complete(self, capability: str, task: str, content: str, timeout: float) -> str: ...

    def stream(self, capability: str, task: str, content: str, timeout: float) -> Iterator[str]:
        """Trechos do texto à medida que são gerados. `timeout` é o silêncio máximo entre trechos."""
        ...


class TicketRepository(Protocol):
    """Fonte dos tickets do helpdesk."""

    def in_period(self, start: date, end: date) -> list[dict]: ...


Progress = Callable[[int, int], None]


class JobRunner(Protocol):
    """Executa trabalho fora da requisição HTTP (Asynchronous Request-Reply)."""

    def submit(self, work: Callable[[Progress], Any]) -> str: ...

    def get(self, job_id: str) -> dict | None:
        """{"state": pending|running|done|failed, "progress": "n/total", "reason": str|None,
        "result": dict|None}, ou None se o id não existe."""
        ...
