#!/usr/bin/env python3
"""
bootstrap_dynamic_state.py

Pre-deployment 60-day backward-looking cold-start generator for the 3-layer
dynamic closed-loop controller (DynamicLoopManager).

Why this exists:
  If you deploy with an empty runtime/, the Slow Layer has 0 trailing history
  for the first 7-14 days and would temporarily keep bleeding cells active.
  Running this script right before deployment replays the trailing 60 days
  strictly causally (delay=2s, unfiltered vol60) and writes:
    - <out-dir>/vol_history.jsonl
    - <out-dir>/shadow_ledger.jsonl
    - <out-dir>/dynamic_state.json
  so the live engine starts on Minute 1 with accurate p75/p90 vol thresholds,
  fresh dynamic cell tiers, and current bleeding cells already soft-disabled!

Usage:
  python tools/bootstrap_dynamic_state.py --cache 2026_h2
  python tools/bootstrap_dynamic_state.py --cache 2026_h2 --out-dir runtime
"""
import argparse
import datetime as dt
import heapq
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

TOOLS_DIR = Path(__file__).resolve().parent
LIVE_ROOT = TOOLS_DIR.parent
sys.path.insert(0, str(TOOLS_DIR))
sys.path.insert(0, str(LIVE_ROOT / "src"))

import fast_backtest as fb  # noqa: E402
from dynamic_loop import DynamicLoopManager  # noqa: E402

TZ8 = dt.timezone(dt.timedelta(hours=8))


def build_bootstrap(cache_name="2026_h2", delay="2s", lookback_days=60,
                    out_dir=None, logs_dir=None, as_of_cst=None):
    tbl = fb.load_cache(cache_name)
    d_key = {"0s": "0", "1s": "1", "2s": "2", "7s": "7"}[delay]
    f_col = tbl[f"f{d_key}"]
    pin_col = tbl[f"px_in_{d_key}"]
    pout_col = tbl[f"px_out_{d_key}"]
    trig_idx = tbl["trig_idx"]
    batch_seq = tbl["batch_seq"]
    play_col = tbl["play"]
    cid_col = tbl["cell_id"]
    coin_col = tbl["coin"]
    H_col = tbl["H"]
    dir_col = tbl["dir"]
    pr_col = tbl["pr"]
    vol60_col = tbl["vol60"]
    dvol_col = tbl["dvol_veto"]
    gov_col = tbl["gov_blocked"]

    dc = LIVE_ROOT / "config" / "DISABLE_CELLS"
    hard_disabled = {
        ln.strip() for ln in dc.read_text(encoding="utf-8").splitlines()
        if ln.strip() and not ln.strip().startswith("#")
    } if dc.exists() else set()

    if as_of_cst:
        end_sec = int(dt.datetime.strptime(as_of_cst, "%Y-%m-%d %H:%M").replace(tzinfo=TZ8).timestamp())
    else:
        end_sec = int(max(f_col)) + 60
    start_sec = end_sec - lookback_days * 86400
    pre_vol_sec = start_sec - 30 * 86400

    batches = defaultdict(list)
    for i in range(len(trig_idx)):
        m = trig_idx[i]
        ts = (m + 1) * 60
        if ts < pre_vol_sec or ts > end_sec:
            continue
        if dvol_col[i] or gov_col[i] or play_col[i] in hard_disabled:
            continue
        batches[(m, batch_seq[i])].append(i)

    # First pass: strictly causal unfiltered vol60 history + rolling p90 vol_stop_T
    vol_rows = []
    vol_seen = set()
    vol_stop_T = 0.0012704515462414628
    pre_vols = []

    for (m, bseq) in sorted(batches.keys()):
        ts = (m + 1) * 60
        for i in batches[(m, bseq)]:
            v = vol60_col[i]
            if v != v:
                continue
            key = (coin_col[i], m)
            if key in vol_seen:
                continue
            vol_seen.add(key)
            if ts < start_sec:
                pre_vols.append(float(v))
            else:
                vol_rows.append((ts, float(v)))

    if len(pre_vols) >= 200:
        vol_stop_T = float(np.quantile(np.array(pre_vols, dtype=np.float64), 0.90))
    elif len(vol_rows) >= 200:
        vol_stop_T = float(np.quantile(np.array([v for _, v in vol_rows], dtype=np.float64), 0.90))

    # Second pass: trailing 60-day settled shadow ledger (with periodic causal vol_stop_T refresh every 14d)
    pending = []
    settled_rows = []
    seq = 0
    rolling_vols = list(pre_vols[-5000:])
    last_v_upd = start_sec

    for (m, bseq) in sorted(batches.keys()):
        ts = (m + 1) * 60
        if ts < start_sec:
            continue
        while pending and pending[0][0] <= ts:
            es, _, p, cid, upnl = heapq.heappop(pending)
            settled_rows.append((es, p, cid, upnl))

        idxs = batches[(m, bseq)]
        for i in idxs:
            v = vol60_col[i]
            if v == v:
                rolling_vols.append(float(v))
        if ts - last_v_upd >= 14 * 86400 and len(rolling_vols) >= 200:
            vol_stop_T = float(np.quantile(np.array(rolling_vols[-40000:], dtype=np.float64), 0.90))
            last_v_upd = ts

        by_coin = {}
        for i in idxs:
            v = vol60_col[i]
            if v == v and v <= vol_stop_T:
                by_coin.setdefault(coin_col[i], []).append(i)
        for coin, g in by_coin.items():
            if len({dir_col[i] for i in g}) > 1:
                continue
            seen = set()
            for i in g:
                p = play_col[i]
                if p in seen:
                    continue
                seen.add(p)
                pin, pout = pin_col[i], pout_col[i]
                if not (pin == pin and pout == pout and pin > 0 and pout > 0):
                    continue
                d = int(dir_col[i])
                pr = float(pr_col[i])
                H = int(H_col[i])
                fs = int(f_col[i])
                es = fs + H * 60
                if es > end_sec:
                    continue
                sg = d * (pout - pin)
                upnl = round(pr, 4) if sg > 0 else (0.0 if sg == 0 else -1.0)
                seq += 1
                heapq.heappush(pending, (es, seq, p, cid_col[i], upnl))

    while pending:
        es, _, p, cid, upnl = heapq.heappop(pending)
        settled_rows.append((es, p, cid, upnl))

    out_path = Path(out_dir) if out_dir else (LIVE_ROOT / "runtime")
    log_path = Path(logs_dir) if logs_dir else (LIVE_ROOT / "logs")
    out_path.mkdir(parents=True, exist_ok=True)
    log_path.mkdir(parents=True, exist_ok=True)

    vol_file = out_path / "vol_history.jsonl"
    with vol_file.open("w", encoding="utf-8") as f:
        for ts, v in vol_rows:
            f.write(json.dumps({"t": ts, "v": round(v, 8)}) + "\n")

    led_file = out_path / "shadow_ledger.jsonl"
    with led_file.open("w", encoding="utf-8") as f:
        for es, p, cid, upnl in settled_rows:
            f.write(json.dumps({"t": es, "p": p, "cid": cid, "u": upnl, "sd": False}) + "\n")

    # Remove stale dynamic_state.json before computing fresh Day-0 snapshot
    st_file = out_path / "dynamic_state.json"
    if st_file.exists():
        st_file.unlink()

    mgr = DynamicLoopManager(str(LIVE_ROOT / "config" / "config.json"), str(out_path), str(log_path))
    rep = mgr.maybe_rebalance(now_sec=end_sec, force=True)

    return {
        "as_of_cst": dt.datetime.fromtimestamp(end_sec, TZ8).strftime("%Y-%m-%d %H:%M:%S CST"),
        "window_days": lookback_days,
        "vol_rows": len(vol_rows),
        "shadow_rows": len(settled_rows),
        "out_dir": str(out_path),
        "rebalance": rep,
    }


