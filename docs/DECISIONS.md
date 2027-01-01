# Registro de decisões

Estados: PROPOSTA, APROVADA, REJEITADA, SUBSTITUÍDA. Somente Gustavo (ou delegação explícita) aprova. Restrições já expressas pelo usuário não dependem de nova autorização para serem respeitadas.

| ID | Estado | Decisão / restrição | Justificativa / Aprovação |
| --- | --- | --- | --- |
| D-001 | RESTRIÇÃO | Orçamento de infraestrutura/API de R$ 0 | Requisito explícito do usuário. |
| D-002 | RESTRIÇÃO | Aplicação real, testável e apresentável, focada em estudos | Requisito explícito do usuário. |
| D-003 | PROPOSTA | GapLab como nome provisório e ciclo material-prática-revisão | Diferenciar o produto por uma jornada específica. |
| D-004 | APROVADA | Dois contextos iniciais: Study e Knowledge (sem consultas cruzadas a tabelas privadas) | Independência do processamento pesado sem fragmentação prematura. Aprovada por Gustavo em 30/12/2026 (`T-003`). |
| D-005 | APROVADA | Stack local: TypeScript, Python, PostgreSQL, RabbitMQ, React e Compose | Demonstra mensageria, DLQ e contratos desde a Fase 1 com custo R$ 0. Aprovada (Opção A) por Gustavo em 30/12/2026 (`T-003`). |
| D-006 | APROVADA | Começar sem IA generativa obrigatória; busca lexical PostgreSQL obrigatória na primeira entrega e embeddings locais avaliados na Fase 4 | Proteger orçamento, validar utilidade com busca lexical e condicionar oferta pública vetorial a benchmark e cotas R$ 0 (`T-004`). Aprovada por Gustavo em 30/12/2026 (`T-003`). |
| D-007 | APROVADA | Demo pública restrita a coleções de exemplo sem upload; upload privado exclusivo para usuário autenticado dentro das cotas | Protege o orçamento R$ 0 contra abuso de armazenamento/CPU e evita vazamento entre sessões anônimas. Aprovada (Opção A) por Gustavo em 30/12/2026 (`T-003`). |
| D-008 | APROVADA | Hospedagem somente após teste de viabilidade e cotas R$ 0 (`T-004`) | Não depender de aprovação do Student Pack ou excedentes pagos. Aprovada por Gustavo em 30/12/2026 (`T-003`). |
| D-009 | APROVADA | Revisão cruzada Gemini/Codex em branches separadas, merge humano | Reduzir inconsistências e melhorar auditabilidade (`docs/WORKFLOW.md`). |
| D-010 | APROVADA | Identidade e autorização inicial: autenticação simples padrão na Fase 1, proprietário único por material/coleção privada e coleção pública autorizada | `Study` valida permissão (sem consultar `Knowledge` de volta) e `Knowledge` valida vínculo coleção → material → versão → trecho. Aprovada (Opção A) por Gustavo em 30/12/2026 (`T-003`). |
| D-011 | APROVADA | Exclusão multiversão de material privado e dados derivados (com compartilhamento imutável por conta) | Marcar material imediatamente indisponível na origem (todas as versões) e excluir arquivos originais, projeções e dados derivados automaticamente (trechos extraídos, embeddings, índices e caches) com reconciliação verificável. Quando houver duplicação dentro da mesma conta, bytes, trechos e índice imutáveis são compartilhados por identidade de conteúdo e só são expurgados após a remoção do último vínculo ativo sob trava transacional. Preservar exercícios e histórico com referência `"indisponível"`; a remoção manual de textos inseridos pelo estudante cria uma nova versão sem o texto, mantendo versões antigas congeladas para auditoria histórica das tentativas (`RF-05`). Aprovada por Gustavo em 30/12/2026 (`T-003`) e detalhada na `T-007.2` (01/01/2027). |
| D-012 | APROVADA | Regra de revisão espaçada até 30 dias e fuso `America/Sao_Paulo` em UTC | Sequência: erro agenda para o dia seguinte; acertos consecutivos agendam `1, 3, 7, 14` e `30` dias (mantendo `30` dias nos acertos seguintes); erro reinicia sequência. Timestamps armazenados em UTC; corte diário em `America/Sao_Paulo`. Aprovada por Gustavo em 30/12/2026 (`T-003`). |
| D-013 | APROVADA | Critério de extração para PDFs mistos e sem texto | Aceitar PDFs mistos com aviso explícito de cobertura parcial; rejeitar arquivos sem nenhuma página com texto extraível. Aprovada por Gustavo em 30/12/2026 (`T-003`). |
| D-014 | APROVADA | Retenção de sessões anônimas na demo pública | Expirar sessões anônimas após 24 horas de inatividade, removendo os dados temporários associados. Aprovada por Gustavo em 30/12/2026 (`T-003`). |

## Questões ainda pendentes (para fases seguintes)

- Nome definitivo do produto (`D-003`).
- Escolha específica da biblioteca de autenticação simples e do modelo local de embeddings (Fase 1 / Fase 4).
- Viabilidade de hospedagem gratuita e cotas exatas dos provedores (`T-004`).

## Modelo para novas decisões

- ID e título:
- Data, agente proponente e tarefa:
- Estado:
- Contexto e problema:
- Alternativas consideradas:
- Decisão proposta:
- Evidências e consequências (incluindo custo, segurança e manutenção):
- Como validar ou reverter:
- Revisão independente:
- Aprovação humana (nome/data):
