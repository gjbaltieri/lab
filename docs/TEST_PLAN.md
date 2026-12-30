# Plano de testes e demonstração

Estado: cenários propostos. Nenhum teste executado nesta fase.

## Matriz de aceitação

| ID | Cenário | Resultado esperado |
| --- | --- | --- |
| CT-01 | Importar Markdown e PDF textual permitido | Estado READY e texto com localização de fonte. |
| CT-02 | Enviar PDF corrompido, sem nenhuma página textual, misto ou acima do limite | Rejeitar arquivo sem nenhuma página com texto extraível, corrompido ou acima do limite sem travar; aceitar PDF misto com aviso explícito de cobertura parcial (`D-013`). |
| CT-03 | Reenviar importação idêntica pelo mesmo usuário | Não duplicar material/versão dentro do mesmo escopo. |
| CT-04 | Broker/worker reinicia após persistir efeito, antes do ack | Redelivery não duplica efeito; estado final consistente. |
| CT-05 | Falha temporária e permanente na extração | Retry limitado para temporária; permanente visível, sem loop. |
| CT-06 | Falha do modelo de embeddings | Busca lexical funciona; estado vetorial pendente/falhou é visível. |
| CT-07 | Pesquisa por palavra e paráfrase | Retorno de referências esperadas no benchmark; comparar lexical e híbrida. |
| CT-08 | Tentar acessar material de outro usuário ou após revogação de acesso | Acesso negado em endpoints, busca, storage, caches e metadados; `Study` e `Knowledge` não revelam conteúdo após revogação (`D-010`). |
| CT-09 | Excluir material multiversão durante processamento ou já indexado | Bloqueio imediato de todas as versões; exclusão verificável de trechos, embeddings, índices e caches; mensagem atrasada não recria índice (`D-011`). |
| CT-10 | Responder exercício errado e revisar até 30 dias (incluindo meia-noite) | Sequência `1, 3, 7, 14, 30` dias (mantendo `30`); erro reinicia; corte diário em `America/Sao_Paulo` com UTC; histórico preservado (`D-012`). |
| CT-11 | Reenviar mesma tentativa; usar mesma chave com resposta diferente | Mesmo resultado para duplicata; conflito para payload divergente. |
| CT-12 | Alterar questão após tentativa e excluir material citado | Tentativa continua vinculada à versão original; referência exibida como indisponível sem trechos derivados, mantendo edição/remoção manual pelo estudante (`D-011`). |
| CT-13 | Usuário sem tentativas | Assunto aparece como não avaliado, nunca com percentual de domínio inventado. |
| CT-14 | Exceder cotas de usuário e simular indisponibilidade | Recusar/adiar trabalho explicitamente; sem custo automático ou perda silenciosa. |
| CT-15 | Abrir demo pública em sessões diferentes e testar expiração/upload | Coleção de exemplo acessível sem upload; sessão anônima expira após 24h de inatividade removendo dados temporários (`D-007`, `D-014`). |
| CT-16 | Fluxo completo em navegador | Importar/usar material, pesquisar, praticar, errar, consultar fonte e revisar. |

## Camadas

- Unitários: regras de revisão, validação, transições e ranking.
- Integração: bancos, broker, storage e worker reais no ambiente local autorizado.
- Contrato: eventos e APIs versionados, erros e identidade.
- Ponta a ponta: fluxo principal e isolamento entre usuários.
- Segurança: arquivos malformados, HTML não confiável, acesso cruzado, segredos e abuso.
- Carga: medir tempo de processamento, memória, latência e fila com corpus pequeno/médio; aumentar após validar. Fixar ambiente, tamanho e concorrência no relatório; não declarar capacidade que não foi medida.

## Benchmark de busca

Criar corpus próprio ou de licença aberta, com consultas de palavras exatas e paráfrases em português/inglês e referências esperadas. Registrar top-k, resultados relevantes, latência e falhas; comparar lexical e híbrida na mesma base. Não confundir similaridade de texto com evidência de domínio do estudante.

## Roteiro de apresentação ao recrutador

1. Abrir a URL pública (quando disponível), escolher uma coleção de demonstração.
2. Buscar um conceito e abrir o trecho de origem.
3. Responder uma questão e conferir explicação.
4. Errar uma questão, ver o caderno de erros e a fila de revisão.
5. Se o piloto permitir upload, importar um material de exemplo autorizado e acompanhar processamento real.
6. Consultar evidências técnicas: testes, diagramas, benchmark e logs sanitizados de cenário de falha local.

Não expor botões públicos que derrubem serviços, provoquem carga massiva ou revelem logs de outros usuários. Laboratório de falhas deve ser local ou isolado, com operações autorizadas.

## Relatório de execução

Data, commit, ambiente, versões, comandos, dados de teste, resultado esperado e observado, limitações e evidência reproduzível. Antes do piloto, testar HTTPS, autorização, cotas, backup/restauração e exclusão conforme política.
