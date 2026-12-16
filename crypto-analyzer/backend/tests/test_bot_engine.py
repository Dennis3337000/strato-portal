"""Integrationstest des Bot-Lebenszyklus mit Fake-Boerse (kein Netzwerk, temporaeres Datenverzeichnis)."""
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import bot_engine  # noqa: E402


def candidate(sym="ETHUSDT", price=100.0, score=90.0):
    return {"symbol": sym, "coin": sym.replace("USDT", ""), "current_price": price, "signal": "BUY",
            "signal_label": "KAUFEN (TREND-PULLBACK BOUNCE)", "score": score, "rsi_15m": 45.0,
            "range_position_pct": 30.0, "distance_to_buy_pct": 0.0, "trend_regime": "BULLISH_UPTREND",
            "stop_loss": price * 0.98, "take_profit_1": price * 1.03, "take_profit_2": price * 1.056}


class BotEngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self.patches = [
            mock.patch.object(bot_engine, "DATA_DIR", d),
            mock.patch.object(bot_engine, "CONFIG_FILE", os.path.join(d, "bot_config.json")),
            mock.patch.object(bot_engine, "POSITIONS_FILE", os.path.join(d, "active_positions.json")),
            mock.patch.object(bot_engine, "JOURNAL_FILE", os.path.join(d, "trade_journal.json")),
            mock.patch.object(bot_engine.binance_trader, "get_account_balance",
                              return_value={"success": True, "usdt_free": 10000.0, "balances": []}),
            mock.patch.object(bot_engine.binance_trader, "format_order_quantity", side_effect=lambda s, q: round(q, 3)),
            mock.patch.object(bot_engine.binance_trader, "create_order", side_effect=self.fake_order),
            mock.patch.object(bot_engine.binance_trader, "is_testnet_mode", return_value=True),
            mock.patch.object(bot_engine.binance_trader, "get_trading_mode", return_value="SPOT"),
            mock.patch.object(bot_engine.binance_trader, "get_api_credentials", return_value={"is_configured": True}),
            mock.patch.object(bot_engine.telegram_notifier, "notify_trade_opened"),
            mock.patch.object(bot_engine.telegram_notifier, "notify_trade_closed"),
        ]
        for p in self.patches:
            p.start()
        with open(bot_engine.CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump({"enabled": True, "trading_mode": "SPOT", "order_size_usdt": 50.0, "min_score": 75.0,
                       "max_open_positions": 5, "cooldown_minutes": 0, "enable_smart_dca": False}, f)
        self.orders = []

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def fake_order(self, **kw):
        self.orders.append(kw)
        qty = kw.get("quantity", 0.0)
        return {"success": True, "data": {"executedQty": qty, "fills": [], "cummulativeQuoteQty": kw.get("quote_order_qty", 0)}}

    def open_one(self, sym="ETHUSDT", price=100.0):
        analysis = {"trade_setup": {"stop_loss": price * 0.98, "take_profit_1": price * 1.03,
                                    "take_profit_2": price * 1.056}, "rsi_15m": 45.0, "range_position_pct": 30.0}
        bot_engine.scan_and_open_new_trades(
            analysis_func=lambda s: analysis,
            best_pick_func=lambda: {"all_evaluated": [candidate(sym, price)], "best_pick": None},
            btc_regime_func=lambda: {"allow_altcoin_buys": True})
        return bot_engine.load_positions()

    def test_open_then_stop_loss_closes_with_fees_and_current_price(self):
        positions = self.open_one()
        self.assertEqual(len(positions), 1)
        pos = positions[0]
        self.assertGreater(pos["initial_risk_pct"], 1.5)
        self.assertEqual(pos["setup"], "DIP")

        bot_engine.check_open_positions_lifecycle(lambda s: 97.0, lambda s: {"rsi_15m": 40, "range_position_pct": 20})
        self.assertEqual(bot_engine.load_positions(), [])
        journal = bot_engine.load_journal()
        self.assertEqual(len(journal), 1)
        t = journal[0]
        self.assertEqual(t["exit_price"], 97.0)          # echter Tick-Kurs, nicht ein alter Cache-Wert
        self.assertLess(t["pnl_usdt"], t["gross_pnl_usdt"])  # Gebuehren abgezogen
        self.assertGreater(t["fees_usdt"], 0)
        self.assertIn("Stop-Loss", t["exit_reason"])

    def test_double_close_is_prevented(self):
        pos_id = self.open_one()[0]["id"]
        first = bot_engine.close_active_position(pos_id, "manuell", exit_price=101.0)
        second = bot_engine.close_active_position(pos_id, "manuell", exit_price=101.0)
        self.assertTrue(first["success"])
        self.assertFalse(second["success"])
        self.assertEqual(len(bot_engine.load_journal()), 1)

    def test_status_does_not_resurrect_closed_positions(self):
        pos_id = self.open_one()[0]["id"]

        def slow_price(sym):
            # waehrend der Status-Abruf auf den Kurs wartet, schliesst der Bot die Position
            bot_engine.close_active_position(pos_id, "parallel", exit_price=100.5)
            return 100.0

        bot_engine.get_bot_status(price_provider_func=slow_price)
        self.assertEqual(bot_engine.load_positions(), [])

    def test_lifecycle_merge_keeps_position_closed_in_parallel(self):
        pos_id = self.open_one()[0]["id"]

        def price(sym):
            bot_engine.close_active_position(pos_id, "Panik", exit_price=100.0)
            return 100.2

        bot_engine.check_open_positions_lifecycle(price, lambda s: {"rsi_15m": 50, "range_position_pct": 50})
        self.assertEqual(bot_engine.load_positions(), [])
        self.assertEqual(len(bot_engine.load_journal()), 1)

    def test_loss_streak_blocks_new_entries(self):
        now = int(time.time())
        bot_engine.save_journal([{"symbol": "BTCUSDT", "coin": "BTC", "pnl_usdt": -1.0, "closed_at": now - 60 * i}
                                 for i in range(1, 5)])
        self.assertEqual(self.open_one(), [])

    def test_short_unrealized_pnl_in_status_is_side_aware(self):
        pos_id = self.open_one()[0]["id"]
        positions = bot_engine.load_positions()
        positions[0]["side"] = "SHORT"
        bot_engine.save_positions(positions)
        status = bot_engine.get_bot_status(price_provider_func=lambda s: 98.0)
        self.assertGreater(status["open_positions"][0]["unrealized_pnl_usdt"], 0)

    def test_config_gets_safe_defaults(self):
        cfg = bot_engine.load_config()
        self.assertEqual(cfg["exit_mode"], "adaptive")
        self.assertTrue(cfg["require_1h_uptrend"])
        self.assertEqual(cfg["order_size_usdt"], 50.0)  # gespeicherter Wert bleibt


if __name__ == "__main__":
    unittest.main()
