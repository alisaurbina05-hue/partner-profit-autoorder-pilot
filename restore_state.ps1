$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$source = Join-Path $root 'migration_state\shadow_pilot.sqlite3'
$target = Join-Path $root 'proactive_dashboard\data\shadow_pilot.sqlite3'
if (Test-Path -LiteralPath $target) { throw "Состояние уже существует: $target" }
New-Item -ItemType Directory -Path (Split-Path -Parent $target) -Force | Out-Null
Copy-Item -LiteralPath $source -Destination $target

$igorSource = Join-Path $root 'migration_state'
$igorTarget = Join-Path $env:LOCALAPPDATA 'CodexBusinessIntegrations\KiTIgorAlerts'
foreach ($item in @(@('igor_state.json', 'state.json'), @('igor_events.jsonl', 'events.jsonl'))) {
    $from = Join-Path $igorSource $item[0]
    $to = Join-Path $igorTarget $item[1]
    if (Test-Path -LiteralPath $from) {
        if (Test-Path -LiteralPath $to) { throw "Состояние уже существует: $to" }
        New-Item -ItemType Directory -Path $igorTarget -Force | Out-Null
        Copy-Item -LiteralPath $from -Destination $to
    }
}
Write-Output 'Операционное состояние восстановлено. Задачи расписания пока не запускайте.'
