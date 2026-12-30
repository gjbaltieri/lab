# Instruções compartilhadas — GapLab

## Objetivo e autoridade

Entregar uma aplicação de estudos real, testável e apresentável, com orçamento obrigatório de R$ 0 para serviços e infraestrutura. Gustavo é o responsável pelo produto e aprova decisões de escopo, arquitetura e publicação. Gemini/Antigravity e Codex são colaboradores; nenhum deles tem autoridade para aprovar suas próprias propostas em nome do usuário.

**Estado inicial: planejamento.** Nenhum código, dependência, infraestrutura ou implantação deve ser criado antes da aprovação explícita da fase de implementação. Revisar documentação não implica permissão para implementar.

## Antes de trabalhar

- Leia `README.md`, `docs/PROJECT.md`, `docs/REQUIREMENTS.md`, `docs/DOMAIN.md` e `docs/ARCHITECTURE.md` conforme a tarefa.
- Leia `docs/DECISIONS.md`, `docs/TASKS.md` e o último registro relevante de `docs/HANDOFF.md`.
- Verifique a branch, o estado do Git e o escopo da tarefa. Não sobrescreva alterações locais de terceiros.
- Informe o agente, ID da tarefa, objetivo, arquivos esperados e critérios de aceitação. Não avance em uma tarefa reservada por outro agente.
- Uma proposta documental não equivale a uma decisão aprovada. Se houver conflito de requisitos, registre-o e solicite decisão humana antes de implementar a parte afetada.

## Regras de engenharia

- Priorize utilidade, confiabilidade, simplicidade e demonstração pública. Não introduza tecnologias por currículo.
- Preserve a propriedade de dados por serviço. Não consulte diretamente as tabelas privadas de outro serviço.
- Para integrações, defina contratos versionados e testes antes de mudanças incompatíveis.
- Operações assíncronas devem tratar duplicidade, falhas e recuperação. Não prometa entrega exatamente uma vez.
- O produto essencial deve funcionar sem LLM pago ou IA generativa obrigatória.
- Não usar APIs cobradas, habilitar planos pagos, adicionar método de pagamento, abrir contas ou realizar deploy sem autorização humana. Validar licenças e cotas antes de depender de modelos ou plataformas.
- Nunca inserir segredos, dados pessoais, PDFs privados ou credenciais em commits, logs, prompts externos ou dados de demonstração. Materiais privados não entram em coleções públicas.
- Não executar comandos destrutivos, reset forçado, push forçado, mudanças em produção ou alterações fora do escopo sem aprovação específica.
- A interface e a documentação voltadas ao usuário devem ser em português do Brasil; identificadores técnicos podem ser em inglês.
- Durante implementação autorizada, adicione testes para comportamento normal, falhas e autorização. Não invente resultados; registre os comandos realmente executados e os testes não realizados.

## Trabalho em equipe

- Um agente implementa uma tarefa; o outro revisa a entrega de forma independente. Os papéis podem alternar.
- Use branch ou worktree separado por tarefa. Um único responsável atualiza os registros centrais de estado de cada vez; não faça merge em `main` por conta própria.
- Registre a entrega em `docs/HANDOFF.md` (ou em arquivo de handoff na branch, para posterior consolidação) e o resultado de revisão. Não aceite alegações sem evidência.
- Mudanças relevantes de requisitos, arquitetura, escopo, custo ou privacidade precisam de uma decisão registrada e aprovada antes da execução.
- Ao concluir, informe: o que mudou, quais arquivos, como verificar, riscos, testes reais e próximos passos. Explique decisões importantes de modo compreensível para Gustavo.
- Atualize o changelog somente com mudanças realizadas. Um item está concluído apenas após revisão e aceite humano ou delegação explícita.

Procedimento detalhado: `docs/WORKFLOW.md`. Critérios de validação: `docs/TEST_PLAN.md`.
