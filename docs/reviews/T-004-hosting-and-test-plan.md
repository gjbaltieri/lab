# T-004 — Análise de Hospedagem Gratuita, Cotas e Plano de Teste

- **Tarefa:** `T-004` (Fase 0 — Descoberta)
- **Responsáveis:** Gemini / Antigravity com subagentes **DevOps Engineer** (`80feef4b-5c7c-4b8c-9789-2f39e568e8e5`) e **QA Engineer** (`96a95278-0280-446b-94a7-d10c7292847e`)
- **Data da verificação:** 30/12/2026
- **Branch:** `gemini/t-004-hosting-test-plan` (base `main` em `ba9fb57`)
- **Restrições:** Orçamento **R$ 0** (`D-001`), nenhuma conta criada, nenhum deploy realizado, Fase 0 mantida.

---

## 1. Matriz Comparativa de Hospedagem e Cotas (Orçamento R$ 0)

| Componente | Candidato(s) | Limites verificados (30/12/2026) | Comportamento ao exceder | Risco de cobrança | Adequação à stack (`D-005`) |
| --- | --- | --- | --- | --- | --- |
| **Frontend (React + TS)** | **Cloudflare Pages** | Banda e reqs estáticas ilimitadas; 500 builds/mês; 20.000 arquivos/deploy; 25 MiB/arquivo. | *Fail-closed* (erro ao atingir limite). | **Zero** (sem cartão; sem cobrança automática). | **Alta.** Atende integralmente ao SPA. |
| **Study API (Node.js + TS)** | **Render Free Web Service** | 750 h/mês por *workspace*; spin-down após 15 min (cold start de segundos a 1 min); sem disco persistente. | Suspende serviço até o próximo ciclo mensal. | **Zero** (plano Free). | **Média.** Roda Node/TS padrão, mas pool de 750 h/mês é compartilhado e cold start afeta timeouts de autorização (`D-010`). |
| **Study API (alt.)** | **Cloudflare Workers** | 100.000 req/dia; 10 ms CPU/invocação; 128 MB RAM. | Erro/bloqueio por cota. | **Zero**. | **Baixa/Média.** Exige adaptação para runtime V8/Workers, divergindo do Compose local. |
| **Knowledge API + Worker (Python)** | **Render Free Web Service** | 750 h/mês por *workspace*; spin-down após 15 min; sem disco persistente; RAM/CPU restritas. | Suspende serviço; spin-down derruba consumo contínuo. | **Zero**. | **Inadequada para stack completa.** Spin-down derruba worker RabbitMQ; compete pelas 750 h/mês; risco de OOM com embeddings locais. |
| **PostgreSQL + `pgvector`** | **Neon Free** | Permanente, sem cartão; 1 GB/projeto (até 100 projetos); 100 CU-h/mês (até 2 CU / ~8 GB RAM ativo); scale-to-zero em 5 min sem expirar. | Suspende compute ao atingir 100 CU-h/mês. | **Zero** (sem cartão). | **Alta.** Permite isolamento entre `Study DB` e `Knowledge DB` (`D-004`) com `pgvector` nativo. |
| **PostgreSQL (alt.)** | **Supabase Free** | Sem cartão; 500 MB DB; 500 MB RAM (Nano); máx. 2 projetos ativos; pausa após 7 dias inativo. | Pausa/bloqueio por limite ou inatividade. | **Zero** (sem cartão). | **Média.** Mais restritivo em espaço e pausa de 7 dias que o Neon Free. |
| **PostgreSQL (alt.)** | **Render Free PostgreSQL** | 1 GB; expira após **30 dias** (+ 14 dias de graça antes da exclusão); sem backups automáticos. | Exclusão permanente após expiração. | **Zero**. | **Inadequada.** Incompatível com piloto contínuo. |
| **RabbitMQ (`D-005`)** | **CloudAMQP (Little Lemur)** | Sem cartão; 1.000.000 msgs/mês; 20 conexões simultâneas; 100 filas; 10.000 msgs em fila; TTL 28 dias fila ociosa; purge após 2 meses sem tráfego. | Bloqueia publicação ao atingir cota. | **Zero** (sem cartão; sem cobrança automática). | **Alta** para baixo volume/piloto. Exige controle estrito de conexões (<= 20). |
| **Storage de PDFs (`D-007`, `D-011`)** | **Nenhum provedor validado** | Render Free não possui disco persistente; Neon/Supabase DB não substituem object storage de binários. | Perda de arquivos em restart/spin-down no Render. | N/A | **Lacuna crítica.** Impede persistência durável de PDFs privados em nuvem gratuita no momento. |
| **CI (GitHub Actions)** | **GitHub Actions** | Público: minutos ilimitados. Privado: 2.000 min Linux/mês + 500 MB artefatos/cache. | Bloqueia jobs ao exceder cota. | **Zero** (sem método de pagamento). | **Alta.** Repositório público elimina gargalo de minutos. |

*(Nota sobre **GitHub Student Developer Pack**: em análise; conforme `D-008`, créditos temporários exigem plano de saída e bloqueio de excedente antes de qualquer uso).*

---

## 2. Diagnóstico de Viabilidade da Fase 5 (Piloto Público R$ 0)

