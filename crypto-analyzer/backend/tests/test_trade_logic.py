import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import trade_logic as tl  # noqa: E402

NOW = 1_800_000_000


def long_pos(**kw):
    pos = {"side": "LONG", "entry_price": 100.0, "stop_loss": 98.0, "take_profit_1": 103.0,
           "take_profit_2": 105.6, "initial_risk_pct": 2.0, "entered_at": NOW}
    pos.update(kw)
    return pos


def short_pos(**kw):
    pos = {"side": "SHORT", "entry_price": 100.0, "stop_loss": 102.0, "take_profit_1": 97.0,
           "take_profit_2": 94.4, "initial_risk_pct": 2.0, "entered_at": NOW}
    pos.update(kw)
    return pos


class PnlTests(unittest.TestCase):
    def test_long_win_without_fees(self):
        r = tl.calc_trade_pnl("LONG", 100, 103, 50, 1, 0.0)
        self.assertEqual(r["pnl_usdt"], 1.5)

    def test_short_profits_from_falling_price(self):
        r = tl.calc_trade_pnl("SHORT", 100, 97, 50, 1, 0.0)
        self.assertEqual(r["pnl_usdt"], 1.5)

    def test_fees_reduce_pnl(self):
        gross = tl.calc_trade_pnl("LONG", 100, 100, 100, 1, 0.0)["pnl_usdt"]
        net = tl.calc_trade_pnl("LONG", 100, 100, 100, 1, 0.1)["pnl_usdt"]
        self.assertEqual(gross, 0.0)
        self.assertAlmostEqual(net, -0.2, places=2)

    def test_leverage_multiplies_and_loss_is_capped_at_margin(self):
        r = tl.calc_trade_pnl("LONG", 100, 50, 50, 10, 0.0)
        self.assertEqual(r["pnl_usdt"], -50.0)

    def test_short_loss_with_rising_price(self):
        r = tl.calc_trade_pnl("SHORT", 100, 102, 50, 1, 0.0)
        self.assertEqual(r["pnl_usdt"], -1.0)


class ExitTests(unittest.TestCase):
    cfg = {"exit_mode": "adaptive", "trading_mode": "SPOT"}

    def test_stop_loss_long(self):
        self.assertTrue(tl.evaluate_exit(long_pos(), 97.9, self.cfg, NOW)["close"])
        self.assertFalse(tl.evaluate_exit(long_pos(), 98.5, self.cfg, NOW)["close"])

    def test_stop_loss_short(self):
        self.assertTrue(tl.evaluate_exit(short_pos(), 102.1, self.cfg, NOW)["close"])
        self.assertFalse(tl.evaluate_exit(short_pos(), 101.0, self.cfg, NOW)["close"])

    def test_tp2_closes(self):
        r = tl.evaluate_exit(long_pos(), 105.7, self.cfg, NOW)
        self.assertTrue(r["close"])
        self.assertIn("Take-Profit 2", r["reason"])

    def test_tp1_moves_stop_above_entry_by_fees(self):
        r = tl.evaluate_exit(long_pos(), 103.1, self.cfg, NOW)
        self.assertFalse(r["close"])
        self.assertTrue(r["updates"]["tp1_reached"])
        self.assertGreater(r["updates"]["stop_loss"], 100.0)

    def test_tp1_stop_for_short_is_below_entry(self):
        r = tl.evaluate_exit(short_pos(), 96.9, self.cfg, NOW)
        self.assertLess(r["updates"]["stop_loss"], 100.0)

    def test_stop_never_gets_worse(self):
        pos = long_pos(stop_loss=101.0)
        r = tl.evaluate_exit(pos, 103.1, self.cfg, NOW)
        self.assertNotIn("stop_loss", r["updates"])

    def test_adaptive_trailing_waits_for_one_r(self):
        # +1.0 % Gewinn bei 2 % Risiko = 0.5R -> kein Trailing, auch bei Rueckgang
        pos = long_pos(peak_price=101.0)
        self.assertFalse(tl.evaluate_exit(pos, 100.4, self.cfg, NOW)["close"])

    def test_adaptive_trailing_closes_after_giveback(self):
        # Peak +2.4 % (1.2R), Giveback 0.6R = 1.2 % -> bei +1.1 % raus
        pos = long_pos(peak_price=102.4)
        r = tl.evaluate_exit(pos, 101.1, self.cfg, NOW)
        self.assertTrue(r["close"])
        self.assertIn("Trailing", r["reason"])

    def test_legacy_mode_keeps_old_trigger(self):
        cfg = {"exit_mode": "legacy"}
        # Legacy: ab +1.5 % Gewinn und 0.8 % Pullback vom Bestwert
        pos = long_pos(peak_price=102.9)
        self.assertTrue(tl.evaluate_exit(pos, 102.0, cfg, NOW)["close"])
        # unter +1.5 % Gewinn greift der Legacy-Trailing nicht
        self.assertFalse(tl.evaluate_exit(long_pos(peak_price=102.0), 101.1, cfg, NOW)["close"])

    def test_time_stop(self):
        cfg = dict(self.cfg, max_hold_hours=24)
        pos = long_pos(entered_at=NOW - 25 * 3600)
        r = tl.evaluate_exit(pos, 100.2, cfg, NOW)
        self.assertTrue(r["close"])
        self.assertIn("Time-Stop", r["reason"])

    def test_time_stop_spares_winners(self):
        cfg = dict(self.cfg, max_hold_hours=24)
        pos = long_pos(entered_at=NOW - 25 * 3600, peak_price=101.5)
        self.assertFalse(tl.evaluate_exit(pos, 101.5, cfg, NOW)["close"])

    def test_peak_tracks_lowest_for_short(self):
        r = tl.evaluate_exit(short_pos(peak_price=99.0), 98.0, self.cfg, NOW)
        self.assertEqual(r["updates"]["peak_price"], 98.0)


