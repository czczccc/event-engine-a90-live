"""Unit tests for the hysteresis percentage airbag (pct_airbag).

Run:  python -m unittest discover -s tests -v
Pure stdlib; touches only a temp directory.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from dynamic_loop import (  # noqa: E402
    DynamicLoopManager,
    _parse_pct_airbag,
    pct_airbag_new_state,
    pct_airbag_stakes,
    pct_airbag_step,
    pct_airbag_window_min,
)

DAY = 86400.0
HOLD = 3 * DAY
T0 = 1_800_000_000.0  # arbitrary epoch


def half(stake):
    """Same G1b half-stake formula as engine.py."""
    return max(5, int(stake) // 2)


class TestStakes(unittest.TestCase):
    def test_examples_at_1pct(self):
        self.assertEqual(pct_airbag_stakes(3000, 1.0), [6, 12, 30])
        self.assertEqual(pct_airbag_stakes(5000, 1.0), [10, 20, 50])
        self.assertEqual(pct_airbag_stakes(8500, 1.0), [17, 34, 85])
        self.assertEqual(pct_airbag_stakes(18600, 1.0), [37, 74, 186])

    def test_other_pcts(self):
        self.assertEqual(pct_airbag_stakes(5000, 0.8), [8, 16, 40])
        self.assertEqual(pct_airbag_stakes(5000, 0.5), [5, 10, 25])
        self.assertEqual(pct_airbag_stakes(4000, 0.8), [6, 13, 32])

    def test_clamp_5_250(self):
        self.assertEqual(pct_airbag_stakes(25000, 1.0), [50, 100, 250])
        self.assertEqual(pct_airbag_stakes(100000, 1.0), [200, 250, 250])
        self.assertEqual(pct_airbag_stakes(170, 0.8), [5, 5, 5])

    def test_round_half_up(self):
        # 6250 * 1% * 0.2 = 12.5 -> 13 (not banker's 12)
        self.assertEqual(pct_airbag_stakes(6250, 1.0)[0], 13)

    def test_cold_or_bad_anchor_fails_small(self):
        self.assertEqual(pct_airbag_stakes(None, 1.0), [5, 5, 5])
        self.assertEqual(pct_airbag_stakes(float("nan"), 1.0), [5, 5, 5])
        self.assertEqual(pct_airbag_stakes(-10, 1.0), [5, 5, 5])

    def test_half_stake_floor_5(self):
        self.assertEqual([half(x) for x in pct_airbag_stakes(170, 0.8)], [5, 5, 5])
        self.assertEqual([half(x) for x in pct_airbag_stakes(8500, 1.0)], [8, 17, 42])
        self.assertEqual([half(x) for x in pct_airbag_stakes(4000, 0.5)], [5, 5, 10])


class TestStep(unittest.TestCase):
    def run_series(self, st, series):
        evs = []
        for ts, eq in series:
            evs.append(pct_airbag_step(st, eq, ts, HOLD, 300.0)[0])
        return evs

    def test_init(self):
        st = pct_airbag_new_state()
        ev, _ = pct_airbag_step(st, 5000, T0, HOLD)
        self.assertEqual(ev, "init")
        self.assertEqual(st["anchor_eq"], 5000)

    def test_fast_down_is_immediate(self):
        st = pct_airbag_new_state()
        pct_airbag_step(st, 10000, T0, HOLD)
        ev, _ = pct_airbag_step(st, 8500, T0 + 60, HOLD)
        self.assertEqual(ev, "down")
        self.assertEqual(st["anchor_eq"], 8500)
        self.assertEqual(pct_airbag_stakes(st["anchor_eq"], 1.0), [17, 34, 85])

    def test_no_raise_same_day(self):
        st = pct_airbag_new_state()
        pct_airbag_step(st, 5000, T0, HOLD)
        self.run_series(st, [(T0 + 3600, 6500), (T0 + 7200, 6800)])
        self.assertEqual(st["anchor_eq"], 5000)

    def test_slow_up_to_rolling_3d_min(self):
        # Jay's example: anchor 5000, profit to 6500, 3 days dipping no lower than 6100
        st = pct_airbag_new_state()
        pct_airbag_step(st, 5000, T0, HOLD)
        series = [(T0 + 60, 6500)]
        t = T0 + 120
        while t < T0 + HOLD + 3600:
            series.append((t, 6100 if int(t // 3600) % 7 == 0 else 6600))
            t += 60
        self.run_series(st, series)
        # the 5000 sample (and the init instant) left the window -> anchor = 6100
        self.assertEqual(st["anchor_eq"], 6100)
        self.assertEqual(pct_airbag_stakes(st["anchor_eq"], 1.0), [12, 24, 61])

    def test_not_before_full_hold(self):
        st = pct_airbag_new_state()
        pct_airbag_step(st, 5000, T0, HOLD)
        # equity jumps and stays high, but only 2.9 days observed
        t = T0 + 60
        while t < T0 + 2.9 * DAY:
            pct_airbag_step(st, 7000, t, HOLD)
            t += 60
        self.assertEqual(st["anchor_eq"], 5000)

    def test_recent_dip_blocks_raise_until_it_ages_out(self):
        st = pct_airbag_new_state()
        pct_airbag_step(st, 5000, T0, HOLD)
        t = T0 + 60
        dip_ts = T0 + 2 * DAY
        while t < T0 + 6 * DAY:
            eq = 5500 if abs(t - dip_ts) < 60 else 7000
            ev, _ = pct_airbag_step(st, eq, t, HOLD)
            if t < dip_ts + HOLD:
                # 5000 init / 5500 dip still inside window -> raise at most to 5500
                self.assertLessEqual(st["anchor_eq"], 5500)
            t += 60
        self.assertEqual(st["anchor_eq"], 7000)

    def test_down_then_cannot_raise_for_3_days(self):
        st = pct_airbag_new_state()
        pct_airbag_step(st, 5000, T0, HOLD)
        t = T0 + 60
        while t < T0 + 4 * DAY:
            pct_airbag_step(st, 6000, t, HOLD)
            t += 60
        self.assertEqual(st["anchor_eq"], 6000)
        crash = t
        pct_airbag_step(st, 4000, crash, HOLD)
        self.assertEqual(st["anchor_eq"], 4000)
        t = crash + 60
        while t < crash + HOLD - 600:
            pct_airbag_step(st, 6000, t, HOLD)
            t += 60
        self.assertEqual(st["anchor_eq"], 4000)
        while t < crash + HOLD + 900:
            pct_airbag_step(st, 6000, t, HOLD)
            t += 60
        self.assertEqual(st["anchor_eq"], 6000)

    def test_window_never_shorter_than_hold(self):
        # with bucketing, a raise may come slightly late but never early
        st = pct_airbag_new_state()
        pct_airbag_step(st, 5000, T0 + 7, HOLD)
        t = T0 + 67
        raised_at = None
        while t < T0 + HOLD + 2000:
            ev, _ = pct_airbag_step(st, 9000, t, HOLD)
            if ev == "up" and raised_at is None:
                raised_at = t
            t += 60
        self.assertIsNotNone(raised_at)
        self.assertGreaterEqual(raised_at - (T0 + 7), HOLD)
        self.assertLess(raised_at - (T0 + 7), HOLD + 360 + 60)

    def test_deque_stays_small_and_window_min(self):
        st = pct_airbag_new_state()
        pct_airbag_step(st, 5000, T0, HOLD)
        t = T0
        for i in range(1, 6 * 1440):
            t = T0 + i * 60
            pct_airbag_step(st, 5000 + i, t, HOLD)  # monotonic rise, per minute
        self.assertLessEqual(len(st["minq"]), int(HOLD / 300) + 2)
        self.assertGreater(pct_airbag_window_min(st, t, HOLD), 5000)


class TestConfig(unittest.TestCase):
    def test_validation_fail_closed(self):
        self.assertFalse(_parse_pct_airbag(None)["enabled"])
        self.assertTrue(_parse_pct_airbag({"enabled": True, "top_pct": 0.8})["enabled"])
        self.assertTrue(_parse_pct_airbag({"enabled": True, "top_pct": 1.0})["enabled"])
        for bad in (2.0, 1.01, 0.0, -0.5, "x", float("nan")):
            self.assertFalse(_parse_pct_airbag({"enabled": True, "top_pct": bad})["enabled"], bad)
        self.assertFalse(_parse_pct_airbag({"enabled": True, "max_stake_u": 500})["enabled"])
        self.assertFalse(_parse_pct_airbag({"enabled": True, "min_stake_u": 1})["enabled"])
        self.assertFalse(_parse_pct_airbag({"enabled": True, "tier_ratios": [0.2, 0.4]})["enabled"])


class TestManager(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.cfg_path = os.path.join(root, "config.json")
        self.runtime = os.path.join(root, "runtime")
        self.logs = os.path.join(root, "logs")
        os.makedirs(self.runtime)
        os.makedirs(self.logs)

    def tearDown(self):
        self.tmp.cleanup()

    def write_cfg(self, pct=None, ladder=False):
        blk = {"enabled": True, "equity_ladder": {"enabled": ladder}}
        if pct is not None:
            blk["pct_airbag"] = pct
        with open(self.cfg_path, "w", encoding="utf-8") as f:
            json.dump({"dynamic_loop": blk}, f)

    def mgr(self):
        return DynamicLoopManager(self.cfg_path, self.runtime, self.logs)

    def test_disabled_by_default_keeps_fallback(self):
        self.write_cfg()
        m = self.mgr()
        self.assertIsNone(m.stake_sizing_mode())
        self.assertFalse(m.wants_minute_equity())
        fb = {0: 5, 1: 10, 2: 10}
        self.assertEqual(m.resolve_equity_stakes(fb), (fb, None, None))
        self.assertIsNone(m.update_equity_ladder(5000, now_sec=T0))

    def test_precedence_over_ladder_and_cold_start(self):
        self.write_cfg(pct={"enabled": True, "top_pct": 1.0}, ladder=True)
        m = self.mgr()
        self.assertEqual(m.stake_sizing_mode(), "pct_airbag")
        st, label, anchor = m.resolve_equity_stakes({0: 5, 1: 10, 2: 10})
        self.assertEqual(st, {0: 5, 1: 5, 2: 5})  # no anchor yet -> fail small
        self.assertIsNone(anchor)
        m.update_equity_ladder(5000, now_sec=T0)
        st, label, anchor = m.resolve_equity_stakes({})
        self.assertEqual(st, {0: 10, 1: 20, 2: 50})
        self.assertEqual(anchor, 5000)
        self.assertTrue(label.startswith("pct1.00%"))

    def test_journal_and_persistence_across_restart(self):
        self.write_cfg(pct={"enabled": True, "top_pct": 1.0, "up_hold_days": 3})
        jr = []
        m = self.mgr()
        m.update_equity_ladder(5000, now_sec=T0, journal_fn=jr.append)
        m.update_equity_ladder(4000, now_sec=T0 + 60, journal_fn=jr.append)
        self.assertEqual([r["type"] for r in jr], ["PCT_AIRBAG_INIT", "PCT_AIRBAG_SHIFT"])
        self.assertEqual(jr[-1]["direction"], "DOWN")
        self.assertEqual(jr[-1]["to_stakes_u"], [8, 16, 40])
        # run 2 days at 6000, then "restart"
        t = T0 + 120
        while t < T0 + 2 * DAY:
            m.update_equity_ladder(6000, now_sec=t)
            t += 60
        m.save_state()
        m2 = self.mgr()
        self.assertEqual(m2.resolve_equity_stakes({})[2], 4000)
        # window (incl. the 4000 dip at T0+60) survived the restart: no raise yet
        while t < T0 + 3 * DAY:
            m2.update_equity_ladder(6000, now_sec=t, journal_fn=jr.append)
            t += 60
        self.assertEqual(m2.resolve_equity_stakes({})[2], 4000)
        while t < T0 + 3 * DAY + 1200:
            m2.update_equity_ladder(6000, now_sec=t, journal_fn=jr.append)
            t += 60
        self.assertEqual(m2.resolve_equity_stakes({})[2], 6000)
        self.assertEqual(jr[-1]["type"], "PCT_AIRBAG_SHIFT")
        self.assertEqual(jr[-1]["direction"], "UP")
        self.assertEqual(jr[-1]["to_stakes_u"], [12, 24, 60])
        status = m2.pct_airbag_status(now_sec=t)
        self.assertEqual(status["anchor_eq"], 6000)
        self.assertEqual(status["stakes_u"], [12, 24, 60])

    def test_hot_reload_toggle(self):
        self.write_cfg(pct={"enabled": True, "top_pct": 0.8})
        m = self.mgr()
        m.update_equity_ladder(5000, now_sec=T0)
        self.assertEqual(m.resolve_equity_stakes({})[0], {0: 8, 1: 16, 2: 40})
        # change % (mtime/size key changes) -> stakes follow without restart
        self.write_cfg(pct={"enabled": True, "top_pct": 0.5, "up_hold_days": 3.0})
        self.assertEqual(m.resolve_equity_stakes({})[0], {0: 5, 1: 10, 2: 25})
        self.write_cfg(pct={"enabled": False, "top_pct": 0.5, "up_hold_days": 3.0, "x": 1})
        fb = {0: 5, 1: 10, 2: 10}
        self.assertEqual(m.resolve_equity_stakes(fb)[0], fb)

    def test_ladder_picks_percentage_set(self):
        m_map = [0.5, 0.5, 0.5, 0.8, 0.8, 1.0, 1.0]
        self.write_cfg(pct={"enabled": True, "top_pct": 0.8, "ladder_top_pcts": m_map}, ladder=True)
        m = self.mgr()
        self.assertTrue(m.pct_ladder_combined())
        jr = []
        m.update_equity_ladder(15000, now_sec=T0, journal_fn=jr.append)   # cold -> L5 -> 1.0%
        st, label, anchor = m.resolve_equity_stakes({})
        self.assertEqual(st, {0: 30, 1: 60, 2: 150})
        self.assertIn("/L5", label)
        m.update_equity_ladder(9000, now_sec=T0 + 60, journal_fn=jr.append)  # L5 holds (down<8000)
        self.assertEqual(m.resolve_equity_stakes({})[0], {0: 18, 1: 36, 2: 90})
        m.update_equity_ladder(7000, now_sec=T0 + 120, journal_fn=jr.append)  # fast down to L4 -> 0.8%
        self.assertEqual(m.pct_effective_top(), (0.8, 4))
        self.assertEqual(m.resolve_equity_stakes({})[0], {0: 11, 1: 22, 2: 56})
        shifts = [r for r in jr if r["type"] == "PCT_AIRBAG_SHIFT"]
        self.assertEqual(shifts[-1]["from_top_pct"], 1.0)
        self.assertEqual(shifts[-1]["top_pct"], 0.8)
        self.assertEqual(shifts[-1]["direction"], "DOWN")
        m.update_equity_ladder(1500, now_sec=T0 + 180)  # deep loss -> L1 -> 0.5%
        self.assertEqual(m.pct_effective_top(), (0.5, 1))
        self.assertEqual(m.resolve_equity_stakes({})[0], {0: 5, 1: 5, 2: 8})

    def test_ladder_map_ignored_without_ladder_or_bad_len(self):
        self.write_cfg(pct={"enabled": True, "top_pct": 0.8,
                            "ladder_top_pcts": [0.5, 0.5, 0.5, 0.8, 0.8, 1.0, 1.0]}, ladder=False)
        m = self.mgr()
        m.update_equity_ladder(15000, now_sec=T0)
        self.assertEqual(m.pct_effective_top(), (0.8, None))
        self.write_cfg(pct={"enabled": True, "top_pct": 0.8, "ladder_top_pcts": [0.5, 1.0]}, ladder=True)
        self.assertFalse(m.pct_ladder_combined())
        self.assertEqual(m.pct_effective_top()[0], 0.8)
        self.assertFalse(_parse_pct_airbag({"enabled": True, "ladder_top_pcts": [0.5, 2.0]})["enabled"])


if __name__ == "__main__":
    unittest.main()
