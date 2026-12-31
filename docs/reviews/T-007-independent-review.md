# T-007 — Revisão independente (materiais e busca lexical)

31/12/2026 · Antigravity (`gaplab-tech-lead`, `gaplab-software-architect`, `gaplab-backend-engineer`, `gaplab-frontend-engineer`, `gaplab-qa-engineer`, `gaplab-devops-engineer`) · `gemini/t-007-independent-review` · **Pedir ajustes antes do aceite e merge.**

Commit revisado: `2ca2937148d5247933c0734df015442b6acb4d93` (`codex/t-007-materials`), comparado à base `0053a30`.

---

## 1. Requisitos e critérios avaliados

- Escopo da Fase 2 (`T-007`), aderência ao orçamento **R$ 0** e ausência de invasão de `T-008`/`T-009` ou segredos (`AGENTS.md`, `docs/TASKS.md`, `docs/DECISIONS.md`).
- Contratos OpenAPI v1 (`contracts/http/v1/knowledge.openapi.json`, `contracts/http/v1/study.openapi.json`) e RabbitMQ v1 (`contracts/rabbitmq/v1/message.schema.json`), incluindo `T005-S3` (`Retry-After`) e `T005-I5`.
- Isolamento de dados (`study_db` vs. `knowledge_db`), autorização delegada (`BACKGROUND` vs. `USER`, `D-010`, `D-014`), proteção CSRF/`Origin` e ausência de XSS/vazamento em logs.
- Pipeline assíncrono: upload com validação (`CT-02`, `D-013`), deduplicação SHA-256 (`CT-03`), outbox transacional, redelivery/lease vencida (`CT-04`), retry limitado + DLQ (`CT-05`), exclusão multiversão (`CT-09`) e busca lexical em português (`CT-01`, `CT-06`).
- Cotas locais (`CT-14`), demo pública sem upload (`CT-15`), UI em português do Brasil (`CT-16` até Fase 2), Compose local e CI.

---

## 2. Achados classificados

### Bloqueantes

1. **`mandatory=True` em `knowledge.events` pode prender o worker em loop (`Backend Engineer`, `Software Architect`)**
   - **Evidência:** `services/knowledge/src/worker/main.py:13-27, 45-54`. `assert_topology` declara a exchange `knowledge.events`, mas só cria e vincula fila em `knowledge.commands`. Em `publish()`, os eventos `DocumentReady.v1`, `DocumentFailed.v1` e `DocumentDeleted.v1` são enviados com `mandatory=True` e `confirm_delivery()`.
   - **Impacto:** A fila `study.materials.v1` e seus bindings são declarados por `services/study/src/server.ts:69-84` durante `checkBrokerHealth()`. Se o `knowledge-worker` publicar antes de o `study-api` declarar os bindings (ex.: execução isolada do `knowledge` ou reinício do broker sem estado antes do `study-api`), o RabbitMQ devolve `Basic.Return` (`UnroutableError`), causa rollback da transação de `publish()` e prende o worker em erro a cada 5 s, bloqueando consumo e reconciliação.

2. **Cotas locais de quantidade (`CT-14`) sem cobertura automatizada real (`QA Engineer`)**
   - **Evidência:** `services/knowledge/tests/test_materials.py:132-141` (`test_upload_location_and_quota`) usa `patch.object(Materials, "accept", side_effect=[..., Quota("Aguarde.")])`, impedindo a execução da lógica SQL real de cotas em `services/knowledge/src/api/materials.py:120-132` (`busy`, `active >= 10`, `versions >= 50`). Em `tests/e2e/materials.py:80-81, 101`, testam-se apenas `415` e `413` (> 5 MiB), embora o script imprima `CT-14 OK`.
   - **Critério de ajuste:** Cobrir com teste real contra PostgreSQL (unitário de integração ou em `tests/e2e/materials.py`) os limites de 1 processamento simultâneo, 10 materiais ativos e 50 versões não falhas, além da isenção de `FAILED`/`DELETED`.

### Importantes

1. **Confirmação `USER` antes da validação de vínculo em `delete` (`Software Architect`)**
   - **Evidência:** `services/knowledge/src/api/routes.py:199-203` chama `access(request, collection_id, "DELETE", "USER", uuid4())` antes de `repo.delete(material_id)`.
   - **Impacto:** Contraria `contracts/http/v1/knowledge.openapi.json:6`, segundo o qual falha de validação ou sondagem não gera confirmação. Uma sondagem `DELETE` com `materialId` inexistente devolve `404`, mas já confirmou `USER` em `Study` (renovando eventual sessão demo).

2. **Cookie `gaplab_session` não é renovado nas respostas de `upload` e `delete` (`Backend Engineer`, `Software Architect`)**
   - **Evidência:** `services/knowledge/src/api/routes.py:165-176, 199-203`. Diferente de `list_materials`, `search` e `get_chunk` (que usam `user_response(...)`), `upload` e `delete` descartam `expires` (`repo, _ = ...`) e retornam `JSONResponse` diretamente, sem atualizar `max_age`/`expires` do cookie no navegador (`D-014`).

