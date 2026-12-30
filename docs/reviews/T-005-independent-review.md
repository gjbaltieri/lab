# T-005 — Revisão Independente da Estrutura e Contratos v1

- **Data:** 30/12/2026
- **Tarefa:** `T-005` (Fase 1 — Contratos e estrutura)
- **Commit / Branch revisado:** `d5ff21d6892c8e13dcedc52f89c70b8e8cdb35ba` (`codex/t-005-contracts`, base `35d5477fa45b6635d6941e11aefb825ad8b93d18`)
- **Branch de revisão:** `gemini/t-005-independent-review`
- **Orçamento / Escopo:** R$ 0 preservado; nenhum código de serviço implementado; `T-006` não iniciada (`TODO`).

---

## 1. Subagentes Reais Acionados (Antigravity, somente leitura)

| Papel | Identificador (`conversationId`) | Escopo revisado | Síntese |
| --- | --- | --- | --- |
| **Tech Lead** | `915933a8-517a-4618-b9db-e81c7e10eedd` | Conformidade com `AGENTS.md`, `TASKS.md`, `CHANGELOG.md`, `.gitignore` e `HANDOFF.md`; consolidação final | **Aderente.** Escopo restrito a `contracts/`, `TASKS.md` em `IN_REVIEW`, `T-006` em `TODO` e transparência sobre CLI vs. desktop no `HANDOFF.md`. |
| **Software Architect** | `e18f86c1-e090-45c3-ba71-8443d196a643` | Separação `Study`/`Knowledge` (`D-004`), RabbitMQ/outbox (`D-005`), autorização (`D-010`), idempotência, exclusão multiversão (`D-011`) e evolução | **Base sólida, com 3 lacunas importantes:** transporte de sessão/`ownerId` em `authorizeCollection`, ausência de endpoint interno leve de revalidação de `Source` em `Knowledge` e rigidez de `additionalProperties: false` na `v1`. |
| **QA Engineer** | `19478c72-c6d4-4d65-bf3d-76c2c091dfc4` | Segurança/CSRF, `startDemo`/24h (`D-014`), testabilidade (`CT-01`..`CT-16`) e `Test-Contracts.ps1` | **Boa cobertura de CTs, com 4 pontos importantes:** `Test-Contracts.ps1` exige PowerShell 7.5+ (falha no PS 5.1 local), cobertura parcial, CSRF/`SameSite` não materializados nos OpenAPIs e regra de renovação de 24h ambígua na delegação. |

---

## 2. Evidências de Execução e Verificação

1. **Escopo do commit (`git show --stat d5ff21d`):** exatamente 8 arquivos (`contracts/README.md`, `contracts/Test-Contracts.ps1`, `contracts/http/v1/knowledge.openapi.json`, `contracts/http/v1/study.openapi.json`, `contracts/rabbitmq/v1/examples.json`, `contracts/rabbitmq/v1/message.schema.json`, `docs/HANDOFF.md`, `docs/TASKS.md`), `+1412 / -1` linhas.
2. **Execução do verificador (`contracts/Test-Contracts.ps1`):**
   - `powershell -ExecutionPolicy Bypass -File .../Test-Contracts.ps1`: **falhou (código 1)** com `ScriptRequiresUnmatchedPSVersion` (ambiente possui Windows PowerShell `5.1.26100.10248` e o script exige `#Requires -Version 7.5`).
   - `pwsh`: não encontrado no `PATH` (`C:\Program Files\PowerShell\7\pwsh.exe` inexistente).
   - *Limitação:* as validações semânticas do script PowerShell não puderam ser executadas neste ambiente local.
3. **Validação alternativa (`Python 3.15` — `json.load`):** os 4 arquivos JSON (`knowledge.openapi.json`, `study.openapi.json`, `examples.json`, `message.schema.json`) possuem **sintaxe JSON válida**.

---

## 3. Achados Concretos Classificados por Gravidade

### Bloqueantes
- **Nenhum** bloqueante de processo, orçamento (R$ 0) ou violação de escopo.

