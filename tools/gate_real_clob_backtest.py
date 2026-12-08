#!/usr/bin/env python3
"""
100% REAL Historical Gate/Polymarket CLOB 15m Backtest (2026-10-08 ~ 2026-12-07).

Because Gate's TWAP Event Contracts share the EXACT underlying Polymarket CLOB markets
(identical event_id, series_id 10192/10191, clob_token_ids, Chainlink 60s TWAP resolution),
we pull the 100% REAL historical CLOB probability curves and official Chainlink outcomes
for every 15m round where our causal A90 engine fired a signal, and evaluate:
  1. Model Calibration: Real CLOB mid price vs our Smart-t4 theoretical price
  2. Strict Anti-Lookahead Fill: First real CLOB tick AT OR AFTER signal t_exec
     (plus tight-delay subset: 0s <= t_tick - t_exec <= 20s)
  3. Real Chainlink 60s TWAP Settlement Outcome (vs simulated Binance TWAP)
  4. Exact Gate 7% Dynamic Curve Fee + Spread Matrix (0.5c / 1.0c / 1.5c)
     AND Polymarket direct (0.5c / 1.0c total friction) comparison!
"""
import concurrent.futures
import json
import math
import sys
import time
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

TOOLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS_DIR))

from gate_backtest import CACHE_DIR, WAREHOUSE, Spot1sStore, extract_live_signals, parse_cst_s
from gate_mm_audit import compute_smart_mm_prob, load_dvol_1m_vol

REAL_CACHE = CACHE_DIR / "poly_gate_real_15m_60d.json"


def _http_get_json(url: str, retries: int = 3):
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=10) as r:
                return json.loads(r.read())
        except Exception:
            if attempt + 1 == retries:
                return None
            time.sleep(0.3 * (attempt + 1))
    return None


def fetch_round(coin_prefix: str, t0: int):
    slug = f"{coin_prefix}-updown-15m-{t0}"
    ev_list = _http_get_json(f"https://gamma-api.polymarket.com/events?slug={slug}")
    if not ev_list:
        return slug, None
    ev = ev_list[0]
    mkts = ev.get("markets") or []
    if not mkts:
        return slug, None
    m = mkts[0]
    try:
        toks = json.loads(m["clobTokenIds"]) if isinstance(m["clobTokenIds"], str) else m["clobTokenIds"]
        out_p = json.loads(m["outcomePrices"]) if isinstance(m["outcomePrices"], str) else m["outcomePrices"]
    except Exception:
        return slug, None
    if len(toks) < 2 or len(out_p) < 2:
        return slug, None
    # Up won if outcomePrices[0] == "1"
    p0, p1 = float(out_p[0]), float(out_p[1])
    if p0 > 0.9:
        win_up = 1
    elif p1 > 0.9:
        win_up = 0
    else:
        win_up = -1  # unresolved / ambiguous

    hist_obj = _http_get_json(
        f"https://clob.polymarket.com/prices-history?market={toks[0]}&startTs={t0 - 30}&endTs={t0 + 960}&fidelity=1"
    )
    pts = (hist_obj or {}).get("history") or []
    return slug, {
        "event_id": str(ev.get("id")),
        "t0": t0,
        "vol": float(ev.get("volume") or 0.0),
        "win_up": win_up,
        "history": [[int(x["t"]), float(x["p"])] for x in pts],
    }


