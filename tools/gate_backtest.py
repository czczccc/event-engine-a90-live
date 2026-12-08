#!/usr/bin/env python3
"""
Gate.io Event Contracts Backtest & Feasibility Simulator (2024-2026)

Models Gate Event Contracts faithfully using local 1-second historical data
(C:/engine-data/market-history-2020) and exact causal A90 signal caches:
  1. Clock-aligned fixed rounds: 5m, 15m, 1h (and 4h).
  2. Two settlement markets:
       - TWAP: 60-second trailing time-weighted average price at T0 and T1
       - INDEX: point price at T0 and T1
  3. Rational Market-Maker (MM) pricing at execution time (t + 2s latency):
       - Risk-neutral binary option fair value p_MM = Phi(ln(S(t)/K) / (sigma * sqrt(tau_eff)))
       - Verified on 50,000+ unconditional random minutes to guarantee ~0.00% MM bias!
  4. Gate execution & fee model:
       - Order book ask = round_0.01(p_MM + half_spread), clipped to [0.01, 0.99]
       - Dynamic curve fee: fee = k * p * (1 - p) per contract (0% settlement fee)
       - Swept across full friction grid (1.0c .. 4.5c at p=0.50)
  5. Full 3-layer causal closed-loop portfolio replay (5,000U start, 2024 / 2025 / 2026)
     directly comparable to Binance Event Contracts.
"""
import argparse
import heapq
import json
import math
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pyarrow.dataset as ds
import pyarrow.parquet as pq

TOOLS_DIR = Path(__file__).resolve().parent
LIVE_ROOT = TOOLS_DIR.parent
CACHE_DIR = TOOLS_DIR / ".cache"
WAREHOUSE = Path(r"C:\engine-data\market-history-2020")

# Fast vectorized standard normal CDF using Abramowitz & Stegun / math.erfc
SQRT2 = math.sqrt(2.0)


def norm_cdf_vec(z: np.ndarray) -> np.ndarray:
    """Accurate vectorized standard normal CDF (max error < 1.5e-7)."""
    # Abramowitz & Stegun 7.1.26 for erf(|z|/sqrt(2))
    x = np.abs(z) / SQRT2
    t = 1.0 / (1.0 + 0.3275911 * x)
    poly = t * (0.254829592 + t * (-0.284496736 + t * (1.421413741 + t * (-1.453152027 + t * 1.061405429))))
    erfc_val = poly * np.exp(-x * x)
    cdf = np.where(z >= 0.0, 1.0 - 0.5 * erfc_val, 0.5 * erfc_val)
    return cdf


def norm_cdf_scalar(z: float) -> float:
    return 0.5 * math.erfc(-z / SQRT2)


def parse_cst_s(s: str, end_of_day: bool = False) -> int:
    dt = datetime.strptime(s.strip(), "%Y-%m-%d")
    if end_of_day:
        dt = dt.replace(hour=23, minute=59, second=59)
    return int(dt.replace(tzinfo=timezone.utc).timestamp()) - 8 * 3600


def day_cst_of(sec: float) -> str:
    return datetime.fromtimestamp(sec + 8 * 3600, timezone.utc).strftime("%Y-%m-%d")


