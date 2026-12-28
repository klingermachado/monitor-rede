$ErrorActionPreference = 'Stop'
$destino = Join-Path $env:ProgramFiles 'MonitorRede'
$dados = Join-Path $env:ProgramData 'MonitorRede'

function Encerrar-Monitor {
  $sinal = Join-Path $dados 'encerrar'
  $rodando = { Get-Process MonitorRede -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$destino\*" } }
  if ((& $rodando) -and (Test-Path $dados)) {
    New-Item -ItemType File -Path $sinal -Force | Out-Null
    foreach ($i in 1..40) { if (-not (& $rodando)) { break }; Start-Sleep -Milliseconds 500 }
  }
  Stop-ScheduledTask -TaskName 'MonitorRede' -ErrorAction SilentlyContinue
  & $rodando | Stop-Process -Force
  Remove-Item $sinal -Force -ErrorAction SilentlyContinue
  Start-Sleep -Seconds 1
}

Encerrar-Monitor
Unregister-ScheduledTask -TaskName 'MonitorRede' -Confirm:$false -ErrorAction SilentlyContinue
Get-NetFirewallRule -Name 'MonitorRede' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
if (Test-Path $destino) { Remove-Item $destino -Recurse -Force }
Write-Host "Monitor removido. O histórico continua em $env:ProgramData\MonitorRede. Apague a pasta se não precisar dele."