A arquitetura completa (`docs/ARCHITECTURE.md`) **não cabe integralmente em hospedagem 100% gratuita sem cartão** hoje por dois gargalos objetivos:
1. **Sem disco persistente para PDFs privados (`D-007`, `D-011`):** sem Object Storage gratuito *fail-closed* e sem cartão, não há onde persistir uploads privados com segurança entre restarts.
2. **RAM/CPU e ciclo de vida do Worker Python + embeddings locais (`D-006`):** spin-down de 15 min no Render Free derruba o consumidor RabbitMQ, serviços múltiplos competem pelas 750 h/mês do workspace e modelos locais de embeddings têm alto risco de OOM em tiers gratuitos.

### Estratégia recomendada para cumprir o Gate de Hospedagem (`docs/ROADMAP.md`)
1. **Fases 1 a 4 100% locais via Docker Compose (`D-005`):** construir e validar `Study`, `Knowledge`, worker, PostgreSQL/`pgvector`, RabbitMQ e benchmark de embeddings localmente.
2. **Fase 5 em duas opções transparentes (decisão humana antes de `T-010`):**
   - **Caminho A — Demo Pública R$ 0 com Núcleo Lexical:** Frontend no **Cloudflare Pages**, bancos no **Neon Free** e RabbitMQ no **CloudAMQP**, publicando apenas a **demo pública sem upload (`D-007`)** com coleções pré-carregadas e **busca lexical PostgreSQL (`D-006`)** (sem worker de embeddings em nuvem).
   - **Caminho B — MVP Local Completo:** se não houver provedor R$ 0 *fail-closed* para Object Storage + worker Python até a Fase 5, manter a aplicação completa executável localmente e **não prometer upload privado nem busca vetorial na URL pública**.

---

## 3. Plano de Validação por Gates (`docs/TEST_PLAN.md`)

### 3.1 Gate Fase 1 — Fundação local
- Subida limpa do Docker Compose (`down -v` + `up -d --build`) com todos os serviços `healthy`.
- Healthchecks reais de `Study API`, `Knowledge API` e `Knowledge worker` conectados aos seus bancos e ao RabbitMQ.
- **Teste negativo de isolamento de bancos (`D-004`):** credencial de `Study` falha ao tentar acessar `Knowledge DB` e vice-versa.
- Portas internas (PostgreSQL, RabbitMQ, storage) restritas à rede local; autenticação simples padrão (`D-010`) rejeitando requisições sem sessão (`401`/`403`).
- CI no GitHub Actions (lint, tipos, testes unitários e validação de contratos) dentro da cota gratuita.

### 3.2 Gate Fases 2–4 — Núcleo + Busca Híbrida (`CT-01` a `CT-16`)
- **Materiais (`CT-01`..`CT-05`, `CT-08`, `CT-09`):** Markdown válido sem paginação; PDF misto com aviso de cobertura parcial e rejeição sem nenhuma página textual (`D-013`); redelivery sem duplicação (`CT-04`); retry com backoff e DLQ (`CT-05`); autorização fechada inclusive com cache preenchido ou `Study` indisponível (`CT-08`); exclusão multiversão + reconciliação de arquivos originais, projeções, trechos, embeddings, índices e caches mesmo com mensagem atrasada (`CT-09`, `D-011`).
- **Estudo (`CT-10`..`CT-13`, `CT-16`):** revisão `1, 3, 7, 14, 30` dias mantendo `30` e reiniciando no erro, com corte `America/Sao_Paulo` em UTC testado às `23h59` (`CT-10`, `D-012`); idempotência e conflito `409` (`CT-11`); preservação de versão na alteração e remoção manual via nova versão (`CT-12`, `D-011`); estado `"não avaliado"` sem tentativas (`CT-13`); fluxo E2E no navegador com teclado (`CT-16`).
- **Busca e Cotas (`CT-06`, `CT-07`, `CT-14`):** continuidade lexical em falha vetorial (`CT-06`); benchmark lexical vs. híbrida em pt-BR/en com `Recall@5`, `MRR@10`, pico de RAM, CPU e latência `p50`/`p95` (`CT-07`, `RNF-08`); imposição no servidor dos limites (`5 MB`, `50` páginas, `10` materiais, `1` processamento simultâneo) e resposta segura em esgotamento de cota (`CT-14`).

### 3.3 Gate Fase 5 — Piloto Público R$ 0 (bloqueante antes de abrir URL)
- Smoke tests pós-deploy em HTTPS com portas internas fechadas.
- Verificação de comportamento *fail-closed* ao atingir cotas gratuitas (sem cobrança automática).
- **Teste real de backup e restauração** dos dois bancos lógicos (`Study DB` e `Knowledge DB`) em instância limpa.
- Verificação de isolamento entre sessões anônimas A e B, bloqueio de upload anônimo na API, renovação de atividade e **expiração após 24h de inatividade** (`CT-15`, `D-014`).

---

## 4. Riscos de Teste e Limitações Atuais (Fase 0)

- **Riscos técnicos previstos:** *flakiness* temporal/concorrência (mitigar com abstração de relógio `Clock` e ganchos determinísticos); divergência de RAM/CPU entre Docker local e tiers gratuitos; vazamento por cache não invalidado após revogação/exclusão; viés em corpus pequeno no benchmark.
- **O que permanece não validado na Fase 0:** execução real dos serviços, contratos JSON executáveis, medição real de RAM/CPU para embeddings e comportamento real de throttling dos provedores (dependentes da Fase 1+ e de teste prático antes da Fase 5).
