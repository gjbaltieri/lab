# GapLab

> Fase 2 em revisão. Execução local com Docker Compose. Sem hospedagem pública.

GapLab é uma aplicação de estudos que reúne materiais, ajuda a encontrar conceitos e transforma os erros em uma rotina de revisão. O objetivo é oferecer um produto real, utilizável por estudantes, com uma demonstração pública e orçamento de infraestrutura de R$ 0.

## Comece aqui

1. Leia `docs/RESUMO.md` para entender a aplicação sem precisar conhecer programação.
2. Leia `docs/PROJECT.md` e `docs/REQUIREMENTS.md` para revisar a proposta.
3. Os agentes devem seguir `AGENTS.md`; `GEMINI.md` aponta para a mesma fonte de instruções.
4. Use `docs/WORKFLOW.md` para iniciar Gemini/Antigravity e Codex.
5. Consulte `docs/TASKS.md` para escolher uma única tarefa autorizada.
6. Registre decisões em `docs/DECISIONS.md`, entregas e revisões em `docs/HANDOFF.md`.

## Documentação

| Arquivo | Finalidade |
| --- | --- |
| `AGENTS.md` | Regras comuns e permanentes para agentes |
| `GEMINI.md` | Instruções de entrada do Gemini |
| `docs/PROJECT.md` | Problema, público, proposta e limites |
| `docs/REQUIREMENTS.md` | Requisitos e critérios de aceitação |
| `docs/DOMAIN.md` | Conceitos, estados e regras de negócio |
| `docs/ARCHITECTURE.md` | Arquitetura candidata e contratos conceituais |
| `docs/DECISIONS.md` | Registro de decisões e questões abertas |
| `docs/ROADMAP.md` | Fases, dependências e entregas |
| `docs/TASKS.md` | Backlog, responsáveis e estado das tarefas |
| `docs/WORKFLOW.md` | Coordenação, branches e prompts iniciais |
| `docs/HANDOFF.md` | Comunicação entre agentes e evidências |
| `docs/TEST_PLAN.md` | Estratégia de validação e demonstração |
| `docs/CHANGELOG.md` | Evolução do projeto |
| `docs/RESUMO.md` | Resumo para estudo e apresentação |

## Estado atual

Para experimentar em um projeto local separado, execute na raiz com a porta 8080 livre.

```sh
docker compose -p gaplab-lab -f infra/local/docker-compose.yml up -d --build --wait
```

Abra [localhost:8080](http://localhost:8080). Em **Iniciar demonstração**, procure “revisão” e abra a fonte. Para enviar um arquivo de teste, crie uma conta local e uma coleção privada. Envie Markdown ou PDF textual e aguarde o estado **Pronto**. A pesquisa usa a versão atual. Excluir um material remove todas as versões.

Para parar e preservar os volumes, use `docker compose -p gaplab-lab -f infra/local/docker-compose.yml down`. Credenciais padrão são exclusivas do ambiente local. Consulte [execução e evidências da T-007](docs/T-007.md) antes de rodar os testes de falha.

## Referências do fluxo de agentes

- Codex: https://developers.openai.com/cookbook/examples/codex/prompting/readme
- Antigravity: https://antigravity.google/docs/rules/
