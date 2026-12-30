# Changelog

## 0.1 — 2026-12-30 — proposta documental

- Elaborados documentos iniciais de produto, requisitos, domínio, arquitetura candidata, decisões, roadmap e testes.
- Definido fluxo proposto de colaboração e revisão cruzada Gemini/Codex.
- Registradas restrições de orçamento zero, demonstração pública e privacidade.
- Preparado resumo não técnico para apresentação.

**Não houve implementação de software, implantação, testes de execução, integração entre agentes ou aprovação definitiva de arquitetura.**

## 0.1.1 — 2026-12-30 — preparação do repositório Git e equipe de agentes

- Inicializado repositório Git local na branch `main` (sem repositório remoto configurado).
- Adicionado `.gitignore` na raiz para a stack proposta (Node.js/TypeScript, React/Vite, Python/FastAPI, ambientes virtuais, `.env*` preservando `.env.example`, logs, volumes locais e SO/IDE).
- Registrada a inclusão da equipe de agentes (`agents/` e `.agents/skills/gaplab-agent-team/`) no commit inicial da documentação.
- Projeto mantido integralmente na Fase 0 (planejamento, orçamento R$ 0, sem instalação de dependências ou código de aplicação).

## 0.1.2 — 2026-12-30 — configuração estática da equipe no Codex (SETUP-CODEX)

- Adicionados seis perfis nativos do Codex em `.codex/agents/gaplab-*.toml` com `sandbox_mode = "read-only"`, vinculados aos perfis compartilhados em `agents/*.md` (`AGENTS.md` e Fase 0 / orçamento R$ 0 preservados).
- Realizada revisão independente pelo Antigravity (Tech Lead, QA Engineer e DevOps Engineer) e consolidado o aceite da configuração estática na `main`.
- **Pendência operacional registrada:** homologação em runtime (`codex exec` no Windows) e teste de isolamento `read-only` permanecem pendentes devido a bloqueio externo de provisionamento (`app runtime provisioning service is unavailable`).

## Próximas versões

Registrar somente mudanças realmente realizadas, com data, tarefa e decisão associada quando pertinente.
