# Plano de refatoração: de `v1-coupled` para `v2-decoupled`

Escopo: `app/helpdesk/`. Objetivo: a aplicação deixa de conhecer provider, modelo físico, formato de API e credencial, e passa a pedir **capacidades lógicas** a um AI Gateway. Comportamento externo idêntico (mesmas rotas, mesmos modos de resposta, suíte de caracterização verde e sem alteração).

Juízes, nesta ordem:

1. `pytest tests/characterization -q` contra o compose (comportamento);
2. `python metrics/coupling.py <checkout>/app/helpdesk <nome>` (estrutura, régua do requisito 3);
3. `grep -rE "gpt-fake|claude-fake|FAKE_OPENAI_KEY|FAKE_ANTHROPIC_KEY" app/` vazio (acoplamento ao provider);
4. `/admin/calls` do provider-fake mostrando o mesmo modelo físico large por trás de cada feature.

## 1. Ponto de partida medido (v1-coupled)

| componente | Ca | Ce | I | A | D | leitura |
|---|---|---|---|---|---|---|
| `config` | 6 | 0 | 0,00 | 0,00 | **1,00** | zona de dor: todo mundo depende dele e ele guarda o que mais muda (modelo, chave, URL) |
| `schemas` | 5 | 0 | 0,00 | 0,00 | **1,00** | zona de dor pela fórmula; são os tipos do contrato |
| `llm` | 4 | 1 | 0,20 | 0,00 | **0,80** | zona de dor: 4 features dependem de um módulo concreto que conhece SDK, provider e formato |
| `tickets` | 1 | 1 | 0,50 | 0,00 | 0,50 | fronteira; lê arquivo e depende de `config` |
| `classification`, `extraction`, `suggestion` | 1 | 3 | 0,75 | 0,00 | 0,25 | dependem de `config` e `llm` concretos |
| `report` | 1 | 4 | 0,80 | 0,00 | 0,20 | idem, mais `tickets` |
| `main` | 0 | 5 | 1,00 | 0,00 | 0,00 | ponto de composição |

## 2. Plano original (antes do piloto)

| componente-alvo | estratégia | resultado esperado |
|---|---|---|
| `llm` | **inverter a dependência**: dividir em uma porta abstrata (`ports.LanguageModel`, `typing.Protocol`) e um adaptador concreto (`adapters.gateway`) que fala com o gateway via SDK OpenAI-compatível. As features dependem da porta; só o ponto de composição conhece o adaptador. | `llm` some; `ports` com A alto e I = 0 (sobre a Main Sequence); `adapters.gateway` com I alto |
| features (`classification`, `suggestion`, `extraction`, `report`) | **compor em vez de importar**: recebem a porta por parâmetro (injeção no `main`), não importam mais `llm`. Continuam lendo de `config` o nome da capacidade que usam. | Ce cai (sai `llm`, entra `ports`) |
| `config` | **aumentar a estabilidade honesta**: passa a ter só nomes lógicos de capacidade, URL e chave do gateway, lidos de variável de ambiente. Hipótese: sem nome de modelo físico, vira um módulo que quase nunca muda e pode ser declarado estável por natureza. | continua com Ca alto; declarar como exceção no ADR da métrica |
| `tickets` | **inverter a dependência**: porta `ports.TicketRepository` + adaptador `adapters.tickets_file` | `report` deixa de depender de arquivo |
| `schemas` | nenhuma: tipos de valor do contrato, que é fixo por enunciado | declarar estável por natureza |

Critério de pronto (métrica): na `v2-decoupled`, nenhum componente na zona de dor (A < 0,5, I < 0,5 e D ≥ 0,5), exceto os declarados no ADR da métrica; o componente que chama o gateway e os de feature nunca são exceção; nenhum componente de feature importa o adaptador do gateway; só `main` importa `adapters.gateway`. Critério de pronto (comportamento): suíte de caracterização verde sem alterar uma linha de `tests/characterization/`.

Gateway nesta etapa: LiteLLM Proxy com um `model_name` lógico por capacidade, cada um apontando para um modelo **large** (os dois large dão a mesma saída; um mini quebraria a suíte), chave virtual da aplicação criada sem passo manual. Governança, retry e fallback ficam para depois da tag.

## 3. Piloto: `classification` (commit "Piloto: classificação atrás da porta...")