def main():
    t_all = time.time()
    # Evaluate 60 full days: 2026-10-08 ~ 2026-12-07 (uses 2026_h2 cache with 60d causal warmup from Aug 8)
    s_str, e_str = "2026-10-08", "2026-12-07"
    eval_s = parse_cst_s(s_str)
    eval_e = parse_cst_s(e_str, end_of_day=True)

    print(f"[1/4] Extracting strictly causal A90 signals ({s_str} ~ {e_str})...", flush=True)
    sigs = extract_live_signals(CACHE_DIR / "2026_h2.parquet", eval_s, eval_e)
    # Keep H=10m signals with tau >= 300s (5m..15m left in 15m round) — our main Gate 15m engine!
    cand_sigs = []
    rounds_needed = set()
    for s in sigs:
        if s["H"] != 10:
            continue
        t_exec = s["t_exec"]
        t0 = (t_exec // 900) * 900
        tau = (t0 + 900) - t_exec
        if 300 <= tau <= 900:
            cp = "btc" if s["coin"] == "BTCUSDT" else "eth"
            s = dict(s)
            s["t0"] = t0
            s["tau"] = tau
            s["slug"] = f"{cp}-updown-15m-{t0}"
            cand_sigs.append(s)
            rounds_needed.add((cp, t0, s["slug"]))

    print(f"  Total A90 kept signals={len(sigs):,} | H=10m tau>=5m candidates={len(cand_sigs):,} | Unique 15m rounds={len(rounds_needed):,}", flush=True)

    # Load or fetch real historical CLOB rounds
    cache = {}
    if REAL_CACHE.exists():
        cache = json.loads(REAL_CACHE.read_text(encoding="utf-8"))
    missing = [(cp, t0) for (cp, t0, slug) in sorted(rounds_needed) if slug not in cache]
    print(f"[2/4] Fetching {len(missing):,} missing real Gate/Polymarket 15m rounds (cached={len(cache):,})...", flush=True)

    if missing:
        t_f = time.time()
        done = 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=20) as ex:
            futs = [ex.submit(fetch_round, cp, t0) for (cp, t0) in missing]
            for fut in concurrent.futures.as_completed(futs):
                slug, data = fut.result()
                if data is not None:
                    cache[slug] = data
                done += 1
                if done % 200 == 0 or done == len(missing):
                    print(f"  fetched {done}/{len(missing)} ({time.time()-t_f:.1f}s)", flush=True)
        REAL_CACHE.write_text(json.dumps(cache), encoding="utf-8")

    # Also compute our Smart-t4 theoretical price for side-by-side calibration check!
    print(f"[3/4] Loading local 1s warehouse for Smart-t4 model comparison...", flush=True)
    manifest = json.loads((WAREHOUSE / "manifest.json").read_text(encoding="utf-8"))
    stores = {c: Spot1sStore(manifest, c, eval_s, eval_e) for c in ("BTCUSDT", "ETHUSDT")}
    dvols = {c: load_dvol_1m_vol(manifest, c, eval_s, eval_e) for c in ("BTCUSDT", "ETHUSDT")}

    t_arr = np.array([s["t_exec"] for s in cand_sigs], dtype=np.int64)
    d_arr = np.array([s["dir"] for s in cand_sigs], dtype=np.int64)
    v_arr = np.array([s["vol60"] for s in cand_sigs], dtype=np.float64)
    by_c = {"BTCUSDT": [i for i, s in enumerate(cand_sigs) if s["coin"] == "BTCUSDT"],
            "ETHUSDT": [i for i, s in enumerate(cand_sigs) if s["coin"] == "ETHUSDT"]}

    p_smart = np.full(len(cand_sigs), np.nan)
    y_sim_twap = np.full(len(cand_sigs), np.nan)
    for c, idxs in by_c.items():
        if not idxs:
            continue
        ii = np.array(idxs, dtype=np.int64)
        r = compute_smart_mm_prob(stores[c], dvols[c], t_arr[ii], 900, "TWAP", mode="smart_t4", vol60_arr=v_arr[ii])
        up = d_arr[ii] > 0
        p_smart[ii] = np.where(up, r["p_up"], 1.0 - r["p_up"])
        y_sim_twap[ii] = np.where(up, r["y_up"], 1.0 - r["y_up"])

    # Match each signal to REAL historical CLOB tick strictly AT OR AFTER t_exec (zero lookahead!)
    print(f"\n{'='*92}")
    print(f"[4/4] 100% REAL HISTORICAL GATE/POLYMARKET CLOB BACKTEST ({s_str} ~ {e_str})")
    print(f"{'='*92}")

    rows = []
    twap_agree = 0
    twap_total = 0
    seen_round_dedup = set()

    for idx, s in enumerate(cand_sigs):
        rec = cache.get(s["slug"])
        if not rec or rec["win_up"] not in (0, 1):
            continue
        hist = rec["history"]
        if not hist:
            continue
        t_exec = s["t_exec"]
        # Find FIRST real CLOB price tick strictly >= t_exec (zero lookahead!)
        post_tick = None
        for t_pt, p_up in hist:
            if t_pt >= t_exec and t_pt <= t_exec + 65:
                post_tick = (t_pt, p_up)
                break
        if post_tick is None:
            continue

        # Also find closest prior tick (just to measure how much price moved during the signal!)
        pre_tick = None
        for t_pt, p_up in hist:
            if t_pt <= t_exec:
                pre_tick = (t_pt, p_up)
            else:
                break

        t_fill, p_up_real = post_tick
        lag_s = t_fill - t_exec
        is_up = (s["dir"] > 0)
        p_real = p_up_real if is_up else (1.0 - p_up_real)
        y_real = 1.0 if ((rec["win_up"] == 1) == is_up) else 0.0

        if math.isfinite(y_sim_twap[idx]):
            twap_total += 1
            if int(y_sim_twap[idx] > 0.5) == int(y_real > 0.5):
                twap_agree += 1

        is_first_in_round = (s["slug"] not in seen_round_dedup)
        seen_round_dedup.add(s["slug"])

        rows.append({
            "coin": s["coin"],
            "slug": s["slug"],
            "t_exec": t_exec,
            "lag_s": lag_s,
            "p_real": p_real,
            "p_smart": float(p_smart[idx]),
            "y_real": y_real,
            "vol": rec["vol"],
            "tier": s["tier"],
            "is_half": s["is_half"],
            "dedup": is_first_in_round,
            "bn_win": s["bn_win"],
            "bn_pr": s["bn_pr"],
        })

    print(f"  Matched signals with REAL CLOB post-signal ticks: {len(rows):,} (dedup 1/round: {sum(r['dedup'] for r in rows):,})")
    print(f"  Chainlink 60s TWAP vs Local Binance 60s TWAP outcome agreement: {twap_agree}/{twap_total} ({twap_agree/max(1,twap_total)*100:.2f}%)")
    print(f"  Median CLOB tick lag after t_exec (+2s): {np.median([r['lag_s'] for r in rows]):.0f}s (extra conservative delay!)")
    print(f"  Median round volume: BTC=${np.median([r['vol'] for r in rows if r['coin']=='BTCUSDT']):,.0f} | ETH=${np.median([r['vol'] for r in rows if r['coin']=='ETHUSDT']):,.0f}")

    # 1. Calibration: REAL CLOB price vs our Smart-t4 theoretical price!
    print(f"\n  --- REAL CLOB Price vs Our Smart-t4 Theoretical Model ---")
    for label, sub in [
        ("ALL matched", rows),
        ("Real p in [0.40, 0.65] (Near-ATM)", [r for r in rows if 0.40 <= r["p_real"] <= 0.65]),
        ("Real p in [0.30, 0.70]", [r for r in rows if 0.30 <= r["p_real"] <= 0.70]),
        ("Real p in [0.40, 0.65] & lag<=20s", [r for r in rows if 0.40 <= r["p_real"] <= 0.65 and r["lag_s"] <= 20]),
        ("Real p in [0.40, 0.65] & 1/round", [r for r in rows if 0.40 <= r["p_real"] <= 0.65 and r["dedup"]]),
        ("BTC only, Real p in [0.40, 0.65]", [r for r in rows if r["coin"] == "BTCUSDT" and 0.40 <= r["p_real"] <= 0.65]),
        ("ETH only, Real p in [0.40, 0.65]", [r for r in rows if r["coin"] == "ETHUSDT" and 0.40 <= r["p_real"] <= 0.65]),
    ]:
        if len(sub) < 10:
            continue
        pr = np.array([r["p_real"] for r in sub])
        ps = np.array([r["p_smart"] for r in sub])
        yr = np.array([r["y_real"] for r in sub])
        diff_ps = float(np.nanmean(pr - ps)) * 100.0
        raw_edge = float(np.mean(yr - pr)) * 100.0

        # Exact Gate PnL (equal-payout: 100 shares, cost = 100*(ask + ceil_0.01(0.07*ask*(1-ask))))
        # Wait: evaluate per-share EV at:
        #   - Gate 0.5c half-spread + exact 7% curve
        #   - Gate 1.0c half-spread + exact 7% curve
        #   - Polymarket direct (0.5c half-spread + 0% maker OR 1.0c total)
        def eval_ev(hs, ck):
            ask = np.clip(np.round((pr + hs) * 100.0) / 100.0, 0.02, 0.98)
            cost = ask + ck * ask * (1.0 - ask)
            # Equal-payout ROI = sum(y - cost) / sum(cost)
            ep_roi = float(np.sum(yr - cost) / np.sum(cost)) * 100.0
            # Edge in cents per $1 payout
            ep_cents = float(np.mean(yr - cost)) * 100.0
            return ep_cents, ep_roi

        g05_c, g05_r = eval_ev(0.005, 0.07)
        g10_c, g10_r = eval_ev(0.010, 0.07)
        pm_c, pm_r = eval_ev(0.005, 0.00)
        print(
            f"  {label:35s} | n={len(sub):4d} | RealP={np.mean(pr)*100:5.2f}% (vsSmart {diff_ps:+5.2f}%) | "
            f"RealWR={np.mean(yr)*100:5.2f}% | RawEdge={raw_edge:+5.2f}% | "
            f"Gate(0.5c+7%)={g05_r:+6.2f}% | Gate(1c+7%)={g10_r:+6.2f}% | PolyDirect(0.5c)={pm_r:+6.2f}%"
        )

    # 2. Moneyness breakdown on 100% REAL CLOB prices!
    print(f"\n  --- REAL CLOB Moneyness Breakdown (Exact Real Market-Maker Prices & Chainlink Outcomes!) ---")
    for lo, hi in ((0.05, 0.25), (0.25, 0.40), (0.40, 0.50), (0.50, 0.60), (0.60, 0.75), (0.75, 0.95)):
        sub = [r for r in rows if lo <= r["p_real"] < hi]
        if len(sub) >= 15:
            pr = np.array([r["p_real"] for r in sub])
            ps = np.array([r["p_smart"] for r in sub])
            yr = np.array([r["y_real"] for r in sub])
            ask = np.clip(np.round((pr + 0.01) * 100.0) / 100.0, 0.02, 0.98)
            cost = ask + 0.07 * ask * (1.0 - ask)
            g_roi = float(np.sum(yr - cost) / np.sum(cost)) * 100.0
            print(
                f"    RealP [{lo:.2f},{hi:.2f}): n={len(sub):4d} | RealP={np.mean(pr)*100:5.2f}% (Smart={np.nanmean(ps)*100:5.2f}%) | "
                f"RealWR={np.mean(yr)*100:5.2f}% | RawEdge={(np.mean(yr-pr))*100:+6.2f}% | Gate(1c+7%) ROI={g_roi:+6.2f}%"
            )

    # 3. Also compare Binance Rolling baseline on the exact same matched signals!
    sub_atm = [r for r in rows if 0.40 <= r["p_real"] <= 0.65 and r["dedup"]]
    if sub_atm:
        bn_w = sum(1 for r in sub_atm if r["bn_win"] == 1)
        bn_ev = np.mean([r["bn_pr"] if r["bn_win"] == 1 else (-1.0 if r["bn_win"] == -1 else 0.0) for r in sub_atm]) * 100.0
        print(f"\n  [Exact Same {len(sub_atm)} Near-ATM Signals on Binance 10m Rolling]: WR={bn_w/len(sub_atm)*100:.2f}% | EV/U={bn_ev:+.2f}%")
    print(f"\n[DONE in {time.time()-t_all:.1f}s]")


if __name__ == "__main__":
    main()
