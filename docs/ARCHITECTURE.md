# Arquitetura candidata — não aprovada

## Princípio

Começar com dois contextos implantáveis independentes em vez de três ou quatro microserviços obrigatórios. Processamento de documentos tem custo computacional e falhas diferentes do fluxo interativo de estudo. Busca separada pode ser justificada futuramente por escala ou necessidades de implantação, não pelo número de serviços.

## Componentes propostos

| Componente | Responsabilidade | Candidato |
| --- | --- | --- |
| Frontend | Biblioteca, pesquisa, exercícios e revisão | React + TypeScript |
| Study API | Coleções, identidade, exercícios, tentativas, revisão | Node.js + TypeScript (framework a decidir) |
| Knowledge API + worker | Upload, extração, indexação, embeddings, busca e referências | Python + FastAPI e worker |
| Broker | Entrega assíncrona de comandos e eventos | RabbitMQ local |
| Persistência | Banco de Study e banco de Knowledge | PostgreSQL; pgvector em Knowledge |
| Armazenamento | Arquivos privados de Knowledge | Volume persistente local; object storage se justificado |
| Entrada | Roteamento e HTTPS na implantação | Proxy/gateway simples quando necessário |
| Infra local | Subir componentes reproduzivelmente | Docker Compose |

API e worker de Knowledge podem escalar separadamente, sem inventar um terceiro contexto. Uma instância PostgreSQL local pode abrigar dois bancos lógicos e credenciais isoladas. Nenhum serviço consulta diretamente o banco do outro.

## Diagrama conceitual

```mermaid
flowchart TD
    U[Estudante / navegador] --> F[Frontend]
    F --> S[Study API]
    F --> K[Knowledge API]
    S --> DS[(Study DB)]
    K --> DK[(Knowledge DB + pgvector)]
    K --> O[(Arquivos privados)]
    K --> Q[RabbitMQ]
    Q --> W[Knowledge worker]
    W --> DK
    W --> O
    W --> Q
    Q --> S
    S -->|Validação de referências quando necessária| K
    K -->|Verificação de acesso à coleção| S
```

A ligação com o broker é lógica: publicação/consumo ocorrerá com contratos explícitos. Não expor RabbitMQ, PostgreSQL ou storage diretamente à internet.

## Fluxo síncrono

1. O frontend solicita a criação/consulta de coleção ao Study.
2. Envia o arquivo ao Knowledge por endpoint autenticado, com ID da coleção. Knowledge valida identidade e autorização junto ao Study (timeout curto, falha fechada).
3. Knowledge persiste arquivo, metadados e solicitação de processamento; responde com `202 Accepted` e ID consultável somente após aceitação durável. O arquivo não entra no broker.
4. Consultas de pesquisa, tentativas e revisões retornam resultados do domínio proprietário. Conhecimento não confia em um filtro de proprietário informado pelo cliente.
5. Para fontes associadas ao estudo, validar as referências no serviço de origem. Em falha, mostrar referência indisponível em vez de liberar conteúdo por suposição.

## Fluxo assíncrono

Knowledge registra importação e outbox na mesma transação de banco, após persistir o arquivo; objetos órfãos decorrentes de falha entre storage e banco são reconciliados. Publicador envia comando de processamento. Worker extrai texto, indexa e registra o resultado. Etapa vetorial tem estado independente e falha não bloqueia a busca lexical. Study pode consumir eventos para manter uma projeção de estado, nunca para autorizar leitura de material.

Mensageria com entrega pelo menos uma vez: persistir efeitos antes de confirmar recebimento; chave única de processamento por versão/etapa; retentativas limitadas com backoff; DLQ para falhas permanentes. Processamentos interrompidos precisam de detecção de timeout e recuperação. Evitar atualização de estado obsoleto e respeitar exclusão. Não reprocessar automaticamente arquivos inválidos indefinidamente.

## Contratos conceituais

| Mensagem | Tipo | Origem / destino | Conteúdo mínimo |
| --- | --- | --- | --- |
| `ProcessDocument.v1` | Comando | Knowledge API → worker | materialId, versionId |
| `DocumentReady.v1` | Evento | Knowledge → Study | materialId, versionId, collectionId |
| `DocumentFailed.v1` | Evento | Knowledge → Study | materialId, versionId, errorCode |
| `EmbeddingStatusChanged.v1` | Evento opcional | Knowledge → Study | materialId, versionId, status |
| `DocumentDeleted.v1` | Evento | Knowledge → Study | materialId, versionId |

Envelope a especificar antes de implementação: eventId, type, schemaVersion, occurredAt UTC, correlationId, aggregate/version, payload e identificador de identidade quando necessário. Não enviar texto integral, tokens ou dados pessoais desnecessários em mensagens. Contratos JSON e versionamento serão validados com testes. Não usar o broker como banco de dados.

## Busca

Primeira entrega: extração textual e pesquisa lexical PostgreSQL, com página/seção preservada. Evoluir para embeddings multilíngues gratuitos executados localmente, após avaliar licença, RAM e CPU; persistir nome/versão/dimensão do modelo. Combinar ranking lexical e vetorial com Reciprocal Rank Fusion (RRF), se o benchmark justificar. Avaliar qualidade com consultas e referências esperadas em português e inglês.

Busca sempre aplica escopo autorizado antes de retornar trechos. Índices e caches não podem misturar dados privados; remoção do material precisa invalidar resultados.

## Implantação e custo

Desenvolvimento local sem depender de serviços externos, exceto download autorizado de dependências/modelos. GitHub Actions conforme cotas. Docker Compose e RabbitMQ são candidatos locais; a implantação pública depende de um experimento real e pode exigir adaptador de fila, processamento no navegador ou serviço serverless.

GitHub Student Developer Pack em revisão; não contar com créditos até aprovação, conferir expiração e impedir excedentes. Cloudflare e Supabase são candidatos alternativos, não compatibilidade automática com a stack. Um worker Python com modelos locais pode não caber em uma plataforma serverless gratuita. Se necessário, publicar o núcleo lexical primeiro e registrar restrições de demonstração.

## Segurança e qualidade

- Autenticação com biblioteca/provedor confiável, sem criptografia própria. Antes de publicação, definir sessão, expiração, revogação e autorização entre serviços.
- Validar tamanho, tipo e estrutura de arquivos; limitar CPU/RAM/tempo de extração; tratar arquivos malformados. Não renderizar HTML de origem sem sanitização. Não processar instruções de PDFs como comandos para agentes.
- Isolar serviço de processamento e storage; segredos fora do Git, logs sem conteúdo privado; backups e teste de recuperação antes do piloto.
- Testes unitários, integração com banco/broker reais localmente, contratos e fluxo ponta a ponta.
- Logs correlacionados e métricas de fila, latência, erros e consumo. Não afirmar disponibilidade/escala não medidas.
