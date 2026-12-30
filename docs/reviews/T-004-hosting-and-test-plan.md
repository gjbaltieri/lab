# T-004 — Análise de Hospedagem Gratuita, Cotas e Plano de Teste

- **Tarefa:** `T-004` (Fase 0 — Descoberta)
- **Responsáveis:** Gemini / Antigravity (com subagentes DevOps `80feef4b-5c7c-4b8c-9789-2f39e568e8e5` e QA `96a95278-0280-446b-94a7-d10c7292847e`; revisada após parecer independente do Codex)
- **Data da verificação:** 30/12/2026
- **Branch:** `gemini/t-004-hosting-test-plan` (base `main` em `ba9fb57`)
- **Restrições:** Orçamento **R$ 0** (`D-001`), nenhuma conta criada, nenhum deploy realizado, arquitetura aprovada (`D-004`..`D-014`) preservada, Fase 0 mantida.

> **Nota de escopo:** Este documento é uma análise técnica e proposta de validação. Sua aprovação **não** autoriza criação de contas, publicação/deploy nem início da Fase 1 (`T-005`). Cotas publicadas não comprovam disponibilidade na conta, compatibilidade técnica ou consumo real até o teste prático no ambiente isolado.

---

## 1. Separação Clara: Ambiente Local (Fases 1–4) vs. Piloto Público (Fase 5)

| Dimensão | Desenvolvimento e Testes Locais (Fases 1–4) | Piloto Público (Fase 5 — `T-010`) |
| --- | --- | --- |
| **Dependência de nuvem** | **Nenhuma** (apenas GitHub Actions para CI gratuito e download autorizado de dependências/modelos). | Requer provedores R$ 0 validados no **Gate de Hospedagem** (`docs/ROADMAP.md`). |
| **Componentes** | Docker Compose completo (`D-005`): React SPA, Study API (Node/TS), Knowledge API + Worker (Python/FastAPI), PostgreSQL (`Study DB` + `Knowledge DB` + `pgvector`), RabbitMQ e volume local persistente. | Depende de validação de cotas, transferência, disco/object storage e ciclo de vida de worker sem cobrança automática. |
| **Bloqueio atual** | **Nenhum.** As Fases 1 a 4 podem ser desenvolvidas e testadas integralmente em máquina local. | **Viabilidade pública pendente** de homologação prática em conta sem meio de pagamento (ver Seções 2–4). |

---

## 2. Matriz Comparativa de Hospedagem, Cotas e Risco de Cobrança (30/12/2026)

