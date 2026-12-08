#!/usr/bin/env python3
"""
Fast 5-second Out-of-Sample Adaptation Scan on 6+ Months of 100% REAL Polymarket/Gate CLOB Data.
Strict time split:
  - Explore (Train): 2026-06-01 ~ 2026-09-30 (4 months)
  - Blind   (Test) : 2026-10-01 ~ 2026-12-08 (2+ months)

Tests 4 genuine mechanism-driven adaptations:
  1. Anti-Markup Gate: Only take A90 signal when real CLOB is NOT over-marked-up (p_real - p_smart <= thr)
  2. Remaining-time (tau) & Entry-Price (p_real) structure
  3. Signal type split: fast_intrabar vs close_bar, BTC vs ETH, fade vs trend/breakout families
  4. Mid-round Early Take-Profit (CLOB lets you sell before expiry!)
  5. Pure CLOB Mispricing Scan across ALL 70,000 real 1-minute CLOB ticks (p_smart - p_real >= X%)
"""
import json
import math
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

TOOLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS_DIR))

from gate_backtest import CACHE_DIR, WAREHOUSE, Spot1sStore, day_cst_of, extract_live_signals, parse_cst_s
from gate_mm_audit import compute_smart_mm_prob, load_dvol_1m_vol

SPLIT_S = parse_cst_s("2026-10-01")  # Jun-Sep = Explore, Oct-Dec = Blind OOS


def eval_slice(rows, label, pk="p_est2s"):
    """Evaluate a subset cleanly on Explore (Jun-Sep) AND Blind OOS (Oct-Dec)."""
    tr = [r for r in rows if r["t_exec"] < SPLIT_S]
    te = [r for r in rows if r["t_exec"] >= SPLIT_S]

    def metrics(sub):
        if len(sub) < 15:
            return f"n={len(sub):3d} (too small)"
        p = np.array([r[pk] for r in sub])
        y = np.array([r["y_real"] for r in sub])
        raw = float(np.mean(y - p)) * 100
        # Gate 1.0c + 7% curve
        a_g1 = np.clip(np.round((p + 0.010) * 100) / 100, 0.02, 0.98)
        c_g1 = a_g1 + 0.07 * a_g1 * (1 - a_g1)
        roi_g1 = float(np.sum(y - c_g1) / np.sum(c_g1)) * 100
        # Poly Taker 0.5c + 5% curve
        a_pt = np.clip(np.round((p + 0.005) * 100) / 100, 0.02, 0.98)
        c_pt = a_pt + 0.05 * a_pt * (1 - a_pt)
        roi_pt = float(np.sum(y - c_pt) / np.sum(c_pt)) * 100
        # Poly Maker 0%
        roi_pm = float(np.sum(y - p) / np.sum(p)) * 100
        return f"n={len(sub):4d} Raw={raw:+5.2f}% | Gate1c={roi_g1:+6.2f}% | PolyTk={roi_pt:+6.2f}% | PolyMk={roi_pm:+6.2f}%"

    print(f"  {label:34s} || EXP(6-9月): {metrics(tr)} || OOS(10-12月): {metrics(te)}")


