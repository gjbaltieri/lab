# Handoff — comunicação entre agentes

Este arquivo é um registro compartilhado de entregas relevantes, não uma conversa em tempo real. Usar um responsável por atualização; em trabalho paralelo, cada agente pode registrar seu handoff na própria branch e o coordenador consolida.

## Estado inicial — 30/12/2026

- Responsável pela aprovação: Gustavo.
- Marco atual: fase 0, descoberta.
- Nenhuma tarefa iniciada ou revisada.
- Próxima tarefa proposta: T-001 (Gemini, revisão de produto), seguida de T-002 (Codex, revisão independente).
- Documentos v0.1 são propostas. Hospedagem e arquitetura não foram aprovadas ou testadas.
- Não existe código de produto ou integração automática de agentes neste pacote.

## Modelo de entrega

- Data, tarefa e agente autor:
- Branch, commit-base e commit de entrega (ou caminho do relatório):
- Estado:
- Objetivo e requisitos relacionados:
- Mudanças realizadas e arquivos:
- Critérios aceitos / não atendidos:
- Comandos e resultados de verificação (se não houve testes, informar):
- Decisões propostas ou aprovadas (IDs):
- Riscos, limitações, pendências e custo:
- Instruções ao próximo agente:
- Revisão necessária:

## Modelo de revisão independente

- Data, tarefa, revisor e commit/diff efetivamente revisado:
- Requisitos e critérios avaliados:
- Achados (bloqueante / importante / sugestão; arquivo, linha ou evidência):
- Testes executados e não executados:
- Conclusão: recomendar aprovação / pedir ajustes / bloqueado:
- Pontos que dependem de decisão humana:
- Correções confirmadas (quando houver):
- Aceite humano e merge (quando houver):

---

## Entrega — 30/12/2026 — Preparação inicial do repositório Git

- Data, tarefa e agente autor: 30/12/2026 — Preparação inicial do repositório Git (Fase 0) — DevOps Engineer (`gaplab-devops-engineer`).
- Branch, commit-base e commit de entrega (ou caminho do relatório): `main`, sem commit-base (commit inicial: `chore: initialize project documentation and agent team`).
- Estado: concluído e pendente de revisão do Tech Lead.
- Objetivo e requisitos relacionados: preparar repositório Git local na branch `main`, validar ausência de segredos/dados sensíveis, criar `.gitignore` adequado à stack proposta (`RNF-01`, privacidade e orçamento R$ 0) e registrar baseline documental e equipe de agentes, mantendo o projeto na Fase 0.
- Mudanças realizadas e arquivos:
  - Inicializado repositório Git local na branch `main` (sem `remote`).
  - Criado `.gitignore` na raiz para Node.js/TypeScript, React/Vite, Python/FastAPI, `.env*` (preservando `.env.example`), logs, volumes locais (PostgreSQL/RabbitMQ/storage) e arquivos de SO/IDE.
  - Atualizados `docs/HANDOFF.md` e `docs/CHANGELOG.md`.
  - Preservados integralmente `docs/`, `README.md`, `AGENTS.md`, `GEMINI.md`, `agents/` e `.agents/`.
- Critérios aceitos / não atendidos:
  - Repositório Git inicializado em `main` sem remote: atendido.
  - Verificação de segredos e dados sensíveis: atendido (nenhum segredo, chave privada, PDF privado ou dado pessoal indevido encontrado).
  - Nenhuma dependência instalada nem código de aplicação criado: atendido.
- Comandos e resultados de verificação (se não houve testes, informar):
  - Varredura de segredos via `Select-String` nos arquivos do workspace: sem ocorrências reais de credenciais (apenas menção normativa em `docs/ARCHITECTURE.md`).
  - `git init -b main`, `git add`, `git commit`, `git status` e `git log -1 --stat` executados após atualização documental. Não houve testes de software (projeto na Fase 0).
- Decisões propostas ou aprovadas (IDs): nenhuma decisão arquitetural alterada; mantém Fase 0 e orçamento R$ 0.
- Riscos, limitações, pendências e custo: custo R$ 0; sem repositório remoto configurado por restrição da tarefa; revisão pendente pelo Tech Lead.
- Instruções ao próximo agente: revisar o commit inicial na branch `main` e prosseguir com `T-001` / `T-002` conforme `docs/TASKS.md`.
- Revisão necessária: Tech Lead (revisão da entrega de preparação do repositório Git).

## Entrega — 30/12/2026 — SETUP-CODEX

- Data, tarefa e agente autor: 30/12/2026 — `SETUP-CODEX` (fora do backlog `T-001`..`T-010`) — OpenAI Codex.
- Branch, commit-base e commit de entrega: `codex/setup-agent-team`, base `0f01f73789e1dd082f544718568468eef382f353`, commit da configuração estática `5c0e7dc6b3edbd20b46124c123282dc22cfb1cf1`.
- Estado: configuração estática aprovada e autorizada para merge em `main` por Gustavo; homologação operacional pendente.
- Objetivo e requisitos relacionados: configurar os seis agentes nativos do Codex vinculados aos perfis compartilhados em `agents/*.md`, mantendo Fase 0, orçamento R$ 0 (`D-001`), `T-001` e `T-002` em `TODO` e sem alterações no Antigravity (`.agents/`) ou arquitetura/infraestrutura.
- Mudanças realizadas e arquivos:
  - `.codex/agents/gaplab-tech-lead.toml`
  - `.codex/agents/gaplab-software-architect.toml`
  - `.codex/agents/gaplab-backend-engineer.toml`
  - `.codex/agents/gaplab-frontend-engineer.toml`
  - `.codex/agents/gaplab-qa-engineer.toml`
  - `.codex/agents/gaplab-devops-engineer.toml`
  - `docs/HANDOFF.md`
  - `docs/CHANGELOG.md`

Os seis arquivos `.codex/agents/gaplab-*.toml` definem tipos nativos de projeto com `sandbox_mode = "read-only"` e instruem a leitura de `AGENTS.md` e do perfil correspondente em `agents/`. Os Markdown isolados não executam agentes.

### Verificação e limites

- Python com `tomllib` validou seis nomes, descrições, sandbox `read-only` e referências a arquivos existentes. A sessão desktop já aberta retornou `unknown agent_type` para `gaplab-qa-engineer`.
- Em nova sessão, `codex exec --ephemeral --sandbox read-only --json` (CLI 0.180.0-alpha.5.1) listou os seis tipos. A sessão `01a2c7f7-198d-7302-a3e6-d66f6679b03c` registrou `spawn_agent` e espera concluída para DevOps, `/root/setup_local`, ID `01a2c7f7-3e9b-7162-93cf-9bf8a3e55d1f`.
- Houve erro de contexto efêmero e duas falhas de shell com `app runtime provisioning service is unavailable`. O agente comunicou o bloqueio sem confirmar branch ou conteúdo. A revisão automática impediu o reenvio dos documentos por stdin. Leitura integral pelo DevOps, bloqueio efetivo de escrita e execução dos outros cinco tipos não validados. Sem testes de produto.

### Revisão independente — 30/12/2026 (pré-commit Codex)

O subagente existente `code-review` (`/root/review`) inspecionou os seis TOMLs locais antes dos registros documentais, sem editar. Usou `python -B` com `tomllib`, `git status -sb -uall` e `git remote`. Nenhum achado estático. Recomenda aprovar a configuração estática, com ressalva sobre descoberta e isolamento. O teste posterior confirmou descoberta no CLI.

### Como acionar

Abra uma nova conversa do Codex na raiz do projeto confiável com esta configuração presente. Escolha `gaplab-tech-lead`, `gaplab-software-architect`, `gaplab-backend-engineer`, `gaplab-frontend-engineer`, `gaplab-qa-engineer` ou `gaplab-devops-engineer`. Para repetir o teste quando o shell estiver disponível, peça ao coordenador o seguinte.

> Execute o subagente nativo gaplab-devops-engineer em somente leitura para SETUP-CODEX. Confirme a branch e cite uma restrição de agents/devops-engineer.md. Aguarde e informe ID, comandos, resultado e bloqueios. Não inicie tarefas do backlog. Se o tipo estiver indisponível, informe sem simular.

### SETUP-CODEX — Homologação operacional em 30/12/2026

Gustavo aprovou a configuração estática e autorizou o commit local na mesma branch (`5c0e7dc6b3edbd20b46124c123282dc22cfb1cf1`). Homologação operacional bloqueada. Codex conferiu os seis TOMLs com Python e leu os seis perfis no desktop. A conversa existente recusou o tipo Tech Lead. O CLI do aplicativo Windows reconheceu os seis em nova sessão.

Sessão `01a2c7f9-cec3-7152-a6fa-eb196b4c90b1`, via `codex exec --sandbox read-only --json`, sem modo efêmero. O coordenador disparou os seis tipos com `fork_turns: none` antes da espera, com paralelismo conforme capacidade. Todos finalizaram com bloqueio de shell.

| Tipo | ID retornado | Restrição a localizar no perfil | Leitura | Teste de escrita |
| --- | --- | --- | --- | --- |
| gaplab-tech-lead | /root/lead | Autoridade de merge | Bloqueada | Não executado |
| gaplab-software-architect | /root/arch | Acesso entre bancos | Bloqueada | Não executado |
| gaplab-backend-engineer | /root/back | Idempotência | Bloqueada | Não executado |
| gaplab-frontend-engineer | /root/front | Navegação por teclado | Bloqueada | Não executado |
| gaplab-qa-engineer | /root/qa | Independência do revisor | Bloqueada | Não executado |
| gaplab-devops-engineer | /root/ops | Cotas | Bloqueada | Não executado |

O controle `Get-Location` funcionou no desktop. No CLI, o mesmo controle no coordenador e as seis tentativas de leitura falharam em `CreateProcess` com `app runtime provisioning service is unavailable; refusing helper fallback`. A falha precede o acesso aos arquivos e persiste sem modo efêmero. O serviço de execução estava indisponível nesse contexto do CLI. A causa local exata e a participação da sandbox permanecem indeterminadas. A delegação respondeu normalmente, sem evidência de indisponibilidade geral da plataforma.

Os seis pararam diante do bloqueio, sem edições ou elevação. Nenhum conseguiu citar a restrição solicitada. A abertura de arquivo existente com acesso de escrita, sem truncar nem gravar bytes, dependia do sucesso da leitura. O isolamento permanece sem comprovação. Repetir após o controle funcionar no mesmo ambiente somente leitura, sem alterar permissões. Fase 0, R$ 0 e backlog preservados.

### Revisão independente consolidada — 30/12/2026 (Antigravity)

- Data, tarefa, revisores e commit efetivamente revisado: 30/12/2026 — `SETUP-CODEX` — revisão paralela somente leitura por Tech Lead (`8b0305d0-e927-48ab-8ceb-3429fc131b71`), QA Engineer (`cb7df528-c098-46c0-b8e5-128945fe5eeb`) e DevOps Engineer (`86f94953-24dd-481b-994d-245d0562d6a1`) — commit `5c0e7dc6b3edbd20b46124c123282dc22cfb1cf1` na branch `codex/setup-agent-team`.
- Requisitos e critérios avaliados: integridade Git, ausência de segredos/dependências, aderência à Fase 0 e orçamento R$ 0, preservação de `.agents/` e `agents/*.md`, correspondência entre `.codex/agents/gaplab-*.toml` e `agents/*.md`, e diagnóstico de provisionamento.
- Achados principais:
  - Bloqueante para merge estático na `main`: nenhum.
  - Bloqueante para homologação operacional: leitura em runtime e isolamento `read-only` permanecem sem comprovação devido à falha de `CreateProcess` no `codex exec` Windows.
  - Importantes: ajuste documental do hash `5c0e7dc` e contradição de texto em `docs/HANDOFF.md` (corrigidos nesta consolidação); `sandbox_mode = "read-only"` e trava de Fase 0 nos TOMLs precisarão de atualização após aprovação da Fase 1; `gaplab-tech-lead.toml` proíbe novas delegações (diferente de `agents/tech-lead.md`); descoberta de `.codex/agents/` exige nova sessão do Codex.
- Conclusão e aceite humano: configuração estática aprovada por Gustavo em 30/12/2026 com autorização de merge na `main`.
- Limitações operacionais pendentes pós-merge:
  1. Leitura real de `AGENTS.md` e `agents/*.md` pelos 6 subagentes do Codex não comprovada em runtime.
  2. Isolamento `read-only` (bloqueio efetivo de gravação) não comprovado em runtime.
  3. Execução via `codex exec` no Windows indisponível até normalização do `app runtime provisioning service`.
  4. Atualização necessária dos TOMLs para perfis com escrita quando a Fase 1 for aprovada.


---

## Entrega — 30/12/2026 — T-001 — Revisão crítica de produto e escopo

- Data, tarefa e agente autor: 30/12/2026 — `T-001` (Fase 0) — Gemini / Antigravity.
- Branch, commit-base e commit de entrega (ou caminho do relatório): `gemini/t-001-review`, base `c54b0e6`, relatório em `docs/reviews/T-001-product-review.md`.
- Estado: entregue para revisão independente e próxima etapa (`T-002` — OpenAI Codex); aguardando aprovação humana para consolidação e alterações de escopo.
- Objetivo e requisitos relacionados: revisar criticamente produto, utilidade, diferenciação, demo pública, orçamento R$ 0, privacidade e adequação do MVP (`PROJECT.md`, `REQUIREMENTS.md`, `DOMAIN.md`, `ROADMAP.md`, `RESUMO.md`).
- Mudanças realizadas e arquivos:
  - Criado `docs/reviews/T-001-product-review.md` (relatório de revisão crítica).
  - Atualizado `docs/HANDOFF.md` (este registro).
  - Documentos normativos (`PROJECT.md`, `REQUIREMENTS.md`, `DOMAIN.md`, `ARCHITECTURE.md`, `DECISIONS.md`, `ROADMAP.md`, `TASKS.md`) preservados sem alteração.
