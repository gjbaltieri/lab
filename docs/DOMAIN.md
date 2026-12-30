# Domínio — conceitos e invariantes

## Contextos candidatos

**Estudo (Study):** usuários/identidades, coleções, conceitos editáveis, exercícios, tentativas, progresso e revisão.

**Conhecimento (Knowledge):** materiais, versões, arquivos, extração, índices, pesquisa e citações. Pode ter uma API e um processo worker implantável separadamente, com a mesma propriedade de domínio.

## Vocabulário

| Conceito | Significado |
| --- | --- |
| Coleção | Agrupamento de materiais e exercícios de um usuário ou coleção pública autorizada. |
| Material | Documento importado, com proprietário e coleção; possui identificador permanente. |
| Versão de material | Conteúdo identificado por hash, metadados e estado de processamento. |
| Trecho (chunk) | Parte indexável do texto, vinculada à versão e à localização de origem. |
| Referência | Identificador da versão e trecho, página ou seção, necessário para localizar a fonte. |
| Conceito | Assunto identificado pelo usuário ou sugerido, editável e associado a referências. |
| Exercício | Questão, alternativas/resposta, explicação e fontes opcionais; possui versão. |
| Tentativa | Resposta a uma versão do exercício, resultado e instante; registro imutável. |
| Item de revisão | Estado derivado das tentativas, com próxima data e contagem de erros. |
| Sessão | Agrupamento de tentativas pertencentes a uma identidade, inclusive sessão de demonstração isolada. |

## Estados

Material/versão: `PENDING` → `PROCESSING` → `READY`; falhas temporárias voltam a `PENDING`; falhas definitivas terminam em `FAILED`. `DELETING` → `DELETED` é fluxo de exclusão independente, que impede novos acessos/processamentos assim que autorizado.

`READY` exige texto e índice lexical utilizáveis. A disponibilidade de embeddings é um estado separado (`NOT_REQUESTED`, `PENDING`, `READY`, `FAILED`); material pode ser pesquisado lexicalmente enquanto a etapa vetorial não está disponível.

## Regras de negócio

- No escopo inicial (`D-010`), coleções/materiais privados pertencem a um proprietário único (sem compartilhamento privado entre usuários), além da coleção pública autorizada.
- IDs e escopo de identidade são validados no backend; não confiar em IDs enviados pelo navegador. Na autorização, `Study` valida permissão da coleção sem consultar `Knowledge` de volta, e `Knowledge` valida o vínculo coleção → material → versão → trecho (`D-010`).
- Deduplicar por proprietário, coleção e hash da versão; não revelar se outro usuário possui o mesmo arquivo.
- Um trecho nunca é apresentado como referência a uma versão diferente daquela que originou o conteúdo.
- Para PDF, arquivos mistos são aceitos com aviso explícito de cobertura parcial e arquivos sem nenhuma página com texto extraível são rejeitados; Markdown válido sem paginação continua aceito (`D-013`).
- Tentativas usam uma chave de idempotência vinculada à identidade e ao exercício/sessão; a mesma chave com outro conteúdo deve ser rejeitada.
- Alterar um exercício cria nova versão; tentativas antigas mantêm o contexto da correção.
- Progresso é derivado das tentativas observadas. Mostrar tamanho da amostra; sem tentativas, mostrar "não avaliado".
- Não diagnosticar conhecimento ou capacidade cognitiva; relações de conceitos sugeridas são hipóteses.
- Erros e acertos não apagam histórico. Regra de revisão aprovada (`D-012`): erro agenda para o dia seguinte; acertos consecutivos agendam `1, 3, 7, 14` e `30` dias (mantendo `30` dias nos acertos seguintes); erro reinicia a sequência. Timestamps armazenados em UTC; corte diário em `America/Sao_Paulo`.
- Ao excluir um material (`D-011`), marcar imediatamente como indisponível na origem (todas as versões) e excluir arquivos originais, projeções e dados derivados automaticamente (trechos extraídos, embeddings, índices e caches) com reconciliação verificável. Preservar os exercícios e o histórico de aprendizagem, mantendo as referências como indisponíveis e permitindo a remoção manual de textos inseridos pelo estudante (alcance em versões antigas a confirmar com Gustavo antes de aceitar materiais privados).
- Mensagens atrasadas não podem recriar material apagado; usar versão/estado terminal e reconciliar projeções.
- Sessões anônimas da demo pública expiram após 24 horas de inatividade (qualquer interação válida da sessão na API reinicia o prazo), com remoção dos dados temporários associados (`D-014`).

## Questões em aberto

Alcance da remoção manual de texto inserido pelo estudante em versões antigas de exercícios (`D-011` vs. `RF-05`), tratamento de conta apagada e forma de vincular conceitos sugeridos a questões (P2). As demais regras principais foram aprovadas na `T-003` (`D-010` a `D-014`).
