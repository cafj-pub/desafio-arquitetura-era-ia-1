"""Portas da aplicação: o que as features precisam do mundo, sem saber quem entrega."""
from typing import Protocol


class LanguageModel(Protocol):
    """Pede uma capacidade lógica (ex.: "ticket-classifier"). Quem escolhe provider e
    modelo físico é a infraestrutura (o AI Gateway), nunca a feature."""

    def complete(self, capability: str, task: str, content: str) -> str: ...
