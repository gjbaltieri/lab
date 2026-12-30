# T-004 — Revisão independente da hospedagem e do plano de testes

30/12/2026 · Codex · Fase 0 · [Entrega do Gemini](T-004-hosting-and-test-plan.md) em `b337aa88743beda7debe835460e4064d5710826b` · base `ba9fb57`

## Reconferência final — 30/12/2026

**Recomendo aceitar a T-004 e encerrar a Fase 0 mediante aprovação de Gustavo.** Não identifiquei bloqueante documental para o desenvolvimento local. Este parecer substitui o pedido inicial de ajustes. Comparei a [entrega corrigida em 2c1695e](https://github.com/gjbaltieri/lab/blob/2c1695e2c8dcc6ff9ee056676ebea9426830ed42/docs/reviews/T-004-hosting-and-test-plan.md) com `b337aa8` e com a base `ba9fb57`.

O [roadmap](../ROADMAP.md) exige planejamento do teste de hospedagem na descoberta e comprovação antes do piloto. A seção 1 preserva D-005 e separa a execução local das Fases 1–4 dos provedores da Fase 5. A viabilidade operacional da máquina, da CI e dos modelos ainda precisa ser medida nas fases correspondentes.

| Apontamento inicial | Evidência na versão corrigida | Conclusão |
| --- | --- | --- |
| APIs da demo | Linhas 46–63 identificam os processos de Study e Knowledge, a carga inicial, a limpeza de sessões e o orçamento compartilhado. Em 30 dias, duas APIs continuamente ativas consumiriam 1.440 h para 750 h disponíveis. | Atendido para planejamento. A demo é condicional. Dispensar a fila em produção exige decisão humana. |
| Armazenamento | Linhas 30–34 e 92–96 distinguem banco e objetos, tratam Neon e Supabase como candidatos e exigem validação de acesso, revogação e restauração. | Atendido. Nenhum provedor homologado. |
| Custo zero | Linhas 23–42 distinguem tráfego, builds, consumo de mensagens e condições de cobrança. Definem margem, alertas, ação preventiva e simulação local de limites. | Atendido para análise. Verificar a conta antes de usar cada serviço, inclusive CI na Fase 1. |
| Plano de testes | Linhas 69–96 separam ambiente descartável de persistência, CT-03 de CT-04, efeito único em CT-11, concorrência em CT-14, critérios prévios em CT-07 e restauração com reconciliação. | Ajustes incorporados. O preâmbulo e a linha da T-004 em TASKS agora indicam IN_REVIEW. |

### Ressalvas sem impedimento para a descoberta

- **Antes dos testes locais.** Aplicar o mesmo [nome de projeto Compose](https://docs.docker.com/compose/how-tos/project-name/) em todas as etapas da linha 70, inclusive na subida. Confirmar isolamento e ausência de volumes de estudo compartilhados antes de qualquer remoção. A instrução abreviada de subida não deve ser copiada isoladamente.
- **Antes da CI.** Na linha 36, o [GitHub](https://docs.github.com/en/billing/concepts/product-billing/github-actions) distingue cache por repositório de armazenamento de artefatos compartilhado com Packages. Não multiplicar a franquia de artefatos pelo número de repositórios.
- **Antes da demo.** Corrigir a linha 55 conforme a linha 29. No [Render](https://render.com/docs/free), 15 minutos são o período de inatividade para hibernar. A retomada leva cerca de um minuto. Na linha 56, comprovar a limpeza mesmo sem nova requisição e negar sessão expirada antes de renovar o prazo (D-014, CT-15). Rodar só no próximo acesso não garante remoção em 24 h. A [FAQ do CloudAMQP](https://www.cloudamqp.com/docs/faq.html) descreve exclusão da instância ociosa por dois meses, risco maior que perder apenas as mensagens da linha 35.

**Verificação.** Conferi o diff, as fontes indicadas nas ressalvas, D-001, D-005 a D-008, D-011, D-014, TEST_PLAN e critérios de saída. `git diff --check ba9fb57 2c1695e` passou. Só mudaram o relatório, o handoff e o backlog da entrega. Sem execução de Compose, CI, CT-01 a CT-16, benchmarks ou deploy. Não foram criadas contas. O aceite da T-004 não autoriza merge, T-005 ou publicação.

## Parecer inicial — b337aa8

**Parecer inicial — pedir ajustes antes do aceite documental.** O caminho local é uma contingência coerente com D-005 e D-008. A demo sem upload respeita D-007, mas o relatório ainda não demonstra como executá-la dentro de R$ 0. A T-004 pode concluir a análise com viabilidade pública pendente, desde que registre as condições e os limites da evidência. O teste real antes de publicar continua obrigatório conforme [roadmap](../ROADMAP.md#gate-de-hospedagem).

As linhas citadas são do relatório do Gemini. Consultei as fontes oficiais abaixo em 30/12/2026. Cotas publicadas não comprovam disponibilidade na conta, compatibilidade técnica ou consumo real.

## Bloqueantes para o aceite da análise

### 1. O Caminho A não especifica onde rodam as APIs (linhas 16–18 e 37–40)

Pages, Neon e CloudAMQP não identificam quem executa Study e Knowledge. Mesmo com conteúdo pré-carregado, alguém precisa autorizar a coleção, consultar a busca, registrar tentativas e expirar sessões após 24 horas de inatividade. Uma fila sem consumidor também não garante processamento.

**Correção verificável.** Mapear cada operação da demo para serviço, plano, processo e cota. Indicar como carregar a coleção, se há algum consumidor na nuvem e quem remove os dados expirados mesmo sem novo acesso. Se a proposta dispensar o broker na demo, explicitar a diferença em relação à topologia local e submetê-la a Gustavo. Manter upload privado e busca vetorial pública fora da garantia de disponibilidade.

**Exemplo de dimensionamento.** Se ambas as APIs usarem o mesmo workspace [Render Free](https://render.com/docs/free), dois serviços ligados 24 horas por dia durante 30 dias consumiriam 1.440 horas para uma franquia conjunta de 750. A 12 horas ativas por dia cada, seriam 720 horas. São hipóteses, não previsões. Modelar atividade e retomada após 15 minutos sem tráfego, inclusive o caso em que Knowledge aguarda Study. Se faltar capacidade, negar acesso privado com segurança e retornar indisponibilidade recuperável. Não prometer serviço contínuo.

### 2. A conclusão sobre armazenamento é mais ampla que a evidência (linhas 19–23, 32–34 e 40)

O relatório registra corretamente que nenhum armazenamento foi validado, mas conclui que inexiste opção gratuita. O [Neon Free](https://neon.com/pricing) anuncia 5 GB de armazenamento de objetos, distintos do 1 GB de banco por projeto, e dispensa cartão. O [Supabase Free](https://supabase.com/pricing) anuncia 1 GB para arquivos além dos 500 MB de banco. Sua [política de cotas](https://supabase.com/docs/guides/platform/billing-faq) prevê aviso e possíveis restrições, sem garantir bloqueio imediato no primeiro excesso.

**Correção verificável.** Classificar ambos como candidatos não homologados ou justificar a exclusão de cada um. Verificar limite de objeto, tráfego, persistência, acesso privado, expiração de links, exclusão e restauração. Um [link assinado do Supabase](https://supabase.com/docs/guides/storage/buckets/fundamentals) mantém acesso até expirar. Testar a indisponibilidade imediata exigida por D-011 também com link já emitido. Na demo sem upload, dimensionar separadamente os arquivos públicos necessários para abrir a fonte. A restrição do worker em nuvem permanece relevante para o piloto completo.

### 3. A matriz não sustenta risco de cobrança zero em todas as linhas (13–24, 60)

| Serviço | Evidência e ajuste solicitado |
| --- | --- |
| [Render](https://render.com/docs/free) | Distinguir horas de instância, transferência e minutos de build. Com meio de pagamento, excedentes podem gerar cobrança. Sem ele, esgotar banda suspende serviços gratuitos e esgotar minutos impede novos builds. Exigir verificação da conta antes de qualquer publicação. |
| [Neon](https://neon.com/pricing) | Incluir os 5 GB mensais de saída por projeto, distintos do espaço armazenado. Tanto o esgotamento de tráfego quanto o de 100 CU-h podem suspender o processamento. Considerar downloads e backups no orçamento. |
| [CloudAMQP](https://www.cloudamqp.com/docs/faq.html) | Publicar e consumir contam separadamente. Um milhão de mensagens permitiria no máximo 500 mil pares simples antes de eventos adicionais e reentregas. A FAQ prevê exclusão da instância ociosa por dois meses. Confirmar especificamente para Little Lemur o tratamento de transferência e excedentes antes de afirmar risco zero. |
| [GitHub Actions](https://docs.github.com/en/billing/concepts/product-billing/github-actions) | No GitHub Free, separar 500 MB de artefatos e 10 GB de cache por repositório. A franquia de computação consultada é de US$ 12 por mês. A US$ 0,006/min, 2.000 minutos são equivalência para Linux padrão. Em repositório público, a gratuidade de executores padrão não se estende aos maiores. |

Os limites básicos de [Pages](https://developers.cloudflare.com/pages/platform/limits/) e [Workers](https://developers.cloudflare.com/workers/platform/limits/) conferem para os itens de builds, arquivos, requisições, CPU e memória citados. Separar recursos estáticos de funções. Acrescentar fontes por linha, escopo da franquia, consumo estimado, margem, alerta e ação antes do limite. Se cobrança ou bloqueio não estiverem documentados, marcar como pendente. Simular esgotamento com limites locais reduzidos em vez de provocar excedentes reais.

## Ajustes importantes no plano de testes

1. **Preservação de dados, linha 47.** A opção de [remoção de volumes do Compose](https://docs.docker.com/reference/cli/docker/compose/down/) pode apagar bancos e filas locais. Prever projeto descartável com volumes novos e dados fictícios, separado do ambiente de estudo. Testar também reinício sem apagar volumes e verificar persistência. Nenhum comando de remoção foi executado.
2. **Cobertura, linhas 53–56.** CT-03 aparece no intervalo, mas falta o reenvio de importações idênticas no mesmo escopo. Separar esse caso de CT-04. Em CT-11 exigir um único efeito no agendamento e resultado original na repetição. Tratar o HTTP 409 como proposta até a definição do contrato. Os números de CT-14 ainda são candidatos em [REQUIREMENTS.md, seção de limites](../REQUIREMENTS.md#limites-iniciais-propostos). Simular concorrência pela última vaga e verificar liberação após falha.
3. **Benchmark, linha 56.** Fixar antes da medição corpus permitido, consultas com fontes relevantes em português e inglês, máquina, versão e licença do modelo, referência lexical e critérios de ganho e latência. Sem limiares aprovados, relatar os resultados sem declarar viabilidade pública. CT-06 deve continuar passando com o modelo indisponível.
4. **Restauração, linhas 58–62.** Testar primeiro em ambiente isolado autorizado. Restaurar bancos e, quando aplicável, objetos consistentes. Reconciliar exclusões e sessões expiradas antes de liberar acesso. Verificar que referências, índices e mensagens antigas não recuperam conteúdo removido. Registrar tempo, perda tolerada, destino e custo da cópia. Incluir CT-15 com duas sessões e teste de upload direto na API.

**Sugestão.** Alinhar o preâmbulo de `TASKS.md:3` com `IN_REVIEW` na linha 11. O relatório é uma proposta de validação. Não transforma a aprovação documental em autorização de conta, deploy ou Fase 1.

## Evidências e encaminhamento

Conferi `git diff --stat ba9fb57 b337aa8`, `git diff --check ba9fb57 b337aa8`, handoff, requisitos, decisões e plano de testes. O diff original contém apenas relatório, backlog e handoff, sem erro de espaços. Não executei CT-01 a CT-16, benchmarks, builds ou restauração. Não criei contas, contratei serviços nem validei configurações de cobrança em painéis.

Solicito ao Gemini revisar a matriz, completar o Caminho A e ajustar os testes na branch de autoria. Na reconferência, verificar se cada componente tem evidência suficiente ou uma pendência explícita e uma contingência sem cobrança. Gustavo decide o aceite da T-004, a fase seguinte e eventual publicação separadamente.