Escolha: `classification` é a feature mais simples (saída curta, sem estado) e exercita o caminho inteiro (porta, adaptador, gateway, nome lógico). O resto ficou em `llm` como estava; durante o piloto o `app` ainda recebia as chaves dos providers por um override de compose fora do repositório, só para as três features não migradas.

O que mudou: criados `ports.LanguageModel` (Protocol) e `adapters.gateway.GatewayLanguageModel` (SDK `openai` apontando para o LiteLLM, `model=` com o nome lógico); `classification.classify` passou a receber a porta por parâmetro; `main` monta o adaptador; `config` ganhou `GATEWAY_URL`, `GATEWAY_API_KEY` e `CLASSIFICATION_CAPABILITY = "ticket-classifier"`.

Comportamento: suíte de caracterização 16/16 verde; `/admin/calls` mostra `openai / gpt-fake-large / classify`, o mesmo modelo físico de antes, agora atrás do gateway.

Medição antes e depois do piloto (mesmo script, mesma régua):

| componente | antes (Ca, Ce, I, A, D) | depois (Ca, Ce, I, A, D) |
|---|---|---|
| `classification` | 1, 3, 0,75, 0,00, 0,25 | 1, 3, 0,75, 0,00, 0,25 (troca `llm` por `ports`) |
| `llm` | 4, 1, 0,20, 0,00, **0,80** | 3, 1, 0,25, 0,00, **0,75** |
| `config` | 6, 0, 0,00, 0,00, **1,00** | **7**, 0, 0,00, 0,00, **1,00** |
| `ports` | — | 2, 0, 0,00, 1,00, 0,00 |
| `adapters.gateway` | — | 1, 1, 0,50, 0,00, 0,50 |
| `main` | 0, 5, 1,00, 0,00, 0,00 | 0, 7, 1,00, 0,00, 0,00 |

Leitura: a inversão funcionou onde foi aplicada (`ports` nasce sobre a Main Sequence, a feature trocou um concreto volátil por uma abstração), mas a métrica denunciou que o plano estava errado sobre `config`: o Ca **subiu** (o `main` passou a importá-lo também) e a feature continua presa a ele por causa de uma string.

## 4. Revisão do plano (depois do piloto)

**O que mudou:** `config` deixa de existir, em vez de ser declarado "estável por natureza".

**Por quê:** a hipótese original era que, sem nomes de modelo físico, `config` viraria um módulo estável. O piloto mostrou o contrário: (1) ele é justamente o lugar das coisas voláteis (URL e chave do gateway, caminho de arquivo, e era ali que morava o nome do modelo que a dor 4 obrigava a trocar com rebuild); declarar isso estável seria usar a exceção da métrica como brecha; (2) o Ca dele só cresce conforme as features migram, porque cada feature vai lá buscar o nome da própria capacidade; (3) o nome da capacidade não é configuração de infraestrutura, é parte do que a feature é ("eu classifico tickets"): quem muda o modelo por trás dele é o gateway, não um deploy da aplicação.

**Nova estratégia por componente:**

| componente | estratégia revisada |
|---|---|
| `config` | **eliminar**. Nome da capacidade vira constante da própria feature (`CAPABILITY = "ticket-classifier"`); o tamanho do lote vira constante de `report`; URL e chave do gateway e caminho do arquivo de tickets são lidos do ambiente **só no ponto de composição** (`main`), que os injeta nos adaptadores. |
| `llm` | eliminar ao fim da migração (substituído por `ports` + `adapters.gateway`) |
| `tickets` | porta `ports.TicketRepository` + `adapters.tickets_file` (recebe o caminho pelo construtor) |
| features | recebem as portas por parâmetro; dependem só de `ports` e `schemas` |
| `schemas` | única exceção declarada (tipos de valor do contrato) |

O critério de pronto não mudou; mudou o caminho até ele, e a lista de exceções encolheu de duas (`config`, `schemas`) para uma (`schemas`).

## 5. Execução em escala e medição final da v2

Aplicada a estratégia revisada às outras três features. `config.py`, `llm.py` e `tickets.py` foram removidos; o `anthropic` saiu de `app/requirements.txt` (a aplicação só fala o formato OpenAI-compatível do gateway).

