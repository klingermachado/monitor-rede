$ErrorActionPreference = 'Stop'
$destino = Join-Path $env:ProgramFiles 'MonitorRede'
Stop-ScheduledTask -TaskName 'MonitorRede' -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName 'MonitorRede' -Confirm:$false -ErrorAction SilentlyContinue
Get-Process MonitorRede -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$destino\*" } | Stop-Process -Force
Get-NetFirewallRule -Name 'MonitorRede' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
Start-Sleep -Seconds 1
if (Test-Path $destino) { Remove-Item $destino -Recurse -Force }
Write-Host "Monitor removido. O histórico continua em $env:ProgramData\MonitorRede. Apague a pasta se não precisar dele."
