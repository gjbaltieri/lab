#Requires -Version 5.1
$ErrorActionPreference = 'Stop'

& python -B "$PSScriptRoot/check_contracts.py"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

if ($PSVersionTable.PSVersion -lt [version]'7.5') {
    Write-Warning 'Validacao parcial. Os testes adicionais com Test-Json exigem PowerShell 7.5 ou superior.'
    return
}

function Assert-Contract($condition, $message) {
    if (-not $condition) { throw $message }
}

function Assert-Payload($schema, $payload, $expected) {
    $json = ConvertTo-Json -InputObject $payload -Depth 50 -Compress
    $valid = Test-Json -Json $json -Schema $schema -ErrorAction SilentlyContinue
    Assert-Contract ($valid -eq $expected) "Validade esperada: $expected. Exemplo: $json"
}

$schema = Get-Content -Raw -Encoding UTF8 -LiteralPath "$PSScriptRoot/rabbitmq/v1/message.schema.json"
$examples = Get-Content -Raw -Encoding UTF8 -LiteralPath "$PSScriptRoot/rabbitmq/v1/examples.json" | ConvertFrom-Json -DateKind String -AsHashtable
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
'RabbitMQ: 5 exemplos validos e 30 variacoes invalidas.'

foreach ($service in 'knowledge','study') {
    $raw = Get-Content -Raw -Encoding UTF8 -LiteralPath "$PSScriptRoot/http/v1/$service.openapi.json"
    $doc = ConvertFrom-Json $raw -AsHashtable -DateKind String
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
        $source = @{materialId=$id; versionId=$id; chunkId=$id}
        $item.source = $source
        Assert-Payload $schema $item $true
        $item.Remove('source')
        foreach ($status in 'UNAVAILABLE','NONE') {
            $item.sourceStatus = $status
            Assert-Payload $schema $item $true
            $item.source = $source
            Assert-Payload $schema $item $false
            $item.Remove('source')
        }
    }
}
'HTTP: 5 exemplos validos e 5 invalidos de Material e Exercise.'
