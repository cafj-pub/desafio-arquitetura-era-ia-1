from collections.abc import Iterator

from .ports import LanguageModel
from .schemas import TicketInput

CAPABILITY = "reply-writer"
# Streaming (ADR 0003): silêncio máximo entre trechos. Antes do primeiro trecho o gateway
# pode percorrer a cadeia (3 destinos x 3 s), por isso o valor cobre 9 s com folga.
SILENCE_TIMEOUT_S = 12


def suggest(ticket: TicketInput, model: LanguageModel) -> Iterator[str]:
    """Trechos da sugestão de resposta, à medida que o modelo gera."""
    return model.stream(CAPABILITY, "suggest", ticket.text, SILENCE_TIMEOUT_S)
