# T-003 — Revisão independente da consolidação

30/12/2026 · Codex · Fase 0 · [Entrega revisada](https://github.com/gjbaltieri/lab/commit/2c81ee9f765b92afb7e317da629c51a81937be46) · base `c54b0e6`

**Parecer — pedir ajustes ao Gemini antes da integração.** A escolha registrada de RabbitMQ (D-005) prevalece sobre a alternativa discutida na T-002. O parecer avalia a consistência dos registros de aprovação. A autorização de merge continua separada.

## Bloqueantes para o aceite documental

1. **Isolamento da demonstração.** RF-10 exige sessão isolada. Na comparação com a base, CT-15 deixou de exigir estados pessoais separados e CT-08 retirou o caso de sessão demo (`REQUIREMENTS.md:16`, `TEST_PLAN.md:16,23`). Uma demo que mistura resultados de A e B poderia cumprir os novos resultados esperados de expiração e upload. Restaurar a verificação de isolamento e a exigência anterior de resultados reais. Em duas sessões, responder em A e verificar que B não lê nem altera resultados de A, inclusive por ID. Tentar upload anônimo diretamente na API e confirmar rejeição. Após 24 horas de inatividade de A, confirmar remoção dos dados temporários e rejeição da sessão antiga sem afetar B ativa.
2. **Remoção manual em versões antigas.** D-011 e RF-09 distinguem dados derivados e texto inserido pelo estudante. RF-05 impede sobrescrever versões usadas e o domínio mantém o contexto da tentativa (`DOMAIN.md:20,38,42`). CT-12 permite edição ou remoção manual sem dizer o que aparece ao reabrir uma tentativa anterior. Criar nova versão pode deixar a cópia antiga visível. Definir com Gustavo o alcance da remoção manual. Testar uma questão com citação automática e texto digitado, uma tentativa e uma segunda versão. Após excluir a fonte, verificar indisponibilidade da referência e ausência de dados derivados em ambas. Após solicitar remoção manual, explicitar o conteúdo esperado em cada versão, preservando a identificação da tentativa e o resultado. Não presumir que excluir a fonte apaga automaticamente texto autoral.

## Ajustes importantes

| Evidência na entrega | Risco e correção recomendada |
| --- | --- |
| D-011, RF-09, `DOMAIN.md:42–43`, CT-09 | RF-09 inclui arquivos. CT-09 enumera derivados sem verificar originais e a nova redação perdeu a menção a projeções. Testar bloqueio imediato e reconciliação do armazenamento e das projeções de todas as versões após falha e reenvio. Na T-005, esclarecer o alcance de `DocumentDeleted.v1` (`ARCHITECTURE.md:66`). |
| D-010, RF-01, `DOMAIN.md:32–33`, CT-08 | Um proprietário único pode coexistir com leitores autorizados. A permissão de terceiros no escopo inicial ficou ambígua. Especificar o que é revogado e testar troca de coleção, versão e trecho, inclusive com cache e indisponibilidade de Study. |
| D-006, RF-08, `DOMAIN.md:28`, CT-06 | A ordem lexical, avaliação local e oferta pública condicionada está coerente. RF-08 perdeu a continuidade lexical em falha vetorial, ainda exigida por CT-06. Restaurar essa condição e distinguir avaliação na Fase 4 de disponibilização obrigatória se o benchmark falhar. |
| `TASKS.md:3,8–10`, `HANDOFF.md:139–145`, D-009 | O preâmbulo ainda afirma que nenhuma tarefa está em execução. T-003 consta como DONE, embora o próprio handoff registre revisão pendente. Distinguir decisões aprovadas de entrega aceita. Recomendo IN_REVIEW até confirmar correções e aceite, preservando o registro das decisões. |

## Coerências e sugestões de teste

- **D-004, D-005, D-008 e D-009.** A separação de dados, a fila local e a validação de custo antes da hospedagem são compatíveis. A escolha de stack não comprova viabilidade gratuita. T-004 permanece pendente. A arquitetura candidata e os documentos ainda rotulados como proposta devem indicar quais decisões já estão aprovadas.
- **D-007 e D-014.** RF-10, RF-11 e CT-15 separam demo e piloto e adotam 24 horas de inatividade. Especificar qual atividade renova o prazo e testar que atividade antes das 24 horas reinicia a contagem.
- **D-012, RF-07, domínio linha 41 e CT-10.** Sequência e fuso compatíveis. Acrescentar que um erro após atingir 30 dias agenda para o dia local seguinte, inclusive às 23h59 em São Paulo quando a data UTC já mudou.
- **D-013, RF-02 e CT-02.** Há acordo quanto a PDF misto e sem texto. Restringir a regra de páginas ao PDF, pois RF-02 também aceita Markdown. Conferir Markdown válido sem paginação e PDF com texto apenas na capa.

## Verificação e integração

Comparei os sete arquivos de `c54b0e6..2c81ee9` com `git diff` e conferi as referências com `git grep -n`. A verificação `git diff --check` passou. Não houve testes de produto nem validação de hospedagem.

A simulação de leitura com `git merge-base` e `git merge-tree` apontou conflitos em `docs/HANDOFF.md` entre T-003 e as entregas de T-001 e T-002. O mesmo ocorre entre o parecer da T-001 e a resposta do Gemini. A T-002 (`d6f41c1`) já contém a T-001 corrigida (`6e731d0`). A reconferência do Codex (`7dd6666`) está em histórico separado.

Na integração autorizada, preservar o relatório corrigido do Gemini e ordenar os registros de entrega, parecer, resposta e reconferência da T-001, seguidos da T-002 e da T-003 com respectivas revisões. Não escolher uma versão inteira do handoff descartando a outra. Cabe ao Gemini publicar os ajustes e ao Codex conferir o novo diff. Nenhum merge realizado.
