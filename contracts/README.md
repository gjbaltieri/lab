# GapLab — Proposta de estrutura e contratos v1

T-005 · Fase 1 · Base `35d5477` · Em revisão. Este diretório contém especificações e verificações estáticas. As rotas, campos, limites de strings, nomes de filas e códigos HTTP são propostas para aprovação.

## Onde ficará cada responsabilidade

| Caminho proposto | Responsabilidade e dados |
| --- | --- |
| `apps/web/src/` | React e TypeScript. Fluxos em pt-BR e clientes de Study e Knowledge. Sem acesso aos bancos ou ao broker. |
| `services/study/{src,migrations,tests}/` | Node.js e TypeScript. Identidade, coleções, exercícios, tentativas e revisão. Só Study DB. |
| `services/knowledge/src/{api,worker,domain}/` | FastAPI e worker Python. Mesmo contexto e regras para arquivos, versões, processamento e índice. Só Knowledge DB, pgvector e volume privado. |
| `services/knowledge/{migrations,tests}/` | Evolução e testes exclusivos de Knowledge. |
| `infra/local/` | Futuro Compose com dois bancos lógicos e credenciais isoladas, volumes persistentes e RabbitMQ na rede interna. Reservado para T-006. |
| `tests/e2e/` | Futuros cenários de navegador e autorização de ponta a ponta. |
| `contracts/` | Única parte da árvore técnica materializada na T-005. Sem pacotes, servidor ou implantação. |

A fronteira entre serviços é HTTP ou mensagem versionada. Cada serviço controla migrações, transações e acesso aos próprios dados. Nenhum modelo de persistência é compartilhado. Na execução local futura, verificar saúde das dependências antes dos consumidores, reinício com volumes preservados e negação de acesso cruzado. Não expor bancos, fila ou storage ao navegador. O funcionamento local independe de nuvem, modelo pago ou hospedagem (D-001, D-004 a D-008).

## HTTP

- [Study v1](http/v1/study.openapi.json) — base `/study/v1`, sessão, autorização de coleção, questões, prática, histórico e progresso.
- [Knowledge v1](http/v1/knowledge.openapi.json) — base `/knowledge/v1`, importação, estado, busca, referências e exclusão.

OpenAPI 3.1, JSON UTF-8 salvo upload multipart. IDs opacos UUID, instantes UTC com Z e datas de revisão locais. A versão pública está na base da rota. Os nomes em monoespaçado abaixo identificam operações nas especificações.

### Identidade e isolamento (D-007, D-010, D-014)

