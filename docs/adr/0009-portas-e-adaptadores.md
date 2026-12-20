# 0009. Isolar o gateway num único adaptador atrás de portas, montado só no ponto de composição

- Status: aceita
- Data: 2026-12-19
- Nível: software

## Contexto

Na v1, `llm.py` é um módulo concreto que conhece SDK, provider, formato de API e credencial, e as quatro features o importam (Ca 4, D 0,80, na zona de dor). `config.py` é importado por seis módulos (D 1,00). Qualquer mudança de provider se espalha pelas features.

## Opções consideradas

1. Manter um módulo `llm` concreto, só trocando o SDK pelo gateway: as features continuariam dependendo de um concreto volátil.
2. **Portas (`typing.Protocol`) para o que as features precisam (modelo de linguagem, fonte de tickets, execução assíncrona) e adaptadores concretos, montados só em `main.py`.**
3. Container de injeção de dependência: peça a mais para quatro features.

## Decisão

Opção 2.

- `ports.py`: `LanguageModel` (`complete`, `stream`), `TicketRepository`, `JobRunner` e a exceção `ModelUnavailable`.
- `adapters/gateway.py`: **único componente que chama o gateway** (SDK `openai`). Converte qualquer erro do gateway em `ModelUnavailable`.
- `adapters/tickets_file.py` e `adapters/jobs_memory.py`: os outros adaptadores.
- Features (`classification`, `suggestion`, `extraction`, `report`) dependem só de `ports` e `schemas`, recebem as portas por parâmetro e declaram o nome da sua capacidade e o seu orçamento de latência.
- `main.py`: ponto de composição (lê o ambiente, instancia adaptadores) e camada HTTP (rotas, SSE, 202/303, mapeamento de `ModelUnavailable` para 503).

## Consequências

- Trocar o gateway (ou falar com um provider direto num teste) é escrever outro adaptador, sem tocar nas features.
- `main.py` concentra composição e HTTP (Ce 9). É o componente mais instável por definição, e está sobre a Main Sequence (I 1, A 0).

## Evidência

`grep -rn "adapters" app/helpdesk | grep import` só encontra `main.py`; `metrics/results/main.csv` mostra `adapters.gateway` com Ca 1 (só `main`).
