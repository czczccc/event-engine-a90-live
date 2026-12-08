import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import dynamic_loop as dl  # noqa: E402
import engine as eng  # noqa: E402


class TestDelayedShadow(unittest.TestCase):
    def _mgr(self, td):
        cfg = os.path.join(td, "config.json")
        with open(cfg, "w", encoding="utf-8") as f:
            json.dump({"dynamic_loop": {"enabled": True, "auto_apply": True}}, f)
        return dl.DynamicLoopManager(cfg, td, td)

    def test_delayed_strike_entry_and_settle(self):
        with tempfile.TemporaryDirectory() as td:
            m = self._mgr(td)
            t0 = 1_800_000_000.0
            m.record_shadow_open(
                "v4_17", "F5E", "ETHUSDT", 10, 1, 0.8,
                trig_idx=30000000, entry_px=None, entry_ts=t0 + 2.0,
            )
            # Before entry_ts -> not filled yet
            self.assertEqual(m.observe_price("ETHUSDT", t0 + 1.0, 2000.0), 0)
            self.assertIsNone(m._shadow_pending[0]["entry"])
            # At/after entry_ts -> filled at 2005.0
            self.assertEqual(m.observe_price("ETHUSDT", t0 + 2.5, 2005.0), 0)
            self.assertEqual(m._shadow_pending[0]["entry"], 2005.0)
            # Before exit_ts (t0 + 602.0) -> still pending
            self.assertEqual(m.observe_price("ETHUSDT", t0 + 600.0, 2010.0), 0)
            self.assertEqual(len(m._shadow_pending), 1)
            # At exit_ts -> settles as WIN (+0.8)
            self.assertEqual(m.observe_price("ETHUSDT", t0 + 602.5, 2010.0), 1)
            self.assertEqual(len(m._shadow_pending), 0)
            self.assertEqual(len(m._shadow_ledger), 1)
            self.assertAlmostEqual(m._shadow_ledger[0][3], 0.8)

    def test_stale_feed_voids_shadow(self):
        with tempfile.TemporaryDirectory() as td:
            m = self._mgr(td)
            t0 = 1_800_000_000.0
            m.record_shadow_open(
                "v4_48", "F2B", "BTCUSDT", 10, -1, 0.8,
                trig_idx=30000001, entry_px=None, entry_ts=t0 + 3.0,
            )
            # Sample arrives > SHADOW_MAX_LAG_SEC late -> voided, not booked
            self.assertEqual(
                m.observe_price("BTCUSDT", t0 + 3.0 + dl.SHADOW_MAX_LAG_SEC + 5.0, 50000.0),
                0,
            )
            self.assertEqual(len(m._shadow_pending), 0)
            self.assertEqual(len(m._shadow_ledger), 0)
            self.assertEqual(m._shadow_voids, 1)

    def test_legacy_shadow_caliber_preserved(self):
        with tempfile.TemporaryDirectory() as td:
            m = self._mgr(td)
            m.record_shadow_open(
                "v4_48", "F2B", "BTCUSDT", 10, 1, 0.8,
                trig_idx=100, entry_px=50000.0,
            )
            self.assertEqual(m.settle_shadow("BTCUSDT", 110, 49900.0, now_sec=1_800_000_600.0), 1)
            self.assertEqual(len(m._shadow_ledger), 1)
            self.assertAlmostEqual(m._shadow_ledger[0][3], -1.0)


class TestG1bCrossCoinVol(unittest.TestCase):
    def test_cross_coin_vol_linkage(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = os.path.join(td, "config.json")
            with open(cfg, "w", encoding="utf-8") as f:
                json.dump({"dynamic_loop": {"enabled": True, "auto_apply": True}}, f)
            dyn = dl.DynamicLoopManager(cfg, td, td)
            self.assertTrue(dyn.cross_coin_vol_enabled())

            class Dummy:
                coins = {"BTCUSDT": object(), "ETHUSDT": object()}

                def __init__(self, d, vols):
                    self.dyn = d
                    self._vols = vols

                def _vol60(self, c, b):
                    return self._vols.get((c, b))

                _effective_vol60 = eng.Engine._effective_vol60

            dm = Dummy(dyn, {("BTCUSDT", 100): 0.0012, ("ETHUSDT", 100): 0.00165})
            self.assertEqual(dm._effective_vol60("BTCUSDT", 100), 0.00165)

            dm_lag = Dummy(dyn, {("BTCUSDT", 100): 0.0007, ("ETHUSDT", 99): 0.00115})
            self.assertEqual(dm_lag._effective_vol60("BTCUSDT", 100), 0.00115)
            self.assertTrue(dyn.should_half_stake(dm_lag._effective_vol60("BTCUSDT", 100)))

            dm_miss = Dummy(dyn, {("ETHUSDT", 100): 0.0005})
            self.assertIsNone(dm_miss._effective_vol60("BTCUSDT", 100))


if __name__ == "__main__":
    unittest.main()
