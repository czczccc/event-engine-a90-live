#!/usr/bin/env python3
"""
Full 6+ Month (2026-06-01 00:00:00 CST ~ 2026-12-08 21:23:40 CST)
100% REAL Historical Polymarket / Gate CLOB 15m Backtest (5,000U Start + 7-Rung Airbag).

Features:
  - Full 60-day causal warmup before 2026-06-01 (merged 2026_ytd + 2026_h2 caches)
  - Appends real live A90 signals from 66 paper journal through 2026-12-08 21:23:40 CST
  - Thread-local persistent HTTP/1.1 Keep-Alive fetcher for Polymarket Gamma + CLOB APIs
  - Evaluates BOTH:
      (A) Raw Conservative Post-Signal CLOB Ticks (0 adjustment, includes ~18s tick lag!)
      (B) True +2s Fill Estimate (removes ONLY 18s tick-grid lag, keeps 100% real MM markup!)
  - Compares 4 exact real-world fee structures + Binance Event Contracts baseline:
      1. Gate 1-tick   : 0.5c spread + exact ceil(0.07 * C * p * (1-p))
      2. Gate 1~2-tick : 1.0c spread + exact ceil(0.07 * C * p * (1-p))
      3. Poly Taker    : 0.5c spread + exact 2026 official 0.05 * C * p * (1-p)
      4. Poly Maker    : 0.0c fee, mid fill (official 0% maker fee)
"""
import concurrent.futures
import heapq
import http.client
import json
import math
import ssl
import sys
import threading
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

TOOLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS_DIR))

from gate_backtest import CACHE_DIR, WAREHOUSE, Spot1sStore, day_cst_of, extract_live_signals, parse_cst_s
from gate_mm_audit import compute_smart_mm_prob, load_dvol_1m_vol

CACHE_60D = CACHE_DIR / "poly_gate_real_15m_60d.json"
CACHE_6M = CACHE_DIR / "poly_gate_real_15m_6m.json"

# Exact cutoff: 2026-12-08 21:23:40 CST = 2026-12-08 13:23:40 UTC
CUTOFF_UTC_S = int(datetime(2026, 12, 8, 13, 23, 40, tzinfo=timezone.utc).timestamp())

_TLS = threading.local()
_SSL_CTX = ssl.create_default_context()


def _get_json_keepalive(host: str, path: str, retries: int = 3):
    for attempt in range(retries):
        conn = getattr(_TLS, host, None)
        try:
            if conn is None:
                conn = http.client.HTTPSConnection(host, timeout=10, context=_SSL_CTX)
                setattr(_TLS, host, conn)
            conn.request("GET", path, headers={"User-Agent": "Mozilla/5.0", "Connection": "keep-alive"})
            resp = conn.getresponse()
            body = resp.read()
            if resp.status == 200:
                return json.loads(body)
            if resp.status == 429:
                time.sleep(0.6 * (attempt + 1))
                continue
            return None
        except Exception:
            try:
                if conn is not None:
                    conn.close()
            except Exception:
                pass
            setattr(_TLS, host, None)
            time.sleep(0.25 * (attempt + 1))
    return None


def fetch_round(coin_prefix: str, t0: int):
    slug = f"{coin_prefix}-updown-15m-{t0}"
    ev_list = _get_json_keepalive("gamma-api.polymarket.com", f"/events?slug={slug}")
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
    p0, p1 = float(out_p[0]), float(out_p[1])
    win_up = 1 if p0 > 0.9 else (0 if p1 > 0.9 else -1)
    hist_obj = _get_json_keepalive(
        "clob.polymarket.com",
        f"/prices-history?market={toks[0]}&startTs={t0 - 30}&endTs={t0 + 960}&fidelity=1",
    )
    pts = (hist_obj or {}).get("history") or []
    return slug, {
        "event_id": str(ev.get("id")),
        "t0": t0,
        "vol": float(ev.get("volume") or 0.0),
        "win_up": win_up,
        "history": [[int(x["t"]), float(x["p"])] for x in pts],
    }


