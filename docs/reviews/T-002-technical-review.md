# T-002 — Revisão técnica independente do GapLab

30/12/2026 · Codex · Fase 0 · Base `6e731d09dc6afd04df5286598a27158a7309861d`

**Parecer para Gustavo.** Recomendo levar a proposta à consolidação da T-003. Antes de autorizar a fundação, definir a identidade usada entre os serviços e escolher a topologia local. Antes de aceitar material privado, definir o alcance da exclusão e como tratar cópias no histórico. A publicação continua condicionada à demonstração de custo zero. São recomendações para decisão humana.

Revisei a [T-001 corrigida](T-001-product-review.md), o [handoff](../HANDOFF.md) e os documentos da base. As referências de linha abaixo são relativas a `docs/`. Os cenários são testes propostos. Não há implementação nesta base que permita afirmar que essas falhas já ocorrem.

## Bloqueantes por etapa

### 1. Fundação — quem autoriza cada operação?

`ARCHITECTURE.md:38–50,54`, `DOMAIN.md:5–7,32–35`, RF-01, RF-09 e CT-08. Study controla identidade e coleção. Knowledge controla material, versão, arquivo e índice. A proposta detalha a consulta de autorização no upload. Falta explicar o que acontece se o acesso à coleção mudar entre a importação e uma busca ou abertura de referência. Uma referência válida ontem pode apontar hoje para um recurso restrito.

Recomendo começar com proprietário único e uma coleção pública explicitamente autorizada, se Gustavo aceitar esse recorte. Definir como cada serviço verifica a identidade e a ação permitida. A consulta de permissão em Study deve terminar ali, sem consultar Knowledge de volta. Knowledge verifica também a relação entre coleção, material, versão e trecho. A projeção de eventos serve para exibir estado. Em falha de autorização, omitir o conteúdo privado e permitir consultar apenas o resultado da tentativa se o acesso a esse resultado for válido.

**Verificação proposta.** Usar duas identidades e uma sessão anônima. Trocar coleção, versão e trecho individualmente, revogar acesso com cache preenchido e repetir com Study indisponível. Conferir busca, contagens, metadados, download, status e links antigos. Nenhum desses caminhos pode revelar dados privados. CT-15 deve incluir expiração da sessão e tentativa de reutilizá-la.

### 2. Dados privados — exclusão de um material com várias versões

`DOMAIN.md:14–20,26,37,41–46`, `ARCHITECTURE.md:63–68`, RF-05, RF-09, CT-09 e CT-12. O evento proposto `DocumentDeleted.v1` traz um material e uma versão. Se o usuário excluir o material inteiro, o consumidor precisa saber se deve ocultar só aquela versão ou todas. Uma mensagem atrasada de uma versão anterior pode fazer a fonte reaparecer.

Proponho definir explicitamente o alvo da operação antes de fechar o contrato. Para exclusão integral, marcar o material como indisponível na origem ao aceitar o pedido. Impedir novas leituras e gravações de índices de qualquer versão. Registrar a ordem das mudanças por material, preservar o estado terminal e reconciliar arquivos, índices, caches e projeções. Distinguir a indisponibilidade imediata da conclusão verificável da limpeza. Definir prazo, tratamento de backups e como reaplicar exclusões após restauração.

Concordo com a T-001 sobre separar referência, citação e texto autoral. Guardar a referência estruturada evita copiar automaticamente o trecho para Study. Isso não resolve texto colado manualmente em enunciados, alternativas, respostas ou explicações. Gustavo precisa definir a política para esses campos e versões antigas. Não prometer remoção automática de toda cópia sem mecanismo e teste.

**Verificação proposta.** Criar duas versões e uma tentativa antiga, excluir durante a indexação da segunda, entregar eventos de conclusão das duas fora de ordem e repetir a exclusão. Verificar que nenhuma versão volta à busca, que o histórico autorizado identifica versão e resultado sem revelar a citação removida e que uma falha de limpeza pode ser retomada.

## Importantes para contratos e testes

### 3. Aceitação durável e recuperação

`ARCHITECTURE.md:47–48,54–68`, `DOMAIN.md:26–28,34`, RNF-03. A transação proposta cobre metadados e registro pendente de publicação (outbox). O arquivo fica fora dela. Também falta explicitar a publicação dos eventos de resultado pelo worker. Só testar a queda antes da confirmação do consumidor deixa outras janelas sem cobertura.

| Falha a acrescentar ao plano | Resultado observável esperado |
| --- | --- |
| Arquivo salvo, transação abortada | Sem resposta de aceitação. A reconciliação remove o órfão sem atingir uploads em curso. |
| Transação concluída, resposta perdida, cliente reenvia em paralelo (CT-03) | Uma importação no mesmo escopo. Outro proprietário não descobre a duplicata. |
| Broker aceita mensagem, publicador cai antes de marcar envio (CT-04) | Reenvio tolerado. Uma única indexação efetiva por versão e etapa. |
| Worker grava estado final e cai antes de publicar o resultado | Gravar resultado e evento pendente na mesma transação ou consultar o estado na origem. A projeção converge após recuperação. |
| Trabalho expira, outro worker assume e o primeiro retorna (CT-05, CT-09) | Somente a execução vigente pode concluir. Nenhum retorno tardio substitui exclusão ou resultado mais novo. |

