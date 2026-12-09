#!/usr/bin/env python3
"""
3-Layer Causal Closed-Loop Dynamic Strategy Controller for event-engine-a90-live.

Architecture (strictly stdlib-only, crash/restart safe, zero lookahead):
  1. Fast Layer (per-minute / per-order):
     - Volatility adaptive throttle:
         * vol60 <= vol_half_T (rolling p75 of UNFILTERED vol60) -> normal stake (10/20/50U)
         * vol_half_T < vol60 <= vol_stop_T (rolling p85 by default) -> half stake (5/10/25U, floor 5U)
         * vol60 > vol_stop_T                                    -> skip (a90 vol gate)
     - Blocks shorts after a 60-minute return of at least +1.5% by default.
     - Emergency daily loss breaker (default 15% of bankroll_ref_u): halts live orders for
       the remainder of the UTC day on catastrophic black-swan drawdown; auto-resets next day.
  2. Medium Layer (per-trade shadow ledger & daily Chinese report):
     - Persists UNFILTERED closed-minute vol60 to runtime/vol_history.jsonl (never truncated,
       preventing any threshold ratchet feedback loop).
     - Tracks ALL vol-eligible, conflict-free signals (including soft-disabled plays) in memory
       and persists settled outcomes to runtime/shadow_ledger.jsonl so restarts never lose
       history and disabled strategies can automatically revive.
     - Generates a concise Chinese daily report in logs/daily-report-YYYY-MM-DD.md on UTC rollover.
  3. Slow Layer (periodic rebalance, default every 14 days over past 60 days):
     - Recomputes vol_half_T (p75) & vol_stop_T (p85 by default) from UNFILTERED vol_history.
     - Computes per-play real EV% from settled shadow_ledger:
         * ev_pct < soft_disable_ev_pct (-3.0%) -> soft-disable (still shadow-tracked!)
         * already soft-disabled and ev_pct >= revive_ev_pct (+0.5%) -> auto-revive!
     - Recomputes dynamic 0/1/2 tiers (cell_tiers) from real EV%.
     - Never edits config/DISABLE_CELLS; writes runtime/dynamic_state.json atomically when
       auto_apply=True (or writes logs/rebalance-suggestion-YYYY-MM-DD.md when auto_apply=False).
"""
import json
import math
import os
import sys
import threading
import time
from collections import defaultdict
from datetime import datetime, timezone

DEFAULT_VOL_STOP_T = 0.0012704515462414628
DEFAULT_VOL_HALF_T = 0.00095

# Delayed-strike shadow caliber (matches fast_backtest --delay 2s and
# tools/bootstrap_dynamic_state.py): entry = index price at trigger + 2s for
# intrabar fast-path signals and at minute close + 3s for close-confirmed
# signals; exit = entry time + H minutes.
SHADOW_FAST_DELAY_SEC = 2
SHADOW_CLOSE_DELAY_SEC = 3
# A price sample more than this many seconds after its target second cannot
# stand in for it (covers the 60s bar-close fallback); the shadow is voided.
SHADOW_MAX_LAG_SEC = 90

DEFAULT_EQUITY_LADDER = {
    "enabled": False,
    "up_hold_days": 3.0,
    "rungs": [
        {"name": "L0_保命", "stakes_u": [5, 5, 10], "up_u": None, "down_u": None},
        {"name": "L1_防守", "stakes_u": [5, 10, 20], "up_u": 1600.0, "down_u": 1200.0},
        {"name": "L2_稳健", "stakes_u": [10, 10, 25], "up_u": 2500.0, "down_u": 2000.0},
        {"name": "L3_主力", "stakes_u": [10, 20, 50], "up_u": 3600.0, "down_u": 2900.0},
        {"name": "L4_加速", "stakes_u": [15, 30, 75], "up_u": 7500.0, "down_u": 5500.0},
        {"name": "L5_大资金", "stakes_u": [20, 40, 100], "up_u": 11000.0, "down_u": 8000.0},
        {"name": "L6_顶格250", "stakes_u": [50, 100, 250], "up_u": 25000.0, "down_u": 17500.0},
    ],
}

DEFAULT_CFG = {
    "enabled": True,
    "auto_apply": True,
    "cross_coin_vol_gate": True,
    "vol_half_q": 0.75,
    "vol_stop_q": 0.85,
    "surge_short_block_enabled": True,
    "surge_short_block_ret60": 0.015,
    "emergency_daily_stop_pct": 0.15,
    "bankroll_ref_u": 5000.0,
    "lookback_days": 60,
    "rebal_days": 14,
    "min_cell_n": 15,
    "soft_disable_ev_pct": -3.0,
    "revive_ev_pct": 0.5,
    "equity_ladder": DEFAULT_EQUITY_LADDER,
    "pct_airbag": None,  # filled by DEFAULT_PCT_AIRBAG below
}

# Hysteresis percentage airbag (pct_airbag):
#   anchor_eq drops to equity immediately (fast down); it is raised only to the
#   rolling `up_hold_days` minimum equity once that minimum is above the anchor
#   (slow up).  Stakes = anchor_eq * top_pct% * tier_ratios, rounded half-up and
#   clamped to [min_stake_u, max_stake_u].  `top_pct` is a PERCENT (0.8 = 0.8%)
#   and is hard-limited to (0, PCT_AIRBAG_MAX_TOP_PCT]; anything else fails closed.
PCT_AIRBAG_MAX_TOP_PCT = 1.0
DEFAULT_PCT_AIRBAG = {
    "enabled": False,
    "top_pct": 0.8,
    "tier_ratios": [0.2, 0.4, 1.0],
    "up_hold_days": 3.0,
    "min_stake_u": 5,
    "max_stake_u": 250,
    "sample_sec": 300.0,
    # Optional per-ladder-rung top_pct (one per equity_ladder rung).  When set
    # AND equity_ladder.enabled, the 7-rung ladder (fast down / hold-to-up)
    # picks WHICH percentage set is active; pct_airbag sizes the stakes.
    "ladder_top_pcts": None,
}
DEFAULT_CFG["pct_airbag"] = DEFAULT_PCT_AIRBAG


def _parse_pct_airbag(raw_blk):
    """Validate pct_airbag config; any bad value fails closed to disabled."""
    base = dict(DEFAULT_PCT_AIRBAG, tier_ratios=list(DEFAULT_PCT_AIRBAG["tier_ratios"]))
    off = dict(base, enabled=False)
    if not isinstance(raw_blk, dict):
        return off
    try:
        out = dict(base)
        out["enabled"] = bool(raw_blk.get("enabled", False))
        out["top_pct"] = float(raw_blk.get("top_pct", base["top_pct"]))
        out["up_hold_days"] = float(raw_blk.get("up_hold_days", base["up_hold_days"]))
        out["min_stake_u"] = int(raw_blk.get("min_stake_u", base["min_stake_u"]))
        out["max_stake_u"] = int(raw_blk.get("max_stake_u", base["max_stake_u"]))
        out["sample_sec"] = float(raw_blk.get("sample_sec", base["sample_sec"]))
        tr = raw_blk.get("tier_ratios", base["tier_ratios"])
        if not isinstance(tr, list) or len(tr) != 3:
            return off
        out["tier_ratios"] = [float(x) for x in tr]
        ltp = raw_blk.get("ladder_top_pcts")
        if ltp is None:
            out["ladder_top_pcts"] = None
        elif isinstance(ltp, list) and ltp:
            out["ladder_top_pcts"] = [float(x) for x in ltp]
        else:
            return off
    except (TypeError, ValueError):
        return off
    if out["ladder_top_pcts"] is not None and not all(
            math.isfinite(x) and 0.0 < x <= PCT_AIRBAG_MAX_TOP_PCT for x in out["ladder_top_pcts"]):
        return off
    if not (math.isfinite(out["top_pct"]) and 0.0 < out["top_pct"] <= PCT_AIRBAG_MAX_TOP_PCT):
        return off
    if not all(math.isfinite(r) and 0.0 < r <= 1.0 for r in out["tier_ratios"]):
        return off
    if not (5 <= out["min_stake_u"] <= out["max_stake_u"] <= 250):
        return off
    if not (math.isfinite(out["up_hold_days"]) and out["up_hold_days"] >= 0.0):
        return off
    if not (math.isfinite(out["sample_sec"]) and out["sample_sec"] >= 0.0):
        return off
    return out


