# Backlog e controle de trabalho

Estado: Fase 0 concluída (`T-001` a `T-004` `DONE` em `main`). Fase 1 autorizada exclusivamente para `T-005` (Codex); demais tarefas permanecem bloqueadas até aprovação de `T-005`.
Estados: `TODO`, `IN_PROGRESS`, `IN_REVIEW`, `BLOCKED`, `DONE`. A reserva deve ser autorizada pelo usuário; atualizar uma tarefa antes de abrir outra que toque no mesmo escopo.

| ID | Fase | Tarefa | Responsável sugerido | Depende de | Estado |
| --- | --- | --- | --- | --- | --- |
| T-001 | 0 | Revisar produto, requisitos e escopo sem editar código | Gemini | — | DONE |
| T-002 | 0 | Revisão independente de domínio, arquitetura, testes e custo | Codex | T-001 entregue | DONE |
| T-003 | 0 | Consolidar propostas e aprovar decisões iniciais | Gustavo | T-001, T-002 | DONE |
| T-004 | 0 | Analisar opções de hospedagem, cotas e plano de teste | Gemini ou Codex | T-003 | DONE |
| T-005 | 1 | [Propor estrutura de código e contratos versionados](../contracts/README.md) | Codex | Aprovação fase 1 | IN_REVIEW |
| T-006 | 1 | Ambiente local e CI; isolamento e autenticação | A definir | T-005 aprovado | TODO |
| T-007 | 2 | Upload, processamento e busca lexical | A definir | T-006 | TODO |
| T-008 | 3 | Exercícios, tentativas e revisão | A definir | T-006, T-007 | TODO |
| T-009 | 4 | Busca híbrida, benchmark e resiliência | A definir | T-007, T-008 | TODO |
| T-010 | 5 | Validar e publicar piloto gratuito | A definir | T-004, T-009 e aprovação | TODO |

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