Distinguir versão do documento, versão do esquema e ordem das mudanças. O identificador do evento elimina repetições do mesmo evento, mas não ordena eventos distintos. Antes da T-005, decidir quais projeções são necessárias. Na T-005, especificar contratos de sucesso e erro, compatibilidade, limite de tentativas e recuperação da fila de falhas. Testar mensagens repetidas, atrasadas e de versão incompatível sem registrar conteúdo privado.

### 4. Estado lexical e segurança de arquivos

`DOMAIN.md:26–28`, `ARCHITECTURE.md:72–74,85–86`, RF-02 a RF-04, RNF-07. Manter `READY` condicionado ao índice lexical utilizável. Falha vetorial não deve rebaixar um material pronto. Diferenciar cobertura textual parcial de índice interrompido. Só publicar o índice quando a extração aceita estiver completa. Informar páginas sem texto e manter a numeração original.

Aplicar limites de bytes durante a entrada, reservar cota de forma atômica antes do processamento e liberar a reserva quando o trabalho terminar ou for reconciliado. Limitar também memória, tempo e volume extraído. Guardar arquivos fora de acesso público, isolar o extrator e tratar Markdown e trechos como conteúdo não confiável.

**CT-02, CT-06 e CT-14.** Comparar capa vazia e texto só na capa. Exercitar tipo divergente, documento malformado, interrupção por limite e dois envios simultâneos disputando a última vaga. Verificar liberação de cota, ausência de índices parciais e busca lexical disponível com modelo desativado. Os limites de `REQUIREMENTS.md:36–40` são candidatos.

### 5. Tentativas e revisão concorrentes

`DOMAIN.md:36–40`, RF-06, RF-07, CT-10 a CT-13. Uma mesma tentativa reenviada não pode avançar duas vezes o intervalo de revisão. Vincular a chave à identidade, sessão e operação, comparar versão da questão e resposta com a submissão inicial e persistir o resultado com a atualização da revisão numa transação de Study. Para respostas distintas simultâneas, definir ordem determinística por estudante e item.

Testar reenvio após perda de resposta e após edição da questão. Esperar a correção original para a duplicata e conflito para conteúdo divergente com a mesma chave. Verificar reinício da sequência após erro, ausência de métricas sem amostra e corte diário em torno da meia-noite. Gustavo define fuso e regra após 14 dias.

## Alternativas e orçamento

### 6. Dois contextos não exigem todas as integrações na primeira entrega

`DECISIONS.md:10–14`, `ARCHITECTURE.md:12–19,54–56`. Recomendo preservar a propriedade dos dados de Study e Knowledge e proibir consultas cruzadas a tabelas privadas nas duas opções.

| Opção para Gustavo | Benefício | Custo operacional e condição |
| --- | --- | --- |
| APIs separadas, worker e RabbitMQ conforme D-005 | Permite demonstrar contratos e recuperação do broker desde a fundação. | Exige operar fila, publicador, consumidores e reconciliação. Manter se mensageria for objetivo explícito da primeira entrega. |
| Worker consulta trabalhos duráveis no banco de Knowledge e a interface consulta o estado na origem | Reduz processos e elimina a projeção inicial em Study. | Exige reserva, expiração, repetição e concorrência seguras. Muda D-005 e exige adaptar CT-04 antes de adotar. |

Para validar primeiro o ciclo de estudo, prefiro a segunda opção. Se o objetivo incluir demonstrar mensageria desde o início, manter a primeira com os testes da seção 3. Nenhuma alternativa foi aprovada.

### 7. Embeddings e custo zero

`ARCHITECTURE.md:72–80`, `TEST_PLAN.md:35–37`, RF-08, RNF-01, RNF-08. Concordo com a T-001 em separar o núcleo local da oferta pública. O primeiro fluxo lexical permite avaliar a utilidade sem depender do modelo. Ainda não comprova RF-08. Não há modelo, licença, configuração de máquina ou medição suficiente para concluir viabilidade.

Na Fase 4, comparar lexical e híbrida sobre o mesmo corpus permitido, com consultas em português e inglês e referências esperadas por página. Fixar previamente o critério de ganho, por exemplo a proporção de consultas com a fonte correta entre as cinco primeiras. Medir tempo de indexação, latência de busca, pico de RAM, CPU e disco, inclusive durante reindexação. Registrar versão e licença do modelo, dimensão e tamanho do corpus. Repetir com falha do modelo. Se não houver ganho útil dentro do orçamento de recursos, levar a decisão sobre RF-08 a Gustavo.

**Bloqueante para publicação.** Na T-004, verificar separadamente aplicação, banco, armazenamento, tráfego, worker, fila, CI e backups. Registrar limites, validade, comportamento ao exceder a cota, exigência de cartão e eventual cobrança automática. Sem evidência de custo zero para o conjunto, manter o ambiente local. Uma demo lexical reduzida também exige validação de cotas e aprovação. Não depender de créditos temporários.

## Encaminhamento

- **T-003 — Gustavo.** Decidir identidade e permissões iniciais, topologia local e política para exclusão e retenção. Separar decisões da fundação das condições futuras do piloto.
- **Revisão independente sugerida ao Gemini.** Conferir os cenários de revogação, exclusão multiversão, recuperação e concorrência contra os requisitos. Verificar se as alternativas mantêm o objetivo pedagógico e o custo zero.
- **Limites desta entrega.** Revisão documental. Não houve implementação, execução de CT-01 a CT-16, validação de contratos executáveis, benchmark, pesquisa de provedores ou implantação. Nenhuma mudança normativa ou de fase.
