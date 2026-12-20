# 0001. Colocar um AI Gateway self-hosted (LiteLLM Proxy) entre a aplicação e os providers

- Status: aceita
- Data: 2026-12-19
- Nível: solução

## Contexto

Na v1, cada feature chama o SDK do provider direto (`app/helpdesk/llm.py`), com a chave do provider na configuração da aplicação, o nome do modelo físico no código (`config.py`) e nenhuma política de timeout, retry ou fallback além dos padrões dos SDKs (600 s, 2 retries). Fatos medidos no diagnóstico (README, "Diagnóstico da v1"):

- trocar `CLASSIFICATION_MODEL` exigiu rebuild da imagem (`docker compose restart app` continuou chamando `gpt-fake-large`);
- com a Anthropic travada, F2 ficou 30 s parada até a borda devolver 504; com a OpenAI em `error_500`, F1 e F4 devolveram 500 depois de 3 chamadas cada;
- credencial, custo e limite não têm dono: cada serviço novo repetiria tudo.

Restrições: o avaliador sobe tudo localmente (gateway SaaS não serve); a aplicação continua em Python/FastAPI.

## Opções consideradas

1. **Biblioteca na aplicação** (ex.: SDK do LiteLLM como import): resolve o formato, mas credencial, orçamento e troca de modelo continuam dentro do deploy da aplicação.
2. **Gateway self-hosted como serviço** (LiteLLM Proxy): API OpenAI-compatível, nomes lógicos (`model_name`), chaves virtuais com orçamento e RPM, retries, fallbacks e timeout por destino, configuração declarativa versionada.
3. **Gateway próprio** (FastAPI escrito por nós): controle total, mas é construir e operar um produto que já existe.
4. **Gateway SaaS**: proibido pelo enunciado (precisa subir local).

## Decisão

Opção 2: LiteLLM Proxy (`ghcr.io/berriai/litellm:v1.102.1`, a versão testada pelo provider-fake) como serviço `gateway` no compose, com a configuração em `gateway/`. **Posição:** a aplicação fala só com o gateway (`http://gateway:4000`, formato OpenAI); o gateway é o único que conhece os providers e suas chaves. A aplicação usa o SDK `openai` apontado para o gateway, com `max_retries=0` (ADR 0004). O gateway fica exposto em `localhost:4000` só para o roteiro de governança.

## Consequências

- Melhor: troca de modelo, credencial, orçamento, limites, retry e fallback saem do deploy da aplicação e vão para um lugar só (ADRs 0002, 0004, 0005, 0006).
- Pior: mais um salto de rede (~0,1 a 0,6 s medidos em F1) e mais uma peça a operar, que precisa de banco para chaves virtuais (ADR 0006).
- O gateway vira ponto único de falha: se ele cai, a aplicação responde 503 explícito (o adaptador converte erro de conexão em `ModelUnavailable`), não fica pendurada.
- Limitação real da ferramenta: ao estourar o timeout de um destino, o LiteLLM desiste, mas **não cancela** a geração no provider (a chamada aparece em `/admin/calls` com `duration_ms` nulo até o provider terminar). Mitigação na aplicação: a F3 cancela os lotes que ainda não começaram quando a tarefa falha (`report.py`).

## Evidência

- `compose.yaml`: o serviço `app` recebe só `GATEWAY_URL` e `GATEWAY_API_KEY`; `docker compose exec app env | grep -i fake` não retorna nada.
- `grep -rE "gpt-fake|claude-fake|FAKE_OPENAI_KEY|FAKE_ANTHROPIC_KEY" app/` não retorna nada.
- Qualquer chamada pela borda aparece em `/admin/calls` com o modelo físico decidido em `gateway/config.yaml`.