1. Mesma origem, cookie opaco `gaplab_session` com `Path=/`, `HttpOnly`, `SameSite=Lax` e `Secure` em HTTPS. Nos dois OpenAPIs todo POST ou DELETE público, inclusive `startDemo`, exige `Origin` exatamente igual à origem pública configurada (esquema, host e porta). Ausente, nulo ou divergente resulta em 403 antes de criar, renovar ou delegar sessão. Não registrar cookies, cabeçalhos internos, arquivos, respostas ou consultas privadas. Respostas pessoais sem cache compartilhado. A biblioteca e o fluxo de entrada privada cabem à T-006.
2. Apenas `startDemo` dispensa sessão no navegador. Cada chamada cria sessão distinta para coleções públicas de exemplo, prática e resultados próprios. Negar upload, exclusão, autoria e edição. Study verifica primeiro se o prazo venceu. Uma sessão expirada retorna 401 e não pode ser reativada. Remover dados temporários mesmo sem novo acesso. Cada interação válida autorizada, inclusive `getSession` por iniciativa do usuário, fixa a expiração da demo em 24 h a partir da atividade, sem somar ao prazo anterior. Não usar `getSession` para sondagem. Requisições rejeitadas e encerramento não renovam.
3. Knowledge extrai a sessão do cookie, descarta cabeçalhos de identidade ou delegação vindos do cliente e chama `POST /study/v1/internal/collections/{collectionId}/authorization` por canal interno protegido. Exigir simultaneamente Bearer de Knowledge e `X-Delegated-Session` com o valor opaco da sessão. Knowledge determina `action`, classifica a interação (`USER` ou `BACKGROUND`) e gera `interactionId`, reutilizado nos reenvios internos. Study revalida sessão e permissão a cada chamada sem consultar Knowledge. Renova somente na primeira autorização USER por sessão e interação. Sondagens de estado são BACKGROUND. O retorno 200 contém `ownerId` opaco da coleção para cota e deduplicação e `expiresAt` UTC. O identificador não é fornecido pelo navegador nem identifica o visitante da demo. Knowledge ainda valida coleção → material → versão → trecho. Sem Study, responder 503 sem usar cache para autorizar.
4. Na direção inversa, Study primeiro autoriza a coleção. Depois envia somente `Source` a `POST /knowledge/v1/internal/collections/{collectionId}/sources/validate` com Bearer próprio de Study, sem cookie ou sessão delegada. Knowledge não retorna ao Study nem renova a sessão. Confere a cadeia e o estado na origem. 204 sem corpo confirma o vínculo em READY, 404 indica vínculo inválido ou fonte indisponível (inclusive DELETING e DELETED), 409 indica versão ainda não pronta. Não devolver texto nesse endpoint. Em histórico e reenvios, se não houver confirmação, omitir o identificador e marcar `UNAVAILABLE`. `NONE` indica ausência de vínculo. A abertura pelo navegador em `getChunk` exige nova autorização. Não preencher texto autoral com cópias automáticas da fonte.

**Exemplo de renovação.** Para abrir um trecho, Knowledge pede autorização BACKGROUND antes de verificar o vínculo. Se o trecho for de outra coleção, encerra sem renovação. Se for válido, confirma USER com o mesmo identificador antes de liberar os dados. Study verifica novamente a permissão e o prazo. Uma expiração entre as duas chamadas impede a entrega. A autorização preliminar não consome a confirmação. Uma consulta de busca sem vínculo prévio pode usar USER diretamente após validar a entrada.

**Compatibilidade da proposta.** Esta revisão substitui o 204 anterior de `authorizeCollection` e exige novos campos e cabeçalhos. As mudanças na v1 ainda não publicada como serviço devem ser adotadas em conjunto por ambos os consumidores antes do aceite. Nenhuma rota interna deve ficar acessível pelo ingresso público.

### Jornada de materiais (RF-02 a RF-04, RF-08 e RF-09)

- `uploadMaterial` recebe um arquivo, valida tipo, tamanho e cota no servidor e reserva capacidade atomicamente. PDF sem texto é rejeitado, PDF misto informa páginas ausentes em `PARTIAL`, Markdown usa seção. Cotas numéricas de [REQUIREMENTS](../docs/REQUIREMENTS.md) continuam candidatas. Falhas síncronas usam 413, 415 ou 422. Erros descobertos após aceitação aparecem em `FAILED` com código seguro. Liberar reservas após falha.
- Responder 202 com `Location` de `getMaterialStatus` somente após arquivo durável e transação de metadados e outbox. Em disputa por proprietário, coleção e hash, retornar a versão existente autorizada com 200. Não divulgar duplicatas alheias. Reconciliar objetos órfãos. Consultar com intervalo crescente até READY ou FAILED e interromper ao perder sessão ou acesso.
- PENDING → PROCESSING → READY requer índice lexical utilizável. Falha temporária retorna a PENDING, falha final leva a FAILED. Embeddings são independentes. Em `searchCollection`, se HYBRID não estiver disponível, devolver resultados lexicais com `modeUsed=LEXICAL`. Sem correspondências, responder 200 e lista vazia. Renderizar texto simples. `getChunk` localiza página ou seção da versão original.
- `deleteMaterial` bloqueia imediatamente todas as versões na origem em DELETING e agenda reconciliação. Nova solicitação autorizada enquanto em limpeza pode retornar 202 novamente. Após DELETED, retornar 404 sem recriar efeitos. Reconciliar arquivos, índices, projeções, vetores e caches. Não manter captura de trecho em tentativas. O registro terminal interno conserva apenas o necessário para impedir reaparecimento.