def pct_airbag_stakes(anchor_eq, top_pct, tier_ratios=(0.2, 0.4, 1.0), min_u=5, max_u=250):
    """[tier0, tier1, tier2] stakes in whole U for a given anchor equity.
    Unknown/invalid anchor -> all tiers at min_u (fail small)."""
    try:
        a = float(anchor_eq)
    except (TypeError, ValueError):
        return [int(min_u)] * len(tier_ratios)
    if not math.isfinite(a) or a <= 0:
        return [int(min_u)] * len(tier_ratios)
    out = []
    for r in tier_ratios:
        raw = a * float(top_pct) / 100.0 * float(r)
        s = int(math.floor(raw + 0.5))  # round half up
        out.append(int(max(int(min_u), min(int(max_u), s))))
    return out


def pct_airbag_new_state():
    return {"anchor_eq": None, "minq": [], "started_ts": None}


def pct_airbag_step(st, equity_u, ts, hold_sec, sample_sec=300.0):
    """Advance one pct_airbag state dict in place.

    st: {"anchor_eq", "minq", "started_ts"}; minq is a monotonic deque of
        [bucket_end_ts, equity] holding the sliding-window minimum.
    Returns (event, minq_changed) where event is "init" / "down" / "up" / None.
    Equity samples are bucketed to `sample_sec`; a bucket expires only when its
    END is older than the window, so the window is never shorter than hold_sec
    (raises can only be later, never earlier)."""
    eq = float(equity_u)
    ts = float(ts)
    q = st.setdefault("minq", [])
    if st.get("anchor_eq") is None or not math.isfinite(float(st["anchor_eq"])):
        st["anchor_eq"] = eq
        st["started_ts"] = ts
        st["minq"] = [[ts, eq]]
        return "init", True
    if st.get("started_ts") is None:
        st["started_ts"] = ts

    changed = False
    b = (math.floor(ts / sample_sec) + 1) * sample_sec if sample_sec > 0 else ts
    if not (q and q[-1][1] <= eq and q[-1][0] >= b):
        while q and q[-1][1] >= eq:
            q.pop()
        q.append([b, eq])
        changed = True
    cut = ts - hold_sec
    while len(q) > 1 and q[0][0] <= cut:
        q.pop(0)
        changed = True
    min_win = q[0][1]

    anchor = float(st["anchor_eq"])
    if eq < anchor:
        st["anchor_eq"] = eq
        return "down", changed
    if (ts - float(st["started_ts"])) >= hold_sec and min_win > anchor:
        st["anchor_eq"] = min_win
        return "up", changed
    return None, changed


def pct_airbag_window_min(st, ts, hold_sec):
    """Current rolling-window minimum equity (None when no samples)."""
    q = st.get("minq") or []
    cut = float(ts) - float(hold_sec)
    for t, v in q:
        if t > cut:
            return float(v)
    return float(q[-1][1]) if q else None


def _parse_equity_ladder(raw_blk):
    """Validate and normalize equity_ladder config; fail-closed to disabled on bad schema."""
    default_rungs = [dict(r, stakes_u=list(r["stakes_u"])) for r in DEFAULT_EQUITY_LADDER["rungs"]]
    default_hold = float(DEFAULT_EQUITY_LADDER.get("up_hold_days", 5.0))
    if not isinstance(raw_blk, dict):
        return {"enabled": False, "up_hold_days": default_hold, "rungs": default_rungs}
    enabled = bool(raw_blk.get("enabled", False))
    try:
        up_hold_days = max(0.0, float(raw_blk.get("up_hold_days", default_hold)))
    except (TypeError, ValueError):
        return {"enabled": False, "up_hold_days": default_hold, "rungs": default_rungs}
    raw_rungs = raw_blk.get("rungs")
    if not isinstance(raw_rungs, list) or not raw_rungs:
        return {"enabled": enabled, "up_hold_days": up_hold_days, "rungs": default_rungs}
    rungs = []
    for idx, item in enumerate(raw_rungs):
        if not isinstance(item, dict):
            return {"enabled": False, "up_hold_days": default_hold, "rungs": default_rungs}
        st = item.get("stakes_u")
        if (not isinstance(st, list) or len(st) != 3
                or not all(isinstance(x, (int, float)) and 5 <= int(x) <= 250 for x in st)):
            return {"enabled": False, "up_hold_days": default_hold, "rungs": default_rungs}
        up_v = None if item.get("up_u") is None else float(item["up_u"])
        dn_v = None if item.get("down_u") is None else float(item["down_u"])
        if idx > 0 and (up_v is None or dn_v is None or up_v <= dn_v):
            return {"enabled": False, "up_hold_days": default_hold, "rungs": default_rungs}
        rungs.append({
            "name": str(item.get("name") or f"L{idx}"),
            "stakes_u": [int(st[0]), int(st[1]), int(st[2])],
            "up_u": up_v,
            "down_u": dn_v,
        })
    return {"enabled": enabled, "up_hold_days": up_hold_days, "rungs": rungs}


def _utc_day(ts_sec=None):
    return datetime.fromtimestamp(
        ts_sec if ts_sec is not None else time.time(), timezone.utc
    ).strftime("%Y-%m-%d")


def _quantile(vals, q):
    """Exact linear-interpolation quantile (numpy-compatible, pure stdlib)."""
    if not vals:
        return None
    s = sorted(vals)
    n = len(s)
    if n == 1:
        return float(s[0])
    pos = max(0.0, min(1.0, float(q))) * (n - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(s[lo])
    frac = pos - lo
    return float(s[lo] + frac * (s[hi] - s[lo]))


def _atomic_write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False, sort_keys=True)
    os.replace(tmp, path)


