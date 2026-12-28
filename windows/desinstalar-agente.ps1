$ErrorActionPreference = 'Stop'
Stop-ScheduledTask -TaskName 'AgenteRede' -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName 'AgenteRede' -Confirm:$false -ErrorAction SilentlyContinue
Get-Process AgenteRede -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 1
$destino = Join-Path $env:ProgramFiles 'AgenteRede'
if (Test-Path $destino) { Remove-Item $destino -Recurse -Force }
Write-Host 'Agente removido. No portal, remova também a chave deste computador.'
