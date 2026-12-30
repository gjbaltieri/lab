# T-006 — Revisão independente da fundação local

## Reconferência final de 354049d — 30/12/2026

**Pedir ajustes antes do merge.** Comparei [354049d](https://github.com/gjbaltieri/lab/commit/354049ddc12f2ce96aeabae19eb3dd658b7986fc) com `964b975` e os critérios da revisão `72bfec1`. O bloqueante anterior de persistência foi corrigido. A nova etapa de integração falha ao preparar o teste.

### Bloqueante — preparação do banco na CI (R3)

Em `.github/workflows/ci.yml:142`, o job `integration-compose` envia `DROP DATABASE IF EXISTS study_upgrade_test; CREATE DATABASE study_upgrade_test;` em um só argumento `psql -c`. Reproduzi no PostgreSQL 16 descartável, sem rede ou volumes do projeto. O servidor trata o lote como uma transação e devolve `ERROR: DROP DATABASE cannot run inside a transaction block` (saída 1). O job para antes da migração, da espera pelo worker e das verificações do RabbitMQ.

**Correção testada em isolamento.** Manter a conexão ao banco postgres e separar as instruções em dois argumentos na mesma chamada.

```sh
psql -U gaplab_admin -d postgres -v ON_ERROR_STOP=1 \
  -c "DROP DATABASE IF EXISTS study_upgrade_test;" \
  -c "CREATE DATABASE study_upgrade_test;"
```

No mesmo contêiner descartável, a preparação com dois argumentos funcionou. Em esquema vazio, apliquei 001 e 002 e inseri uma sessão PRIVATE. Em esquema separado, carreguei a versão anterior com usuário, coleção privada e sessões AUTH e DEMO. Após a atualização, a consulta com junção entre sessões, usuários e coleções retornou a coleção anterior tanto para a sessão convertida quanto para uma nova sessão PRIVATE do mesmo usuário. A terceira sessão continuou DEMO. Para aceite, repetir o job completo no commit corrigido e comprovar que chega até as verificações do broker e termina com sucesso.

### Retorno sobre os achados anteriores

- **Migração de Study — corrigida.** Apliquei o SQL original de `40ade2a`, inseri sessões sintéticas AUTH e DEMO e executei 001 e 002 de `354049d`, cada arquivo em uma transação. Confirmei AUTH → PRIVATE, DEMO preservada e `sessions_mode_check` restrita a DEMO/PRIVATE. Em `services/study/src/server.ts`, o executor usa bloqueio consultivo e registra cada arquivo na transação da migração. Os reinícios, login e recuperação da coleção anterior foram relatados pelo autor no handoff. Minha reprodução cobriu o SQL.
- **R1 — causa corrigida.** A API aplica a migração no ciclo de inicialização, sob bloqueio em `services/knowledge/src/db.py`. O worker importa o módulo de persistência e só consulta a prontidão. Os testes confirmam ausência de migração no worker e falha explícita da API se a migração falhar. A recuperação automática da API com banco atrasado não foi demonstrada.
- **R2 — correção transacional confirmada por inspeção, cobertura parcial.** Em `services/study/src/store.ts`, a interação e a renovação usam a mesma transação, com verificação de validade e revogação. O teste em `services/study/tests/study.test.ts:310–341` acessa diretamente Study em memória, extrai apenas o par nome/valor e reenvia manualmente o cookie de t0 em t+25h. Isso ignora o Max-Age de 24h e comprova apenas a validade no servidor. Validar com cliente que respeite a expiração e receba a renovação pelo fluxo público de Knowledge quando disponível. Permanecem sem teste a falha entre gravações e a duplicação concorrente no PostgreSQL.
- **R3 — parcial.** O workflow agora aguarda `topology_ready` e compara cinco ligações e duas DLQs. Além do bloqueante acima, a listagem não comprova a entrega de uma mensagem rejeitada à DLQ correta. Para T005-I6, seguem pendentes o teste de roteamento real e a comparação de respostas HTTP com o OpenAPI, inclusive a documentação de cadastro e login.

### Verificação independente

Três subagentes nativos revisaram o commit em paralelo, em modo somente leitura. QA (`/root/upgrade`) conferiu a migração e os cenários de instalação e atualização. DevOps (`/root/opsfinal`) avaliou a inicialização e a CI. Ambos identificaram o erro na preparação do banco. Backend (`/root/sessions`) verificou a transação e a limitação do teste de cookie. O Codex executou os testes locais e reproduziu o bloqueante.

O [handoff do autor em 354049d](https://github.com/gjbaltieri/lab/blob/354049d/docs/HANDOFF.md#L453-L455) registra sete contêineres ativos na instalação limpa, duas migrações, quatro tabelas de Knowledge e prontidão do worker. No navegador, o autor abriu e encerrou a demo. Esse cenário não exercitou a expiração. Na atualização com dois reinícios, o autor registrou login e listagem da coleção anterior com HTTP 200 e cadastro com 201. A CI proposta usa uma adaptação do SQL atual e executa a migração 002 diretamente, sem testar o executor de migrações da aplicação.

Passaram `./contracts/Test-Contracts.ps1`, `npm.cmd --prefix services/study run typecheck`, `node --test services/study/tests/study.test.ts` (8/8), `python -B -m unittest discover -s tests` no ambiente virtual de Knowledge (9/9, aviso de depreciação do Starlette) e `git diff --check` contra `964b975` e `d0385ac`. Não executei a CI remota, o Compose completo ou o navegador. Nenhuma alteração na implementação.

## Reconferência de 964b975 — 30/12/2026

**Pedir ajustes antes do aceite.** Comparei [964b975](https://github.com/gjbaltieri/lab/commit/964b975d100fc245d63e2c6200c0cfbe0cbcec3f) com o pai `40ade2a`. A instalação nova e a atualização com dados existentes têm resultados diferentes.

### Bloqueante reproduzido — atualização de Study

Em `services/study/migrations/001_init.sql:9–12`, a lista de modos permitidos mudou de DEMO/AUTH para DEMO/PRIVATE dentro de `CREATE TABLE IF NOT EXISTS`. O servidor executa apenas esse arquivo (`services/study/src/server.ts:23–24`). Se a tabela já existir, a restrição antiga permanece. Cadastro e login passam a criar sessões PRIVATE (`services/study/src/app.ts:141,169`) e a gravação falha. No cadastro, a criação do usuário precede a da sessão.

**Reprodução independente.** Em PostgreSQL 16 descartável, sem rede ou volumes do projeto, apliquei em um esquema vazio o SQL de 964b975 e inseri uma sessão sintética PRIVATE com sucesso. Em outro esquema, apliquei primeiro o SQL de 40ade2a e depois o de 964b975. A consulta a `pg_get_constraintdef` confirmou DEMO/AUTH. A mesma inserção falhou em `sessions_mode_check`. O teste reproduz a falha de persistência, sem chamar o login HTTP.

**Correção esperada.** Adicionar e executar uma migração incremental e transacional para atualizar a restrição e converter as sessões AUTH ou invalidá-las explicitamente. Preservar usuários, coleções e sessões DEMO válidas. Testar instalação limpa, atualização com registros antigos, reinício repetido, login e listagem da coleção anterior sem apagar volumes.

### Ressalvas importantes

Os três riscos abaixo decorrem da leitura de `964b975`. Os critérios são verificações propostas para a próxima entrega. Não reproduzi falhas de concorrência, interrupções entre gravações ou falhas da CI remota.

#### R1 — Inicialização do Knowledge

**Evidência.** Em `services/knowledge/src/worker/main.py:6`, o worker importa `PgKnowledgeStore` do módulo HTTP. Com `DATABASE_URL` definida, o módulo cria a aplicação e aplica a migração durante a importação (`services/knowledge/src/api/app.py:198,279–280`). Isso ocorre antes do tratamento de falhas do worker. Depois, `ensure_schema_ready` reaplica o SQL a cada ciclo bem-sucedido de 30 segundos (`main.py:25–26,39–50`).

**Risco.** A API e o worker podem tentar criar os mesmos objetos em paralelo. Se o banco estiver indisponível na importação, o processo pode encerrar antes da primeira tentativa de recuperação.

**Critérios de aceite**

- Importar o módulo de persistência sem abrir conexão nem alterar o esquema. Serializar a migração e demonstrar que dois ciclos normais do worker não repetem o SQL de criação.
- Iniciar API e worker juntos com banco vazio e repetir com volume existente. Confirmar a extensão vector e as quatro tabelas antes de sinalizar prontidão.
- Atrasar a disponibilidade do banco e confirmar recuperação automática, sem sinalizar saúde prematuramente. Registrar a chegada do worker a `topology_ready`.

#### R2 — Renovação delegada da sessão DEMO

**Evidência.** O teste de GET direto em t+23h e t+25h passou com renovação do cookie. No fluxo delegado, `services/study/src/store.ts:373–385` usa duas chamadas independentes a `pool.query`. Primeiro grava a interação com `ON CONFLICT DO NOTHING`. Só atualiza o prazo quando a inserção cria uma linha. O UPDATE filtra apenas pelo identificador. A renovação direta também retorna o prazo calculado sem conferir quantas linhas atualizou (`store.ts:302–308`).

**Risco.** Se a segunda gravação falhar, a repetição com o mesmo identificador pode ignorar uma renovação ainda pendente. Uma revogação concorrente também pode resultar na comunicação de um prazo indevido.

**Critérios de aceite**

- Gravar a interação e renovar em uma transação. Injetar falha entre as operações e repetir com o mesmo identificador. Confirmar uma única renovação efetiva, inclusive com requisições duplicadas em paralelo.
- Nos dois fluxos, confirmar na gravação que a sessão é DEMO, está válida e não foi revogada. Se nenhuma linha for atualizada, não anunciar novo prazo. Atividade de fundo não deve prorrogar a sessão.
- Com relógio controlado, executar somente uma interação de usuário via Knowledge em t+23h. Verificar o cookie do cliente e o prazo persistido, depois confirmar acesso em t+25h. Repetir sem atividade e confirmar expiração.

#### R3 — Cobertura da CI e pendência T005-I6

**Evidência.** A CI usa `npm ci` e Compose. Em `.github/workflows/ci.yml:76,141`, a espera cobre PostgreSQL, RabbitMQ e as duas APIs. O comando `rabbitmqctl list_bindings` imprime as ligações sem comparar o resultado com o contrato. Study declara quatro eventos em `services/study/src/server.ts:33–47`. O worker declara a rota de comando em `services/knowledge/src/worker/main.py:9–22`. O verificador estático não compara respostas HTTP reais e o OpenAPI ainda não descreve cadastro e login.

**Risco.** A CI pode passar com o worker indisponível, uma rota ausente ou uma fila de mensagens rejeitadas (DLQ) mal configurada. Uma instalação limpa também deixa escapar o bloqueante de atualização descrito acima.

**Critérios de aceite**

- Aguardar com limite de tempo a prontidão do worker. Verificar `ProcessDocument.v1` em `knowledge.process.v1` e os quatro eventos em `study.materials.v1` — `DocumentReady.v1`, `DocumentFailed.v1`, `EmbeddingStatusChanged.v1` e `DocumentDeleted.v1`.
- Em ambiente isolado, comprovar roteamento para cada fila e destino de rejeição sem reenfileiramento na respectiva `.dlq`. Demonstrar que o job falha com worker ausente, ligação removida ou DLQ incorreta.
- Cobrir instalação limpa e atualização do Study a partir de `40ade2a`. Completar a descrição de cadastro e login, resolver referências dos esquemas e confrontar códigos e corpos reais de sucesso e erro com o OpenAPI.

### Correções confirmadas e limites

- Rota da demo, modo PRIVATE, nomes de campos de coleção e tratamento de JSON inválido ajustados. O checkout do Gemini mostrou `i/lf w/lf attr/text eol=lf`. Com GATEWAY_PORT=18081 sem sobrescrever PUBLIC_ORIGIN, o Compose resolveu as duas origens para `http://localhost:18081`.
- No worktree limpo de 964b975, passaram `./contracts/Test-Contracts.ps1`, typecheck de Study e Web, `node --test services/study/tests/study.test.ts` (6/6) e `python -B -m unittest discover -s tests` no ambiente virtual de Knowledge (8/8). `git diff --check` passou no incremento e contra a main.
- Não repeti a subida completa, o build web, a CI remota ou o teste de navegador. Os resultados da subida limpa do autor estão no handoff do commit revisado. Não houve alteração na implementação, merge ou início da T-007.

## Parecer anterior — 34679e5 e 40ade2a

30/12/2026 · Codex · `codex/t-006-independent-review` · **Pedir ajustes antes do aceite.**

Revisei [34679e5](https://github.com/gjbaltieri/lab/commit/34679e51e63faab579807e3bb56eee7d07828b14) contra `d0385ac` e [40ade2a](https://github.com/gjbaltieri/lab/commit/40ade2ae57cfa0ab656d7a99546dae7f819486c5) contra o primeiro commit. O segundo altera apenas a porta publicada no Compose, o exemplo de ambiente e o handoff. As quatro falhas abaixo continuam na ponta da branch.

## Bloqueantes de 34679e5 mantidos em 40ade2a

1. **Knowledge sinaliza prontidão sem esquema.** O Dockerfile da API (linha 6) copia a migração. O inicializador do PostgreSQL cria bancos, permissões e extensão. Nenhum comando de inicialização aplica `services/knowledge/migrations/001_init.sql`. A saúde executa apenas `SELECT 1` para o banco, mas a consulta de fonte usa três tabelas (`services/knowledge/src/api/app.py:70,82–85`). No ambiente ativo, encontrei a extensão vector e **zero das quatro tabelas** apesar do HTTP 200. Aplicar a migração antes de liberar a API e o worker, com falha explícita. Em banco novo, verificar as quatro tabelas, reabrir sem perda e testar validateSource com PostgreSQL real, inclusive fonte inexistente.

2. **O cliente v1 e a implementação Study divergem.** O contrato em `contracts/http/v1/study.openapi.json:11,126,499–555` usa `/demo-sessions`, modo `PRIVATE`, entrada `name` e saída `collectionId/name`. O servidor e a SPA usam `/demo/sessions` e `AUTH`. Study usa `title` e `id/title` (`services/study/src/app.ts:111,139,167,251,272,284–293`, `apps/web/src/App.tsx:3–14`). O POST da rota documentada com origem válida e sem cookie devolveu 401 em memória. A rota da SPA criou a demo, cuja listagem trouxe `id,title,visibility`. Códigos como `UNAUTHORIZED` também divergem do enum Error. Alinhar os dois clientes e os serviços ao contrato, documentar registro e login e testar respostas reais contra os esquemas, inclusive falhas e JSON malformado.

3. **A sessão demo expira mesmo com uso válido (D-014, CT-15).** Em teste com relógio controlado no InMemoryStudyStore, criei a demo em t0. GET de sessão em t+23h retornou 200 com o mesmo expiresAt, sem renovar cookie. Em t+25h retornou 401, embora a última atividade tivesse ocorrido duas horas antes. O handler de leitura apenas consulta o estado (`app.ts:239–252`). A renovação delegada em `store.ts:351–369` atualiza o banco, mas o navegador continua limitado pelo Max-Age inicial (`app.ts:118`). Definir uma política coerente entre o prazo do servidor e o cookie nos dois caminhos. Testar com navegador, BACKGROUND, repetição USER, logout e interação negada.

4. **Inicialização dependente do checkout no Windows.** `infra/local/docker-compose.yml:15` monta diretamente `postgres/01-init-dbs.sh`. Com `core.autocrlf=true`, `git ls-files --eol` mostrou índice LF e arquivo CRLF na revisão, contra LF no worktree do Gemini. Passei ao Bash do contêiner somente a linha 2, preservando os bytes. CRLF retornou código 2 por opção inválida em pipefail e LF retornou 0. Declarar `*.sh text eol=lf` em `.gitattributes` e testar checkout novo com volume descartável. A validação do autor em LF não cobre esse caso.

## Importantes

- **40ade2a — porta e origem.** Com apenas `GATEWAY_PORT=18080`, o Compose publica 18080, mas Study e Knowledge mantêm `PUBLIC_ORIGIN=http://localhost:8080` (`infra/local/docker-compose.yml:47,72,118`). O handler respondeu 403 ao POST da SPA com origem 18080. Derivar a origem local padrão da porta, preservar configuração explícita e documentar as duas variáveis. Confirmar 201 com origem correta e 403 com origem divergente nas duas portas.
- **RabbitMQ e T005-I6.** `services/study/src/server.ts:31–42` declara a fila de Study durante o healthcheck, sem vinculá-la à exchange de eventos. `rabbitmqctl list_bindings` confirmou a ligação de ProcessDocument.v1 e nenhuma de knowledge.events para study.materials.v1. A projeção é opcional. Se ativa, declarar as ligações no início e validar encaminhamento e DLQ. Se adiada, registrar isso e não apresentar a fila como funcional. O verificador estático não exercita roteamento, e `Test-Contracts.ps1` ainda injeta Source manualmente. A política T005-I5 foi escrita, mas falta comprovar compatibilidade por teste.
- **CI e reprodutibilidade.** Em `.github/workflows/ci.yml`, o fallback de npm ci para npm install pode ocultar divergência do lockfile. Exigir instalação reprodutível e adicionar verificação de integração isolada para detectar migração ausente e divergência HTTP. O pipeline atual não executa Compose.

## Evidências e limites

- `git diff --check` passou nos dois recortes. `docker compose -f infra/local/docker-compose.yml config --quiet` foi executado nos dois checkouts. Conferi a configuração efetiva de porta e origem sem imprimir credenciais.
- `./contracts/Test-Contracts.ps1` passou nas 23 operações e nos exemplos. No checkout do segundo commit com dependências já disponíveis, executei typecheck de Study e Web, `node --test services/study/tests/study.test.ts` (5/5) e `python -B -m unittest discover -s tests` no ambiente virtual de Knowledge (5/5). O código desses testes e serviços é idêntico nos dois commits.
- No projeto já ativo `gaplab-t006-lf-34679e5`, sete contêineres em execução. GET da raiz e das duas rotas de saúde retornou 200. Os dois POST internos pelo gateway retornaram 403. O PostgreSQL negou CONNECT cruzado nos dois sentidos. Consulta de catálogo verificou a ausência de materials, material_versions, chunks e outbox_events no schema public de knowledge_db. O nome do projeto identifica o ambiente observado, sem atestar a origem das imagens.
- Não recriei volumes, não instalei dependências e não repeti a subida limpa, o build da Web, a CI remota ou o ensaio de persistência do Gemini. A porta alternativa foi verificada por configuração e handler local, sem segunda implantação. T-007 permanece fora do escopo.
