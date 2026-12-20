# 0004. Timeouts explícitos e retry limitado com backoff, numa única camada (o gateway)

- Status: aceita
- Data: 2026-12-19
- Nível: software

## Contexto

Os SDKs da v1 usam os padrões: timeout de leitura de **600 s** e **2 retries** (confirmado em `openai._constants` e `anthropic._constants` dentro do container). Contra os 30 s da borda, isso significa que a aplicação nunca desiste antes do proxy. E retries em mais de um lugar se multiplicam: SDK (3 tentativas) × gateway × aplicação. Com `error_500`, o `/admin/calls` da v1 mostra 3 chamadas por requisição.

## Opções consideradas

1. Retry na aplicação (SDK) e fallback no gateway: tentativas se multiplicam e ninguém consegue declarar um máximo.
2. **Retry e fallback só no gateway; a aplicação com `max_retries=0` e timeout explícito por feature.**
3. Tudo na aplicação: devolveria ao código o conhecimento sobre providers que o gateway tirou.

## Decisão

Opção 2.

- **Gateway** (`gateway/config.yaml`): `num_retries: 1` com `retry_policy` por tipo de erro: `InternalServerError` e `RateLimitError` repetem 1 vez; `Timeout` **não** repete no mesmo destino (o orçamento de latência já foi gasto: a próxima tentativa vai para o fallback); erros 4xx de requisição/autenticação não repetem. Backoff exponencial do LiteLLM com jitter (`retry_after: 0.5` como mínimo; observado ~0,8 a 1,5 s entre tentativas). `litellm_settings.num_retries: 0` para não haver segunda camada. `disable_cooldowns: true`: circuit breaker está fora de escopo, e assim cada requisição percorre exatamente a cadeia declarada.
- **Timeout por tentativa no gateway:** 3 s para `ticket-classifier` e `order-extractor` (normal: ~1,1 s); 25 s total e 3 s de `stream_timeout` (silêncio entre bytes) para `reply-writer`; 20 s para `topic-summarizer` (normal: ~10 s por lote).
- **Aplicação** (`adapters/gateway.py`): SDK `openai` com `max_retries=0`; cada feature passa seu orçamento de latência (F1 12 s, F4 10 s, F2 12 s de silêncio, F3 45 s por lote), sempre maior que a cadeia do gateway e menor que a paciência da borda.

**Máximo de tentativas por destino** (declarado no README): 2 para falhas transitórias (`500`, `429`), 1 para timeout. Pior caso de F1 com timeout em todos os destinos: 3 + 3 + 3 = 9 s < 12 s (app) < 15 s (requisito) < 30 s (borda).

## Consequências

- O número de tentativas é previsível e conferível no `/admin/calls`.
- Um destino lento além do timeout é tratado como fora: com o primário em `slow` (×10), F1 cai no fallback técnico em vez de esperar.
- Ver a limitação de cancelamento do LiteLLM no ADR 0001.

## Evidência

Primário de F1 em `error_500` (provider-fake, `/admin/calls`): `openai gpt-fake-large 500` às 18:09:35.763, `openai gpt-fake-large 500` às 18:09:36.587 (backoff), `anthropic claude-fake-large 200` às 18:09:38.078. Primário em `timeout`: uma única tentativa no primário (`504` registrado pelo provider) e sucesso no fallback técnico ~3 s depois; resposta total ~4,2 s.
