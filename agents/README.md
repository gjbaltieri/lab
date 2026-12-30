# Equipe de Agentes Especializados — GapLab

> **Estado atual do projeto:** Fase 0 (Descoberta). Nenhuma implementação de código, infraestrutura ou deploy está autorizada até aprovação explícita de Gustavo.

Este diretório contém os **perfis compartilhados** da equipe de agentes do GapLab. Eles servem tanto para orientar sessões no **Antigravity (Gemini)** quanto sessões no **OpenAI Codex**, garantindo alinhamento com `AGENTS.md`, `docs/WORKFLOW.md`, `docs/TASKS.md`, `docs/DECISIONS.md` e `docs/HANDOFF.md`.

---

## 1. Perfis documentados vs. subagentes executáveis

É fundamental não confundir **documentação de papel** com **execução nativa**:

| Camada | O que é | Onde fica | Executável sozinho? |
| --- | --- | --- | --- |
| **Perfis documentados** | Definições de papel, limites, qualidade e protocolos compartilhados entre Antigravity e Codex | `agents/*.md` | **Não.** São especificações lidas pelos agentes. |
| **Regras nativas sempre ativas** | Restrições permanentes e entrada do agente no workspace | `AGENTS.md` e `GEMINI.md` | **Sim** (carregadas automaticamente pelo Antigravity e Codex). |
| **Skill nativa do Antigravity** | Runbook sob demanda que ensina o coordenador a instanciar os perfis usando ferramentas nativas | `.agents/skills/gaplab-agent-team/SKILL.md` | **Sim** (descoberta automaticamente pelo Antigravity). |
| **Subagentes executáveis (Antigravity)** | Instâncias criadas **em tempo de execução por conversa** via `define_subagent` + `invoke_subagent`, ou workers via `swarm` (`/teamwork`) | Memória da conversa ativa | **Sim.** Recebem o conteúdo de `agents/<perfil>.md` no prompt/system prompt. |
| **Colaborador externo (Codex)** | Sessão separada do OpenAI Codex operando sobre o mesmo repositório Git | Sessão externa do Codex | **Sim** (acionado manualmente por Gustavo; sincroniza via Git e `docs/HANDOFF.md`). |

> O Antigravity **não** auto-registra arquivos em `agents/*.md` como subagentes permanentes. Para executá-los como subagentes reais no Antigravity, o agente coordenador usa a skill `.agents/skills/gaplab-agent-team/SKILL.md` para chamar `define_subagent` + `invoke_subagent` (ou `swarm`).

---

## 2. Composição da equipe

| Perfil | Arquivo | Foco principal | Pode editar código? |
| --- | --- | --- | --- |
| **Tech Lead** | [`tech-lead.md`](./tech-lead.md) | Coordenação técnica, quebra de tarefas, revisão cruzada, consolidação de handoffs | Apenas docs de coordenação quando autorizado; não implementa código de produto quando atuar como revisor |
| **Software Architect** | [`software-architect.md`](./software-architect.md) | Domínio (Study/Knowledge), contratos versionados, mensageria, segurança arquitetural, ADRs | Documentos de arquitetura, contratos e especificações (sem código de app na Fase 0) |
| **Backend Engineer** | [`backend-engineer.md`](./backend-engineer.md) | Study API (Node.js/TS), Knowledge API + worker (Python/FastAPI), PostgreSQL/pgvector, RabbitMQ | Somente após Fase 1 aprovada, dentro dos diretórios de backend e contratos atribuídos |
| **Frontend Engineer** | [`frontend-engineer.md`](./frontend-engineer.md) | Interface web (React/TS) em pt-BR, acessibilidade, estados de carregamento/erro, demo pública | Somente após Fase 1 aprovada, dentro dos diretórios de frontend atribuídos |
| **QA Engineer** | [`qa-engineer.md`](./qa-engineer.md) | Plano de testes, matriz CT-01..CT-16, testes de contrato/segurança/isolamento, revisão independente | Testes e relatórios de QA; não altera código de produção que está revisando |
| **DevOps Engineer** | [`devops-engineer.md`](./devops-engineer.md) | Docker Compose local, CI gratuito, análise de hospedagem R$ 0, cotas, backups e observabilidade | Somente após aprovação: configs locais/CI/infra (nunca criar conta paga ou deploy sem aval humano) |

---

## 3. Regras inegociáveis para todos os agentes

1. **Orçamento de R$ 0:** Proibido usar APIs pagas, habilitar cobrança, cadastrar cartão, abrir contas ou fazer deploy sem aprovação explícita de Gustavo.
2. **Aprovação humana:** Nenhum agente aprova suas próprias propostas. Decisões de escopo, arquitetura, custo, privacidade e merge em `main` dependem de Gustavo (`docs/DECISIONS.md`).
3. **Revisão independente:** O autor de uma entrega **nunca** é seu próprio revisor. O revisor pode ser outro subagente independente (ex.: `gaplab-qa-engineer` ou `gaplab-tech-lead`) ou o **OpenAI Codex** via `docs/HANDOFF.md`.
4. **Prevenção de conflitos:**
   - Um agente por tarefa em `docs/TASKS.md`.
   - Branches ou worktrees isolados por tarefa (ex.: `gemini/t-001-review`, `codex/t-005-contracts`).
   - Em execução paralela no Antigravity (`swarm` ou `invoke_subagent`), editores devem usar `workspace: "share"` (ou `"branch"`) e atuar em diretórios disjuntos.
   - Nunca editar simultaneamente `docs/TASKS.md`, `docs/DECISIONS.md` ou `docs/HANDOFF.md` por dois agentes ao mesmo tempo; em paralelo, registrar handoff na própria branch para consolidação pelo coordenador.
5. **Documentação compartilhada:** Toda entrega relevante deixa rastro verificável em `docs/HANDOFF.md` (comandos reais, arquivos, riscos e evidências).
6. **Idioma:** Documentação, relatórios e interface ao usuário em português do Brasil; identificadores técnicos podem ser em inglês.
