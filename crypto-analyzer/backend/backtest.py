"""Walk-Forward-Backtest fuer den Crypto-Bot.

Spielt historische Binance-Kerzen (oeffentliche Daten, keine API-Keys noetig) Kerze fuer Kerze durch
und nutzt dabei DIESELBE Signal-, Scoring-, Einstiegs- und Exit-Logik wie der Live-Bot
(main.compute_trading_analysis, trade_logic.*). So lassen sich Aenderungen messen statt raten.

Beispiele (im Ordner backend/):
    python backtest.py --days 30
    python backtest.py --days 60 --min-score 75 --variants legacy,adaptive
    python backtest.py --days 30 --mode FUTURES --json ergebnis.json

Annahmen: Einstieg zum Eroeffnungskurs der naechsten 15m-Kerze, Slippage + Gebuehren pro Seite,
innerhalb einer Kerze wird der ungeuenstigere Extremwert zuerst gepruft (konservativ), 1h-Kerzen
nur abgeschlossen (kein Look-ahead). Ein Backtest ist KEINE Gewinn-Garantie: vergangene Daten,
begrenzter Zeitraum, Parameter koennen auf diese Daten ueberangepasst sein (siehe Out-of-sample-Hälften).
"""
import argparse
import bisect
import json
import os
import sys
import time
from typing import Any, Dict, List, Optional

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import main as portal  # noqa: E402  (Signal-Logik + Proxy-Konfiguration)
import trade_logic as tl  # noqa: E402

CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backtest_cache")
BASE_URL = "https://fapi.binance.com/fapi/v1/klines"
INTERVAL_MS = {"15m": 15 * 60 * 1000, "1h": 60 * 60 * 1000}
WARMUP_15M = 220  # 50 1h-Kerzen + Puffer


# ---------------------------------------------------------------------------
# Daten
# ---------------------------------------------------------------------------
def fetch_klines(symbol: str, interval: str, start_ms: int, end_ms: int) -> List[List[Any]]:
    """Laedt Kerzen seitenweise (max. 1500 pro Anfrage) mit lokalem Cache."""
    os.makedirs(CACHE_DIR, exist_ok=True)
    day = time.strftime("%Y%m%d", time.gmtime(end_ms / 1000))
    cache_file = os.path.join(CACHE_DIR, f"{symbol}_{interval}_{start_ms // 86_400_000}_{day}.json")
    if os.path.exists(cache_file):
        with open(cache_file, "r", encoding="utf-8") as f:
            return json.load(f)

    out: List[List[Any]] = []
    cursor = start_ms
    while cursor < end_ms:
        resp = requests.get(BASE_URL, params={"symbol": symbol, "interval": interval, "startTime": cursor,
                                              "endTime": end_ms, "limit": 1500},
                            proxies=portal.PROXIES, timeout=30)
        resp.raise_for_status()
        batch = resp.json()
        if not batch:
            break
        out.extend(batch)
        cursor = int(batch[-1][0]) + INTERVAL_MS[interval]
        if len(batch) < 2:
            break
        time.sleep(0.15)
    # nur abgeschlossene Kerzen
    now_ms = int(time.time() * 1000)
    out = [k for k in out if int(k[6]) < now_ms]
    with open(cache_file, "w", encoding="utf-8") as f:
        json.dump(out, f)
    return out


class SymbolData:
    def __init__(self, symbol: str, k15: List[List[Any]], k1h: List[List[Any]]):
        self.symbol = symbol
        self.k15 = k15
        self.k1h = k1h
        self.idx15 = {int(k[0]): i for i, k in enumerate(k15)}
        self.close_1h = [int(k[6]) for k in k1h]


# ---------------------------------------------------------------------------
# Signale vorberechnen (unabhaengig vom Exit-Modus -> nur einmal rechnen)
# ---------------------------------------------------------------------------
def window_1h(sd: SymbolData, close_ms: int, n: int) -> List[List[Any]]:
    end = bisect.bisect_right(sd.close_1h, close_ms)
    return sd.k1h[max(0, end - n):end]


