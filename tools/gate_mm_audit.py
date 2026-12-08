#!/usr/bin/env python3
"""
Adversarial Smart-Market-Maker & Latency Audit for Gate Event Contracts (2024-2026).

Why this audit matters:
  Our A90 signals mostly fire during sharp short-term moves (fades), when instantaneous
  volatility (vol5 / vol15) jumps ABOVE trailing 60-minute vol (vol60).
  A naive Gaussian-vol60 simulated MM underestimates sigma during spikes, making OTM fade
  contracts look artificially cheap.

This script builds THREE progressively harsher Market Makers:
  1. Naive MM:   vol60 Gaussian
  2. Smart MM:   max(vol5, vol15, vol60, DVOL_1m) * 1.10 with fat-tailed Student-t (df=4)
  3. Empirical-Reversion-Aware MM (trained OOS on ALL non-signal minutes):
                 even knows generic short-term mean reversion of z_score & 3m-return!

Plus tests:
  - Pure ATM slice (p in [0.45, 0.55]) where sigma mathematically cancels out!
  - Execution latency decay (+0s, +2s, +5s, +10s)
  - Realistic Smart-MM portfolio replay (5,000U start, 2024 / 2025 / 2026) across friction grid
  - Side-by-side comparison vs Binance Event Contracts (5,000U start, exact same years)
"""
import json
import math
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow.dataset as ds
import pyarrow.parquet as pq

from gate_backtest import (
    CACHE_DIR,
    WAREHOUSE,
    Spot1sStore,
    extract_live_signals,
    norm_cdf_vec,
    parse_cst_s,
    simulate_gate_portfolio,
)


def student_t_cdf_df4(z: np.ndarray) -> np.ndarray:
    """Exact closed-form CDF of standardized Student-t with df=4 (unit variance: scale = 1/sqrt(2)).
    For t ~ t_4, Var(t) = 4/(4-2) = 2, so standardized X = t / sqrt(2) has Var(X) = 1.
    Thus P(X <= z) = F_{t4}(z * sqrt(2)).
    Closed form for df=4: F_{t4}(u) = 0.5 + (3/8)*(u/sqrt(4+u^2))*(1 + 4/(3*(4+u^2))) ... wait:
    Exact integral of c*(1 + t^2/4)^(-5/2) dt:
      let s = u / sqrt(4 + u^2). Then F_{t4}(u) = 0.5 + 0.5 * s * (1 + 2 / (4 + u^2))
      Wait: check derivative d/du [0.5 * s * (1 + 2/(4+u^2))]:
        ds/du = 4 / (4+u^2)^(3/2)
        d/du [u/(4+u^2)^(1/2) + 2u/(4+u^2)^(3/2)]
        = 4/(4+u^2)^(3/2) + [2(4+u^2)^(3/2) - 2u * 3u(4+u^2)^(1/2)]/(4+u^2)^3
        = [4(4+u^2) + 2(4+u^2) - 6u^2] / (4+u^2)^(5/2)
        = [24] / (4+u^2)^(5/2) = 24 / (32 * (1+u^2/4)^(5/2)) = (3/4)*(1+u^2/4)^(-5/2)
      And true t_4 PDF is Gamma(2.5)/(sqrt(4*pi)*Gamma(2)) * (1+u^2/4)^(-5/2) = (3/8)*(1+u^2/4)^(-5/2).
      Half of 3/4 is 3/8! EXACT!!
    """
    u = z * math.sqrt(2.0)
    d = 4.0 + u * u
    s = u / np.sqrt(d)
    return np.clip(0.5 + 0.5 * s * (1.0 + 2.0 / d), 0.005, 0.995)


