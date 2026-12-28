@echo off
net session >nul 2>&1 || (echo Clique com o botao direito neste arquivo e escolha "Executar como administrador". & pause & exit /b 1)
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0desinstalar-monitor.ps1"
pause
