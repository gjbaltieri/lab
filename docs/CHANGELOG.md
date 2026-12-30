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

## 2026-12-30 — SETUP-CODEX — Equipe do Codex

- Configurados seis subagentes locais em `.codex/agents/` com sandbox somente leitura e instruções vinculadas aos perfis compartilhados em `agents/`.
- O CLI reconheceu os seis tipos e executou o DevOps. A leitura pelo shell ficou bloqueada. Revisão estática independente e detalhes em `docs/HANDOFF.md`.
- Gustavo aprovou a configuração estática. Na segunda rodada, os seis subagentes foram acionados e finalizaram. O provisionamento do shell bloqueou todas as leituras. Homologação operacional e teste de isolamento de escrita pendentes.

## Próximas versões

Registrar somente mudanças realmente realizadas, com data, tarefa e decisão associada quando pertinente.
