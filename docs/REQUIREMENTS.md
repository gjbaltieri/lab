# Requisitos e critérios de aceitação

**Versão:** 0.1 proposta. IDs são estáveis. P0 = núcleo local; P1 = piloto público; P2 = evolução condicionada a validação.

| ID | Pri. | Requisito | Critério de aceitação |
| --- | --- | --- | --- |
| RF-01 | P0 | Coleções e identidade de estudo | Criar coleção, listar materiais e manter dados de usuários distintos separados. |
| RF-02 | P0 | Importar PDF textual e Markdown | Aceitar formatos permitidos dentro dos limites; exibir ID e estado persistido de processamento; rejeitar arquivo inválido sem travar a API. |
| RF-03 | P0 | Extração e indexação assíncrona | Material válido muda de estado até READY; falha é explícita, sem disponibilizar índice incompleto. |
| RF-04 | P0 | Busca textual com fonte | Pesquisa retorna trechos do material permitido com página do PDF ou seção do Markdown; ausência de resultados é tratada. |
| RF-05 | P0 | Exercícios verificáveis | Questões de exemplo e questões criadas pelo usuário têm resposta correta, explicação e referência opcional ao material; versões usadas nas tentativas não são sobrescritas. |
| RF-06 | P0 | Sessão e histórico | Registrar tentativa, resultado e data; reenviar a mesma tentativa não gera duplicidade. |
| RF-07 | P0 | Caderno de erros e revisão | Erro entra em fila de revisão; resposta posterior atualiza o agendamento conforme regra documentada. Histórico permanece acessível. |
| RF-08 | P0 | Busca híbrida | Combinar busca textual e embeddings multilíngues locais com trechos rastreáveis; busca lexical continua disponível se a geração vetorial falhar. |
| RF-09 | P0 | Privacidade e exclusão | Proprietário pode remover material; acesso negado imediatamente no serviço proprietário e projeções/arquivos removidos ou ocultados com reconciliação verificável. |
| RF-10 | P1 | Demonstração pública | Acesso sem cadastro a coleção autorizada e sessão de prática isolada; exibir resultados de uma sessão real, não métricas inventadas. |
| RF-11 | P1 | Piloto privado | Usuário autenticado importa seu material permitido, pesquisa, pratica e revisa; cotas protegem o orçamento. |
| RF-12 | P1 | Acompanhamento | Exibir acertos, erros, assuntos não avaliados e revisões pendentes com significado explícito. |
| RF-13 | P2 | Mapa de conceitos | Navegar relações validadas ou sugeridas e corrigíveis, sem assumir que similaridade significa pré-requisito. |
| RF-14 | P2 | Questões automáticas | Se recurso gratuito for aprovado, gerar rascunhos vinculados a fontes e exigir revisão; o fluxo principal continua funcionando sem ele. |

## Requisitos não funcionais

| ID | Requisito | Aceitação |
| --- | --- | --- |
| RNF-01 | Custo zero | Inventário das dependências e limites gratuitos; nenhuma cobrança automática ou API paga. |
| RNF-02 | Segurança e isolamento | Testes de autorização para cada operação sensível; conteúdo privado excluído de buscas e sessões públicas. |
| RNF-03 | Confiabilidade | Teste de redelivery, retry limitado, falha permanente e reinício do worker; operações não duplicam efeitos. |
| RNF-04 | Observabilidade | IDs de correlação, logs estruturados sem conteúdo sensível, estados de processamento e contadores básicos. |
| RNF-05 | Reprodutibilidade | Instruções de execução local, versões registradas e testes automatizados em CI quando disponíveis. |
| RNF-06 | UX | Interface responsiva em português, estados de carregamento, vazio, falha e recuperação; navegação por teclado nos fluxos essenciais. |
| RNF-07 | Abuso e recursos | Limites explícitos de arquivo, processamento, armazenamento e requisições; comportamento seguro ao atingir limites. |
| RNF-08 | Qualidade da busca | Conjunto de consultas e fontes de referência, incluindo consultas em português; comparar busca lexical e híbrida e documentar resultados. |

## Limites iniciais propostos

- 5 MB por arquivo, até 50 páginas textuais por PDF e 10 materiais ativos por usuário no piloto.
- Um processamento simultâneo por usuário; concorrência global configurável.
- Arquivo de exemplo público; uploads privados somente após autenticação e validação da capacidade de hospedagem.
- Retenção de sessões anônimas e dados de processamento definidos antes da publicação.

Esses números são políticas candidatas, não capacidade medida. Ajustar após benchmark e aprovação. O limite precisa ser imposto no servidor.

## Pendências

Definir autenticação, política de retenção, modelo de embeddings e conjunto de testes; validar hospedagem, dependências licenciadas e cotas. Não prometer busca vetorial no piloto público antes da validação de recursos.