class DynamicLoopManager:
    def __init__(self, config_path, runtime_dir, logs_dir, notifier=None):
        self.config_path = config_path
        self.runtime_dir = runtime_dir
        self.logs_dir = logs_dir
        self.notifier = notifier
        self.state_path = os.path.join(runtime_dir, "dynamic_state.json")
        self.vol_path = os.path.join(runtime_dir, "vol_history.jsonl")
        self.ledger_path = os.path.join(runtime_dir, "shadow_ledger.jsonl")

        self._lock = threading.RLock()
        self._cfg_cache = {"key": None, "cfg": dict(DEFAULT_CFG)}
        self._state = {
            "vol_half_T": DEFAULT_VOL_HALF_T,
            "vol_stop_T": DEFAULT_VOL_STOP_T,
            "soft_disabled": [],
            "cell_tiers": {},
            "last_rebal_day": None,
            "last_rebal_ts": 0.0,
            "last_report_day": None,
            "daily_halted_day": None,
            "equity_ladder_level": None,
            "equity_ladder_last_eq": None,
            "equity_ladder_updated_ts": 0.0,
            "equity_ladder_up_since_ts": None,
            "pct_airbag": pct_airbag_new_state(),
            "pct_airbag_last_eq": None,
            "pct_airbag_updated_ts": 0.0,
        }
        self._pct_last_save_ts = 0.0
        self._soft_disabled_set = set()
        # In-memory rolling stores (loaded from runtime/*.jsonl on boot)
        self._vol_hist = []          # list of (ts_sec, vol60)
        self._vol_seen_min = {}      # coin -> last recorded minute idx
        self._shadow_pending = []    # list of dicts awaiting expiry settlement
        self._shadow_ledger = []     # list of (settle_ts, play, cell_id, unit_pnl, is_soft)
        self._shadow_voids = 0       # delayed-strike shadows dropped on a stale price feed

        # Current UTC-day live telemetry (for emergency stop & daily Chinese report)
        self._day_str = _utc_day()
        self._day_stats = self._new_day_stats()

        self._load_state()
        self._load_histories()

    @staticmethod
    def _new_day_stats():
        return {
            "live_n": 0, "live_w": 0, "live_l": 0, "live_t": 0,
            "live_pnl_u": 0.0, "half_stake_n": 0,
            "latencies_ms": [], "shadow_n": 0,
        }

    # ---------- config hot-reload ----------
    def load_cfg(self):
        try:
            st = os.stat(self.config_path)
            key = (st.st_mtime_ns, st.st_size)
        except OSError:
            return self._cfg_cache["cfg"]
        if key == self._cfg_cache["key"]:
            return self._cfg_cache["cfg"]
        try:
            with open(self.config_path, encoding="utf-8") as f:
                raw = json.load(f)
            blk = raw.get("dynamic_loop")
            cfg = dict(DEFAULT_CFG)
            if isinstance(blk, dict):
                for k, dv in DEFAULT_CFG.items():
                    if k == "equity_ladder":
                        cfg["equity_ladder"] = _parse_equity_ladder(blk.get("equity_ladder"))
                        continue
                    if k == "pct_airbag":
                        cfg["pct_airbag"] = _parse_pct_airbag(blk.get("pct_airbag"))
                        continue
                    if k in blk and blk[k] is not None:
                        if isinstance(dv, bool):
                            cfg[k] = bool(blk[k])
                        elif isinstance(dv, int):
                            cfg[k] = int(blk[k])
                        elif isinstance(dv, float):
                            cfg[k] = float(blk[k])
            else:
                cfg["equity_ladder"] = _parse_equity_ladder(None)
                cfg["pct_airbag"] = _parse_pct_airbag(None)
            self._cfg_cache["key"] = key
            self._cfg_cache["cfg"] = cfg
        except Exception:
            pass
        return self._cfg_cache["cfg"]

    def is_enabled(self):
        return bool(self.load_cfg().get("enabled", True))

    # ---------- state & history persistence ----------
    def _load_state(self):
        if not os.path.exists(self.state_path):
            return
        try:
            with open(self.state_path, encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict):
                self._state.update(d)
                pa = self._state.get("pct_airbag")
                if not (isinstance(pa, dict) and isinstance(pa.get("minq", []), list)):
                    self._state["pct_airbag"] = pct_airbag_new_state()
                self._soft_disabled_set = set(self._state.get("soft_disabled") or [])
        except Exception:
            pass

    def save_state(self):
        with self._lock:
            self._state["soft_disabled"] = sorted(self._soft_disabled_set)
            try:
                _atomic_write_json(self.state_path, self._state)
            except Exception:
                pass

    def _load_histories(self):
        keep_sec = (self.load_cfg().get("lookback_days", 60) + 15) * 86400
        cut = time.time() - keep_sec
        if os.path.exists(self.vol_path):
            try:
                with open(self.vol_path, encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        r = json.loads(line)
                        ts = float(r["t"])
                        if ts >= cut:
                            self._vol_hist.append((ts, float(r["v"])))
            except Exception:
                pass
        if os.path.exists(self.ledger_path):
            try:
                with open(self.ledger_path, encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        r = json.loads(line)
                        ts = float(r["t"])
                        if ts >= cut:
                            self._shadow_ledger.append((
                                ts, str(r["p"]), str(r["cid"]),
                                float(r["u"]), bool(r.get("sd", False)),
                            ))
            except Exception:
                pass

    # ---------- Fast Layer queries ----------
    def effective_vol_stop_T(self, default_T=DEFAULT_VOL_STOP_T):
        if not self.is_enabled():
            return default_T
        cfg = self.load_cfg()
        if not cfg.get("auto_apply", True):
            return default_T
        v = self._state.get("vol_stop_T")
        return float(v) if (isinstance(v, (int, float)) and v > 0) else default_T

    def effective_vol_half_T(self):
        v = self._state.get("vol_half_T")
        return float(v) if (isinstance(v, (int, float)) and v > 0) else DEFAULT_VOL_HALF_T

    def cross_coin_vol_enabled(self):
        """G1b cross-coin vol linkage: apply max(BTC, ETH) vol60 to both stop & half-stake gates."""
        cfg = self.load_cfg()
        return bool(
            cfg.get("enabled", True)
            and cfg.get("auto_apply", True)
            and cfg.get("cross_coin_vol_gate", True)
        )

    def should_half_stake(self, vol60):
        if not self.is_enabled() or vol60 is None:
            return False
        try:
            v = float(vol60)
        except (TypeError, ValueError):
            return False
        if not math.isfinite(v):
            return False
        return v > self.effective_vol_half_T()

    def should_block_surge_short(self, direction, ret60) -> bool:
        if int(direction) >= 0 or ret60 is None or not self.is_enabled():
            return False
        cfg = self.load_cfg()
        if not cfg.get("surge_short_block_enabled", True):
            return False
        ret = float(ret60)
        threshold = float(cfg.get("surge_short_block_ret60", 0.015))
        return math.isfinite(ret) and 0 < threshold <= ret

    def is_soft_disabled(self, play):
        cfg = self.load_cfg()
        if not cfg.get("enabled", True) or not cfg.get("auto_apply", True):
            return False
        return play in self._soft_disabled_set

    def resolve_dynamic_tier(self, cell_id, fallback_tier):
        cfg = self.load_cfg()
        if not cfg.get("enabled", True) or not cfg.get("auto_apply", True):
            return fallback_tier
        ct = self._state.get("cell_tiers") or {}
        if cell_id in ct:
            t = int(ct[cell_id])
            if t in (0, 1, 2):
                return t
        return fallback_tier

    def is_emergency_halted(self, now_sec=None):
        if not self.is_enabled():
            return False
        day = _utc_day(now_sec)
        return self._state.get("daily_halted_day") == day

    # ---------- Hysteresis percentage airbag (pct_airbag) ----------
    def pct_airbag_cfg(self):
        """Validated pct_airbag config when active, else None."""
        cfg = self.load_cfg()
        if not cfg.get("enabled", True):
            return None
        pa = cfg.get("pct_airbag")
        if isinstance(pa, dict) and pa.get("enabled"):
            return pa
        return None

    def pct_ladder_combined(self, pa=None):
        """True when the equity ladder picks the active percentage set."""
        pa = pa if pa is not None else self.pct_airbag_cfg()
        if pa is None or not pa.get("ladder_top_pcts") or not self.equity_ladder_enabled():
            return False
        rungs = (self.load_cfg().get("equity_ladder") or {}).get("rungs") or []
        return len(rungs) == len(pa["ladder_top_pcts"])

    def pct_effective_top(self, pa=None):
        """(top_pct, ladder_level or None) currently in force."""
        pa = pa if pa is not None else self.pct_airbag_cfg()
        if pa is None:
            return None, None
        if self.pct_ladder_combined(pa):
            rungs = (self.load_cfg().get("equity_ladder") or {}).get("rungs") or []
            with self._lock:
                lvl = self._state.get("equity_ladder_level")
                if not isinstance(lvl, int) or not (0 <= lvl < len(rungs)):
                    eq = self._state.get("pct_airbag_last_eq")
                    lvl = self._cold_ladder_level(rungs, float(eq)) if eq is not None else 0
            return float(pa["ladder_top_pcts"][lvl]), lvl
        return float(pa["top_pct"]), None

    def pct_airbag_enabled(self):
        return self.pct_airbag_cfg() is not None

    def stake_sizing_mode(self):
        """'pct_airbag' (takes precedence) / 'equity_ladder' / None."""
        if self.pct_airbag_enabled():
            return "pct_airbag"
        if self.equity_ladder_enabled():
            return "equity_ladder"
        return None

    def wants_minute_equity(self):
        """Engine feeds equity every closed minute only when pct_airbag runs."""
        return self.pct_airbag_enabled()

    def _update_pct_airbag(self, pa, eq, now_sec, journal_fn, log_fn, top_before=None):
        ts = float(now_sec if now_sec is not None else time.time())
        hold_sec = float(pa["up_hold_days"]) * 86400.0
        top_now, _lvl = self.pct_effective_top(pa)
        top_before = top_now if top_before is None else top_before
        rest = (pa["tier_ratios"], pa["min_stake_u"], pa["max_stake_u"])
        with self._lock:
            st = self._state.get("pct_airbag")
            if not isinstance(st, dict):
                st = pct_airbag_new_state()
                self._state["pct_airbag"] = st
            old_anchor = st.get("anchor_eq")
            old_stakes = pct_airbag_stakes(old_anchor, top_before, *rest) if old_anchor is not None else None
            event, changed = pct_airbag_step(st, eq, ts, hold_sec, float(pa["sample_sec"]))
            new_anchor = float(st["anchor_eq"])
            new_stakes = pct_airbag_stakes(new_anchor, top_now, *rest)
            self._state["pct_airbag_last_eq"] = round(eq, 2)
            stakes_changed = old_stakes is not None and new_stakes != old_stakes
            if event in ("init", "up") or stakes_changed:
                self._state["pct_airbag_updated_ts"] = round(ts, 1)
            if event in ("init", "up") or stakes_changed or (
                    (changed or event == "down") and ts - self._pct_last_save_ts >= 60.0):
                self.save_state()
                self._pct_last_save_ts = ts

            if event == "init":
                if journal_fn:
                    journal_fn({"type": "PCT_AIRBAG_INIT", "anchor_eq": round(new_anchor, 2),
                                "top_pct": top_now, "ladder_level": _lvl, "stakes_u": new_stakes,
                                "up_hold_days": pa["up_hold_days"], "equity_u": round(eq, 2)})
                if log_fn:
                    log_fn(f"dynamic_loop: pct_airbag init anchor={new_anchor:.2f}U "
                           f"top={top_now:.2f}% stakes={new_stakes} "
                           f"hold={pa['up_hold_days']:.1f}d")
            elif event == "up" or stakes_changed:
                if stakes_changed:
                    direction = "UP" if sum(new_stakes) > sum(old_stakes) else "DOWN"
                else:
                    direction = "UP" if new_anchor > float(old_anchor) else "DOWN"
                if journal_fn:
                    journal_fn({"type": "PCT_AIRBAG_SHIFT", "direction": direction,
                                "from_anchor_eq": round(float(old_anchor), 2),
                                "to_anchor_eq": round(new_anchor, 2),
                                "from_stakes_u": old_stakes, "to_stakes_u": new_stakes,
                                "from_top_pct": top_before, "top_pct": top_now,
                                "ladder_level": _lvl, "equity_u": round(eq, 2)})
                if log_fn:
                    log_fn(f"dynamic_loop: PCT_AIRBAG {direction} anchor "
                           f"{float(old_anchor):.2f} -> {new_anchor:.2f}U "
                           f"top {top_before:.2f}% -> {top_now:.2f}% "
                           f"stakes {old_stakes} -> {new_stakes} (equity={eq:.2f}U)")
                if self.notifier is not None and stakes_changed:
                    arrow = f"站稳 {pa['up_hold_days']:.0f} 天自动加注" if direction == "UP" else "净值回落自动缩注"
                    self.notifier.notify_async(
                        subject=f"百分比气囊{arrow}：{old_stakes} → {new_stakes} U（基准 {new_anchor:.0f}U）",
                        body_text=(
                            f"百分比安全气囊基准净值已调整：\n\n"
                            f"- 基准净值：{float(old_anchor):.2f} U → {new_anchor:.2f} U\n"
                            f"- 三档注额：{old_stakes} → {new_stakes} U（最高档 {top_before:.2f}% → {top_now:.2f}%）\n"
                            f"- 当前总净值（含在途单）：{eq:.2f} U"
                        ),
                        cooldown_key=f"pct_airbag_{direction}",
                        cooldown_sec=1800,
                        log_fn=log_fn,
                    )
            return {"name": f"pct{top_now:.2f}%", "stakes_u": new_stakes,
                    "anchor_eq": round(new_anchor, 2), "event": event}

    def pct_airbag_status(self, now_sec=None):
        """Snapshot for reports/dashboards (None when pct_airbag is off)."""
        pa = self.pct_airbag_cfg()
        if pa is None:
            return None
        ts = float(now_sec if now_sec is not None else time.time())
        hold_sec = float(pa["up_hold_days"]) * 86400.0
        with self._lock:
            st = dict(self._state.get("pct_airbag") or {})
            last_eq = self._state.get("pct_airbag_last_eq")
        anchor = st.get("anchor_eq")
        started = st.get("started_ts")
        wmin = pct_airbag_window_min(st, ts, hold_sec)
        observed = (ts - float(started)) if started is not None else 0.0
        top_now, lvl = self.pct_effective_top(pa)
        return {
            "top_pct": top_now,
            "ladder_level": lvl,
            "anchor_eq": None if anchor is None else round(float(anchor), 2),
            "stakes_u": pct_airbag_stakes(anchor, top_now, pa["tier_ratios"],
                                          pa["min_stake_u"], pa["max_stake_u"]),
            "last_eq": last_eq,
            "window_min_eq": None if wmin is None else round(wmin, 2),
            "up_hold_days": pa["up_hold_days"],
            "observed_days": round(observed / 86400.0, 2),
        }

    # ---------- Equity-based stake ladder with hysteresis ----------
    def equity_ladder_enabled(self):
        cfg = self.load_cfg()
        if not cfg.get("enabled", True):
            return False
        el = cfg.get("equity_ladder") or {}
        return bool(el.get("enabled", False)) and bool(el.get("rungs"))

    @staticmethod
    def _cold_ladder_level(rungs, equity_u):
        lvl = 0
        for idx in range(1, len(rungs)):
            up_u = rungs[idx].get("up_u")
            if up_u is not None and equity_u >= up_u:
                lvl = idx
            else:
                break
        return lvl

    def update_equity_ladder(self, equity_u, now_sec=None, journal_fn=None, log_fn=None, _ladder_only=False):
        """Update equity ladder rung using Fast-Down / Slow-Up hysteresis:
        - Step DOWN immediately when equity drops below current rung's down_u (airbag survival).
        - Step UP only after equity holds >= next rung's up_u for `up_hold_days` consecutive days
          (prevents whipsaw on brief peak spikes).
        `equity_u` must be total account equity (free cash + in-flight live stakes)."""
        if equity_u is None:
            return None
        pa = self.pct_airbag_cfg()
        if pa is None and not self.equity_ladder_enabled():
            return None
        try:
            eq = float(equity_u)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(eq) or eq < 0:
            return None
        if pa is not None and not _ladder_only:
            top_before, _ = self.pct_effective_top(pa)
            if self.pct_ladder_combined(pa):
                # ladder decides which percentage set is active
                self.update_equity_ladder(eq, now_sec=now_sec, journal_fn=journal_fn,
                                          log_fn=log_fn, _ladder_only=True)
            return self._update_pct_airbag(pa, eq, now_sec, journal_fn, log_fn, top_before)
        if not self.equity_ladder_enabled():
            return None
        cfg = self.load_cfg()
        el_cfg = cfg.get("equity_ladder") or {}
        rungs = el_cfg.get("rungs") or []
        hold_sec = max(0.0, float(el_cfg.get("up_hold_days", 5.0))) * 86400.0
        if not rungs:
            return None
        ts = float(now_sec if now_sec is not None else time.time())
        with self._lock:
            prev_lvl = self._state.get("equity_ladder_level")
            if prev_lvl is None or not isinstance(prev_lvl, int) or prev_lvl < 0 or prev_lvl >= len(rungs):
                new_lvl = self._cold_ladder_level(rungs, eq)
                self._state["equity_ladder_level"] = new_lvl
                self._state["equity_ladder_last_eq"] = round(eq, 2)
                self._state["equity_ladder_updated_ts"] = round(ts, 1)
                self._state["equity_ladder_up_since_ts"] = None
                self.save_state()
                rung = rungs[new_lvl]
                if log_fn:
                    log_fn(
                        f"dynamic_loop: equity_ladder init -> {rung['name']} "
                        f"stakes={rung['stakes_u']} (equity={eq:.2f}U, hold={hold_sec/86400:.1f}d)"
                    )
                return rung

            new_lvl = prev_lvl
            up_since = self._state.get("equity_ladder_up_since_ts")
            state_dirty = False

            # 1. Fast DOWN (immediate airbag survival)
            if new_lvl > 0 and rungs[new_lvl].get("down_u") is not None and eq < rungs[new_lvl]["down_u"]:
                while new_lvl > 0 and rungs[new_lvl].get("down_u") is not None and eq < rungs[new_lvl]["down_u"]:
                    new_lvl -= 1
                if up_since is not None:
                    self._state["equity_ladder_up_since_ts"] = None
                    state_dirty = True
            # 2. Slow UP (must stay >= next rung up_u continuously for hold_sec)
            elif new_lvl + 1 < len(rungs):
                nxt_up = rungs[new_lvl + 1].get("up_u")
                if nxt_up is not None and eq >= nxt_up:
                    if hold_sec <= 0.0:
                        while new_lvl + 1 < len(rungs):
                            u = rungs[new_lvl + 1].get("up_u")
                            if u is not None and eq >= u:
                                new_lvl += 1
                            else:
                                break
                    elif up_since is None:
                        self._state["equity_ladder_up_since_ts"] = round(ts, 1)
                        state_dirty = True
                        if log_fn:
                            log_fn(
                                f"dynamic_loop: equity_ladder up-hold started for "
                                f"{rungs[new_lvl + 1]['name']} (eq={eq:.2f}U >= {nxt_up:.0f}U, "
                                f"need {hold_sec/86400:.1f}d)"
                            )
                    elif (ts - float(up_since)) >= hold_sec:
                        new_lvl += 1
                        self._state["equity_ladder_up_since_ts"] = None
                        state_dirty = True
                else:
                    if up_since is not None:
                        self._state["equity_ladder_up_since_ts"] = None
                        state_dirty = True
            else:
                if up_since is not None:
                    self._state["equity_ladder_up_since_ts"] = None
                    state_dirty = True

            self._state["equity_ladder_last_eq"] = round(eq, 2)
            if new_lvl != prev_lvl:
                old_r = rungs[prev_lvl]
                new_r = rungs[new_lvl]
                direction = "UP" if new_lvl > prev_lvl else "DOWN"
                self._state["equity_ladder_level"] = new_lvl
                self._state["equity_ladder_updated_ts"] = round(ts, 1)
                self.save_state()
                if journal_fn:
                    journal_fn({
                        "type": "EQUITY_LADDER_SHIFT",
                        "direction": direction,
                        "from_level": prev_lvl,
                        "to_level": new_lvl,
                        "from_name": old_r["name"],
                        "to_name": new_r["name"],
                        "from_stakes_u": old_r["stakes_u"],
                        "to_stakes_u": new_r["stakes_u"],
                        "equity_u": round(eq, 2),
                    })
                if log_fn:
                    log_fn(
                        f"dynamic_loop: EQUITY_LADDER {direction} "
                        f"{old_r['name']}{old_r['stakes_u']} -> {new_r['name']}{new_r['stakes_u']} "
                        f"(equity={eq:.2f}U)"
                    )
                if self.notifier is not None and not _ladder_only:
                    arrow = "自动升档" if direction == "UP" else "自动降档保命"
                    self.notifier.notify_async(
                        subject=f"资金档位{arrow}：{old_r['name']} → {new_r['name']}（净值 {eq:.1f}U）",
                        body_text=(
                            f"账户总净值触发动态安全气囊阶梯阈值，下注档位已自动切换：\n\n"
                            f"- 当前账户总净值（含在途单）：{eq:.2f} U\n"
                            f"- 档位变化：{old_r['name']} {old_r['stakes_u']} → {new_r['name']} {new_r['stakes_u']}\n"
                            f"- 说明：{'净值已连续站稳升档线，复利提速。' if direction == 'UP' else '净值触发保护线，立即缩手防爆仓。'}"
                        ),
                        cooldown_key=f"equity_ladder_{prev_lvl}_{new_lvl}",
                        cooldown_sec=300,
                        log_fn=log_fn,
                    )
            elif state_dirty:
                self.save_state()
            return rungs[new_lvl]

    def resolve_equity_stakes(self, fallback_stakes):
        """Return (stakes_dict, rung_name, rung_idx) when equity_ladder is enabled,
        otherwise (fallback_stakes, None, None).
        When pct_airbag is enabled it takes precedence: returns
        (stakes_dict, label, anchor_eq)."""
        pa = self.pct_airbag_cfg()
        if pa is not None:
            with self._lock:
                anchor = (self._state.get("pct_airbag") or {}).get("anchor_eq")
            top_now, _lvl = self.pct_effective_top(pa)
            st = pct_airbag_stakes(anchor, top_now, pa["tier_ratios"],
                                   pa["min_stake_u"], pa["max_stake_u"])
            label = (f"pct{top_now:.2f}%@{float(anchor):.0f}U" if anchor is not None else f"pct{top_now:.2f}%@cold") \
                + (f"/L{_lvl}" if _lvl is not None else "")
            return {0: st[0], 1: st[1], 2: st[2]}, label, anchor
        if not self.equity_ladder_enabled():
            return fallback_stakes, None, None
        cfg = self.load_cfg()
        rungs = (cfg.get("equity_ladder") or {}).get("rungs") or []
        with self._lock:
            lvl = self._state.get("equity_ladder_level")
            if lvl is None or not isinstance(lvl, int) or lvl < 0 or lvl >= len(rungs):
                ref_eq = float(cfg.get("bankroll_ref_u", 4000.0))
                lvl = self._cold_ladder_level(rungs, ref_eq)
            rung = rungs[lvl]
            st = rung["stakes_u"]
            return {0: int(st[0]), 1: int(st[1]), 2: int(st[2])}, rung["name"], lvl

    # ---------- Medium Layer recording ----------
    def record_vol60(self, coin, bar_idx, ts_sec, vol60):
        """Record UNFILTERED vol60 for every closed minute (zero truncation ratchet)."""
        if vol60 is None:
            return
        try:
            v = float(vol60)
        except (TypeError, ValueError):
            return
        if not math.isfinite(v) or v <= 0:
            return
        with self._lock:
            if self._vol_seen_min.get(coin) == bar_idx:
                return
            self._vol_seen_min[coin] = bar_idx
            self._vol_hist.append((float(ts_sec), v))
            try:
                os.makedirs(self.runtime_dir, exist_ok=True)
                with open(self.vol_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"t": round(float(ts_sec), 1),
                                        "c": coin[:3], "v": round(v, 8)}) + "\n")
            except Exception:
                pass

    def record_shadow_open(self, play, cell_id, coin, H, direction, pr,
                           trig_idx, entry_px, is_soft_disabled=False,
                           entry_ts=None):
        """Queue a shadow trade (tracked even when soft-disabled for revival).

        entry_ts (epoch sec) selects the delayed-strike caliber used by
        fast_backtest --delay 2s and bootstrap_dynamic_state.py: the entry
        price is the first index price observed at/after entry_ts and the
        exit price the first one at/after entry_ts + H*60 (see
        observe_price).  Without entry_ts the legacy caliber is kept
        (entry_px now, exit at the close of bar trig_idx + H)."""
        if entry_ts is None and (entry_px is None or entry_px <= 0):
            return
        with self._lock:
            key = (play, coin, int(trig_idx))
            for x in self._shadow_pending:
                if x["key"] == key:
                    return
            o = {
                "key": key, "play": play, "cid": cell_id, "coin": coin,
                "settle_idx": int(trig_idx) + int(H),
                "dir": 1 if direction > 0 else -1,
                "pr": float(pr), "entry": None,
                "sd": bool(is_soft_disabled),
            }
            if entry_ts is not None:
                o["entry_ts"] = float(entry_ts)
                o["exit_ts"] = float(entry_ts) + int(H) * 60
            else:
                o["entry"] = float(entry_px)
            self._shadow_pending.append(o)

    @staticmethod
    def _shadow_upnl(o, exit_px):
        sg = o["dir"] * (float(exit_px) - o["entry"])
        if sg > 0:
            return round(o["pr"], 4)
        if sg == 0:
            return 0.0
        return -1.0

    def _shadow_book(self, done, ts):
        """Append settled shadow rows [(order, upnl)] to ledger (lock held)."""
        lines = []
        for o, upnl in done:
            self._shadow_ledger.append((ts, o["play"], o["cid"], upnl, o["sd"]))
            self._day_stats["shadow_n"] += 1
            lines.append(json.dumps({
                "t": round(ts, 1), "p": o["play"], "cid": o["cid"],
                "u": upnl, "sd": o["sd"],
            }) + "\n")
        if lines:
            try:
                os.makedirs(self.runtime_dir, exist_ok=True)
                with open(self.ledger_path, "a", encoding="utf-8") as f:
                    f.writelines(lines)
            except Exception:
                pass

    def observe_price(self, coin, ts, px):
        """Feed one live index price sample (ts epoch sec) for `coin`.

        Fills delayed-strike shadow entries whose entry_ts has arrived and
        settles those whose exit_ts has arrived.  A sample that lands more
        than SHADOW_MAX_LAG_SEC after its target is too stale to stand in
        for that second (feed outage): the shadow trade is voided rather
        than booked on a wrong price."""
        try:
            p = float(px)
            t = float(ts)
        except (TypeError, ValueError):
            return 0
        if not (math.isfinite(p) and p > 0 and math.isfinite(t)):
            return 0
        done = []
        with self._lock:
            still = []
            for o in self._shadow_pending:
                if o["coin"] != coin or "entry_ts" not in o:
                    still.append(o)
                    continue
                if o["entry"] is None:
                    if t < o["entry_ts"]:
                        still.append(o)
                        continue
                    if t - o["entry_ts"] > SHADOW_MAX_LAG_SEC:
                        self._shadow_voids += 1
                        continue
                    o["entry"] = p
                if t < o["exit_ts"]:
                    still.append(o)
                    continue
                if t - o["exit_ts"] > SHADOW_MAX_LAG_SEC:
                    self._shadow_voids += 1
                    continue
                done.append((o, self._shadow_upnl(o, p)))
            self._shadow_pending = still
            if done:
                self._shadow_book(done, t)
        return len(done)

    def settle_shadow(self, coin, closed_idx, close_px, now_sec=None):
        """Bar-close hook: settle legacy shadow trades whose expiry bar has
        closed, and feed the bar close (stamped at the bar end) to the
        delayed-strike shadows as a fallback sample when the per-second
        feed is quiet."""
        if close_px is None or close_px <= 0:
            return 0
        ts = float(now_sec if now_sec is not None else time.time())
        done = []
        with self._lock:
            still = []
            for o in self._shadow_pending:
                if o["coin"] != coin or "entry_ts" in o \
                        or closed_idx < o["settle_idx"]:
                    still.append(o)
                    continue
                done.append((o, self._shadow_upnl(o, close_px)))
            self._shadow_pending = still
            if done:
                self._shadow_book(done, ts)
        return len(done) + self.observe_price(coin, ts, close_px)

    def on_live_order_placed(self, latency_ms=None, half_stake=False):
        with self._lock:
            if half_stake:
                self._day_stats["half_stake_n"] += 1
            if latency_ms is not None:
                try:
                    self._day_stats["latencies_ms"].append(float(latency_ms))
                except (TypeError, ValueError):
                    pass

    def on_live_settle(self, result, pnl_u, now_sec=None, equity_u=None, journal_fn=None, log_fn=None):
        """Update daily live P&L and enforce the 15% emergency black-swan stop."""
        ts = float(now_sec if now_sec is not None else time.time())
        day = _utc_day(ts)
        with self._lock:
            self._day_stats["live_n"] += 1
            if result == "win":
                self._day_stats["live_w"] += 1
            elif result == "lose":
                self._day_stats["live_l"] += 1
            else:
                self._day_stats["live_t"] += 1
            self._day_stats["live_pnl_u"] = round(
                self._day_stats["live_pnl_u"] + float(pnl_u), 2
            )
            cfg = self.load_cfg()
            if cfg.get("enabled", True):
                pct = float(cfg.get("emergency_daily_stop_pct", 0.15))
                ref = max(float(cfg.get("bankroll_ref_u", 5000.0)),
                          float(equity_u or 0.0))
                if pct > 0 and self._day_stats["live_pnl_u"] <= -pct * ref:
                    if self._state.get("daily_halted_day") != day:
                        self._state["daily_halted_day"] = day
                        self.save_state()
                        if journal_fn:
                            journal_fn({
                                "type": "EMERGENCY_DAILY_STOP",
                                "day_utc": day,
                                "day_pnl_u": self._day_stats["live_pnl_u"],
                                "limit_u": round(-pct * ref, 2),
                            })
                        if log_fn:
                            log_fn(
                                f"dynamic_loop: EMERGENCY_DAILY_STOP {day} "
                                f"pnl={self._day_stats['live_pnl_u']:+.1f}U "
                                f"limit={-pct * ref:.1f}U"
                            )
                        if self.notifier is not None:
                            self.notifier.notify_async(
                                subject=f"紧急熔断：当日实盘亏损达限额（{self._day_stats['live_pnl_u']:+.1f}U）",
                                body_text=(
                                    f"触发极端单日止损熔断，今日已自动停止实盘发单，次日 UTC 00:00 自动恢复。\n\n"
                                    f"- 日期 (UTC)：{day}\n"
                                    f"- 当日实盘净盈亏：{self._day_stats['live_pnl_u']:+.2f} U\n"
                                    f"- 熔断阈值：{-pct * ref:.2f} U（参考本金 {ref:.1f} U × {pct*100:.0f}%）\n"
                                    f"- 今日实盘成交：{self._day_stats['live_n']} 笔（胜 {self._day_stats['live_w']} / 负 {self._day_stats['live_l']}）"
                                ),
                                cooldown_key=f"emergency_stop_{day}",
                                cooldown_sec=3600,
                                log_fn=log_fn,
                            )

    # ---------- Periodic minute tick (daily report + 14-day slow rebalance) ----------
    def on_minute_tick(self, now_sec=None, journal_fn=None, log_fn=None):
        ts = float(now_sec if now_sec is not None else time.time())
        day = _utc_day(ts)
        with self._lock:
            if day != self._day_str:
                prev_day = self._day_str
                prev_stats = dict(self._day_stats)
                self._day_str = day
                self._day_stats = self._new_day_stats()
                if self._state.get("last_report_day") != prev_day:
                    self._write_daily_report(prev_day, prev_stats, ts, log_fn)
                    self._state["last_report_day"] = prev_day
                    self.save_state()
            if self.is_enabled():
                self.maybe_rebalance(ts, journal_fn=journal_fn, log_fn=log_fn, force=False)

    # ---------- Slow Layer rebalance ----------
    def maybe_rebalance(self, now_sec=None, journal_fn=None, log_fn=None, force=False):
        ts = float(now_sec if now_sec is not None else time.time())
        cfg = self.load_cfg()
        rebal_sec = int(cfg.get("rebal_days", 14)) * 86400
        last_ts = float(self._state.get("last_rebal_ts") or 0.0)
        if not force:
            if last_ts > 0 and (ts - last_ts) < rebal_sec:
                return None
            # Wait until we have at least 7 days of shadow ledger before first auto rebalance
            if last_ts == 0.0 and len(self._shadow_ledger) < 200:
                return None

        lookback_sec = int(cfg.get("lookback_days", 60)) * 86400
        cut = ts - lookback_sec
        min_n = int(cfg.get("min_cell_n", 15))
        soft_cut = float(cfg.get("soft_disable_ev_pct", -3.0))
        revive_cut = float(cfg.get("revive_ev_pct", 0.5))
        vh_q = float(cfg.get("vol_half_q", 0.75))
        vs_q = float(cfg.get("vol_stop_q", DEFAULT_CFG["vol_stop_q"]))

        with self._lock:
            vols = [v for (t, v) in self._vol_hist if t >= cut]
            new_vh = _quantile(vols, vh_q) if len(vols) >= 200 else self._state["vol_half_T"]
            new_vs = _quantile(vols, vs_q) if len(vols) >= 200 else self._state["vol_stop_T"]

            by_p = defaultdict(lambda: [0, 0.0, None])  # play -> [n, sum_upnl, cid]
            for (t, p, cid, upnl, _sd) in self._shadow_ledger:
                if t >= cut:
                    b = by_p[p]
                    b[0] += 1
                    b[1] += upnl
                    b[2] = cid

            new_soft = set(self._soft_disabled_set)
            newly_disabled = []
            newly_revived = []
            scored = []
            for p, (n, su, cid) in by_p.items():
                if n < min_n:
                    continue
                ev_pct = (su / n) * 100.0
                scored.append((ev_pct, n, p, cid))
                if p in new_soft:
                    if ev_pct >= revive_cut:
                        new_soft.discard(p)
                        newly_revived.append((p, cid, n, round(ev_pct, 2)))
                else:
                    if ev_pct < soft_cut:
                        new_soft.add(p)
                        newly_disabled.append((p, cid, n, round(ev_pct, 2)))

            new_tiers = dict(self._state.get("cell_tiers") or {})
            scored.sort(key=lambda x: x[0])
            tot_n = sum(x[1] for x in scored)
            acc = 0
            for ev_pct, n, p, cid in scored:
                acc += n
                if ev_pct < 0.0:
                    new_tiers[cid] = 0
                elif acc <= tot_n * 0.65 and ev_pct < 4.0:
                    new_tiers[cid] = 1
                else:
                    new_tiers[cid] = 2

            day = _utc_day(ts)
            report = {
                "day_utc": day,
                "ts": round(ts, 1),
                "auto_apply": bool(cfg.get("auto_apply", True)),
                "vol_samples": len(vols),
                "vol_half_T": round(float(new_vh), 8),
                "vol_stop_T": round(float(new_vs), 8),
                "scored_cells": len(scored),
                "soft_disabled_count": len(new_soft),
                "newly_disabled": newly_disabled,
                "newly_revived": newly_revived,
                "soft_disabled": sorted(new_soft),
            }

            if cfg.get("auto_apply", True):
                self._state["vol_half_T"] = float(new_vh)
                self._state["vol_stop_T"] = float(new_vs)
                self._state["cell_tiers"] = new_tiers
                self._state["last_rebal_day"] = day
                self._state["last_rebal_ts"] = ts
                self._soft_disabled_set = new_soft
                self.save_state()
                self._prune_files(ts - (int(cfg.get("lookback_days", 60)) + 15) * 86400)
                if journal_fn:
                    journal_fn(dict(report, type="DYNAMIC_REBALANCE"))
                self._write_rebalance_md(day, report, applied=True)
                if log_fn:
                    log_fn(
                        f"dynamic_loop: REBALANCE applied ({day}) "
                        f"vol_half={new_vh:.6f} vol_stop={new_vs:.6f} "
                        f"soft_off={len(new_soft)} (+{len(newly_disabled)} / -{len(newly_revived)})"
                    )
            else:
                self._state["last_rebal_day"] = day
                self._state["last_rebal_ts"] = ts
                self.save_state()
                self._write_rebalance_md(day, report, applied=False)
                if log_fn:
                    log_fn(f"dynamic_loop: REBALANCE suggestion written ({day}, auto_apply=false)")
            return report

    def _prune_files(self, keep_after_ts):
        self._vol_hist = [x for x in self._vol_hist if x[0] >= keep_after_ts]
        self._shadow_ledger = [x for x in self._shadow_ledger if x[0] >= keep_after_ts]
        for path, key in ((self.vol_path, "t"), (self.ledger_path, "t")):
            if not os.path.exists(path):
                continue
            try:
                kept = []
                with open(path, encoding="utf-8") as f:
                    for ln in f:
                        if not ln.strip():
                            continue
                        if float(json.loads(ln)[key]) >= keep_after_ts:
                            kept.append(ln)
                tmp = f"{path}.tmp.{os.getpid()}"
                with open(tmp, "w", encoding="utf-8") as f:
                    f.writelines(kept)
                os.replace(tmp, path)
            except Exception:
                pass

    # ---------- Chinese Reports ----------
    def _write_daily_report(self, day_str, st, now_sec, log_fn=None):
        try:
            os.makedirs(self.logs_dir, exist_ok=True)
            n = st["live_n"]
            w, l = st["live_w"], st["live_l"]
            wr = (w / (w + l) * 100.0) if (w + l) else 0.0
            lats = st["latencies_ms"]
            avg_lat = (sum(lats) / len(lats)) if lats else 0.0
            # Last 14d shadow top/bottom
            cut14 = now_sec - 14 * 86400
            by_p = defaultdict(lambda: [0, 0.0, None])
            for (t, p, cid, upnl, _sd) in self._shadow_ledger:
                if t >= cut14:
                    b = by_p[p]; b[0] += 1; b[1] += upnl; b[2] = cid
            ranked = sorted(
                [(su / cnt * 100.0, cnt, p, cid) for p, (cnt, su, cid) in by_p.items() if cnt >= 5]
            )
            lines = [
                f"# 每日实盘复盘简报（{day_str} UTC）",
                "",
                "## 一、今日实盘概览",
                f"- **成交笔数**：{n} 笔（胜 {w} / 负 {l} / 胜率 **{wr:.1f}%**）",
                f"- **今日净盈亏**：**{st['live_pnl_u']:+.1f} U**",
                f"- **快层半仓保护触发**：{st['half_stake_n']} 笔",
                f"- **平均发单耗时 (`latency_ms`)**：{avg_lat:.0f} ms（样本 {len(lats)} 笔）",
                f"- **极端日止损熔断**：{'已触发' if self._state.get('daily_halted_day') == day_str else '未触发'}",
                f"- **当前波动率阈值**：半仓 `{self.effective_vol_half_T():.6f}` / 停单 `{self.effective_vol_stop_T():.6f}`",
                f"- **当前自动软禁用策略 ({len(self._soft_disabled_set)} 个)**：`{', '.join(sorted(self._soft_disabled_set)) or '无'}`",
            ]
            _pas = self.pct_airbag_status(now_sec)
            if _pas is not None:
                lines.append(
                    f"- **百分比气囊**：最高档 `{_pas['top_pct']:.2f}%`，基准净值 "
                    f"`{(_pas['anchor_eq'] or 0):.1f} U`，三档注额 `{_pas['stakes_u']} U`，"
                    f"近 {_pas['up_hold_days']:.0f} 天最低净值 `{(_pas['window_min_eq'] or 0):.1f} U`"
                )
            elif self.equity_ladder_enabled():
                _es, _ename, _elvl = self.resolve_equity_stakes({})
                _leq = self._state.get("equity_ladder_last_eq")
                lines.append(
                    f"- **当前净值动态档位**：`{_ename}` `{[_es.get(0), _es.get(1), _es.get(2)]} U`"
                    + (f"（最近净值 `{_leq:.1f} U`）" if _leq is not None else "")
                )
            lines += [
                "",
                "## 二、近 14 天影子账本预警（最弱 / 最强 Top 5）",
            ]
            if ranked:
                lines.append("- **预警（最弱 5 个）**：")
                for ev, cnt, p, cid in ranked[:5]:
                    tag = " [已软禁用]" if p in self._soft_disabled_set else ""
                    lines.append(f"  - `{p}` ({cid}): {cnt} 笔，EV `{ev:+.1f}%`{tag}")
                lines.append("- **领跑（最强 5 个）**：")
                for ev, cnt, p, cid in ranked[-5:][::-1]:
                    tag = " [可关注复活]" if p in self._soft_disabled_set else ""
                    lines.append(f"  - `{p}` ({cid}): {cnt} 笔，EV `{ev:+.1f}%`{tag}")
            else:
                lines.append("- 近 14 天影子账本样本积累中（<5 笔/策略）。")
            path = os.path.join(self.logs_dir, f"daily-report-{day_str}.md")
            report_text = "\n".join(lines) + "\n"
            with open(path, "w", encoding="utf-8") as f:
                f.write(report_text)
            if log_fn:
                log_fn(f"dynamic_loop: daily report saved -> {path}")
            if self.notifier is not None:
                self.notifier.notify_async(
                    subject=f"每日实盘总结 ({day_str}) | {st['live_pnl_u']:+.1f}U | {n}笔 胜率{wr:.1f}%",
                    body_text=report_text,
                    cooldown_key=f"daily_report_{day_str}",
                    cooldown_sec=3600,
                    log_fn=log_fn,
                )
        except Exception:
            pass

    def _write_rebalance_md(self, day_str, rep, applied):
        try:
            os.makedirs(self.logs_dir, exist_ok=True)
            prefix = "rebalance-report" if applied else "rebalance-suggestion"
            path = os.path.join(self.logs_dir, f"{prefix}-{day_str}.md")
            lines = [
                f"# 慢层 14 天滚动换血{'结果（已自动生效）' if applied else '建议（等待人工确认）'} — {day_str}",
                "",
                f"- **波动率样本数（未过滤）**：{rep['vol_samples']} 分钟",
                f"- **最新波动率半仓阈值 (p75)**：`{rep['vol_half_T']:.6f}`",
                f"- **最新波动率停单阈值**：`{rep['vol_stop_T']:.6f}`",
                f"- **本次评估策略数**：{rep['scored_cells']} 个",
                f"- **当前软禁用总数**：{rep['soft_disabled_count']} 个（`{', '.join(rep['soft_disabled']) or '无'}`）",
                "",
                "## 本轮新增软禁用（仍保留影子跟踪）",
            ]
            if rep["newly_disabled"]:
                for p, cid, n, ev in rep["newly_disabled"]:
                    lines.append(f"- `{p}` ({cid}): 近 60 天 {n} 笔，EV `{ev:+.2f}%`")
            else:
                lines.append("- 无")
            lines.append("\n## 本轮影子复活（重回主力）")
            if rep["newly_revived"]:
                for p, cid, n, ev in rep["newly_revived"]:
                    lines.append(f"- `{p}` ({cid}): 近 60 天 {n} 笔，EV `{ev:+.2f}%`")
            else:
                lines.append("- 无")
            report_text = "\n".join(lines) + "\n"
            with open(path, "w", encoding="utf-8") as f:
                f.write(report_text)
            if self.notifier is not None:
                self.notifier.notify_async(
                    subject=f"14天慢层自动换血报告 ({day_str}) | 软停{rep['soft_disabled_count']}个",
                    body_text=report_text,
                    cooldown_key=f"rebal_report_{day_str}",
                    cooldown_sec=3600,
                )
        except Exception:
            pass


def _cli():
    src_dir = os.path.dirname(os.path.abspath(__file__))
    base = os.path.dirname(src_dir) if os.path.basename(src_dir) == "src" else src_dir
    mgr = DynamicLoopManager(
        os.path.join(base, "config", "config.json"),
        os.path.join(base, "runtime"),
        os.path.join(base, "logs"),
    )
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "status":
        print(json.dumps({
            "cfg": mgr.load_cfg(),
            "state": mgr._state,
            "vol_hist_len": len(mgr._vol_hist),
            "shadow_ledger_len": len(mgr._shadow_ledger),
        }, indent=2, ensure_ascii=False))
    elif cmd == "rebalance":
        rep = mgr.maybe_rebalance(force=True, log_fn=print)
        print(json.dumps(rep, indent=2, ensure_ascii=False))
    else:
        print("Usage: python3 src/dynamic_loop.py [status|rebalance]")


if __name__ == "__main__":
    _cli()
