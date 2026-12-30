# Relatório de Revisão Crítica de Produto e Escopo — T-001

- **Tarefa:** `T-001` (Fase 0 — Descoberta)
- **Responsável:** Gemini / Antigravity
- **Data:** 30/12/2026 (atualizado após revisão independente do Codex em `d5167a9`)
- **Branch:** `gemini/t-001-review` (base `main` em `c54b0e6`)
- **Escopo:** Revisão crítica de produto, utilidade, diferenciação, demo pública, custo R$ 0, privacidade e adequação do MVP, sem editar documentos normativos, sem instalar dependências e sem implementar código.

---

## 1. Avaliação Geral do Produto

A proposta do **GapLab** (`docs/PROJECT.md`, `docs/RESUMO.md`) ataca um problema real e recorrente de estudantes: a desconexão entre **ler/acumular materiais**, **praticar exercícios** e **revisar os próprios erros com retorno rápido à fonte original**. O ciclo `material → exercício → erro → fonte → revisão` (`docs/PROJECT.md:31`) é um recorte claro, honesto (não promete exclusividade nem diagnóstico cognitivo infalível) e viável sem depender de IA generativa paga (`D-001`, `D-006`).

Após a revisão independente do OpenAI Codex (`codex/t-001-independent-review`, commit `d5167a9`), os achados abaixo foram refinados para separar decisões do núcleo local de decisões de publicação pública e detalhar o caso de privacidade envolvendo versões antigas de exercícios.

---

## 2. Achados Classificados por Gravidade

### Bloqueante (exige decisão de Gustavo antes de aceitar materiais privados)

1. **Política de exclusão de fontes privadas e preservação de versões de exercícios (`RF-09`, `RF-05`, `CT-12`)**
   - **Referências:** `docs/REQUIREMENTS.md:11,15` (`RF-05`, `RF-09`), `docs/DOMAIN.md:19-20,37,41,46`, `docs/TEST_PLAN.md:17,20` (`CT-09`, `CT-12`).
   - **Problema:** `DOMAIN.md:41` proíbe reter trechos privados após exclusão do material, mas `DOMAIN.md:46` deixa em aberto o tratamento de exercícios que citam fontes privadas. Conforme apontado pelo Codex na revisão independente, ocultar apenas o link da referência não basta: uma explicação ou versão antiga de exercício pode ter copiado texto de um PDF privado, e sobrescrever versões antigas comprometeria `RF-05` e `CT-12`. Além disso, `CT-09` cobre exclusão durante processamento e não testa esse cenário.
   - **Proposta de ajuste:** Submeter a Gustavo a política separada para **texto autoral**, **conteúdo copiado do material** e **referência**, inclusive no histórico de versões. Critério verificável sugerido: ao excluir a fonte privada e reabrir uma tentativa antiga, o resultado e a versão continuam identificáveis **sem expor o trecho removido**, exibindo link apenas para referência existente e autorizada.

---

### Importante (impacta escopo do MVP, usabilidade e coerência documental)

2. **Separação de decisões sobre Busca Híbrida (`RF-08` no núcleo local vs. disponibilidade no piloto público)**
   - **Referências:** `docs/REQUIREMENTS.md:3,14` (`RF-08`), `docs/ROADMAP.md:9,11,17`, `docs/ARCHITECTURE.md:80`.
   - **Esclarecimento (revisado após apontamento do Codex):** Em `REQUIREMENTS.md:3`, `P0` define o núcleo local e `P1` define o piloto público, enquanto `ROADMAP.md` organiza fases temporais (lexical na Fase 2, avaliação de busca híbrida local na Fase 4, piloto público na Fase 5). Retira-se a alegação anterior de contradição com `P1`, pois mover `RF-08` para `P1` criaria obrigação indevida de hospedar embeddings no piloto gratuito sem comprovação de capacidade (`ARCHITECTURE.md:80`).
   - **Proposta de ajuste:** Manter `RF-08` como proposto até decisão humana e separar duas perguntas claras para Gustavo: (a) confirmar que a primeira entrega local pode operar apenas com busca lexical (`RF-04`) enquanto `RF-08` é avaliada na Fase 4, e (b) decidir a disponibilidade da busca vetorial no piloto público somente após benchmark e validação de cotas.

