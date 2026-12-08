import os
import sys
import threading
import time
import unittest
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

import engine  # noqa: E402


class _FakeDyn:
    def __init__(self):
        self.settles = []
        self.ladder_updates = []

    def on_live_settle(self, result, pnl_u, equity_u=None, journal_fn=None, log_fn=None):
        self.settles.append((result, pnl_u, equity_u))

    def update_equity_ladder(self, eq, journal_fn=None, log_fn=None):
        self.ladder_updates.append(eq)


def _bare_engine(armed=True):
    """Build a minimal Engine instance without touching disk or network."""
    e = object.__new__(engine.Engine)
    e._paper_cfg = {"enabled": False}
    e._bal_lock = threading.Lock()
    e._bal_cache = {"bal": 1000.0, "ts": time.time()}
    e._last_live_order_event_ts = 0.0
    e._live_eq_guard_sec = 4.0
    e.pending = []
    e.settled_keys = set()
    e.counters = {"settles": 0}
    e.day = {"date": "2026-12-09", "placed_dry": 0, "placed_live": 0,
             "realized_dry": 0.0, "realized_live": 0.0}
    e.recon = {"baseline": None, "pending": [], "pending_predicted": 0.0, "flows": []}
    e.arbiter_mode = "off"
    e.dyn = _FakeDyn()
    e.tf_series = {}
    e._armed_flag = armed
    e.armed = lambda: e._armed_flag
    e.journal = lambda rec: None
    e._v5_tally = lambda kind, obj, pnl: None
    e.check_daily_loss_halt = lambda: None
    return e


class TestAuditBugfixes(unittest.TestCase):
    def test_live_equity_guard_blocks_stale_cache_after_order_event(self):
        e = _bare_engine(armed=True)
        now = time.time()
        e.pending = [{"mode": "live", "stake_u": 30.0}]
        e._bal_cache = {"bal": 970.0, "ts": now}

        # No recent order event -> equity is bal + in_flight = 1000.0
        self.assertAlmostEqual(e._live_equity_u(), 1000.0)

        # Simulate order settlement: pending cleared, bal_cache still stale (missing payout)
        e.pending = []
        e._last_live_order_event_ts = now
        # bal_cache ts == now < now + 4.0 -> must return None (no fake 970U dip!)
        self.assertIsNone(e._live_equity_u())

        # Balance poll 2s after settle is still within 4s guard -> still None
        e._bal_cache = {"bal": 970.0, "ts": now + 2.0}
        self.assertIsNone(e._live_equity_u())

        # Fresh poll >= 4s after settle with real payout (+54U -> 1024U)
        e._bal_cache = {"bal": 1024.0, "ts": now + 4.5}
        self.assertAlmostEqual(e._live_equity_u(), 1024.0)

    def test_settle_ready_removes_pending_before_dyn_and_sets_guard(self):
        e = _bare_engine(armed=True)
        now = time.time()
        e._bal_cache = {"bal": 970.0, "ts": now}
        real_play = next(iter(engine.PLAY_INFO.keys()))
        e.pending = [{
            "key": "k1",
            "play": real_play,
            "coin": "BTCUSDT",
            "trig_idx": 100,
            "settle_idx": 110,
            "dir": 1,
            "side": "long",
            "H": 10,
            "mode": "live",
            "payout": 0.80,
            "strike": 100000.0,
            "strike_src": "place_live_index",
            "stake_u": 30.0,
        }]
        cs = SimpleNamespace(coin="BTCUSDT", bars={110: (100000.0, 100200.0, 99900.0, 100100.0)})
        e.settle_ready(cs)

        # Pending must be cleared and guard timestamp recorded
        self.assertEqual(e.pending, [])
        self.assertGreater(e._last_live_order_event_ts, 0.0)
        # dyn.on_live_settle recorded the win, but stale bal_cache did NOT push fake dip to ladder
        self.assertEqual(len(e.dyn.settles), 1)
        self.assertEqual(e.dyn.settles[0][0], "win")
        self.assertAlmostEqual(e.dyn.settles[0][1], 24.0)
        self.assertIsNone(e.dyn.settles[0][2])
        self.assertEqual(e.dyn.ladder_updates, [])

    def test_v5_d30_and_u30_live_settle_report_to_dyn(self):
        e = _bare_engine(armed=True)
        start_sec = 0
        # 2000-second price array: drops from 100 -> 90 for D30 win, rises for U30 lose
        arr_d = [100.0] * 2000
        arr_d[1810] = 90.0
        e.tf_series = {"BTCUSDT": {"start": start_sec, "last": arr_d}}
        esec = engine.TF_START + 10
        e.pending = [
            {
                "key": "d1",
                "play": "v5_D30",
                "coin": "BTCUSDT",
                "trig_idx": 200,
                "settle_idx": 230,
                "dir": -1,
                "side": "short",
                "H": 30,
                "mode": "live",
                "payout": 0.85,
                "strike": 100.0,
                "stake_u": 20.0,
                "d_esec": esec,
            },
            {
                "key": "u1",
                "play": "v5_U30",
                "coin": "BTCUSDT",
                "trig_idx": 200,
                "settle_idx": 230,
                "dir": 1,
                "side": "long",
                "H": 30,
                "mode": "live",
                "payout": 0.85,
                "strike": 100.0,
                "stake_u": 20.0,
                "u_esec": esec,
            },
        ]
        cs = SimpleNamespace(coin="BTCUSDT", bars={})
        e._v5_settle_d(cs)
        e._v51_settle_u(cs)

        self.assertEqual(e.pending, [])
        self.assertEqual(len(e.dyn.settles), 2)
        self.assertEqual(e.dyn.settles[0][:2], ("win", 17.0))
        self.assertEqual(e.dyn.settles[1][:2], ("lose", -20.0))
        self.assertGreater(e._last_live_order_event_ts, 0.0)

    def test_recon_check_skips_when_unarmed_paper(self):
        e = _bare_engine(armed=False)
        called = []
        e.recon_snapshot = lambda reason: called.append(reason)
        e.recon_check()
        self.assertEqual(called, [])


if __name__ == "__main__":
    unittest.main()
