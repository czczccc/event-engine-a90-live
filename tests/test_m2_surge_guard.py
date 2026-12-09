import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import dynamic_loop as dl  # noqa: E402
import engine as eng  # noqa: E402


class TestM2SurgeGuard(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = Path(tmp.name) / "config.json"
        self.dyn = dl.DynamicLoopManager(self.config, tmp.name, tmp.name)

    def _write_config(self, **settings):
        self.config.write_text(json.dumps({"dynamic_loop": settings}), encoding="utf-8")

    def test_default_vol_quantiles(self):
        self.assertEqual(dl.DEFAULT_CFG["vol_half_q"], 0.75)
        self.assertEqual(dl.DEFAULT_CFG["vol_stop_q"], 0.85)

    def test_short_return_threshold_is_inclusive(self):
        for ret60, blocked in [(0.0149, False), (0.015, True), (0.025, True)]:
            with self.subTest(ret60=ret60):
                self.assertEqual(self.dyn.should_block_surge_short(-1, ret60), blocked)

    def test_guard_allows_longs_flat_directions_and_unusable_returns(self):
        for direction, ret60 in [
            (1, 0.025), (0, 0.025), (-1, -0.05), (-1, None),
            (-1, float("nan")), (-1, float("inf")),
        ]:
            with self.subTest(direction=direction, ret60=ret60):
                self.assertFalse(self.dyn.should_block_surge_short(direction, ret60))

    def test_hot_reload_disables_guard(self):
        self.assertTrue(self.dyn.should_block_surge_short(-1, 0.025))
        self._write_config(surge_short_block_enabled=False)
        self.assertFalse(self.dyn.should_block_surge_short(-1, 0.025))
        self._write_config(enabled=False)
        self.assertFalse(self.dyn.should_block_surge_short(-1, 0.025))

    def test_hot_reload_changes_threshold(self):
        self.assertTrue(self.dyn.should_block_surge_short(-1, 0.025))
        self._write_config(surge_short_block_ret60=0.03)
        self.assertFalse(self.dyn.should_block_surge_short(-1, 0.025))
        self.assertTrue(self.dyn.should_block_surge_short(-1, 0.03))
        self._write_config(surge_short_block_ret60=0)
        self.assertFalse(self.dyn.should_block_surge_short(-1, 0.05))

    def test_ret60_uses_exact_hour_endpoints(self):
        e = eng.Engine.__new__(eng.Engine)
        e.coins = {"BTCUSDT": SimpleNamespace(bars={
            39: (0, 0, 0, 50), 40: (0, 0, 0, 100),
            100: (0, 0, 0, 103), 101: (0, 0, 0, 150),
        })}
        self.assertAlmostEqual(e._ret60("BTCUSDT", 100), 0.03)

    def test_ret60_returns_none_for_missing_endpoints_or_zero_prior_close(self):
        e = eng.Engine.__new__(eng.Engine)
        e.coins = {"BTCUSDT": SimpleNamespace(bars={40: (0, 0, 0, 100)})}
        bars = e.coins["BTCUSDT"].bars
        self.assertIsNone(e._ret60("ETHUSDT", 100))
        self.assertIsNone(e._ret60("BTCUSDT", 100))
        bars[100] = (0, 0, 0, 103)
        del bars[40]
        self.assertIsNone(e._ret60("BTCUSDT", 100))
        bars[40] = (0, 0, 0, 0)
        self.assertIsNone(e._ret60("BTCUSDT", 100))

    def _dispatch_short(self, fast_path, prior_close, trigger_close):
        m = 100
        coin = "BTCUSDT"
        e = eng.Engine.__new__(eng.Engine)
        prices = [100 + (prior_close - 100) * j / 60 for j in range(61)]
        bars = {idx: (px, px, px, px)
                for idx, px in enumerate(prices + [trigger_close], start=m - 61)}
        e.coins = {coin: SimpleNamespace(bars=bars)}
        e.dyn = self.dyn
        e.counters = {"skips": 0, "surge_short_skip": 0}
        e.last_flushed_idx = -1
        e._vol60_cache = {}
        e._fast_minute_sent = {}
        e.cap_heap = []
        e.xpulse = {}
        e.debug_gated = None
        e._v5_govern = lambda cands, _: cands
        e._v51_govern_u = lambda cands, _: cands
        e._disabled_cells = lambda: ()
        e._60m_disabled = lambda: False
        e.on_signal = Mock(return_value=True)
        e.journal = Mock()
        candidate = {"play": "v4_48", "coin": coin, "trig_idx": m, "dir": -1,
                     "entry": trigger_close, "side": "up", "samebar": None,
                     "entry_sec": m * 60}
        trigger_ms = m * eng.MIN_MS
        with patch.object(eng, "_load_vol_gate", return_value=(True, dl.DEFAULT_VOL_STOP_T, "")):
            if fast_path:
                e._fast_dispatch_intrabar([candidate], m, trigger_ms)
            else:
                e.minute_buf = {m: [candidate]}
                e.flush_minute(m)
        return e

    def _assert_surge_skip(self, fast_path):
        e = self._dispatch_short(fast_path, prior_close=102.345678, trigger_close=99)
        self.assertEqual(e.counters["surge_short_skip"], 1)
        self.assertEqual(e.counters["skips"], 1)
        e.journal.assert_called_once()
        record = e.journal.call_args.args[0]
        self.assertEqual(record["type"], "SKIP")
        self.assertEqual(record["reason"], "surge_short_block")
        self.assertEqual(record["ret60"], 0.023457)
        e.on_signal.assert_not_called()
        self.assertEqual(e.cap_heap, [])
        self.assertEqual(len(self.dyn._shadow_pending), 1)
        shadow = self.dyn._shadow_pending[0]
        self.assertEqual(shadow["key"], ("v4_48", "BTCUSDT", 100))
        self.assertEqual(shadow["dir"], -1)

    def test_fast_path_skips_short_and_tracks_shadow(self):
        self._assert_surge_skip(fast_path=True)

    def test_minute_close_skips_short_and_tracks_shadow(self):
        self._assert_surge_skip(fast_path=False)

    def test_trigger_bar_surge_does_not_block_in_either_path(self):
        for fast_path in (True, False):
            with self.subTest(fast_path=fast_path):
                e = self._dispatch_short(fast_path, prior_close=101, trigger_close=105)
                e.on_signal.assert_called_once()
                e.journal.assert_not_called()
                self.assertEqual(e.counters["surge_short_skip"], 0)
