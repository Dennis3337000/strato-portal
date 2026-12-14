#!/bin/bash
set -e

# Sicherstellen, dass wir im strato-portal Verzeichnis sind
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "=== 1. Ermittle Docker Compose Befehl ==="
if docker compose version &>/dev/null; then
    COMPOSE="docker compose"
else
    COMPOSE="docker-compose"
fi
echo "Verwende: $COMPOSE"

# Altes Standalone CryptoAnalyzer nur anfassen, wenn das Verzeichnis wirklich existiert
if [ -d "/root/CryptoAnalyzer" ] && [ "$SCRIPT_DIR" != "/root/CryptoAnalyzer" ]; then
    echo "=== 2. Stoppe altes Standalone CryptoAnalyzer ==="
    (cd /root/CryptoAnalyzer && $COMPOSE down || true)
fi

echo "=== 3. Lade Strato-Portal neu ==="
if [ -z "$PORTAL_UPDATE_REEXEC" ]; then
    git checkout update_server.sh 2>/dev/null || true
    git pull
    # git pull kann dieses Skript selbst ersetzt haben -> frisch neu starten,
    # sonst liest Bash an der alten Position in der neuen Datei weiter
    export PORTAL_UPDATE_REEXEC=1
    exec bash "$SCRIPT_DIR/update_server.sh" "$@"
fi

# Automatische Swap-Erstellung zum Schutz vor RAM-Ueberlauf (OOM-Crashes)
if [ -f /proc/swaps ] && [ $(wc -l < /proc/swaps) -le 1 ]; then
    echo "=== Aktiviere 2 GB Swap-Speicher gegen Server-Abstuerze ==="
    fallocate -l 2G /swapfile 2>/dev/null || dd if=/dev/zero of=/swapfile bs=1M count=2048 2>/dev/null || true
    if [ -f /swapfile ]; then
        chmod 600 /swapfile
        mkswap /swapfile 2>/dev/null || true
        swapon /swapfile 2>/dev/null || true
        grep -q '/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab 2>/dev/null || true
        echo "Swap-Speicher erfolgreich aktiv."
    fi
fi

# Automatische Erstellung der .env aus .env.example falls noch nicht vorhanden
if [ ! -f "crypto-analyzer/backend/.env" ] && [ -f "crypto-analyzer/backend/.env.example" ]; then
    cp crypto-analyzer/backend/.env.example crypto-analyzer/backend/.env
    echo "backend/.env wurde automatisch aus .env.example erstellt."
fi

# Falls Binance.txt vorhanden ist, Keys automatisch in backend/.env uebertragen
if [ -f "crypto-analyzer/Binance.txt" ]; then
    PUB=$(grep -i "Public:" crypto-analyzer/Binance.txt | cut -d':' -f2 | tr -d ' \r\n')
    SEC=$(grep -i "SecretKey:" crypto-analyzer/Binance.txt | cut -d':' -f2 | tr -d ' \r\n')
    if [ -n "$PUB" ] && [ -n "$SEC" ]; then
        if [ ! -f "crypto-analyzer/backend/.env" ]; then
            cp crypto-analyzer/backend/.env.example crypto-analyzer/backend/.env
        fi
        sed -i "s|^BINANCE_TESTNET_API_KEY=.*|BINANCE_TESTNET_API_KEY=$PUB|" crypto-analyzer/backend/.env
        sed -i "s|^BINANCE_TESTNET_API_SECRET=.*|BINANCE_TESTNET_API_SECRET=$SEC|" crypto-analyzer/backend/.env
        sed -i "s|^BINANCE_USE_TESTNET=.*|BINANCE_USE_TESTNET=true|" crypto-analyzer/backend/.env
        echo "Binance API-Keys aus Binance.txt erfolgreich in backend/.env uebertragen."
    fi
fi

