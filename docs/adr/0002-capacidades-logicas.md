# 0002. A aplicação pede capacidades lógicas; o mapeamento para modelos físicos mora no gateway

- Status: aceita
- Data: 2026-12-19
- Nível: solução

## Contexto

Na v1 o nome do modelo físico está no código (`config.py`: `CLASSIFICATION_MODEL = "gpt-fake-large"` etc.) e o provider está implícito em qual função cada feature chama (`call_openai` / `call_anthropic`). Trocar por um modelo mais barato exigiu rebuild e deploy (dor 4 do diagnóstico). Os modelos large dos dois providers são equivalentes (mesma saída); os mini são mais baratos e piores em pelo menos uma tarefa.

## Opções consideradas

1. Nome do modelo físico em variável de ambiente da aplicação: tira do código, mas a aplicação ainda sabe qual provider e qual modelo usa, e trocar exige reiniciar a aplicação.
2. Um nome lógico genérico por tamanho (`large`, `small`): mistura as features; trocar o modelo de uma muda todas.
3. **Um nome lógico por capacidade de negócio**, com destinos internos de fallback.

## Decisão

Opção 3. Cada feature conhece só o nome da sua capacidade (constante `CAPABILITY` no próprio módulo da feature). O gateway mapeia:

| capacidade (usada pela app) | feature | primário | fallback técnico (`-alt`) | modelo fraco (`-weak`) |
|---|---|---|---|---|
| `ticket-classifier` | F1 | `openai/gpt-fake-large` | `anthropic/claude-fake-large` | `openai/gpt-fake-mini` |
| `reply-writer` | F2 | `anthropic/claude-fake-large` | `openai/gpt-fake-large` | `anthropic/claude-fake-mini` |
| `topic-summarizer` | F3 | `anthropic/claude-fake-large` | `openai/gpt-fake-large` | `anthropic/claude-fake-mini` |
| `order-extractor` | F4 | `openai/gpt-fake-large` | `anthropic/claude-fake-large` | — (ADR 0005) |

O primário de cada capacidade preserva o provider da v1 (o comportamento fixado pela suíte não muda). Os destinos `-alt` e `-weak` são internos ao gateway: a chave da aplicação só tem permissão para os quatro nomes primários (`gateway/keys.json`), e o fallback do gateway os alcança mesmo assim.

## Consequências

- Trocar o modelo de uma capacidade = editar uma linha de `gateway/config.yaml` e `docker compose restart gateway` (roteiro no README). A aplicação não é reconstruída nem reiniciada.
- Preços por token vão junto com o modelo na configuração (âncoras YAML `x-openai-large` etc.); quem troca o modelo troca a âncora inteira, e o orçamento continua correto.
- O nome lógico vira contrato entre a aplicação e a plataforma: renomear uma capacidade exige mudar os dois lados.

## Evidência

Trocando `ticket-classifier` para `*anthropic-large` e reiniciando só o gateway, a próxima classificação aparece em `/admin/calls` como `anthropic / claude-fake-large / classify`, e o `StartedAt` do container `app` não muda (verificado em 2026-12-20).