def precompute_signals(data: Dict[str, SymbolData], btc: SymbolData) -> Dict[int, Dict[str, Any]]:
    """{open_time_ms: {"btc": regime, "cands": {symbol: candidate}}} fuer jede 15m-Kerze."""
    timeline: Dict[int, Dict[str, Any]] = {}
    times = [int(k[0]) for k in btc.k15][WARMUP_15M:]
    for t in times:
        bi = btc.idx15[t]
        close_ms = int(btc.k15[bi][6])
        regime = portal.compute_btc_regime(window_1h(btc, close_ms, 48), btc.k15[bi - 19:bi + 1])
        cands: Dict[str, Any] = {}
        for sym, sd in data.items():
            i = sd.idx15.get(t)
            if i is None or i < 60:
                continue
            w1h = window_1h(sd, close_ms, 50)
            if len(w1h) < 30:
                continue
            try:
                a = portal.compute_trading_analysis(sym, sd.k15[i - 44:i + 1], w1h, regime)
            except Exception:
                continue
            score, _ = tl.score_analysis(a)
            setup = a["trade_setup"]
            cands[sym] = {
                "symbol": sym, "coin": sym.replace("USDT", ""), "current_price": a["current_price"],
                "signal": a["signal"], "signal_label": a["signal_label"], "score": score,
                "rsi_15m": a["rsi_15m"], "range_position_pct": a["range_position_pct"],
                "stop_loss": setup["stop_loss"], "take_profit_1": setup["take_profit_1"],
                "take_profit_2": setup["take_profit_2"],
                "trend_regime": a["indicators"]["trend_1h"].get("regime"),
            }
        timeline[t] = {"btc": regime, "cands": cands}
    return timeline