# Crypto-Bot: Standard-Passwort durch Zufallspasswort ersetzen
ENV_FILE="crypto-analyzer/backend/.env"
if [ -f "$ENV_FILE" ]; then
    CUR_PW=$(grep -E "^AUTH_PASSWORD=" "$ENV_FILE" | cut -d'=' -f2- | tr -d ' \r')
    if [ -z "$CUR_PW" ] || [ "$CUR_PW" = "admin123" ]; then
        NEW_PW=$(openssl rand -base64 18 | tr -d '/+=')
        if grep -qE "^AUTH_PASSWORD=" "$ENV_FILE"; then
            sed -i "s|^AUTH_PASSWORD=.*|AUTH_PASSWORD=$NEW_PW|" "$ENV_FILE"
        else
            echo "AUTH_PASSWORD=$NEW_PW" >> "$ENV_FILE"
        fi
        echo "!!! Neues Crypto-Bot Passwort (Benutzer admin): $NEW_PW  -- jetzt notieren !!!"
    fi
fi

# Gatekeeper: portal.env mit Zufalls-Secret anlegen, falls nicht vorhanden
if [ ! -f "portal.env" ]; then
    {
        echo "PORTAL_SECRET=$(openssl rand -hex 32)"
        echo "COOKIE_SECURE=false"
    } > portal.env
    chmod 600 portal.env
    echo "portal.env mit neuem Session-Secret angelegt."
fi
# PIN aus dem alten Gatekeeper wird nicht mehr verwendet
sed -i '/^PORTAL_PIN=/d' portal.env