def main():
    t0_all = time.time()
    cache = json.loads((CACHE_DIR / "poly_gate_real_15m_6m.json").read_text(encoding="utf-8"))
    eval_s = parse_cst_s("2026-06-01")
    eval_e = parse_cst_s("2026-12-07", end_of_day=True)

    sigs = extract_live_signals(CACHE_DIR / "2026_full_to_1207.parquet", eval_s, eval_e)
    h10 = []
    for s in sigs:
        if s["H"] != 10:
            continue
        t0 = (s["t_exec"] // 900) * 900
        tau = (t0 + 900) - s["t_exec"]
        if 300 <= tau <= 900:
            cp = "btc" if s["coin"] == "BTCUSDT" else "eth"
            slug = f"{cp}-updown-15m-{t0}"
            rec = cache.get(slug)
            if not rec or rec["win_up"] not in (0, 1) or not rec["history"]:
                continue
            post = next(((t, p) for t, p in rec["history"] if s["t_exec"] <= t <= s["t_exec"] + 65), None)
            if post is None:
                continue
            d = dict(s)
            d["t0"] = t0; d["tau"] = tau; d["slug"] = slug
            d["t_fill"] = post[0]; d["p_up_real"] = post[1]
            d["rec"] = rec
            h10.append(d)

    manifest = json.loads((WAREHOUSE / "manifest.json").read_text(encoding="utf-8"))
    stores = {c: Spot1sStore(manifest, c, eval_s, eval_e) for c in ("BTCUSDT", "ETHUSDT")}
    dvols = {c: load_dvol_1m_vol(manifest, c, eval_s, eval_e) for c in ("BTCUSDT", "ETHUSDT")}

    n = len(h10)
    p_sm_exec = np.full(n, np.nan)
    p_sm_fill = np.full(n, np.nan)
    p_nv_exec = np.full(n, np.nan)
    for coin in ("BTCUSDT", "ETHUSDT"):
        ii = np.array([i for i, s in enumerate(h10) if s["coin"] == coin], dtype=np.int64)
        te = np.array([h10[i]["t_exec"] for i in ii], dtype=np.int64)
        tf = np.array([h10[i]["t_fill"] for i in ii], dtype=np.int64)
        dr = np.array([h10[i]["dir"] for i in ii], dtype=np.int64)
        v6 = np.array([h10[i]["vol60"] for i in ii], dtype=np.float64)
        re = compute_smart_mm_prob(stores[coin], dvols[coin], te, 900, "TWAP", mode="smart_t4", vol60_arr=v6)
        rf = compute_smart_mm_prob(stores[coin], dvols[coin], tf, 900, "TWAP", mode="smart_t4", vol60_arr=v6)
        rn = compute_smart_mm_prob(stores[coin], dvols[coin], te, 900, "TWAP", mode="naive", vol60_arr=v6)
        p_sm_exec[ii] = np.where(dr > 0, re["p_up"], 1 - re["p_up"])
        p_sm_fill[ii] = np.where(dr > 0, rf["p_up"], 1 - rf["p_up"])
        p_nv_exec[ii] = np.where(dr > 0, rn["p_up"], 1 - rn["p_up"])

    rows = []
    seen = set()
    for i, s in enumerate(h10):
        is_up = s["dir"] > 0
        p_real = s["p_up_real"] if is_up else (1.0 - s["p_up_real"])
        y_real = 1.0 if ((s["rec"]["win_up"] == 1) == is_up) else 0.0
        lag_delta = p_sm_fill[i] - p_sm_exec[i]
        p_est2s = float(np.clip(p_real - lag_delta, 0.02, 0.98))
        markup = p_real - p_sm_fill[i]  # Pure MM markup over Smart-t4 at exact same second!
        markup_nv = p_est2s - p_nv_exec[i]  # Markup over naive vol60 Gaussian
        if s["slug"] in seen:
            continue
        seen.add(s["slug"])
        rows.append({
            **s,
            "p_real": p_real,
            "p_est2s": p_est2s,
            "y_real": y_real,
            "p_sm_exec": float(p_sm_exec[i]),
            "p_nv_exec": float(p_nv_exec[i]),
            "markup": float(markup),
            "markup_nv": float(markup_nv),
            "lag_s": s["t_fill"] - s["t_exec"],
        })

    base = [r for r in rows if 0.35 <= r["p_est2s"] <= 0.60]
    print(f"Loaded {len(rows):,} deduped real CLOB rounds ({len(base):,} in [0.35, 0.60]) in {time.time()-t0_all:.1f}s\n")

    print("=" * 125)
    print("ADAPTATION 1: ANTI-MARKUP GATE (Refuse to buy when MM already marked up price above fair value!)")
    print("=" * 125)
    eval_slice(base, "Baseline: All P in [0.35,0.60]")
    for thr in (-0.04, -0.02, 0.00, +0.02, +0.04):
        eval_slice([r for r in base if r["markup"] <= thr], f"Smart-t4 markup <= {thr*100:+.0f}c")
    eval_slice([r for r in base if r["markup"] > 0.02], "Smart-t4 markup > +2c (overpriced)")
    print("  --- Also check on RAW unadjusted p_real (zero lag correction!) ---")
    base_raw = [r for r in rows if 0.35 <= r["p_real"] <= 0.60]
    eval_slice(base_raw, "RAW Baseline [0.35,0.60]", pk="p_real")
    for thr in (-0.02, 0.00, +0.02):
        eval_slice([r for r in base_raw if r["markup"] <= thr], f"RAW markup <= {thr*100:+.0f}c", pk="p_real")

    print("\n" + "=" * 125)
    print("ADAPTATION 2: REMAINING TIME (tau) & EXECUTION PATH & TIER & COIN")
    print("=" * 125)
    eval_slice([r for r in base if 300 <= r["tau"] < 540], "tau in [5m, 9m) (late)")
    eval_slice([r for r in base if 540 <= r["tau"] < 720], "tau in [9m, 12m) (mid)")
    eval_slice([r for r in base if 720 <= r["tau"] <= 900], "tau in [12m, 15m] (early start!)")
    eval_slice([r for r in base if r["is_fp"]], "fast_intrabar ONLY")
    eval_slice([r for r in base if not r["is_fp"]], "close_bar ONLY")
    eval_slice([r for r in base if r["tier"] == 2], "Tier 2 (top cells) ONLY")
    eval_slice([r for r in base if r["tier"] >= 1], "Tier 1+2 ONLY")
    eval_slice([r for r in base if r["coin"] == "BTCUSDT"], "BTCUSDT ONLY")
    eval_slice([r for r in base if r["coin"] == "ETHUSDT"], "ETHUSDT ONLY")

    print("\n" + "=" * 125)
    print("ADAPTATION 3: SIGNAL FAMILY BREAKDOWN (Which A90 cell families beat real CLOB?)")
    print("=" * 125)
    def fam_of(cid: str) -> str:
        c = cid.upper()
        if c.startswith("TF_"): return "TF_pulse_1s"
        if "FBK" in c: return "FBK_breakout_retest"
        if "AX_" in c or "TAKER" in c: return "AX_taker_fade"
        if c.startswith("F2") or c.startswith("F4") or c.startswith("F"): return "F_fade_bar"
        if "DIV" in c or "RSI" in c or "STOCH" in c: return "DIV_oscillator"
        if "PC" in c: return "PC_price_channel"
        return cid.split("|")[0][:12]

    by_fam = defaultdict(list)
    for r in base:
        by_fam[fam_of(r["cid"])].append(r)
    for fam, grp in sorted(by_fam.items(), key=lambda x: -len(x[1])):
        if len(grp) >= 40:
            eval_slice(grp, f"Family: {fam}")

    print("\n" + "=" * 125)
    print("ADAPTATION 4: MID-ROUND EARLY TAKE-PROFIT ON CLOB (Sell early if p jumps +X cents before expiry!)")
    print("=" * 125)
    for tp_c in (0.08, 0.12, 0.18, 0.25):
        # Simulate on RAW post-signal CLOB path (exact historical ticks after t_fill!)
        for label_split, sub in [("EXP(6-9月)", [r for r in base_raw if r["t_exec"] < SPLIT_S]),
                                 ("OOS(10-12月)", [r for r in base_raw if r["t_exec"] >= SPLIT_S])]:
            pnls_poly_tk = []
            pnls_poly_mk = []
            costs = []
            hit_tp = 0
            for r in sub:
                p_in = r["p_real"]
                is_up = r["dir"] > 0
                # Entry cost (Poly Taker 0.5c+5% vs Poly Maker 0%)
                a_in = min(0.98, max(0.02, round((p_in + 0.005) * 100) / 100))
                c_tk = a_in + 0.05 * a_in * (1 - a_in)
                # Walk future real ticks strictly after t_fill
                sold_p = None
                for t_pt, p_up in r["rec"]["history"]:
                    if t_pt <= r["t_fill"]:
                        continue
                    p_cur = p_up if is_up else (1.0 - p_up)
                    if p_cur >= min(0.95, p_in + tp_c):
                        sold_p = p_cur
                        break
                if sold_p is not None:
                    hit_tp += 1
                    # Early exit as Maker (0% fee at target limit) vs Taker (pay 0.5c+5% exit)
                    b_out = max(0.01, round((sold_p - 0.005) * 100) / 100)
                    net_out_tk = b_out - 0.05 * b_out * (1 - b_out)
                    pnls_poly_tk.append(net_out_tk - c_tk)
                    pnls_poly_mk.append(sold_p - p_in)  # limit buy + limit TP sell = 0% both ways!
                else:
                    y = r["y_real"]
                    pnls_poly_tk.append(y - c_tk)
                    pnls_poly_mk.append(y - p_in)
                costs.append(c_tk)
            print(f"  TP=+{tp_c*100:2.0f}c {label_split:11s} | n={len(sub):4d} TP_hit={hit_tp/len(sub)*100:4.1f}% | "
                  f"PolyTk_ROI={sum(pnls_poly_tk)/sum(costs)*100:+6.2f}% | PolyMk0%_ROI={sum(pnls_poly_mk)/sum(r['p_real'] for r in sub)*100:+6.2f}%")

    print("\n" + "=" * 125)
    print("ADAPTATION 5: PURE MISPRICING SCAN (NO A90 NEEDED — Buy whenever Real CLOB is cheaper than Smart-t4/Vol60!)")
    print("=" * 125)
    # Sample ALL 1-minute real CLOB ticks across ALL 4,649 cached rounds!
    all_ticks = {"BTCUSDT": [], "ETHUSDT": []}
    for slug, rec in cache.items():
        if rec["win_up"] not in (0, 1) or not rec["history"]:
            continue
        t0 = rec["t0"]
        if t0 < eval_s or t0 >= eval_e:
            continue
        coin = "BTCUSDT" if slug.startswith("btc-") else "ETHUSDT"
        for t_pt, p_up in rec["history"]:
            tau = (t0 + 900) - t_pt
            if 180 <= tau <= 840 and 0.15 <= p_up <= 0.85:
                all_ticks[coin].append((t_pt, t0, p_up, rec["win_up"], slug))

    tick_rows = []
    for coin, lst in all_ticks.items():
        if not lst:
            continue
        ts = np.array([x[0] for x in lst], dtype=np.int64)
        # Use BOTH naive vol60 Gaussian AND smart_t4
        r_nv = compute_smart_mm_prob(stores[coin], dvols[coin], ts, 900, "TWAP", mode="naive")
        r_sm = compute_smart_mm_prob(stores[coin], dvols[coin], ts, 900, "TWAP", mode="smart_t4")
        for idx, (t_pt, t0, p_up, w_up, slug) in enumerate(lst):
            if not (r_nv["ok"][idx] and r_sm["ok"][idx]):
                continue
            # Check mispricing on whichever side is CHEAP relative to model!
            pn = float(r_nv["p_up"][idx]); ps = float(r_sm["p_up"][idx])
            # Buy Up if pn - p_up > 0, else buy Down if (1-pn) - (1-p_up) = p_up - pn > 0
            if pn >= p_up:
                p_buy, y_buy, disc_nv, disc_sm = p_up, float(w_up), pn - p_up, ps - p_up
            else:
                p_buy, y_buy, disc_nv, disc_sm = 1.0 - p_up, float(1 - w_up), p_up - pn, p_up - ps
            if 0.25 <= p_buy <= 0.75:
                tick_rows.append((t_pt, slug, p_buy, y_buy, disc_nv, disc_sm))

    print(f"  Scanned {len(tick_rows):,} real CLOB mid-round ticks across Jun-Dec 2026:")
    for model_name, col_idx in [("Vol60-Gauss discount", 4), ("Smart-t4 discount", 5)]:
        for thr in (0.04, 0.06, 0.08, 0.10):
            # Deduplicate 1 per round (first qualifying tick)
            seen_s = set()
            exp_sub, oos_sub = [], []
            for r in sorted(tick_rows, key=lambda x: x[0]):
                if r[col_idx] >= thr and r[1] not in seen_s:
                    seen_s.add(r[1])
                    if r[0] < SPLIT_S:
                        exp_sub.append(r)
                    else:
                        oos_sub.append(r)
            def fmt(sub):
                if len(sub) < 15:
                    return f"n={len(sub):3d}"
                p = np.array([x[2] for x in sub]); y = np.array([x[3] for x in sub])
                a_g = np.clip(np.round((p + 0.01) * 100) / 100, 0.02, 0.98)
                c_g = a_g + 0.07 * a_g * (1 - a_g)
                a_p = np.clip(np.round((p + 0.005) * 100) / 100, 0.02, 0.98)
                c_p = a_p + 0.05 * a_p * (1 - a_p)
                return f"n={len(sub):4d} Raw={(np.mean(y-p))*100:+5.2f}% Gate1c={np.sum(y-c_g)/np.sum(c_g)*100:+6.2f}% PolyTk={np.sum(y-c_p)/np.sum(c_p)*100:+6.2f}% PolyMk={np.sum(y-p)/np.sum(p)*100:+6.2f}%"
            print(f"    {model_name:22s} >= {thr*100:2.0f}c || EXP: {fmt(exp_sub)} || OOS: {fmt(oos_sub)}")


if __name__ == "__main__":
    main()
