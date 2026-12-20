# 0003. Modo de execução de cada feature: F1 e F4 síncronas, F2 em streaming, F3 assíncrona

- Status: aceita
- Data: 2026-12-19
- Nível: solução

## Contexto

Na v1 as quatro features respondem de forma síncrona. Restrições comuns: a borda (`edge/nginx.conf`) encerra com 504 quando a aplicação passa **30 s sem enviar nenhum byte**, e encaminha com `proxy_buffering` padrão (ligado). Números do provider (README do provider-fake): large com 800 ms até o primeiro token e 40 tokens/s; mini com 300 ms e 150 tokens/s. A árvore de decisão aplicada a cada feature: **alguém está esperando agora? → cabe no orçamento de latência? → é consumível aos poucos?**

## Opções consideradas (para cada feature)

1. Síncrono (requisição-resposta com o resultado no corpo)
2. Streaming (SSE, o texto chega em trechos na mesma conexão)
3. Assíncrono (Asynchronous Request-Reply: 202 + Location + polling, resultado depois)

## Decisão

### F1 Classificar ticket: síncrono

- Alguém está esperando agora? **Sim**: o cliente espera a confirmação na tela, na abertura do ticket.
- Cabe no orçamento de latência? **Sim**: saída curta de valores fixos (~11 tokens): 0,8 s + 11/40 s ≈ 1,1 s medidos (1,2 s pela borda), contra 3 s exigidos.
- É consumível aos poucos? **Não**: um JSON `{category, priority}` pela metade não serve para nada.
- Timeout explícito: 12 s na aplicação (`classification.TIMEOUT_S`), maior que a cadeia do gateway no pior caso (3 destinos × 3 s) e menor que os 15 s exigidos e os 30 s da borda. Sem modelo, responde 503 explícito.

### F2 Sugerir resposta: streaming (SSE)

- Alguém está esperando agora? **Sim**: o atendente olha a tela.
- Cabe no orçamento de latência? **Não como resposta inteira**: ~600 tokens a 40 tokens/s ≈ 15 s (medido: 15,97 s na v1, sem nenhum byte até o fim).
- É consumível aos poucos? **Sim**: o atendente começa a ler e editar assim que o texto aparece. Streaming muda a espera percebida: primeiro trecho em ~0,8 s pela borda.
- Contrato: `200 text/event-stream`, eventos `data: {"chunk"}`, `event: end` com `{"ticket_id"}`; erro no meio do stream vira `event: error` com `{"ticket_id", "message": "A geração foi interrompida"}` e o stream termina. Se nenhum destino responder antes do primeiro trecho, a aplicação devolve **503 JSON** em vez de abrir um stream vazio (ela espera o primeiro trecho antes de enviar o status).
- Buffer: a resposta leva `X-Accel-Buffering: no`, sem o qual o nginx da borda acumularia os trechos. Timeout: 12 s de silêncio máximo entre trechos (`suggestion.SILENCE_TIMEOUT_S`).
- Por que não assíncrono: a pessoa está esperando agora; polling aumentaria a espera percebida sem ganho.

### F3 Relatório de temas: assíncrono (Asynchronous Request-Reply)

- Alguém está esperando agora? **Não**: painel interno, "ninguém fica esperando olhando para ele".
- Cabe no orçamento de latência? **Não**: 5.000 tickets = 34 lotes de ~6.600 tokens; ~10 s por lote no large = ~5,6 min em sequência (medido na v1: 504 aos 30 s e as chamadas seguiram por ~5 min, pagas e descartadas).
- É consumível aos poucos? **Não de forma útil**: o resultado é uma contagem consolidada; trechos parciais estariam errados. Streaming manteria a conexão aberta por minutos só para não estourar a borda, o que resolveria o 504 "por acidente".
- O painel no navegador **não expõe callback**, então o padrão é polling: `POST` → `202 Accepted` + `Location: /reports/topics/status/{id}` + `Retry-After: 5` + corpo `{"job_id", "state": "pending"}`; o status responde `200 {"state": pending|running|failed, "progress": "n/5000", "reason"}` e `303 See Other` → `/reports/topics/{id}` quando `done`.
- Execução: thread por tarefa em memória (`adapters/jobs_memory.py`) e até 6 lotes em paralelo (`report.PARALLEL_BATCHES`), o que leva o mês de ~5,6 min para ~1 min. Consolidação na ordem dos lotes: o resultado é idêntico ao sequencial (a suíte de caracterização confere).
- Nunca presa em `running`: cada lote tem timeout de 45 s; a falha de um lote derruba a tarefa (`failed` com o motivo) e cancela os lotes que ainda não começaram. Com os dois providers em `error_500`, `failed` em poucos segundos; com tudo travado, no máximo ~45 s (< 60 s).
- Sem fila nem worker externos: o estado não sobreviver a um reinício está fora de escopo, e nenhum requisito pede escalar horizontalmente. Uma fila (e o ADR dela) entra quando isso mudar.

### F4 Extrair dados do pedido: síncrono

- Alguém está esperando agora? **Sim**: uma automação de troca/devolução chama e espera o resultado para seguir o fluxo.
- Cabe no orçamento de latência? **Sim**: saída curta (~11 tokens), ~1,1 s.
- É consumível aos poucos? **Não**: a automação precisa dos dois campos validados.
- Timeout explícito de 10 s (cadeia do gateway: 2 destinos × 3 s). Sem modelo large disponível, **503 explícito** (ADR 0005): a automação trata o erro e tenta depois, em vez de receber um campo errado.

## Consequências

- Nenhuma feature depende da paciência da borda: F1/F4 têm timeout menor que 30 s, F2 envia bytes continuamente, F3 responde em milissegundos.
- F2 e F3 mudaram de contrato (evolução deliberada, depois da tag `v2-decoupled`); os testes da main foram atualizados (`tests/characterization/test_suggestion.py` e `test_report.py`), com o mesmo texto e o mesmo relatório fixados na v1.
- F3 passa a ter estado (tarefas em memória) e uma URL de status a manter; o estado se perde num reinício da aplicação (aceito, fora de escopo).

## Evidência

`pytest tests/acceptance -q`: `test_flows.py` mede F1 ≤ 3 s, primeiro trecho da F2 ≤ 1,5 s e antes da metade do tempo total, e F3 com 202 em ≤ 1 s e relatório com `total_tickets == 5000` e 34 chamadas `topics` em `/admin/calls`; `test_resilience.py` cobre `midstream_error` (evento `error`), F1 com primário em `timeout` (≤ 15 s) e F3 com os dois providers fora (`failed` com motivo em ≤ 60 s).
