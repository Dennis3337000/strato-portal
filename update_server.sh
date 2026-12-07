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

# Loesche versehentlich erzeugte CRLF-Dateien falls vorhanden
rm -f "docker-compose.yml"*$'\r'* 2>/dev/null || true

echo "=== 4. Baue und starte alle Container neu ==="
$COMPOSE down || true
$COMPOSE up -d --build

echo "=== FERTIG! Dein Strato-Portal laeuft jetzt auf dem neuesten Stand. ==="
