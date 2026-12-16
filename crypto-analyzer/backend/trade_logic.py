"""Reine Handelslogik des Crypto-Bots (ohne Netzwerk und ohne Dateizugriff).

Alles hier ist deterministisch und wird sowohl vom Live-Bot (bot_engine.py) als auch vom
Backtest (backtest.py) und den Tests (tests/test_trade_logic.py) benutzt. Dadurch wird im
Backtest exakt die Logik gemessen, die spaeter live laeuft.
"""
from typing import Any, Dict, List, Optional, Tuple

# Standardwerte der neuen Bot-Funktionen (gespeicherte Config hat Vorrang).
# Die Werte sind per Backtest (backtest.py) geprueft, nicht auf einen Zeitraum optimiert.
BOT_DEFAULTS: Dict[str, Any] = {
    "exit_mode": "adaptive",          # "legacy" = altes Verhalten
    "trail_activation_r": 1.0,
    "trail_giveback_r": 0.6,
    "enable_rsi_exit": True,
    "max_hold_hours": 0,              # 0 = kein Time-Stop
    "require_1h_uptrend": True,       # Long-Einstiege nur bei intaktem 1h-Trend
    "max_new_per_cycle": 2,           # begrenzt korrelierte Gleichzeit-Einstiege
    "max_consecutive_losses": 4,
    "loss_streak_pause_minutes": 90,
    "guard_window_trades": 30,        # Performance-Guard (0 = aus)
    "guard_min_profit_factor": 0.8,
    "guard_pause_hours": 12,
    "risk_per_trade_usdt": 0.0,       # 0 = feste Ordergroesse
}


# Standardgebuehr pro Seite (Binance Taker): Spot 0.10 %, Futures 0.05 %
DEFAULT_FEE_PCT = {"SPOT": 0.10, "FUTURES": 0.05}


def fee_pct_per_side(cfg: Dict[str, Any]) -> float:
    """Gebuehr pro Order-Seite in Prozent (Config-Override `fee_pct_per_side`)."""
    if cfg.get("fee_pct_per_side") is not None:
        try:
            return max(0.0, float(cfg["fee_pct_per_side"]))
        except (TypeError, ValueError):
            pass
    mode = str(cfg.get("trading_mode", "SPOT")).upper()
    return DEFAULT_FEE_PCT.get(mode, 0.10)


# ---------------------------------------------------------------------------
# PnL
# ---------------------------------------------------------------------------
def favorable_move_pct(side: str, entry: float, price: float) -> float:
    """Kursbewegung in Prozent aus Sicht der Position (positiv = im Gewinn), ohne Hebel."""
    if entry <= 0:
        return 0.0
    move = (price - entry) / entry * 100.0
    return -move if str(side).upper() == "SHORT" else move


def calc_trade_pnl(side: str, entry: float, exit_price: float, margin: float,
                   leverage: int = 1, fee_pct: float = 0.0) -> Dict[str, float]:
    """Netto-PnL einer Position inklusive Gebuehren fuer Ein- und Ausstieg.

    Isolated Margin: der Verlust ist auf die eingesetzte Margin begrenzt.
    """
    lev = max(1, int(leverage or 1))
    move_pct = favorable_move_pct(side, entry, exit_price)
    move = max(-100.0, min(1000.0, move_pct)) / 100.0
    notional_in = margin * lev
    notional_out = notional_in * (1.0 + move)
    gross = notional_in * move
    fees = (notional_in + max(0.0, notional_out)) * fee_pct / 100.0
    pnl = max(-margin, gross - fees)
    roi = (pnl / margin * 100.0) if margin > 0 else 0.0
    return {
        "gross_pnl_usdt": round(gross, 4),
        "fees_usdt": round(fees, 4),
        "pnl_usdt": round(pnl, 2),
        "roi_pct": round(roi, 2),
    }


# ---------------------------------------------------------------------------
# Exit-Logik
# ---------------------------------------------------------------------------
def initial_risk_pct(pos: Dict[str, Any]) -> float:
    """Anfangsrisiko (Abstand Einstieg -> Stop-Loss) in Prozent; Basis fuer R-Multiples."""
    stored = pos.get("initial_risk_pct")
    if stored:
        try:
            return max(0.3, float(stored))
        except (TypeError, ValueError):
            pass
    return 1.5


