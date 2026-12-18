param(
    [string]$PollTaskName = "Codex KiT Shadow Pilot Poll",
    [string]$ReportTaskName = "Codex KiT Shadow Pilot Daily 19"
)

$ErrorActionPreference = "Stop"
$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$pythonPath = Join-Path $projectRoot '.venv\Scripts\pythonw.exe'
if (-not (Test-Path -LiteralPath $pythonPath -PathType Leaf)) {
    throw "Project Python environment was not found"
}
$userName = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $userName -LogonType Interactive -RunLevel Limited

$pollAction = New-ScheduledTaskAction -Execute $pythonPath -Argument '-m proactive_shadow.monitor' -WorkingDirectory $projectRoot
$pollTrigger = New-ScheduledTaskTrigger -Daily -At '00:00'
$pollTrigger.Repetition = New-CimInstance -ClassName MSFT_TaskRepetitionPattern `
    -Namespace Root/Microsoft/Windows/TaskScheduler -ClientOnly `
    -Property @{Interval='PT10M'; Duration='PT23H59M'; StopAtDurationEnd=$false}
$pollSettings = New-ScheduledTaskSettingsSet -Hidden -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 9) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $PollTaskName -Action $pollAction -Trigger $pollTrigger `
    -Settings $pollSettings -Principal $principal `
    -Description 'Every 10 minutes reads KiT, records alerts, and delivers new events when delivery is enabled.' `
    -Force | Out-Null

$reportAction = New-ScheduledTaskAction -Execute $pythonPath -Argument '-m proactive_shadow.daily_report' -WorkingDirectory $projectRoot
$reportTrigger = New-ScheduledTaskTrigger -Daily -At '19:00'
$reportSettings = New-ScheduledTaskSettingsSet -Hidden -StartWhenAvailable -WakeToRun `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 3) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $ReportTaskName -Action $reportAction -Trigger $reportTrigger `
    -Settings $reportSettings -Principal $principal `
    -Description 'At 19:00 Moscow time sends one observation summary to the owner personal Telegram chat only.' `
    -Force | Out-Null

Get-ScheduledTask -TaskName $PollTaskName,$ReportTaskName |
    Select-Object TaskName,State | Format-Table -AutoSize
