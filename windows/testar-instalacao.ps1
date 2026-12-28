$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$raiz = Join-Path $env:RUNNER_TEMP 'instalacao'
Expand-Archive MonitorRede-windows.zip "$raiz\monitor"
Expand-Archive AgenteRede-windows.zip "$raiz\agente"
$portal = 'http://127.0.0.1:8080'

function Pedir($metodo, $rota, $corpo) {
  $p = @{ Method = $metodo; Uri = "$portal$rota"; WebSession = $script:sessao; Headers = @{ 'X-Monitor' = '1' } }
  if ($metodo -ne 'Get') { $p.Body = ($corpo | ConvertTo-Json -Compress); $p.ContentType = 'application/json' }
  Invoke-RestMethod @p
}

function Conferir($etapa) {
  $agora = @{}
  foreach ($d in (Pedir Get '/api/estado').dispositivos) { $agora[$d.id] = $d }
  $faltam = @($script:antes | Where-Object { -not $agora.ContainsKey($_.id) } | ForEach-Object { "$($_.nome) [$($_.id)]" })
  if ($faltam) { throw "$etapa perdeu: $($faltam -join ', ')" }
  if ($agora[$script:marcado].apelido -ne 'Aparelho marcado') { throw "$etapa perdeu o nome dado ao aparelho." }
  Write-Host "$etapa manteve $($script:antes.Count) aparelho(s)."
}

function Marcar {
  $script:antes = @((Pedir Get '/api/estado').dispositivos)
  if (-not $script:antes) { throw 'Nenhum aparelho para conferir.' }
}

try {
  & "$raiz\monitor\instalar-monitor.ps1"
  $script:sessao = New-Object Microsoft.PowerShell.Commands.WebRequestSession
  Pedir Post '/api/configurar' @{ senha = 'senha-de-teste-123'; perfil = 'empresa'; nome_rede = 'Teste' } | Out-Null
  Pedir Post '/api/ajustes' @{ acesso_rede = $true } | Out-Null
  $config = Pedir Post '/api/agentes' @{ nome = 'Teste' }
  [IO.File]::WriteAllText("$raiz\agente\agente.json", ($config | ConvertTo-Json))
  & "$raiz\agente\instalar-agente.ps1"

  $visto = $false
  foreach ($i in 1..30) {
    Start-Sleep -Seconds 2
    if ((Pedir Get '/api/agentes').agentes[0].online) { $visto = $true; break }
  }
  if (-not $visto) { throw 'O agente instalado não apareceu no portal.' }

  foreach ($tarefa in 'MonitorRede', 'AgenteRede') {
    $s = (Get-ScheduledTask $tarefa).Settings
    if ($s.ExecutionTimeLimit -ne 'PT0S' -or $s.StopIfGoingOnBatteries -or $s.DisallowStartIfOnBatteries) { throw "Tarefa $tarefa com limite indevido." }
  }
  foreach ($caminho in "$env:ProgramData\MonitorRede", "$env:ProgramFiles\AgenteRede\agente.json") {
    $outros = (Get-Acl $caminho).Access | Where-Object { $_.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value -notin 'S-1-5-18', 'S-1-5-32-544' }
    if ($outros) { throw "$caminho pode ser lido por outros usuários." }
  }

  Marcar
  $script:marcado = $antes[0].id
  Pedir Post "/api/dispositivos/$([Uri]::EscapeDataString($marcado))" @{ apelido = 'Aparelho marcado' } | Out-Null

  Marcar
  & "$raiz\monitor\instalar-monitor.ps1"
  Conferir 'Atualizar'

  Marcar
  & "$raiz\monitor\desinstalar-monitor.ps1"
  & "$raiz\monitor\instalar-monitor.ps1"
  Conferir 'Desinstalar e instalar de novo'

  Marcar
  Start-Sleep -Seconds 3
  Stop-ScheduledTask MonitorRede
  Start-Sleep -Seconds 2
  Start-ScheduledTask MonitorRede
  Start-Sleep -Seconds 12
  Conferir 'Encerrar à força'
} catch {
  Get-Content "$env:ProgramData\MonitorRede\monitor.log" -Encoding UTF8 -ErrorAction SilentlyContinue
  throw
}
& "$raiz\agente\desinstalar-agente.ps1"
& "$raiz\monitor\desinstalar-monitor.ps1"
if ((Test-Path "$env:ProgramFiles\MonitorRede") -or (Get-ScheduledTask MonitorRede -ErrorAction SilentlyContinue)) { throw 'A desinstalação deixou restos.' }
