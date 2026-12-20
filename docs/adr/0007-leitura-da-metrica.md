# 0007. Leitura da métrica de acoplamento e exceções declaradas

- Status: aceita
- Data: 2026-12-19
- Nível: software

## Contexto

A medição usa a régua fixa do requisito 3 (`metrics/coupling.py`): componente = módulo `.py` de `app/helpdesk/` (exceto `__init__.py`); dependência = import que resolve para outro componente; I = Ce/(Ce+Ca); A = classes que herdam de `Protocol`/`ABC` sobre o total de classes; D = |A + I − 1|. Zona de dor: A < 0,5, I < 0,5 e D ≥ 0,5. A fórmula põe na zona de dor qualquer módulo concreto muito importado, mesmo quando ele quase nunca muda.

## Opções consideradas

1. Nenhuma exceção: reescrever tipos de valor como abstrações só para satisfazer a fórmula (desenho em função da métrica).
2. Declarar como exceção todo componente que cair na zona.
3. **Declarar exceção só o que é estável por natureza, com justificativa, e corrigir a estrutura do resto.**

## Decisão

Opção 3. **Exceção declarada: `schemas`** (Ca 5, Ce 0, I 0, A 0, D 1,00). São os modelos pydantic de entrada e saída do **contrato** do helpdesk, que o enunciado declara fixo ("as quatro features são fixas no que recebem e no resultado que produzem"). Não têm comportamento nem dependências; mudar `schemas` é mudar o contrato, o que exige decisão de produto de qualquer forma. É o caso clássico de componente concreto e estável que deve ser estável.

**Não são exceção** (e não estão na zona): o componente que chama o gateway (`adapters.gateway`) e as features.

Leituras registradas, para não serem confundidas com ajuste à fórmula:

- `config` estava na zona na v1 (D 1,00) e o plano original propunha declará-lo estável. A medição do piloto mostrou que ele é o componente mais volátil (era onde estavam modelo, chave e URL) e que o Ca só crescia; ele foi **eliminado** (docs/refactoring-plan.md, seção 4), não declarado exceção.
- Os adaptadores herdam explicitamente da porta que implementam (`class GatewayLanguageModel(LanguageModel)`). A dependência é real e a herança a torna explícita e verificável por type checker. A métrica é sensível a isso: sem a herança, o adaptador teria Ce 0, I 0 e cairia na zona de dor, o que seria uma leitura errada (um adaptador é, por definição, instável: muda quando a tecnologia muda). Com ela, I = 0,50, fora da zona.
- `ports` tem A = 0,75 e não 1,00 porque também define `ModelUnavailable`, a exceção que faz parte do contrato da porta (o que um `LanguageModel` pode levantar). Fica perto da Main Sequence (D 0,25).

## Consequências

- Na main, nenhum componente está na zona de dor além de `schemas`.
- Se `schemas` passar a ter lógica (validação de negócio, conversões), a exceção deixa de valer e o componente precisa ser revisto.

## Evidência

`metrics/results/main.csv`: `schemas,5,0,0.00,0.00,1.00` é a única linha com A < 0,5, I < 0,5 e D ≥ 0,5; `adapters.gateway,1,1,0.50,0.00,0.50`; features com I 0,67 e D 0,33; `ports,8,0,0.00,0.75,0.25`.