| componente | Ca | Ce | I | A | D | zona de dor? |
|---|---|---|---|---|---|---|
| `ports` | 6 | 0 | 0,00 | 1,00 | 0,00 | não (sobre a Main Sequence) |
| `adapters.gateway` | 1 | 1 | 0,50 | 0,00 | 0,50 | não (I = 0,50) |
| `adapters.tickets_file` | 1 | 1 | 0,50 | 0,00 | 0,50 | não |
| `classification`, `extraction`, `suggestion`, `report` | 1 | 2 | 0,67 | 0,00 | 0,33 | não |
| `main` | 0 | 7 | 1,00 | 0,00 | 0,00 | não |
| `schemas` | 5 | 0 | 0,00 | 0,00 | 1,00 | sim: exceção declarada no ADR 0007 |

Critério de pronto atingido: a única peça na zona de dor é a exceção declarada; nenhuma feature importa `adapters.gateway` (só `main`); `grep -rE "gpt-fake|claude-fake|FAKE_OPENAI_KEY|FAKE_ANTHROPIC_KEY" app/` vazio; `docker compose exec app env` sem chave de provider; suíte 16/16 verde e `git diff v1-coupled v2-decoupled -- tests/characterization/` vazio; `/admin/calls` com os mesmos modelos large de antes (`gpt-fake-large` para classify/extract, `claude-fake-large` para suggest/topics).

## 6. Handoff para o agente de IA

**Agente:** Claude Code (modelo Claude Opus 5.5), rodando no repositório com acesso a shell e ao compose. A pessoa responsável pela arquitetura definiu o objetivo e as restrições e revisa o resultado; o agente executou planejamento, piloto e refatoração dentro do ciclo abaixo. Pela política da empresa, todo código gerado por IA passa por revisão humana antes de merge.

**O que foi entregue ao agente:**

- o enunciado completo (requisitos, restrições, régua da métrica e critérios de aceite);
- a suíte de caracterização já verde contra a `v1-coupled` e o comando para rodá-la;
- o script de métrica já validado à mão contra a `v1-coupled` (ex.: `config` Ca = 6 contando os imports de `classification`, `extraction`, `llm`, `report`, `suggestion` e `tickets`; `llm` Ca = 4, Ce = 1);
- este plano, com o critério de pronto escrito **antes** de qualquer mudança de código;
- as proibições: não reescrever a aplicação, não tocar em `provider-fake/`, `edge/`, `data/` nem em `tests/characterization/`, não usar modelo mini por trás de capacidade nesta etapa.

**Como os juízes foram usados (cada passo só avança com os quatro verdes):**

1. depois de cada mudança: `docker compose up -d --build --wait` e `pytest tests/characterization -q`; vermelho = a mudança é desfeita, não "ajustada" no teste (a suíte é imutável entre as tags);
2. `python metrics/coupling.py app/helpdesk <nome>` e comparação com a tabela do plano;
3. `grep` de nomes físicos e chaves em `app/`;
4. `/admin/calls` para confirmar que o modelo físico chamado é o mesmo (`large`) de antes.

**O que foi aceito e o que foi rejeitado:**

- **rejeitado pela métrica:** a primeira versão do piloto, produzida pelo agente seguindo o plano original, deixava `CLASSIFICATION_CAPABILITY` em `config`. A suíte passou, mas o `config` foi de Ca 6 para 7 com D = 1,00. A suíte sozinha teria aceitado; a métrica não. Daí a revisão da seção 4.
- **rejeitado pela leitura crítica da métrica:** o plano original (também redigido com o agente) previa declarar `config` como "estável por natureza" para fechar o critério. Depois do piloto essa saída foi descartada: seria usar a exceção da métrica para esconder o componente mais volátil da aplicação.
- **aceito, com a leitura registrada:** os adaptadores herdam explicitamente da porta (`class GatewayLanguageModel(LanguageModel)`). A dependência é real (o adaptador existe para cumprir aquele contrato) e a herança a torna explícita e verificável por type checker. A métrica é sensível a isso: sem a herança, o adaptador teria Ce = 0, I = 0 e cairia na zona de dor apesar de ser o componente mais volátil. O ADR 0007 registra essa leitura para que ninguém confunda a herança com ajuste à fórmula.
- **aceito:** a remoção de `anthropic` das dependências da aplicação, confirmada pelo `grep` e pela suíte.

**Fora desta etapa, por decisão do plano:** timeout, retry, fallback, orçamento, limites e mudança de modo de execução (requisitos 5 e 6), feitos depois da tag `v2-decoupled`.