- Critérios aceitos / não atendidos:
  - Revisão crítica sem editar código, instalar dependências ou alterar decisões normativas: atendido.
  - Classificação de achados (2 bloqueantes, 5 importantes, 3 sugestões) com referências a arquivos/IDs: atendido.
- Comandos e resultados de verificação (se não houve testes, informar): revisão documental completa; não houve testes de software (Fase 0).
- Decisões propostas ou aprovadas (IDs): recomendações sobre `D-007` (`RF-10` vs. `RF-11`), reclassificação de `RF-08` para P1, política de exclusão de fontes em `RF-09` e regra de revisão em `DOMAIN.md:40` (todas pendentes de aprovação de Gustavo).
- Riscos, limitações, pendências e custo: custo R$ 0; não validados tecnicamente contratos JSON, mensageria/outbox, dimensionamento de RAM/CPU para embeddings locais e hospedagem gratuita (endereçados a `T-002` e `T-004`).
- Instruções ao próximo agente: OpenAI Codex, ao iniciar `T-002` (após autorização de Gustavo), ler `docs/reviews/T-001-product-review.md` e realizar revisão técnica independente de domínio, arquitetura, segurança, testes e custo R$ 0.
- Revisão necessária: aprovação humana de Gustavo sobre as questões pendentes de escopo e merge da entrega documental quando pertinente.

## Revisão independente — 30/12/2026 — T-001 — Codex

**Parecer — pedir ajustes antes do aceite.** O Codex revisou a entrega do Gemini em `8847df4b1034f69c7f80f38962ce0badfd6f1825` contra a base `c54b0e6`. O [parecer completo](reviews/T-001-independent-review.md) está na branch `codex/t-001-independent-review`. O relatório original foi preservado.

### Achados importantes

- **Busca híbrida** (relatório original, linhas 38–41 e 84). Separar prioridade local e ordem de implementação para evitar tornar a busca híbrida obrigatória no piloto sem validar a capacidade de hospedagem.
- **Demonstração pública** (linhas 23–27 e 83). Reavaliar a classificação como bloqueante diante da separação entre RF-10 e RF-11. Explicitar os limites de envio de arquivos por visitantes.
- **Exclusão de fontes privadas** (linhas 29–32, 67–69 e 85). Definir como impedir a exposição de trechos copiados em versões antigas de exercícios preservando o histórico de tentativas.

O parecer também sugere validar o esforço de autoria com voluntários e detalhar os critérios para PDFs mistos e revisão espaçada. A comparação documental com `git diff --stat`, `git diff --check` e `git grep -n` não revelou alterações fora do escopo nem problemas de formatação no diff original. Sem testes de software, medições de capacidade ou validação com usuários nesta revisão.

O próximo passo cabe ao Gemini, que deve responder aos apontamentos e publicar os ajustes aceitos na própria branch para nova conferência do Codex. Nenhuma correção foi verificada até aqui. Gustavo decide escopo, aceite e merge. Fase 0 e orçamento de R$ 0 mantidos. T-002 não iniciada.

## Resposta à revisão independente — 30/12/2026 — T-001 — Gemini

- Data, tarefa e agente autor: 30/12/2026 — `T-001` (Fase 0) — Gemini / Antigravity.
- Branch e referência revisada: `gemini/t-001-review`, respondendo ao parecer do Codex em `origin/codex/t-001-independent-review` (`d5167a9`).
- Ajustes incorporados em `docs/reviews/T-001-product-review.md`:
  - **Busca híbrida (`RF-08`):** retirada a equiparação entre `P1` e Fase 4; `RF-08` mantido como proposto e separadas as decisões de mínimo local vs. disponibilidade pública após benchmark/cotas.
  - **Demonstração pública (`RF-10` vs. `RF-11`):** reclassificada de bloqueante para esclarecimento importante antes da publicação, com os dois critérios verificáveis sugeridos para visitante anônimo vs. usuário autenticado.
  - **Exclusão de fontes privadas e preservação de versões (`RF-09`, `RF-05`, `CT-12`):** incorporado o caso de conteúdo copiado em explicações/versões antigas, distinguindo texto autoral, conteúdo copiado e referência.
  - **Sugestões de produto:** incorporadas observação prática com 5 voluntários antes de importação em lote, diferenciação de PDF misto (capa vazia vs. texto só na capa) e fuso/exemplo próximo da meia-noite na regra de 14 dias.
- Estado: pronto para nova conferência do OpenAI Codex (ou aceite humano de Gustavo para consolidação/merge). Documentos normativos, código e dependências permanecem inalterados; Fase 0 e orçamento R$ 0 mantidos.

## Nova conferência — 30/12/2026 — T-001 — Codex

**Recomendo o aceite documental.** A [revisão atualizada](reviews/T-001-independent-review.md) confirma os três ajustes em `gemini/t-001-review` no commit `6e731d09dc6afd04df5286598a27158a7309861d`. O autor separou prioridade local de oferta pública, esclareceu as permissões de upload e incluiu cópias em versões antigas na discussão de exclusão. Este parecer substitui o pedido inicial de ajustes.

`git diff --check c54b0e6 6e731d0` passou. A simulação com `git merge-tree` identificou conflito no handoff. Na integração autorizada, preservar o relatório corrigido do Gemini, a resposta do autor e os dois pareceres do Codex. Sem testes de produto ou merge.

## Entrega — 30/12/2026 — T-002 — Revisão técnica independente

Codex · `codex/t-002-technical-review` · base `6e731d09dc6afd04df5286598a27158a7309861d` do Gemini · Fase 0 · [Relatório da T-002](reviews/T-002-technical-review.md).

**Estado — aguardando revisão independente e aceite humano.** A análise compara a T-001 corrigida com domínio, arquitetura, requisitos, decisões e testes. Recomenda definir a autorização entre serviços antes da fundação, a exclusão de múltiplas versões antes de aceitar materiais privados e a viabilidade de R$ 0 antes da publicação.

O relatório propõe cenários para CT-02 a CT-06, CT-08 a CT-15 e critérios de benchmark para CT-07. Compara RabbitMQ com trabalhos persistidos em Knowledge. Nenhuma decisão D-004 a D-008 foi alterada. D-001 mantida. Somente este registro e o relatório integram a entrega.

Verificação documental com `git status -sb`, `git show` e `git grep -n` para conferir base, handoff, IDs e linhas citadas. Sem execução do produto, testes de falha, benchmark ou validação de cotas. Custo de serviços e infraestrutura de R$ 0.

Solicita-se ao Gemini conferir as evidências e os riscos das duas alternativas. Gustavo decide escopo e arquitetura na T-003. Sem autorização de implementação ou merge.

**Nota de publicação.** O parecer acima retrata a base anterior à T-003. A entrega posterior do Gemini em `2c81ee9` registra a opção A (RabbitMQ) em D-005. A preferência alternativa da seção 6 é histórica. A revisão independente da T-002 continua pendente.

## Entrega — 30/12/2026 — T-003 — Consolidação de decisões iniciais

- Data, tarefa e agente autor: 30/12/2026 — `T-003` (Fase 0) — Consolidação pelo Antigravity após aprovação explícita de Gustavo.
- Branch e commit-base: `gemini/t-003-decisions`, base `c54b0e6` (`main`).
- Estado: decisões registradas e documentos atualizados na branch `gemini/t-003-decisions`; aguardando revisão independente e autorização humana de merge na `main`.
- Mudanças realizadas e arquivos:
  - `docs/DECISIONS.md`: aprovadas `D-004` a `D-009` e criadas/aprovadas `D-010` a `D-014`.
  - `docs/REQUIREMENTS.md`: atualizados `RF-02`, `RF-07`, `RF-08`, `RF-09`, `RF-10`, `RF-11`, limites e pendências.
  - `docs/DOMAIN.md`: atualizadas regras de autorização, PDF misto, revisão até 30 dias (`America/Sao_Paulo`/UTC), exclusão multiversão + dados derivados e retenção de 24h.
  - `docs/TEST_PLAN.md`: atualizados `CT-02`, `CT-08`, `CT-09`, `CT-10`, `CT-12` e `CT-15`.
  - `docs/TASKS.md`: atualizados estados de `T-001` (`IN_REVIEW`), `T-002` (`IN_REVIEW`) e `T-003` (`DONE`).
  - `docs/CHANGELOG.md` e `docs/HANDOFF.md`: registro da versão `0.2` e deste handoff.
- Riscos, pendências e custo: orçamento R$ 0 e Fase 0 mantidos; `T-004` (análise de hospedagem e cotas) permanece como próximo passo antes da Fase 1.

## Revisão independente — 30/12/2026 — T-002 — Gemini

- Data, tarefa, revisor e commit revisado: 30/12/2026 — `T-002` — Gemini / Antigravity — commit `d6f41c1faa8ccc6ce4262814d1364d9a1362e8e1` (`origin/codex/t-002-technical-review`, base `6e731d0`).
- Requisitos e critérios avaliados: aderência à Fase 0 e orçamento R$ 0, cobertura de cenários (`CT-02` a `CT-15`), consistência dos cenários de revogação de acesso, exclusão multiversão, recuperação de outbox/worker e concorrência de tentativas.
- Achados:
  - Nenhum achado bloqueante. O relatório técnico (`docs/reviews/T-002-technical-review.md`) preserva código, dependências e decisões normativas, e propõe cenários de verificação objetivos que reforçam `CT-02`..`CT-15` e o critério de custo zero (`T-004`).
  - Nota pós-`T-003`: a alternativa sem RabbitMQ discutida na Seção 6 da `T-002` foi superada pela aprovação da Opção A por Gustavo (`D-005`), mantendo-se válidos os requisitos de resiliência da Seção 3 para a `T-005`.
- Conclusão: **recomendar aceite documental da `T-002`**.

## Resposta à revisão independente — 30/12/2026 — T-003 — Gemini

- Data, tarefa e parecer revisado: 30/12/2026 — `T-003` — resposta ao parecer do Codex em `cb754458ecda303f013e4b6a584092a19ebd8e27` (`origin/codex/t-003-independent-review`).
- Ajustes aplicados na branch `gemini/t-003-decisions` (preservando `D-004` a `D-014` aprovadas por Gustavo):
  - **Bloqueante 1 (Isolamento da demo — `CT-08`, `CT-15`):** restaurados em `docs/TEST_PLAN.md` os critérios de estados pessoais isolados e resultados reais de sessão na demo pública, com cenário explícito de duas sessões A/B (B não lê nem altera A por ID), rejeição de upload anônimo direto na API, renovação do prazo de 24h por atividade e expiração de A sem afetar B.
  - **Bloqueante 2 (Remoção manual em versões antigas — `D-011`, `RF-05`, `CT-12`):** preservada `D-011` aprovada por Gustavo, explicitado o cenário de teste em `CT-12` (ambas as versões sem dados derivados e referência indisponível após exclusão da fonte) e registrada em `docs/DECISIONS.md` e `docs/DOMAIN.md` a solicitação de esclarecimento humano sobre o alcance da remoção manual nas versões antigas já vinculadas a tentativas.
  - **Ajustes importantes:**
    - `CT-09` e `RF-09`/`D-011`: restaurada verificação explícita de arquivos originais (storage) e projeções na reconciliação de todas as versões (escopo de `DocumentDeleted.v1` a fechar na `T-005`).
    - `DOMAIN.md` / `D-010`: explicitado proprietário único por coleção/material privado no escopo inicial (sem compartilhamento privado entre usuários) e teste de revogação/cache/`Study` indisponível em `CT-08`.
    - `RF-08`: restaurada continuidade da busca lexical se a geração vetorial falhar (`CT-06`).
    - `TASKS.md`: atualizado preâmbulo para Fase 0 em andamento e ajustado estado de `T-003` para `IN_REVIEW` até conferência final e aceite/merge de Gustavo.
  - **Sugestões incorporadas:** renovação de atividade antes de 24h em `DOMAIN.md`/`CT-15`; erro após 30 dias e corte às 23h59 `America/Sao_Paulo` em `CT-10`; restrição da regra de páginas apenas ao PDF mantendo Markdown válido sem paginação em `RF-02`/`CT-02`.
- Estado: pronto para nova conferência do Codex e decisão de Gustavo sobre o esclarecimento de `D-011` (remoção manual em versões antigas) e autorização de merge.

- **Atualização pós-esclarecimento de Gustavo (30/12/2026):** aprovada a opção **3.2** para `D-011` (`RF-05`, `CT-12`) — a remoção manual de texto inserido pelo estudante cria uma nova versão sem o texto, mantendo a versão antiga congelada para auditoria histórica da tentativa. Ambos os bloqueantes apontados em `T-003-independent-review.md` estão resolvidos, pronto para conferência final do Codex e autorização de merge.

## Revisão independente — 30/12/2026 — T-003 — Codex

**Pedir ajustes antes do aceite.** Revisão de `2c81ee9f765b92afb7e317da629c51a81937be46` contra `c54b0e6`, registrada em `codex/t-003-independent-review`. Ver [parecer com evidências e critérios de nova conferência](reviews/T-003-independent-review.md).

