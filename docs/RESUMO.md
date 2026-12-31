# GapLab — resumo da aplicação

> Nome provisório. **Fase 2 em andamento** (orçamento obrigatório de **R$ 0**).

## Para explicar em duas frases

O GapLab é uma aplicação de estudos onde você reúne seus PDFs e anotações em Markdown, pesquisa conceitos com indicação exata da página ou seção de origem e organiza seus materiais em coleções. Na próxima etapa, o sistema também permitirá responder exercícios, registrar erros em um caderno próprio e seguir uma fila automática de revisão espaçada.

## Como funciona na prática

1. **Conta privada ou demonstração:** você pode criar uma conta isolada ou usar o **Modo Demonstração** (sem cadastro, com coleção de exemplo e expiração automática após 24 horas de inatividade).
2. **Coleções e materiais:** em uma conta privada, você cria coleções, envia arquivos `.md` e `.pdf` textuais (até 5 MiB e 50 páginas) e acompanha o processamento assíncrono (`Na fila` → `Processando` → `Pronto`), com aviso explícito para PDFs mistos.
3. **Leitura e busca com fonte:** a busca lexical em português retorna trechos centralizados na ocorrência pesquisada, indicando a **página do PDF** ou a **seção do Markdown**, e abre o **leitor original** (PDF.js com camada de texto destacada, zoom e tela cheia, ou Markdown seguro com sanitização de links e imagens externas).
4. **Organização de materiais:** cada material conta com menu de ações (`⋮`) para abrir, baixar o original, renomear (preservando o nome original), mover entre coleções, duplicar com isolamento contra exclusão do original e excluir todas as versões.
5. **Próximos passos (Fases 3 a 5):** exercícios verificáveis, histórico de tentativas, caderno de erros com revisão espaçada (`1, 3, 7, 14, 30` dias), busca híbrida (embeddings locais no `pgvector` com fallback lexical) e publicação do piloto gratuito.

## Estado atual por etapas

| Fase | Escopo | Estado |
| --- | --- | --- |
| **Fase 0 — Descoberta** (`T-001`..`T-004`) | Produto, requisitos, domínio, arquitetura, decisões e análise de hospedagem gratuita | **Concluída** |
| **Fase 1 — Fundação** (`T-005`..`T-006`) | Contratos OpenAPI/RabbitMQ, ambiente Docker isolado (`Study`, `Knowledge`, `Postgres/pgvector`, `RabbitMQ`, `Nginx`, `Web`), autenticação e CI | **Concluída** |
| **Fase 2 — Materiais** (`T-007`, `T-007.1`, `T-007.2`) | Upload `.md`/`.pdf`, worker assíncrono, busca lexical, leitor PDF.js/Markdown (`T-007.1` concluída) e organização com menu `⋮` (`T-007.2` em revisão) | **Em revisão (`T-007.2`)** |
| **Fase 3 — Estudo** (`T-008`) | Exercícios, tentativas idempotentes, caderno de erros, fila de revisão espaçada e acompanhamento | **Planejada (`TODO`)** |
| **Fase 4 — Busca híbrida e robustez** (`T-009`) | Embeddings locais gratuitos, benchmark lexical vs. híbrida e testes de resiliência | **Planejada (`TODO`)** |
| **Fase 5 — Piloto público** (`T-010`) | Validação final de hospedagem R$ 0, URL pública e testes de backup/restauração | **Planejada (`TODO`)** |

## Glossário rápido

| Termo | Explicação simples |
| --- | --- |
| Microserviços | Partes do sistema com responsabilidades próprias e bancos isolados (`Study` e `Knowledge`). |
| Fila (RabbitMQ) | Guarda solicitações para que operações demoradas sejam processadas em segundo plano. |
| Worker | Processo que extrai texto de PDFs/Markdown, gera índices e reconcilia exclusões. |
| Busca lexical | Encontra palavras presentes nos materiais usando índice textual em português. |
| Busca semântica / híbrida | Combina palavras exatas e significado aproximado via *embeddings* locais (Fase 4). |
| Referência | Indicação da página do PDF ou seção do Markdown de onde um trecho foi extraído. |
| Revisão espaçada | Repetir a prática em intervalos (`1, 3, 7, 14, 30` dias) conforme os acertos (Fase 3). |
| Idempotência | Repetir a mesma solicitação sem gerar efeitos duplicados. |
| MVP | Menor versão que já resolve o problema principal com custo zero. |
