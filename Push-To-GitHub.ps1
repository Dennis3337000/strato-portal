param(
    [string]$RepoUrl = "https://github.com/Dennis3337000/strato-portal.git"
)

$scriptPath = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $scriptPath

Write-Host "Fuege alle Aenderungen hinzu..." -ForegroundColor Cyan
git add .
$msg = Read-Host "Commit-Nachricht (Enter fuer Standard)"
if ([string]::IsNullOrWhiteSpace($msg)) {
    $msg = "Update Strato Portal: $(Get-Date -Format 'dd.MM.yyyy HH:mm')"
}
git commit -m $msg
if ($LASTEXITCODE -ne 0) { Write-Host "Nichts zu committen oder Commit fehlgeschlagen." -ForegroundColor Yellow }

Write-Host "Pushe auf GitHub ($RepoUrl)..." -ForegroundColor Cyan
# Git Credential Manager liefert die Zugangsdaten selbst. Kein Token in der URL
# (der waere sonst in der Prozessliste und in Fehlermeldungen sichtbar).
git push -u origin main
if ($LASTEXITCODE -ne 0) {
    Write-Host "Push fehlgeschlagen (Exit-Code $LASTEXITCODE)." -ForegroundColor Red
    exit $LASTEXITCODE
}

Write-Host "Erfolgreich auf GitHub gepusht! ($RepoUrl)" -ForegroundColor Green
