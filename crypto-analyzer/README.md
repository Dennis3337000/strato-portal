# Crypto Trading Scalp & Daytrading Terminal

Eine moderne, performante Webanwendung fuer Krypto-Daytrader und Scalper zur schnellen Marktanalyse und Entscheidungsfindung.

## Features
- **Coin-Auswahl:** Dropdown-Menue und Quick-Chips fuer gaengige Coins (BTC, ETH, SOL, BNB, XRP, DOGE, ADA, AVAX, SUI, LINK, NEAR, PEPE).
- **Multi-Timeframe Marktstatistiken:**
  - Letzte 15 Minuten (Scalping-Momentum, Volumen, High, Low)
  - Letzte 1 Stunde (Intraday-Trend, Volumen, High, Low)
  - Letzte 24 Stunden (Heute - absolute & prozentuale Performance, 24h High/Low, Volumen)
  - Letzter 1 Monat (30 Tage Trend, Range)
  - Letztes 1 Jahr (52 Wochen Performance)
  - All-Time (ATH, ATL, Distanz zum Allzeithoch, Exchange-Historie)
- **Taktische Trading-Signale (Intraday):**
  - Klares Signal: 🟢 **KAUFEN (DIP-REVERSAL / AKKUMULATION / BREAKOUT)** | 🔴 **GEWINNMITNAHME (WIDERSTAND)** | 🟡 **LIMIT-KAUF VORBEREITEN**
  - Konkrete **Optimale Kauf-Range** (Min - Max) mit exakter Abstandsmessung
  - **Stop-Loss** mit prozentualem Verlustrisiko
  - **Take-Profit 1** (Teilgewinn) & **Take-Profit 2** (Hauptziel)
  - **Chance-Risiko-Verhaeltnis (CRV)**
  - Taktische Begruendung & Konfidenz
- **Trading-Range & Kauf-Zonen Radar:**
  - Visueller 3-Zonen Range-Balken: 🟢 Kauf-Zone (0-33%) | 🟡 Neutrale Mitte / Pullback (33-70%) | 🔴 Widerstand (70-100%)
  - Echtzeit-Positionsanzeige des aktuellen Kurses im Kanal (z. B. "21% im Kanal")
  - Direkte Anzeige des Abstands zur Kaufzone (z. B. "Bereits in Kauf-Range" oder "+1.2% bis Einstieg")
- **Interaktiver Chart mit Kaufzonen-Projektion:**
  - Gruen schattierter Kaufbereich (Kauf-Range) direkt ueber den Candlesticks eingezeichnet
  - Dynamischer Support- und Resistance-Kanal mit Live-Crosshair und Multi-Timeframe (15m, 1h, 4h, 1d)
- **Technische Indikatoren:**
  - RSI 15m (Momentum Gauge)
  - RSI 1h (Trend Gauge)
  - Dynamische Support- und Resistance-Zonen
- **Echtzeit-Synchronisation:**
  - Automatisches Neuladen alle 12 Sekunden (an-/abschaltbar)
  - Bosch-Proxy-kompatibel via automatischer Konfigurationserkennung

## Schnellstart

Mit einem Klick starten:
```powershell
.\Start-CryptoAnalyzer.ps1
```

Oder manuell in separaten Fenstern:
1. **Backend (Port 8001):**
   ```powershell
   cd backend
   .\start.ps1
   ```
2. **Frontend (Port 5174):**
   ```powershell
   cd frontend
   .\start.ps1
   ```
   Anschliessend Browser unter `http://localhost:5174` aufrufen.

## Auto-Trading-Bot: Messen statt Raten

Die Handelslogik (Einstiegsregeln, Exits, Gebuehren, Kennzahlen) liegt in `backend/trade_logic.py` und wird
von Live-Bot **und** Backtest identisch benutzt.

```bash
cd backend
python backtest.py --days 90                      # alte vs. neue Exits, Spot, 0.1 % Gebuehr
python backtest.py --days 60 --mode FUTURES       # mit Hebel und Shorts
python backtest.py --days 150 --variants legacy,adaptive --min-score 85
python -m unittest discover -s tests              # Unit- und Integrationstests (ohne Netzwerk)
```

Wichtig beim Lesen der Ergebnisse:
- **Profit-Faktor (PF) > 1** und positiver Erwartungswert pro Trade sind das Ziel. Darunter verliert die Strategie auf Dauer.
- **1. / 2. Haelfte** zeigen, ob ein Ergebnis stabil ist. Brechen die Zahlen in der 2. Haelfte ein, ist die Strategie vom Marktumfeld abhaengig.
- Backtests sind keine Garantie (begrenzte Daten, Ueberanpassung moeglich). Erst wenn mehrere Zeitraeume PF > 1 zeigen, ueber Echtgeld nachdenken.

Neue Config-Schluessel (Standardwerte in `BOT_DEFAULTS`, ueber `/api/bot/config` aenderbar): `exit_mode` (`adaptive`/`legacy`),
`trail_activation_r`, `trail_giveback_r`, `max_hold_hours`, `require_1h_uptrend`, `max_new_per_cycle`,
`max_consecutive_losses`, `loss_streak_pause_minutes`, `guard_window_trades`, `guard_min_profit_factor`,
`guard_pause_hours`, `risk_per_trade_usdt`, `max_order_size_usdt`, `fee_pct_per_side`.
Dashboard: Tab **Performance** (`/api/bot/performance`) zeigt Profit-Faktor, Erwartungswert, Drawdown, Serien und Aufschluesselungen.

## Zugriff (kein eigenes Bot-Login)

Der Bot fragt keine eigenen Zugangsdaten mehr ab. Geschuetzt ist er ueber das **Portal-Login**:
- Nginx prueft vor `/crypto/` und allen Bot-APIs (`/api/bot`, `/api/trading`, ...) die Portal-Session (`auth_request`).
- Zusaetzlich verlangen die schreibenden Endpunkte (Bot an/aus, Config, Panik-Knopf, API-Keys, Orders) im Backend das
  vom Portal signierte Session-Cookie. Laeuft die Session ab (30 Tage), leitet das Dashboard zur Portal-Anmeldung um.
- Lokale Entwicklung (`backend/start.ps1`): `BOT_AUTH_DISABLED=true` erlaubt schreibende Aufrufe **nur von localhost**
  (nicht aus dem Netzwerk, nicht ueber den Proxy).
- Eigenstaendige Deployments ohne Portal (z.B. Render) haben damit keine Schreibrechte mehr - sie schlagen geschlossen fehl.