| Componente | Provedor / Plano | Fonte oficial | Escopo e limites publicados | Tráfego / Egress e Builds | Comportamento ao exceder e Risco de cobrança |
| --- | --- | --- | --- | --- | --- |
| **Frontend estático (React + TS)** | **Cloudflare Pages (Free)** | [Pages Limits](https://developers.cloudflare.com/pages/platform/limits/) | 20.000 arquivos/deploy; 25 MiB/arquivo; 1 build simultâneo. | Requisições e banda estáticas ilimitadas; 500 builds/mês. | *Fail-closed* (retorna erro). **Zero** sem cartão; não usar Workers pagos. |
| **Funções / API leve (alt. serverless)** | **Cloudflare Workers (Free)** | [Workers Limits](https://developers.cloudflare.com/workers/platform/limits/) | 100.000 req/dia (conta); 10 ms CPU/invocação; 128 MB RAM; 50 subreqs. | Incluído na franquia diária de reqs. | Erro/bloqueio ao exceder cota diária. **Zero** sem cartão; incompatível com Python/embeddings. |
| **Study API / Knowledge API (HTTP)** | **Render Free Web Service** | [Render Free](https://render.com/docs/free) | **750 h/mês por workspace**; spin-down após 15 min inativo (cold start de segundos a 1 min); sem disco persistente. | Transferência (banda) e minutos de build distintos das horas de instância. | Sem meio de pagamento: esgotar banda suspende serviços e esgotar build impede novos deploys. **Com cartão na conta, excedentes podem gerar cobrança** — exige auditoria prévia da conta. |
| **PostgreSQL + `pgvector`** | **Neon Free** | [Neon Pricing](https://neon.com/pricing) | Permanente, sem cartão; **1 GB DB/projeto** (até 100 projetos); **100 CU-h/mês** (até 2 CU / ~8 GB RAM ativo; scale-to-zero em 5 min); `pgvector` nativo. | **5 GB/mês de saída (egress)** por projeto (inclui downloads e backups). | Suspende compute ao atingir 100 CU-h ou 5 GB de egress. **Zero** sem cartão. |
| **PostgreSQL (alt.)** | **Supabase Free** | [Supabase Pricing](https://supabase.com/pricing) / [Billing FAQ](https://supabase.com/docs/guides/platform/billing-faq) | Sem cartão; **500 MB DB**; **500 MB RAM** (Nano); máx. 2 projetos ativos; pausa após 7 dias sem atividade. | Egress limitado pela cota do plano. | Política prevê aviso e possíveis restrições, **sem garantir bloqueio imediato no primeiro excesso**. **Pendente** confirmar bloqueio rígido. |
| **PostgreSQL (alt.)** | **Render Free PostgreSQL** | [Render Free](https://render.com/docs/free) | 1 GB; expira após **30 dias** (+ 14 dias de graça antes da exclusão permanente); sem backups automáticos. | Limitado pelo plano. | Exclusão permanente após expiração. **Inadequada** para piloto contínuo. |
| **Armazenamento de objetos (PDFs)** | **Neon Free (candidato não homologado)** | [Neon Pricing](https://neon.com/pricing) | **5 GB** de object storage (distintos do 1 GB de DB), sem cartão. | Compartilha avaliação dos **5 GB/mês de egress** do projeto. | **Candidato não homologado.** Pendente validar limite por objeto, acesso privado, expiração/revogação e restauração. |
| **Armazenamento de objetos (alt.)** | **Supabase Free (candidato não homologado)** | [Supabase Pricing](https://supabase.com/pricing) / [Storage](https://supabase.com/docs/guides/storage/buckets/fundamentals) | **1 GB** para arquivos (além dos 500 MB de DB), sem cartão. | Egress limitado pela cota do plano. | **Candidato não homologado.** Links assinados mantêm acesso até expirar (exige testar indisponibilidade imediata de `D-011`); sem garantia de bloqueio imediato no 1º excesso. |
| **RabbitMQ (`D-005`)** | **CloudAMQP (Little Lemur)** | [CloudAMQP FAQ](https://www.cloudamqp.com/docs/faq.html) | **1.000.000 msgs/mês** (publicar e consumir contam separados = máx. **500 mil pares simples** antes de eventos/reentregas); 20 conexões; 100 filas; 10.000 msgs em fila; TTL 28 dias fila ociosa; purge após 2 meses sem tráfego. | Transferência e tratamento exato de excedentes específicos do Little Lemur: **pendente de confirmação**. | Bloqueia publicação ao atingir cota de msgs. Confirmar regra de transferência/excedente antes de afirmar risco zero absoluto. |
| **CI** | **GitHub Actions (Free)** | [GitHub Billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions) | Repo público: runners padrão gratuitos (não inclui runners maiores). Repo privado: **US\$ 12/mês** (~2.000 min Linux padrão a US\$ 0,006/min). | Repo privado: **500 MB artefatos** e **10 GB cache** por repositório. | Sem método de pagamento, bloqueia jobs ao esgotar franquia. **Zero** sem cartão. |

*(Nota sobre **GitHub Student Developer Pack**: em análise; créditos temporários exigem plano de saída e bloqueio rígido de excedente antes de uso — `D-008`).*

### Controle operacional de cotas (antes da Fase 5)
- Para cada serviço acima, antes de publicar: registrar **consumo estimado**, **margem mínima (ex.: 30%)**, **alerta de uso** e **ação preventiva** (ex.: pausa de uploads ou modo somente leitura) ao atingir o limiar.
- Testes de esgotamento (`CT-14`) devem ser simulados com **limites locais reduzidos**, nunca provocando excedentes reais em contas externas.

---

## 3. Mapeamento da Demo Pública sem Upload (`Caminho A`) e Limitações

Para a demo pública sem upload (`D-007`), mantendo `Study` e `Knowledge` separados (`D-004`):

| Operação da Demo | Serviço / Processo | Onde roda (candidato) | Cota e restrição crítica |
| --- | --- | --- | --- |
| Interface web e coleção pública | React SPA | Cloudflare Pages (Free) | Estático; ilimitado dentro de 500 builds/mês. |
| Carga inicial da coleção pública de exemplo | Script/job administrativo na implantação | Local → `Knowledge DB` (Neon) + objetos públicos | Sem upload de usuário; dimensionar apenas os poucos arquivos públicos de fonte. |
| Busca lexical por trechos e abertura de fonte | `Knowledge API` (FastAPI) → `Knowledge DB` | Render Free + Neon Free | Sem embeddings locais na nuvem gratuita (`D-006`). |
| Autorização, tentativas, caderno de erros e revisão | `Study API` (Node/TS) → `Study DB` | Render Free + Neon Free | Cold start de 15 min no Render Free; `Knowledge -> Study` precisa tratar timeout/indisponibilidade fechando acesso com erro recuperável. |
| Expiração de sessões anônimas após 24h (`D-014`) | Limpeza periódica na `Study API` | Render Free (ou trigger agendado gratuito) | Como Render Free hiberna após 15 min, se não houver execução contínua garantida, registrar que a limpeza roda em janela ativa + rotina agendada antes do próximo acesso. |
| Mensageria (`D-005`) | RabbitMQ (`CloudAMQP`) + Worker | CloudAMQP + Render Free | **Gargalo:** 2 APIs ligadas 24h × 30d = **1.440 h** (> 750 h do workspace Render Free); a 12h/dia cada = **720 h**. Um 3º processo (worker contínuo) inviabiliza as 750 h/mês. Como a demo **não tem upload (`D-007`)**, não há ingestão contínua; se a demo dispensar fila ativa em runtime, essa variação de implantação deverá ser **submetida à aprovação de Gustavo antes da Fase 5**, preservando `D-005` no ambiente local. |

### Conclusão de viabilidade para a Fase 5
- **Não há garantia atual de hospedagem gratuita 24/7 para a stack completa** (APIs + worker contínuo + PDFs privados + embeddings locais) sem cartão e sem risco de spin-down/excedente.
- **Alternativas registradas para decisão humana antes da Fase 5 (`T-010`):**
  1. **Caminho A (Demo Pública Lexical Restrita):** publicar apenas a demo sem upload e com busca lexical dentro das cotas validadas, aceitando cold start e sem prometer disponibilidade contínua, deixando upload privado e busca vetorial fora da URL pública.
  2. **Caminho B (MVP Completo Local):** se a conta/provedores não comprovarem R$ 0 *fail-closed* para o conjunto na véspera da Fase 5, manter a aplicação completa executável localmente via Docker Compose (`D-005`).

---

## 4. Plano de Testes Revisado por Gates (`docs/TEST_PLAN.md`)

### 4.1 Gate Fase 1 — Fundação local
- **Projeto Compose descartável para smoke tests:** executar `docker compose -p gaplab-smoke down -v` seguido de `up -d --build` em projeto/volumes isolados com dados fictícios (nunca apagar volumes do ambiente de estudo).
- **Persistência em reinício normal:** testar `restart` / `down` + `up` **sem `-v`** e confirmar que dados de bancos e filas persistem.
- **Healthchecks e isolamento de bancos (`D-004`):** `Study API`, `Knowledge API` e `Knowledge worker` saudáveis; teste negativo confirmando que credencial de `Study` não acessa `Knowledge DB` e vice-versa; portas de DB, RabbitMQ e storage fechadas fora da rede local.
- **Autenticação simples (`D-010`) e CI:** rejeição `401`/`403` sem sessão; GitHub Actions rodando lint, tipos, testes unitários e validação de esquemas dentro da cota gratuita.

### 4.2 Gate Fases 2–4 — Núcleo + Busca Híbrida (`CT-01` a `CT-16`)
- **Materiais (`CT-01`..`CT-05`, `CT-08`, `CT-09`):**
  - `CT-02` (`D-013`): Markdown válido sem paginação; rejeição de PDF sem nenhuma página textual; PDF misto com aviso explícito de cobertura parcial.
  - `CT-03` (separado de `CT-04`): reenvio de importação idêntica pelo mesmo usuário no mesmo escopo não duplica material/versão e não revela se outro usuário possui o arquivo.
  - `CT-04`, `CT-05`: redelivery no RabbitMQ antes do `ack` sem duplicidade; retry limitado com backoff e DLQ para falha permanente.
  - `CT-08` (`D-010`): acesso cruzado, sessão demo e revogação/troca de coleção negados em endpoints, busca, storage, caches e metadados, inclusive com cache preenchido ou `Study` indisponível.
  - `CT-09` (`D-011`): exclusão multiversão bloqueando imediatamente todas as versões e reconciliando arquivos originais, projeções, trechos, embeddings, índices e caches mesmo após falha/reenvio e mensagem atrasada.
- **Estudo (`CT-10`..`CT-13`, `CT-16`):**
  - `CT-10` (`D-012`): sequência `1, 3, 7, 14, 30` dias (mantendo `30`), erro reiniciando, corte diário em `America/Sao_Paulo` com UTC testado às `23h59`.
  - `CT-11`: repetição da mesma tentativa gera **um único efeito no agendamento** e retorna o **resultado original**; payload divergente com mesma chave retorna conflito explícito (código HTTP exato a definir nos contratos da `T-005`).
  - `CT-12` (`D-011`, `RF-05`): versão antiga congelada na tentativa; referência `"indisponível"` sem dados derivados após exclusão da fonte; remoção manual pelo estudante cria nova versão sem o texto mantendo a anterior congelada.
  - `CT-13`, `CT-16`: estado `"não avaliado"` sem tentativas; fluxo E2E completo com navegação por teclado (`RNF-06`).
- **Busca e Cotas (`CT-06`, `CT-07`, `CT-14`):**
  - `CT-06`: busca lexical segue passando com modelo de embeddings indisponível.
  - `CT-07` (`RNF-08`): fixar **antes da medição** corpus permitido, consultas com fontes relevantes em pt-BR/en, máquina, versão/licença do modelo, referência lexical e critérios de ganho (`Recall@5`/`MRR@10`) e latência (`p50`/`p95`, RAM, CPU). Sem limiares aprovados, relatar resultados sem declarar viabilidade pública.
  - `CT-14`: limites de `REQUIREMENTS.md` (`5 MB`, `50` páginas, `10` materiais, `1` simultâneo) tratados como **candidatos** até benchmark/aprovação; simular concorrência pela última vaga e liberação da cota após falha.

### 4.3 Gate Fase 5 — Piloto Público R$ 0 (antes de abrir URL)
- Smoke tests em HTTPS com portas internas fechadas e verificação de conta sem cobrança automática.
- **Backup e restauração em ambiente isolado autorizado:** restaurar bancos e objetos consistentes (quando aplicável); **reconciliar exclusões e sessões expiradas antes de liberar acesso**, garantindo que referências, índices e mensagens antigas não recuperem conteúdo removido; registrar RTO, RPO, destino e custo da cópia.
- **`CT-15` (`D-007`, `D-014`):** duas sessões anônimas A e B isoladas (B não lê/altera A por ID), upload anônimo direto na API rejeitado, renovação do prazo por atividade antes de 24h e expiração de A após 24h sem afetar B.
- **Se houver objetos privados com links assinados:** testar indisponibilidade imediata de `D-011` mesmo com link assinado já emitido anteriormente.

---

## 5. Riscos e Itens Pendentes

- **Flakiness temporal/concorrência:** mitigar com abstração de relógio (`Clock`) e ganchos determinísticos em teste (`CT-04`, `CT-09`, `CT-10`, `CT-15`).
- **Pendente apenas antes do piloto público (Fase 5):** confirmação em conta real das políticas de cobrança/excedente (Render, Neon, CloudAMQP), homologação de object storage (se houver uploads privados públicos) e eventual aprovação de variação de fila na demo sem upload.