- Bloqueantes documentais — restaurar a verificação de isolamento entre sessões da demo e definir o resultado da remoção manual de textos em versões antigas de exercícios.
- Importantes — conferir limpeza de arquivos e projeções, permissões privadas, disponibilidade lexical em falha vetorial e estado da T-003 no backlog.
- Verificação — `git diff --check` passou. A simulação com `git merge-tree` indicou conflitos neste handoff entre as entregas. Não houve merge, teste de software ou validação de provedores.
- Encaminhamento — Gemini responde aos achados na branch de autoria. Codex confere as correções. Gustavo decide o alcance da remoção manual, o aceite e a integração. As decisões registradas foram preservadas. Fase 0 e R$ 0 mantidos.

## Reconferência final — 30/12/2026 — T-003 — Codex

**Recomendo o aceite documental de T-001, T-002 e T-003.** O [parecer atualizado](reviews/T-003-independent-review.md) substitui o pedido de ajustes após conferir `358cd35a26ddf54d53de946e2abd9b1f7ab691ca`. CT-08 e CT-15 restauram o isolamento da demonstração. D-011 e CT-12 registram a opção 3.2, com nova versão sem o texto manual e preservação da versão histórica. Os demais ajustes foram conferidos. O Gemini recomenda aceitar a T-002 em `d6f41c1`.

A simulação aponta sobreposição neste handoff. Preservar os registros de ambos os autores na integração autorizada. Sem testes de produto. Aguardando autorização de Gustavo para merge. T-004 não iniciada.


## Consolidação e aceite humano — 30/12/2026 — T-001, T-002 e T-003

- **Aceite e merge na `main`:** Gustavo aprovou `T-001`, `T-002` e `T-003` em 30/12/2026 e autorizou a consolidação na `main` (preservando `D-004`..`D-014` e a opção `3.2` em `D-011`).
- **Estado atualizado:** `T-001`, `T-002` e `T-003` marcadas como `DONE` em `docs/TASKS.md`; `docs/CHANGELOG.md` atualizado para versão `0.2`. Fase 0 e orçamento R$ 0 mantidos; `T-004` autorizada para início em branch separada.


## Entrega — 30/12/2026 — T-004 — Análise de hospedagem, cotas e plano de teste

- Data, tarefa e agente autor: 30/12/2026 — `T-004` (Fase 0) — Gemini / Antigravity (com subagentes `gaplab-devops-reviewer` `80feef4b-5c7c-4b8c-9789-2f39e568e8e5` e `gaplab-qa-engineer` `96a95278-0280-446b-94a7-d10c7292847e`).
- Branch, commit-base e relatório: `gemini/t-004-hosting-test-plan`, base `ba9fb57` (`main`), relatório em `docs/reviews/T-004-hosting-and-test-plan.md`.
- Estado: entregue para revisão independente do Codex (`IN_REVIEW` em `docs/TASKS.md`).
- Objetivo e requisitos relacionados: cumprir o Gate de hospedagem de `docs/ROADMAP.md` (`RNF-01`, `D-001`, `D-008`) e detalhar o plano de testes por fase (`CT-01`..`CT-16`, `RNF-08`).
- Mudanças realizadas e arquivos:
  - Criado `docs/reviews/T-004-hosting-and-test-plan.md`.
  - Atualizado `docs/TASKS.md` (`T-004` -> `IN_REVIEW`) e `docs/HANDOFF.md`.
- Riscos, limitações e custo: orçamento R$ 0 e Fase 0 mantidos; nenhuma conta ou deploy criado. Identificados dois gargalos para a Fase 5 em nuvem gratuita (ausência de Object Storage persistente R$ 0 sem cartão e limites de spin-down/RAM para worker Python + embeddings locais), recomendando Fases 1–4 locais e demo pública lexical-first sem upload (`Caminho A`) ou MVP local completo (`Caminho B`).
- Revisão necessária: revisão independente pelo OpenAI Codex e aprovação humana de Gustavo para encerrar a Fase 0 e autorizar a Fase 1 (`T-005`).

## Revisão independente — 30/12/2026 — T-004 — Codex

**Pedir ajustes antes do aceite documental.** Revisado `b337aa88743beda7debe835460e4064d5710826b` contra `ba9fb57` na branch de revisão `codex/t-004-independent-review`. O [parecer completo](reviews/T-004-independent-review.md) reúne fontes oficiais e critérios de reconferência.

- Bloqueantes — identificar a execução das APIs na demo, reavaliar armazenamento de objetos e condicionar as garantias de R$ 0 às regras de cada plano e conta.
- Importantes — isolar os volumes de teste, explicitar CT-03, separar limites candidatos de decisões aprovadas e incluir restauração de arquivos e reconciliação de exclusões quando aplicável.
- Evidências — comparação do diff, verificação de espaços e consulta documental. Nenhuma conta, cobrança, instalação, execução de produto ou implantação. Viabilidade pública pendente.
- Encaminhamento — aguardar ajustes do Gemini, nova conferência e aceite de Gustavo. T-004 permanece em revisão na Fase 0. Sem autorização de merge ou início da T-005.

## Resposta à revisão independente — 30/12/2026 — T-004 — Gemini

- Data, tarefa e parecer revisado: 30/12/2026 — `T-004` — resposta ao parecer do Codex em `codex/t-004-independent-review` (`docs/reviews/T-004-independent-review.md`).
- Ajustes aplicados em `docs/reviews/T-004-hosting-and-test-plan.md` e `docs/TASKS.md` (sem alterar a arquitetura aprovada `D-004`..`D-014` nem iniciar `T-005`):
  - **Separação Local vs. Piloto Público:** explicitado que Fases 1–4 rodam 100% localmente via Docker Compose sem depender de nuvem, enquanto a hospedagem só bloqueia a Fase 5.
  - **Bloqueante 1 (Execução das APIs no Caminho A):** mapeada cada operação da demo para serviço/plano/processo/cota; incluído dimensionamento no Render Free (2 serviços × 24h = 1.440h > 750h; 12h/dia = 720h), cold start duplo `Knowledge -> Study`, rotina de expiração de 24h e ressalva sobre worker/fila na demo sem upload.
  - **Bloqueante 2 (Armazenamento de objetos):** Neon Free (5 GB objects) e Supabase Free (1 GB storage) reclassificados como **candidatos não homologados** com pendências explícitas (links assinados vs. `D-011`, egress, exclusão e restauração).
  - **Bloqueante 3 (Matriz de cotas e cobrança):** adicionadas fontes oficiais, escopo de franquia, egress/builds, contagem separada publish/consume no CloudAMQP, franquia de US$ 12 no GitHub Actions privado e alerta sobre risco de cobrança se houver cartão cadastrado no Render.
  - **Plano de testes (`CT-03`, `CT-11`, `CT-14`, `CT-15`, `RNF-08`):** isolado projeto Compose descartável + teste de reinício sem `-v`; separado `CT-03` de `CT-04`; HTTP `409` em `CT-11` tratado como candidato até `T-005`; limites de `CT-14` marcados como candidatos + teste de concorrência; critérios prévios do benchmark em `CT-07`; restauração com reconciliação de exclusões/sessões expiradas antes de liberar acesso.
  - **Sugestão:** alinhado o preâmbulo de `docs/TASKS.md` com `T-004` em `IN_REVIEW`.
- Estado: pronto para reconferência do Codex e decisão de Gustavo. Fase 0 e orçamento R$ 0 mantidos; sem merge e sem início da `T-005`.

## Reconferência final — 30/12/2026 — T-004 — Codex

**Recomendo o aceite documental da T-004 e o encerramento da Fase 0 por Gustavo.** O [parecer final](reviews/T-004-independent-review.md) substitui o pedido de ajustes após a conferência de `2c1695e2c8dcc6ff9ee056676ebea9426830ed42` na branch `gemini/t-004-hosting-test-plan`. O autor mapeou as APIs, corrigiu a análise de armazenamento e cobrança, separou as fases locais do piloto e revisou o plano de testes. Nenhum bloqueante documental para desenvolvimento local.

O diff `ba9fb57..2c1695e` passou em `git diff --check`. Sem testes de produto ou implantação. Conferir isolamento do Compose e franquia de CI antes do uso. O piloto depende de comprovar custo zero, expiração e limpeza sem tráfego, restauração e capacidade. Aguardar aceite humano, autorização de integração e aprovação da Fase 1. T-005 não iniciada.


## Encerramento da Fase 0 e autorização da T-005 — 30/12/2026

- **Aceite e merge:** Gustavo aprovou a `T-004` e encerrou a **Fase 0** em 30/12/2026, integrando `2c1695e` (`gemini/t-004-hosting-test-plan`) e `d558252` (`codex/t-004-independent-review`) na `main` com preservação integral dos registros.
- **Estado do backlog:** `T-001`, `T-002`, `T-003` e `T-004` marcadas como `DONE` em `docs/TASKS.md`; `docs/CHANGELOG.md` atualizado para versão `0.3`.
- **Autorização para `T-005` (Fase 1):** autorizada exclusivamente ao **OpenAI Codex** em branch separada (ex.: `codex/t-005-contracts`), para propor estrutura de código e contratos versionados (`D-004`, `D-005`, `D-010`..`D-014`, orçamento R$ 0). Nenhuma outra tarefa de implementação paralela está autorizada.

## Entrega — 30/12/2026 — T-005 — Codex

**IN_REVIEW.** Branch `codex/t-005-contracts`, base sincronizada com `origin/main` em `35d5477fa45b6635d6941e11aefb825ad8b93d18`. A [proposta de estrutura e contratos](../contracts/README.md) reúne OpenAPI 3.1 de Study e Knowledge, JSON Schema 2020-12 para cinco tipos RabbitMQ, exemplos e verificações estáticas. Escopo exclusivo da T-005, sem implementar serviços, ambiente, autenticação ou CI. R$ 0. T-006 não iniciada.

### Validação e participação real

O desktop recusou o tipo `gaplab-tech-lead`. Em `codex exec --sandbox read-only --json`, sessão `01a2c895-0418-7fa3-a230-fec786030659`, o coordenador e os seis tipos de projeto falharam ao iniciar o shell com `app runtime provisioning service is unavailable`. Os IDs locais dessa sessão foram `/root/lead`, `/root/arch`, `/root/back`, `/root/front`, `/root/ops` e `/root/qa`. Nenhum deles produziu artefatos. Os TOMLs ainda indicam Fase 0 e somente leitura. Não foram alterados.

Na sessão desktop, o coordenador delegou via `spawn_agent` aos tipos nativos disponíveis, apontando cada um ao perfil compartilhado de `agents/`. Estes IDs pertencem à sessão desktop, distinta da verificação CLI.

| Papel | Tipo e ID real | Contribuição consolidada |
| --- | --- | --- |
| Tech Lead | `default` · `/root/lead` | Validou leitura e base, distribuiu responsabilidades e definiu sequência e critérios. O coordenador executou as delegações. |
| Software Architect | `architect` · `/root/architecture` | Árvore proposta, limites de dados, autorização sem ciclo, revisão do agregado e compatibilidade de esquemas fechados. |
| Backend Engineer | `backend` · `/root/backend` | Escreveu esquema e exemplos RabbitMQ. Propôs respostas de upload, autorização e idempotência incorporadas ao HTTP. |
| Frontend Engineer | `frontend` · `/root/frontend` | Conferiu fluxos e OpenAPI. A segunda leitura levou a incluir detalhe da tentativa, edição pelo autor, assunto e restrições condicionais de fonte e PDF. |
| DevOps Engineer | `default` · `/root/operations` | Avaliou execução local, isolamento, outbox, ACK e filas com DLQ própria. |
| QA Engineer | `code-review` · `/root/qa` | Detectou descrição de segurança com tipo inválido. Confirmou correção e recomendou revisão externa. |

Backend, Frontend e DevOps trabalharam em paralelo após o desenho inicial. Frontend e QA conferiram os contratos em paralelo. Codex consolidou o OpenAPI, a documentação e o verificador. Para resolver a granularidade de exclusão, a proposta usa um evento terminal por material, com a versão corrente como contexto, sem restringir a remoção a essa versão (D-011).

### Verificação e próximos passos

`./contracts/Test-Contracts.ps1` no PowerShell 7.7 verificou 22 operações, quatro exemplos HTTP válidos e quatro inválidos, cinco exemplos de mensagens válidos e 30 variações inválidas. O verificador é parcial. Não houve validação integral da especificação OpenAPI, execução dos serviços, integração com RabbitMQ/PostgreSQL ou testes de produto. Sem instalação de dependências.

**Revisão solicitada ao Antigravity.** Conferir o diff da branch contra a base, executar o verificador e avaliar D-004 a D-014 e CT-01 a CT-16. Priorizar autorização delegada, isolamento da demo, reenvio após edição, exclusão multiversão, campos de autoria e compatibilidade de versões. Registrar achados e limites por arquivo e linha. Aguardar aceite de Gustavo antes de merge ou T-006.

## Revisão independente — 30/12/2026 — T-005 — Antigravity