def evaluate_exit(pos: Dict[str, Any], price: float, cfg: Dict[str, Any], now_ts: float,
                  rsi: Optional[float] = None, range_pos: Optional[float] = None) -> Dict[str, Any]:
    """Entscheidet pro Tick ueber Halten oder Schliessen einer Position.

    Rueckgabe: {"close": bool, "reason": str, "updates": {...}} - `updates` sind Aenderungen,
    die der Aufrufer in die Position uebernehmen muss (Peak, Stop-Loss, tp1_reached).

    exit_mode "adaptive" (Standard): Trailing und Schutz in R-Multiples (Vielfaches des
    Anfangsrisikos), fee-bewusster Break-Even, optionaler Time-Stop.
    exit_mode "legacy": das alte Verhalten (fester 1.5 %-Trigger, 0.8 % Pullback).
    """
    side = str(pos.get("side", "LONG")).upper()
    is_short = side == "SHORT"
    entry = float(pos.get("entry_price", price))
    sl = float(pos.get("stop_loss", entry * (1.02 if is_short else 0.98)))
    tp1 = float(pos.get("take_profit_1", entry * (0.975 if is_short else 1.025)))
    tp2 = float(pos.get("take_profit_2", entry * (0.95 if is_short else 1.055)))
    mode = str(cfg.get("exit_mode", "adaptive")).lower()
    fee = fee_pct_per_side(cfg)
    updates: Dict[str, Any] = {}

    # Bestwert (Peak) nachziehen
    peak = float(pos.get("peak_price", entry))
    peak = min(peak, price) if is_short else max(peak, price)
    updates["peak_price"] = peak

    gain = favorable_move_pct(side, entry, price)
    peak_gain = favorable_move_pct(side, entry, peak)
    r_pct = initial_risk_pct(pos)
    tp1_reached = bool(pos.get("tp1_reached", False))

    def result(close: bool, reason: str = "") -> Dict[str, Any]:
        return {"close": close, "reason": reason, "updates": updates}

    # 1. Stop-Loss (bei erreichtem TP1 ist das der Break-Even-/Gewinn-Stop)
    if cfg.get("auto_stop_loss", True):
        sl_hit = price >= sl if is_short else price <= sl
        if sl_hit:
            label = "Break-Even-Stop" if tp1_reached else "Stop-Loss erreicht"
            return result(True, f"{label} ({gain:+.2f}% Kurs)")

    # 2. Take-Profit 2
    tp2_hit = price <= tp2 if is_short else price >= tp2
    if cfg.get("auto_take_profit", True) and tp2_hit:
        return result(True, f"Take-Profit 2 erreicht ({gain:+.2f}% Kurs)")

    # 3. Take-Profit 1 -> Stop auf fee-bewussten Break-Even
    tp1_hit = price <= tp1 if is_short else price >= tp1
    if cfg.get("break_even_on_tp1", True) and tp1_hit and not tp1_reached:
        updates["tp1_reached"] = True
        tp1_reached = True
        if mode == "legacy":
            buffer_pct = 0.2
        else:
            buffer_pct = 2.0 * fee + 0.05  # Gebuehren beider Seiten + kleiner Puffer
        new_sl = entry * (1.0 - buffer_pct / 100.0) if is_short else entry * (1.0 + buffer_pct / 100.0)
        # Stop nie verschlechtern
        better = new_sl < sl if is_short else new_sl > sl
        if better:
            updates["stop_loss"] = new_sl

    if mode == "legacy":
        pullback_pct = ((price - peak) / peak * 100.0) if is_short else ((peak - price) / peak * 100.0)
        if gain >= 1.5 and pullback_pct >= 0.8:
            return result(True, f"Trailing-Profit-Stop ({gain:+.2f}% Kurs)")
        if gain >= 1.5 and rsi is not None and range_pos is not None:
            hot = (rsi <= 30.0 or range_pos <= 25.0) if is_short else (rsi >= 70.0 or range_pos >= 75.0)
            if hot:
                return result(True, f"RSI-Exit ({gain:+.2f}% Kurs)")
        return result(False)

    # --- adaptive Exits ---
    gain_r = gain / r_pct
    peak_gain_r = peak_gain / r_pct

    # 4. R-basierter Trailing-Stop: ab `trail_activation_r` darf der Kurs hoechstens
    #    `trail_giveback_r` * Anfangsrisiko vom Bestwert zurueckgeben.
    activation = float(cfg.get("trail_activation_r", 1.0))
    giveback = float(cfg.get("trail_giveback_r", 0.6))
    if peak_gain_r >= activation and (peak_gain - gain) >= giveback * r_pct and gain > 2.0 * fee:
        return result(True, f"Trailing-Stop ({gain_r:+.1f}R, Bestwert {peak_gain_r:.1f}R)")

    # 5. Ueberhitzungs-Exit nur wenn echter Gewinn (>= 1R) vorliegt
    if cfg.get("enable_rsi_exit", True) and gain_r >= 1.0 and rsi is not None and range_pos is not None:
        hot = (rsi <= 30.0 or range_pos <= 25.0) if is_short else (rsi >= 70.0 or range_pos >= 75.0)
        if hot:
            return result(True, f"RSI-Exit ({gain_r:+.1f}R)")

    # 6. Time-Stop: Totes Kapital freigeben, wenn nach X Stunden kein Fortschritt da ist
    max_hold_h = float(cfg.get("max_hold_hours", 0) or 0)
    entered = float(pos.get("entered_at", now_ts))
    if max_hold_h > 0 and (now_ts - entered) >= max_hold_h * 3600.0 and gain_r < 0.5:
        return result(True, f"Time-Stop nach {max_hold_h:.0f}h ({gain_r:+.1f}R)")

    return result(False)


