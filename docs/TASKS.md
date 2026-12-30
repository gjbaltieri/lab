# Backlog e controle de trabalho

Gustavo autorizou a T-007 na Fase 2 a partir de `0053a30`. Codex implementa em `codex/t-007-materials` e Antigravity revisa. As tarefas seguintes permanecem em `TODO`.
Estados: `TODO`, `IN_PROGRESS`, `IN_REVIEW`, `BLOCKED`, `DONE`. A reserva deve ser autorizada pelo usuário; atualizar uma tarefa antes de abrir outra que toque no mesmo escopo.

| ID | Fase | Tarefa | Responsável sugerido | Depende de | Estado |
| --- | --- | --- | --- | --- | --- |
| T-001 | 0 | Revisar produto, requisitos e escopo sem editar código | Gemini | — | DONE |
| T-002 | 0 | Revisão independente de domínio, arquitetura, testes e custo | Codex | T-001 entregue | DONE |
| T-003 | 0 | Consolidar propostas e aprovar decisões iniciais | Gustavo | T-001, T-002 | DONE |
| T-004 | 0 | Analisar opções de hospedagem, cotas e plano de teste | Gemini ou Codex | T-003 | DONE |
| T-005 | 1 | [Propor estrutura de código e contratos versionados](../contracts/README.md) | Codex | Aprovação fase 1 | DONE |
| T-006 | 1 | Ambiente local e CI; isolamento e autenticação | Gemini | T-005 aprovado | DONE |
| T-007 | 2 | [Upload, processamento e busca lexical](T-007.md) | Codex | T-006 | IN_REVIEW |
| T-008 | 3 | Exercícios, tentativas e revisão | A definir | T-006, T-007 | TODO |
| T-009 | 4 | Busca híbrida, benchmark e resiliência | A definir | T-007, T-008 | TODO |
| T-010 | 5 | Validar e publicar piloto gratuito | A definir | T-004, T-009 e aprovação | TODO |

## Pendências da revisão T-005

Referência [55a06b4, seção 3](https://github.com/gjbaltieri/lab/blob/55a06b44e9750a1d77ab84aadc827cbfab18a1f7/docs/reviews/T-005-independent-review.md). Itens para planejamento, sem reserva ou autorização de execução.

| ID | Impacto | Fase e tarefa sugerida | Pendência e critério de aceite |
| --- | --- | --- | --- |
| T005-S1 | Alto · segurança | 1 · T-006 | Bloquear ambos os prefixos internos no ingresso público. Testar negação pelo navegador e acesso apenas pela identidade de serviço prevista. |
| T005-S4 | Alto · sessão | 1 · T-006 | Declarar limpeza de Set-Cookie em endSession com mesmo nome e caminho, expiração imediata e invalidação no servidor. Rejeitar reutilização. |
| T005-I6 | Alto · regressão | 1 · T-006 | Completar validação OpenAPI, resolver referências de schemas sem injeção manual e verificar topologia, roteamento e DLQs. Já cobertos na T-005 os estados NONE, respostas de erro e equivalência de Error. |
| T005-I5 | Médio · evolução | 1 · T-006, antes da primeira extensão | Definir política de compatibilidade para objetos fechados e schemaVersion. Testar produtor novo com consumidor anterior e exigir versão paralela se incompatível, inclusive para metadados vetoriais da Fase 4. |
| T005-S3 | Médio · recuperação | 2 · T-007 | Em revisão. Retry-After opcional em Error429 e Error503 de ambas as APIs. Testes com e sem indicação em apps/web/tests/api.test.ts. |
| T005-S2 | Alto · privacidade | 3 · T-008 | Explicitar em getExerciseForEdit que source é omitido para material removido. Verificar edição sem reintroduzir referências excluídas. |
| T005-S5 | Médio · consistência | 3 · T-008 | Definir 409 em createExercise para fonte em DELETING, sem expor recursos alheios. Testar a disputa entre autoria e exclusão. |

## Pendências de cobertura após o aceite da T-006

A [revisão independente](https://github.com/gjbaltieri/lab/blob/8cdbb85/docs/reviews/T-006-independent-review.md) e a conferência de `e8aed62` deixam os seguintes testes para planejamento, sem reserva de tarefa.

- **R1 — Knowledge.** Demonstrar recuperação automática com banco atrasado e reinício com volume existente.
- **R2 — Sessão DEMO.** Validar a renovação via Knowledge com cliente que respeite a expiração do cookie. Testar falha entre gravações e duplicatas simultâneas no PostgreSQL.
- **R3 — CI e T005-I6.** A CI verifica duas DLQs e cinco ligações. Falta testar entrega e rejeição de mensagens, comparar respostas HTTP reais com OpenAPI e documentar cadastro e login. Ampliar o teste de atualização para executar o serviço com dados anteriores, incluindo coleção privada e sessão DEMO.

## Reserva de tarefa

- ID:
- Agente implementador:
- Agente revisor:
- Branch/worktree e commit-base:
- Arquivos/escopo permitidos:
- Critérios de aceitação:
- Dependências e decisões aprovadas:
- Estado:

Para revisão documental, entregar recomendações sem alterar os documentos normativos simultaneamente. O coordenador pode consolidar mudanças após aprovação.

## Definição de concluído

Escopo cumprido, critérios verificáveis, testes executados quando aplicáveis, riscos e limitações explicitados, revisão independente realizada, documentação atualizada e aceite humano. Nenhuma tarefa de implementação é considerada pronta com base apenas em relato de agente.