### Jornada de estudo (RF-05 a RF-07 e RF-12)

- Em coleção privada própria, criar questão com assunto e resposta textual. A listagem para prática não inclui a solução. Somente o autor acessa `getExerciseForEdit`. Cada edição exige versão anterior vigente, cria nova versão e retorna 409 se desatualizada. Remover texto manual afeta a nova versão. As antigas permanecem congeladas para auditoria (D-011). Em cada uma, remover o acesso aos dados derivados da fonte excluída.
- `submitAttempt` exige Idempotency-Key. Reautorizar antes de consultar a chave no escopo da identidade, exercício e sessão de prática quando aplicável. Na demo usar a sessão isolada. Para estudante privado sem sessão de prática explícita, usar identidade estável. Comparar versão e resposta com a submissão original antes de verificar a versão corrente. Mesma entrada retorna o mesmo resultado, inclusive após edição, com referência reavaliada. Entrada divergente retorna 409. Chave nova para versão obsoleta retorna 409. Persistir chave, tentativa e revisão na mesma transação, serializando a atualização por estudante e exercício.
- `getAttempt` reabre resposta e correção da versão original. Uma falha agenda o dia seguinte e reinicia a sequência. Acertos agendam 1, 3, 7, 14, 30 e depois 30 dias. Calcular pela data civil de America/Sao_Paulo, inclusive às 23h59 (D-012). `listReviews` inclui itens futuros. Em `getProgress`, agrupar por assunto das questões, contar tentativas da versão respondida e incluir assuntos sem tentativas como “não avaliado”. Exibir tamanho da amostra.

### Falhas

Usar `Error` com mensagem segura, código estável, identificador de correlação e indicação de repetição. 400 para formato inválido, 401 para sessão inválida ou expirada, 403 para ação proibida, 404 para recurso ausente ou fora do escopo, 409 para conflito, 429 para cota e 503 para dependência indisponível. Em 429/503 respeitar Retry-After quando fornecido. Repetir automaticamente apenas operações idempotentes, preservando a chave de tentativa. Não incluir IDs privados ou detalhes de stack nas mensagens.

## RabbitMQ

[JSON Schema 2020-12](rabbitmq/v1/message.schema.json) e [cinco exemplos sintéticos](rabbitmq/v1/examples.json). Proposta de exchanges diretas duráveis `knowledge.commands` e `knowledge.events`. Chave de roteamento igual ao campo `type`. O arquivo permanece no volume privado.

| Tipo | Produtor → consumidor | Efeito |
| --- | --- | --- |
| ProcessDocument.v1 | Knowledge API → worker | Processar versão elegível uma vez por efeito e etapa. |
| DocumentReady.v1 | Knowledge worker → Study | Registrar disponibilidade lexical na projeção. |
| DocumentFailed.v1 | Knowledge worker → Study | Registrar falha definitiva com código seguro. |
| EmbeddingStatusChanged.v1 | Knowledge worker → Study | Atualizar somente o estado vetorial. |
| DocumentDeleted.v1 | Knowledge → Study | Invalidar todas as versões do material. versionId identifica a versão corrente na exclusão. |