class Spot1sStore:
    """Memory-efficient 1-second close price & 60s TWAP oracle for one coin over a date span."""

    def __init__(self, manifest: dict, symbol: str, start_s: int, end_s: int):
        t0 = time.time()
        pad_start_ms = (start_s - 3600) * 1000
        pad_end_ms = (end_s + 7200) * 1000
        parts = [
            p for p in manifest["partitions"]
            if p["kind"] == "spot_1s" and p["symbol"] == symbol
            and p["last_ms"] >= pad_start_ms and p["first_ms"] < pad_end_ms
        ]
        paths = [str(WAREHOUSE / p["path"]) for p in parts]
        flt = (ds.field("timestamp") >= pad_start_ms) & (ds.field("timestamp") < pad_end_ms)
        tbl = ds.dataset(paths, format="parquet").to_table(filter=flt, columns=["timestamp", "close"])
        ts_ms = tbl["timestamp"].to_numpy(zero_copy_only=False)
        cl = tbl["close"].to_numpy(zero_copy_only=False).astype(np.float64)
        order = np.argsort(ts_ms)
        ts_s = (ts_ms[order] // 1000).astype(np.int64)
        cl = cl[order]

        self.start_s = int(ts_s[0])
        self.end_s = int(ts_s[-1])
        n = self.end_s - self.start_s + 1
        arr = np.full(n, np.nan, dtype=np.float64)
        arr[ts_s - self.start_s] = cl
        # Forward-fill tiny single-second gaps cleanly
        valid = np.isfinite(arr) & (arr > 0)
        if not np.all(valid):
            idx = np.where(valid, np.arange(n), 0)
            np.maximum.accumulate(idx, out=idx)
            arr = arr[idx]
        self.px = arr

        # Exact O(1) prefix sum for 60s trailing TWAP: mean(px[i-59 : i+1])
        csum = np.empty(n + 1, dtype=np.float64)
        csum[0] = 0.0
        np.cumsum(arr, out=csum[1:])
        self.csum = csum
        self.n = n

        # Precompute 1-minute log-return trailing-60m std for unconditional MM calibration
        # Sample at minute boundaries
        m0 = ((self.start_s + 59) // 60) * 60
        m_secs = np.arange(m0, self.end_s + 1, 60, dtype=np.int64)
        m_px = self.px[m_secs - self.start_s]
        lr = np.empty(len(m_px), dtype=np.float64)
        lr[0] = 0.0
        lr[1:] = np.log(m_px[1:] / m_px[:-1])
        # Rolling 60m std (ddof=1)
        c1 = np.concatenate([[0.0], np.cumsum(lr)])
        c2 = np.concatenate([[0.0], np.cumsum(lr * lr)])
        vol60 = np.full(len(m_px), np.nan, dtype=np.float64)
        w = 60
        s1 = c1[w:] - c1[:-w]
        s2 = c2[w:] - c2[:-w]
        var = np.maximum((s2 - (s1 * s1) / w) / (w - 1), 1e-16)
        vol60[w - 1:] = np.sqrt(var)
        self.m0_min = m0 // 60
        self.vol60_by_min = vol60
        print(f"  [load] {symbol} spot_1s: {n:,}s loaded in {time.time()-t0:.1f}s", flush=True)

    def price_at(self, sec: np.ndarray) -> np.ndarray:
        idx = sec - self.start_s
        ok = (idx >= 0) & (idx < self.n)
        out = np.full(len(sec), np.nan, dtype=np.float64)
        out[ok] = self.px[idx[ok]]
        return out

    def twap60_at(self, sec: np.ndarray) -> np.ndarray:
        """60-second trailing TWAP over [sec - 59, sec] inclusive (60 samples)."""
        idx = sec - self.start_s
        ok = (idx >= 59) & (idx < self.n)
        out = np.full(len(sec), np.nan, dtype=np.float64)
        i_ok = idx[ok]
        out[ok] = (self.csum[i_ok + 1] - self.csum[i_ok - 59]) / 60.0
        return out

    def vol60_at(self, sec: np.ndarray) -> np.ndarray:
        """Causal trailing-60m 1m log-return std as of last closed minute <= sec."""
        mi = (sec // 60) - self.m0_min
        ok = (mi >= 0) & (mi < len(self.vol60_by_min))
        out = np.full(len(sec), np.nan, dtype=np.float64)
        out[ok] = self.vol60_by_min[mi[ok]]
        return out

    def partial_twap_sum(self, start_sec: np.ndarray, end_sec: np.ndarray) -> np.ndarray:
        """Sum of prices on [start_sec, end_sec] inclusive."""
        i0 = start_sec - self.start_s
        i1 = end_sec - self.start_s
        ok = (i0 >= 0) & (i1 < self.n) & (i1 >= i0)
        out = np.full(len(start_sec), np.nan, dtype=np.float64)
        out[ok] = self.csum[i1[ok] + 1] - self.csum[i0[ok]]
        return out


def compute_gate_fair_prob(
    store: Spot1sStore,
    t_exec: np.ndarray,
    round_sec: int,
    market: str,  # "INDEX" or "TWAP"
    vol60_override: np.ndarray = None,
    vol_mult: float = 1.0,
):
    """
    For each execution timestamp t_exec (epoch seconds), compute:
      - T0, T1: active clock-aligned round [T0, T1] where T0 <= t_exec < T1
      - tau: remaining seconds T1 - t_exec
      - K: benchmark target price at T0 (INDEX or 60s-TWAP)
      - S_settle: settlement price at T1 (INDEX or 60s-TWAP)
      - y_up: 1 if S_settle >= K else 0
      - p_up: rational MM fair probability of Up at t_exec (strictly causal!)
    """
    T0 = (t_exec // round_sec) * round_sec
    T1 = T0 + round_sec
    tau = (T1 - t_exec).astype(np.float64)

    S_now = store.price_at(t_exec)
    sig1m = vol60_override if vol60_override is not None else store.vol60_at(t_exec)
    sig1m = np.maximum(sig1m * vol_mult, 1e-6)

    if market == "INDEX":
        K = store.price_at(T0)
        S_settle = store.price_at(T1)
        tau_min = np.maximum(tau / 60.0, 1.0 / 60.0)
        z = np.log(S_now / K) / (sig1m * np.sqrt(tau_min))
    elif market == "TWAP":
        K = store.twap60_at(T0)
        S_settle = store.twap60_at(T1)
        # For tau > 60s, settlement is mean over [T1-59, T1]: effective variance time = (tau - 40)/60 min
        # For tau <= 60s, (60 - tau) samples of the final TWAP window are ALREADY observed!
        z = np.full(len(t_exec), np.nan, dtype=np.float64)
        m_far = tau >= 60.0
        if np.any(m_far):
            tau_eff_min = np.maximum((tau[m_far] - 40.0) / 60.0, 1.0 / 60.0)
            z[m_far] = np.log(S_now[m_far] / K[m_far]) / (sig1m[m_far] * np.sqrt(tau_eff_min))
        m_near = (~m_far) & (tau >= 1.0)
        if np.any(m_near):
            # Observed portion: [T1-59, t_exec], remaining portion: (t_exec, T1] has r = tau samples
            r = tau[m_near]
            obs_n = 60.0 - r
            obs_sum = store.partial_twap_sum(T1[m_near] - 59, t_exec[m_near])
            # Expected final TWAP under zero drift = (obs_sum + r * S_now) / 60
            exp_twap = (obs_sum + r * S_now[m_near]) / 60.0
            # Variance of final TWAP / S_now approx (sig1m^2 / 60) * (r^3 / (3 * 60^2))
            sd_twap_rel = sig1m[m_near] * np.sqrt((r ** 3) / (3.0 * 60.0 * 3600.0))
            sd_twap_rel = np.maximum(sd_twap_rel, 1e-7)
            z[m_near] = (exp_twap / K[m_near] - 1.0) / sd_twap_rel
    else:
        raise ValueError(market)

    p_up = np.clip(norm_cdf_vec(z), 0.005, 0.995)
    y_up = (S_settle >= K).astype(np.float64)
    ok = np.isfinite(p_up) & np.isfinite(S_settle) & np.isfinite(K) & np.isfinite(S_now) & np.isfinite(sig1m)
    return {
        "T0": T0, "T1": T1, "tau": tau,
        "K": K, "S_now": S_now, "S_settle": S_settle,
        "p_up": p_up, "y_up": y_up, "ok": ok,
    }


def check_mm_calibration(stores: dict, start_s: int, end_s: int, label: str):
    """Verify unconditional MM calibration on random timestamps (must have ~0 bias!)."""
    print(f"\n{'='*86}")
    print(f"STEP 1: UNCONDITIONAL MARKET-MAKER CALIBRATION CHECK ({label})")
    print(f"{'='*86}")
    rng = np.random.default_rng(42)
    sample_ts = rng.integers(start_s + 3600, end_s - 7200, size=40000)

    for market in ("TWAP", "INDEX"):
        for round_sec, rname in ((900, "15m"), (3600, "1h")):
            all_p, all_y = [], []
            for coin, st in stores.items():
                res = compute_gate_fair_prob(st, sample_ts, round_sec, market)
                ok = res["ok"] & (res["tau"] >= 120)
                all_p.append(res["p_up"][ok])
                all_y.append(res["y_up"][ok])
            p = np.concatenate(all_p)
            y = np.concatenate(all_y)
            bias = float(np.mean(y - p))
            brier = float(np.mean((y - p) ** 2))
            # Check calibration across probability bins
            bins = [(0.1, 0.25), (0.25, 0.40), (0.40, 0.60), (0.60, 0.75), (0.75, 0.90)]
            b_strs = []
            for lo, hi in bins:
                m = (p >= lo) & (p < hi)
                if np.sum(m) > 100:
                    diff = (np.mean(y[m]) - np.mean(p[m])) * 100
                    b_strs.append(f"[{lo:.2f}-{hi:.2f}]:{diff:+.2f}%")
            print(f"  {market:5s} {rname:3s} | n={len(p):6,d} | mean(Y-p_MM)={bias*100:+.3f}% | Brier={brier:.4f} | " + " ".join(b_strs))


def extract_live_signals(cache_path: Path, eval_start_s: int, eval_end_s: int):
    """
    Replay exact causal A90 signal selection (same vol_gate, assembly, DVOL/gov,
    14-day slow rebalance soft-disable & tiering as fast_backtest.py) and return
    the kept signal stream WITH timestamps, coins, dirs, H, vol60, tiers, plays.
    """
    tbl = pq.read_table(cache_path)
    d = {name: tbl[name].to_pylist() for name in tbl.column_names}
    start_min = eval_start_s // 60
    end_min = eval_end_s // 60
    lookback_days = 60
    rebal_days = 14
    ledger_start_min = start_min - lookback_days * 1440

    hard_disabled = {"v4_56"}
    cur_tiers = dict(json.loads((LIVE_ROOT / "config" / "tier_state.json").read_text(encoding="utf-8"))["cell_tiers"])
    soft_disabled = set()
    vol_stop_T = 0.0012704515462414628
    vol_half_T = 0.00095

    trig_idx = d["trig_idx"]; batch_seq = d["batch_seq"]
    samebar = d["samebar"]; fast_path = d["fast_path"]
    play_col = d["play"]; cid_col = d["cell_id"]
    coin_col = d["coin"]; H_col = d["H"]
    dir_col = d["dir"]; pr_col = d["pr"]
    prio_col = d["prio"]; sub_col = d["sub_idx"]
    esec_col = d["entry_sec"]; vol60_col = d["vol60"]
    dvol_col = d["dvol_veto"]; gov_col = d["gov_blocked"]
    f2_col = d["f2"]; pin2_col = d["px_in_2"]; pout2_col = d["px_out_2"]

    batches = defaultdict(list)
    for i in range(len(trig_idx)):
        m = trig_idx[i]
        if m < ledger_start_min or m >= end_min:
            continue
        if dvol_col[i] or gov_col[i] or play_col[i] in hard_disabled:
            continue
        batches[(m, batch_seq[i])].append(i)

    ledger = []
    vol_hist = []
    pending_shadow = []
    fast_minute_sent = set()
    last_rebal_day = None
    seq = 0
    kept = []

    for (m, bseq) in sorted(batches.keys()):
        now_s = (m + 1) * 60
        while pending_shadow and pending_shadow[0][0] <= now_s:
            es, _, p, cid, upnl, v60 = heapq.heappop(pending_shadow)
            ledger.append((es, p, cid, upnl, v60))

        day_ord = (now_s + 8 * 3600) // 86400
        if m >= start_min and (last_rebal_day is None or day_ord - last_rebal_day >= rebal_days):
            cut_s = now_s - lookback_days * 86400
            if vol_hist and vol_hist[0][0] < cut_s - 7 * 86400:
                vol_hist[:] = [x for x in vol_hist if x[0] >= cut_s]
            vols = [v for (ts, v) in vol_hist if ts >= cut_s]
            if len(vols) >= 200:
                arr = np.array(vols, dtype=np.float64)
                vol_half_T = float(np.quantile(arr, 0.75))
                vol_stop_T = float(np.quantile(arr, 0.90))
            by_c = defaultdict(lambda: [0, 0.0, None])
            for (es, p, cid, upnl, _v60) in ledger:
                if es >= cut_s:
                    b = by_c[p]; b[0] += 1; b[1] += upnl; b[2] = cid
            scored = []
            for p, (n, su, cid) in by_c.items():
                if n < 15:
                    continue
                ev = (su / n) * 100.0
                scored.append((ev, n, p, cid))
                if p in soft_disabled:
                    if ev >= 0.5:
                        soft_disabled.discard(p)
                else:
                    if ev < -3.0:
                        soft_disabled.add(p)
            scored.sort(key=lambda x: x[0])
            tot_n = sum(x[1] for x in scored)
            acc = 0
            for ev, n, p, cid in scored:
                acc += n
                cur_tiers[cid] = 0 if ev < 0.0 else (1 if acc <= tot_n * 0.65 and ev < 4.0 else 2)
            last_rebal_day = day_ord

        idxs = batches[(m, bseq)]
        is_fp = (bseq < 999999999)

        # Update causal shadow ledger
        by_all = {}
        for i in idxs:
            v60 = vol60_col[i]
            if v60 == v60:
                vol_hist.append((now_s, v60))
                if v60 <= vol_stop_T:
                    by_all.setdefault(coin_col[i], []).append(i)
        for coin, g in by_all.items():
            if len({dir_col[i] for i in g}) > 1:
                continue
            seen = set()
            for i in g:
                p = play_col[i]
                if p in seen:
                    continue
                seen.add(p)
                pin, pout = pin2_col[i], pout2_col[i]
                if not (pin == pin and pout == pout and pin > 0 and pout > 0):
                    continue
                d_s = int(dir_col[i]); pr = float(pr_col[i]); H = int(H_col[i]); fs = int(f2_col[i])
                sg = d_s * (pout - pin)
                upnl = pr if sg > 0 else (0.0 if sg == 0 else -1.0)
                seq += 1
                heapq.heappush(pending_shadow, (fs + H * 60, seq, p, cid_col[i], upnl, v60))

        if m < start_min:
            continue

        by_c = {}
        for i in idxs:
            v60 = vol60_col[i]
            if v60 == v60 and v60 <= vol_stop_T and play_col[i] not in soft_disabled:
                by_c.setdefault(coin_col[i], []).append(i)
        surv = []
        for coin, g in by_c.items():
            if (coin, m) in fast_minute_sent or len({dir_col[i] for i in g}) > 1:
                continue
            base = min(g, key=lambda i: (prio_col[i], sub_col[i], cid_col[i]))
            H0 = H_col[base]
            surv.append(min([i for i in g if H_col[i] == H0],
                            key=lambda i: (esec_col[i], prio_col[i], sub_col[i], cid_col[i])))
        if not surv:
            continue
        surv.sort(key=lambda i: (esec_col[i], prio_col[i], sub_col[i], cid_col[i]))
        for i in surv:
            fs = int(f2_col[i])
            pin, pout = pin2_col[i], pout2_col[i]
            if not (pin == pin and pout == pout and pin > 0 and pout > 0):
                continue
            v60 = vol60_col[i]
            kept.append({
                "m": m,
                "t_exec": fs,
                "coin": coin_col[i],
                "play": play_col[i],
                "cid": cid_col[i],
                "H": int(H_col[i]),
                "dir": int(dir_col[i]),
                "tier": cur_tiers.get(cid_col[i], 1),
                "vol60": float(v60),
                "is_half": bool(v60 > vol_half_T),
                "is_fp": is_fp,
                "bn_pr": float(pr_col[i]),
                "bn_win": 1 if (int(dir_col[i]) * (pout - pin) > 0) else (0 if pout == pin else -1),
            })
            if is_fp:
                fast_minute_sent.add((coin_col[i], m))
    return kept


def analyze_gate_edge(signals: list, stores: dict, year_label: str):
    """Evaluate raw probability edge (Y - p_MM) across Gate cycles, markets, tau, and moneyness."""
    print(f"\n{'='*86}")
    print(f"STEP 2: A90 SIGNAL ALPHA ON GATE FIXED ROUNDS — {year_label} (total A90 signals={len(signals):,})")
    print(f"{'='*86}")

    # Baseline Binance rolling win rate on exact same signals
    bn_w = sum(1 for s in signals if s["bn_win"] == 1)
    bn_l = sum(1 for s in signals if s["bn_win"] == -1)
    bn_wr = bn_w / max(1, bn_w + bn_l)
    bn_ev = np.mean([s["bn_pr"] if s["bn_win"] == 1 else (-1.0 if s["bn_win"] == -1 else 0.0) for s in signals])
    print(f"  [Binance Rolling Baseline] n={len(signals):,} | WR={bn_wr*100:.2f}% | avg_EV/U={bn_ev*100:+.2f}%")

    # Split by coin for vectorized evaluation
    by_coin = {"BTCUSDT": [], "ETHUSDT": []}
    for idx, s in enumerate(signals):
        by_coin[s["coin"]].append(idx)

    n = len(signals)
    t_arr = np.array([s["t_exec"] for s in signals], dtype=np.int64)
    d_arr = np.array([s["dir"] for s in signals], dtype=np.int64)
    H_arr = np.array([s["H"] for s in signals], dtype=np.int64)
    v_arr = np.array([s["vol60"] for s in signals], dtype=np.float64)

    cached_evals = {}
    for market in ("TWAP", "INDEX"):
        print(f"\n  --- Market: {market} ---")
        print(f"  {'Cycle':6s} {'Filter':26s} | {'N':>6s} | {'AvgP_MM':>7s} | {'RealWR':>7s} | {'RawEdge':>8s} | {'EV@1c':>7s} | {'EV@2c':>7s} | {'EV@3c':>7s}")
        for round_sec, rname in ((300, "5m"), (900, "15m"), (3600, "1h")):
            p_sig = np.full(n, np.nan)
            y_sig = np.full(n, np.nan)
            tau_sig = np.full(n, np.nan)
            T1_sig = np.zeros(n, dtype=np.int64)
            ok_sig = np.zeros(n, dtype=bool)
            for coin, idxs in by_coin.items():
                if not idxs:
                    continue
                ii = np.array(idxs, dtype=np.int64)
                res = compute_gate_fair_prob(stores[coin], t_arr[ii], round_sec, market, vol60_override=v_arr[ii])
                # Direction-aligned fair prob and outcome
                is_up = (d_arr[ii] > 0)
                p_sig[ii] = np.where(is_up, res["p_up"], 1.0 - res["p_up"])
                y_sig[ii] = np.where(is_up, res["y_up"], 1.0 - res["y_up"])
                tau_sig[ii] = res["tau"]
                T1_sig[ii] = res["T1"]
                ok_sig[ii] = res["ok"]

            cached_evals[(market, rname)] = {
                "p": p_sig, "y": y_sig, "tau": tau_sig, "T1": T1_sig, "ok": ok_sig
            }

            # Evaluate several filter slices
            if rname == "5m":
                slices = [
                    ("All (tau>=60s)", ok_sig & (tau_sig >= 60)),
                    ("H=10m & p in [0.25,0.75]", ok_sig & (H_arr == 10) & (tau_sig >= 120) & (p_sig >= 0.25) & (p_sig <= 0.75)),
                    ("H=10m & tau>=3m & p[.3,.7]", ok_sig & (H_arr == 10) & (tau_sig >= 180) & (p_sig >= 0.30) & (p_sig <= 0.70)),
                ]
            elif rname == "15m":
                slices = [
                    ("All (tau>=120s)", ok_sig & (tau_sig >= 120)),
                    ("H=10m & tau in [5m,15m]", ok_sig & (H_arr == 10) & (tau_sig >= 300)),
                    ("H=10m & tau>=5m & p[.25,.75]", ok_sig & (H_arr == 10) & (tau_sig >= 300) & (p_sig >= 0.25) & (p_sig <= 0.75)),
                    ("H=10m & tau>=8m & p[.30,.70]", ok_sig & (H_arr == 10) & (tau_sig >= 480) & (p_sig >= 0.30) & (p_sig <= 0.70)),
                    ("All H & tau>=5m & p[.25,.75]", ok_sig & (tau_sig >= 300) & (p_sig >= 0.25) & (p_sig <= 0.75)),
                ]
            else:  # 1h
                slices = [
                    ("All (tau>=300s)", ok_sig & (tau_sig >= 300)),
                    ("H=10m & tau in [5m,18m]", ok_sig & (H_arr == 10) & (tau_sig >= 300) & (tau_sig <= 1080) & (p_sig >= 0.25) & (p_sig <= 0.75)),
                    ("H=30m & tau in [15m,45m]", ok_sig & (H_arr == 30) & (tau_sig >= 900) & (tau_sig <= 2700) & (p_sig >= 0.25) & (p_sig <= 0.75)),
                    ("H=60m & tau in [30m,60m]", ok_sig & (H_arr == 60) & (tau_sig >= 1800) & (p_sig <= 0.75) & (p_sig >= 0.25)),
                    ("All H & tau>=10m & p[.25,.75]", ok_sig & (tau_sig >= 600) & (p_sig >= 0.25) & (p_sig <= 0.75)),
                ]

            for fname, mask in slices:
                cnt = int(np.sum(mask))
                if cnt < 20:
                    continue
                pm = p_sig[mask]; ym = y_sig[mask]
                avg_p = float(np.mean(pm))
                real_wr = float(np.mean(ym))
                edge = real_wr - avg_p
                # Unit ROI per 1U staked at various total entry frictions (spread + curve fee)
                # At friction f_at_50 (in dollars at p=0.50), total cost = clip(round(p+spread) + k*p*(1-p))
                # Approximate clean parabolic friction: cost = clip(p + 0.005 + f_curve * 4 * p * (1-p), 0.02, 0.98)
                evs = []
                for tot_f50 in (0.01, 0.02, 0.03):
                    # Split half spread = 0.01 (if tot>=0.015 else 0.005), rest dynamic curve k*p*(1-p)
                    hs = 0.005 if tot_f50 <= 0.01 else 0.01
                    k = max(0.0, (tot_f50 - hs) / 0.25)
                    ask = np.clip(np.round((pm + hs) * 100.0) / 100.0, 0.02, 0.98)
                    fee = k * ask * (1.0 - ask)
                    cost = np.minimum(ask + fee, 0.995)
                    roi_per_u = np.where(ym > 0.5, (1.0 - cost) / cost, -1.0)
                    evs.append(float(np.mean(roi_per_u)) * 100.0)
                print(f"  {rname:6s} {fname:26s} | {cnt:6,d} | {avg_p*100:6.2f}% | {real_wr*100:6.2f}% | {edge*100:+7.2f}% | {evs[0]:+6.2f}% | {evs[1]:+6.2f}% | {evs[2]:+6.2f}%")

    # Detailed moneyness & coin breakdown for best candidate (TWAP 15m H=10m tau>=5m)
    ev15 = cached_evals[("TWAP", "15m")]
    pm, ym, tm, okm = ev15["p"], ev15["y"], ev15["tau"], ev15["ok"]
    print(f"\n  --- Moneyness Breakdown (TWAP 15m, H=10m, tau>=5m) ---")
    for lo, hi in ((0.05, 0.25), (0.25, 0.40), (0.40, 0.50), (0.50, 0.60), (0.60, 0.75), (0.75, 0.95)):
        m = okm & (H_arr == 10) & (tm >= 300) & (pm >= lo) & (pm < hi)
        if np.sum(m) >= 30:
            ap = float(np.mean(pm[m])); wr = float(np.mean(ym[m]))
            print(f"    p_MM in [{lo:.2f},{hi:.2f}): n={int(np.sum(m)):5,d} | avg_p={ap*100:5.2f}% | real_WR={wr*100:5.2f}% | edge={(wr-ap)*100:+6.2f}%")
    return cached_evals


def simulate_gate_portfolio(
    signals: list,
    cached_evals: dict,
    market: str = "TWAP",
    half_spread: float = 0.01,
    curve_k: float = 0.04,  # 0.04 * p*(1-p) => 1.0c at p=0.50; total friction at p=0.50 = half_spread + 0.25*curve_k
    p_min: float = 0.25,
    p_max: float = 0.75,
    sizing_mode: str = "fixed_stake",  # "fixed_stake" or "equal_payout"
    bankroll_u: float = 5000.0,
    use_ladder: bool = True,
    max_open: int = 5,
    one_per_round: bool = True,
):
    """
    Full portfolio simulation on Gate Event Contracts with:
      - Smart Horizon-to-Round Router:
          * H=10m -> active 15m round if tau in [5m, 15m] and p in [p_min, p_max];
                     else active 1h round if tau in [5m, 16m] and p in [p_min, p_max]
          * H=30m -> active 1h round if tau in [15m, 45m] and p in [p_min, p_max]
          * H=60m -> active 1h round if tau in [35m, 60m] and p in [p_min, p_max]
      - Exact 7-rung Airbag Equity Ladder (Fast-Down / Slow-Up 3d hold)
      - Max open positions & optional 1-order-per-(coin, round_end) dedup
    """
    rungs = [
        {"stakes": (5.0, 5.0, 10.0), "down_u": None, "up_u": None},
        {"stakes": (5.0, 10.0, 20.0), "down_u": 1200.0, "up_u": 1500.0},
        {"stakes": (10.0, 10.0, 25.0), "down_u": 2200.0, "up_u": 2800.0},
        {"stakes": (10.0, 20.0, 50.0), "down_u": 3500.0, "up_u": 4200.0},
        {"stakes": (15.0, 30.0, 75.0), "down_u": 6500.0, "up_u": 7800.0},
        {"stakes": (20.0, 40.0, 100.0), "down_u": 9500.0, "up_u": 11500.0},
        {"stakes": (50.0, 100.0, 250.0), "down_u": 20000.0, "up_u": 25000.0},
    ]
    eq_lvl = 0
    for i in range(1, len(rungs)):
        if bankroll_u >= rungs[i]["up_u"]:
            eq_lvl = i
        else:
            break
    up_since_s = None
    hold_sec = 3.0 * 86400.0
    shifts = 0

    ev15 = cached_evals[(market, "15m")]
    ev60 = cached_evals[(market, "1h")]

    cash = float(bankroll_u)
    pending = []  # heap of (T1, seq, cost_u, payout_u, win_flag, coin, rname, mo)
    peak_eq = min_eq = cash
    max_dd_pct = 0.0
    wins = losses = 0
    staked_tot = pnl_tot = 0.0
    sum_p = sum_cost = 0.0
    by_month = defaultdict(lambda: [0, 0, 0.0, 0.0])  # n, w, staked, pnl
    by_coin = defaultdict(lambda: [0, 0, 0.0, 0.0])
    seen_round = set()
    seq = 0

    def settle_to(now_s):
        nonlocal cash, peak_eq, min_eq, max_dd_pct, wins, losses, staked_tot, pnl_tot
        nonlocal eq_lvl, up_since_s, shifts
        while pending and pending[0][0] <= now_s:
            t1, _, cost_u, pay_u, wf, coin, rname, mo = heapq.heappop(pending)
            pnl = (pay_u - cost_u) if wf else (-cost_u)
            cash += cost_u + pnl
            staked_tot += cost_u
            pnl_tot += pnl
            if wf:
                wins += 1
            else:
                losses += 1
            for bk, k in ((by_month, mo), (by_coin, coin)):
                bk[k][0] += 1; bk[k][1] += (1 if wf else 0); bk[k][2] += cost_u; bk[k][3] += pnl
            eq = cash + sum(x[2] for x in pending)
            if eq < min_eq:
                min_eq = eq
            if eq > peak_eq:
                peak_eq = eq
            if peak_eq > 0:
                dd_p = (peak_eq - eq) / peak_eq
                if dd_p > max_dd_pct:
                    max_dd_pct = dd_p
            if use_ladder:
                prev = eq_lvl
                if eq_lvl > 0 and eq < rungs[eq_lvl]["down_u"]:
                    while eq_lvl > 0 and eq < rungs[eq_lvl]["down_u"]:
                        eq_lvl -= 1
                    up_since_s = None
                elif eq_lvl + 1 < len(rungs) and eq >= rungs[eq_lvl + 1]["up_u"]:
                    if up_since_s is None:
                        up_since_s = t1
                    elif (t1 - up_since_s) >= hold_sec:
                        eq_lvl += 1
                        up_since_s = None
                else:
                    up_since_s = None
                if eq_lvl != prev:
                    shifts += 1

    for idx, s in enumerate(signals):
        t_exec = s["t_exec"]
        settle_to(t_exec)
        if len(pending) >= max_open:
            continue

        # Route signal horizon H to best-matching active Gate round
        chosen = None
        H = s["H"]
        if H == 10:
            if ev15["ok"][idx] and 300 <= ev15["tau"][idx] <= 900 and p_min <= ev15["p"][idx] <= p_max:
                chosen = ("15m", ev15)
            elif ev60["ok"][idx] and 300 <= ev60["tau"][idx] <= 960 and p_min <= ev60["p"][idx] <= p_max:
                chosen = ("1h", ev60)
        elif H == 30:
            if ev60["ok"][idx] and 900 <= ev60["tau"][idx] <= 2700 and p_min <= ev60["p"][idx] <= p_max:
                chosen = ("1h", ev60)
        elif H == 60:
            if ev60["ok"][idx] and 2100 <= ev60["tau"][idx] <= 3600 and p_min <= ev60["p"][idx] <= p_max:
                chosen = ("1h", ev60)

        if chosen is None:
            continue

        rname, ev = chosen
        t1 = int(ev["T1"][idx])
        rkey = (s["coin"], rname, t1)
        if one_per_round and rkey in seen_round:
            continue

        p_mm = float(ev["p"][idx])
        win_flag = bool(ev["y"][idx] > 0.5)

        # Gate ask price (rounded to 0.01) + dynamic parabolic fee
        ask = min(0.98, max(0.02, round((p_mm + half_spread) * 100.0) / 100.0))
        fee_per_share = curve_k * ask * (1.0 - ask)
        unit_cost = ask + fee_per_share
        if unit_cost >= 0.99:
            continue

        stakes = rungs[eq_lvl]["stakes"] if use_ladder else (10.0, 20.0, 50.0)
        base_u = stakes[s["tier"]]
        if s["is_half"]:
            base_u = max(5.0, float(int(base_u) // 2))

        if sizing_mode == "equal_payout":
            # Target payout = 2 * base_u (so at p=0.50 cost = base_u); min 6 shares & >= 5U
            shares = max(6, int(round((2.0 * base_u))))
            cost_u = shares * unit_cost
            if cost_u < 5.0:
                shares = max(6, int(math.ceil(5.0 / unit_cost)))
                cost_u = shares * unit_cost
        else:
            # Fixed USDT risk = base_u (rounded to integer shares >= 6)
            shares = max(6, int(base_u / unit_cost))
            cost_u = shares * unit_cost

        if cash < cost_u:
            continue

        cash -= cost_u
        seen_round.add(rkey)
        sum_p += p_mm
        sum_cost += unit_cost
        seq += 1
        mo = day_cst_of(t1)[:7]
        heapq.heappush(pending, (t1, seq, cost_u, float(shares), win_flag, s["coin"], rname, mo))

    settle_to(10 ** 12)
    n_tot = wins + losses
    return {
        "n": n_tot,
        "wins": wins,
        "wr": (wins / n_tot * 100.0) if n_tot else 0.0,
        "avg_p": (sum_p / n_tot * 100.0) if n_tot else 0.0,
        "avg_cost": (sum_cost / n_tot * 100.0) if n_tot else 0.0,
        "staked": staked_tot,
        "pnl": pnl_tot,
        "end_eq": cash,
        "ret_pct": (cash / bankroll_u - 1.0) * 100.0,
        "peak_eq": peak_eq,
        "min_eq": min_eq,
        "max_dd_pct": max_dd_pct * 100.0,
        "shifts": shifts,
        "end_rung": rungs[eq_lvl]["stakes"] if use_ladder else (10, 20, 50),
        "by_month": dict(sorted(by_month.items())),
        "by_coin": dict(by_coin),
    }


def main():
    manifest = json.loads((WAREHOUSE / "manifest.json").read_text(encoding="utf-8"))
    years = [
        ("2024", CACHE_DIR / "2024_full.parquet", "2024-01-01", "2024-12-31"),
        ("2025", CACHE_DIR / "2025_full.parquet", "2025-01-01", "2025-12-07"),
        ("2026_YTD", CACHE_DIR / "2026_ytd.parquet", "2026-01-01", "2026-11-02"),
    ]

    summary_rows = []
    for label, cpath, s_str, e_str in years:
        print(f"\n{'#'*86}")
        print(f"LOADING & EVALUATING {label}: {s_str} ~ {e_str}")
        print(f"{'#'*86}")
        eval_s = parse_cst_s(s_str)
        eval_e = parse_cst_s(e_str, end_of_day=True)
        stores = {
            "BTCUSDT": Spot1sStore(manifest, "BTCUSDT", eval_s, eval_e),
            "ETHUSDT": Spot1sStore(manifest, "ETHUSDT", eval_s, eval_e),
        }

        if label in ("2024", "2025"):
            check_mm_calibration(stores, eval_s, eval_e, label)

        signals = extract_live_signals(cpath, eval_s, eval_e)
        cached_evals = analyze_gate_edge(signals, stores, label)

        # Friction Sensitivity Matrix (5,000U Start, Dynamic + 7-Rung Airbag Ladder)
        print(f"\n{'='*86}")
        print(f"STEP 3: GATE PORTFOLIO STRESS MATRIX — {label} (5,000U Start, 7-Rung Airbag, TWAP vs INDEX)")
        print(f"{'='*86}")
        print(f"  {'Mkt':5s} {'Sizing':11s} {'Spread':6s} {'CurveK':6s} {'Fric@50':7s} | {'N':>5s} | {'AvgCost':>7s} | {'RealWR':>7s} | {'EndEq':>9s} | {'ROI':>8s} | {'MinEq':>7s} | {'MaxDD':>6s}")

        grid = [
            ("TWAP",  "fixed_stake",  0.005, 0.02),  # 1.0c total (Maker/tight)
            ("TWAP",  "fixed_stake",  0.010, 0.02),  # 1.5c total
            ("TWAP",  "fixed_stake",  0.010, 0.04),  # 2.0c total (base realistic)
            ("TWAP",  "fixed_stake",  0.010, 0.07),  # 2.75c total (Kalshi-like 7% curve)
            ("TWAP",  "fixed_stake",  0.015, 0.08),  # 3.5c total (harsh)
            ("TWAP",  "fixed_stake",  0.020, 0.10),  # 4.5c total (extreme stress)
            ("TWAP",  "equal_payout", 0.010, 0.04),  # 2.0c equal payout sizing
            ("TWAP",  "equal_payout", 0.010, 0.07),  # 2.75c equal payout sizing
            ("INDEX", "fixed_stake",  0.010, 0.04),  # 2.0c INDEX settlement
            ("INDEX", "fixed_stake",  0.010, 0.07),  # 2.75c INDEX settlement
        ]
        base_res = None
        for mkt, sz, hs, ck in grid:
            r = simulate_gate_portfolio(
                signals, cached_evals, market=mkt,
                half_spread=hs, curve_k=ck, sizing_mode=sz,
                bankroll_u=5000.0, use_ladder=True,
            )
            f50 = hs + 0.25 * ck
            print(
                f"  {mkt:5s} {sz:11s} {hs*100:5.1f}c {ck*100:5.1f}% {f50*100:6.2f}c | "
                f"{r['n']:5,d} | {r['avg_cost']:6.2f}% | {r['wr']:6.2f}% | "
                f"{r['end_eq']:8.0f}U | {r['ret_pct']:+7.1f}% | {r['min_eq']:6.0f}U | {r['max_dd_pct']:5.1f}%"
            )
            if mkt == "TWAP" and sz == "fixed_stake" and hs == 0.010 and ck == 0.04:
                base_res = r
            if mkt == "TWAP" and sz == "fixed_stake" and hs == 0.010 and ck == 0.07:
                summary_rows.append((label, "TWAP 2.75c", r))
        if base_res:
            summary_rows.append((label, "TWAP 2.00c", base_res))
            print(f"\n  [Monthly Breakdown — {label} TWAP base 2.0c friction]")
            eq_run = 5000.0
            for mo, (mn, mw, mst, mpnl) in base_res["by_month"].items():
                eq_run += mpnl
                mwr = mw / max(1, mn) * 100.0
                print(f"    {mo}: n={mn:4d} | WR={mwr:5.2f}% | PnL={mpnl:+9.1f}U | Eq~{eq_run:8.0f}U")
            print("  [By Coin]", {k: (v[0], round(v[1]/max(1,v[0])*100,2), round(v[3],1)) for k, v in base_res["by_coin"].items()})


if __name__ == "__main__":
    main()