3. **Condição de corrida intermitente na inicialização do RabbitMQ no Compose (`DevOps` / Diagnóstico em runtime)**
   - **Evidência:** `infra/local/docker-compose.yml:24-37` define `healthcheck: test: ["CMD", "rabbitmq-diagnostics", "-q", "ping"]` com `interval: 5s` e **sem `start_period`** (ver Seção 3 abaixo). Em subidas limpas com volume novo, o healthcheck executando como `root` pode rodar antes de `su-exec rabbitmq rabbitmq-server` criar `/var/lib/rabbitmq/.erlang.cookie`, gerando `eacces` fatal na inicialização do broker.

4. **`isolated_extract` sobrescreve todo o `env` do subprocesso e carece de testes unitários (`Backend Engineer`, `QA Engineer`)**
   - **Evidência:** `services/knowledge/src/worker/extract.py:87-111` usa `subprocess.run(..., env={"PYTHONUTF8": "1"})`, descartando `os.environ` (incluindo `PYTHONPATH` se executado fora da raiz). Além disso, não há testes unitários exercitando `isolated_extract` (timeout 12s, `RLIMIT_CPU`, `RLIMIT_AS`), `is_encrypted` (`extract.py:66-67`) nem `MAX_CHUNKS = 3000` (`extract.py:58-59`).

5. **Mocks excessivos em `PublicApiTests` (`QA Engineer`)**
   - **Evidência:** `services/knowledge/tests/test_materials.py:79-135` mockam `Materials.*` e `uploaded_file`. O parser multipart (`uploaded_file` em `services/knowledge/src/api/routes.py:67-97` — `MAX_BODY`, `max_files=1`, `max_fields=0`) e `handle_error` (`psycopg.Error`/`OSError` -> `503` sanitizado) não possuem testes unitários dedicados.

6. **Lacunas de cobertura no E2E de materiais (`QA Engineer`)**
   - **Evidência:** `tests/e2e/materials.py:95-119` não testa: acesso cruzado entre duas coleções distintas do mesmo usuário; `POST /materials` anônimo sem cookie (`401`); `DELETE` via HTTP enquanto `PENDING`/`PROCESSING`; limpeza de `materials.name IS NULL` após `DELETED`; reenvio do conteúdo de `v1` após `v2` existir (`CT-03`); e `GET /chunks/{chunkId}` em `PENDING`/`PROCESSING` (`409 NOT_READY`).

7. **Lacunas de testes no Frontend e navegador (`QA Engineer`)**
   - **Evidência:** `apps/web/tests/api.test.ts:11-38` não cobre `delay > 15000` nem `data?.retryable === false` (`apps/web/src/api.ts:68-73`); `tests/e2e/browser.mjs:82-98` não testa upload de PDF válido/misto (aviso de cobertura parcial em `Materials.tsx:28-29`) nem criação de nova versão pela UI.

8. **Ausência de teste automatizado de regressão contra XSS (`QA Engineer`)**
   - **Evidência:** `apps/web/src/App.tsx` e `apps/web/src/Materials.tsx` usam JSX seguro (sem `dangerouslySetInnerHTML`), mas não há teste E2E com payload HTML/script em nome de arquivo, título Markdown ou trecho para prevenir regressões.

### Sugestões

- **Frontend (`Frontend Engineer`):**
  - `BroadcastChannel` em `apps/web/src/App.tsx:159-161, 177, 190` trata login em outra aba como expiração da aba atual.
  - Ordem semântica de cabeçalhos (`h2` em `App.tsx:116` antes do `h1` em `Materials.tsx:138`) e espaçamento (`gap`) entre os botões de confirmação de exclusão em `Materials.tsx:188-192`.
- **Backend / Arquitetura (`Backend Engineer`, `Software Architect`, `Tech Lead`):**
  - Usar `.strip()` em `media_type` antes de `;` em `services/knowledge/src/api/routes.py:90`.
  - Verificar cota antes da confirmação `USER` em `upload` (`services/knowledge/src/api/routes.py:170-171`).
  - Padronizar `Retry-After` em `/knowledge/v1/health` `503` (`services/knowledge/src/api/app.py:146-155`).
  - Atualizar comentários desatualizados de `4` para `5` tabelas em `services/knowledge/tests/test_knowledge.py:115, 119`.
  - Considerar índice parcial em `material_versions(status, lease_until) WHERE status='PROCESSING'` para `reconcile` em escala futura.
- **Infra / DevOps (`DevOps Engineer`, `QA Engineer`):**
  - Adicionar `default_type application/json;` nos blocos `403` e timeouts explícitos de proxy em `infra/local/nginx/default.conf:11-40`.
  - Adicionar bloco `concurrency:` em `.github/workflows/ci.yml:1-8` para economizar cota gratuita em pushes seguidos.
  - Trocar `npm install` por `npm ci` em `apps/web/Dockerfile:4` e `services/study/Dockerfile:5`.
  - Rejeitar nomes `"."` e `".."` em `validate_file` (`services/knowledge/src/api/routes.py:48`).

---

## 3. Investigação da falha de inicialização do RabbitMQ

