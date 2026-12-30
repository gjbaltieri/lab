# Relatório de Revisão Crítica de Produto e Escopo — T-001

- **Tarefa:** `T-001` (Fase 0 — Descoberta)
- **Responsável:** Gemini / Antigravity
- **Data:** 30/12/2026
- **Branch:** `gemini/t-001-review` (base `main` em `c54b0e6`)
- **Escopo:** Revisão crítica de produto, utilidade, diferenciação, demo pública, custo R$ 0, privacidade e adequação do MVP, sem editar documentos normativos, sem instalar dependências e sem implementar código.

---

## 1. Avaliação Geral do Produto

A proposta do **GapLab** (`docs/PROJECT.md`, `docs/RESUMO.md`) ataca um problema real e recorrente de estudantes: a desconexão entre **ler/acumular materiais**, **praticar exercícios** e **revisar os próprios erros com retorno rápido à fonte original**. O ciclo `material → exercício → erro → fonte → revisão` (`docs/PROJECT.md:31`) é um recorte claro, honesto (não promete exclusividade nem diagnóstico cognitivo infalível) e viável sem depender de IA generativa paga (`D-001`, `D-006`).

Contudo, há **contradições entre prioridade e roadmap**, **indefinições com impacto direto em custo R$ 0 e privacidade** e **pontos de atrito de uso** que precisam de decisão humana antes da Fase 1.

---

## 2. Achados Classificados por Gravidade

### Bloqueante (exige decisão de Gustavo antes da Fase 1 / Piloto)

1. **Contradição e indefinição sobre uploads na Demo Pública vs. Privacidade e Custo R$ 0**
   - **Referências:** `docs/PROJECT.md:36,44`, `docs/REQUIREMENTS.md:16-17,39-40` (`RF-10`, `RF-11`).
   - **Problema:** `PROJECT.md:44` propõe um cenário com *"um material público de exemplo e um material permitido fornecido pelo usuário"*, enquanto `REQUIREMENTS.md:39` restringe *"uploads privados somente após autenticação e validação da capacidade de hospedagem"* e `RF-10` prevê demo pública sem cadastro. Não está definido se a demo pública (`RF-10`) permite apenas praticar com a coleção de exemplo (sem upload) ou se aceitará upload anônimo temporário.
   - **Risco:** Upload anônimo sem autenticação e sem política de retenção definida (`REQUIREMENTS.md:40`) abre brecha para abuso de armazenamento/CPU em infraestrutura gratuita (R$ 0) e risco de exposição/retenção indevida de arquivos privados.
   - **Proposta de ajuste:** Definir explicitamente na `D-007` / `RF-10` que a **demo pública (sem cadastro) é restrita a coleções públicas de exemplo + sessões de prática isoladas**, reservando upload de materiais exclusivamente ao **piloto privado autenticado (`RF-11`)**.

2. **Indefinição da política de exclusão de fontes privadas citadas em exercícios (`RF-09` / `DOMAIN.md:41,46`)**
   - **Referências:** `docs/REQUIREMENTS.md:15` (`RF-09`), `docs/DOMAIN.md:41,46`.
   - **Problema:** `DOMAIN.md:41` proíbe reter trechos privados após exclusão do material, mas `DOMAIN.md:46` deixa em aberto o que ocorre com o texto/enunciado de exercícios que citavam aquela fonte.
   - **Proposta de ajuste:** Aprovar regra simples para o MVP: ao excluir o material, manter o exercício e o histórico de tentativas do usuário **sem trechos do material**, exibindo a referência como `"fonte removida/indisponível"`.

---

### Importante (impacta escopo do MVP, usabilidade e coerência documental)

3. **Contradição de prioridade da Busca Híbrida (`RF-08` como P0 vs. `ROADMAP.md` na Fase 4)**
   - **Referências:** `docs/REQUIREMENTS.md:14` (`RF-08`), `docs/ROADMAP.md:9,11,17`, `docs/ARCHITECTURE.md:80`.
   - **Problema:** `REQUIREMENTS.md` marca `RF-08` (embeddings multilíngues locais + busca híbrida) como **P0**, mas `ROADMAP.md` coloca embeddings na **Fase 4** e recomenda construir primeiro a jornada útil sem IA (`ROADMAP.md:17`). Além disso, `ARCHITECTURE.md:80` alerta que um worker Python com modelos locais pode não caber em hospedagem gratuita.
   - **Proposta de ajuste:** Reclassificar a etapa vetorial/híbrida (`RF-08`) para **P1** (mantendo a busca lexical PostgreSQL `RF-04` como **P0** obrigatório). Isso reduz o risco do MVP e alinha `REQUIREMENTS.md` com `ROADMAP.md`.

4. **Atrito na criação de exercícios sem IA generativa (`RF-05`)**
   - **Referências:** `docs/PROJECT.md:24,40`, `docs/REQUIREMENTS.md:11` (`RF-05`), `docs/RESUMO.md:13`.
   - **Problema:** Sem geração automática de questões no MVP (`RF-14` é P2), o valor real para o estudante depende de ter exercícios prontos na coleção de exemplo e de conseguir criar os próprios exercícios com baixo atrito. O fluxo atual não especifica facilidades práticas de autoria.
   - **Proposta de ajuste:** Prever no escopo P0/P1: (a) pacote inicial de questões verificáveis na coleção de exemplo, (b) atalho na UI para *"Criar exercício a partir deste trecho"* já preenchendo a referência da página/seção, e (c) importação simples em lote (JSON/Markdown estruturado) para evitar cadastro manual repetitivo.