3. **Esclarecimento sobre Demo Pública vs. Upload Privado (`RF-10` vs. `RF-11`)**
   - **Referências:** `docs/PROJECT.md:36,44`, `docs/REQUIREMENTS.md:16-17,39-40` (`RF-10`, `RF-11`), `docs/DECISIONS.md:13` (`D-007`).
   - **Esclarecimento (revisado após apontamento do Codex):** Reclassificado de bloqueante para esclarecimento importante antes da publicação pública (sem bloquear a fundação local), pois `PROJECT.md:44` não atribui upload à sessão anônima e `RF-10`/`RF-11`/`REQUIREMENTS.md:39` já apontam para essa separação.
   - **Proposta de ajuste:** Confirmar `D-007` com dois critérios verificáveis antes da Fase 5: (a) visitante anônimo pratica apenas na coleção autorizada e **não consegue enviar arquivo**; (b) usuário autenticado envia apenas dentro das cotas validadas.

4. **Validação prática da autoria de exercícios sem IA generativa (`RF-05`)**
   - **Referências:** `docs/PROJECT.md:24,40,45`, `docs/REQUIREMENTS.md:11` (`RF-05`), `docs/RESUMO.md:13`.
   - **Problema:** Sem geração automática de questões no MVP (`RF-14` é P2), a utilidade recorrente depende de questões de exemplo e da facilidade de criação pelo estudante. Porém, ampliar o MVP com importação em lote antes de validar o uso real pode adicionar escopo sem evidência.
   - **Proposta de ajuste:** Manter questões de exemplo e autoria simples no MVP (com atalho de criação a partir de trecho) e, na etapa com os 5 voluntários, medir tempo e ponto de abandono por etapa (criar questão, errar, reencontrar fonte, retomar revisão) sem coletar material privado, antes de decidir por importação em lote.

5. **Indefinição de identidade/autenticação no P0 local (`RF-01` vs. `REQUIREMENTS.md:46`)**
   - **Referências:** `docs/REQUIREMENTS.md:7,46` (`RF-01`), `docs/DECISIONS.md:20`, `docs/ROADMAP.md:8`, `docs/TEST_PLAN.md:16` (`CT-08`).
   - **Problema:** `RF-01` (P0) exige manter dados de usuários distintos separados, mas a autenticação segue indefinida.
   - **Proposta de ajuste:** Definir para a Fase 1 (desenvolvimento local) autenticação simples com biblioteca padrão gratuita, permitindo testar o isolamento de acesso (`CT-08`) desde o início.

6. **Critério objetivo para PDF textual, digitalizado e misto (`RF-02` / `CT-02`)**
   - **Referências:** `docs/REQUIREMENTS.md:8` (`RF-02`), `docs/TEST_PLAN.md:10` (`CT-02`).
   - **Problema:** `CT-02` admite rejeição ou estado explícito para PDF digitalizado sem texto, mas falta regra para PDFs mistos (diferenciar capa vazia de documento com texto apenas na capa e informar cobertura parcial).
   - **Proposta de ajuste:** Definir limiar objetivo de texto extraível por página na extração e explicitar na UI/estado quando houver cobertura parcial das páginas.

7. **Regra de revisão espaçada após 14 dias e corte de fuso horário (`DOMAIN.md:40`)**
   - **Referências:** `docs/DOMAIN.md:40`, `docs/REQUIREMENTS.md:13` (`RF-07`).
   - **Problema:** A sequência candidata (`1, 3, 7 e 14 dias`) não especifica o comportamento após acerto no intervalo de 14 dias nem o fuso de corte para o "dia seguinte" (ex.: erro registrado próximo da meia-noite).
   - **Proposta de ajuste:** Definir comportamento após 14 dias e padronizar armazenamento em UTC com fuso de corte explícito (ex.: `America/Sao_Paulo` no MVP), validando com cenário de erro próximo da meia-noite.

