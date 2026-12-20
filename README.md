# Helpdesk com IA: da integração frágil à arquitetura resiliente

Entrega do desafio do módulo *Arquitetura na Era da IA*. O enunciado original está no [repositório base](https://github.com/devfullcycle/desafio-arquitetura-era-ia-1).

Marcos no git: `v1-coupled` (aplicação recebida + testes de caracterização), `v2-decoupled` (aplicação refatorada atrás do gateway, mesmo comportamento) e `main` (resiliência, governança e modo de execução decidido por feature).

## Visão geral

A aplicação FastAPI do helpdesk deixou de chamar os SDKs da OpenAI e da Anthropic direto. Agora ela pede **capacidades lógicas** (`ticket-classifier`, `reply-writer`, `topic-summarizer`, `order-extractor`) a um **AI Gateway self-hosted (LiteLLM Proxy)**. O gateway guarda as chaves dos providers, mapeia cada capacidade para um modelo físico, aplica orçamento e limite de requisições por chave virtual e cuida de timeout, retry e fallback. Dentro da aplicação, só [app/helpdesk/adapters/gateway.py](app/helpdesk/adapters/gateway.py) fala com o gateway. As features dependem de portas (`ports.py`) e cada uma roda no modo que o contrato pede: F1 e F4 síncronas com timeout explícito, F2 em streaming SSE, F3 assíncrona (202 + polling + 303).

**Quando um provider cai:** cada destino ganha até 2 tentativas em falha transitória (1 em timeout). Depois o gateway passa para o modelo large equivalente no outro provider, e as quatro features continuam respondendo com a mesma qualidade. Se os dois modelos large caem, F1, F2 e F3 respondem com o modelo mini (mesma classificação, sugestão mais curta, mesmo relatório). F4 falha explicitamente com 503, porque o mini troca número de pedido por nota fiscal e a F4 alimenta uma automação sem revisão humana. Nenhuma requisição fica pendurada até o 504 da borda.

## Diagnóstico da v1

Ambiente: `cp .env.example .env && docker compose up -d --build --wait` no commit `v1-coupled`. Tudo pela borda (`localhost:8000`); provas em `curl -s "localhost:8090/admin/calls?last=50"`. Medido em 2026-12-19. As referências `arquivo:linha` são do código da tag `v1-coupled` (`app/helpdesk/` e `edge/` do repositório base): `git show v1-coupled:app/helpdesk/report.py`.

### Dor 1: o relatório do mês nunca chega

```bash
curl -s -X POST localhost:8090/admin/reset
curl -s -o /dev/null -w "status=%{http_code} total=%{time_total}s\n" -X POST localhost:8000/reports/topics \
  -H "Content-Type: application/json" -d '{"start":"2026-08-01","end":"2026-08-31"}'
curl -s "localhost:8090/admin/calls?last=100"   # repetir nos minutos seguintes
```

- **Observado:** `status=504 total=30.014s`, a borda desistindo. No instante do 504, `/admin/calls` tinha 4 chamadas `anthropic / claude-fake-large / topics`, cada uma com ~6.630 tokens de entrada, 361 de saída e `duration_ms` ≈ 9.830. **Depois do 504 a aplicação continuou**: 60 s depois eram 10 chamadas, e as chamadas seguiram até completar os 34 lotes (~5,6 min; última às 16:37, primeira às 16:31). Só nas 31 primeiras foram 206.614 tokens de entrada e 10.765 de saída, cerca de **US$ 0,86 por pedido de relatório** a preço de claude-fake-large, pagos por uma resposta que ninguém recebe. Desistir não é cancelar. Reiniciar o provider-fake (`/admin/reset`) não interrompe: as chamadas seguintes continuam chegando.
- **Causa:** `report.py:15-18` faz um laço síncrono de lotes de 150 tickets, um depois do outro, dentro da requisição HTTP (`main.py:30-32`, rota síncrona). A borda tem `proxy_read_timeout 30s` (`edge/nginx.conf:21`). O cliente Anthropic de `llm.py:9` não tem timeout (padrão de 600 s), então nada na aplicação desiste antes da borda.

### Dor 2: a sugestão deixa o atendente olhando para uma tela parada

```bash
curl -sN -X POST localhost:8000/tickets/reply-suggestion -H "Content-Type: application/json" \
  -d '{"ticket_id":"TK-00042","text":"Meu pedido #481516 não chegou e já passou do prazo, urgente"}' \
  -w "\nstatus=%{http_code} ttfb=%{time_starttransfer}s total=%{time_total}s\n"
```

- **Observado:** `status=200 ttfb=15.97s total=15.97s`. O primeiro byte chega junto com o último: 16 s sem nada na tela, depois ~2.400 caracteres de uma vez. `/admin/calls`: `anthropic / claude-fake-large / suggest / stream=false / 606 tokens de saída / 15.952 ms`.
- **Causa:** `llm.py:20-26` (`call_anthropic`) usa `messages.create` sem `stream`, `suggestion.py:6` espera o texto inteiro, e `main.py:20-22` devolve um JSON síncrono. 606 tokens a 40 tokens/s dão ~15 s por construção.

### Dor 3: com um provider fora do ar ou travado, parte do helpdesk para

```bash
# Anthropic travada
curl -s -X POST localhost:8090/admin/failures -H "Content-Type: application/json" -d '{"provider":"anthropic","mode":"timeout"}'
curl -s -o /dev/null -w "F2 %{http_code} %{time_total}s\n" -X POST localhost:8000/tickets/reply-suggestion \
  -H "Content-Type: application/json" -d '{"ticket_id":"TK-00042","text":"Meu pedido #481516 não chegou, urgente"}'
curl -s -w " F1 %{http_code} %{time_total}s\n" -X POST localhost:8000/tickets/classification \
  -H "Content-Type: application/json" -d '{"ticket_id":"TK-00042","text":"Meu pedido #481516 não chegou, urgente"}'
# OpenAI fora
curl -s -X POST localhost:8090/admin/reset
curl -s -X POST localhost:8090/admin/failures -H "Content-Type: application/json" -d '{"provider":"openai","mode":"error_500"}'
curl -s -w " F1 %{http_code} %{time_total}s\n" -X POST localhost:8000/tickets/classification \
  -H "Content-Type: application/json" -d '{"ticket_id":"TK-00042","text":"Meu pedido #481516 não chegou, urgente"}'
curl -s -w " F4 %{http_code} %{time_total}s\n" -X POST localhost:8000/tickets/extraction \
  -H "Content-Type: application/json" -d '{"ticket_id":"TK-00042","text":"Meu pedido #481516 não chegou, urgente"}'
```

- **Observado:** com a Anthropic em `timeout`, F2 devolveu **504 da borda em 30,0 s** (o provider registrou a chamada com status 504, segurada por 300 s), enquanto F1, que está na OpenAI, respondeu 200 em 1,09 s. Com a OpenAI em `error_500`, F1 e F4 devolveram **500 `Internal Server Error`** (texto puro, traceback `openai.InternalServerError` no log) em ~1,2 a 1,5 s, e `/admin/calls` mostra **3 chamadas** `gpt-fake-large` para cada requisição: os 2 retries padrão do SDK. Metade do helpdesk para junto com o provider dela.
- **Causa:** `llm.py:8-9` cria os clientes com os padrões dos SDKs (`openai` 3.19.0 e `anthropic` 1.8.0: `Timeout(connect=5, read=600)` e `DEFAULT_MAX_RETRIES = 2`, conferido dentro do container). Cada feature é presa a um provider: `classification.py:11` e `extraction.py:12` chamam `call_openai`, `suggestion.py:6` e `report.py:18` chamam `call_anthropic`, com o modelo de `config.py:10-13`. Não existe fallback, nem timeout menor que os 30 s da borda.

### Dor 4: trocar o modelo de uma feature exige mudar código e reconstruir

```bash
sed -i '' 's/CLASSIFICATION_MODEL = "gpt-fake-large"/CLASSIFICATION_MODEL = "gpt-fake-mini"/' app/helpdesk/config.py
docker compose restart app             # sem rebuild
curl -s -X POST localhost:8000/tickets/classification -H "Content-Type: application/json" -d '{"ticket_id":"T","text":"Meu pedido não chegou"}'
curl -s "localhost:8090/admin/calls?last=1"      # -> gpt-fake-large
docker compose up -d --build --wait app           # rebuild
curl -s -X POST localhost:8000/tickets/classification -H "Content-Type: application/json" -d '{"ticket_id":"T","text":"Meu pedido não chegou"}'
curl -s "localhost:8090/admin/calls?last=1"      # -> gpt-fake-mini
git checkout app/helpdesk/config.py && docker compose up -d --build --wait app   # desfeito antes da tag
```

- **Observado:** depois do `restart`, a chamada seguiu indo para `gpt-fake-large`. Só depois do rebuild (~10 s de build, mais o deploy da aplicação inteira) `/admin/calls` mostrou `gpt-fake-mini`. A alteração foi desfeita antes da tag `v1-coupled` (`git diff a1aedd7 v1-coupled -- app/` vazio).
- **Causa:** o nome do modelo físico é constante de código em `config.py:10-13`, e o código é copiado para dentro da imagem (`app/Dockerfile:6`, `COPY helpdesk ./helpdesk`). Trocar o modelo é trocar o artefato.

## Como rodar

Pré-requisitos: Docker com Compose v2 e Python ≥ 3.10 no host (só para testes e métrica).

```bash
cp .env.example .env
docker compose up -d --build --wait
curl -s localhost:8000/health      # {"status":"ok"}
```

Serviços: `provider-fake` (:8090), `edge` (:8000, porta oficial), `app` (só interno, :8080), `gateway` (LiteLLM, :4000, exposto para o roteiro de governança) e `gateway-db` (Postgres do gateway, interno). Na primeira subida o gateway aplica as migrações do banco e cria as chaves virtuais sozinho ([gateway/bootstrap.py](gateway/bootstrap.py)). O `--wait` só retorna depois disso.

**Testes de caracterização** (uma vez: criar o ambiente; depois, um comando):

```bash
python3 -m venv .venv && .venv/bin/pip install -r tests/requirements.txt   # uma vez
.venv/bin/pytest tests/characterization -q
```

A suíte roda contra o compose, pela borda (`HELPDESK_URL`, padrão `http://localhost:8000`), e zera o provider-fake (`/admin/reset`) antes de começar. Nas tags `v1-coupled` e `v2-decoupled` ela é idêntica (`git diff v1-coupled v2-decoupled -- tests/characterization/` vazio) e passa nas duas (16 testes). Na `main`, os arquivos de F2 e F3 foram atualizados para o novo contrato (streaming e assíncrono) e conferem o mesmo texto e o mesmo relatório fixados na v1.

**Testes de aceite da main** (falhas provocadas pelo provider-fake, ~3 min):

```bash
.venv/bin/pytest tests/acceptance -q
```

**Métrica de acoplamento:**

```bash
.venv/bin/pip install -r metrics/requirements.txt                    # uma vez
.venv/bin/python metrics/coupling.py app/helpdesk main               # mede a main
git worktree add ../v1 v1-coupled                                    # mede uma tag com o script desta branch
.venv/bin/python metrics/coupling.py ../v1/app/helpdesk v1-coupled
git worktree add ../v2 v2-decoupled
.venv/bin/python metrics/coupling.py ../v2/app/helpdesk v2-decoupled
```

Cada execução grava `metrics/results/<nome>.csv` (`component,ca,ce,i,a,d`) e `metrics/results/<nome>.png` (A × I com a Main Sequence). A régua está documentada no topo de [metrics/coupling.py](metrics/coupling.py). Rodar o script da `main` sobre um checkout de `v1-coupled` reproduz o CSV versionado byte a byte.

## Métrica

| | v1-coupled | v2-decoupled | main |
|---|---|---|---|
| gráfico | ![v1](metrics/results/v1-coupled.png) | ![v2](metrics/results/v2-decoupled.png) | ![main](metrics/results/main.png) |
| na zona de dor | `config` (D 1,00), `schemas` (D 1,00), `llm` (D 0,80) | `schemas` | `schemas` (exceção declarada) |

**v1-coupled.** Tudo tem A = 0, então os pontos estão sobre o eixo horizontal. Os dois extremos ruins estão à esquerda: `config` (Ca 6), de que todo mundo depende e que guarda justamente o que mais muda (chave, URL, nome do modelo), e `llm` (Ca 4, Ce 1), um concreto que conhece SDK, provider e formato e do qual as quatro features dependem. As features (I 0,75 a 0,80) dependem de dois concretos voláteis.

**v2-decoupled.** `llm` virou `ports` (Protocol, A 1, I 0: sobre a Main Sequence, no canto estável e abstrato) mais `adapters.gateway` (I 0,50). `config` **saiu**: o piloto mostrou que declará-lo estável seria esconder o componente mais volátil (ver [docs/refactoring-plan.md](docs/refactoring-plan.md), seção 4). O nome da capacidade foi para a feature e URL/chave para o ponto de composição. `tickets` virou `adapters.tickets_file` atrás de `ports.TicketRepository`. As features passaram a depender só de `ports` e `schemas` (I 0,67, D 0,33).

**main.** Mesma forma da v2. Entraram `adapters.jobs_memory` (o executor da F3 assíncrona, I 0,50) e, em `ports`, as abstrações `JobRunner` e `stream`, mais a exceção `ModelUnavailable` do contrato da porta (A 0,75, D 0,25). `main` (I 1) é o ponto de composição mais a camada HTTP (SSE, 202/303).

**Exceção declarada** ([ADR 0007](docs/adr/0007-leitura-da-metrica.md)): `schemas`, os tipos pydantic do contrato do helpdesk, que o enunciado declara fixo. Não tem comportamento nem dependência; mudá-lo é mudar o contrato. O componente que chama o gateway (`adapters.gateway`) e as features não estão na zona e não são exceção. Só `main` importa adaptadores.

## Tabela de capacidades

A aplicação só conhece a coluna "capacidade". Todo o resto está em [gateway/config.yaml](gateway/config.yaml).

| capacidade lógica | feature | modelo primário | fallback técnico | política com modelo fraco | máx. tentativas por destino |
|---|---|---|---|---|---|
| `ticket-classifier` | F1 Classificar | `openai/gpt-fake-large` (timeout 3 s) | `anthropic/claude-fake-large` | **aceita**: `openai/gpt-fake-mini` | primário 2, fallback técnico 2, modelo fraco 2 |
| `reply-writer` | F2 Sugerir | `anthropic/claude-fake-large` (3 s sem bytes) | `openai/gpt-fake-large` | **aceita**: `anthropic/claude-fake-mini` (só antes do primeiro trecho) | primário 2, fallback técnico 2, modelo fraco 2 |
| `topic-summarizer` | F3 Relatório | `anthropic/claude-fake-large` (timeout 20 s por lote) | `openai/gpt-fake-large` | **aceita**: `anthropic/claude-fake-mini` | primário 2, fallback técnico 2, modelo fraco 2 (por lote) |
| `order-extractor` | F4 Extrair | `openai/gpt-fake-large` (timeout 3 s) | `anthropic/claude-fake-large` | **recusa**: falha explícita | primário 2, fallback técnico 2 |

"2 tentativas" vale para falhas transitórias (`500`, `429`): 1 retry, com backoff exponencial e jitter. Timeout tem **1 tentativa** por destino: o orçamento de latência já foi gasto, e a próxima tentativa vai direto para o destino seguinte. A aplicação usa `max_retries=0` e não acrescenta tentativas ([ADR 0004](docs/adr/0004-timeout-e-retry.md)). Retry e fallback moram no gateway; os timeouts por feature (12 s F1, 10 s F4, 12 s de silêncio na F2, 45 s por lote na F3), o 503 explícito e o evento de erro do stream moram na aplicação.

## Tabela de fallback

O que acontece **sem nenhum modelo large disponível** (os dois large em `error_500`). Evidência e justificativa no [ADR 0005](docs/adr/0005-politica-de-fallback.md).

| feature | resposta | status | por quê |
|---|---|---|---|
| F1 Classificar | classificação feita pelo `gpt-fake-mini`, idêntica à do large | **200** | o mini classifica igual em 5.000 de 5.000 tickets |
| F2 Sugerir | stream SSE com a sugestão do `claude-fake-mini` (~1.000 caracteres em vez de ~2.400), terminando em `event: end` | **200** `text/event-stream` | o atendente edita o texto: um rascunho curto é melhor que nada |
| F3 Relatório | tarefa conclui normalmente com o relatório do `claude-fake-mini`, idêntico ao do large | **202** → status **303** → **200** | o mini dá a mesma contagem de temas |
| F4 Extrair | `{"detail": "capacidade order-extractor indisponível no gateway (HTTP 500)"}`, sem chamar modelo mini | **503** | o mini erra campo em 30,7% dos tickets (pega a nota fiscal no lugar do pedido); a automação não tem revisão humana |

Com **um** provider fora, todas as features respondem normalmente pelo large do outro provider. Com **os dois providers inteiros** fora: F1, F2 e F4 respondem **503** com motivo (F2 antes de abrir o stream), e a F3 chega a `failed` com `reason` em poucos segundos.

## Fluxos

| feature | modo | por quê ([ADR 0003](docs/adr/0003-modo-de-execucao-por-feature.md)) |
|---|---|---|
| F1 | síncrono | o cliente espera na tela, a saída é curta (~1,2 s), e meio JSON não serve |
| F2 | streaming SSE | o atendente espera e lê aos poucos; o texto inteiro leva ~15 s |
| F3 | assíncrono (Asynchronous Request-Reply) | ninguém espera; 34 lotes não cabem em nenhum orçamento de conexão; o painel não tem callback |
| F4 | síncrono | a automação espera os dois campos validados (~1,1 s) |

**F1, síncrono:**

```bash
curl -s -X POST localhost:8000/tickets/classification -H "Content-Type: application/json" \
  -d '{"ticket_id": "TK-00042", "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente"}'
# 200 {"ticket_id":"TK-00042","category":"delivery","priority":"high"}
```

**F4, síncrono:**

```bash
curl -s -X POST localhost:8000/tickets/extraction -H "Content-Type: application/json" \
  -d '{"ticket_id": "TK-00002", "text": "Tenho aqui a nota fiscal 530720. O fone de ouvido bluetooth veio quebrado, pedido #605065."}'
# 200 {"ticket_id":"TK-00002","order_number":"#605065","product":"fone de ouvido bluetooth"}
```

F1 e F4 respondem **503** `{"detail": "..."}` quando nenhum destino do gateway entrega a capacidade.

**F2, streaming:**

```bash
curl -N -X POST localhost:8000/tickets/reply-suggestion -H "Content-Type: application/json" \
  -d '{"ticket_id": "TK-00042", "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente"}'
# 200 Content-Type: text/event-stream
# data: {"chunk": "Olá!"}
# data: {"chunk": " Sin"}
# ...
# event: end
# data: {"ticket_id": "TK-00042"}
```

Para consumir, concatene os `chunk` na ordem até `event: end`. Erro no meio do stream (ex.: provider em `midstream_error`): `event: error` com `data: {"ticket_id": "TK-00042", "message": "A geração foi interrompida"}`, e o stream termina. Se nenhum destino responder antes do primeiro trecho, a resposta é **503** JSON, sem stream. A resposta leva `X-Accel-Buffering: no` para o nginx da borda não acumular os trechos.

**F3, assíncrono:**

```bash
curl -si -X POST localhost:8000/reports/topics -H "Content-Type: application/json" \
  -d '{"start": "2026-08-01", "end": "2026-08-31"}'
# 202 Accepted
# Location: /reports/topics/status/1221d5d5e04f
# Retry-After: 5
# {"job_id":"1221d5d5e04f","state":"pending"}

curl -si localhost:8000/reports/topics/status/1221d5d5e04f
# 200 {"state":"running","progress":"1800/5000"}          (enquanto roda; Retry-After: 5)
# 200 {"state":"failed","progress":"0/5000","reason":"..."} (se não conseguir terminar)
# 303 See Other  Location: /reports/topics/1221d5d5e04f    (quando termina)

curl -sL localhost:8000/reports/topics/status/1221d5d5e04f   # -L segue o 303 até o resultado
# 200 {"start":"2026-08-01","end":"2026-08-31","total_tickets":5000,"topics":[...]}
```

Campos adicionais em relação aos contratos sugeridos: o corpo do 202 traz `job_id` e `state`; o status traz `reason` quando `failed`. `GET /reports/topics/{id}` antes de `done` responde **409** com `Location` para o status; id desconhecido, **404**. Período invertido continua **422** síncrono. O mês completo leva ~1 min (6 lotes em paralelo). Estado em memória: um reinício da aplicação perde as tarefas em andamento (fora de escopo).

## Troca de modelo

1. Arquivo: [gateway/config.yaml](gateway/config.yaml). Na entrada da capacidade, troque a âncora do modelo. Exemplo, levar `ticket-classifier` para a Anthropic:

   ```yaml
     - model_name: ticket-classifier
       litellm_params: {<<: *anthropic-large, timeout: 3}   # era *openai-large
   ```

   As âncoras (`*openai-large`, `*openai-mini`, `*anthropic-large`, `*anthropic-mini`) levam modelo, `api_base`, chave e preço juntos. Para um modelo novo, crie uma âncora com esses quatro campos.

2. Reinicie **só o gateway** e espere ele ficar saudável (~15 s):

   ```bash
   docker compose restart gateway && docker compose up -d --wait gateway
   ```

3. Confira: a próxima chamada já usa o novo modelo, e o `app` não foi reiniciado.

   ```bash
   docker inspect -f '{{.State.StartedAt}}' $(docker compose ps -q app)      # antes e depois: igual
   curl -s -X POST localhost:8000/tickets/classification -H "Content-Type: application/json" -d '{"ticket_id":"T","text":"Fui cobrado duas vezes"}'
   curl -s "localhost:8090/admin/calls?last=1"      # provider "anthropic", model "claude-fake-large"
   ```

Durante os segundos do restart, a aplicação responde 503 explícito para quem chamar.

## Roteiro de governança

As chaves são criadas automaticamente na subida ([gateway/keys.json](gateway/keys.json), valores no `.env`): `sk-helpdesk-sandbox-0001` tem orçamento de **US$ 0,005**, e `sk-parceiro-0001` tem limite de **2 requisições por minuto**. O roteiro chama o gateway direto (`localhost:4000`), como faria qualquer consumidor dessas chaves.

```bash
curl -s -X POST localhost:8090/admin/reset

# 1) Orçamento: uma sugestão large custa ~US$ 0,009 e esgota a chave
for i in 1 2 3; do
  curl -s -o /dev/null -w "orçamento $i: %{http_code}\n" localhost:4000/v1/chat/completions \
    -H "Authorization: Bearer sk-helpdesk-sandbox-0001" -H "Content-Type: application/json" \
    -d '{"model":"reply-writer","max_tokens":2000,"messages":[{"role":"user","content":"TASK: suggest\nMeu pedido não chegou"}]}'
done
curl -s localhost:4000/v1/chat/completions -H "Authorization: Bearer sk-helpdesk-sandbox-0001" -H "Content-Type: application/json" \
  -d '{"model":"reply-writer","messages":[{"role":"user","content":"TASK: suggest\nMeu pedido não chegou"}]}'
# orçamento 1: 200   orçamento 2: 429   orçamento 3: 429
# {"error":{"message":"Budget has been exceeded! Key=helpdesk-sandbox ... Max budget: 0.005","type":"budget_exceeded",...}}

# 2) Limite de requisições: a 3ª no mesmo minuto é recusada
for i in 1 2 3 4; do
  curl -s -o /dev/null -w "limite $i: %{http_code}\n" localhost:4000/v1/chat/completions \
    -H "Authorization: Bearer sk-parceiro-0001" -H "Content-Type: application/json" \
    -d '{"model":"ticket-classifier","messages":[{"role":"user","content":"TASK: classify\nMeu pedido não chegou"}]}'
done
# limite 1: 200   limite 2: 200   limite 3: 429   limite 4: 429   ("Rate limit exceeded ... Current limit: 2")

# 3) As recusas não chegaram ao provider: só as requisições 200 aparecem
curl -s "localhost:8090/admin/calls?last=50" | python3 -c "import json,sys; c=json.load(sys.stdin); print(len(c), 'chamadas:', [(x['model'], x['task']) for x in c])"
# 3 chamadas: 1 suggest (claude-fake-large) + 2 classify (gpt-fake-large)
```

O gasto da chave sandbox fica no banco do gateway. Depois da primeira execução do roteiro, a requisição 1 do bloco de orçamento também passa a ser recusada (e aí `/admin/calls` mostra só as 2 de classificação). Para zerar: `docker compose down -v && docker compose up -d --wait`. A chave da aplicação (`helpdesk-app`) tem orçamento de US$ 50 a cada 30 dias e 600 req/min ([ADR 0006](docs/adr/0006-governanca-de-chaves-orcamentos-e-limites.md), [ADR 0008](docs/adr/0008-politica-corporativa-de-ia.md)).

## Mapa de decisões

| ADR | nível | resumo |
|---|---|---|
| [0001](docs/adr/0001-gateway-self-hosted-entre-app-e-providers.md) | solução | LiteLLM Proxy self-hosted como serviço `gateway`, única porta da aplicação para os providers |
| [0002](docs/adr/0002-capacidades-logicas.md) | solução | a aplicação pede 4 capacidades lógicas; o mapeamento para modelos físicos (primário, `-alt`, `-weak`) mora no gateway |
| [0003](docs/adr/0003-modo-de-execucao-por-feature.md) | solução | modo de execução por feature: F1 e F4 síncronas, F2 streaming SSE, F3 Asynchronous Request-Reply |
| [0004](docs/adr/0004-timeout-e-retry.md) | software | timeouts explícitos por destino e por feature; retry limitado com backoff só no gateway (2 tentativas, 1 em timeout) |
| [0005](docs/adr/0005-politica-de-fallback.md) | solução | fallback técnico para o large do outro provider em todas as capacidades; modelo fraco em F1, F2 e F3, recusado em F4 |
| [0006](docs/adr/0006-governanca-de-chaves-orcamentos-e-limites.md) | solução | chaves virtuais com orçamento e RPM, preços declarados, Postgres dedicado (`gateway-db`) e bootstrap automático |
| [0007](docs/adr/0007-leitura-da-metrica.md) | software | leitura da métrica: `schemas` é a única exceção, estável por natureza; `config` eliminado, não declarado exceção |
| [0008](docs/adr/0008-politica-corporativa-de-ia.md) | corporativa | providers aceitos (OpenAI e Anthropic), acesso só pelo gateway corporativo, teto de US$ 50/mês por aplicação |
| [0009](docs/adr/0009-portas-e-adaptadores.md) | software | portas e adaptadores: um único componente chama o gateway (`adapters/gateway.py`), montado só em `main.py` |

Plano, piloto, revisão e handoff para o agente de IA: [docs/refactoring-plan.md](docs/refactoring-plan.md).

## Estrutura

```
app/helpdesk/                 aplicação (main.py = composição + HTTP; ports.py; adapters/; uma feature por módulo)
gateway/                      config.yaml (capacidades, fallback, retry, preços), keys.json, bootstrap.py
tests/characterization/       suíte de caracterização (igual nas duas tags; F2/F3 atualizados na main)
tests/acceptance/             critérios de aceite da main (fluxos, resiliência, governança)
metrics/                      coupling.py + results/ (v1-coupled, v2-decoupled, main: CSV + PNG)
docs/adr/                     uma decisão por arquivo
docs/refactoring-plan.md      plano, piloto, revisão e handoff
```
