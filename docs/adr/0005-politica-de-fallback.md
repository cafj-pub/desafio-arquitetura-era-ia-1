# 0005. Política de fallback: técnico em todas as capacidades; modelo fraco só onde a resposta pior ainda serve

- Status: aceita
- Data: 2026-12-19
- Nível: solução

## Contexto

Na última instabilidade de um provider, metade do helpdesk parou: na v1 cada feature está presa a um provider (diagnóstico, dor 3). Os modelos large dos dois providers são equivalentes (mesma saída para a mesma entrada); os mini são mais rápidos e baratos, e piores. Antes de decidir, cada tarefa foi chamada nos dois tamanhos, direto no provider-fake:

| tarefa | large | mini | divergência em `data/tickets.jsonl` (5.000 tickets) |
|---|---|---|---|
| `classify` | `{"category": "product_defect", "priority": "medium"}` (TK-00002) | idêntico | **0** de 5.000 |
| `topics` | lote de 150 tickets | idêntico (comparação byte a byte) | nenhuma |
| `suggest` | 2.451 caracteres (TK-00002) | 1.099 caracteres, mesma abertura e mesmo tom | mais curta, ainda utilizável |
| `extract` | `{"order_number": "#605065", ...}` (TK-00002) | `{"order_number": "#530720", ...}`: **pegou a nota fiscal** | campo errado em **1.533** de 5.000 (30,7%): 717 números de pedido trocados, 953 produtos perdidos |

A pergunta não é "o gateway consegue fazer fallback?", é "uma resposta pior é melhor que nenhuma resposta, para quem consome esta feature?".

## Opções consideradas

1. Só fallback técnico (large do outro provider) em todas as capacidades; sem modelo fraco.
2. Fallback técnico e modelo fraco em todas.
3. **Fallback técnico em todas; modelo fraco decidido feature por feature, pela evidência acima.**

## Decisão

Opção 3. Ordem da cadeia no gateway: primário → `-alt` (large do outro provider) → `-weak` (mini), cada destino com até 2 tentativas em falhas transitórias (ADR 0004).

### F1 Classificar ticket: aceita modelo fraco

O mini produz a mesma classificação em 5.000 de 5.000 tickets. Para o cliente esperando a confirmação, a resposta do mini é a mesma resposta. Sem nenhum large: **200** com a classificação do `gpt-fake-mini`.

### F2 Sugerir resposta: aceita modelo fraco

O mini escreve uma sugestão mais curta (~1.000 caracteres contra ~2.400), com a mesma abertura e os mesmos passos principais. Quem consome é um atendente que **revisa e edita** antes de enviar: um rascunho mais curto é melhor que uma tela vazia. Sem nenhum large: **200** em stream com o texto do `claude-fake-mini`. O fallback só acontece **antes do primeiro trecho**; se o erro vier no meio do stream, o cliente recebe o evento `error` (o LiteLLM só troca de destino no meio do stream se nada foi gerado ainda, e emendar o texto de outro modelo no meio da frase confundiria o atendente).

### F3 Relatório de temas: aceita modelo fraco

O mini devolve exatamente a mesma contagem de temas. Sem nenhum large: **303 → 200** com o relatório feito pelo `claude-fake-mini` (mais barato e mais rápido, inclusive).

### F4 Extrair dados do pedido: **não** aceita modelo fraco, falha explicitamente

Alimenta uma automação de troca/devolução **sem revisão humana**; um campo errado gera uma troca errada (frete, estoque, cliente). O mini erra pelo menos um campo em 30,7% dos tickets do mês, e o erro é silencioso: `#530720` passa na validação de formato `#\d{6}`. Uma resposta errada é pior que nenhuma: sem nenhum large, **503** `{"detail": "capacidade order-extractor indisponível no gateway (HTTP 500)"}`, e a automação tenta de novo depois. A capacidade nem tem destino `-weak` no gateway.

## Consequências

- Com um provider inteiro fora, as 4 features continuam respondendo com qualidade igual (fallback técnico).
- Com os dois large fora, 3 features seguem funcionando (uma com texto mais curto) e F4 para de forma explícita e segura.
- A política é de produto: se o mini melhorar em `extract` (ou a F4 ganhar revisão humana), a decisão deve ser revista com nova medição.

## Evidência

Com os dois large em `error_500` (`tests/acceptance/test_resilience.py`):

- F1: `/admin/calls` mostra `gpt-fake-large 500` ×2, `claude-fake-large 500` ×2, `gpt-fake-mini 200`; resposta 200 com `delivery/high`.
- F2: mesma sequência terminando em `claude-fake-mini 200 stream`; o texto tem menos de 1.500 caracteres; termina com `event: end`.
- F3: relatório de um dia com `total_tickets == 137` feito pelo `claude-fake-mini`.
- F4: `gpt-fake-large 500` ×2, `claude-fake-large 500` ×2, nenhuma chamada a modelo mini; resposta 503.
- Primário de cada capacidade em `error_500`: até 2 tentativas no primário seguidas de sucesso no large do outro provider.