# ---------------------------------------------------------------------------
# Positionsgroesse
# ---------------------------------------------------------------------------
def compute_order_size(cfg: Dict[str, Any], sl_dist_pct: float, leverage: int = 1) -> float:
    """Ordergroesse in USDT (Spot: Quote-Betrag, Futures: Margin).

    Standard: feste `order_size_usdt`. Mit `risk_per_trade_usdt` > 0 wird die Groesse so
    gewaehlt, dass ein Stop-Loss ungefaehr diesen Betrag kostet (konstantes Risiko pro Trade),
    begrenzt durch `max_order_size_usdt`.
    """
    base = float(cfg.get("order_size_usdt", 50.0))
    risk = float(cfg.get("risk_per_trade_usdt", 0.0) or 0.0)
    if risk <= 0 or sl_dist_pct <= 0:
        return base
    lev = max(1, int(leverage or 1))
    notional = risk / (sl_dist_pct / 100.0)
    margin = notional / lev
    cap = float(cfg.get("max_order_size_usdt", base * 3.0))
    return round(max(min(base, cap), min(margin, cap)), 2)


# ---------------------------------------------------------------------------
# Verlustserien-Schutz
# ---------------------------------------------------------------------------
def consecutive_losses(journal: List[Dict[str, Any]]) -> Tuple[int, int]:
    """(Anzahl Verluste in Folge, Zeitstempel des letzten Verlusts). Journal: neueste zuerst."""
    count = 0
    last_ts = 0
    for t in journal:
        if float(t.get("pnl_usdt", 0.0)) < 0:
            count += 1
            last_ts = max(last_ts, int(t.get("closed_at", 0)))
        else:
            break
    return count, last_ts


def loss_streak_pause_active(journal: List[Dict[str, Any]], cfg: Dict[str, Any], now_ts: float) -> Optional[str]:
    """Meldung, falls der Bot wegen einer Verlustserie pausiert; sonst None."""
    limit = int(cfg.get("max_consecutive_losses", 4) or 0)
    pause_min = float(cfg.get("loss_streak_pause_minutes", 90) or 0)
    if limit <= 0 or pause_min <= 0:
        return None
    count, last_ts = consecutive_losses(journal)
    if count >= limit and (now_ts - last_ts) < pause_min * 60.0:
        left = int((pause_min * 60.0 - (now_ts - last_ts)) / 60.0) + 1
        return f"{count} Verluste in Folge - Pause noch ca. {left} Min"
    return None