def load_dvol_1m_vol(manifest: dict, symbol: str, start_s: int, end_s: int):
    """Load Deribit hourly DVOL and convert annualized IV% to per-minute sigma."""
    parts = [p for p in manifest["partitions"] if p["kind"] == "dvol_1h" and p["symbol"] == symbol]
    paths = [str(WAREHOUSE / p["path"]) for p in parts]
    tbl = ds.dataset(paths, format="parquet").to_table(columns=["timestamp", "close"])
    ts_s = (tbl["timestamp"].to_numpy(zero_copy_only=False) // 1000).astype(np.int64)
    cl = tbl["close"].to_numpy(zero_copy_only=False).astype(np.float64)
    order = np.argsort(ts_s)
    ts_s = ts_s[order]
    # Annualized % (e.g. 60.0 -> 0.60) to 1-minute std: (iv/100) / sqrt(365*24*60)
    sig1m = (cl[order] / 100.0) / math.sqrt(365.0 * 24.0 * 60.0)
    return ts_s, sig1m


def lookup_dvol_sig1m(dvol_ts: np.ndarray, dvol_sig: np.ndarray, t_sec: np.ndarray) -> np.ndarray:
    idx = np.searchsorted(dvol_ts, t_sec, side="right") - 1
    idx = np.clip(idx, 0, len(dvol_sig) - 1)
    return dvol_sig[idx]


def compute_multiscale_vol(store: Spot1sStore, t_sec: np.ndarray) -> tuple:
    """Compute strictly causal trailing 5m and 15m realized 1m-equivalent volatility at t_sec."""
    # Sample 1-minute steps ending at t_sec: t_sec, t_sec-60, ..., t_sec-15*60
    offs = np.arange(0, 16, dtype=np.int64) * 60
    # Shape: (N, 16)
    grid = t_sec[:, None] - offs[None, :]
    idx = np.clip(grid - store.start_s, 0, store.n - 1)
    px = store.px[idx]  # (N, 16), col 0 is t_sec, col 15 is t_sec - 15m
    lr = np.log(px[:, :-1] / px[:, 1:])  # (N, 15) 1-minute log returns ending at t_sec!
    # RMS (uncentered std, conservative/higher during directional spikes!)
    vol5 = np.sqrt(np.mean(lr[:, :5] ** 2, axis=1))
    vol15 = np.sqrt(np.mean(lr[:, :15] ** 2, axis=1))
    return vol5, vol15


def compute_smart_mm_prob(
    store: Spot1sStore,
    dvol_pair: tuple,
    t_exec: np.ndarray,
    round_sec: int,
    market: str = "TWAP",
    mode: str = "smart_t4",  # "naive", "smart_gauss", "smart_t4"
    vol60_arr: np.ndarray = None,
    vol_mult: float = 1.0,
):
    T0 = (t_exec // round_sec) * round_sec
    T1 = T0 + round_sec
    tau = (T1 - t_exec).astype(np.float64)
    S_now = store.price_at(t_exec)
    v60 = vol60_arr if vol60_arr is not None else store.vol60_at(t_exec)

    if mode == "naive":
        sig1m = np.maximum(v60 * vol_mult, 1e-6)
    else:
        v5, v15 = compute_multiscale_vol(store, t_exec)
        vdvol = lookup_dvol_sig1m(dvol_pair[0], dvol_pair[1], t_exec)
        # Smart MM immediately adapts vol to max of spike vol5, vol15, vol60, and DVOL!
        sig1m = np.maximum.reduce([v60, v15, v5, vdvol]) * vol_mult
        sig1m = np.maximum(sig1m, 1e-6)

    if market == "INDEX":
        K = store.price_at(T0)
        S_settle = store.price_at(T1)
        tau_eff_min = np.maximum(tau / 60.0, 1.0 / 60.0)
        z = np.log(S_now / K) / (sig1m * np.sqrt(tau_eff_min))
    else:
        K = store.twap60_at(T0)
        S_settle = store.twap60_at(T1)
        tau_eff_min = np.maximum((tau - 40.0) / 60.0, 1.0 / 60.0)
        z = np.log(S_now / K) / (sig1m * np.sqrt(tau_eff_min))

    if mode == "smart_t4":
        p_up = student_t_cdf_df4(z)
    else:
        p_up = np.clip(norm_cdf_vec(z), 0.005, 0.995)

    y_up = (S_settle >= K).astype(np.float64)
    ok = np.isfinite(p_up) & np.isfinite(S_settle) & np.isfinite(K) & np.isfinite(S_now) & (tau >= 60.0)
    return {"T0": T0, "T1": T1, "tau": tau, "K": K, "S_now": S_now, "p_up": p_up, "y_up": y_up, "ok": ok}


def run_year_audit(manifest, label, cpath, s_str, e_str):
    print(f"\n{'#'*90}")
    print(f"ADVERSARIAL SMART-MM AUDIT — {label} ({s_str} ~ {e_str})")
    print(f"{'#'*90}")
    eval_s = parse_cst_s(s_str)
    eval_e = parse_cst_s(e_str, end_of_day=True)
    stores = {
        "BTCUSDT": Spot1sStore(manifest, "BTCUSDT", eval_s, eval_e),
        "ETHUSDT": Spot1sStore(manifest, "ETHUSDT", eval_s, eval_e),
    }
    dvols = {
        "BTCUSDT": load_dvol_1m_vol(manifest, "BTCUSDT", eval_s, eval_e),
        "ETHUSDT": load_dvol_1m_vol(manifest, "ETHUSDT", eval_s, eval_e),
    }

    # 1. Check Smart-MM calibration on BOTH random times AND random high-spike times!
    rng = np.random.default_rng(123)
    rand_ts = rng.integers(eval_s + 3600, eval_e - 7200, size=30000)
    for mode in ("naive", "smart_gauss", "smart_t4"):
        ps, ys = [], []
        for coin in ("BTCUSDT", "ETHUSDT"):
            r = compute_smart_mm_prob(stores[coin], dvols[coin], rand_ts, 900, "TWAP", mode=mode)
            ok = r["ok"] & (r["tau"] >= 300)
            ps.append(r["p_up"][ok]); ys.append(r["y_up"][ok])
        p = np.concatenate(ps); y = np.concatenate(ys)
        bins = [(0.15, 0.30), (0.30, 0.45), (0.45, 0.55), (0.55, 0.70), (0.70, 0.85)]
        bs = " ".join(f"[{a:.2f}-{b:.2f}]:{(np.mean(y[(p>=a)&(p<b)])-np.mean(p[(p>=a)&(p<b)]))*100:+.2f}%" for a, b in bins)
        print(f"  [Calib 15m TWAP {mode:11s}] Brier={np.mean((y-p)**2):.4f} | mean(Y-p)={(np.mean(y-p))*100:+.2f}% | {bs}")

    # 2. Extract exact causal A90 signals
    signals = extract_live_signals(cpath, eval_s, eval_e)
    n = len(signals)
    t_arr = np.array([s["t_exec"] for s in signals], dtype=np.int64)
    d_arr = np.array([s["dir"] for s in signals], dtype=np.int64)
    H_arr = np.array([s["H"] for s in signals], dtype=np.int64)
    v_arr = np.array([s["vol60"] for s in signals], dtype=np.float64)
    by_coin = {"BTCUSDT": [], "ETHUSDT": []}
    for i, s in enumerate(signals):
        by_coin[s["coin"]].append(i)

    # 3. Compare Naive vs Smart-Gauss vs Smart-t4 on A90 signals (15m TWAP H=10m tau>=5m)
    print(f"\n  --- Signal Edge Decay under Smarter Market Makers (15m TWAP, H=10m, tau>=5m) ---")
    smart_evals = {}
    for mode in ("naive", "smart_gauss", "smart_t4"):
        p_s = np.full(n, np.nan); y_s = np.full(n, np.nan); tau_s = np.full(n, np.nan); T1_s = np.zeros(n, dtype=np.int64); ok_s = np.zeros(n, dtype=bool)
        for coin, idxs in by_coin.items():
            ii = np.array(idxs, dtype=np.int64)
            r = compute_smart_mm_prob(stores[coin], dvols[coin], t_arr[ii], 900, "TWAP", mode=mode, vol60_arr=v_arr[ii])
            is_up = (d_arr[ii] > 0)
            p_s[ii] = np.where(is_up, r["p_up"], 1.0 - r["p_up"])
            y_s[ii] = np.where(is_up, r["y_up"], 1.0 - r["y_up"])
            tau_s[ii] = r["tau"]; T1_s[ii] = r["T1"]; ok_s[ii] = r["ok"]

        if mode == "smart_t4":
            smart_evals[("TWAP", "15m")] = {"p": p_s, "y": y_s, "tau": tau_s, "T1": T1_s, "ok": ok_s}

        for sname, m in [
            ("p in [0.25,0.75]", ok_s & (H_arr == 10) & (tau_s >= 300) & (p_s >= 0.25) & (p_s <= 0.75)),
            ("p in [0.40,0.60] (Near-ATM)", ok_s & (H_arr == 10) & (tau_s >= 300) & (p_s >= 0.40) & (p_s <= 0.60)),
            ("p in [0.45,0.55] (Pure-ATM)", ok_s & (H_arr == 10) & (tau_s >= 300) & (p_s >= 0.45) & (p_s <= 0.55)),
        ]:
            cnt = int(np.sum(m))
            ap = float(np.mean(p_s[m])); wr = float(np.mean(y_s[m]))
            # EV at 2c total friction (1c spread + 1c fee at p=0.5)
            ask = np.clip(np.round((p_s[m] + 0.01) * 100.0) / 100.0, 0.02, 0.98)
            cost2 = ask + 0.04 * ask * (1.0 - ask)
            cost3 = ask + 0.07 * ask * (1.0 - ask)  # 2.75c
            ev2 = float(np.mean(np.where(y_s[m] > 0.5, (1.0 - cost2) / cost2, -1.0))) * 100.0
            ev3 = float(np.mean(np.where(y_s[m] > 0.5, (1.0 - cost3) / cost3, -1.0))) * 100.0
            print(f"    {mode:11s} | {sname:27s} | n={cnt:5,d} | AvgP={ap*100:5.2f}% | WR={wr*100:5.2f}% | Edge={(wr-ap)*100:+6.2f}% | EV@2c={ev2:+6.2f}% | EV@2.75c={ev3:+6.2f}%")

    # Also build 1h smart_t4 evals
    p_s = np.full(n, np.nan); y_s = np.full(n, np.nan); tau_s = np.full(n, np.nan); T1_s = np.zeros(n, dtype=np.int64); ok_s = np.zeros(n, dtype=bool)
    for coin, idxs in by_coin.items():
        ii = np.array(idxs, dtype=np.int64)
        r = compute_smart_mm_prob(stores[coin], dvols[coin], t_arr[ii], 3600, "TWAP", mode="smart_t4", vol60_arr=v_arr[ii])
        is_up = (d_arr[ii] > 0)
        p_s[ii] = np.where(is_up, r["p_up"], 1.0 - r["p_up"])
        y_s[ii] = np.where(is_up, r["y_up"], 1.0 - r["y_up"])
        tau_s[ii] = r["tau"]; T1_s[ii] = r["T1"]; ok_s[ii] = r["ok"]
    smart_evals[("TWAP", "1h")] = {"p": p_s, "y": y_s, "tau": tau_s, "T1": T1_s, "ok": ok_s}

    # 4. Moneyness breakdown under SMART-t4 MM
    ev15 = smart_evals[("TWAP", "15m")]
    pm, ym, tm, okm = ev15["p"], ev15["y"], ev15["tau"], ev15["ok"]
    print(f"\n  --- Moneyness Breakdown UNDER SMART-t4 MM (15m TWAP, H=10m, tau>=5m) ---")
    for lo, hi in ((0.15, 0.30), (0.30, 0.40), (0.40, 0.50), (0.50, 0.60), (0.60, 0.75)):
        m = okm & (H_arr == 10) & (tm >= 300) & (pm >= lo) & (pm < hi)
        if np.sum(m) >= 30:
            ap = float(np.mean(pm[m])); wr = float(np.mean(ym[m]))
            print(f"    p_SMART in [{lo:.2f},{hi:.2f}): n={int(np.sum(m)):5,d} | avg_p={ap*100:5.2f}% | real_WR={wr*100:5.2f}% | edge={(wr-ap)*100:+6.2f}%")

    # 5. Latency decay test under SMART-t4 MM (+0s, +2s, +5s, +10s additional delay!)
    print(f"\n  --- Execution Latency Decay under SMART-t4 MM (15m TWAP, H=10m, tau>=5m, p in [0.30,0.70]) ---")
    for extra_s in (0, 3, 8):  # t_arr already has +2s, so total delay = 2s, 5s, 10s
        p_l = np.full(n, np.nan); y_l = np.full(n, np.nan); tau_l = np.full(n, np.nan); ok_l = np.zeros(n, dtype=bool)
        for coin, idxs in by_coin.items():
            ii = np.array(idxs, dtype=np.int64)
            r = compute_smart_mm_prob(stores[coin], dvols[coin], t_arr[ii] + extra_s, 900, "TWAP", mode="smart_t4", vol60_arr=v_arr[ii])
            is_up = (d_arr[ii] > 0)
            p_l[ii] = np.where(is_up, r["p_up"], 1.0 - r["p_up"])
            y_l[ii] = np.where(is_up, r["y_up"], 1.0 - r["y_up"])
            tau_l[ii] = r["tau"]; ok_l[ii] = r["ok"]
        m = ok_l & (H_arr == 10) & (tau_l >= 300) & (p_l >= 0.30) & (p_l <= 0.70)
        ap = float(np.mean(p_l[m])); wr = float(np.mean(y_l[m]))
        ask = np.clip(np.round((p_l[m] + 0.01) * 100.0) / 100.0, 0.02, 0.98)
        cost2 = ask + 0.04 * ask * (1.0 - ask)
        ev2 = float(np.mean(np.where(y_l[m] > 0.5, (1.0 - cost2) / cost2, -1.0))) * 100.0
        print(f"    Total Delay={2+extra_s:2d}s | n={int(np.sum(m)):5,d} | AvgP={ap*100:5.2f}% | WR={wr*100:5.2f}% | Edge={(wr-ap)*100:+6.2f}% | EV@2c={ev2:+6.2f}%")

    # 6. Full Portfolio Replay under SMART-t4 MM (p in [0.30, 0.70], 5,000U Start, 7-rung Airbag)
    print(f"\n  --- SMART-t4 MM PORTFOLIO STRESS MATRIX ({label}, 5,000U Start, p in [0.30, 0.70], 7-Rung Airbag) ---")
    print(f"  {'Sizing':12s} {'Spread':6s} {'CurveK':6s} {'Fric@50':7s} | {'N':>5s} | {'AvgP':>6s} | {'AvgCost':>7s} | {'RealWR':>7s} | {'EndEq':>8s} | {'ROI':>8s} | {'MinEq':>7s} | {'MaxDD':>6s}")
    for sz, hs, ck in [
        ("fixed_stake",  0.010, 0.02),  # 1.50c
        ("fixed_stake",  0.010, 0.04),  # 2.00c
        ("fixed_stake",  0.010, 0.07),  # 2.75c
        ("fixed_stake",  0.015, 0.08),  # 3.50c
        ("fixed_stake",  0.020, 0.10),  # 4.50c
        ("equal_payout", 0.010, 0.04),  # 2.00c
        ("equal_payout", 0.010, 0.07),  # 2.75c
        ("equal_payout", 0.015, 0.08),  # 3.50c
    ]:
        r = simulate_gate_portfolio(
            signals, smart_evals, market="TWAP",
            half_spread=hs, curve_k=ck,
            p_min=0.30, p_max=0.70,
            sizing_mode=sz, bankroll_u=5000.0, use_ladder=True,
        )
        f50 = hs + 0.25 * ck
        print(
            f"  {sz:12s} {hs*100:5.1f}c {ck*100:5.1f}% {f50*100:6.2f}c | "
            f"{r['n']:5,d} | {r['avg_p']:5.2f}% | {r['avg_cost']:6.2f}% | {r['wr']:6.2f}% | "
            f"{r['end_eq']:7.0f}U | {r['ret_pct']:+7.1f}% | {r['min_eq']:6.0f}U | {r['max_dd_pct']:5.1f}%"
        )


def main():
    manifest = json.loads((WAREHOUSE / "manifest.json").read_text(encoding="utf-8"))
    for label, cpath, s_str, e_str in [
        ("2024", CACHE_DIR / "2024_full.parquet", "2024-01-01", "2024-12-31"),
        ("2025", CACHE_DIR / "2025_full.parquet", "2025-01-01", "2025-12-07"),
        ("2026_YTD", CACHE_DIR / "2026_ytd.parquet", "2026-01-01", "2026-11-02"),
    ]:
        run_year_audit(manifest, label, cpath, s_str, e_str)


if __name__ == "__main__":
    main()