def main():
    ap = argparse.ArgumentParser(description="Bootstrap 60-day dynamic_loop state before live launch")
    ap.add_argument("--cache", default="2026_h2")
    ap.add_argument("--delay", choices=("0s", "1s", "2s", "7s"), default="2s")
    ap.add_argument("--lookback-days", type=int, default=60)
    ap.add_argument("--as-of", default=None, help="Optional cutoff 'YYYY-MM-DD HH:MM' CST")
    ap.add_argument("--out-dir", default=str(LIVE_ROOT / "runtime"))
    ap.add_argument("--logs-dir", default=str(LIVE_ROOT / "logs"))
    args = ap.parse_args()

    res = build_bootstrap(
        cache_name=args.cache,
        delay=args.delay,
        lookback_days=args.lookback_days,
        out_dir=args.out_dir,
        logs_dir=args.logs_dir,
        as_of_cst=args.as_of,
    )
    rep = res["rebalance"]
    print(f"[bootstrap] Cutoff      : {res['as_of_cst']} (lookback={res['window_days']}d)")
    print(f"[bootstrap] Written     : {res['out_dir']} (vol={res['vol_rows']} rows, shadow={res['shadow_rows']} rows)")
    print(f"[bootstrap] vol_half_T  : {rep['vol_half_T']:.6f} ({rep['vol_half_T']*1e4:.2f} bp)")
    print(f"[bootstrap] vol_stop_T  : {rep['vol_stop_T']:.6f} ({rep['vol_stop_T']*1e4:.2f} bp)")
    print(f"[bootstrap] Scored cells: {rep['scored_cells']} | Soft-disabled ({rep['soft_disabled_count']}): {rep['soft_disabled']}")


if __name__ == "__main__":
    main()
