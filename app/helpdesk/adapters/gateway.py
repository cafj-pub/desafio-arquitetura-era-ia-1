"""Único ponto da aplicação que fala com o AI Gateway (API OpenAI-compatível do LiteLLM).

Retry e fallback moram no gateway (ADR 0004); aqui o SDK roda com max_retries=0 para não
multiplicar tentativas, e cada chamada carrega o timeout explícito da feature.
"""
from collections.abc import Iterator

from openai import APIError, OpenAI, Timeout

from ..ports import LanguageModel, ModelUnavailable

MAX_OUTPUT_TOKENS = 2000
CONNECT_TIMEOUT = 2.0

class GatewayLanguageModel(LanguageModel):
    def __init__(self, base_url: str, api_key: str):
        self._client = OpenAI(base_url=f"{base_url}/v1", api_key=api_key, max_retries=0)

    def _request(self, capability: str, task: str, content: str, timeout: float, stream: bool):
        return self._client.chat.completions.create(
            model=capability,
            max_tokens=MAX_OUTPUT_TOKENS,
            messages=[{"role": "user", "content": f"TASK: {task}\n{content}"}],
            stream=stream,
            timeout=Timeout(timeout, connect=CONNECT_TIMEOUT),
        )

    def complete(self, capability: str, task: str, content: str, timeout: float) -> str:
        try:
            response = self._request(capability, task, content, timeout, stream=False)
        except APIError as e:
            raise ModelUnavailable(_reason(capability, e)) from e
        return response.choices[0].message.content

    def stream(self, capability: str, task: str, content: str, timeout: float) -> Iterator[str]:
        try:
            for event in self._request(capability, task, content, timeout, stream=True):
                if event.choices and event.choices[0].delta.content:
                    yield event.choices[0].delta.content
        except APIError as e:
            raise ModelUnavailable(_reason(capability, e)) from e

def _reason(capability: str, error: APIError) -> str:
    status = getattr(error, "status_code", None)
    kind = f"HTTP {status}" if status else type(error).__name__
    return f"capacidade {capability} indisponível no gateway ({kind})"
