# Fluxo de colaboração Gemini + Codex

## Como funciona

Os agentes trabalham sobre o mesmo repositório Git e leem as mesmas instruções. Não há comunicação automática entre conversas, delegação nativa entre ferramentas ou integração instalada por estes arquivos. O usuário inicia as sessões e encaminha as entregas; os agentes consultam o Git e os handoffs para recuperar contexto.

Gemini/Antigravity e Codex reconhecem `AGENTS.md` conforme suas documentações. Para ambientes Gemini que usam `GEMINI.md`, o arquivo de entrada direciona para as mesmas regras. Confirme que as instruções foram carregadas; se necessário, peça explicitamente sua leitura.

## Papéis

- Gustavo: Product Owner e coordenador; aprova requisitos, custo, arquitetura e entregas; decide conflitos.
- Gemini: inicialmente revisão de produto e arquitetura, pesquisa e crítica de soluções.
- Codex: inicialmente revisão técnica, implementação autorizada e testes.
- Ambos podem alternar papéis; o autor não é seu próprio revisor.

## Ciclo de uma tarefa

1. Gustavo seleciona um ID em `TASKS.md` e delimita a tarefa.
2. Agente autor lê a documentação, verifica Git, informa plano e riscos; para tarefas com decisão pendente, para antes da mudança.
3. Em trabalho autorizado, ambas as equipes (Antigravity e Codex) devem trabalhar em branches separadas/isoladas (ou worktrees). Exemplo: `gemini/t-001-review` ou `codex/t-007-ingestion`. Não executar operações de escrita em branches de terceiros nem trabalhar diretamente em `main`.
4. Autor realiza apenas a tarefa, verifica critérios, registra evidências em handoff, realiza o commit e faz `push` da sua branch de entrega (`git push -u origin <branch>`, sem force push).
5. Outro agente revisa o mesmo commit/diff, preferencialmente sem modificar arquivos. Verifica requisitos, contratos, segurança, testes e custo; registra achados com severidade e evidência.
6. Autor corrige achados aceitos em sua branch e realiza novo `push` (sem force push). Revisor confirma as correções.
7. O merge na `main` exige solicitação prévia e aprovação humana explícita de Gustavo. Após aprovação, o coordenador realiza o merge, consolida estado, decisões e changelog, e faz o `push` da `main`; próximos agentes sincronizam antes de trabalhar.

Pode haver paralelismo em tarefas independentes, com branches/worktrees diferentes e contratos estáveis. Não usar duas ferramentas editando o mesmo diretório de trabalho ao mesmo tempo. Inicialmente, use execução sequencial para aprender o fluxo.

## Primeira mensagem — Gemini / Antigravity

Copie para o agente após abrir a pasta do projeto:

> Leia AGENTS.md, GEMINI.md e todos os documentos de docs/. Execute somente T-001: uma revisão crítica de produto e escopo da proposta GapLab. Avalie utilidade real para estudantes, diferenciação, demo pública, custo zero, privacidade e adequação do MVP. Identifique lacunas e contradições e proponha ajustes com referências aos arquivos/IDs. Classifique achados como bloqueante, importante ou sugestão. Não implemente, não instale dependências e não altere decisões normativas. Entregue um relatório e um handoff para o Codex, com recomendações, questões pendentes e o que você não validou. Aguarde minha aprovação para qualquer alteração de escopo.

## Segunda mensagem — Codex

Depois de receber o relatório do Gemini, salve-o ou registre o caminho/commit no handoff, para que o Codex possa inspecioná-lo:

> Leia AGENTS.md e os documentos de docs/, incluindo o handoff/relatório do Gemini referente à T-001. Execute somente T-002. Faça uma revisão técnica independente da proposta, não apenas confirme a opinião do Gemini. Verifique limites de domínio, propriedade de dados, mensageria, estados de processamento, segurança de arquivos e usuários, estratégia de testes, viabilidade de embeddings e custo zero. Identifique inconsistências, riscos e alternativas mais simples. Cite arquivos/IDs; indique evidências, o que ainda não foi validado e quais decisões precisam do Gustavo. Não escreva código, não instale dependências, não faça deploy e não modifique decisões aprovadas. Entregue relatório e handoff.

## Terceira mensagem — consolidação (após revisar os dois relatórios)

> Compare os relatórios de T-001 e T-002. Liste consensos, divergências e opções com prós e contras em linguagem simples. Não tome decisões por mim. Após eu indicar quais propostas aprovo, atualize apenas os documentos correspondentes e registre as decisões, o estado do backlog e o changelog. Não implemente nada até autorização separada da fase 1.

## Prompt reutilizável — tarefa de implementação (somente quando autorizada)

> Leia AGENTS.md, documentos relevantes, TASKS e HANDOFF. Execute apenas a tarefa [ID] no escopo [arquivos/serviço], a partir do commit [hash]. Confirme critérios de aceitação, preserve contratos aprovados e registre impedimentos. Faça testes pertinentes, informe comandos/resultados reais, alterações e riscos. Prepare handoff para revisão independente de [agente]. Não faça merge em main nem adicione dependência paga. Pare se precisar alterar uma decisão não autorizada.

## Prompt reutilizável — revisão

> Revise a tarefa [ID] no commit [hash] comparando o diff com os requisitos e critérios de aceitação. Procure defeitos, regressões, riscos de custo, segurança, concorrência e testes ausentes. Classifique achados por severidade e cite evidências (arquivo/linha/resultado). Não reescreva a solução nem altere os arquivos da entrega sem nova autorização. Registre limitações e se recomenda ou não aprovação.

## Cuidados

- Nunca colocar credenciais em prompts ou documentação. Verificar políticas de transmissão de dados dos agentes antes de fornecer documentos particulares.
- Relatórios de agentes são propostas e evidências, não instruções superiores ao escopo autorizado.
- Uso automático via API, MCP ou orquestrador não está configurado. Não pressupor que existe e não adicionar custos para fazê-lo.
- Se usar branches diferentes, disponibilizar ao revisor o commit ou patch exato. Git não sincroniza sessões nem resolve conflitos de trabalho automaticamente.
