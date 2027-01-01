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

## 0.2 — 2026-12-30 — consolidação de decisões iniciais e aceite de T-001, T-002 e T-003

- Concluídas, revisadas de forma cruzada (Gemini + Codex) e integradas na `main` as entregas de `T-001`, `T-002` e `T-003` mediante aceite de Gustavo.
- Consolidadas e registradas em `docs/DECISIONS.md` as decisões `D-004` a `D-014` aprovadas por Gustavo (mantendo orçamento R$ 0 e Fase 0).
- Definidos: topologia com Study + Knowledge + RabbitMQ (`D-005`), autenticação simples na Fase 1 (`D-010`), demo pública sem upload com expiração em 24h (`D-007`, `D-014`), exclusão multiversão e de dados derivados com remoção manual via nova versão (`D-011`, opção `3.2`), revisão até 30 dias com `America/Sao_Paulo` em UTC (`D-012`), critério para PDF misto/sem texto e Markdown (`D-013`) e busca híbrida avaliada na Fase 4 com fallback lexical (`D-006`).
- Atualizados `docs/REQUIREMENTS.md`, `docs/DOMAIN.md`, `docs/TEST_PLAN.md`, `docs/TASKS.md` (`T-001`..`T-003` = `DONE`) e `docs/HANDOFF.md`.

## 0.3 — 2026-12-30 — conclusão da T-004 e encerramento da Fase 0

- Concluída, revisada de forma cruzada (Gemini `2c1695e` + Codex `d558252`) e integrada na `main` a análise de hospedagem gratuita R$ 0, cotas e plano de validação por gates (`T-004`).
- Separado o desenvolvimento/teste local (Fases 1–4 via Docker Compose) das pendências exclusivas do piloto público (Fase 5 — `T-010`), preservando as decisões `D-004` a `D-014` e o orçamento R$ 0.
- Encerrada a Fase 0 mediante aprovação humana de Gustavo (`T-001`..`T-004` = `DONE`) e autorizada a tarefa `T-005` (estrutura de código e contratos versionados) ao OpenAI Codex.

## 0.4 — 2026-12-30 — conclusão da T-005 (estrutura e contratos v1)

- Concluída, revisada de forma cruzada (Codex `b5f8fb1` + Antigravity `55a06b4`/`cd25284`) e integrada na `main` a entrega da `T-005` mediante aceite de Gustavo.
- Adicionados os contratos versionados em `contracts/` (`README.md`, `study.openapi.json`, `knowledge.openapi.json`, `message.schema.json`, `examples.json`) e verificadores estáticos (`Test-Contracts.ps1` e `check_contracts.py`).
- Atualizados `docs/TASKS.md` (`T-005` = `DONE`, `T-006` = `IN_PROGRESS` com pendências `T005-S1`..`T005-S5`/`T005-I5`..`T005-I6` registradas) e `docs/HANDOFF.md`.

## 0.5 — 2026-12-30 — conclusão da T-006

- Gustavo aceitou a T-006 (`DONE`). A integração de `gemini/t-006-foundation` em `e8aed62` inclui ambiente Compose, gateway, autenticação, sessões, isolamento dos bancos e CI.
- A migração incremental converte sessões AUTH em PRIVATE e preserva sessões DEMO. A CI verifica a atualização, a prontidão do worker e a topologia do RabbitMQ.
- Os cinco jobs passaram na branch de entrega. As pendências de cobertura permanecem em [TASKS.md](TASKS.md).

## 0.6 — 2026-12-31 — conclusão da T-007

- Gustavo aceitou a T-007 (`DONE`), integrando na `main` a entrega do Codex (`codex/t-007-materials`, commit `8edd346`) e a reconferência final do Antigravity (`gemini/t-007-final-review`, commit `8c36556`).
- Adicionados upload, versionamento, extração isolada (PDF/Markdown), busca lexical com referências de origem, exclusão em cadeia e aplicação de cotas reais no PostgreSQL (`1` envio simultâneo, `10` materiais ativos e `50` versões por coleção), além de recuperação de rotas/topologia no RabbitMQ e interface web de biblioteca e busca.
- Validados contratos, testes unitários/cliente, integração Compose com PostgreSQL/RabbitMQ/Chrome headless e os cinco jobs da CI; sugestões não bloqueantes permanecem registradas em `T007-S1` a `T007-S8` em [TASKS.md](TASKS.md).

## 0.7 — 2026-12-31 — conclusão da T-007.1

- Gustavo aceitou a T-007.1 (`DONE`), integrando na `main` a entrega da branch `gemini/t-007-1-reading-ux` (`ebb4382`) e a aprovação independente do Codex (`c8210b3`).
- Adicionados: leitor de PDF original completo via `pdfjs-dist` (rolagem contínua, navegação por página, zoom preservando âncora de leitura, tela cheia, camada de texto alinhada aos glifos com destaque e salto exato para a ocorrência buscada), visualizador de Markdown formatado (`react-markdown` sem HTML bruto e sem carregamento automático de recursos externos), download do arquivo original, leitor paginado de texto extraído, contexto de trechos (`before`/`target`/`after`), chips de termos frequentes, estatísticas, prévia centralizada na busca, versão amigável sem UUIDs na UI principal e reconstrução determinística de trechos legados preservando UUIDs e isolando falhas.
- Preservada compatibilidade estrita da v1 (`GET .../library` sem N+1, `.../file`, `.../chunks`, `.../context`) e validados os cinco jobs da CI no GitHub Actions.

## 0.8 — 2027-01-01 — conclusão da T-007.2

- Gustavo autorizou expressamente o merge do [PR #1](https://github.com/gjbaltieri/lab/pull/1), integrado na `main` em `6a4bc0e`. T-007.2 marcada `DONE`; T-008 continua `TODO` e não foi iniciada.
- Adicionados menu vertical de ações nos materiais, renomear preservando o nome original, mover entre coleções, duplicar apenas a versão atual READY, download, exclusão e criação de coleção nos modais.
- Implementados compartilhamento físico seguro de conteúdo imutável na mesma conta, cotas e idempotência persistente, preservação de referências/UUIDs de trechos legados, proteção por proprietário e expurgo do último vínculo.
- Revisão independente do Codex aprovada em [T-007.2-final-review.md](reviews/T-007.2-final-review.md). A CI do PR [53173380350](https://github.com/gjbaltieri/lab/actions/runs/53173380350) passou os cinco jobs (`contracts`, `study-api`, `knowledge-api`, `web` e `integration-compose`).

## Próximas versões

Registrar somente mudanças realmente realizadas, com data, tarefa e decisão associada quando pertinente.