class SizingTests(unittest.TestCase):
    def test_default_is_fixed_size(self):
        self.assertEqual(tl.compute_order_size({"order_size_usdt": 50}, 2.0), 50.0)

    def test_risk_sizing_scales_inversely_with_stop_distance(self):
        cfg = {"order_size_usdt": 50, "risk_per_trade_usdt": 2.0, "max_order_size_usdt": 500}
        wide = tl.compute_order_size(cfg, 4.0)
        tight = tl.compute_order_size(cfg, 1.0)
        self.assertEqual(wide, 50.0)    # 2/0.04 = 50
        self.assertEqual(tight, 200.0)  # 2/0.01 = 200

    def test_risk_sizing_respects_cap(self):
        cfg = {"order_size_usdt": 50, "risk_per_trade_usdt": 5.0, "max_order_size_usdt": 120}
        self.assertEqual(tl.compute_order_size(cfg, 1.0), 120.0)


class StreakTests(unittest.TestCase):
    def journal(self, pnls, t0=NOW - 600):
        return [{"pnl_usdt": p, "closed_at": t0 - i * 60} for i, p in enumerate(pnls)]

    def test_counts_only_the_current_streak(self):
        self.assertEqual(tl.consecutive_losses(self.journal([-1, -2, 3, -1]))[0], 2)

    def test_pause_triggers_and_expires(self):
        cfg = {"max_consecutive_losses": 3, "loss_streak_pause_minutes": 60}
        j = self.journal([-1, -1, -1, 2])
        self.assertIsNotNone(tl.loss_streak_pause_active(j, cfg, NOW))
        self.assertIsNone(tl.loss_streak_pause_active(j, cfg, NOW + 2 * 3600))

    def test_no_pause_after_win(self):
        cfg = {"max_consecutive_losses": 3, "loss_streak_pause_minutes": 60}
        self.assertIsNone(tl.loss_streak_pause_active(self.journal([2, -1, -1, -1]), cfg, NOW))


class EntryTests(unittest.TestCase):
    base = {"score": 80, "signal": "BUY", "range_position_pct": 30, "rsi_15m": 42, "signal_label": "KAUFEN"}

    def test_dip_entry(self):
        self.assertEqual(tl.entry_setup_type(self.base, {"min_score": 70}), "DIP")

    def test_low_score_rejected(self):
        self.assertIsNone(tl.entry_setup_type(dict(self.base, score=60), {"min_score": 70}))

    def test_btc_guard_blocks_longs(self):
        self.assertIsNone(tl.entry_setup_type(self.base, {"min_score": 70}, btc_allows_longs=False))

    def test_short_only_in_futures(self):
        cand = dict(self.base, signal="SELL", range_position_pct=80, rsi_15m=66)
        self.assertIsNone(tl.entry_setup_type(cand, {"min_score": 70, "trading_mode": "SPOT"}))
        self.assertEqual(tl.entry_setup_type(cand, {"min_score": 70, "trading_mode": "FUTURES"}), "SHORT")


class PerformanceTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(tl.compute_performance([])["total_trades"], 0)

    def test_metrics(self):
        j = [{"pnl_usdt": p, "closed_at": 1000 + i, "entered_at": 900 + i, "coin": "BTC", "exit_reason": "Stop-Loss erreicht (x)"}
             for i, p in enumerate([10, -5, 10, -5])]
        perf = tl.compute_performance(j, 1000)
        self.assertEqual(perf["win_rate_pct"], 50.0)
        self.assertEqual(perf["profit_factor"], 2.0)
        self.assertEqual(perf["net_pnl_usdt"], 10.0)
        self.assertEqual(perf["max_drawdown_usdt"], 5.0)
        self.assertEqual(perf["payoff_ratio"], 2.0)
        self.assertAlmostEqual(perf["breakeven_win_rate_pct"], 33.3, places=1)


if __name__ == "__main__":
    unittest.main()