---

### Sugestão (melhorias de clareza, UX e validação)

8. **Link direto do Caderno de Erros para o Trecho de Origem (`RF-07`)**
   - **Referências:** `docs/REQUIREMENTS.md:13`, `docs/PROJECT.md:25-26`.
   - **Sugestão:** Tornar explícito em `RF-07` o acesso direto ao trecho de origem a partir da fila de revisão, quando a referência existir e estiver autorizada.

9. **Alinhamento entre `RF-12` (P1) e o fluxo principal de acompanhamento (`PROJECT.md:27`)**
   - **Referências:** `docs/PROJECT.md:27`, `docs/REQUIREMENTS.md:18`.
   - **Sugestão:** Garantir visão básica de acertos/erros e revisões pendentes já no P0 (`RF-07`), deixando métricas agregadas por assunto para `RF-12` (P1).

10. **Roteiro objetivo de observação com voluntários (`PROJECT.md:45-46`)**
    - **Referências:** `docs/PROJECT.md:45-46`.
    - **Sugestão:** Registrar roteiro enxuto de observação (sem telemetria paga ou coleta de material privado) separando dificuldade de autoria de dificuldade de navegação.

---

## 3. Resposta Direta à Revisão Independente do Codex (`d5167a9`)

- **Busca híbrida:** Aceita a correção. Retirada a equiparação entre `P1` e Fase 4; `RF-08` permanece como proposto até decisão separada de Gustavo sobre o mínimo local e a disponibilidade pública após benchmark/cotas.
- **Demonstração pública:** Aceito o ajuste. Rebaixado de bloqueante para esclarecimento importante antes da publicação, incorporando os dois critérios verificáveis sugeridos para visitante anônimo vs. usuário autenticado.
- **Preservação de versões e exclusão de fontes:** Incorporado o caso de conteúdo copiado em explicações e versões antigas de exercícios (`RF-05`, `CT-12`), diferenciando texto autoral, conteúdo copiado e referência.
- **Sugestões de produto (autoria com voluntários, PDF misto e fuso/meia-noite):** Incorporadas nos itens 4, 6 e 7 acima.

---

## 4. Questões Pendentes para Decisão Humana (Gustavo)

1. Qual política deve valer ao excluir um material privado citado em exercício (distinguindo **texto autoral**, **conteúdo copiado do material** e **referência**, inclusive em versões antigas)?
2. Confirma que a primeira entrega local pode iniciar apenas com busca lexical (`RF-04`), avaliando `RF-08` localmente na Fase 4 e decidindo sobre busca vetorial no piloto público somente após benchmark e cotas?
3. Confirma a separação em `D-007`: visitante anônimo pratica só na coleção pública (sem upload) e usuário autenticado envia arquivos apenas dentro das cotas validadas?
4. Qual política de retenção deve valer para sessões anônimas da demo pública (ex.: expiração em 24h/7 dias)?
5. Qual regra deve valer após acertos consecutivos além de 14 dias na fila de revisão e qual fuso horário de corte diário será adotado (testando erros próximos da meia-noite)?

---

## 5. O que NÃO foi validado nesta tarefa (`T-001`)

- **Arquitetura técnica, contratos JSON, mensageria/outbox e estratégia de testes:** ficam para a revisão técnica independente do **OpenAI Codex em `T-002`**.
- **Viabilidade de hospedagem gratuita, cotas de provedores e capacidade de RAM/CPU para embeddings locais:** ficam para **`T-004`**.
- **Nenhuma alteração foi feita em documentos normativos (`PROJECT.md`, `REQUIREMENTS.md`, `DOMAIN.md`, `ARCHITECTURE.md`, `DECISIONS.md`, `ROADMAP.md`), código ou dependências.**
