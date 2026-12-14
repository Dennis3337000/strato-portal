# Strato Portal

Zentrales Portal fuer den Strato-Server: Landing-Page, Couple-App, Crypto-Bot, Media-Downloader,
QR-Drop, TankSmart, Speedtest und Slot-Machine hinter einem Nginx-Reverse-Proxy mit Benutzer-Login.

## Update / Deploy (auf dem Server)
```bash
cd ~/strato-portal && ./update_server.sh
```
Das Skript holt den neuesten Stand, prueft `nginx.conf` vor dem Umschalten, baut die Container neu
und kuemmert sich um das HTTPS-Zertifikat.

## HTTPS
- Hostname: `<server-ip-mit-bindestrichen>.sslip.io` (z.B. `85-215-1-2.sslip.io`), wird beim ersten
  Update automatisch ermittelt und als `PORTAL_DOMAIN` in `portal.env` gespeichert.
- Zertifikat von Let's Encrypt, Erneuerung automatisch durch den `certbot`-Container.
- Eigene Domain spaeter: `PORTAL_DOMAIN` in `portal.env` aendern, `./update_server.sh` ausfuehren.
- Ports 80 und 443 muessen in der Strato-Firewall offen sein.

## Benutzer verwalten
```bash
docker compose exec portal-auth python manage.py add <name>      # anlegen
docker compose exec portal-auth python manage.py passwd <name>   # Passwort zuruecksetzen
docker compose exec portal-auth python manage.py delete <name>   # loeschen
docker compose exec portal-auth python manage.py list            # anzeigen
```

## Secrets (nie committen)
`portal.env`, `crypto-analyzer/backend/.env`, `crypto-analyzer/Binance.txt`, `ssl/`, `certbot/`