- Fila de comandos `knowledge.process.v1`, fila de eventos `study.materials.v1`, cada uma com DLQ própria de sufixo `.dlq`. A projeção de Study é opcional e jamais autoriza leitura. Não enviar tokens, texto extraído, nomes de arquivo ou conteúdo pessoal.
- Gravar estado e outbox juntos na origem, inclusive resultados e exclusão. Publicar mensagens persistentes, verificar roteamento e confirmação antes de marcar envio. Repetir com o mesmo eventId em confirmação incerta. Entrega pelo menos uma vez. Consumidor valida esquema, igualdade dos dois materialId, vínculo de versão na origem ou no registro terminal e permissão de processamento antes do efeito. Study não consulta tabelas privadas de Knowledge.
- Deduplicar por consumidor e eventId. Persistir efeito e registro de consumo antes do ACK. No worker reservar versão e etapa com prazo e identificador de execução. Recuperar trabalhos expirados e impedir conclusão por execução antiga. Falhas transitórias usam espera crescente e número limitado de tentativas. Mensagens inválidas ou esgotadas vão à DLQ. Reprocessar sob controle após diagnóstico e nova verificação de estado. Documento inválido é falha de negócio, sem repetição infinita.
- `schemaVersion` é a versão do formato, `versionId` identifica conteúdo e `aggregate.revision` ordena alterações por material. Comparar revisões por versão e dimensão lexical ou vetorial. Uma atualização vetorial não deve descartar uma conclusão lexical anterior ainda válida. Exclusão é terminal para o material inteiro, mesmo recebida primeiro. Bloquear escritas tardias também no momento de confirmar a transação.

## Evolução e validação

Mudanças incompatíveis exigem aprovação, nova versão paralela de rota ou mensagem, exemplos e testes de produtor e consumidor antes da migração. **Política para objetos fechados e `schemaVersion` (`T005-I5`):** enquanto `additionalProperties: false` e `schemaVersion: 1` estiverem ativos nos esquemas `v1`, nenhum produtor pode emitir campos extras sem nova versão paralela (`v2`) e teste prévio de compatibilidade com consumidores anteriores (inclusive para futuros metadados vetoriais da Fase 4). Remover a versão anterior só após migrar clientes e drenar mensagens antigas, inclusive DLQ.

Na raiz, com Python 3.9+ disponível como `python`, escolher o comando do ambiente. Nenhum instala pacotes.

| Comando | Cobertura |
| --- | --- |
| `python -B contracts/check_contracts.py` | Estrutura das duas APIs, referências, segurança declarada, erros, identidade, Source e estrutura dos exemplos RabbitMQ. |
| `powershell.exe -NoProfile -File ./contracts/Test-Contracts.ps1` | Windows PowerShell 5.1 executa a verificação portátil acima e avisa que a validação é parcial. |
| `pwsh -NoProfile -File ./contracts/Test-Contracts.ps1` | A partir do PowerShell 7.5, também executa Test-Json com casos positivos e negativos de mensagens, Material e Exercise. |

Essas verificações não validam integralmente o OpenAPI nem comprovam segurança em execução. Na integração futura, testar falta de cada credencial interna, cabeçalho de delegação forjado pelo navegador, origem ausente ou divergente, reenvio com o mesmo interactionId e acesso após 24 h. Verificar que a validação interna não entrega texto, não prolonga a sessão e não consulta Study de volta.

| Verificação futura | Evidência esperada |
| --- | --- |
| CT-01 a CT-05, CT-14 | Upload durável, cota concorrente, reenvio e queda antes do ACK sem duplicação. |
| CT-06 e CT-07 | Busca lexical sob falha vetorial e benchmark reproduzível. |
| CT-08, CT-09 e CT-15 | Isolamento, revogação com cache, expiração sem atividade e exclusão mesmo com eventos atrasados. |
| CT-10 a CT-13 e CT-16 | Correção histórica, calendário, conflito de chave, progresso e jornada por teclado. |

Para a revisão externa, confirmar especialmente autenticação delegada, escopo da chave, formato de resposta textual, limites, critério de correção, rotas públicas e internas, política de repetição e retenção de registros terminais. A proposta deixa a implementação e as decisões pendentes para aprovação separada.