def performance_guard_pause(journal: List[Dict[str, Any]], cfg: Dict[str, Any], now_ts: float) -> Optional[str]:
    """Pausiert neue Einstiege, wenn die Strategie gerade nachweislich nicht funktioniert.

    Betrachtet die letzten `guard_window_trades` Trades (Standard 30). Ist dort der Netto-PnL
    negativ und der Profit-Faktor unter `guard_min_profit_factor` (Standard 0.8), gibt es
    `guard_pause_hours` (Standard 12) Pause ab dem letzten Trade. Danach darf der Bot wieder
    einsteigen; bleibt die Bilanz schlecht, pausiert er erneut. 0 = Guard aus.
    """
    window = int(cfg.get("guard_window_trades", 30) or 0)
    if window <= 0 or len(journal) < window:
        return None
    recent = journal[:window]
    pnls = [float(t.get("pnl_usdt", 0.0)) for t in recent]
    gross_win = sum(p for p in pnls if p > 0)
    gross_loss = -sum(p for p in pnls if p <= 0)
    pf = (gross_win / gross_loss) if gross_loss > 0 else 999.0
    if sum(pnls) >= 0 or pf >= float(cfg.get("guard_min_profit_factor", 0.8)):
        return None
    pause_h = float(cfg.get("guard_pause_hours", 12))
    last_ts = max(int(t.get("closed_at", 0)) for t in recent)
    if (now_ts - last_ts) < pause_h * 3600.0:
        left_h = (pause_h * 3600.0 - (now_ts - last_ts)) / 3600.0
        return f"Performance-Guard: Profit-Faktor {pf:.2f} ueber die letzten {window} Trades - Pause noch ca. {left_h:.1f} h"
    return None


# ---------------------------------------------------------------------------
# Einstiegsregeln (identisch fuer Live-Bot und Backtest)
# ---------------------------------------------------------------------------
def entry_setup_type(candidate: Dict[str, Any], cfg: Dict[str, Any], btc_allows_longs: bool = True) -> Optional[str]:
    """Liefert den Namen des erfuellten Setups (DIP/BREAKOUT/PULLBACK/STRONG_BUY/SHORT) oder None."""
    min_score = float(cfg.get("min_score", 65.0))
    score = float(candidate.get("score", 0.0))
    signal = candidate.get("signal", "WAIT")
    range_pos = float(candidate.get("range_position_pct", 50.0))
    rsi = float(candidate.get("rsi_15m", 50.0))
    label = str(candidate.get("signal_label", "")).upper()
    mode = str(cfg.get("trading_mode", "SPOT")).upper()

    if score < min_score:
        return None
    result = _raw_setup_type(candidate, cfg, btc_allows_longs, signal, range_pos, rsi, label, mode)
    if result is None:
        return None
    allowed = cfg.get("allowed_setups")
    if allowed and result not in allowed:
        return None
    if result != "SHORT" and cfg.get("require_1h_uptrend") and \
            candidate.get("trend_regime") not in ("BULLISH_UPTREND", "PULLBACK_SUPPORT"):
        return None
    return result


def _raw_setup_type(candidate: Dict[str, Any], cfg: Dict[str, Any], btc_allows_longs: bool, signal: str,
                    range_pos: float, rsi: float, label: str, mode: str) -> Optional[str]:
    if signal == "SELL":
        if mode == "FUTURES" and range_pos >= 68.0 and rsi >= 60.0:
            return "SHORT"
        return None
    if signal != "BUY" or not btc_allows_longs:
        return None
    if range_pos <= 40.0 and rsi <= 50.0:
        return "DIP"
    if "BREAKOUT" in label and 50.0 <= rsi <= 75.0 and range_pos >= 60.0:
        return "BREAKOUT"
    if ("PULLBACK" in label or "REVERSAL" in label) and 36.0 <= rsi <= 65.0 and range_pos <= 68.0:
        return "PULLBACK"
    if rsi <= 72.0:
        return "STRONG_BUY"
    return None


