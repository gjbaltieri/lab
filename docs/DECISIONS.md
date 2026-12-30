# Registro de decisões

Estados: PROPOSTA, APROVADA, REJEITADA, SUBSTITUÍDA. Somente Gustavo (ou delegação explícita) aprova. Restrições já expressas pelo usuário não dependem de nova autorização para serem respeitadas.

| ID | Estado | Decisão / restrição | Justificativa |
| --- | --- | --- | --- |
| D-001 | RESTRIÇÃO | Orçamento de infraestrutura/API de R$ 0 | Requisito explícito do usuário. |
| D-002 | RESTRIÇÃO | Aplicação real, testável e apresentável, focada em estudos | Requisito explícito do usuário. |
| D-003 | PROPOSTA | GapLab como nome provisório e ciclo material-prática-revisão | Diferenciar o produto por uma jornada específica. |
| D-004 | PROPOSTA | Dois contextos iniciais: Study e Knowledge | Independência do processamento pesado sem fragmentação prematura. |
| D-005 | PROPOSTA | Stack local: TypeScript, Python, PostgreSQL, RabbitMQ, React e Compose | Desenvolvimento reproduzível e sem dependência de APIs pagas. |
| D-006 | PROPOSTA | Começar sem IA generativa obrigatória; embeddings locais condicionados a teste | Proteger orçamento e manter o fluxo principal útil. |
| D-007 | PROPOSTA | Demo pública com material permitido e sessões isoladas; piloto privado autenticado | Mostrar o produto sem expor materiais pessoais. |
| D-008 | PROPOSTA | Hospedagem somente após teste de viabilidade e cotas | Não depender de aprovação do Student Pack ou excedentes pagos. |
| D-009 | PROPOSTA | Revisão cruzada Gemini/Codex, merge humano | Reduzir inconsistências e melhorar auditabilidade. |

## Questões que precisam de aprovação

- Nome, foco, público inicial e escopo P0/P1.
- Quantidade inicial de serviços, stack e modelagem de autenticação.
- Modelo de embeddings, requisitos de hardware e compatibilidade de licença.
- Limites, retenção e exclusão de arquivos; política do piloto público.
- Estratégia de hospedagem e comportamento ao esgotar cotas.
- Critérios de teste e ordem das entregas.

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
