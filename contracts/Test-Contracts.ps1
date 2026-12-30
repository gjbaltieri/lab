#Requires -Version 7.5
# Verificação estática da proposta. Não acessa serviços nem grava arquivos.
$ErrorActionPreference = 'Stop'

function Assert-Contract($condition, $message) {
    if (-not $condition) { throw $message }
}

function Assert-Payload($schema, $payload, $expected) {
    $json = ConvertTo-Json -InputObject $payload -Depth 50 -Compress
    $valid = Test-Json -Json $json -Schema $schema -ErrorAction SilentlyContinue
    Assert-Contract ($valid -eq $expected) "Validade esperada: $expected. Exemplo: $json"
}

$schema = Get-Content -Raw "$PSScriptRoot/rabbitmq/v1/message.schema.json"
$examples = Get-Content -Raw "$PSScriptRoot/rabbitmq/v1/examples.json" | ConvertFrom-Json -DateKind String -AsHashtable
$types = (ConvertFrom-Json $schema).oneOf.properties.type.const
Assert-Contract ($types.Count -eq 5 -and $examples.Count -eq 5) 'Esperadas cinco mensagens'
foreach ($type in $types) {
    $matchesForType = @($examples | Where-Object { $_.type -ceq $type })
    Assert-Contract ($matchesForType.Count -eq 1) "Verificar exemplos de $type"
    $event = $matchesForType[0]
    Assert-Payload $schema $event $true
    Assert-Contract ($event.aggregate.materialId -ceq $event.payload.materialId) "Material divergente em $type"
    foreach ($field in 'schemaVersion','type','occurredAt','eventId') {
        $bad = $event.Clone()
        $bad[$field] = if ($field -eq 'schemaVersion') { 2 } else { 'invalid' }
        Assert-Payload $schema $bad $false
    }
    $bad = $event.Clone()
    $bad.payload = $event.payload.Clone()
    $bad.payload.text = 'extra'
    Assert-Payload $schema $bad $false
    $bad.payload.Remove('text')
    $bad.payload.Remove('versionId')
    Assert-Payload $schema $bad $false
}
'RabbitMQ: 5 exemplos válidos e 30 variações inválidas.'

$operations = @{}
foreach ($service in 'knowledge','study') {
    $raw = Get-Content -Raw "$PSScriptRoot/http/v1/$service.openapi.json"
    $doc = ConvertFrom-Json $raw -AsHashtable -DateKind String
    foreach ($scheme in $doc.components.securitySchemes.Values) {
        if ($scheme.Contains('description')) {
            Assert-Contract ($scheme.description -is [string]) 'Descrição de segurança inválida'
        }
    }
    $schemas = $doc.components.schemas
    $id = '00000000-0000-4000-8000-000000000001'
    if ($service -eq 'knowledge') {
        $schema = ConvertTo-Json $schemas.Material -Depth 50
        $item = @{materialId=$id; versionId=$id; name='Exemplo'; status='READY'
                  embeddingStatus='FAILED'; coverage='PARTIAL'; pagesWithoutText=@(2)}
        Assert-Payload $schema $item $true
        $item.pagesWithoutText = @()
        Assert-Payload $schema $item $false
        $item.coverage = 'UNKNOWN'
        $item.status = 'FAILED'
        Assert-Payload $schema $item $false
        $item.errorCode = 'INVALID_DOCUMENT'
        Assert-Payload $schema $item $true
    } else {
        $exercise = ConvertFrom-Json (ConvertTo-Json $schemas.Exercise -Depth 50) -AsHashtable
        $exercise.properties.source = $schemas.Source
        $schema = ConvertTo-Json $exercise -Depth 50
        $item = @{exerciseId=$id; exerciseVersionId=$id; prompt='Exemplo'; topic='Estudo'; sourceStatus='AVAILABLE'}
        Assert-Payload $schema $item $false
        $item.source = @{materialId=$id; versionId=$id; chunkId=$id}
        Assert-Payload $schema $item $true
        $item.sourceStatus = 'UNAVAILABLE'
        Assert-Payload $schema $item $false
        $item.Remove('source')
        Assert-Payload $schema $item $true
    }
    Assert-Contract ($doc.openapi -eq '3.1.0' -and $doc.servers[0].url -eq "/$service/v1") "Versão de $service"
    Assert-Contract ($doc.security[0].Contains('session')) "Sessão ausente em $service"
    foreach ($ref in [regex]::Matches($raw, '"\$ref"\s*:\s*"([^"]+)"')) {
        $target = $ref.Groups[1].Value
        Assert-Contract ($target -cmatch '^#/components/(schemas|responses)/(\w+)$') "Referência inesperada $target"
        Assert-Contract ($doc.components[$Matches[1]].Contains($Matches[2])) "Referência ausente $target"
    }
    foreach ($path in $doc.paths.Keys) {
        foreach ($operation in $doc.paths[$path].Values) {
            $name = $operation.operationId
            Assert-Contract ($name -and !$operations.Contains($name)) "Operação ausente ou duplicada em $path"
            $operations[$name] = $operation
            foreach ($param in [regex]::Matches($path, '\{(\w+)\}')) {
                $key = $param.Groups[1].Value
                $found = @($operation.parameters | Where-Object { $_.name -ceq $key -and $_.in -eq 'path' -and $_.required })
                Assert-Contract ($found.Count -eq 1) "Parâmetro $key em $path"
            }
            if ($operation.Contains('security')) {
                Assert-Contract ($name -in 'startDemo','authorizeCollection') "Exceção de segurança em $name"
            }
            Assert-Contract ($operation.responses.Contains('403') -and $operation.responses.Contains('503')) "Falhas de $name"
        }
    }
}
$internal = $operations.authorizeCollection.security
Assert-Contract ($internal.Count -eq 1 -and $internal[0].Contains('service')) 'Autorização interna'
Assert-Contract ($operations.startDemo.Contains('security') -and $operations.startDemo.security.Count -eq 0) 'Início da demo'
Assert-Contract ($operations.Count -eq 22) 'Verificar operações v1'
Assert-Contract ($operations.uploadMaterial.responses['202'].headers.Location.required) 'Location ausente'
Assert-Contract ($operations.submitAttempt.responses.Contains('409')) 'Conflito de idempotência'
$keyHeader = @($operations.submitAttempt.parameters | Where-Object { $_.name -eq 'Idempotency-Key' -and $_.required -and $_.in -eq 'header' })
Assert-Contract ($keyHeader.Count -eq 1) 'Chave de idempotência ausente'
"HTTP: $($operations.Count) operações verificadas, 4 exemplos válidos e 4 inválidos."