def load_dec78_live_signals(after_ts: int, cutoff_ts: int):
    """Load real live A90 signals from 66 paper server journals (Dec 7-8 up to cutoff)."""
    out = []
    seen = set()
    for fn in ("journal-2026-12-07.jsonl", "journal-2026-12-08.jsonl"):
        p = CACHE_DIR / fn
        if not p.exists():
            continue
        for line in p.open(encoding="utf-8"):
            r = json.loads(line)
            if r.get("type") != "WOULD_ORDER":
                continue
            if int(r.get("H", 0)) != 10:
                continue
            t_exec = int((r.get("send_ms") or (r.get("entry_sec", 0) * 1000)) // 1000) + 2
            if t_exec <= after_ts or t_exec > cutoff_ts:
                continue
            sid = r.get("signal_id")
            if sid in seen:
                continue
            seen.add(sid)
            out.append({
                "t_exec": t_exec,
                "coin": r["coin"],
                "play": r["play"],
                "H": 10,
                "dir": 1 if r["dir"] == "up" else -1,
                "tier": int(r.get("tier", 1)),
                "vol60": math.nan,
                "is_half": bool(r.get("half_stake", False)),
                "live_tail": True,
            })
    out.sort(key=lambda x: x["t_exec"])
    return out


def replay_real_portfolio(
    trades: list,
    price_key: str,  # "p_real" (raw conservative) or "p_est2s" (lag-adjusted +2s)
    half_spread: float,
    curve_k: float,
    ceil_fee: bool,
    p_min: float = 0.35,
    p_max: float = 0.60,
    bankroll_u: float = 5000.0,
    use_ladder: bool = True,
    max_open: int = 5,
    fill_prob: float = 1.0,  # for maker sensitivity
):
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

    cash = float(bankroll_u)
    pending = []
    peak_eq = min_eq = cash
    max_dd_pct = 0.0
    wins = losses = 0
    staked_tot = pnl_tot = 0.0
    sum_cost = sum_p = 0.0
    by_month = defaultdict(lambda: [0, 0, 0.0, 0.0])  # n, w, staked, pnl
    by_coin = defaultdict(lambda: [0, 0, 0.0, 0.0])
    daily_pnl = defaultdict(float)
    seen_round = set()
    seq = 0

    def settle_to(now_s):
        nonlocal cash, peak_eq, min_eq, max_dd_pct, wins, losses, staked_tot, pnl_tot
        nonlocal eq_lvl, up_since_s, shifts
        while pending and pending[0][0] <= now_s:
            t1, _, cost_u, pay_u, wf, coin, mo, dy = heapq.heappop(pending)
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
            daily_pnl[dy] += pnl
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

    for tr in trades:
        t_exec = tr["t_exec"]
        settle_to(t_exec)
        if len(pending) >= max_open:
            continue
        p_mid = tr[price_key]
        if not (p_min <= p_mid <= p_max):
            continue
        rkey = tr["slug"]
        if rkey in seen_round:
            continue

        ask = min(0.98, max(0.02, round((p_mid + half_spread) * 100.0) / 100.0))
        stakes = rungs[eq_lvl]["stakes"] if use_ladder else (10.0, 20.0, 50.0)
        base_u = stakes[tr["tier"]]
        if tr["is_half"]:
            base_u = max(5.0, float(int(base_u) // 2))

        # Equal-payout sizing (target payout = 2 * base_u -> ~base_u cost at p=0.50)
        shares = max(6, int(round(2.0 * base_u * fill_prob)))
        raw_fee = curve_k * shares * ask * (1.0 - ask)
        fee_u = math.ceil(raw_fee * 100.0) / 100.0 if (ceil_fee and raw_fee > 0) else raw_fee
        cost_u = shares * ask + fee_u
        if cost_u < 5.0:
            shares = max(6, int(math.ceil(5.0 / (ask + curve_k * ask * (1.0 - ask)))))
            raw_fee = curve_k * shares * ask * (1.0 - ask)
            fee_u = math.ceil(raw_fee * 100.0) / 100.0 if (ceil_fee and raw_fee > 0) else raw_fee
            cost_u = shares * ask + fee_u

        if cash < cost_u:
            continue
        cash -= cost_u
        seen_round.add(rkey)
        sum_p += p_mid
        sum_cost += cost_u / shares
        seq += 1
        t1 = tr["t0"] + 900
        dy = day_cst_of(t1)
        heapq.heappush(pending, (t1, seq, cost_u, float(shares), tr["y_real"] > 0.5, tr["coin"], dy[:7], dy))

    settle_to(10 ** 12)
    n_tot = wins + losses
    dvals = np.array(list(daily_pnl.values()), dtype=np.float64) if daily_pnl else np.array([0.0])
    sharpe = (np.mean(dvals) / np.std(dvals, ddof=1) * math.sqrt(365)) if len(dvals) > 5 and np.std(dvals, ddof=1) > 0 else 0.0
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
        "sharpe": sharpe,
        "end_rung": rungs[eq_lvl]["stakes"] if use_ladder else (10, 20, 50),
        "shifts": shifts,
        "by_month": dict(sorted(by_month.items())),
        "by_coin": dict(by_coin),
    }


def main():
    t_all = time.time()
    eval_s = parse_cst_s("2026-06-01")
    eval_e_wh = parse_cst_s("2026-12-07", end_of_day=True)

    print("[1/4] Extracting causal A90 signals (2026-06-01 00:00 CST ~ 2026-12-08 21:23:40 CST)...", flush=True)
    sigs_wh = extract_live_signals(CACHE_DIR / "2026_full_to_1207.parquet", eval_s, eval_e_wh)
    max_wh_ts = max(s["t_exec"] for s in sigs_wh)
    sigs_tail = load_dec78_live_signals(max_wh_ts, CUTOFF_UTC_S)
    print(f"  Warehouse signals (Jun 1 - Dec 7 13:31 CST): {len(sigs_wh):,} | Live 66 tail (Dec 7 - Dec 8 21:23:40 CST): {len(sigs_tail)}", flush=True)

    # Filter H=10m tau in [300, 900]
    h10_wh = []
    for s in sigs_wh:
        if s["H"] != 10:
            continue
        t0 = (s["t_exec"] // 900) * 900
        tau = (t0 + 900) - s["t_exec"]
        if 300 <= tau <= 900:
            cp = "btc" if s["coin"] == "BTCUSDT" else "eth"
            d = dict(s)
            d["t0"] = t0; d["tau"] = tau; d["slug"] = f"{cp}-updown-15m-{t0}"; d["live_tail"] = False
            h10_wh.append(d)

    h10_tail = []
    for s in sigs_tail:
        t0 = (s["t_exec"] // 900) * 900
        tau = (t0 + 900) - s["t_exec"]
        if 300 <= tau <= 900 and (t0 + 900) <= CUTOFF_UTC_S + 900:
            cp = "btc" if s["coin"] == "BTCUSDT" else "eth"
            d = dict(s)
            d["t0"] = t0; d["tau"] = tau; d["slug"] = f"{cp}-updown-15m-{t0}"
            h10_tail.append(d)

    # Compute causal p_smart on warehouse signals to pre-filter [0.20, 0.80] (covers >99.6% of RealP in [0.35, 0.60])
    manifest = json.loads((WAREHOUSE / "manifest.json").read_text(encoding="utf-8"))
    stores = {c: Spot1sStore(manifest, c, eval_s, eval_e_wh) for c in ("BTCUSDT", "ETHUSDT")}
    dvols = {c: load_dvol_1m_vol(manifest, c, eval_s, eval_e_wh) for c in ("BTCUSDT", "ETHUSDT")}

    p_smart_wh = np.full(len(h10_wh), np.nan)
    for coin in ("BTCUSDT", "ETHUSDT"):
        ii = np.array([i for i, s in enumerate(h10_wh) if s["coin"] == coin], dtype=np.int64)
        te = np.array([h10_wh[i]["t_exec"] for i in ii], dtype=np.int64)
        dr = np.array([h10_wh[i]["dir"] for i in ii], dtype=np.int64)
        v6 = np.array([h10_wh[i]["vol60"] for i in ii], dtype=np.float64)
        r = compute_smart_mm_prob(stores[coin], dvols[coin], te, 900, "TWAP", mode="smart_t4", vol60_arr=v6)
        p_smart_wh[ii] = np.where(dr > 0, r["p_up"], 1.0 - r["p_up"])

    # Load existing caches (60d + 6m)
    cache = {}
    for cpth in (CACHE_60D, CACHE_6M):
        if cpth.exists():
            cache.update(json.loads(cpth.read_text(encoding="utf-8")))

    # Determine missing rounds needed:
    # - ALL rounds in h10_wh where causal p_smart in [0.20, 0.80]
    # - ALL rounds in h10_tail (Dec 7-8)
    needed = set()
    for i, s in enumerate(h10_wh):
        if 0.20 <= p_smart_wh[i] <= 0.80:
            needed.add(("btc" if s["coin"] == "BTCUSDT" else "eth", s["t0"], s["slug"]))
    for s in h10_tail:
        needed.add(("btc" if s["coin"] == "BTCUSDT" else "eth", s["t0"], s["slug"]))

    missing = [(cp, t0) for (cp, t0, slug) in sorted(needed) if slug not in cache]
    print(f"[2/4] Rounds needed (causal p_smart in [0.20,0.80] + Dec 7-8): {len(needed):,} | cached={len(needed)-len(missing):,} | fetching={len(missing):,}", flush=True)

    if missing:
        t_f = time.time()
        done = 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=28) as ex:
            futs = [ex.submit(fetch_round, cp, t0) for (cp, t0) in missing]
            for fut in concurrent.futures.as_completed(futs):
                slug, data = fut.result()
                if data is not None:
                    cache[slug] = data
                done += 1
                if done % 400 == 0 or done == len(missing):
                    print(f"  fetched {done}/{len(missing)} ({time.time()-t_f:.1f}s)", flush=True)
        CACHE_6M.write_text(json.dumps(cache), encoding="utf-8")

    # Build aligned trade table with BOTH p_real (raw post-tick) AND p_est2s (lag-adjusted to +2s)
    print("[3/4] Aligning 100% real CLOB ticks & Chainlink settlements...", flush=True)
    trades = []
    # Vectorize p_smart(t_fill) for warehouse signals
    wh_matched = []
    for i, s in enumerate(h10_wh):
        rec = cache.get(s["slug"])
        if not rec or rec["win_up"] not in (0, 1) or not rec["history"]:
            continue
        post = next(((t, p) for t, p in rec["history"] if s["t_exec"] <= t <= s["t_exec"] + 65), None)
        if post is None:
            continue
        wh_matched.append((i, s, rec, post[0], post[1]))

    p_sm_fill_wh = np.full(len(wh_matched), np.nan)
    for coin in ("BTCUSDT", "ETHUSDT"):
        jj = np.array([j for j, x in enumerate(wh_matched) if x[1]["coin"] == coin], dtype=np.int64)
        if not len(jj):
            continue
        tf = np.array([wh_matched[j][3] for j in jj], dtype=np.int64)
        dr = np.array([wh_matched[j][1]["dir"] for j in jj], dtype=np.int64)
        v6 = np.array([wh_matched[j][1]["vol60"] for j in jj], dtype=np.float64)
        rf = compute_smart_mm_prob(stores[coin], dvols[coin], tf, 900, "TWAP", mode="smart_t4", vol60_arr=v6)
        p_sm_fill_wh[jj] = np.where(dr > 0, rf["p_up"], 1.0 - rf["p_up"])

    for j, (i, s, rec, t_fill, p_up_real) in enumerate(wh_matched):
        is_up = s["dir"] > 0
        p_real = p_up_real if is_up else (1.0 - p_up_real)
        y_real = 1.0 if ((rec["win_up"] == 1) == is_up) else 0.0
        # Lag adjustment: subtract ONLY spot move between t_exec and t_fill (keeps 100% real MM markup!)
        lag_delta = (p_sm_fill_wh[j] - p_smart_wh[i]) if (math.isfinite(p_sm_fill_wh[j]) and math.isfinite(p_smart_wh[i])) else 0.0
        p_est2s = float(np.clip(p_real - lag_delta, 0.02, 0.98))
        trades.append({
            "t_exec": s["t_exec"], "t0": s["t0"], "t_fill": t_fill, "lag_s": t_fill - s["t_exec"],
            "coin": s["coin"], "slug": s["slug"], "tier": s["tier"], "is_half": s["is_half"],
            "p_real": p_real, "p_est2s": p_est2s, "y_real": y_real, "vol": rec["vol"],
            "p_smart_exec": float(p_smart_wh[i]), "p_smart_fill": float(p_sm_fill_wh[j]),
        })

    # Append Dec 7-8 live tail signals (uses raw p_real for both since warehouse ends Dec 7)
    tail_added = 0
    for s in h10_tail:
        rec = cache.get(s["slug"])
        if not rec or rec["win_up"] not in (0, 1) or not rec["history"]:
            continue
        post = next(((t, p) for t, p in rec["history"] if s["t_exec"] <= t <= s["t_exec"] + 65), None)
        if post is None:
            continue
        is_up = s["dir"] > 0
        p_real = post[1] if is_up else (1.0 - post[1])
        y_real = 1.0 if ((rec["win_up"] == 1) == is_up) else 0.0
        trades.append({
            "t_exec": s["t_exec"], "t0": s["t0"], "t_fill": post[0], "lag_s": post[0] - s["t_exec"],
            "coin": s["coin"], "slug": s["slug"], "tier": s["tier"], "is_half": s["is_half"],
            "p_real": p_real, "p_est2s": p_real, "y_real": y_real, "vol": rec["vol"],
            "p_smart_exec": math.nan, "p_smart_fill": math.nan,
        })
        tail_added += 1

    trades.sort(key=lambda x: x["t_exec"])
    print(f"  Total real-CLOB-matched signals: {len(trades):,} (incl. {tail_added} live Dec 7-8 tail)", flush=True)

    # Summary Diagnostics
    print(f"\n{'='*98}")
    print(f"[4/4] 6+ MONTH 100% REAL CLOB BACKTEST: 2026-06-01 00:00 ~ 2026-12-08 21:23:40 CST (5,000U Start)")
    print(f"{'='*98}")

    # Quick raw edge check across lag buckets (zero adjustment!)
    print("  --- Raw Unadjusted CLOB Edge by Tick Lag (P in [0.35, 0.60]) ---")
    for lo_l, hi_l in ((0, 10), (0, 15), (15, 30), (30, 65), (0, 65)):
        sub = [t for t in trades if 0.35 <= t["p_real"] <= 0.60 and lo_l <= t["lag_s"] <= hi_l]
        if len(sub) >= 20:
            pr = np.array([t["p_real"] for t in sub]); yr = np.array([t["y_real"] for t in sub])
            lm = np.nanmean([t["p_smart_fill"] - t["p_smart_exec"] for t in sub]) * 100
            mm = np.nanmean([t["p_real"] - t["p_smart_fill"] for t in sub]) * 100
            print(f"    lag [{lo_l:2d}s,{hi_l:2d}s]: n={len(sub):4d} | RealP={np.mean(pr)*100:5.2f}% | RealWR={np.mean(yr)*100:5.2f}% | RawEdge={(np.mean(yr-pr))*100:+5.2f}% | LagMove={lm:+5.2f}% | MM_Markup={mm:+5.2f}%")

    # Full 5,000U Portfolio Table (7-Rung Airbag, Equal-Payout, P in [0.35, 0.60])
    for pband_name, pmin, pmax in [("Core [0.35, 0.60]", 0.35, 0.60), ("Strict [0.40, 0.60]", 0.40, 0.60)]:
        print(f"\n  === PORTFOLIO RESULTS: {pband_name} (5,000U Start, 7-Rung Airbag, Equal-Payout) ===")
        print(f"  {'Caliber':11s} {'Venue / Execution':26s} | {'N':>4s} | {'AvgCost':>7s} | {'RealWR':>6s} | {'EndEq':>8s} | {'ROI':>8s} | {'MinEq':>6s} | {'MaxDD':>6s} | {'Sharpe':>6s}")
        configs = [
            ("RAW_~18sLag", "Gate 吃1档 (0.5c+7%费)",    "p_real",  0.005, 0.07, True,  1.0),
            ("RAW_~18sLag", "Gate 吃1~2档 (1.0c+7%费)",  "p_real",  0.010, 0.07, True,  1.0),
            ("RAW_~18sLag", "Poly Taker (0.5c+5%费)",    "p_real",  0.005, 0.05, False, 1.0),
            ("RAW_~18sLag", "Poly Maker (0%费, 中间价)", "p_real",  0.000, 0.00, False, 1.0),
            ("EST_+2sFill", "Gate 吃1档 (0.5c+7%费)",    "p_est2s", 0.005, 0.07, True,  1.0),
            ("EST_+2sFill", "Gate 吃1~2档 (1.0c+7%费)",  "p_est2s", 0.010, 0.07, True,  1.0),
            ("EST_+2sFill", "Poly Taker (0.5c+5%费)",    "p_est2s", 0.005, 0.05, False, 1.0),
            ("EST_+2sFill", "Poly Taker 2档 (1.0c+5%费)","p_est2s", 0.010, 0.05, False, 1.0),
            ("EST_+2sFill", "Poly Maker (0%费, 70%成交)","p_est2s", 0.000, 0.00, False, 0.7),
            ("EST_+2sFill", "Poly Maker (0%费, 100%成交)","p_est2s",0.000, 0.00, False, 1.0),
        ]
        saved = {}
        for cal, vname, pk, hs, ck, cf, fp in configs:
            r = replay_real_portfolio(trades, pk, hs, ck, cf, p_min=pmin, p_max=pmax, fill_prob=fp)
            saved[(cal, vname)] = r
            print(
                f"  {cal:11s} {vname:26s} | {r['n']:4d} | {r['avg_cost']:6.2f}% | {r['wr']:5.2f}% | "
                f"{r['end_eq']:7.0f}U | {r['ret_pct']:+7.1f}% | {r['min_eq']:5.0f}U | {r['max_dd_pct']:5.1f}% | {r['sharpe']:+5.2f}"
            )

        if pmin == 0.35:
            for key_label in [
                ("RAW_~18sLag", "Poly Taker (0.5c+5%费)"),
                ("EST_+2sFill", "Gate 吃1~2档 (1.0c+7%费)"),
                ("EST_+2sFill", "Poly Taker (0.5c+5%费)"),
                ("EST_+2sFill", "Poly Maker (0%费, 70%成交)"),
            ]:
                r = saved[key_label]
                print(f"\n  [Monthly Breakdown — {key_label[0]} | {key_label[1]}]")
                eq = 5000.0
                for mo, (mn, mw, mst, mpnl) in r["by_month"].items():
                    eq += mpnl
                    print(f"    {mo}: n={mn:3d} | WR={mw/max(1,mn)*100:5.2f}% | PnL={mpnl:+8.1f}U | EndEq~{eq:7.0f}U")
                print("    By Coin:", {k: (v[0], round(v[1]/max(1,v[0])*100, 2), round(v[3], 1)) for k, v in r["by_coin"].items()})

    print(f"\n[DONE in {time.time()-t_all:.1f}s]")


if __name__ == "__main__":
    main()
