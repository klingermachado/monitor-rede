$ErrorActionPreference = 'Stop'
$origem = Join-Path $PSScriptRoot 'MonitorRede'
$destino = Join-Path $env:ProgramFiles 'MonitorRede'
$dados = Join-Path $env:ProgramData 'MonitorRede'
$tarefa = 'MonitorRede'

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

if (-not (Test-Path (Join-Path $origem 'MonitorRede.exe'))) { throw 'Extraia o arquivo .zip inteiro antes de instalar.' }

Encerrar-Monitor
if (Test-Path $destino) { Remove-Item $destino -Recurse -Force }
Copy-Item $origem $destino -Recurse

New-Item -ItemType Directory -Path $dados -Force | Out-Null
& icacls.exe $dados /setowner '*S-1-5-32-544' /T /C /Q | Out-Null
& icacls.exe $dados /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' /Q | Out-Null
if ($LASTEXITCODE) { throw 'Não foi possível proteger a pasta de dados.' }

$acao = New-ScheduledTaskAction -Execute (Join-Path $destino 'MonitorRede.exe') -Argument '--sem-navegador' -WorkingDirectory $destino
$gatilho = New-ScheduledTaskTrigger -AtStartup
$conta = New-ScheduledTaskPrincipal -UserId 'S-1-5-18' -LogonType ServiceAccount -RunLevel Highest
$opcoes = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 10 -RestartInterval (New-TimeSpan -Minutes 1) -StartWhenAvailable
Register-ScheduledTask -TaskName $tarefa -Action $acao -Trigger $gatilho -Principal $conta -Settings $opcoes -Force | Out-Null

Get-NetFirewallRule -Name 'MonitorRede' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -Name 'MonitorRede' -DisplayName 'Monitor de Rede' -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8443 -RemoteAddress LocalSubnet -Program (Join-Path $destino 'MonitorRede.exe') | Out-Null

Start-ScheduledTask -TaskName $tarefa
$pronto = $false
foreach ($i in 1..40) {
  Start-Sleep -Seconds 1
  try { Invoke-WebRequest 'http://127.0.0.1:8080/' -UseBasicParsing -TimeoutSec 2 | Out-Null; $pronto = $true; break } catch { }
}
if (-not $pronto) { throw "O monitor foi instalado, mas não respondeu. Veja $dados\monitor.log." }
Write-Host 'Monitor instalado. Ele liga junto com o computador.'
if (-not $env:CI) { Start-Process 'http://127.0.0.1:8080/' }
