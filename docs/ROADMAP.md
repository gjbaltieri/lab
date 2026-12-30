# Roadmap — fases com critérios de saída

Não há prazos prometidos. Cada fase exige aprovação antes do avanço. Custos permanecem R$ 0.

| Fase | Entrega | Critério de saída |
| --- | --- | --- |
| 0 — Descoberta | Documentos, revisão cruzada, escopo, decisões e teste planejado de hospedagem | Gustavo entende e aprova proposta e limites. Nenhum código nesta fase. |
| 1 — Fundação | Repositório de código, ambiente local, contratos, autenticação de desenvolvimento, serviços e CI inicial | Ambiente sobe de forma reproduzível; isolamento de bancos e healthchecks testados. |
| 2 — Materiais | Upload, extração, filas, busca lexical e referências | PDF/Markdown autorizado funciona ponta a ponta; falhas e duplicatas verificadas. |
| 3 — Estudo | Exercícios, tentativas, erros, revisão e progresso | Ciclo completo de estudo funciona e é testável no navegador. |
| 4 — Busca híbrida e robustez | Embeddings, benchmark, recuperação, testes e logs | Busca híbrida avaliada; fallback lexical; evidência dos testes. |
| 5 — Piloto público | Hospedagem gratuita validada, demo, limites, privacidade, feedback | URL pública, smoke tests, cotas controladas, política de exclusão e recuperação testada. |
| 6 — Evolução | Correções de uso e recursos P2 aprovados | Decidir com base em feedback e capacidade gratuita. |

## Ordem recomendada

Construir primeiro uma jornada útil sem IA. Adicionar busca vetorial quando o pipeline textual estiver validado. Mapa automático de conceitos, geração de perguntas e integrações ficam para depois, se fizerem sentido para usuários.

## Gate de hospedagem

Antes de prometer a fase 5, comprovar que o provedor gratuito permite os componentes, limites e política de cobrança desejados. Créditos temporários precisam de plano de saída. Se não houver hospedagem suficiente, manter MVP local e propor alternativa reduzida explícita; não habilitar cobrança.