### Importantes (6)
1. **Verificador `Test-Contracts.ps1` não executável no ambiente local atual:** exige `#Requires -Version 7.5` (`contracts/Test-Contracts.ps1:1`, `contracts/README.md:71`), falhando no Windows PowerShell 5.1 sem `pwsh` instalado.
2. **Lacuna de identidade delegada, `ownerId` e renovação de 24h:** `authorizeCollection` (`contracts/http/v1/study.openapi.json:120-149`) retorna `204` vazio sem explicitar o transporte da sessão opaca na chamada interna nem devolver `ownerId` opaco para cotas/deduplicação no `Knowledge` (`contracts/README.md:36`); além disso, nem `authorizeCollection` nem `getSession` (`study.openapi.json:39-55`) explicitam a regra de renovação da janela de 24h (`D-014`).
3. **Ausência de endpoint interno leve em `Knowledge` para revalidação de `Source`:** `contracts/http/v1/knowledge.openapi.json` não define endpoint interno com `securityScheme: service`, forçando `Study` a depender de `getChunk` (cookie `session`, retorno de até 8000 caracteres — `contracts/README.md:31`).
4. **Proteção CSRF e `SameSite` não materializados nos OpenAPIs:** `contracts/README.md:28` prevê `SameSite` e proteção CSRF nas mutações, mas `study.openapi.json` (`L20-24`, `L436`) e `knowledge.openapi.json` (`L206`) não especificam o valor de `SameSite` (`Lax`/`Strict`) nem header/token CSRF ou validação de `Origin`.
5. **Esquemas fechados (`additionalProperties: false`) + `schemaVersion: 1` rígido:** em `contracts/rabbitmq/v1/message.schema.json` e `knowledge.openapi.json` (`Material`), impede adicionar campos opcionais compatíveis dentro da `v1` (como metadados de embeddings na Fase 4 — `contracts/README.md:69`).
6. **Cobertura estática parcial em `Test-Contracts.ps1`:** valida apenas `Material` e `Exercise` (com injeção manual de `Source`), não testa `sourceStatus='NONE'`, verifica apenas `403`/`503` (omitindo `400`, `401`, `404`, `409`, `413`/`415`/`422`, `429`), não compara `Error` entre os dois OpenAPIs e não valida topologia RabbitMQ.

### Sugestões (5)
1. Garantir bloqueio explícito de `/study/v1/internal/*` no proxy/gateway ou listener separado na `T-006` (`study.openapi.json:8,120-150`).
2. Definir que `getExerciseForEdit` (`study.openapi.json:398-432`) omite `source` se o material vinculado foi excluído (`D-011`).
3. Declarar header opcional `Retry-After` em `Error429` e `Error503` (`contracts/README.md:48`).
4. Documentar `Set-Cookie` de limpeza/expiração em `endSession` (`DELETE /session`, `study.openapi.json:56-69`).
5. Prever `409` em `createExercise` caso `source` aponte para material em `DELETING` (`study.openapi.json:170-188`).

---

## 4. Recomendação para Gustavo

**Recomendo pedir ajustes pontuais em `codex/t-005-contracts` antes do aceite e merge na `main`**, cobrindo os **4 itens** abaixo (ou, alternativamente, registrá-los como pré-requisitos obrigatórios no início da `T-006` caso você opte por aprovar com ressalvas):
1. Explicitar o transporte da sessão na chamada `authorizeCollection`, o retorno de `ownerId` opaco para cotas/deduplicação e a regra exata de renovação de 24h entre `authorizeCollection` e `getSession`.
2. Adicionar endpoint interno leve (com `securityScheme: service`) em `knowledge.openapi.json` para revalidação de `Source` pelo `Study`.
3. Materializar `SameSite` e o mecanismo de proteção CSRF/`Origin` nas mutações dos OpenAPIs.
4. Compatibilizar o verificador de contratos com o ambiente local (ou explicitar `pwsh` 7.5+ como pré-requisito da `T-006`).
