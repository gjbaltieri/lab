---
name: gaplab-agent-team
description: >-
  Use this skill when the user asks to run, coordinate, or simulate the GapLab
  specialized agent team (Tech Lead, Software Architect, Backend Engineer,
  Frontend Engineer, QA Engineer, DevOps Engineer) in Antigravity, or when
  delegating work to a specific role profile from agents/.
---

# GapLab Agent Team — Execução Nativa no Antigravity

Esta skill transforma os **perfis documentados** em `agents/*.md` em **subagentes realmente executáveis** usando apenas os recursos nativos do Antigravity (`define_subagent`, `invoke_subagent`, `send_message`, `manage_subagents` ou `swarm`).

## Regra Fundamental

- `agents/*.md` (`tech-lead.md`, `software-architect.md`, `backend-engineer.md`, `frontend-engineer.md`, `qa-engineer.md`, `devops-engineer.md`) são **perfis documentados** compartilhados com o OpenAI Codex (não executáveis sozinhos).
- Subagentes reais no Antigravity são criados **por conversa** via `define_subagent` + `invoke_subagent` (ou como workers via `swarm` / `/teamwork`).
- O OpenAI Codex não é acionado automaticamente pelo Antigravity; a colaboração com o Codex ocorre via repositório Git e `docs/HANDOFF.md`, sob coordenação de Gustavo.

## Passo a Passo para Acionar um Perfil

1. **Ler contexto compartilhado:**
   - Leia `AGENTS.md`, `docs/TASKS.md`, `docs/DECISIONS.md`, `docs/HANDOFF.md` e o perfil correspondente em `agents/<perfil>.md`.
   - Confirme se a tarefa respeita o orçamento de **R$ 0**, a fase atual do projeto (Fase 0 bloqueia implementação de código/infra) e se não há **aprovação humana** pendente.

2. **Escolher o modo de execução nativo:**
   - **Delegação pontual ou sequencial (1 a 3 papéis):** use `define_subagent` + `invoke_subagent`.
   - **Execução coordenada com múltiplos papéis em paralelo (ex.: Backend + Frontend + QA após Fase 1):** use `swarm` (`/teamwork`) com `workspace: "share"` para quem escreve código.

3. **Configurar `define_subagent` respeitando os limites do perfil:**
   - `Name`: `gaplab-<perfil>` (`gaplab-tech-lead`, `gaplab-software-architect`, `gaplab-backend-engineer`, `gaplab-frontend-engineer`, `gaplab-qa-engineer`, `gaplab-devops-engineer`).
   - `Description`: resumo objetivo do papel e quando usá-lo.
   - `SystemPrompt`: inclua integralmente as **Responsabilidades**, **Limites de Atuação**, **Critérios de Qualidade** e **Protocolo de Comunicação** de `agents/<perfil>.md`, além da restrição de orçamento **R$ 0** e dos diretórios exatos que o agente pode editar.
   - `EnableWriteTools`:
     - `false` para revisão/auditoria somente leitura ou análise na Fase 0.
     - `true` apenas quando o papel precisar escrever arquivos dentro do seu escopo autorizado.
   - `EnableMCPTools`: `false` (salvo necessidade explícita autorizada).
   - `EnableSubagentTools`: `true` apenas para `gaplab-tech-lead` quando ele precisar orquestrar outros subagentes.

4. **Configurar `invoke_subagent` para evitar conflitos:**
   - Para papéis que editam arquivos em paralelo: `Workspace: "share"` (ou `"branch"`).
   - Para papéis apenas de leitura/revisão: `Workspace: "inherit"`.
   - No `Prompt`, informe: ID da tarefa em `docs/TASKS.md`, escopo exato de arquivos sob posse, documentos de referência e formato esperado do relatório final.

5. **Garantir revisão independente e handoff:**
   - O autor da entrega nunca revisa o próprio trabalho. Após qualquer entrega, invoque um revisor independente (ex.: `gaplab-qa-engineer` ou `gaplab-tech-lead`, ou prepare o handoff para o OpenAI Codex em `docs/HANDOFF.md`) antes de considerar a tarefa pronta para aceite de Gustavo.
   - Registre o resultado, comandos realmente executados, arquivos e próximos passos seguindo os modelos de `docs/HANDOFF.md`.