def build_position_levels(position_side: str, avg_price: float, sl: float, tp1: float,
                          tp2: float) -> Tuple[float, float, float, float]:
    """Plausibilisiert Stop-Loss/TP gegen den echten Fill-Preis.

    Rueckgabe: (stop_loss, take_profit_1, take_profit_2, initial_risk_pct)
    """
    if str(position_side).upper() == "SHORT":
        if sl <= avg_price or sl <= 0:
            sl = avg_price * 1.02
        if tp1 >= avg_price or tp1 <= 0:
            tp1 = avg_price * 0.975
        if tp2 >= tp1 or tp2 <= 0:
            tp2 = avg_price * 0.95
    else:
        if sl >= avg_price or sl <= 0:
            sl = avg_price * 0.98
        if tp1 <= avg_price:
            tp1 = avg_price * 1.025
        if tp2 <= tp1:
            tp2 = avg_price * 1.055
    risk_pct = abs(avg_price - sl) / avg_price * 100.0 if avg_price > 0 else 1.5
    return sl, tp1, tp2, round(risk_pct, 3)


# ---------------------------------------------------------------------------
# Scoring (aus main.py ausgelagert, damit der Backtest dieselbe Bewertung nutzt)
# ---------------------------------------------------------------------------
def score_analysis(analysis: Dict[str, Any]) -> Tuple[float, List[str]]:
    """6-Faktor-Konfluenz-Score (5..99) und Begruendungen fuer ein Analyse-Ergebnis."""
    indicators = analysis.get("indicators", {})
    trend_data = indicators.get("trend_1h", {})
    vol_data = indicators.get("vol_analysis", {})
    candle_data = indicators.get("candle_pattern", {})
    macd_data = indicators.get("macd", {})
    div_data = indicators.get("rsi_div", {})
    setup = analysis.get("trade_setup", {})
    signal = analysis.get("signal")

    score = 30.0
    reasons: List[str] = []
    if signal == "BUY":
        score += 20.0
        reasons.append(f"Long-Signal: {analysis.get('signal_label')}")
        if trend_data.get("regime") in ["BULLISH_UPTREND", "PULLBACK_SUPPORT"]:
            score += 15.0
            reasons.append(f"1h-Trend intakt ({trend_data.get('label')})")
        if candle_data.get("is_bullish"):
            score += 12.0
            reasons.append(f"Reversal-Kerze ({candle_data.get('label')})")
        if vol_data.get("buyer_ratio", 50) >= 52.0 or vol_data.get("is_surge"):
            score += 10.0
            reasons.append(f"Kaeufer dominieren ({vol_data.get('buyer_ratio')}%)")
        if macd_data.get("status") in ["BULLISH", "BULLISH_CROSS"]:
            score += 8.0
            reasons.append("MACD bullisch")
        if div_data.get("has_bullish_div"):
            score += 15.0
            reasons.append("Smart Money RSI-Divergenz")
    elif signal == "SELL":
        score += 20.0
        reasons.append(f"Short-Signal: {analysis.get('signal_label')}")
        if trend_data.get("regime") == "BEARISH_DOWNTREND":
            score += 15.0
            reasons.append("1h-Abwaertstrend bestaetigt")
        if candle_data.get("pattern") == "BEARISH_REJECTION":
            score += 12.0
            reasons.append(f"Rejection-Kerze ({candle_data.get('label')})")
        if vol_data.get("buyer_ratio", 50) < 45.0:
            score += 10.0
            reasons.append(f"Verkaeufer dominieren ({100 - vol_data.get('buyer_ratio', 50):.0f}%)")
        if macd_data.get("status") in ["BEARISH", "BEARISH_CROSS"]:
            score += 8.0
            reasons.append("MACD baerisch")
    else:
        score -= 15.0
        reasons.append("Kein klares Signal (Warten)")

    sl_pct = float(setup.get("stop_loss_pct", 1.5))
    tp2_pct = float(setup.get("take_profit_2_pct", 3.0))
    if sl_pct > 0 and (tp2_pct / sl_pct) >= 2.0:
        score += 10.0
        reasons.append(f"Solides CRV ({setup.get('crv', '')})")

    return max(5.0, min(99.0, round(score, 1))), reasons


