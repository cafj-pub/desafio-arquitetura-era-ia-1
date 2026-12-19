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
