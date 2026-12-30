# GapLab — resumo da aplicação

> Nome provisório. Projeto em planejamento.

## Para explicar em duas frases

Estou planejando criar um aplicativo de estudos em que você coloca seus PDFs e anotações, responde exercícios e acompanha os assuntos em que mais erra. Ele ajuda a encontrar o trecho certo do material e organiza o que você precisa revisar, em vez de só guardar arquivos.

## Como seria na prática?

Imagine que você tem uma prova e vários PDFs da faculdade. Você reúne tudo no aplicativo, pesquisa um assunto, responde algumas questões e consulta a explicação. Quando erra, o aplicativo registra a dificuldade e agenda uma nova revisão. Assim, você consegue voltar aos assuntos em que teve problemas e acompanhar seus acertos ao longo do tempo.

Na primeira versão, os exercícios poderão ser preparados previamente ou criados pelo estudante. A geração automática por IA e os mapas de conceitos são possibilidades futuras, não promessas do MVP.

## O que eu quero construir?

- Biblioteca de materiais de estudo.
- Busca por trechos, com indicação da página ou seção de origem.
- Exercícios, histórico de respostas e caderno de erros.
- Revisões programadas e acompanhamento de desempenho.
- Uma demonstração na internet que outras pessoas possam experimentar gratuitamente.

## Por que é um bom projeto para meu portfólio?

Além de resolver um problema que eu e outros estudantes podemos ter, quero aprender como sistemas reais funcionam por trás da interface: diferentes serviços trabalhando juntos, processamento de documentos, banco de dados, busca, tratamento de falhas e testes.

Pretendo coordenar o Gemini e o Codex, acompanhar suas decisões, revisar as entregas e entender o funcionamento da aplicação. Meu objetivo é não gastar dinheiro com hospedagem ou APIs. A infraestrutura gratuita ainda precisa ser validada.

## Glossário rápido para eu estudar

| Termo | Explicação simples |
| --- | --- |
| Microserviços | Partes do sistema com responsabilidades próprias, que se comunicam. |
| Fila | Guarda solicitações para que operações demoradas sejam processadas depois. |
| Worker | Processo que executa tarefas demoradas, como extrair um PDF. |
| Busca textual | Encontra palavras presentes nos materiais. |
| Busca semântica | Procura textos parecidos pelo significado, mesmo sem palavras idênticas. |
| Embedding | Representação numérica de um texto usada para comparar significado aproximado. |
| Referência | Indicação da página ou seção de onde uma informação foi obtida. |
| Revisão espaçada | Repetir a prática em intervalos, ajustando a próxima revisão conforme as respostas. |
| Idempotência | Repetir a mesma solicitação sem gerar efeitos duplicados. |
| Observabilidade | Entender o que ocorre no sistema através de estados, logs e métricas. |
| MVP | Menor versão que já resolve o problema principal. |

## Estado real

Ainda é uma proposta. O objetivo imediato é revisar o escopo, validar a arquitetura e só então começar o desenvolvimento. Não há aplicação pronta, usuários reais, receitas ou custos de infraestrutura medidos.
