# 0006. Governança no gateway: chaves virtuais, orçamento e limite de requisições, com banco próprio

- Status: aceita
- Data: 2026-12-19
- Nível: solução

## Contexto

Na v1 as chaves dos providers chegam à aplicação por `env_file` e não existe nenhum limite de gasto ou de taxa: o relatório que morria no proxy continuava gastando ~US$ 0,86 por tentativa (34 lotes de claude-fake-large, diagnóstico dor 1), sem que ninguém percebesse. A política corporativa (ADR 0008) pede teto de gasto por aplicação e chaves de provider fora das aplicações.

O LiteLLM só oferece chaves virtuais, orçamento e gasto acumulado com um banco Postgres. E ele não conhece o preço dos modelos simulados: sem preço declarado, calcula custo zero e nenhum orçamento estoura.

## Opções consideradas

1. Chave mestra única compartilhada: sem orçamento nem limite por consumidor.
2. Limites implementados na aplicação: cada serviço reimplementaria, e uma requisição recusada já teria passado pela aplicação.
3. **Chaves virtuais do LiteLLM com orçamento e RPM, persistidas num Postgres dedicado ao gateway, criadas automaticamente na subida.**

## Decisão

Opção 3.

- **Chaves** (`gateway/keys.json`, valores em `.env`), criadas ou atualizadas por `gateway/bootstrap.py` a cada subida do gateway (sem passo manual; o healthcheck só passa depois):

| chave (alias) | uso | modelos | orçamento | limite |
|---|---|---|---|---|
| `helpdesk-app` | a aplicação | as 4 capacidades primárias | US$ 50 a cada 30 dias (teto do ADR 0008) | 600 req/min |
| `helpdesk-sandbox` | experimentos do time | `ticket-classifier`, `reply-writer` | **US$ 0,005** | — |
| `parceiro-integracao` | integração externa de classificação | `ticket-classifier` | — | **2 req/min** |

- **Preços** declarados por modelo em `gateway/config.yaml` (`input_cost_per_token`/`output_cost_per_token`, copiados da tabela do `provider-fake/README.md`).
- **Recusa antes do provider:** orçamento e RPM são checados pelo gateway antes de rotear; a requisição recusada não aparece em `/admin/calls`.
- **Serviço `gateway-db`** (Postgres 16): existe só por causa deste requisito (chaves virtuais com orçamento exigem banco no LiteLLM). Só o gateway acessa. Sem volume nomeado: num ambiente de laboratório, perder o gasto acumulado num `docker compose down` é aceitável, e o bootstrap recria as chaves.
- **Chaves dos providers** só no serviço `gateway` (`env_file: .env`); o serviço `app` recebe só `GATEWAY_API_KEY`.

## Consequências

- Gasto e taxa ficam visíveis e limitáveis por consumidor, num lugar só.
- Mais uma peça (Postgres) e um bootstrap a manter; o gateway só fica saudável depois que as chaves existem.
- O orçamento é checado **antes** da chamada com o gasto já registrado: a chamada que cruza o limite passa, as seguintes são recusadas. Com US$ 0,005, uma sugestão large (~US$ 0,009) esgota a chave.
- Os valores das chaves em `.env.example` são de laboratório (só funcionam contra o provider-fake e o gateway local). Em produção viriam de um cofre de segredos.

## Evidência

Roteiro do README ("Roteiro de governança"): com a chave `helpdesk-sandbox`, a 1ª sugestão passa (aparece em `/admin/calls`) e as seguintes recebem `429 budget_exceeded` ("Budget has been exceeded! ... Max budget: 0.005") sem novas linhas em `/admin/calls`; com `parceiro-integracao`, a 3ª requisição no mesmo minuto recebe `429` ("Rate limit exceeded ... Current limit: 2") e o número de chamadas no provider fica em 2. Automatizado em `tests/acceptance/test_governance.py`.