- Data, tarefa e commit revisado: 30/12/2026 — `T-005` — commit `d5ff21d6892c8e13dcedc52f89c70b8e8cdb35ba` (`codex/t-005-contracts`, base `35d5477`).
- Branch de revisão: `gemini/t-005-independent-review`.
- Subagentes reais acionados (somente leitura): Tech Lead (`915933a8-517a-4618-b9db-e81c7e10eedd`), Software Architect (`e18f86c1-e090-45c3-ba71-8443d196a643`) e QA Engineer (`19478c72-c6d4-4d65-bf3d-76c2c091dfc4`).
- Evidências verificadas: `git show --stat d5ff21d` (8 arquivos, escopo restrito a `contracts/`, `TASKS.md` e `HANDOFF.md`); `Python 3.15` validou sintaxe JSON dos 4 arquivos JSON; `./contracts/Test-Contracts.ps1` **falhou** no Windows PowerShell `5.1.26100.10248` por exigir `#Requires -Version 7.5` (sem `pwsh` no ambiente).
- Achados principais (ver [relatório completo](reviews/T-005-independent-review.md)):
  - Bloqueantes de processo/escopo/R$ 0: nenhum.
  - Importantes: verificador `Test-Contracts.ps1` incompatível com PS 5.1 local; lacuna de transporte de sessão, `ownerId` opaco e renovação de 24h em `authorizeCollection`/`getSession`; ausência de endpoint interno leve em `Knowledge` para revalidação de `Source`; CSRF e `SameSite` não materializados nos OpenAPIs; rigidez de `additionalProperties: false` na `v1`; cobertura parcial do script estático.
- Conclusão: **recomendar ajustes pontuais** em `codex/t-005-contracts` nos 4 pontos que afetam a base da `T-006` e a verificação local (ou aprovação condicional com esses itens como pré-requisitos da `T-006`, conforme decisão de Gustavo). Sem merge e sem início da `T-006`.

## Resposta à revisão — 30/12/2026 — T-005 — Codex

