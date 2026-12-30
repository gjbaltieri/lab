# Projeto — GapLab

**Estado:** proposta v0.1, a validar com o responsável. Nome provisório.

## Problema

Estudantes acumulam apostilas, PDFs e anotações em vários lugares. Mesmo após ler o material, podem não perceber quais assuntos precisam praticar ou revisar. Encontrar a informação de origem e retomar os próprios erros exige esforço manual.

## Proposta de produto

Uma aplicação web de estudos na qual o estudante organiza materiais, pesquisa trechos, cria ou utiliza exercícios e transforma erros em uma fila de revisão. O desempenho observado ajuda a priorizar assuntos; não é uma medida infalível de domínio do conhecimento.

A ideia aproveita a ingestão e busca híbrida do SecondBrainMesh, com um foco mais específico: conectar conteúdo de origem, prática e revisão.

## Público inicial

Estudantes universitários, especialmente de tecnologia, e pessoas estudando conteúdos técnicos por conta própria. Gustavo será um usuário inicial; testar com colegas é uma meta, não uma base de usuários já existente.

## Fluxo principal

1. Criar uma coleção de estudo.
2. Importar um PDF textual ou Markdown autorizado.
3. Acompanhar o processamento e consultar os trechos de origem.
4. Associar conceitos e exercícios ao material.
5. Responder questões e receber feedback com a referência, quando disponível.
6. Acompanhar erros e a revisão recomendada.
7. Voltar em outra sessão e verificar a evolução observada.

## Diferencial a validar

O ciclo material → exercício → erro → fonte → revisão, com histórico verificável e foco em uso recorrente. Não afirmar que outras plataformas não oferecem recursos semelhantes. A geração automática de exercícios, a busca vetorial e o mapa visual ajudam a experiência, mas não substituem a validação do aprendizado.

## Restrições

- Infraestrutura e APIs: R$ 0; usar apenas recursos locais ou gratuitos com limites verificáveis e cobrança desativada.
- Demonstração web utilizável sem instalar ferramentas. Não exigir conta de terceiros para experimentar o cenário público.
- Materiais privados por padrão; respeitar direitos de uso e privacidade.
- MVP com escopo pequeno e testes reproduzíveis; microserviços somente quando houver responsabilidade e perfil operacional distintos.
- Hospedagem indefinida. Student Developer Pack em análise; Oracle não é dependência do projeto.
- Não depender de IA generativa para o fluxo de estudo.

## Metas propostas

- Um cenário completo de estudo que funcione com um material público de exemplo e um material permitido fornecido pelo usuário, sujeito aos limites da implantação.
- Cinco usuários externos voluntários para feedback, sem presumir adesão.
- Registrar problemas de uso, corrigir os mais relevantes e medir resultados reais de teste.
- Aplicação publicada em subdomínio gratuito quando a hospedagem for validada.

Receita não é requisito. Não criar assinatura, anúncios ou pagamentos no MVP.

## Fora do escopo inicial

Chat de IA, transcrição de áudio, podcasts, OCR de PDFs digitalizados, extensão de navegador, colaboração em tempo real, scraping de URLs arbitrárias, integração com Obsidian, aplicativo móvel nativo e mapa automático completo de conceitos.