Na primeira tentativa de subida do ambiente isolado (`docker compose -p gaplab-rev-t007 -f infra/local/docker-compose.yml up -d --build --wait`, porta `18148`), o contêiner `rabbitmq` falhou e encerrou com `exit (1)`.

### Evidência coletada
Ao subir apenas o serviço `rabbitmq` no projeto isolado `gaplab-rev-t007-mq` e capturar os logs imediatamente:
```text
rabbitmq-1 | [error] <0.172.0> Error when reading /var/lib/rabbitmq/.erlang.cookie: eacces
rabbitmq-1 | Kernel pid terminated (application_controller) ("{application_start_failure,rabbitmq_prelaunch,...}")
```
Em seguida, testando a imagem `rabbitmq:3.13-alpine` com volume novo (`test_rmq_vol2`) **sem** o `healthcheck` do Compose, o servidor iniciou normalmente e criou `/var/lib/rabbitmq/.erlang.cookie` com `-r-------- 1 rabbitmq rabbitmq` e o diretório `mnesia`.

### Causa raiz
Em `infra/local/docker-compose.yml:24-37`, o serviço `rabbitmq` executa `docker-entrypoint.sh` como `root` antes de baixar privilégios via `su-exec rabbitmq rabbitmq-server`, e define `healthcheck: test: ["CMD", "rabbitmq-diagnostics", "-q", "ping"]` com `interval: 5s` e **sem `start_period`**. Quando o `healthcheck` dispara antes de o `rabbitmq-server` criar o cookie, `rabbitmq-diagnostics` (executado como `root`) inicializa a distribuição Erlang e cria `/var/lib/rabbitmq/.erlang.cookie` com permissão `0400` pertencente a `root:root`. Ao tentar ler o arquivo, o processo `rabbitmq-server` (usuário `rabbitmq`) recebe `eacces` e aborta.

**Correção recomendada:** definir `start_period: 15s` (ou `20s`) e/ou executar o healthcheck como usuário `rabbitmq` (`su-exec rabbitmq rabbitmq-diagnostics -q ping`) ou fixar `RABBITMQ_ERLANG_COOKIE` no ambiente local.

---

## 4. Testes executados e resultados reais

| Verificação | Ambiente / Escopo | Resultado observado |
| --- | --- | --- |
| `git diff --check 0053a30..2ca2937` | Checkout local | **Passou** (`exit 0`) |
| `powershell -ExecutionPolicy Bypass -File ./contracts/Test-Contracts.ps1` | Windows PowerShell 5.1 | **Passou** (`exit 0`; 23 operações HTTP, 5 exemplos RabbitMQ; aviso esperado de validação parcial para `Test-Json`) |
| `node --test services/study/tests/study.test.ts` | Local (Node) | **8/8 passaram** |
| `npm.cmd --prefix apps/web test` | Local (Node) | **9/9 passaram** |
| `npm.cmd --prefix apps/web run typecheck` | Local (sem `apps/web/node_modules`) | **Falhou** (`exit 1` — `react` não instalado localmente; build validado dentro da imagem Docker `web`) |
| `python -B -m unittest discover -s tests -p "test_*.py" -v` | Dentro da imagem `gaplab-rev-t007-knowledge-api` | **29/29 passaram** (`0.647s`) |
| `docker compose -p gaplab-rev-t007 ... up -d --build --wait` (1ª tentativa) | Porta `18148` | **Falhou** em `rabbitmq` (`eacces` em `.erlang.cookie`; limpo com `down -v`) |
| `docker compose -p gaplab-rev-t007-e2e ... up -d --build --wait` (2ª tentativa) | Porta `18148`, 7/7 contêineres `healthy` | **Passou** |
| `tests/e2e/recovery.py` | Via `compose exec -T knowledge-worker` em `gaplab-rev-t007-e2e` | **Passou** (`CT-05`, `CT-04` redelivery/lease, `T005-I6`, `CT-09` durante `PROCESSING`) |
| `tests/e2e/materials.py` | Via `compose exec -T knowledge-api` em `gaplab-rev-t007-e2e` | **Passou** (`CT-01/03/08/14/15`, `CT-09`, `CT-02/06`; limpo com `down -v`) |
| `node tests/e2e/browser.mjs` | Chrome headless contra `http://localhost:18148` (`gaplab-rev-t007-e2e`) | **Passou** (`CT-16 T-007 OK`, incluindo largura móvel e demo; ambiente limpo com `down -v`) |

### Pontos que dependem de decisão / próxima ação
- **Codex (autor da T-007):** corrigir os 2 bloqueantes e os achados importantes prioritários (especialmente `mandatory=True`/topologia, confirmação `USER` em `delete`, renovação de cookie em `upload`/`delete`, `start_period` do RabbitMQ no Compose, `env` do subprocesso `isolated_extract` e cobertura real de `CT-14`) em `codex/t-007-materials`.
- **Gustavo:** decidir se o ajuste na condição de corrida do `healthcheck` do RabbitMQ e os demais itens importantes entram ainda nesta revisão da `T-007` antes do aceite e merge na `main`.
