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
git checkout update_server.sh 2>/dev/null || true
git pull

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

# Gatekeeper: portal.env mit Zufalls-Secret und Start-PIN anlegen, falls nicht vorhanden
if [ ! -f "portal.env" ]; then
    START_PIN=$(printf "%04d" $(( $(od -An -N2 -tu2 /dev/urandom) % 10000 )))
    {
        echo "PORTAL_SECRET=$(openssl rand -hex 32)"
        echo "PORTAL_PIN=$START_PIN"
        echo "COOKIE_SECURE=false"
    } > portal.env
    chmod 600 portal.env
    echo "!!! Neuer Portal-PIN: $START_PIN  -- jetzt notieren (aenderbar im Portal ueber 'PIN aendern') !!!"
fi

# Loesche versehentlich erzeugte CRLF-Dateien falls vorhanden
rm -f "docker-compose.yml"*$'\r'* 2>/dev/null || true

echo "=== 4. Baue und starte alle Container neu ==="
# Kein 'down' mehr: nur geaenderte Container werden ersetzt, das Portal bleibt waehrend des Builds online
$COMPOSE up -d --build --remove-orphans

echo "=== 5. Pruefe Nginx-Konfiguration ==="
sleep 3
if $COMPOSE exec -T proxy nginx -t; then
    echo "Nginx-Konfiguration OK."
else
    echo "!!! Nginx-Konfiguration fehlerhaft -- Logs: $COMPOSE logs --tail=50 proxy !!!"
    exit 1
fi

echo "=== FERTIG! Dein Strato-Portal laeuft jetzt auf dem neuesten Stand. ==="
