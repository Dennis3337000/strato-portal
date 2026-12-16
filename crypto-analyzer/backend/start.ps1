$scriptPath = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $scriptPath
Write-Host "Starte CryptoAnalyzer Backend auf Port 8001 (IPv4 & IPv6)..."
# Lokal: schreibende Aufrufe von localhost ohne Portal-Login erlauben (gilt nur fuer 127.0.0.1/::1)
$env:BOT_AUTH_DISABLED = "true"
python -m uvicorn main:app --reload --host 0.0.0.0 --port 8001
