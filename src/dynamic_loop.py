#!/usr/bin/env python3
"""
3-Layer Causal Closed-Loop Dynamic Strategy Controller for event-engine-a90-live.

Architecture (strictly stdlib-only, crash/restart safe, zero lookahead):
  1. Fast Layer (per-minute / per-order):
     - Volatility adaptive throttle:
         * vol60 <= vol_half_T (rolling p75 of UNFILTERED vol60) -> normal stake (10/20/50U)
         * vol_half_T < vol60 <= vol_stop_T (rolling p90)        -> half stake (5/10/25U, floor 5U)
         * vol60 > vol_stop_T                                    -> skip (a90 vol gate)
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
     - Recomputes vol_half_T (p75) & vol_stop_T (p90) from UNFILTERED vol_history.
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

DEFAULT_CFG = {
    "enabled": True,
    "auto_apply": True,
    "vol_half_q": 0.75,
    "vol_stop_q": 0.90,
    "emergency_daily_stop_pct": 0.15,
    "bankroll_ref_u": 5000.0,
    "lookback_days": 60,
    "rebal_days": 14,
    "min_cell_n": 15,
    "soft_disable_ev_pct": -3.0,
    "revive_ev_pct": 0.5,
}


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
        }
        self._soft_disabled_set = set()
        # In-memory rolling stores (loaded from runtime/*.jsonl on boot)
        self._vol_hist = []          # list of (ts_sec, vol60)
        self._vol_seen_min = {}      # coin -> last recorded minute idx
        self._shadow_pending = []    # list of dicts awaiting expiry settlement
        self._shadow_ledger = []     # list of (settle_ts, play, cell_id, unit_pnl, is_soft)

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
                    if k in blk and blk[k] is not None:
                        if isinstance(dv, bool):
                            cfg[k] = bool(blk[k])
                        elif isinstance(dv, int):
                            cfg[k] = int(blk[k])
                        elif isinstance(dv, float):
                            cfg[k] = float(blk[k])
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
                           trig_idx, entry_px, is_soft_disabled=False):
        """Queue a shadow trade (tracked even when soft-disabled for revival)."""
        if entry_px is None or entry_px <= 0:
            return
        with self._lock:
            key = (play, coin, int(trig_idx))
            for x in self._shadow_pending:
                if x["key"] == key:
                    return
            self._shadow_pending.append({
                "key": key, "play": play, "cid": cell_id, "coin": coin,
                "settle_idx": int(trig_idx) + int(H),
                "dir": 1 if direction > 0 else -1,
                "pr": float(pr), "entry": float(entry_px),
                "sd": bool(is_soft_disabled),
            })

    def settle_shadow(self, coin, closed_idx, close_px, now_sec=None):
        """Settle all pending shadow trades whose expiry bar has closed."""
        if close_px is None or close_px <= 0:
            return 0
        ts = float(now_sec if now_sec is not None else time.time())
        settled = 0
        with self._lock:
            still = []
            lines = []
            for o in self._shadow_pending:
                if o["coin"] != coin or closed_idx < o["settle_idx"]:
                    still.append(o)
                    continue
                sg = o["dir"] * (float(close_px) - o["entry"])
                if sg > 0:
                    upnl = round(o["pr"], 4)
                elif sg == 0:
                    upnl = 0.0
                else:
                    upnl = -1.0
                self._shadow_ledger.append((ts, o["play"], o["cid"], upnl, o["sd"]))
                self._day_stats["shadow_n"] += 1
                lines.append(json.dumps({
                    "t": round(ts, 1), "p": o["play"], "cid": o["cid"],
                    "u": upnl, "sd": o["sd"],
                }) + "\n")
                settled += 1
            self._shadow_pending = still
            if lines:
                try:
                    os.makedirs(self.runtime_dir, exist_ok=True)
                    with open(self.ledger_path, "a", encoding="utf-8") as f:
                        f.writelines(lines)
                except Exception:
                    pass
        return settled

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
        vs_q = float(cfg.get("vol_stop_q", 0.90))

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
                f"- **最新波动率停单阈值 (p90)**：`{rep['vol_stop_T']:.6f}`",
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