# ---------------------------------------------------------------------------
# Simulation
# ---------------------------------------------------------------------------
def simulate(data: Dict[str, SymbolData], timeline: Dict[int, Dict[str, Any]], cfg: Dict[str, Any],
             slippage_pct: float, initial_capital: float) -> Dict[str, Any]:
    fee = tl.fee_pct_per_side(cfg)
    mode = str(cfg.get("trading_mode", "SPOT")).upper()
    max_pos = int(cfg.get("max_open_positions", 5))
    cooldown = int(cfg.get("cooldown_minutes", 5)) * 60
    positions: Dict[str, Dict[str, Any]] = {}
    journal: List[Dict[str, Any]] = []   # neueste zuerst (wie der Live-Bot)
    last_closed: Dict[str, int] = {}
    slip = slippage_pct / 100.0

    def fill_exit(pos: Dict[str, Any], reason: str, tick: float) -> float:
        is_short = pos["side"] == "SHORT"
        if "Stop-Loss" in reason or "Break-Even" in reason:
            px = float(pos["stop_loss"])
        elif "Take-Profit 2" in reason:
            px = float(pos["take_profit_2"])
        else:
            px = tick
        return px * (1.0 + slip) if is_short else px * (1.0 - slip)

    for t in sorted(timeline):
        step = timeline[t]
        now_ts = t // 1000 + 900

        # 1. Offene Positionen auf dieser Kerze verwalten
        for sym in list(positions):
            pos = positions[sym]
            sd = data[sym]
            i = sd.idx15.get(t)
            if i is None:
                continue
            k = sd.k15[i]
            o, h, l, c = float(k[1]), float(k[2]), float(k[3]), float(k[4])
            is_short = pos["side"] == "SHORT"
            ticks = [(h, False), (l, False), (c, True)] if is_short else [(l, False), (h, False), (c, True)]
            cand = step["cands"].get(sym)
            closed = False
            for px, is_close in ticks:
                rsi = cand["rsi_15m"] if (is_close and cand) else None
                rng = cand["range_position_pct"] if (is_close and cand) else None
                res = tl.evaluate_exit(pos, px, cfg, now_ts, rsi=rsi, range_pos=rng)
                pos.update(res["updates"])
                if res["close"]:
                    exit_px = fill_exit(pos, res["reason"], px)
                    pnl = tl.calc_trade_pnl(pos["side"], pos["entry_price"], exit_px, pos["margin"], pos["leverage"], fee)
                    journal.insert(0, {
                        "coin": pos["coin"], "symbol": sym, "side": pos["side"], "entry_price": pos["entry_price"],
                        "exit_price": exit_px, "entered_at": pos["entered_at"], "closed_at": now_ts,
                        "exit_reason": res["reason"], "setup": pos["setup"], **pnl,
                    })
                    last_closed[sym] = now_ts
                    del positions[sym]
                    closed = True
                    break
            if closed:
                continue

        # 2. Neue Einstiege (Entscheidung am Kerzenende, Fill zum Open der naechsten Kerze)
        if tl.loss_streak_pause_active(journal, cfg, now_ts) or tl.performance_guard_pause(journal, cfg, now_ts):
            continue
        btc_ok = step["btc"].get("allow_altcoin_buys", True)
        if cfg.get("btc_strict"):
            btc_ok = step["btc"].get("status") == "BULLISH"
        cands = sorted(step["cands"].values(), key=lambda c: c["score"], reverse=True)
        opened = 0
        for cand in cands:
            if len(positions) >= max_pos or opened >= int(cfg.get("max_new_per_cycle", 2)):
                break
            sym = cand["symbol"]
            if sym in positions or (now_ts - last_closed.get(sym, 0)) < cooldown:
                continue
            setup = tl.entry_setup_type(cand, cfg, btc_allows_longs=btc_ok)
            if not setup:
                continue
            sd = data[sym]
            i = sd.idx15.get(t)
            if i is None or i + 1 >= len(sd.k15):
                continue
            side = "SHORT" if cand["signal"] == "SELL" else "LONG"
            raw_open = float(sd.k15[i + 1][1])
            entry = raw_open * (1.0 - slip) if side == "SHORT" else raw_open * (1.0 + slip)
            sl, tp1, tp2, risk_pct = tl.build_position_levels(side, entry, cand["stop_loss"],
                                                             cand["take_profit_1"], cand["take_profit_2"])
            if mode == "SPOT":
                leverage = 1
            else:
                import bot_engine
                leverage = bot_engine.calculate_ai_leverage(cand["score"], risk_pct, cfg)
            margin = tl.compute_order_size(cfg, risk_pct, leverage)
            positions[sym] = {
                "coin": cand["coin"], "side": side, "entry_price": entry, "stop_loss": sl,
                "take_profit_1": tp1, "take_profit_2": tp2, "initial_risk_pct": risk_pct,
                "peak_price": entry, "tp1_reached": False, "leverage": leverage, "margin": margin,
                "entered_at": (t + 900_000) // 1000, "setup": setup,
            }
            opened += 1

    perf = tl.compute_performance(journal, initial_capital)
    half = len(journal) // 2
    chrono = list(reversed(journal))
    perf_first = tl.compute_performance(chrono[:half], initial_capital) if half >= 3 else None
    perf_second = tl.compute_performance(chrono[half:], initial_capital) if half >= 3 else None
    return {"perf": perf, "first_half": perf_first, "second_half": perf_second, "open_at_end": len(positions)}


VARIANTS = {
    "legacy": {"exit_mode": "legacy", "require_1h_uptrend": False, "guard_window_trades": 0,
               "max_consecutive_losses": 0},   # altes Verhalten komplett
    "legacy_exit": {"exit_mode": "legacy"},   # nur alte Exits, neue Filter an
    "adaptive": {"exit_mode": "adaptive"},
    "adaptive_ts24": {"exit_mode": "adaptive", "max_hold_hours": 24},
}