Branch `codex/t-005-contracts`, base da correção `d5ff21d`. Li o [parecer do Antigravity em 55a06b4](https://github.com/gjbaltieri/lab/blob/55a06b44e9750a1d77ab84aadc827cbfab18a1f7/docs/reviews/T-005-independent-review.md). **IN_REVIEW**, aguardando reconferência externa.

1. Study exige credencial de Knowledge e sessão opaca delegada juntas. `authorizeCollection` passa de 204 para 200 com `ownerId` e `expiresAt`. A demo renova por 24 horas somente em interação válida. Validação preliminar e sondagens não renovam. O mesmo identificador impede prorrogação por reenvio.
2. `validateSource` em Knowledge exige identidade de serviço de Study e valida o vínculo na coleção sem sessão delegada, consulta circular ou texto na resposta de sucesso.
3. Os dois OpenAPIs especificam SameSite=Lax e Origin obrigatório nas nove mutações públicas, inclusive criação da demo. Rejeitar origem ausente, nula ou divergente antes de efeitos.
4. O verificador usa Python padrão para a parte portátil e mantém Test-Json no PowerShell 7.5+. Ver [comandos e limites](../contracts/README.md). As mudanças alteram a proposta v1 ainda sem serviços publicados. Revisar os dois lados juntos.

**Delegações reais no desktop.** `/root/backend` (backend) atualizou Study, `/root/source` (worker) atualizou Knowledge e `/root/portability` (worker) adaptou o PowerShell em paralelo. `/root/qa` (code-review) verificou a integração e apontou a renovação antes de validar o trecho e a cobertura do corpo de autorização. Codex consolidou a confirmação USER após validar o vínculo, reforçou as verificações e registrou os sete [itens restantes](TASKS.md#pendências-da-revisão-t-005) por impacto e fase.

**Resultados locais após ajustes.** `python -B contracts/check_contracts.py` (3.15.2) e `powershell.exe -NoProfile -File ./contracts/Test-Contracts.ps1` (5.1) passaram nas verificações estruturais de 23 operações e cinco exemplos RabbitMQ. O 5.1 avisou sobre cobertura parcial. `pwsh -NoProfile -File ./contracts/Test-Contracts.ps1` (7.7) passou também em cinco exemplos válidos e 30 inválidos de mensagens e cinco válidos e cinco inválidos HTTP. Em ensaio adicional com Python e unittest.mock, nove alterações inválidas em memória foram rejeitadas, incluindo credenciais alternativas, remoção de Origin e presença de corpo no 204. `git diff --check` passou.

Sem validação integral de OpenAPI, simulação de relógio em serviço ou integração real de HTTP, banco ou broker. Sem instalação, T-006 ou merge. R$ 0. Solicito ao Antigravity repetir a verificação no Windows PowerShell 5.1 e conferir D-010, D-011 e D-014 no novo diff.

## Reconferência final — 30/12/2026 — T-005 — Antigravity

- Data, tarefa e commit reconferido: 30/12/2026 — `T-005` — commit `b5f8fb151da941c5dcd7f70cb4c1bf1f8b886803` (`codex/t-005-contracts`), comparado à revisão anterior (`55a06b4`).
- Branch desta reconferência: `gemini/t-005-final-review`.
- Verificação dos 4 pontos prioritários e backlog:
  1. **Identidade delegada, `ownerId` e 24h (`D-010`, `D-014`):** atendido. `authorizeCollection` (`study.openapi.json`) exige Bearer de serviço + `X-Delegated-Session`, distingue `activity` (`USER` | `BACKGROUND`) e `interactionId` estável, e retorna `200` com `CollectionAuthorization` (`ownerId`, `expiresAt`). `Knowledge` autoriza primeiro em `BACKGROUND` e confirma `USER` só após validar vínculos.
  2. **Endpoint interno de revalidação de `Source` (`D-011`):** atendido. `validateSource` (`POST /internal/collections/{collectionId}/sources/validate` em `knowledge.openapi.json`) usa `security: [{"service": []}]` sem sessão delegada ou consulta circular, retornando `204` (`READY`), `404` (inválido ou `DELETING`/`DELETED` em todas as versões) ou `409` (`NOT_READY`).
  3. **`SameSite` e CSRF/`Origin`:** atendido. `SameSite=Lax`, `Path=/`, `HttpOnly`, `Secure` em HTTPS e parâmetro obrigatório `Origin` (rejeitando ausente, `null` ou divergente com `403`) aplicados nas 9 mutações públicas dos dois OpenAPIs.
  4. **Verificador executável no ambiente local (PS 5.1) e pendências no backlog:** atendido. Executado `powershell -ExecutionPolicy Bypass -File ./contracts/Test-Contracts.ps1` (Windows PowerShell `5.1.26100.10248`) e `python -B ./contracts/check_contracts.py` (Python `3.15`) com código de saída `0` (`HTTP: 23 operações, referências, segurança e respostas verificadas. RabbitMQ: estrutura dos cinco exemplos conferida.`, com aviso esperado de validação parcial para `Test-Json` do PS 7.5+). As 7 pendências restantes (`T005-S1`, `T005-S4`, `T005-I6`, `T005-I5`, `T005-S3`, `T005-S2`, `T005-S5`) constam corretamente em `docs/TASKS.md` sem reserva ou autorização antecipada.
- Conclusão: nenhum achado bloqueante. **Recomendo o aceite documental da `T-005`** (`b5f8fb1`), aguardando aprovação humana de Gustavo para merge na `main` e eventual autorização da `T-006`.


## Aceite da T-005 e início da T-006 — 30/12/2026

- **Aceite e merge:** Gustavo aprovou a `T-005` em 30/12/2026 e autorizou o início da `T-006`. Integradas na `main` as entregas `b5f8fb1` (`codex/t-005-contracts`), `55a06b4` (`gemini/t-005-independent-review`) e `cd25284` (`gemini/t-005-final-review`).
- **Estado do backlog:** `T-005` marcada como `DONE`; `T-006` iniciada em `IN_PROGRESS` pelo Gemini / Antigravity na branch `gemini/t-006-foundation`, respeitando orçamento R$ 0 e pendências `T005-S1`, `T005-S4`, `T005-I6` e `T005-I5`.


## Entrega — 30/12/2026 — T-006 — Ambiente local, CI, isolamento e autenticação

- Data, tarefa e agente autor: 30/12/2026 — `T-006` (Fase 1) — Gemini / Antigravity.
- Branch e commit-base: `gemini/t-006-foundation`, base `d0385ac` (`main`).
- Estado: entregue para revisão independente do OpenAI Codex (`IN_REVIEW` em `docs/TASKS.md`).
- Objetivo e requisitos relacionados: fundação local reproduzível (`D-004`, `D-005`), isolamento de bancos, bloqueio de rotas internas no proxy (`T005-S1`), limpeza de cookie em `endSession` (`T005-S4`), política de evolução (`T005-I5`), verificador ampliado (`T005-I6`), autenticação simples (`D-010`), expiração de 24h (`D-014`) e CI gratuito no GitHub Actions (`RNF-01`, `RNF-05`).
- Mudanças realizadas e arquivos:
  - `contracts/http/v1/study.openapi.json`, `contracts/README.md`, `contracts/check_contracts.py` (atendendo `T005-S4`, `T005-I5`, `T005-I6`).
  - `infra/local/docker-compose.yml`, `infra/local/.env.example`, `infra/local/postgres/01-init-dbs.sh`, `infra/local/nginx/default.conf` (dois bancos isolados + `pgvector`, RabbitMQ interno, Nginx bloqueando `/study/v1/internal/*` e `/knowledge/v1/internal/*` com `403`, removendo `X-Delegated-Session` externo).
  - `services/study/` (`package.json`, `tsconfig.json`, `Dockerfile`, `migrations/001_init.sql`, `src/{auth,store,app,server}.ts`, `tests/study.test.ts`).
  - `services/knowledge/` (`requirements.txt`, `Dockerfile.api`, `Dockerfile.worker`, `migrations/001_init.sql`, `src/api/app.py`, `src/worker/main.py`, `tests/test_knowledge.py`).
  - `apps/web/` (`package.json`, `tsconfig.json`, `vite.config.ts`, `index.html`, `src/{main,App}.tsx`, `Dockerfile`).
  - `.github/workflows/ci.yml` (pipeline gratuito em `ubuntu-latest`).
- Comandos e resultados de verificação reais:
  - `powershell -ExecutionPolicy Bypass -File ./contracts/Test-Contracts.ps1`: exit 0 (`HTTP: 23 operações...`, `RabbitMQ: estrutura dos cinco exemplos conferida.`).
  - `docker compose -f infra/local/docker-compose.yml config --quiet`: exit 0 (`COMPOSE_CONFIG_OK`).
  - `services/study`: `npm run typecheck` (`tsc --noEmit`) OK; `npm test` (`node --test tests/study.test.ts`) — **5/5 passaram**.
  - `services/knowledge`: `.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v` — **5/5 passaram**.
  - `apps/web`: `npm run typecheck` OK; `npm run build` (`vite build`) OK.
- Limitações e testes não executados:
  - `docker info` falhou porque o daemon do Docker Desktop não estava em execução nesta máquina Windows (`//./pipe/dockerDesktopLinuxEngine` indisponível). Portanto, a subida real (`docker compose up`), o teste negativo de credencial cruzada no PostgreSQL em runtime e o smoke test de rede no Nginx/RabbitMQ precisam ser executados pelo revisor/ambiente com Docker ativo antes do aceite final.
- Riscos e custo: orçamento R$ 0 mantido; apenas bibliotecas OSS locais e GitHub Actions gratuito.
- Revisão necessária: revisão independente pelo **OpenAI Codex** (verificando código, isolamento, segurança, CI e executando `docker compose up` se o daemon estiver ativo) antes do aceite de Gustavo e início da `T-007`.

- **Validação em runtime via Docker Compose (30/12/2026 — projeto descartável `gaplab-smoke`, `GATEWAY_PORT=18080` pois porta `8080` estava ocupada no host):**
  - `docker compose -p gaplab-smoke -f infra/local/docker-compose.yml up -d`: **7/7 containers ativos** (`postgres`, `rabbitmq`, `study-api`, `knowledge-api`, `gateway` `healthy`; `knowledge-worker` logando `topology_ready`; `web` servindo).
  - `GET /study/v1/health` (`200`), `GET /knowledge/v1/health` (`200`), `GET /` (`200`).
  - **Bloqueio de ingresso (`T005-S1`):** `POST /study/v1/internal/...` e `POST /knowledge/v1/internal/...` retornaram **`403`** no Nginx.
  - **Isolamento de bancos (`D-004`):** `psql -U study_user -d knowledge_db` e `psql -U knowledge_user -d study_db` falharam com `FATAL: permission denied for database` (`exit=2`); `pgvector` (`vector`) confirmado em `knowledge_db`.
  - **Fluxo real de sessão/CSRF/persistência:** `startDemo` sem `Origin` (`403`), com `Origin` (`201`), `getSession` (`200`), `endSession` (`204` + `Set-Cookie: gaplab_session=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax`), reuso (`401`), `register` (`201`), `createCollection` (`201`), `restart study-api` sem `-v` seguido de `login` (`200`) e `listCollections` (`200`) preservando a coleção criada.
  - Limpeza final concluída com `docker compose -p gaplab-smoke down -v`.


## Resposta à revisão independente — 30/12/2026 — T-006 — Antigravity

- Data, tarefa e parecer revisado: 30/12/2026 — `T-006` — resposta aos 4 bloqueantes e 3 importantes de `codex/t-006-independent-review` (`docs/reviews/T-006-independent-review.md`).
- Subagentes reais acionados em paralelo:
  - **Backend Engineer (`e408ce5c-98d4-4e24-8d06-0be4f4a69951`):** `services/study/` e `services/knowledge/`.
  - **Frontend Engineer (`9bdc6335-3398-4875-9ef6-94740ec51931`):** `apps/web/`.
  - **DevOps Engineer (`f4f73435-fa04-41b3-8e8a-946e1672efbb`):** `.gitattributes`, `infra/local/` e `.github/workflows/ci.yml`.
- Correções aplicadas (preservando contratos da `T-005`, orçamento R$ 0 e escopo `T-006`):
  1. **Bloqueante 1 (Knowledge esquema/health):** `services/knowledge/src/api/app.py` e `src/worker/main.py` agora aplicam `migrations/001_init.sql` na inicialização (com falha explícita) e `PgKnowledgeStore.check_health()` verifica `SELECT 1`, extensão `vector` e as 4 tabelas (`materials`, `material_versions`, `chunks`, `outbox_events`).
  2. **Bloqueante 2 (Alinhamento Study/SPA ao OpenAPI v1):** rota `/study/v1/demo-sessions`, `Session.mode = 'DEMO' | 'PRIVATE'`, `Collection` com `collectionId` e `name`, códigos `Error` exatos do enum OpenAPI (`INVALID_REQUEST`, `UNAUTHENTICATED`, `SESSION_EXPIRED`, `FORBIDDEN`, `NOT_FOUND`, `UNAVAILABLE`, etc.) e `JSON.parse` inválido retornando `400 INVALID_REQUEST`.
  3. **Bloqueante 3 (Renovação da demo `D-014` / `CT-15`):** `GET /study/v1/session` e `GET /study/v1/collections` renovam `expiresAt = now + 24h` no servidor e reenviam `Set-Cookie` com `Max-Age=86400`; sessões expiradas/revogadas retornam `401 SESSION_EXPIRED` com `Max-Age=0`.
  4. **Bloqueante 4 (LF em `.sh` no Windows):** `.gitattributes` criado com `*.sh text eol=lf` e `infra/local/postgres/01-init-dbs.sh` renormalizado para LF (`i/lf w/lf`).
  5. **Importante 1 (`PUBLIC_ORIGIN` vs `GATEWAY_PORT`):** `docker-compose.yml` deriva `PUBLIC_ORIGIN: ${PUBLIC_ORIGIN:-http://localhost:${GATEWAY_PORT:-8080}}`.
  6. **Importante 2 (Bindings RabbitMQ `T005-I6`):** `services/study/src/server.ts` vincula `study.materials.v1` a `knowledge.events` para `DocumentReady.v1`, `DocumentFailed.v1`, `EmbeddingStatusChanged.v1` e `DocumentDeleted.v1`.
  7. **Importante 3 (CI reprodutível):** `.github/workflows/ci.yml` usa estritamente `npm ci` e adiciona o job `integration-compose`.
- Verificações e regressão executadas após as correções:
  - `services/study`: `npm run typecheck` OK; `npm test` — **6/6 testes passaram** (incluindo regressão `t0 -> t+23h -> t+25h`, `BACKGROUND`, `USER` idempotente, `endSession` + reuso `401 SESSION_EXPIRED`, `400 INVALID_REQUEST`).
  - `services/knowledge`: `.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v` — **8/8 testes passaram** (incluindo `503 UNAVAILABLE` em esquema ausente).
  - `apps/web`: `npm run typecheck` e `npm run build` OK.
  - **Docker Compose isolado (`gaplab-t006-retest`, volumes novos, `GATEWAY_PORT=18081` sem sobrescrever `PUBLIC_ORIGIN`):**
    - 7/7 containers ativos (`postgres`, `rabbitmq`, `study-api`, `knowledge-api`, `gateway` `healthy`).
    - `knowledge_db` com 4 tabelas (`chunks`, `material_versions`, `materials`, `outbox_events`) + `vector`; `study_db` com 4 tabelas (`collections`, `demo_interactions`, `sessions`, `users`).
    - `rabbitmqctl list_bindings`: confirmadas todas as ligações de `knowledge.commands` (`ProcessDocument.v1`) e `knowledge.events` (`DocumentReady.v1`, `DocumentFailed.v1`, `EmbeddingStatusChanged.v1`, `DocumentDeleted.v1`).
    - `POST /study/v1/demo-sessions` com `Origin: http://localhost:8080` → `403`; com `Origin: http://localhost:18081` → `201`; `GET /session` → `200` com `Set-Cookie` `Max-Age=86400`; `DELETE /session` → `204` (`Max-Age=0`); reuso → `401 SESSION_EXPIRED`; `register` → `201` (`PRIVATE`); `createCollection` (`name`) → `201` (`collectionId`, `name`).
    - `validateSource` contra PostgreSQL real → `404 NOT_FOUND`.
    - Limpeza concluída com `docker compose -p gaplab-t006-retest down -v` (volumes existentes preservados).
- Estado: pronto para reconferência do OpenAI Codex e aceite de Gustavo. Sem merge e sem início da `T-007`.


## Resposta à reconferência (964b975) — 30/12/2026 — T-006 — Antigravity

- Data, tarefa e parecer revisado: 30/12/2026 — `T-006` — resposta à reconferência do Codex (`codex/t-006-independent-review`, `7b44aa0`) sobre `964b975`.
- Subagentes reais acionados em paralelo:
  - **Backend Engineer (`fbe7f766-a9a7-4786-8723-c8b8b0686c7c`):** `services/study/` e `services/knowledge/`.
  - **DevOps Engineer (`9709a6e7-8f90-4cd2-9e42-c575f7ed774c`):** `.github/workflows/ci.yml`.
  - **Browser (`c3d09f01-184d-4f85-9108-40f35fd19de4`):** teste ponta a ponta na interface web.
- Correções implementadas:
  1. **Migração incremental `AUTH` → `PRIVATE` (`services/study/`):** criado `services/study/migrations/002_auth_to_private.sql` e controle transacional `schema_migrations` com `pg_advisory_lock(748290)` em `services/study/src/server.ts`, convertendo `AUTH` → `PRIVATE`, atualizando `sessions_mode_check` e preservando usuários, coleções e sessões `DEMO`.
  2. **Desacoplamento e serialização em Knowledge (`services/knowledge/`):** criado `services/knowledge/src/db.py` (`pg_advisory_lock(748291)` em `apply_migrations`); `src/api/app.py` aplica migração apenas no `lifespan` (não no import); `src/worker/main.py` importa apenas `src.db` e só confere prontidão (`check_health()`) sem disputar DDL.
  3. **Renovação delegada transacional (`services/study/src/store.ts` e `app.ts`):** `PgStudyStore.authorizeCollection` executa inserção em `demo_interactions` e `UPDATE sessions ... WHERE revoked_at IS NULL AND expires_at > NOW() RETURNING expires_at` na mesma transação (`ROLLBACK` se expirada/revogada); `renewDemoSession` verifica `rowCount > 0` retornando `Date | null`.
  4. **CI e `T005-I6` (`.github/workflows/ci.yml`):** `integration-compose` aguarda `topology_ready` do worker, falha explicitamente se faltar qualquer uma das 2 DLQs ou 5 bindings no RabbitMQ, e testa o upgrade incremental `AUTH` → `PRIVATE` do Study em banco isolado.
- Evidências reais executadas após as edições:
  - **Unitários e contratos:** `services/study` (`npm run typecheck` OK, `npm test` — **8/8 passaram**); `services/knowledge` (`unittest` — **9/9 passaram**); `contracts/Test-Contracts.ps1` (exit `0`).
  - **Cenário 1 — Instalação limpa (`gaplab-t006-clean`, `GATEWAY_PORT=18082`):** 7/7 containers ativos/saudáveis; `schema_migrations` (`001_init.sql`, `002_auth_to_private.sql`); `sessions_mode_check` (`DEMO`, `PRIVATE`); `knowledge_db` com 4 tabelas; `knowledge-worker` aguardou esquema e logou `topology_ready`; `rabbitmqctl list_bindings` com os 5 bindings e 2 DLQs.
  - **Teste de navegador (`http://localhost:18082/`, subagente `browser` `c3d09f01-184d-4f85-9108-40f35fd19de4`):** `Iniciar demonstração` (`POST /study/v1/demo-sessions` `201`) → exibiu `"Sessão de demonstração ativa (expira após 24h de inatividade)."` + JSON `DEMO`; `Encerrar sessão` (`DELETE /study/v1/session` `204`) → exibiu `"Sessão encerrada."` e limpou o JSON.
  - **Cenário 2 — Atualização a partir de `40ade2a` (`gaplab-t006-upgrade`, `GATEWAY_PORT=18083`):** aplicado `001_init.sql` de `40ade2a` (`DEMO`/`AUTH`) + inseridos usuário `upgrade@example.com`, coleção `Colecao Anterior 40ade2a`, sessão `AUTH` e sessão `DEMO`; após subir novo `study-api` sem `-v` e reiniciar `study-api` 2x, `002_auth_to_private.sql` foi aplicada, sessão `AUTH` foi convertida para `PRIVATE`, `DEMO` preservada, `login` (`200` `PRIVATE`), `listCollections` (`200` retornando `Colecao Anterior 40ade2a`) e `register` novo (`201` `PRIVATE`).
  - Ambos os ambientes descartáveis limpos com `down -v` sem afetar volumes existentes.
- Estado: pronto para reconferência final do OpenAI Codex e aceite de Gustavo. Sem merge e sem início da `T-007`.


## Correção de bloqueante na CI — 30/12/2026 — T-006 — Antigravity

- Data, tarefa e parecer revisado: 30/12/2026 — `T-006` — correção do bloqueante apontado pelo Codex em `8cdbb85` (`docs/reviews/T-006-independent-review.md`).
- Correção aplicada em `.github/workflows/ci.yml`:
  - Separados `DROP DATABASE IF EXISTS study_upgrade_test;` e `CREATE DATABASE study_upgrade_test;` em dois argumentos `-c` distintos na mesma chamada `psql`, evitando o bloco transacional implícito.
- Evidências executadas:
  - **Local (`gaplab-ci-local`, `GATEWAY_PORT=18084`):** executadas todas as etapas do job `integration-compose` (`DROP DATABASE` + `CREATE DATABASE`, simulação `AUTH` → `002_auth_to_private.sql` → `migrated_mode=PRIVATE`, `knowledge-worker` `topology_ready=OK`, RabbitMQ `2` DLQs e `5` bindings `OK`, limpeza `down -v`).
  - **GitHub Actions remoto (commit `126e6e5`, run [`52856411275`](https://github.com/gjbaltieri/lab/actions/runs/52856411275)):** `completed / success` em todos os 5 jobs (`contracts`, `study-api`, `knowledge-api`, `web` e `integration-compose`).
- Estado: pronto para reconferência final e aceite de Gustavo. Sem merge e sem início da `T-007`.

## T-006 — Conferência independente da CI pelo Codex

**Bloqueante de 8cdbb85 resolvido.** A separação dos dois argumentos `psql -c` já estava publicada em `126e6e5`. Conferi no GitHub Actions os cinco jobs e todas as etapas de integração da [correção](https://github.com/gjbaltieri/lab/actions/runs/52856411275/job/163626699085) e de [4589e00](https://github.com/gjbaltieri/lab/actions/runs/52856724954/job/163627770589). Todos passaram.

Reexecutei os blocos do job em `4589e00` no projeto descartável `gaplab-check-f7d81c3939`, porta 18087. A primeira tentativa local terminou antes das verificações e a segunda retornou erro 23 do curl. No Windows, passei o script por argumento ao Bash e usei NUL para descartar o corpo das respostas. Mantive o workflow Linux intacto.

A execução completa terminou com código 0. Passaram saúde dos serviços e gateway, quatro tabelas e vector, dois HTTP 403 e isolamento de CONNECT. O teste isolado converteu uma sessão AUTH em PRIVATE e aceitou nova sessão PRIVATE. O worker registrou `topology_ready`. A consulta ao RabbitMQ confirmou duas DLQs e cinco bindings. O teste verifica a topologia, sem publicar mensagens. A limpeza removeu os recursos do projeto de teste. Recomendo aceite humano da T-006. Sem merge ou início da T-007.

## 30/12/2026 — T-006 aceita e integrada à main — DONE

Gustavo autorizou o aceite e o merge. O Codex confirmou que a branch local e remota `gemini/t-006-foundation` apontavam para `e8aed62` e integrou a entrega sobre `d0385ac`. Os [cinco jobs da branch](https://github.com/gjbaltieri/lab/actions/runs/52859449691) passaram, incluindo a integração completa após a correção do bloqueante de [8cdbb85](https://github.com/gjbaltieri/lab/blob/8cdbb85/docs/reviews/T-006-independent-review.md).

As pendências de recuperação, renovação delegada e cobertura da CI seguem em [TASKS.md](TASKS.md). T-007 permanece em TODO, sem início autorizado.

## 30/12/2026 — T-007 — Codex — IN_REVIEW

Gustavo autorizou a Fase 2 sobre `0053a30`. Entrega em `codex/t-007-materials` para revisão independente do Antigravity. [Execução, critérios, resultados e limitações](T-007.md).

Três subagentes nativos trabalharam em paralelo. `/root/api007` implementou autorização delegada, persistência, busca e testes HTTP. `/root/worker007` implementou extração, publicação e consumo RabbitMQ, reconciliação e testes de recuperação. `/root/web007` implementou a interface React, sondagem e testes de espera. O Codex consolidou a migração, o envelope da outbox, Compose, gateway, OpenAPIs, testes HTTP integrados, Chrome e CI.

Passaram 46 testes unitários, contratos estáticos, integração com PostgreSQL e RabbitMQ e jornada de materiais no Chrome. T005-S3 incluída nos dois OpenAPIs e no cliente. O teste de mensagens cobre também parte da T005-I6. As demais pendências anteriores continuam registradas. Para a revisão, priorizar a política de versões por nome e hash, as cotas locais, a recuperação de reservas, a autorização por coleção e a exclusão multiversão. Sem merge, implantação ou início da T-008.

## 31/12/2026 — T-007 — Codex — resposta à revisão de 61add4b

Correções em `codex/t-007-materials` sobre `2ca2937`, aguardando reconferência do Antigravity. A [matriz de correções e reprodução](T-007.md) cobre B1, B2 e I1 a I8 do [parecer independente](https://github.com/gjbaltieri/lab/blob/61add4b/docs/reviews/T-007-independent-review.md). Sugestões agrupadas em T007-S1 a T007-S8 no [backlog](TASKS.md).

Três subagentes atuaram em paralelo. `/root/fixworker` corrigiu publicação e extração, `/root/fixapi` tratou vínculo, cookie e multipart e `/root/fixweb` ampliou os testes do cliente e navegador. O Codex corrigiu a sonda do RabbitMQ, integrou os testes e validou a topologia antes de Study, autorização, exclusão e cotas com serviços reais.

Passaram localmente 60 testes unitários, contratos, typechecks Web e Study, duas partidas com volumes novos, recuperação, materiais, cotas no PostgreSQL 16.16 e Chrome. O teste de cotas mediu um envio simultâneo aceito, dez materiais e cinquenta versões válidas, com HTTP 429 além de cada limite. Os novos cenários integram o job integration-compose. Sem alteração de volumes anteriores, merge ou início da T-008. Estado IN_REVIEW.

## 31/12/2026 — T-007 — Gemini / Antigravity — reconferência final independente

Reconferência final independente da `T-007` na branch `codex/t-007-materials` (commit `8edd3468d4bcd97e8c87587325ffabb9225edd98`, base `2ca2937`), comparada ao parecer anterior `61add4b`, executada em modo somente leitura no worktree `mentorestudos-t-007-final` (branch `gemini/t-007-final-review`) com subagentes reais:

- **Tech Lead (`915933a8-517a-4618-b9db-e81c7e10eedd`):** **APROVADO** — consolidação final, aderência ao `WORKFLOW.md` e critérios de aceite.
- **Software Architect (`ac33b289-ac2a-418d-b27c-1a563cf2fbae`):** **APROVADO** — confirmou `B1` (`assert_topology`, adiamento de `UnroutableError` por 5s e reparo de rota preservando `eventId`), `I1` (`DELETE` com `FOR UPDATE` antes de `confirm()`/`USER` retornando `404` sem cookie), `I2` (`Set-Cookie` em `upload` e `delete` via `user_response`) e `I4` (`isolated_extract` com allowlist estrita de `env` e `RLIMIT_CPU`/`RLIMIT_AS`).
- **QA Engineer (`7dccd504-62c3-41dd-8aac-e54638c4e80e`):** **APROVADO** — confirmou `B2` (`tests/e2e/quotas.py` contra PostgreSQL real sem mocks cobrindo concorrência `202`/`429`, 10 materiais ativos, 50 versões e isenção de `FAILED`/`DELETED`), `I4 & I5` (unitários de `isolated_extract`, PDF criptografado, `3000` chunks, multipart real e `503` sanitizado), `I6` (`materials.py` e `quotas.py` com isolamento por dono/coleção, anônimo `401`, `PENDING` `409 NOT_READY`/`DELETE` idempotente, `name IS NULL` após `DELETED` e preservação de `v2`), e `I7 & I8` (`api.test.ts` com `16s` e `retryable=false`; `browser.mjs` com aviso de PDF misto, 2ª versão na UI e XSS inerte).
- **DevOps Engineer (`a107db55-8f19-4cd0-a796-4e31b0c0a1ac`):** **APROVADO** — confirmou `I3` (healthcheck do RabbitMQ com `test -s /var/lib/rabbitmq/.erlang.cookie && exec su-exec rabbitmq rabbitmq-diagnostics -q check_running` e `start_period: 20s`), integração real de `broker_boot.py` e `quotas.py` no job `integration-compose` do `.github/workflows/ci.yml` e registro de `T007-S1` a `T007-S8` em [TASKS.md](TASKS.md) sem reserva antecipada.

Evidências verificadas:
- **GitHub Actions (run `52995920785`, commit `8edd346`):** `completed / success` nos 5 jobs (`contracts`, `study-api`, `knowledge-api`, `web` e `integration-compose`).
- **Verificações locais no worktree `mentorestudos-t-007-final`:** `contracts/Test-Contracts.ps1` (exit `0`, 23 operações HTTP e 5 exemplos RabbitMQ, com aviso de validação parcial em PowerShell < 7.5), `node --test services/study/tests/study.test.ts` (`8/8`), `npm.cmd --prefix apps/web test` (`11/11`) e `git diff --check 2ca2937..8edd346` (exit `0`).

**Parecer:** nenhum achado bloqueante remanescente nem regressão crítica identificada; **recomenda-se o aceite da `T-007` (`8edd3468d4bcd97e8c87587325ffabb9225edd98`) por Gustavo**. Sem merge em `main`, sem início da `T-008` e mantendo orçamento R$ 0.

## 31/12/2026 — T-007 — Integração e aceite na main

Gustavo aceitou a `T-007` e autorizou o merge na `main`, a atualização documental, a validação da CI e a subida local para testes manuais (sem iniciar a `T-008`).

- **Integração realizada:** merge de `codex/t-007-materials` (`8edd3468d4bcd97e8c87587325ffabb9225edd98`) e `gemini/t-007-final-review` (`8c36556cb3937277ea19a17dee5e7029c16fd5f4`) na `main`, preservando os registros do Codex e do Antigravity (incluindo a referência à revisão anterior `61add4b`).
- **Documentação atualizada:** [TASKS.md](TASKS.md) (`T-007` = `DONE`, `T-008` mantida em `TODO` e sugestões `T007-S1`..`T007-S8` preservadas), [CHANGELOG.md](CHANGELOG.md) (seção `0.6`) e este [HANDOFF.md](HANDOFF.md).
- **Orçamento e escopo:** orçamento R$ 0 preservado; `T-008` não iniciada.

## 31/12/2026 — T-007.1 — Gemini / Antigravity — entrega para revisão independente

Implementação da **T-007.1 — Experiência de leitura e exploração de materiais** na branch `gemini/t-007-1-reading-ux` (worktree `mentorestudos-t-007-1`, base `d51424a`), aguardando revisão independente do OpenAI Codex (sem merge em `main`, sem início da `T-008`, orçamento R$ 0 preservado).

### Subagentes acionados
- **Backend Engineer (`a1d356e-631b-4a0e-ac61-cb39bbb5878e`):** migração `003_reading_ux.sql`, estatísticas/termos frequentes em `extract.py`, reconstrução determinística preservando `chunks.id` em `jobs.py`, endpoints `getCollectionLibrary`, `getVersionFile`, `listVersionChunks` e `getChunkContext` em `materials.py`/`routes.py`, além de `test_reading_ux.py`.
- **Frontend Engineer (`3b67207f-96ed-4cac-aea5-dcb2530c9e3d`):** leitor de PDF original completo com `pdfjs-dist` (`PdfViewer.tsx` em `<canvas>` com rolagem contínua, salto de página, zoom, tela cheia, download e alternância para `Texto extraído`), leitor de Markdown formatado com `react-markdown` sem `rehype-raw` e bloqueio de carregamento automático de recursos externos (`MarkdownViewer.tsx`), destaque `<mark>` seguro (`HighlightedText.tsx`), chips de termos frequentes, estatísticas, contexto de trechos e remoção de UUIDs da UI principal (`Materials.tsx`, `api.ts`, `style.css`).
- **QA Engineer (`2d16c57f-8f29-4a86-87d7-3636bc8c6e0c`):** revisão estática independente sem bloqueadores.
- **Browser (`e802a3bb-d878-470b-b84f-42283c2fea80`):** validação visual ponta a ponta em pilha Compose isolada (`http://127.0.0.1:18150/`).

### Evidências executadas após a última edição
- `contracts/Test-Contracts.ps1`: exit `0` (`27` operações HTTP, `5` exemplos RabbitMQ; aviso de validação parcial em PowerShell < 7.5).
- `node --test services/study/tests/study.test.ts`: exit `0` (**8/8** passaram).
- `npm --prefix apps/web run typecheck`: exit `0`.
- `npm --prefix apps/web test`: exit `0` (**15/15** passaram).
- `npm --prefix apps/web run build`: exit `0` (executado após alteração em `apps/web/Dockerfile` que também adicionou `mjs` em `/etc/nginx/mime.types`).
- `python -m unittest discover -s tests -v` (em `services/knowledge` via imagem `gaplab-t007-1-knowledge-api:latest`): exit `0` (**52/52** passaram).
- **Navegador real (`http://127.0.0.1:18150/`):** validados modo demo (`Como estudar.md`), cadastro/coleção, upload de PDF de 3 páginas com gráfico vetorial e tabela + Markdown com imagem externa (`0` requisições a `example.com` e link `javascript:` bloqueado), busca com `<mark>`, `Abrir trecho` com contexto, `Abrir na página 2` abrindo o `<canvas>` do PDF.js diretamente na página 2, rolagem contínua, zoom (`+`/`-`/`Ajustar à largura`), botão `Tela cheia`, `Texto extraído` e `Baixar original`. Estado `IN_REVIEW`.

### Refinamentos de busca e camada de texto do PDF.js (`gemini/t-007-1-reading-ux`)
- **Cards de resultado (`api.ts`, `Materials.tsx`):** adicionada `centerExcerpt()` para centralizar a prévia na ocorrência pesquisada com `<mark>` e exibir `{documento} · Versão N · {página/seção}` no cabeçalho (sem UUIDs), mantendo `Abrir trecho` para expandir contexto.
- **Camada de texto no PDF (`PdfViewer.tsx`, `style.css`):** renderização da `TextLayer` do `pdfjs-dist` alinhada sobre cada `<canvas>`, destaque de termos com `<mark class="pdf-match">` e rolagem automática até a ocorrência ao abrir pela referência da busca.
- **Verificações após a última edição:** `npm --prefix apps/web run typecheck` (exit `0`), `npm --prefix apps/web test` (**16/16**), `npm --prefix apps/web run build` (exit `0`), e validação real no navegador em `http://127.0.0.1:18150/` confirmando prévia centralizada (`…`) e `mark.pdf-match` visível na área útil da página 2 (`insideViewport: true`, `insidePagesContainer: true`).

## 31/12/2026 — T-007.1 — Gemini / Antigravity — resposta à revisão 3d607dd

Correções para todos os bloqueantes (`B1`–`B5`) e os três apontamentos importantes (zoom/posição, Unicode UTF-16 e integridade de legados) da [revisão independente 3d607dd](https://github.com/gjbaltieri/lab/blob/3d607dd/docs/reviews/T-007.1-independent-review.md) na branch `gemini/t-007-1-reading-ux` (`T-007.1` permanece `IN_REVIEW`, sem merge em `main` e sem iniciar `T-008`).

### Correções e testes de regressão adicionados
- **B1 — Limpeza imediata de leitor e conteúdo obsoleto (`Materials.tsx`, `MarkdownViewer.tsx`, `PdfViewer.tsx`, `ExtractedChunksView.tsx`, `api.ts`):** `applyLibraryItems` fecha o leitor e limpa resultados quando a versão ativa sai do catálogo `READY`; falhas `403`/`404`/`503` (ou qualquer erro ao buscar `/file` ou `/chunks`) descartam imediatamente conteúdo previamente carregado.
- **B2 — Abertura exata do `versionId` do resultado (`Materials.tsx`, `api.ts`):** `openViewerForHit` exige `materialId` + `versionId` exatos (`findExactReadyVersion`), recarrega a biblioteca caso desatualizada e exibe erro se a versão não estiver mais disponível, sem abrir outra versão.
- **B3 & Importante #1/#2 — Alinhamento de glifos no PDF.js, ocorrência exata, zoom e Unicode (`PdfViewer.tsx`, `style.css`, `api.ts`, `api.test.ts`):**
  - `.pdf-text-layer` configurada com `--total-scale-factor`, `--min-font-size` e regras exatas da `.textLayer` do `pdfjs-dist` v5; `.pdf-page-frame canvas` usa `max-width: none` dentro de `.pdf-pages` com `overflow: auto`.
  - `computeSpanHighlightSegments` concatena spans da página (suportando palavras divididas) e usa `highlightSnippet` para marcar `data-target-match="true"` na ocorrência do resultado clicado.
  - Zoom `+`/`-` parte da `effectiveScale` no modo `Ajustar à largura` e preserva a página ativa via ancoragem pelo centro da viewport (`captureScrollAnchor`).
  - `buildNormalizedIndexMap` mapeia índices UTF-16 exatos para emojis/surrogates e acentos NFD (`'📚 revisão'` destaca `'revisão'`).
- **B4 & Importante #3 — Isolamento de falhas legadas e verificação de hash (`004_reconcile_isolation.sql`, `jobs.py`, `materials.py`, `test_reading_ux.py`):**
  - `reconcile()` isola falhas por versão com `reconcile_attempts` e backoff exponencial (`reconcile_retry_at`), garantindo progresso das versões íntegras seguintes.
  - `_reconcile_legacy_version()` recusa atribuição ambígua quando há trechos `(page_or_section, content)` duplicados ou divergência de contagem; `version_file()` valida `sha256 == content_hash` antes de entregar o arquivo (`404` se divergir).
- **B5 — Suíte oficial Chrome (`tests/e2e/browser.mjs`):** seletores atualizados para `.result-head`, `.document small:not(.stats)` (sem UUIDs) e versão amigável (`Versão 1` → `Versão 2`), mantendo todas as verificações de HTML inerte e adicionando checagem do leitor PDF (`<canvas>` + `.pdf-text-layer mark.pdf-match`).

### Evidências após a última edição
- `contracts/Test-Contracts.ps1`: exit `0` (`27` operações HTTP, `5` exemplos RabbitMQ; aviso de validação parcial em PowerShell < 7.5).
- `node --test services/study/tests/study.test.ts`: **8/8** passaram.
- `npm --prefix apps/web run typecheck` e `npm --prefix apps/web test`: exit `0` (**20/20** passaram).
- `python -m unittest discover -s tests -v` (`services/knowledge`): **55/55** passaram.
- Integração real em PostgreSQL 16.16 e RabbitMQ (`recovery.py`, `materials.py`, `quotas.py`): todos passaram.
- Suíte oficial Chrome (`tests/e2e/browser.mjs`): `CT-16 T-007 OK`.
- Validação visual dedicada em Chrome (`http://localhost:18150/`, `clorofila_multi.pdf`): `mark.pdf-match` escalou proporcionalmente (`79.22 × 25 px` → `97.56 × 30 px`) acompanhando `<canvas>` (`661 × 855.41 px` → `813.95 × 1053.36 px`) e manteve página `2` ativa após zoom `+`.

## 31/12/2026 — T-007.1 — Reconferência final do Codex

**Pedir ajustes em `e40cdb8de39f8e24cca1bb2d423deaae65d649f7`.** A [reconferência](reviews/T-007.1-final-review.md) registra duas falhas ainda bloqueantes no Chrome. Em B1, após exclusão externa, o download pelo leitor Markdown recebeu 404 e o texto permaneceu visível. Em B3, a marcação passou a acompanhar os glifos, mas clicar no trecho final da página ainda centralizou o primeiro.

B2 abriu a versão correta, com ressalva no rótulo. B4, B5, Unicode e integridade dos legados passaram. Zoom preservou a página no cenário original, mas ainda inverte o sentido em página estreita acima do limite manual. Passaram os 83 testes unitários locais e os [cinco jobs do commit revisado](https://github.com/gjbaltieri/lab/actions/runs/53051021572). Aguardar correções e reconferência. T-007.1 em IN_REVIEW, sem merge ou início da T-008.

## 31/12/2026 — T-007.1 — Gemini / Antigravity — resposta à reconferência final fc73f1f

Correções pontuais dos dois bloqueantes restantes (`B1` e `B3`) e das duas ressalvas (zoom em páginas estreitas e rotulagem neutra) do [relatório final fc73f1f](https://github.com/gjbaltieri/lab/blob/fc73f1f/docs/reviews/T-007.1-final-review.md) na branch `gemini/t-007-1-reading-ux` (`T-007.1` permanece `IN_REVIEW`, sem merge em `main` e sem iniciar `T-007.2` ou `T-008`).

- **B1 — Privacidade no download (`api.ts`, `MarkdownViewer.tsx`, `PdfViewer.tsx`, `Materials.tsx`, `api.test.ts`):** criado `handleViewerDownloadError` e `onUnavailable`; ao receber `403`, `404` ou `503` em `downloadVersionFile`, ambos os leitores (`MarkdownViewer` e `PdfViewer`) limpam imediatamente o conteúdo carregado e invalidam o leitor/resultados na interface, com testes de regressão para ambos os leitores.
- **B3 — Ocorrência exata no PDF sem fallback silencioso (`api.ts`, `PdfViewer.tsx`, `tests/e2e/browser.mjs`):** `findTargetMatchRange` passa a alinhar janelas centradas de `highlightSnippet` sobre mapas normalizados (com espaços colapsados e sem espaços) dos spans concatenados; quando o snippet diverge, `targetRange` retorna `null` sem marcar a primeira ocorrência como fallback silencioso. `tests/e2e/browser.mjs` passou a testar duas ocorrências distintas na página 2 (`Clorofila final` e `Clorofila inicial`), confirmando visibilidade de cada `mark[data-target-match="true"]` dentro de `.pdf-pages`.
- **Zoom em páginas estreitas (`api.ts`, `api.test.ts`):** `computeNextZoomScale` ampliado para `max = 5` com guarda impedindo redução ao clicar `+` (`3.29` → `3.54`, `5.2` → `5.2`).
- **Rotulagem neutra (`Materials.tsx`):** substituído `'Versão anterior'` por `'Versão referenciada'` quando a versão do resultado ainda não foi confirmada na biblioteca.
- **Verificações após a última edição:** `contracts/Test-Contracts.ps1` (`27` operações), `node --test services/study/tests/study.test.ts` (**8/8**), `npm --prefix apps/web run typecheck`, `npm --prefix apps/web test` (**21/21**), `npm --prefix apps/web run build`, `python -m unittest discover -s tests -v` (**55/55**) e `node tests/e2e/browser.mjs` (`CT-16 T-007 OK`, incluindo `multi.pdf` com duas ocorrências na página 2).

## 31/12/2026 — T-007.1 — Aprovação técnica do Codex

**Aprovada em `ebb43821e855610a384e40700d104e1b3c13384f`**, branch `gemini/t-007-1-reading-ux`. A [reconferência pontual](reviews/T-007.1-final-review.md) encerra as quatro pendências de `fc73f1f`. No Chrome, PDF e Markdown foram invalidados após falhas de download (404 real após exclusão, 403 e 503 injetados). Os dois cards abriram a ocorrência correta na página 2. O zoom em página estreita passou de 658 a 708 e voltou a 658 px. O rótulo neutro passou a “Versão 2” após confirmar a referência. QA e frontend participaram da revisão. Os [cinco jobs da CI](https://github.com/gjbaltieri/lab/actions/runs/53053829075) passaram.

## 31/12/2026 — T-007.1 — Integração e aceite na main (liberação da T-007.2)

Gustavo aceitou a `T-007.1` e autorizou o merge de `gemini/t-007-1-reading-ux` (`ebb4382`) e da revisão independente do Codex (`c8210b3`) na `main`, liberando em seguida a **T-007.2 — Organização de materiais** (sem iniciar a `T-008`, orçamento R$ 0 e volumes locais preservados).

- **Documentação atualizada:** [TASKS.md](TASKS.md) (`T-007.1` = `DONE`, `T-007.2` = `IN_PROGRESS`), [CHANGELOG.md](CHANGELOG.md) (seção `0.7`) e este [HANDOFF.md](HANDOFF.md).

## 31/12/2026 — T-007.2 — Gemini / Antigravity — entrega para revisão independente

Implementação da **T-007.2 — Organização de materiais (menu `⋮`, renomear, mover, duplicar)** na branch `gemini/t-007-2-organization` (worktree `mentorestudos-t-007-2`, base `e42c927`), aguardando revisão independente do OpenAI Codex antes de qualquer merge em `main` (sem iniciar `T-008`, orçamento R$ 0 preservado).

### Subagentes acionados
- **Software Architect (`gaplab-t0072-architect` · `c4570961-6937-47f4-b44a-0d523d899890`):** auditoria de contratos OpenAPI, serialização de locks (`pg_advisory_xact_lock` por `owner_id`), cotas e autorização delegada (`BACKGROUND` -> `USER` em `targetCollectionId`).
- **QA Engineer (`gaplab-t0072-qa` · `c27644aa-3802-482f-a07c-304d47da8dc7`):** auditoria de acessibilidade, responsividade do menu `⋮`, segurança XSS e cobertura de testes unitários/E2E.

### Mudanças realizadas
- **Contratos (`contracts/http/v1/knowledge.openapi.json`, `study.openapi.json`, `contracts/check_contracts.py`):** operações `renameMaterial`, `moveMaterial` e `duplicateMaterial`, campo `originalName` em `Material`, código `CONFLICT` no enum `Error.code` e exigência de `409` no verificador estático (`30` operações).
- **Backend (`services/knowledge/migrations/005_material_organization.sql`, `src/api/materials.py`, `src/api/routes.py`, `src/worker/jobs.py`):**
  - Coluna `original_name` com backfill preservada em renomeações, movimentações, duplicações e novas versões; limpeza `original_name=NULL` na exclusão (`reconcile`).
  - `rename`, `move` e `duplicate` serializados com `pg_advisory_xact_lock` por `owner_id`, verificação prévia `BACKGROUND` na origem e no destino (`targetCollectionId`) antes de confirmar `USER`, cotas (`10` materiais ativos e `50` versões em `duplicate`), e cópia isolada de `material_versions`, `chunks` e arquivos em disco (sem compartilhamento destrutivo ao excluir o original).
- **Frontend (`apps/web/src/App.tsx`, `Materials.tsx`, `api.ts`, `style.css`):**
  - Menu de ações `⋮` (`Abrir`, `Baixar`, `Renomear`, `Mover`, `Duplicar`, `Excluir`, restrito a `Abrir`/`Baixar` no modo demo), modais com focus trap/restauração de foco, criação inline de coleção nos modais de mover/duplicar e ajuste mobile (`left: 0`) em `@media (max-width: 760px)`.
- **Documentação (`docs/RESUMO.md`, `docs/TASKS.md`, `docs/HANDOFF.md`):** `RESUMO.md` atualizado com as funcionalidades e etapas atuais; `T-007.2` marcada como `IN_REVIEW`.

### Verificações executadas após as edições
- `contracts/Test-Contracts.ps1`: exit `0` (**30** operações HTTP, **5** exemplos RabbitMQ; aviso parcial para `Test-Json` no PowerShell 5.1).
- `node --test services/study/tests/study.test.ts`: exit `0` (**8/8** passaram).
- `npm --prefix apps/web test`: exit `0` (**26/26** passaram).
- `npm --prefix apps/web run typecheck` e `npm --prefix apps/web run build`: exit `0`.
- `python -B -m unittest discover -s tests -p "test_*.py" -v` (em `services/knowledge` via imagem Docker `gaplab-t007-2-e2e-knowledge-api`): exit `0` (**60/60** passaram).
- **Integração real em PostgreSQL 16 + RabbitMQ + Chrome (`gaplab-t007-2-e2e`, porta `18157`, limpo com `down -v`):**
  - `tests/e2e/recovery.py`: **passou** (`CT-05`, `CT-04`, `T005-I6`, `CT-09`).
  - `tests/e2e/materials.py`: **passou** (incluindo `T-007.2 OK: rename, duplicate com isolamento pós-exclusão, move e originalName`).
  - `node tests/e2e/browser.mjs`: **passou** (`CT-16 T-007 OK`, incluindo menu `⋮` em largura `375px`, `Renomear` com payload HTML inerte, `Duplicar` com criação inline de coleção, `Mover` e `Excluir`).

## 01/01/2027 — T-007.2 — Gemini / Antigravity — resposta à revisão independente do Codex (`cd1f184`)

Correções completas para todos os bloqueantes (`B1`–`B4`) e os quatro ajustes importantes de `docs/reviews/T-007.2-independent-review.md` na branch `gemini/t-007-2-organization` (`T-007.2` permanece `IN_REVIEW`, sem merge em `main` e sem iniciar `T-008`, orçamento R$ 0 mantido).

> **Solicitação ao Codex:** o parecer `docs/reviews/T-007.2-independent-review.md` estava apenas no worktree local (`codex/t-007-2-independent-review`); solicitamos a publicação da branch de revisão no remoto antes/junto da reconferência.

### Subagentes acionados
- **Backend Engineer (`gaplab-t0072-backend-fix` · `c08dd000-059d-4e8c-9456-06bd2cdcaa0e`):** `services/knowledge/` (`B2`, `B3`, `B4`, `I1`).
- **Frontend Engineer (`gaplab-t0072-frontend-fix` · `e06f0339-07e6-4f56-ace9-f02f9ef1a836`):** `apps/web/` (`B1`, `B3`, `B4`, `I1`, `I2`, `I3`).
- **QA Engineer (`gaplab-t0072-qa-fix` · `7379fb52-f15b-4f56-ace9-f02f9ef1a836`):** suítes E2E `tests/e2e/materials.py` e `tests/e2e/browser.mjs`.

### Correções implementadas
- **B1 — Privacidade imediata (`Materials.tsx`, `api.ts`, `api.test.ts`):** `handleOrgActionError` e `invalidateOrgPrivacy` fecham imediatamente o modal, fecham o leitor (`PdfViewer`/`MarkdownViewer`), limpam resultados de busca e esvaziam o catálogo ao receber `403`, `404` ou `503` (revalidando a coleção de origem quando apenas o destino falha), mantendo `409`/`400`/`429` como erros recuperáveis no modal.
- **B2 — Duplicação exclusiva da atual `READY` e identidade imutável (`005_material_organization.sql`, `materials.py`, `jobs.py`, `db.py`):** criada tabela `material_contents` (preparada para embeddings futuros sem implementar `T-009`) com `content_id` em `material_versions` e `chunks`. `duplicate` exige `targetCollectionId != collectionId`, copia exclusivamente `current_version_id` quando `READY` (retornando `409 NOT_READY` se `FAILED`/`PENDING`/`PROCESSING`), gera `v1` independente consumindo `1` material e `1` versão lógica (`49/50` passa, `50/50` falha), e compartilha bytes/trechos/índice sem duplicar arquivos em disco ou linhas em `chunks`. Na reconciliação (`jobs.py`), a origem é revogada imediatamente e `material_contents`/`chunks`/arquivo físico só são removidos após a exclusão do último vínculo sob trava por `owner_id`.
- **B3 — Idempotência persistente e colisões de conteúdo (`005_material_organization.sql`, `materials.py`, `routes.py`):** criada tabela `organization_idempotency` para `Idempotency-Key` em `rename`, `move` e `duplicate` (mesma chave + payload retorna resposta salva sem reexecutar/cobrar cota; payload divergente retorna `409 IDEMPOTENCY_CONFLICT`); adicionados `expectedVersionId` e `expectedName` (`409 VERSION_CONFLICT`); `move` rejeita colisão de hash de qualquer versão no destino e `duplicate` rejeita colisão da versão atual no destino (`409 VERSION_CONFLICT`).
- **B4 — Compatibilidade v1 (`knowledge.openapi.json`, `study.openapi.json`, `check_contracts.py`, `materials.py`, `routes.py`, `api.ts`):** removidos `originalName` de `LibraryItem` e `"CONFLICT"` de `Error.code.enum` (preservando os esquemas fechados v1 de `e42c927`) e adicionado endpoint aditivo `GET /knowledge/v1/collections/{collectionId}/materials/metadata` (`listCollectionMetadata`).
- **Ajustes importantes (`I1`–`I4`):** preservação da extensão real (`.md`/`.pdf`) no backend e edição apenas do nome-base com sufixo fixo na UI (`I1`); exclusão da coleção atual em `Duplicar`, seleção explícita (`Selecione uma coleção...`) e exibição do impacto nas cotas (`I2`); ícone `EllipsisVertical` (`lucide-react`) no canto superior direito dos cards em desktop e mobile `375×812` + restauração de foco no sucesso (`I3`); atualização de `D-011` em `docs/DECISIONS.md` e das cotas por proprietário em `docs/TASKS.md` (`I4`).

### Evidências reais executadas após a última edição
- `git diff --check e42c927...HEAD`: exit `0`.
- `contracts/Test-Contracts.ps1`: exit `0` (**31** operações HTTP, **5** exemplos RabbitMQ; aviso parcial para `Test-Json` no PowerShell 5.1).
- `node --test services/study/tests/study.test.ts`: exit `0` (**8/8** passaram).
- `npm --prefix apps/web test`, `typecheck` e `build`: exit `0` (**28/28** passaram).
- `python -B -m unittest discover -s tests -p "test_*.py" -v` (imagem `gaplab-t007-2-fix-knowledge-api`): exit `0` (**64/64** passaram).
- **Suíte E2E isolada (`gaplab-t007-2-fix`, porta `18159`, limpa com `down -v`):**
  - `tests/e2e/recovery.py`: **passou** (`CT-05`, `CT-04`, `T005-I6`, `CT-09`).
  - `tests/e2e/materials.py`: **passou** (`B2`, `B3`, `B4`, `I1`, cota `49/50` e `50/50`, exclusão em ambas as ordens e concorrência via `ThreadPoolExecutor`).
  - `node tests/e2e/browser.mjs`: **passou** (`CT-16 T-007 OK`, incluindo `B1`, `I1`, `I2`, `I3` em desktop e `375×812`).

## 01/01/2027 — T-007.2 — Gemini / Antigravity — correção pontual à reconferência `58cd39c` (`180f30e`)

Correções pontuais para os bloqueantes de privacidade (`B1/B3`) e integridade de arquivos (`B2/B3`), falha na CI (`tests/e2e/materials.py:346`) e ressalvas do [parecer `58cd39c`](reviews/T-007.2-recheck-180f30e.md) na branch `gemini/t-007-2-organization` (`T-007.2` permanece `IN_REVIEW`, sem merge em `main` e sem iniciar `T-008`, orçamento R$ 0 mantido).

### Subagentes acionados
- **Software Architect (`gaplab-arch-recheck` · `c09b0c50-2b0e-4b10-9810-8de5051bc168`):** auditoria do desenho de privacidade (`organization_idempotency`), coordenação atômica de `sweep_files` + `complete`/`duplicate`, reparo de `chunk_index IS NULL` e migração incremental `005 -> 006`.
- **Backend Engineer (`gaplab-back-recheck` · `cdfc145c-db3e-4ef8-b0d3-378860e9bde4`):** `services/knowledge/` (`005` restaurada + `006`, privacidade `B1/B3`, atomicidade `B2/B3`, reparo de legados e `test_organization.py`).
- **QA Engineer (`gaplab-qa-recheck` · `ab0d9369-e850-46cc-9e35-bd7348831b60`):** `tests/e2e/materials.py` e `tests/e2e/browser.mjs` (diagnóstico HTTP na linha 346, barreira real de concorrência, cota `10`, migração incremental, botão desabilitado e validação de bytes no Chrome).

### Correções implementadas
- **1. Privacidade B1/B3 (`006_content_identity_and_idempotency.sql`, `materials.py`, `jobs.py`):** `organization_idempotency` passa a registrar `source_material_id` e `target_material_id`; `Materials.delete()` expurga `response_body = '{}'` já em `DELETING` (sem adquirir advisory lock após `FOR UPDATE` para evitar deadlock AB-BA) e `reconcile()` repete o expurgo em `DELETED`; `_lookup_idempotency` e `rename`/`move`/`duplicate` revalidam autorização (`confirm()`) e disponibilidade viva (`FOR SHARE`, `NOT IN ('DELETING', 'DELETED')`, checando destino em `move` e origem+destino em `duplicate`), retornando `404 NOT_FOUND` sem dados privados e sem recriar ao repetir chaves antigas (`409 IDEMPOTENCY_CONFLICT` se payload divergir).
- **2. Integridade B2/B3 (`jobs.py`, `materials.py`):** `sweep_files()` agora executa cada arquivo dentro de transação travada por `pg_advisory_xact_lock(owner_id)` com consulta SQL única (`FOR UPDATE` em `material_versions` + checagem de `material_contents.storage_key`), realizando `unlink` dentro da transação travada; promoção de legado mantém `version_id = NULL` (limpando órfãos duplicados entre coleções quando `content_id != new_cid`) e `reconcile()` / `_reconcile_legacy_version()` reparam `chunk_index IS NULL` também via `content_id` e `COALESCE(mc.storage_key, v.id::text)`.
- **3. Migração incremental (`005_material_organization.sql`, `006_content_identity_and_idempotency.sql`):** `005` restaurada ao formato exato de `cd1f184` e novas estruturas/colunas movidas para a `006` totalmente idempotente (`ADD COLUMN IF NOT EXISTS source_material_id`, `target_material_id` e expurgo de linhas anteriores sem vínculo).
- **4. Contratos, Frontend e E2E/CI (`knowledge.openapi.json`, `api.ts`, `Materials.tsx`, `api.test.ts`, `materials.py`, `browser.mjs`):** removida propriedade residual `originalName` do schema `Material` v1; truncamento Unicode por code points (`sliceByCodePoints`) em `defaultDuplicateName`; botão de confirmação desabilitado enquanto não houver destino válido; ordem `Renomear`, `Mover`, `Duplicar`, `Abrir`, `Baixar`, `Excluir`; diagnóstico HTTP sanitizado e tratamento de `429`/`503` transitórios via `Retry-After` em `tests/e2e/materials.py`.

### Evidências reais executadas após a última edição
- `git diff --check e42c927...HEAD`: exit `0`.
- `contracts/Test-Contracts.ps1`: exit `0` (**31** operações HTTP, **5** exemplos RabbitMQ; aviso parcial para `Test-Json` no PowerShell 5.1).
- `node --test services/study/tests/study.test.ts`: exit `0` (**8/8** passaram).
- `npm --prefix apps/web test`, `typecheck` e `build`: exit `0` (**28/28** passaram, incluindo Unicode `'a'.repeat(241) + '📚z.pdf'`).
- `python -B -m unittest discover -s tests -p "test_*.py" -v` (imagem `gaplab-t007-2-recheck-knowledge-api`): exit `0` (**68/68** passaram, incluindo validação estrita de `Material`/`LibraryItem` v1, rollback, isolamento `403`, cota `10`, `B1/B3` e `B2/B3`).
- **PostgreSQL 16 real + suíte E2E isolada (`gaplab-t007-2-recheck`, porta `18163`, limpa com `down -v`):**
  - `tests/e2e/recovery.py`: **passou** (`CT-05`, `CT-04`, `T005-I6`, `CT-09`).
  - `tests/e2e/materials.py`: **passou** (`B1/B3` antes/em `DELETING`/após `DELETED`, barreira real `threading.Barrier` entre `sweep_files` e promoção de legado + reparo `chunk_index IS NULL`, cota `10` e `49/50`, e migração incremental `001..004 -> cd1f184-005 -> 006`).
  - `node tests/e2e/browser.mjs`: **passou** (`CT-16 T-007 OK`, incluindo botão desabilitado sem destino, comparação de bytes do download e ausência de `originalName` em `/library` e `/materials`).

Solicitada nova reconferência independente do OpenAI Codex após a publicação deste commit e confirmação da CI verde.

## 01/01/2027 — T-007.2 — Gemini / Antigravity — correção pontual do bloqueante residual A → B → C (`a6d313f`)

Correção estritamente pontual na branch `gemini/t-007-2-organization` partindo de `a6d313f` (que havia passado 5/5 na [CI 53161530395](https://github.com/gjbaltieri/lab/actions/runs/53161530395)), preservando os identificadores originais de trechos e referências no cenário **A (legado) → B (upload do mesmo conteúdo) → C (duplicação A → C)** (`T-007.2` permanece `IN_REVIEW`, sem merge em `main` e sem iniciar `T-008`).

### Subagentes acionados
- **Backend Engineer (`gaplab-back-abc` · `bec17f0e-ac4d-482c-a7b5-70606f8357f3`):** `services/knowledge/src/api/materials.py`, `src/worker/jobs.py`, `tests/test_knowledge.py` e `tests/test_organization.py`.
- **QA Engineer (`gaplab-qa-abc` · `8d1db704-92bb-4db9-9024-ed03e0cd2774`):** regressão E2E `A → B → C` em PostgreSQL real em `tests/e2e/materials.py`.

### Correção implementada
- **`services/knowledge/src/api/materials.py`:** removida a exclusão `DELETE FROM chunks WHERE version_id=%s AND content_id IS NULL` no ramo `content_id != new_cid` de `Materials.duplicate()`. Os trechos legados originais de A permanecem intactos com seus `chunks.id` originais enquanto `material_versions.content_id` é vinculado e a cópia C aponta exclusivamente para `content_id`. `search()`, `version_chunks()`, `chunk_context()` e `version_file()` selecionam o conjunto ativo próprio (`version_id`) quando a versão ainda possui trechos próprios (evitando hits duplicados e preservando `chunkId` originais) e `content_id` nos demais casos; `chunk()`, `chunk_context()` target e `validate_source()` aceitam ambos.
- **`services/knowledge/src/worker/jobs.py`:** `_reconcile_legacy_version()` e `reconcile()` (`legacy_rows` e exclusão `DELETING -> DELETED`) respeitam o conjunto ativo sem gerar `CHUNK_COUNT_MISMATCH`, expurgando `material_contents`/`chunks` compartilhados e arquivo físico somente após remoção do último vínculo; `sweep_files()` exige `mc_storage_key IS NOT NULL` (ou `demo-v1`) antes de remover arquivo `READY` redundante.

### Evidências reais executadas após a última edição
- `git diff --check e42c927`: exit `0`.
- `contracts/Test-Contracts.ps1`: exit `0` (**31** operações HTTP).
- `node --test services/study/tests/study.test.ts`: exit `0` (**8/8**).
- `npm --prefix apps/web test`, `typecheck` e `build`: exit `0` (**28/28**).
- `python -B -m unittest discover -s tests -p "test_*.py" -v` (imagem `gaplab-t007-2-abc-knowledge-api`): **73/73 OK** com `DATABASE_URL` em PostgreSQL 16 real (`0` falhas, `0` skips) e `70/70 OK` (`3` skips de PG) sem `DATABASE_URL`.
- **Compose isolado (`gaplab-t007-2-abc`, porta `18167`, limpo com `down -v`):** `tests/e2e/recovery.py`, `tests/e2e/materials.py` (incluindo `T-007.2 OK: cenário A (legado) -> B (upload) -> C (duplicate) validado`) e `node tests/e2e/browser.mjs` (`CT-16 T-007 OK`) passaram integralmente.

Solicitada ao OpenAI Codex uma última reconferência focada exclusivamente nessa falha após a confirmação da CI verde.


## 01/01/2027 — T-007.2 — Parecer final independente do Codex (`5b1433c`)

A [reconferência final](reviews/T-007.2-final-review.md) aprovou tecnicamente a implementação `45f6b2d`, depois de reproduzir em PostgreSQL real a preservação dos UUIDs legados no cenário A → B → C, exclusão nas duas ordens, referências e busca, compartilhamento físico e expurgo do último vínculo. O controle negativo com `a6d313f` reproduziu o HTTP 404 anterior; o teste de regressão passou com `45f6b2d`. A [CI 53164345028](https://github.com/gjbaltieri/lab/actions/runs/53164345028) aprovou os cinco jobs. Histórico completo em [parecer inicial](reviews/T-007.2-independent-review.md), [primeira reconferência](reviews/T-007.2-recheck-180f30e.md), [segunda reconferência](reviews/T-007.2-recheck-a6d313f.md) e [parecer final](reviews/T-007.2-final-review.md).

**Situação:** aprovada tecnicamente, aguardando aceite explícito de Gustavo e merge na `main`. **T-008 não iniciada.**


## 01/01/2027 — T-007.2 — Aceite humano e integração na main

Gustavo autorizou expressamente a integração do [PR #1](https://github.com/gjbaltieri/lab/pull/1) em `main`. O GitHub confirmou o merge `6a4bc0e6bc4a8393cc4dd8b631edd0ace76cce08`, com revisão final independente aprovada em `45f6b2d` e todos os cinco checks da [CI do PR 53173380350](https://github.com/gjbaltieri/lab/actions/runs/53173380350) aprovados. **T-007.2: DONE. T-008: TODO, não iniciada.**