5. **Indefinição de identidade/autenticação no P0 local (`RF-01` vs. `REQUIREMENTS.md:46`)**
   - **Referências:** `docs/REQUIREMENTS.md:7,46` (`RF-01`), `docs/DECISIONS.md:20`, `docs/ROADMAP.md:8`.
   - **Problema:** `RF-01` (P0) exige manter dados de usuários distintos separados, mas a autenticação segue indefinida.
   - **Proposta de ajuste:** Definir formalmente para a Fase 1 (desenvolvimento local) uma autenticação simples com biblioteca padrão gratuita (sem criar provedor próprio complexo), deixando claro o modelo de sessão usado nos testes de isolamento (`CT-08`).

6. **Critério objetivo para PDF textual vs. PDF digitalizado/misto (`RF-02` / `CT-02`)**
   - **Referências:** `docs/REQUIREMENTS.md:8` (`RF-02`), `docs/TEST_PLAN.md:10` (`CT-02`).
   - **Problema:** `RF-02` rejeita PDF digitalizado sem texto, mas não define o critério para PDFs mistos ou com pouquíssimo texto extraível (ex.: capa em texto e 40 páginas escaneadas).
   - **Proposta de ajuste:** Definir um limiar objetivo de validação na extração (ex.: mínimo de caracteres extraíveis por página ou aviso explícito de páginas sem texto).

7. **Regra de revisão espaçada incompleta no limite superior e fuso horário (`DOMAIN.md:40`)**
   - **Referências:** `docs/DOMAIN.md:40`, `docs/REQUIREMENTS.md:13` (`RF-07`).
   - **Problema:** A sequência candidata (`1, 3, 7 e 14 dias`) não especifica o comportamento após o acerto no intervalo de 14 dias (mantém 14 dias? pausa/consolida?) nem define qual fuso horário rege o cálculo do "dia seguinte".
   - **Proposta de ajuste:** Definir explicitamente se após 14 dias o item permanece em revisão periódica de 14 dias (ou 30 dias) e padronizar armazenamento em UTC com exibição/corte diário no fuso do usuário (ou `America/Sao_Paulo` no MVP).

---

### Sugestão (melhorias de clareza, UX e validação com usuários)

8. **Link direto do Caderno de Erros para o Trecho de Origem (`RF-07`)**
   - **Referências:** `docs/REQUIREMENTS.md:13`, `docs/PROJECT.md:25-26`.
   - **Sugestão:** Tornar explícito no critério de aceitação de `RF-07` que cada item na fila de revisão/caderno de erros exibe o link direto para abrir a fonte (página/seção) do material vinculado.

9. **Alinhamento entre `RF-12` (P1) e o fluxo principal de acompanhamento (`PROJECT.md:27`)**
   - **Referências:** `docs/PROJECT.md:27`, `docs/REQUIREMENTS.md:18`.
   - **Sugestão:** Garantir que a visão básica de acertos/erros e revisões pendentes já exista de forma simples no P0 (dentro de `RF-07`), deixando métricas agregadas por assunto para `RF-12` (P1).

10. **Critério mensurável para a meta dos 5 voluntários (`PROJECT.md:45-46`)**
    - **Referências:** `docs/PROJECT.md:45-46`.
    - **Sugestão:** Registrar um roteiro enxuto de teste de uso (sem telemetria paga ou invasiva) para coletar os principais pontos de atrito com os voluntários na Fase 5.

---

## 3. Questões Pendentes para Decisão Humana (Gustavo)

1. A **demo pública (`RF-10`)** será exclusivamente com coleção de exemplo (sem upload), deixando upload privado apenas para usuários autenticados (`RF-11`)?
2. Concorda em reclassificar a **busca vetorial/híbrida (`RF-08`)** de **P0** para **P1** (Fase 4), garantindo que o MVP P0 entregue todo o ciclo com busca lexical PostgreSQL?
3. Aprova a regra de exclusão de material mantendo o exercício com referência marcada como `"indisponível"` (sem reter trechos privados)?
4. Qual política de retenção deve valer para sessões anônimas da demo pública (ex.: expiração em 24h/7 dias)?
5. Qual regra deve ser adotada após acertos consecutivos além de 14 dias na fila de revisão?

---

## 4. O que NÃO foi validado nesta tarefa (`T-001`)

- **Arquitetura técnica, contratos JSON, mensageria/outbox e estratégia de testes:** ficam para a revisão técnica independente do **OpenAI Codex em `T-002`**.
- **Viabilidade de hospedagem gratuita, cotas de provedores e capacidade de RAM/CPU para embeddings locais:** ficam para **`T-004`**.
- **Nenhuma alteração foi feita em documentos normativos (`PROJECT.md`, `REQUIREMENTS.md`, `DOMAIN.md`, `ARCHITECTURE.md`, `DECISIONS.md`, `ROADMAP.md`), código ou dependências.**
