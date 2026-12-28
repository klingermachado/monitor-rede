$ErrorActionPreference = 'Stop'
$origem = Join-Path $PSScriptRoot 'AgenteRede'
$config = Join-Path $PSScriptRoot 'agente.json'
$destino = Join-Path $env:ProgramFiles 'AgenteRede'
$tarefa = 'AgenteRede'

if (-not (Test-Path (Join-Path $origem 'AgenteRede.exe'))) { throw 'Extraia o arquivo .zip inteiro antes de instalar.' }
if (-not (Test-Path $config)) { throw 'Falta o arquivo agente.json. Gere no portal, em Computadores, e coloque nesta pasta.' }

Stop-ScheduledTask -TaskName $tarefa -ErrorAction SilentlyContinue
Get-Process AgenteRede, agente-rede -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 1
$antigo = Join-Path $env:ProgramData 'AgenteRede'
if (Test-Path $antigo) { Remove-Item $antigo -Recurse -Force }
if (Test-Path $destino) { Remove-Item $destino -Recurse -Force }
Copy-Item $origem $destino -Recurse
$copia = Join-Path $destino 'agente.json'
Copy-Item $config $copia
& icacls.exe $copia /inheritance:r /grant:r '*S-1-5-18:F' '*S-1-5-32-544:F' /Q | Out-Null
if ($LASTEXITCODE) { throw 'Não foi possível proteger o arquivo de configuração.' }

& auditpol.exe /set '/subcategory:{0CCE9215-69AE-11D9-BED3-505054503030}' /success:enable /failure:enable | Out-Null
if ($LASTEXITCODE) { Write-Host 'Aviso: o Windows não liberou o registro de logins. O alerta de senhas erradas não vai funcionar.' }

$acao = New-ScheduledTaskAction -Execute (Join-Path $destino 'AgenteRede.exe') -WorkingDirectory $destino
$gatilho = New-ScheduledTaskTrigger -AtStartup
$conta = New-ScheduledTaskPrincipal -UserId 'S-1-5-18' -LogonType ServiceAccount -RunLevel Highest
$opcoes = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 10 -RestartInterval (New-TimeSpan -Minutes 1) -StartWhenAvailable
Register-ScheduledTask -TaskName $tarefa -Action $acao -Trigger $gatilho -Principal $conta -Settings $opcoes -Force | Out-Null
Start-ScheduledTask -TaskName $tarefa
Start-Sleep -Seconds 3
if ((Get-ScheduledTask -TaskName $tarefa).State -ne 'Running') { throw 'O agente foi instalado, mas não ficou em execução. Gere outro agente.json no portal.' }
Write-Host 'Agente instalado. O computador aparece no portal em alguns segundos. Apague o agente.json desta pasta.'
