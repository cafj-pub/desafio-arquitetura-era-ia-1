# 0008. Política corporativa de uso de IA: providers aceitos, chaves centralizadas e teto de gasto

- Status: aceita
- Data: 2026-12-19
- Nível: corporativa

## Contexto

O helpdesk ganhou IA em quatro pontos sem regra corporativa: cada feature escolheu um provider "porque funcionou melhor no teste", as chaves foram parar na configuração da aplicação e a conta chegou três meses depois sem que ninguém tivesse um teto. A mesma situação vai se repetir em qualquer outro produto da loja que adotar IA. Decisões deste tipo (quais fornecedores a empresa aceita, quanto ela topa gastar, quem guarda credenciais) não pertencem a um time de produto.

## Opções consideradas

1. Cada time escolhe provider, guarda suas chaves e controla seu gasto.
2. Um único provider corporativo para tudo: simplifica contrato, mas cria dependência de fornecedor e nenhuma alternativa numa instabilidade (a dor 3 do diagnóstico).
3. **Lista de providers aceitos (no mínimo dois), acesso só por um AI Gateway da empresa, chaves de provider só no gateway e teto de gasto mensal por aplicação.**

## Decisão

Opção 3.

- Providers aceitos: **OpenAI** e **Anthropic** (neste ambiente, as imitações do provider-fake). Toda capacidade crítica precisa de destino equivalente em um segundo provider aceito.
- Toda chamada a modelo passa pelo AI Gateway corporativo; aplicações não guardam chave de provider, só chaves virtuais emitidas pelo gateway.
- Teto de gasto: **US$ 50 por aplicação a cada 30 dias**, aplicado como orçamento da chave virtual da aplicação (ADR 0006). Acima disso, a aplicação recebe recusa do gateway e a ampliação é decisão de negócio, não de código.
- Chaves para experimentos e parceiros têm orçamento e taxa próprios, separados da aplicação.

## Consequências

- Um provider fora não derruba produto nenhum (fallback técnico obrigatório).
- Gasto previsível e auditável por aplicação.
- Custo: operar o gateway passa a ser responsabilidade de plataforma; incluir um terceiro provider exige revisar esta política.

## Evidência

`gateway/config.yaml` só tem destinos `openai/*` e `anthropic/*`, e toda capacidade tem `-alt` no outro provider; `gateway/keys.json` define `max_budget: 50` e `budget_duration: "30d"` para `helpdesk-app`; o serviço `app` não recebe chave de provider (`docker compose config`).
