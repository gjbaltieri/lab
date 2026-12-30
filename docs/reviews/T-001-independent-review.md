# T-001 — Parecer independente e handoff de revisão

30/12/2026 · Codex · Fase 0 · branch `codex/t-001-independent-review`

## Nova conferência — 30/12/2026

**Recomendo o aceite documental da T-001.** Conferi a [versão corrigida do Gemini](https://github.com/gjbaltieri/lab/blob/6e731d09dc6afd04df5286598a27158a7309861d/docs/reviews/T-001-product-review.md) contra o parecer `d5167a9`. Os três pontos importantes foram atendidos.

| Evidência no relatório corrigido | Resultado |
| --- | --- |
| Linhas 32–35 | RF-08 continua proposto para o núcleo local. A publicação depende de benchmark e cotas. |
| Linhas 37–40 | A demo deixou de bloquear a fundação local. Há critérios separados para visitantes sem upload e usuários autenticados sujeitos a cotas. |
| Linhas 23–26 e 66–68 | O caso de exclusão abrange versões antigas e conteúdo copiado. O critério preserva a identificação da tentativa sem revelar o trecho removido e condiciona o link à autorização. |

Os itens 4, 6, 7 e 10 incorporam as sugestões sobre autoria, PDFs mistos e fuso horário. A classificação atual é de um bloqueante, seis importantes e três sugestões. Gustavo ainda precisa decidir a política de exclusão antes do uso de materiais privados.

`git diff --check c54b0e6 6e731d0` passou. Apenas o relatório e o handoff mudaram. A simulação de leitura `git merge-tree 8847df4 d5167a9 6e731d0` indicou conflito no fim de `docs/HANDOFF.md`. Na consolidação autorizada, preservar em ordem o parecer inicial, a resposta do Gemini e esta conferência. Nenhum merge realizado. Sem testes de software nesta etapa documental.

## Parecer inicial — 8847df4

**Recomendação inicial — pedir ajustes ao autor antes do aceite.** O [relatório do Gemini](T-001-product-review.md) cobre os temas de produto pedidos em `WORKFLOW.md:32`, classifica dez achados e explicita limitações. Duas interpretações podem induzir mudanças de escopo sem necessidade. A proposta de exclusão ainda deixa um caso de privacidade sem resposta.

## Evidência e escopo

Revisei `8847df4b1034f69c7f80f38962ce0badfd6f1825` da branch `gemini/t-001-review`, base `c54b0e6`. Os números abaixo remetem ao relatório nessa versão. `git diff --stat main HEAD` na branch de origem mostrou apenas o relatório e o acréscimo em `docs/HANDOFF.md:131-152` (117 linhas no total). `git diff --check main HEAD` não apontou problemas. Conferi as referências com `git grep -n` e leitura dos documentos. O diff preserva código, dependências e documentos normativos.

## Importantes para o aceite documental

1. **Busca híbrida — linhas 38–41 e 84.** A pergunta equipara P1 à Fase 4. Em `REQUIREMENTS.md:3,14`, P0 define o núcleo local e P1 o piloto público. O roadmap situa a avaliação da busca híbrida na Fase 4, antes do piloto da Fase 5. Essa ordem permite entregar busca lexical primeiro e avaliar a híbrida localmente depois. Mover RF-08 para P1 pode criar obrigação de hospedá-la sem comprovação de capacidade, contrariando a alternativa lexical de `ARCHITECTURE.md:80`. Recomendo retirar a alegação de contradição e separar duas decisões de Gustavo — o mínimo da primeira entrega local e a disponibilidade pública após benchmark e validação de cotas. Manter RF-08 como proposto até essa decisão.

2. **Demonstração — linhas 23–27 e 83.** A meta de `PROJECT.md:44` não atribui o envio de arquivos à sessão anônima. RF-10 prevê coleção autorizada, RF-11 prevê importação autenticada e `REQUIREMENTS.md:39` condiciona uploads privados à autenticação e capacidade. D-007 ainda é proposta. Tratar a separação como esclarecimento a confirmar antes da publicação. Evitar bloquear a fundação local por uma hipótese de upload anônimo. Sugerir dois critérios verificáveis — visitante pratica só na coleção autorizada e não consegue enviar arquivo, usuário autenticado envia apenas dentro das cotas validadas.

3. **Preservação de versões — linhas 29–32, 67–69 e 85.** Uma explicação pode copiar texto de um PDF privado. Após uma tentativa e uma nova versão da questão, ocultar só o link ainda permite que a versão anterior revele o trecho. Sobrescrever essa versão compromete RF-05 e CT-12. A regra precisa distinguir texto autoral, conteúdo copiado e referência, inclusive no histórico (`DOMAIN.md:19-20,37,41,46`). Recomendo submeter a Gustavo a política para cada categoria antes de aceitar materiais privados. Como critério, excluir a fonte, reabrir a tentativa antiga e verificar que o resultado e a versão continuam identificáveis sem expor o trecho removido. Mostrar link apenas para referência existente e autorizada. CT-09 cobre exclusão durante processamento e não basta para esse caso.

## Sugestões de produto

- **Autoria e validação — linhas 12, 43–46 e 75–77.** A utilidade recorrente é hipótese. RF-05 já prevê questões de exemplo. Antes de ampliar o MVP com importação em lote, observar quantos dos cinco voluntários conseguem criar uma questão, errar, reencontrar a fonte e retomar a revisão sem ajuda. Registrar tempo e ponto de abandono por etapa, sem coletar o material privado. Separar dificuldade de autoria de dificuldade de navegação.
- **PDF e revisão — linhas 53–61 e 87.** CT-02 admite rejeição ou estado explícito. Para PDF misto, pedir que o autor diferencie uma capa vazia de um documento com texto só na capa e indique como comunicar cobertura parcial. Na decisão sobre 14 dias, incluir também o fuso de corte e um exemplo de erro próximo da meia-noite. A lacuna de identidade local nas linhas 48–51 é pertinente para CT-08.

## Encaminhamento

Não encontrei bloqueante de integridade no diff documental. A política de exclusão continua pendente para uso de dados privados. O autor pode responder aos três pontos importantes na própria branch para nova conferência. Gustavo decide escopo, retenção, aceite e merge. Nenhuma correção foi verificada ou decisão aprovada nesta revisão.

Sem execução de software, teste com voluntários, medição de capacidade ou validação de provedores. Os cenários acima são recomendações. T-002 e T-004 não iniciadas. Custo de infraestrutura e serviços de R$ 0.