# ==========================================
# HTTPS: Hostname <server-ip>.sslip.io (keine eigene Domain noetig)
# ==========================================
# Eigene Domain spaeter? Einfach PORTAL_DOMAIN in portal.env aendern -> naechstes Update holt neues Zertifikat.
PORTAL_DOMAIN=$(grep -E "^PORTAL_DOMAIN=" portal.env | cut -d'=' -f2- | tr -d ' \r')
if [ -z "$PORTAL_DOMAIN" ]; then
    PUBLIC_IP=$(curl -4 -fsS --max-time 10 https://api.ipify.org || curl -4 -fsS --max-time 10 https://ifconfig.me || true)
    if echo "$PUBLIC_IP" | grep -qE '^([0-9]{1,3}\.){3}[0-9]{1,3}$'; then
        PORTAL_DOMAIN="$(echo "$PUBLIC_IP" | tr '.' '-').sslip.io"
        sed -i '/^PORTAL_DOMAIN=/d' portal.env
        echo "PORTAL_DOMAIN=$PORTAL_DOMAIN" >> portal.env
        echo "HTTPS-Hostname festgelegt: $PORTAL_DOMAIN"
    else
        echo "!!! Oeffentliche IP nicht ermittelbar -- HTTPS laeuft vorerst mit selbstsigniertem Zertifikat. !!!"
    fi
fi

# Login-Cookie nur noch ueber HTTPS senden
if grep -qE "^COOKIE_SECURE=" portal.env; then
    sed -i 's/^COOKIE_SECURE=.*/COOKIE_SECURE=true/' portal.env
else
    echo "COOKIE_SECURE=true" >> portal.env
fi

mkdir -p ssl certbot/www certbot/conf
chmod 700 ssl

# Uebergangszertifikat, damit Nginx auch ohne Let's-Encrypt-Zertifikat starten kann
if [ ! -f ssl/fullchain.pem ] || [ ! -f ssl/privkey.pem ]; then
    openssl req -x509 -nodes -newkey rsa:2048 -days 30 \
        -subj "/CN=${PORTAL_DOMAIN:-strato-portal}" \
        -keyout ssl/privkey.pem -out ssl/fullchain.pem 2>/dev/null
    echo "Uebergangszertifikat (selbstsigniert) angelegt."
fi

# HTTP -> HTTPS immer auf den Hostnamen umleiten (Zertifikat passt nicht zur nackten IP)
if [ -n "$PORTAL_DOMAIN" ]; then
    echo "return 301 https://$PORTAL_DOMAIN\$request_uri;" > ssl/redirect.conf
fi

# Port 443 in der lokalen Firewall freigeben (falls ufw aktiv ist)
if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q "Status: active"; then
    ufw allow 80/tcp >/dev/null 2>&1 || true
    ufw allow 443/tcp >/dev/null 2>&1 || true
fi

# Loesche versehentlich erzeugte CRLF-Dateien falls vorhanden
rm -f "docker-compose.yml"*$'\r'* 2>/dev/null || true

echo "=== 4. Pruefe neue Nginx-Konfiguration (vor dem Umschalten) ==="
# nginx.conf ist als Einzeldatei gemountet: nach 'git pull' sieht der laufende Proxy noch die ALTE Datei.
# Darum die neue Konfiguration zuerst in einem Wegwerf-Container testen. Ist sie fehlerhaft,
# wird abgebrochen, bevor irgendein Container ersetzt wird.
nginx_test() {
    docker run --rm --network strato-net \
        -v "$SCRIPT_DIR/nginx.conf:/etc/nginx/nginx.conf:ro" \
        -v "$SCRIPT_DIR/ssl:/etc/nginx/ssl:ro" \
        -v "$SCRIPT_DIR/certbot/www:/var/www/certbot:ro" \
        nginx:alpine nginx -t -q
}
if docker network inspect strato-net >/dev/null 2>&1 && \
   docker ps --format '{{.Names}}' | grep -q portal-auth; then
    if ! nginx_test; then
        echo "!!! Neue nginx.conf fehlerhaft -- nichts wurde umgestellt, altes Portal laeuft weiter. !!!"
        exit 1
    fi
    echo "Nginx-Konfiguration OK."
else
    echo "Erster Start: Test erfolgt nach dem Hochfahren."
fi

echo "=== 5. Baue und starte alle Container neu ==="
# YTDLP_REFRESH: taeglich neues yt-dlp im Media-Downloader (sonst bleibt es im Docker-Cache veraltet)
export YTDLP_REFRESH="$(date +%Y-%m-%d)"
# Kein 'down': nur geaenderte Container werden ersetzt, das Portal bleibt waehrend des Builds online
$COMPOSE up -d --build
# Proxy immer neu erstellen, damit er die aktuelle nginx.conf liest
$COMPOSE up -d --force-recreate --no-deps proxy
sleep 3
if ! $COMPOSE exec -T proxy nginx -t -q; then
    echo "!!! Nginx startet nicht -- Logs: $COMPOSE logs --tail=50 proxy !!!"
    exit 1
fi

echo "=== 6. HTTPS-Zertifikat (Let's Encrypt) ==="
ISSUED_FOR=$(cat ssl/.domain 2>/dev/null || true)
if [ -n "$PORTAL_DOMAIN" ] && { [ "$ISSUED_FOR" != "$PORTAL_DOMAIN" ] || [ ! -f certbot/conf/live/portal/fullchain.pem ]; }; then
    sleep 2
    if docker run --rm \
            -v "$SCRIPT_DIR/certbot/conf:/etc/letsencrypt" \
            -v "$SCRIPT_DIR/certbot/www:/var/www/certbot" \
            certbot/certbot certonly --webroot -w /var/www/certbot \
            -d "$PORTAL_DOMAIN" --cert-name portal \
            --non-interactive --agree-tos --register-unsafely-without-email \
            --keep-until-expiring --expand; then
        cp -L certbot/conf/live/portal/fullchain.pem certbot/conf/live/portal/privkey.pem ssl/
        chmod 600 ssl/privkey.pem
        echo "$PORTAL_DOMAIN" > ssl/.domain
        $COMPOSE exec -T proxy nginx -s reload
        echo "Let's-Encrypt-Zertifikat aktiv fuer $PORTAL_DOMAIN."
    else
        echo "!!! Zertifikat konnte nicht ausgestellt werden (Port 80 von aussen erreichbar? Strato-Firewall?)."
        echo "    Portal laeuft weiter mit selbstsigniertem Zertifikat (Browser-Warnung). Naechstes Update versucht es erneut. !!!"
    fi
else
    echo "Zertifikat fuer ${PORTAL_DOMAIN:-?} bereits vorhanden (Erneuerung macht der certbot-Container)."
fi

echo "=== 7. Pruefe Benutzerkonten ==="
if $COMPOSE exec -T portal-auth python manage.py list | grep -q "Keine Benutzer"; then
    echo "!!! Noch kein Benutzer angelegt -- niemand kann sich anmelden. Ersten Benutzer anlegen mit:"
    echo "    $COMPOSE exec portal-auth python manage.py add <name>"
else
    $COMPOSE exec -T portal-auth python manage.py list
fi

echo "=== FERTIG! Dein Strato-Portal laeuft jetzt auf dem neuesten Stand. ==="
if [ -n "$PORTAL_DOMAIN" ]; then echo "    Adresse: https://$PORTAL_DOMAIN"; fi