def fmt(perf: Optional[Dict[str, Any]]) -> str:
    if not perf or not perf.get("total_trades"):
        return "keine Trades"
    pf = perf["profit_factor"]
    return (f"{perf['total_trades']:>4} Trades | Win {perf['win_rate_pct']:>5.1f}% | PF {pf if pf is not None else '-':>5} | "
            f"Netto {perf['net_pnl_usdt']:>+9.2f} | Erwartung {perf['expectancy_usdt']:>+7.3f}/Trade | "
            f"MaxDD {perf['max_drawdown_usdt']:>7.2f} ({perf['max_drawdown_pct']:.2f}%) | Gebuehren {perf['total_fees_usdt']:.2f}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Walk-Forward-Backtest des Crypto-Bots")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--symbols", default="", help="Komma-getrennt, Standard: alle Coins des Bots")
    ap.add_argument("--variants", default="legacy,adaptive,adaptive_ts24")
    ap.add_argument("--mode", default="SPOT", choices=["SPOT", "FUTURES"])
    ap.add_argument("--min-score", type=float, default=75.0)
    ap.add_argument("--order-size", type=float, default=50.0)
    ap.add_argument("--max-positions", type=int, default=5)
    ap.add_argument("--slippage", type=float, default=0.03, help="Slippage pro Seite in Prozent")
    ap.add_argument("--capital", type=float, default=10000.0)
    ap.add_argument("--json", default="", help="Ergebnis zusaetzlich als JSON speichern")
    args = ap.parse_args()

    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()] or \
              [c["symbol"] for c in portal.COINS_CATALOG]
    if "BTCUSDT" not in symbols:
        symbols.insert(0, "BTCUSDT")

    end_ms = int(time.time() * 1000)
    start_ms = end_ms - args.days * 86_400_000
    print(f"Lade {len(symbols)} Symbole, {args.days} Tage (15m + 1h) ...")
    data: Dict[str, SymbolData] = {}
    for sym in symbols:
        try:
            k15 = fetch_klines(sym, "15m", start_ms, end_ms)
            k1h = fetch_klines(sym, "1h", start_ms - 60 * 3_600_000, end_ms)
            if len(k15) > WARMUP_15M + 50:
                data[sym] = SymbolData(sym, k15, k1h)
            else:
                print(f"  {sym}: zu wenig Daten, uebersprungen")
        except Exception as e:  # einzelne Coins duerfen ausfallen
            print(f"  {sym}: Fehler {type(e).__name__}: {str(e)[:80]}")
    if "BTCUSDT" not in data:
        sys.exit("BTCUSDT-Daten fehlen - Abbruch.")

    print("Berechne Signale (einmalig) ...")
    t0 = time.time()
    timeline = precompute_signals(data, data["BTCUSDT"])
    print(f"  {len(timeline)} Kerzen x {len(data)} Coins in {time.time() - t0:.0f}s")

    # Buy&Hold-Vergleich (Gleichgewicht ueber alle Coins)
    bh = []
    first_t = min(timeline)
    for sym, sd in data.items():
        i = sd.idx15.get(first_t)
        if i is not None:
            bh.append(float(sd.k15[-1][4]) / float(sd.k15[i][1]) - 1.0)
    bh_pct = sum(bh) / len(bh) * 100 if bh else 0.0

    results: Dict[str, Any] = {}
    print(f"\nModus {args.mode} | min_score {args.min_score} | Ordergroesse {args.order_size} USDT | "
          f"Slippage {args.slippage}%/Seite | Gebuehr {tl.fee_pct_per_side({'trading_mode': args.mode})}%/Seite")
    print(f"Buy&Hold (gleichgewichtet, gleicher Zeitraum): {bh_pct:+.2f}%\n")
    for name in [v.strip() for v in args.variants.split(",") if v.strip()]:
        if name not in VARIANTS:
            print(f"Unbekannte Variante {name} (erlaubt: {', '.join(VARIANTS)})")
            continue
        cfg = dict(tl.BOT_DEFAULTS)
        cfg.update({"trading_mode": args.mode, "min_score": args.min_score, "order_size_usdt": args.order_size,
               "max_open_positions": args.max_positions, "cooldown_minutes": 5,
               "max_leverage": 10, "leverage_mode": "AI_DYNAMIC"})
        cfg.update(VARIANTS[name])
        res = simulate(data, timeline, cfg, args.slippage, args.capital)
        results[name] = res
        print(f"[{name}]")
        print(f"  gesamt        : {fmt(res['perf'])}")
        print(f"  1. Haelfte    : {fmt(res['first_half'])}")
        print(f"  2. Haelfte    : {fmt(res['second_half'])}")
        print(f"  Break-even-Trefferquote: {res['perf'].get('breakeven_win_rate_pct')}% | Payoff {res['perf'].get('payoff_ratio')}\n")

    if args.json:
        slim = {k: {"perf": {kk: vv for kk, vv in v["perf"].items() if kk != "equity_curve"}} for k, v in results.items()}
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump({"days": args.days, "buy_hold_pct": bh_pct, "results": slim}, f, indent=2)
        print(f"JSON gespeichert: {args.json}")


if __name__ == "__main__":
    main()