# ---------------------------------------------------------------------------
# Performance-Kennzahlen
# ---------------------------------------------------------------------------
def compute_performance(journal: List[Dict[str, Any]], initial_capital: float = 10000.0) -> Dict[str, Any]:
    """Profi-Kennzahlen aus dem Trade-Journal (neueste zuerst)."""
    trades = sorted(journal, key=lambda t: int(t.get("closed_at", 0)))
    n = len(trades)
    if n == 0:
        return {"total_trades": 0, "message": "Noch keine abgeschlossenen Trades."}

    pnls = [float(t.get("pnl_usdt", 0.0)) for t in trades]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p <= 0]
    gross_win = sum(wins)
    gross_loss = -sum(losses)
    avg_win = gross_win / len(wins) if wins else 0.0
    avg_loss = gross_loss / len(losses) if losses else 0.0  # positiver Betrag
    win_rate = len(wins) / n
    profit_factor = (gross_win / gross_loss) if gross_loss > 0 else (None if gross_win == 0 else 999.0)

    equity = float(initial_capital)
    peak = equity
    max_dd = 0.0
    max_dd_pct = 0.0
    curve = []
    for t, p in zip(trades, pnls):
        equity += p
        peak = max(peak, equity)
        dd = peak - equity
        max_dd = max(max_dd, dd)
        max_dd_pct = max(max_dd_pct, (dd / peak * 100.0) if peak > 0 else 0.0)
        curve.append({"t": int(t.get("closed_at", 0)), "equity": round(equity, 2)})

    best_streak = worst_streak = cur_w = cur_l = 0
    for p in pnls:
        if p > 0:
            cur_w += 1
            cur_l = 0
        else:
            cur_l += 1
            cur_w = 0
        best_streak = max(best_streak, cur_w)
        worst_streak = max(worst_streak, cur_l)

    def group(key_fn) -> List[Dict[str, Any]]:
        agg: Dict[str, Dict[str, float]] = {}
        for t in trades:
            k = key_fn(t)
            a = agg.setdefault(k, {"trades": 0, "pnl": 0.0, "wins": 0})
            a["trades"] += 1
            a["pnl"] += float(t.get("pnl_usdt", 0.0))
            a["wins"] += 1 if float(t.get("pnl_usdt", 0.0)) > 0 else 0
        rows = [{"key": k, "trades": int(a["trades"]), "pnl_usdt": round(a["pnl"], 2),
                 "win_rate_pct": round(a["wins"] / a["trades"] * 100.0, 1)} for k, a in agg.items()]
        return sorted(rows, key=lambda r: r["pnl_usdt"], reverse=True)

    def reason_key(t: Dict[str, Any]) -> str:
        r = str(t.get("exit_reason", "Unbekannt"))
        r = r.split(" (")[0]
        return r[:40]

    holds = [(int(t.get("closed_at", 0)) - int(t.get("entered_at", 0))) / 60.0
             for t in trades if t.get("entered_at") and t.get("closed_at")]

    return {
        "total_trades": n,
        "win_rate_pct": round(win_rate * 100.0, 1),
        "net_pnl_usdt": round(sum(pnls), 2),
        "total_fees_usdt": round(sum(float(t.get("fees_usdt", 0.0)) for t in trades), 2),
        "profit_factor": round(profit_factor, 2) if profit_factor is not None else None,
        "expectancy_usdt": round(sum(pnls) / n, 3),
        "avg_win_usdt": round(avg_win, 2),
        "avg_loss_usdt": round(-avg_loss, 2),
        "payoff_ratio": round(avg_win / avg_loss, 2) if avg_loss > 0 else None,
        "breakeven_win_rate_pct": round(avg_loss / (avg_win + avg_loss) * 100.0, 1) if (avg_win + avg_loss) > 0 else None,
        "max_drawdown_usdt": round(max_dd, 2),
        "max_drawdown_pct": round(max_dd_pct, 2),
        "best_win_streak": best_streak,
        "worst_loss_streak": worst_streak,
        "avg_hold_minutes": round(sum(holds) / len(holds), 1) if holds else None,
        "by_coin": group(lambda t: str(t.get("coin", t.get("symbol", "?")))),
        "by_exit_reason": group(reason_key),
        "by_setup": group(lambda t: str(t.get("setup", "?"))),
        "equity_curve": curve[-200:],
    }
