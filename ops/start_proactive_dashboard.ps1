$dashboardRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$pythonPath = (Resolve-Path -LiteralPath (Join-Path $dashboardRoot '.venv\Scripts\python.exe')).Path
$existing = Get-NetTCPConnection -LocalAddress '127.0.0.1' -LocalPort 8787 -State Listen -ErrorAction SilentlyContinue
if ($existing) {
    Write-Output 'Дашборд уже доступен: http://127.0.0.1:8787/'
    exit 0
}
$outputPath = Join-Path $dashboardRoot 'proactive_dashboard\dashboard.stdout.log'
$errorPath = Join-Path $dashboardRoot 'proactive_dashboard\dashboard.stderr.log'
$dashboardProcess = Start-Process -FilePath $pythonPath -ArgumentList '-X','utf8','-m','proactive_dashboard.server','--port','8787' -WorkingDirectory $dashboardRoot -WindowStyle Hidden -RedirectStandardOutput $outputPath -RedirectStandardError $errorPath -PassThru
Write-Output "Дашборд запущен: http://127.0.0.1:8787/ (PID $($dashboardProcess.Id))"
