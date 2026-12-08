#!/usr/bin/env python3
r"""
Two-Stage Fast Production-Fidelity Backtester for event-engine-a90-live.

Stage 1 (`build`):
  Runs the ACTUAL src/engine.py ONCE over a date range (with 90d warmup),
  capturing every expanded candidate (intrabar fast-path & minute-close)
  together with exact vol60, DVOL veto, D30/U30 governor block flags,
  assembly sort keys, and real Binance spot_1s fills at +0s/+1s/+2s/+7s.
  Saves a compact Parquet cache under tools/.cache/<name>.parquet.

Stage 2 (`run`):
  Loads the Parquet cache and replays EXACT engine.py assembly
  (per-batch priority, conflict check, fast-path minute lock, MAX_OPEN=5,
  a90 vol gate, DISABLE_60M, DISABLE_CELLS, FBK_SAMEBAR, tiering, bankroll,
  latency & adverse spread) in ~0.2 - 0.5 seconds!

Examples:
  # 1. Build 2026 H2 cache once (~1.5 min for 7 months)
  python tools/fast_backtest.py build --start 2026-05-05 --end 2026-12-07 --name 2026_h2

  # 2. Instant replay (<0.5s) over last 4 months
  python tools/fast_backtest.py run --cache 2026_h2 --from 2026-08-07 --to 2026-12-07

  # 3. Instant walk-forward re-tier test (train 08-07..11-07 -> blind test 11-07..12-07)
  python tools/fast_backtest.py run --cache 2026_h2 --from 2026-11-07 --to 2026-12-07 \
      --retier-train 2026-08-07:2026-11-07
"""
import argparse
import gc
import heapq
import json
import math
import shutil
import sys
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.dataset as ds
import pyarrow.parquet as pq

TOOLS_DIR = Path(__file__).resolve().parent
LIVE_ROOT = TOOLS_DIR.parent
CACHE_DIR = TOOLS_DIR / ".cache"
WAREHOUSE = Path(r"C:\engine-data\market-history-2020")


def parse_cst_ms(s: str, end_of_day: bool = False) -> int:
    s = s.strip()
    if len(s) == 10:
        dt = datetime.strptime(s, "%Y-%m-%d")
        if end_of_day:
            dt = dt.replace(hour=23, minute=59, second=59)
    else:
        dt = datetime.strptime(s, "%Y-%m-%d %H:%M")
    # Convert CST (UTC+8) to UTC epoch ms
    utc_s = int(dt.replace(tzinfo=timezone.utc).timestamp()) - 8 * 3600
    return utc_s * 1000


def fmt_cst(sec: float) -> str:
    return datetime.fromtimestamp(sec + 8 * 3600, timezone.utc).strftime("%Y-%m-%d %H:%M")


def day_cst_of(sec: float) -> str:
    return datetime.fromtimestamp(sec + 8 * 3600, timezone.utc).strftime("%Y-%m-%d")


def load_parquet_range(manifest, kind, symbol, start_ms, end_ms, columns):
    parts = [
        p for p in manifest["partitions"]
        if p["kind"] == kind and p["symbol"] == symbol
        and p["last_ms"] >= start_ms and p["first_ms"] < end_ms
    ]
    if not parts:
        return pa.table({c: pa.array([], type=pa.float64() if c not in ("timestamp", "valid") else (pa.int64() if c == "timestamp" else pa.bool_())) for c in columns})
    paths = [str(WAREHOUSE / p["path"]) for p in parts]
    flt = (ds.field("timestamp") >= start_ms) & (ds.field("timestamp") < end_ms)
    if "valid" in columns:
        flt = flt & (ds.field("valid") == True)  # noqa: E712
    tbl = ds.dataset(paths, format="parquet").to_table(filter=flt, columns=columns)
    return tbl.sort_by([("timestamp", "ascending")])


# =====================================================================
# STAGE 1: BUILD SIGNAL CACHE (runs actual src/engine.py once)
# =====================================================================
def cmd_build(args):
    t_all = time.time()
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((WAREHOUSE / "manifest.json").read_text(encoding="utf-8"))
    wh_end_ms = int(datetime.fromisoformat(manifest["end_exclusive_utc"]).timestamp() * 1000)

    eval_start_ms = parse_cst_ms(args.start)
    eval_end_ms = min(parse_cst_ms(args.end, end_of_day=True) + 60000, (wh_end_ms // 60000) * 60000)
    data_end_ms = min(eval_end_ms + 90 * 60 * 1000, (wh_end_ms // 60000) * 60000)
    warmup_start_ms = eval_start_ms - 90 * 86400 * 1000
    dvol_start_ms = warmup_start_ms - 40 * 86400 * 1000
    l5_start_ms = warmup_start_ms - 60 * 86400 * 1000
    tf_load_start_ms = eval_start_ms - 35 * 86400 * 1000

    # Anchor epoch cleanly before warmup
    anchor_s = (warmup_start_ms // 1000) - 10 * 86400
    anchor_s = (anchor_s // 86400) * 86400
    win_min0 = anchor_s // 60

    print(f"[build] target: {fmt_cst(eval_start_ms/1000)} ~ {fmt_cst((eval_end_ms-60000)/1000)} CST "
          f"(warmup from {fmt_cst(warmup_start_ms/1000)})", flush=True)

    # Load feeds
    t0 = time.time()
    data = {"dvol": {}, "l5": {}, "oi_btc": None, "perp": {}, "idx": {}, "spot1s": {}}
    for coin in ("BTCUSDT", "ETHUSDT"):
        tbl = load_parquet_range(manifest, "dvol_1h", coin, dvol_start_ms, data_end_ms,
                                 ["timestamp", "close", "valid"])
        data["dvol"][coin] = {
            "ts": [int(x) for x in tbl.column("timestamp").to_pylist()],
            "c": [float(x) for x in tbl.column("close").to_pylist()],
        }
        tbl_m = load_parquet_range(
            manifest, "metrics_5m", coin, l5_start_ms, data_end_ms,
            ["timestamp", "sum_open_interest", "sum_open_interest_value",
             "sum_toptrader_long_short_ratio",
             "valid_sum_open_interest", "valid_sum_open_interest_value",
             "valid_sum_toptrader_long_short_ratio"],
        )
        m_ts = tbl_m.column("timestamp").to_numpy(zero_copy_only=False)
        m_oi = tbl_m.column("sum_open_interest").to_numpy(zero_copy_only=False)
        m_oiv = tbl_m.column("sum_open_interest_value").to_numpy(zero_copy_only=False)
        m_ls = tbl_m.column("sum_toptrader_long_short_ratio").to_numpy(zero_copy_only=False)
        v_oi = tbl_m.column("valid_sum_open_interest").to_numpy(zero_copy_only=False)
        v_oiv = tbl_m.column("valid_sum_open_interest_value").to_numpy(zero_copy_only=False)
        v_ls = tbl_m.column("valid_sum_toptrader_long_short_ratio").to_numpy(zero_copy_only=False)
        l5_ok = v_oi & v_ls
        prints = list(zip(m_ts[l5_ok].tolist(), m_oi[l5_ok].tolist(), m_ls[l5_ok].tolist()))
        tbl_f = load_parquet_range(manifest, "funding", coin, l5_start_ms, data_end_ms,
                                   ["timestamp", "funding_rate", "valid"])
        funding = list(zip(tbl_f.column("timestamp").to_pylist(), tbl_f.column("funding_rate").to_pylist()))
        data["l5"][coin] = (prints, funding)
        if coin == "BTCUSDT":
            oi_ok = v_oiv & (m_ts >= warmup_start_ms - 7 * 86400 * 1000)
            data["oi_btc"] = dict(zip((m_ts[oi_ok] // 60000).tolist(), m_oiv[oi_ok].tolist()))

        tbl_p = load_parquet_range(
            manifest, "perp_1m", coin, warmup_start_ms, data_end_ms,
            ["timestamp", "quote_volume", "taker_buy_quote_volume", "valid"],
        )
        p_idx = (tbl_p.column("timestamp").to_numpy(zero_copy_only=False) // 60000).tolist()
        data["perp"][coin] = (
            dict(zip(p_idx, tbl_p.column("quote_volume").to_numpy(zero_copy_only=False).tolist())),
            dict(zip(p_idx, tbl_p.column("taker_buy_quote_volume").to_numpy(zero_copy_only=False).tolist())),
        )

        tbl_i = load_parquet_range(
            manifest, "index_1m", coin, warmup_start_ms, data_end_ms,
            ["timestamp", "open", "high", "low", "close", "valid"],
        )
        ts = tbl_i.column("timestamp").to_numpy(zero_copy_only=False)
        o = tbl_i.column("open").to_numpy(zero_copy_only=False)
        h = tbl_i.column("high").to_numpy(zero_copy_only=False)
        l = tbl_i.column("low").to_numpy(zero_copy_only=False)
        c = tbl_i.column("close").to_numpy(zero_copy_only=False)
        data["idx"][coin] = {
            int(ts[k] // 60000): (int(ts[k]), (float(o[k]), float(h[k]), float(l[k]), float(c[k])))
            for k in range(len(ts))
        }

        s0_s = tf_load_start_ms // 1000
        n_secs = (data_end_ms // 1000) - s0_s
        last = np.full(n_secs, np.nan, dtype=np.float64)
        hi = np.full(n_secs, np.nan, dtype=np.float64)
        lo = np.full(n_secs, np.nan, dtype=np.float64)
        need_vol = (coin == "ETHUSDT")
        qv = np.zeros(n_secs, dtype=np.float64) if need_vol else None
        tbq = np.zeros(n_secs, dtype=np.float64) if need_vol else None
        cols = ["timestamp", "high", "low", "close"] + (["quote_volume", "taker_buy_quote_volume"] if need_vol else [])
        parts = [
            p for p in manifest["partitions"]
            if p["kind"] == "spot_1s" and p["symbol"] == coin
            and p["last_ms"] >= tf_load_start_ms and p["first_ms"] < data_end_ms
        ]
        for p in parts:
            tbl_s = ds.dataset([str(WAREHOUSE / p["path"])], format="parquet").to_table(
                filter=(ds.field("timestamp") >= tf_load_start_ms)
                       & (ds.field("timestamp") < data_end_ms)
                       & (ds.field("valid") == True),  # noqa: E712
                columns=cols,
            )
            if tbl_s.num_rows == 0:
                continue
            idx = (tbl_s.column("timestamp").to_numpy(zero_copy_only=False) // 1000) - s0_s
            m = (idx >= 0) & (idx < n_secs)
            idx = idx[m]
            last[idx] = tbl_s.column("close").to_numpy(zero_copy_only=False)[m]
            hi[idx] = tbl_s.column("high").to_numpy(zero_copy_only=False)[m]
            lo[idx] = tbl_s.column("low").to_numpy(zero_copy_only=False)[m]
            if need_vol:
                qv[idx] = tbl_s.column("quote_volume").to_numpy(zero_copy_only=False)[m]
                tbq[idx] = tbl_s.column("taker_buy_quote_volume").to_numpy(zero_copy_only=False)[m]

        s_obj = {"start_epoch": s0_s, "start_wsec": s0_s - anchor_s, "last": last, "hi": hi, "lo": lo}
        if need_vol:
            cs_q = np.empty(n_secs + 1, dtype=np.float64); cs_q[0] = 0.0; np.cumsum(qv, out=cs_q[1:])
            cs_t = np.empty(n_secs + 1, dtype=np.float64); cs_t[0] = 0.0; np.cumsum(tbq, out=cs_t[1:])
            del qv, tbq
            qv60 = np.full(n_secs, np.nan, dtype=np.float64)
            imb60 = np.full(n_secs, np.nan, dtype=np.float64)
            sq = cs_q[60:] - cs_q[:-60]; st = cs_t[60:] - cs_t[:-60]
            qv60[59:] = sq
            with np.errstate(divide="ignore", invalid="ignore"):
                imb60[59:] = np.where(sq > 0.0, st / sq, np.nan)
            del cs_q, cs_t, sq, st
            s_obj["qv60"] = qv60; s_obj["imb60"] = imb60
        data["spot1s"][coin] = s_obj
        gc.collect()
    print(f"[build] feeds loaded in {time.time()-t0:.1f}s", flush=True)

    # Set up isolated sandbox for engine
    sys.path.insert(0, str(LIVE_ROOT / "src"))
    import engine as E  # noqa: E402

    sb = CACHE_DIR / f"_sb_{args.name}"
    if sb.exists():
        shutil.rmtree(sb)
    for sub in ("config", "control", "data", "runtime", "logs"):
        (sb / sub).mkdir(parents=True, exist_ok=True)
    for fn in ("config.json", "tier_state.json", "fixed_c_map_v6.json"):
        shutil.copy2(LIVE_ROOT / "config" / fn, sb / "config" / fn)
    # Empty DISABLE_CELLS in Stage 1 so ALL cells are captured in cache!
    (sb / "config" / "DISABLE_CELLS").write_text("", encoding="utf-8")

    E.BASE = str(sb); E.CONFIG_DIR = str(sb / "config"); E.CONTROL_DIR = str(sb / "control")
    E.DATA_DIR = str(sb / "data"); E.RUNTIME_DIR = str(sb / "runtime"); E.LOGS_DIR = str(sb / "logs")
    E.CONFIG_PATH = str(sb / "config" / "config.json")
    E.DISABLE_CELLS_PATH = str(sb / "config" / "DISABLE_CELLS")
    E.DISABLE_60M_PATH = str(sb / "control" / "DISABLE_60M")
    E.WIN_MIN0 = win_min0
    E.TF_START = anchor_s
    E.L5_GRID0 = l5_start_ms
    E.Engine._GOV_T0MIN = win_min0
    E.Engine.GX_MAY1 = win_min0
    E._VOL_GATE_CACHE["key"] = None
    E._FAST_CFG_CACHE["key"] = None
    E.log = lambda msg: None

    sim_now = [eval_start_ms / 1000.0]

    class _SimTime:
        def __getattr__(self, name):
            return getattr(time, name)
        def time(self):
            return sim_now[0]

    E.time = _SimTime()

    eng = E.Engine()
    eng.dyn = None
    eng.armed = lambda: False
    eng.save_state = lambda: None
    eng.journal = lambda rec: None
    eng._v5_tally = lambda kind, obj, pnl: None
    eng.eval_v65_guests = lambda cs, idx: None
    eng._ws_lock = threading.Lock()
    eng._disabled_cache = {"mtime": None, "plays": ()}

    for coin in ("BTCUSDT", "ETHUSDT"):
        eng.dvol_series[coin] = data["dvol"][coin]
        eng.l5_load(coin, data["l5"][coin][0], data["l5"][coin][1])
        eng.coins[coin].qv = dict(data["perp"][coin][0])
        eng.coins[coin].tbq = dict(data["perp"][coin][1])
        s = data["spot1s"][coin]
        ser = {"start": s["start_wsec"], "last": s["last"], "hi": s["hi"], "lo": s["lo"]}
        if "qv60" in s:
            ser["qv60"] = s["qv60"]; ser["imb60"] = s["imb60"]
        eng.tf_series[coin] = ser
        eng.sec_oracle[coin] = {"start": E.TF_START + s["start_wsec"], "hi": s["hi"], "lo": s["lo"]}
    btc = eng.coins["BTCUSDT"]
    btc.oi = dict(data["oi_btc"])
    btc.oi_keys = sorted(btc.oi.keys())

    eval_start_min = eval_start_ms // 60000
    warmup_start_min = warmup_start_ms // 60000
    eval_end_min = (eval_end_ms // 60000) - 1
    eval_start_wsec = (eval_start_ms // 1000) - E.TF_START
    end_wsec = (eval_end_ms // 1000) - E.TF_START

    # Fast subsampled (::5 -> 5x faster, <0.01% diff) TF threshold precomputation
    t_tf = time.time()
    s_day, e_day = eval_start_wsec // 86400, (end_wsec - 1) // 86400
    for src in ("BTCUSDT", "ETHUSDT"):
        s = data["spot1s"][src]
        last = s["last"]; w0 = s["start_wsec"]; n = len(last)
        for W in (30, 60):
            with np.errstate(divide="ignore", invalid="ignore"):
                r = np.full(n, np.nan, dtype=np.float64)
                ok = np.isfinite(last[W:]) & np.isfinite(last[:-W]) & (last[:-W] != 0.0)
                r[W:] = np.where(ok, last[W:] / last[:-W] - 1.0, np.nan)
            for day in range(s_day, e_day + 1):
                i0 = max((day - 30) * 86400 - w0, W)
                i1 = min(day * 86400 - w0, n)
                if i1 <= i0:
                    continue
                vals = r[i0:i1:3]
                vals = vals[np.isfinite(vals)]
                if len(vals) >= 500:
                    q005, q01, q99, q995 = np.quantile(vals, [0.005, 0.01, 0.99, 0.995])
                    eng.tf_thr_pulse[(src, W, day)] = (float(q005), float(q01), float(q99), float(q995))
            del r
    s = data["spot1s"]["ETHUSDT"]
    w0 = s["start_wsec"]; imb = s["imb60"]; qv60 = s["qv60"]; n = len(imb)
    for day in range(s_day, e_day + 1):
        i0 = max((day - 30) * 86400 + 59 - w0, 0)
        i1 = min(day * 86400 - w0, n)
        if i1 <= i0:
            continue
        si = imb[i0:i1:10]; sq = qv60[i0:i1:10]
        si = si[np.isfinite(si)]; sq = sq[np.isfinite(sq)]
        if len(si) >= 1000 and len(sq) > 0:
            med = float(np.median(sq))
            if math.isfinite(med):
                q33, q67 = np.quantile(si, [1.0 / 3.0, 2.0 / 3.0])
                eng.tf_thr_imb[day] = {"q33": float(q33), "q67": float(q67), "floor": 0.5 * med}
    print(f"[build] TF thresholds computed in {time.time()-t_tf:.1f}s", flush=True)

    # 90-day warmup
    t_w = time.time()
    eng.engine_start_ms = eval_start_ms
    eng._bootstrap_active = True
    btc_cs, eth_cs = eng.coins["BTCUSDT"], eng.coins["ETHUSDT"]
    btc_map, eth_map = data["idx"]["BTCUSDT"], data["idx"]["ETHUSDT"]
    for m in range(warmup_start_min, eval_start_min):
        if m in btc_map:
            eng._ingest(btc_cs, btc_map[m][0], btc_map[m][1], write_csv=False, count_gaps=False)
        if m in eth_map:
            eng._ingest(eth_cs, eth_map[m][0], eth_map[m][1], write_csv=False, count_gaps=False)
    eng._gov_advance(eval_start_min - 1)
    eng.minute_buf.clear()
    eng.last_flushed_idx = eval_start_min - 1
    eng._v65_st()["flushed"] = eval_start_min - 1
    eng.tf_cursor = {"BTCUSDT": eval_start_wsec, "ETHUSDT": eval_start_wsec}
    eng._bootstrap_active = False
    print(f"[build] 90d warmup done in {time.time()-t_w:.1f}s", flush=True)

    # Pre-index causal TF hits
    tf_raw_hits = defaultdict(list)
    for src in ("BTCUSDT", "ETHUSDT"):
        s_dat = data["spot1s"][src]
        last = s_dat["last"]; w0 = s_dat["start_wsec"]; n = len(last)
        r_map = {}
        for W in (30, 60):
            with np.errstate(divide="ignore", invalid="ignore"):
                r = np.full(n, np.nan, dtype=np.float64)
                ok = np.isfinite(last[W:]) & np.isfinite(last[:-W]) & (last[:-W] != 0.0)
                r[W:] = np.where(ok, last[W:] / last[:-W] - 1.0, np.nan)
            r_map[W] = r
        for day in range(s_day, e_day + 1):
            ws0 = max(day * 86400, eval_start_wsec)
            ws1 = min((day + 1) * 86400, end_wsec)
            i0, i1 = ws0 - w0, ws1 - w0
            if i1 <= i0 or i0 < 0:
                continue
            t30 = eng.tf_thr_pulse.get((src, 30, day))
            t60 = eng.tf_thr_pulse.get((src, 60, day))
            mask = np.zeros(i1 - i0, dtype=bool)
            if t30 is not None:
                sl = r_map[30][i0:i1]; mask |= (sl >= t30[2]) | (sl <= t30[1])
            if t60 is not None:
                sl = r_map[60][i0:i1]; mask |= (sl >= t60[2]) | (sl <= t60[1])
            for off in np.flatnonzero(mask).tolist():
                ws = ws0 + off; idx_a = i0 + off
                for W, thr in ((30, t30), (60, t60)):
                    if thr is None or idx_a < W:
                        continue
                    rv = float(r_map[W][idx_a])
                    if not math.isfinite(rv):
                        continue
                    for qname, thi, tlo in (("q99", thr[2], thr[1]), ("q995", thr[3], thr[0])):
                        if rv >= thi:
                            k = (src, W, qname, 1)
                            if ws - eng.tf_lastkept.get(k, -10 ** 9) >= 600:
                                eng.tf_lastkept[k] = ws
                                trig_m = E.WIN_MIN0 + (ws + 1) // 60
                                tf_raw_hits[trig_m].append((ws + E.TF_START, src, W, qname, 1, ws))
                        if rv <= tlo:
                            k = (src, W, qname, -1)
                            if ws - eng.tf_lastkept.get(k, -10 ** 9) >= 600:
                                eng.tf_lastkept[k] = ws
                                trig_m = E.WIN_MIN0 + (ws + 1) // 60
                                tf_raw_hits[trig_m].append((ws + E.TF_START, src, W, qname, -1, ws))
        del r_map

    def spot_px(coin, epoch_s):
        s_d = data["spot1s"][coin]
        i = int(epoch_s) - s_d["start_epoch"]
        if 0 <= i < len(s_d["last"]):
            v = float(s_d["last"][i])
            if math.isfinite(v) and v > 0:
                return v
        return math.nan

    # Capture ALL expanded candidates BEFORE downstream filters (vol_gate, DISABLE_CELLS, cap_open_5, fast_minute_sent)!
    records = []
    batch_seq_counter = [0]

    def capture_batch(cands, m, fast_path, trigger_ms):
        if not cands or eng._bootstrap_active or m <= eng.last_flushed_idx:
            return
        expanded = []
        for c in cands:
            if c["play"].startswith(("v4_", "v65_")):
                expanded.append(c)
                continue
            for cell in E.CELLS_BY_MOTHER.get(c["play"], ()):
                cc = eng._expand_cell(c, cell)
                if cc is not None:
                    expanded.append(cc)
        if not expanded:
            return

        # Check D30 / U30 blocking without mutating flip orders (GOV_FLIP_ORDERS=false)
        d_kept = set(id(x) for x in eng._v5_govern(list(expanded), m))
        u_kept = set(id(x) for x in eng._v51_govern_u(list(expanded), m))

        batch_seq_counter[0] += 1
        bseq = batch_seq_counter[0] if fast_path else 999999999

        for c in expanded:
            play = c["play"]
            cell = E.CELL_BY_PLAY.get(play)
            if cell is None:
                continue
            coin = c["coin"]
            H = int(cell["H"])
            pr = float(cell["payout"])
            d = 1 if c["dir"] > 0 else -1

            # DVOL veto check (v4_57)
            dvol_veto = False
            if play == "v4_57":
                mk = eng.dvol_mark(coin, (m + 1) * 60)
                if mk is not None and (mk[0] >= 0.90 or mk[1] >= 0.90):
                    dvol_veto = True

            # Exact vol60 value (independent of T so Stage 2 can sweep any T!)
            _drop, _v60, _sig, _t = eng._vol_gate_drop(c)
            vol60_val = float(_v60) if _v60 is not None else math.nan

            gov_blocked = (id(c) not in d_kept) or (id(c) not in u_kept)

            if fast_path and trigger_ms is not None:
                base_s = int(trigger_ms // 1000)
                f0, f1, f2 = base_s, base_s + 1, base_s + 2
            else:
                base_s = (m + 1) * 60
                f0, f1, f2 = base_s + 1, base_s + 2, base_s + 3
            f7 = (m + 1) * 60 + 7

            Hsec = H * 60
            records.append((
                m, bseq, bool(fast_path), bool(c.get("samebar", False)),
                play, cell["cell_id"], coin, H, d, pr,
                float(c.get("gov_prio", cell["priority"])),
                int(c.get("gov_sub", cell["sub_index"])),
                float(c.get("gov_evpb", cell["evpb"])),
                float(c.get("gov_eff", cell["eff"])),
                int(c.get("entry_sec") or base_s),
                vol60_val, dvol_veto, gov_blocked,
                f0, f1, f2, f7,
                spot_px(coin, f0), spot_px(coin, f0 + Hsec),
                spot_px(coin, f1), spot_px(coin, f1 + Hsec),
                spot_px(coin, f2), spot_px(coin, f2 + Hsec),
                spot_px(coin, f7), spot_px(coin, f7 + Hsec),
            ))

    # Hook _fast_dispatch_intrabar and flush_minute to capture cleanly
    eng._fast_dispatch_intrabar = lambda cands, m, tms: capture_batch(cands, m, True, tms)

    def hooked_flush_minute(m):
        cands = eng.minute_buf.pop(m, None)
        if cands:
            capture_batch(cands, m, False, None)

    eng.flush_minute = hooked_flush_minute

    # Run eval loop
    t_ev = time.time()
    total_mins = eval_end_min - eval_start_min + 1
    coin_s = {"BTCUSDT": data["spot1s"]["BTCUSDT"], "ETHUSDT": data["spot1s"]["ETHUSDT"]}
    next_prog = eval_start_min + 43200

    for m in range(eval_start_min, eval_end_min + 1):
        sec0 = m * 60
        intrabar_ev = []
        if m in tf_raw_hits:
            for ev_s, src, W, qname, pulse, ws in tf_raw_hits[m]:
                intrabar_ev.append((ev_s, "tf", (src, W, qname, pulse, ws)))

        for cs in (btc_cs, eth_cs):
            up_lvls = [lvl for p in cs.fbk_pend.values() for (p_idx, lvl, _) in p["up"] if m - p_idx <= 10]
            dn_lvls = [lvl for p in cs.fbk_pend.values() for (p_idx, lvl, _) in p["dn"] if m - p_idx <= 10]
            if not up_lvls and not dn_lvls:
                continue
            s_dat = coin_s[cs.coin]
            i0 = sec0 - s_dat["start_epoch"]; i1 = i0 + 60
            if i0 < 0 or i1 > len(s_dat["last"]):
                continue
            hi_sl = s_dat["hi"][i0:i1]; lo_sl = s_dat["lo"][i0:i1]
            touch_offs = set()
            if up_lvls and np.any(lo_sl <= max(up_lvls)):
                for lvl in set(up_lvls):
                    hits = np.flatnonzero(lo_sl <= lvl)
                    if hits.size:
                        touch_offs.add(int(hits[0]))
            if dn_lvls and np.any(hi_sl >= min(dn_lvls)):
                for lvl in set(dn_lvls):
                    hits = np.flatnonzero(hi_sl >= lvl)
                    if hits.size:
                        touch_offs.add(int(hits[0]))
            if touch_offs:
                cl_sl = s_dat["last"][i0:i1]
                o_bar = float(cl_sl[0]) if math.isfinite(cl_sl[0]) else float(lo_sl[0])
                for off in sorted(touch_offs):
                    run_h = float(np.nanmax(hi_sl[:off + 1]))
                    run_l = float(np.nanmin(lo_sl[:off + 1]))
                    c_s = float(cl_sl[off]) if math.isfinite(cl_sl[off]) else run_l
                    intrabar_ev.append((sec0 + off, "fbk", (cs, (o_bar, run_h, run_l, c_s))))

        if intrabar_ev:
            intrabar_ev.sort(key=lambda x: x[0])
            i_ev = 0; n_ev = len(intrabar_ev)
            while i_ev < n_ev:
                ev_s, kind, payload = intrabar_ev[i_ev]
                sim_now[0] = float(ev_s) + 0.15
                if kind == "tf":
                    p_eth = spot_px("ETHUSDT", ev_s)
                    if math.isfinite(p_eth):
                        eth_cs.partial = (m, p_eth, p_eth, p_eth, p_eth)
                        eth_cs.partial_ts = sim_now[0]
                    tf_batch = []
                    while i_ev < n_ev and intrabar_ev[i_ev][0] == ev_s and intrabar_ev[i_ev][1] == "tf":
                        src, W, qname, pulse, ws = intrabar_ev[i_ev][2]
                        eng._tf_event(src, W, qname, pulse, ws,
                                      intrabar_fast=(src == "ETHUSDT"),
                                      fast_batch=tf_batch if src == "ETHUSDT" else None)
                        i_ev += 1
                    if tf_batch:
                        by_m = {}
                        for c_ in tf_batch:
                            by_m.setdefault(c_["trig_idx"], []).append(c_)
                        for mk, grp in by_m.items():
                            eng._fast_dispatch_intrabar(grp, mk, int(sim_now[0] * 1000))
                else:
                    cs, ohlc_p = payload
                    cs.partial = (m,) + ohlc_p
                    cs.partial_ts = sim_now[0]
                    eng.fbk_pending_partial(cs, m, ohlc_p)
                    i_ev += 1

        close_wall = (m + 1) * 60 + 2
        sim_now[0] = float(close_wall)
        for cs in (btc_cs, eth_cs):
            px_now = spot_px(cs.coin, close_wall)
            if math.isfinite(px_now):
                cs.partial = (m + 1, px_now, px_now, px_now, px_now)
                cs.partial_ts = sim_now[0]
        wsec_end_m = (m - E.WIN_MIN0 + 1) * 60
        eng.tf_cursor["BTCUSDT"] = wsec_end_m
        eng.tf_cursor["ETHUSDT"] = wsec_end_m
        if m in btc_map:
            eng._ingest(btc_cs, btc_map[m][0], btc_map[m][1], write_csv=False, count_gaps=True)
        if m in eth_map:
            eng._ingest(eth_cs, eth_map[m][0], eth_map[m][1], write_csv=False, count_gaps=True)
        eng._maybe_flush()

        if m >= next_prog:
            pct = (m - eval_start_min) / total_mins * 100
            print(f"[build] {pct:5.1f}% ({fmt_cst(m*60)}) | captured={len(records):,} ({time.time()-t_ev:.1f}s)", flush=True)
            next_prog += 43200

    # Save to Parquet
    cols = [
        "trig_idx", "batch_seq", "fast_path", "samebar",
        "play", "cell_id", "coin", "H", "dir", "pr",
        "prio", "sub_idx", "evpb", "eff", "entry_sec",
        "vol60", "dvol_veto", "gov_blocked",
        "f0", "f1", "f2", "f7",
        "px_in_0", "px_out_0", "px_in_1", "px_out_1",
        "px_in_2", "px_out_2", "px_in_7", "px_out_7",
    ]
    arrays = {col: [r[i] for r in records] for i, col in enumerate(cols)}
    tbl_out = pa.table(arrays)
    out_path = CACHE_DIR / f"{args.name}.parquet"
    pq.write_table(tbl_out, out_path, compression="snappy")
    shutil.rmtree(sb, ignore_errors=True)
    sz_mb = out_path.stat().st_size / 1024 / 1024
    print(f"[build] DONE in {time.time()-t_all:.1f}s -> {out_path} ({len(records):,} raw candidates, {sz_mb:.2f} MB)", flush=True)


# =====================================================================
# STAGE 2: INSTANT REPLAY ENGINE (<0.5s per backtest!)
# =====================================================================
def replay_fast(
    tbl_dict,
    start_min=None, end_min=None,
    delay="2s", slip_bps=0.0,
    fast_path_on=True, samebar_on=True,
    disable_60m=False, disabled_plays=None,
    allowed_coins=None, allowed_tenors=None,
    vol_gate_t=0.0012704515462414628,
    tier_map=None, stakes=(10.0, 20.0, 50.0),
    bankroll_u=5000.0, max_open=5,
    keep_trades=False,
):
    t0 = time.time()
    n_raw = len(tbl_dict["trig_idx"])
    disabled_plays = set(disabled_plays or ())
    if tier_map is None:
        tier_map = json.loads((LIVE_ROOT / "config" / "tier_state.json").read_text(encoding="utf-8"))["cell_tiers"]

    # Map delay mode to price/time columns
    d_key = {"0s": "0", "1s": "1", "2s": "2", "7s": "7"}[delay]
    if not fast_path_on:
        d_key = "7" if delay == "7s" else d_key
    f_col = tbl_dict[f"f{d_key}"]
    pin_col = tbl_dict[f"px_in_{d_key}"]
    pout_col = tbl_dict[f"px_out_{d_key}"]

    trig_idx = tbl_dict["trig_idx"]
    batch_seq = tbl_dict["batch_seq"]
    fast_path = tbl_dict["fast_path"]
    samebar = tbl_dict["samebar"]
    play_col = tbl_dict["play"]
    cid_col = tbl_dict["cell_id"]
    coin_col = tbl_dict["coin"]
    H_col = tbl_dict["H"]
    dir_col = tbl_dict["dir"]
    pr_col = tbl_dict["pr"]
    prio_col = tbl_dict["prio"]
    sub_col = tbl_dict["sub_idx"]
    evpb_col = tbl_dict["evpb"]
    eff_col = tbl_dict["eff"]
    esec_col = tbl_dict["entry_sec"]
    vol60_col = tbl_dict["vol60"]
    dvol_col = tbl_dict["dvol_veto"]
    gov_col = tbl_dict["gov_blocked"]

    # Group filtered indices by (trig_idx, batch_seq) in chronological order
    # When fast_path_on=False, merge all batches of minute m into one close-bar batch!
    batches = defaultdict(list)
    for i in range(n_raw):
        m = trig_idx[i]
        if start_min is not None and m < start_min:
            continue
        if end_min is not None and m >= end_min:
            continue
        if dvol_col[i] or gov_col[i]:
            continue
        if vol_gate_t is not None:
            v60 = vol60_col[i]
            if not (v60 == v60 and v60 <= vol_gate_t):
                continue
        p = play_col[i]
        if p in disabled_plays:
            continue
        H = H_col[i]
        if disable_60m and H == 60:
            continue
        if allowed_tenors is not None and H not in allowed_tenors:
            continue
        coin = coin_col[i]
        if allowed_coins is not None and coin not in allowed_coins:
            continue
        if not samebar_on and samebar[i]:
            continue
        bkey = (m, batch_seq[i] if fast_path_on else 999999999)
        batches[bkey].append(i)

    # Exact assembly + bankroll + settlement replay
    cap_heap = []
    fast_minute_sent = set()
    cash = float(bankroll_u)
    pending = []  # min-heap of (exp_s, seq, stake, pnl, tr_dict_or_none)
    peak_eq = float(bankroll_u)
    min_eq = float(bankroll_u)
    max_dd = 0.0
    max_dd_pct = 0.0
    peak_d = dd_s = dd_e = None
    insuf = 0
    seq = 0

    wins = losses = ties = 0
    staked_tot = 0.0
    pnl_tot = 0.0
    daily = defaultdict(lambda: [0, 0.0])  # day -> [n, pnl]
    by_cell = defaultdict(lambda: [0, 0, 0, 0.0, 0.0])  # play -> [n, w, l, st, pnl]
    by_coin = defaultdict(lambda: [0, 0, 0, 0.0, 0.0])
    by_tenor = defaultdict(lambda: [0, 0, 0, 0.0, 0.0])
    by_path = defaultdict(lambda: [0, 0, 0, 0.0, 0.0])
    by_month = defaultdict(lambda: [0, 0, 0, 0.0, 0.0])
    trades_out = [] if keep_trades else None
    slip_mult = slip_bps * 1e-4

    def settle_to(now_s):
        nonlocal cash, peak_eq, min_eq, max_dd, max_dd_pct, peak_d, dd_s, dd_e
        nonlocal wins, losses, ties, staked_tot, pnl_tot
        while pending and pending[0][0] <= now_s:
            exp_s, _sq, st_u, pnl, res, p, coin, H, is_fp, tr_d = heapq.heappop(pending)
            cash += st_u + pnl
            staked_tot += st_u
            pnl_tot += pnl
            if res == 1: wins += 1
            elif res == -1: losses += 1
            else: ties += 1
            eq = cash + sum(x[2] for x in pending)
            dy = day_cst_of(exp_s)
            mo = dy[:7]
            daily[dy][0] += 1; daily[dy][1] += pnl
            for bucket, bk in ((by_cell, p), (by_coin, coin), (by_tenor, f"{H}m"),
                               (by_path, "fast_intrabar" if is_fp else "close_bar"), (by_month, mo)):
                b = bucket[bk]; b[0] += 1
                if res == 1: b[1] += 1
                elif res == -1: b[2] += 1
                b[3] += st_u; b[4] += pnl
            if eq < min_eq: min_eq = eq
            if eq > peak_eq: peak_eq = eq; peak_d = dy
            dd = peak_eq - eq
            if dd > max_dd: max_dd = dd; dd_s = peak_d; dd_e = dy
            if peak_eq > 0 and dd / peak_eq > max_dd_pct: max_dd_pct = dd / peak_eq
            if keep_trades:
                tr_d["equity"] = round(eq, 2)
                trades_out.append(tr_d)

    for (m, bseq) in sorted(batches.keys()):
        idxs = batches[(m, bseq)]
        is_fast_batch = (fast_path_on and bseq < 999999999)
        by_c = {}
        for i in idxs:
            by_c.setdefault(coin_col[i], []).append(i)

        survivors = []
        for coin, g in by_c.items():
            if (coin, m) in fast_minute_sent:
                continue
            dirs = {dir_col[i] for i in g}
            if len(dirs) > 1:
                continue
            base = min(g, key=lambda i: (prio_col[i], sub_col[i], cid_col[i]))
            H0 = H_col[base]
            same = [i for i in g if H_col[i] == H0]
            win = min(same, key=lambda i: (esec_col[i], prio_col[i], sub_col[i], cid_col[i]))
            survivors.append(win)

        if not survivors:
            continue
        survivors.sort(key=lambda i: (-evpb_col[i], -eff_col[i], prio_col[i], sub_col[i], coin_col[i], cid_col[i]))

        while cap_heap and cap_heap[0] <= m:
            heapq.heappop(cap_heap)

        for i in survivors:
            if len(cap_heap) >= max_open:
                continue
            fs = int(f_col[i])
            settle_to(fs)
            pin = pin_col[i]; pout = pout_col[i]
            if not (pin == pin and pout == pout and pin > 0 and pout > 0):
                continue
            cid = cid_col[i]
            tier = int(tier_map.get(cid, 1))
            st_u = float(stakes[tier])
            if cash < st_u:
                insuf += 1
                continue
            d = int(dir_col[i]); pr = float(pr_col[i]); H = int(H_col[i])
            pin_eff = pin * (1.0 + d * slip_mult) if slip_mult else pin
            sg = d * (pout - pin_eff)
            if sg > 0: res, pnl = 1, round(pr * st_u, 2)
            elif sg == 0: res, pnl = 0, 0.0
            else: res, pnl = -1, -st_u

            cash -= st_u
            heapq.heappush(cap_heap, m + H)
            if is_fast_batch:
                fast_minute_sent.add((coin_col[i], m))
            seq += 1
            tr_d = None
            if keep_trades:
                tr_d = {
                    "play": play_col[i], "cell_id": cid, "coin": coin_col[i], "H": H,
                    "dir": "up" if d > 0 else "dn", "tier": tier, "stake_u": st_u,
                    "fast_path": bool(fast_path[i] and fast_path_on), "samebar": bool(samebar[i]),
                    "fill_cst": fmt_cst(fs), "day_cst": day_cst_of(fs + H * 60),
                    "strike": pin_eff, "settle": pout,
                    "result": "win" if res == 1 else ("tie" if res == 0 else "lose"),
                    "pnl": pnl,
                }
            heapq.heappush(pending, (fs + H * 60, seq, st_u, pnl, res, play_col[i], coin_col[i], H,
                                     bool(fast_path[i] and fast_path_on), tr_d))

    settle_to(10 ** 12)

    def fmt_bk(bk):
        return {
            k: {
                "n": v[0], "wr": round(v[1]/(v[1]+v[2])*100, 2) if (v[1]+v[2]) else 0.0,
                "staked": round(v[3], 1), "pnl": round(v[4], 1),
                "ev": round(v[4]/v[3]*100, 2) if v[3] else 0.0,
            }
            for k, v in sorted(bk.items())
        }

    curve = []
    eq_c = float(bankroll_u)
    for dy in sorted(daily):
        eq_c += daily[dy][1]
        curve.append({"d": dy, "n": daily[dy][0], "p": round(daily[dy][1], 1), "e": round(eq_c, 1)})

    n_tot = wins + losses + ties
    return {
        "elapsed_ms": round((time.time() - t0) * 1000, 1),
        "n": n_tot, "wins": wins, "losses": losses, "ties": ties,
        "wr_pct": round(wins / (wins + losses) * 100, 2) if (wins + losses) else 0.0,
        "staked_u": round(staked_tot, 1),
        "pnl_u": round(pnl_tot, 1),
        "final_eq_u": round(bankroll_u + pnl_tot, 1),
        "return_pct": round(pnl_tot / bankroll_u * 100, 2),
        "ev_pct": round(pnl_tot / staked_tot * 100, 2) if staked_tot else 0.0,
        "min_eq_u": round(min_eq, 1),
        "peak_eq_u": round(peak_eq, 1),
        "max_dd_u": round(max_dd, 1),
        "max_dd_pct": round(max_dd_pct * 100, 2),
        "dd_window": f"{dd_s} ~ {dd_e}",
        "insuf_skips": insuf,
        "profit_days": sum(1 for v in daily.values() if v[1] > 0),
        "loss_days": sum(1 for v in daily.values() if v[1] < 0),
        "by_path": fmt_bk(by_path),
        "by_coin": fmt_bk(by_coin),
        "by_tenor": fmt_bk(by_tenor),
        "by_month": fmt_bk(by_month),
        "by_cell": fmt_bk(by_cell),
        "curve": curve,
        "trades": trades_out,
    }


def load_cache(name: str):
    p = CACHE_DIR / f"{name}.parquet"
    if not p.exists():
        raise FileNotFoundError(f"Cache not found: {p}. Run `build --name {name}` first.")
    t = pq.read_table(p)
    return {col: t.column(col).to_pylist() for col in t.column_names}


def build_real_tier_map(tbl_dict, train_start_min, train_end_min, delay="2s",
                        fast_path_on=True, samebar_on=True, disable_60m=False,
                        disabled_plays=None, vol_gate_t=0.0012704515462414628,
                        min_n=15, drop_ev_cut=None):
    """Compute a walk-forward tier_map strictly from REAL fills in [train_start, train_end)."""
    res = replay_fast(
        tbl_dict, start_min=train_start_min, end_min=train_end_min,
        delay=delay, fast_path_on=fast_path_on, samebar_on=samebar_on,
        disable_60m=disable_60m, disabled_plays=disabled_plays,
        vol_gate_t=vol_gate_t, stakes=(10.0, 10.0, 10.0), bankroll_u=1e9,
    )
    sys.path.insert(0, str(LIVE_ROOT / "src"))
    import engine as E  # noqa: E402
    cid_by_play = {c["play"]: c["cell_id"] for c in E.V4_CELLS}
    old_tiers = json.loads((LIVE_ROOT / "config" / "tier_state.json").read_text(encoding="utf-8"))["cell_tiers"]
    new_tiers = dict(old_tiers)
    auto_disabled = set(disabled_plays or ())

    # Bet-count-weighted terciles on real EV (same principle as fixed_c_map / tier_state)
    scored = []
    for play, st in res["by_cell"].items():
        cid = cid_by_play.get(play)
        if not cid or st["n"] < min_n:
            continue
        scored.append((st["ev"], st["n"], play, cid))
    scored.sort(key=lambda x: x[0])
    tot_n = sum(x[1] for x in scored)
    acc = 0
    for ev, n, play, cid in scored:
        acc += n
        if drop_ev_cut is not None and ev < drop_ev_cut:
            auto_disabled.add(play)
        if ev < 0.0:
            new_tiers[cid] = 0
        elif acc <= tot_n * 0.65 and ev < 4.0:
            new_tiers[cid] = 1
        else:
            new_tiers[cid] = 2
    return new_tiers, auto_disabled, res


def replay_closed_loop(
    tbl_dict,
    start_min, end_min,
    delay="2s", slip_bps=0.0,
    samebar_on=True, disable_60m=False,
    hard_disabled=None,
    stakes=(10.0, 20.0, 50.0), bankroll_u=5000.0, max_open=5,
    # Fast layer
    vol_half_q=0.75, vol_stop_q=0.90, daily_stop_pct=0.15,
    # Slow layer (reads Medium-layer strictly causal settled shadow+live ledger)
    lookback_days=60, rebal_days=14, min_cell_n=15,
    soft_disable_ev=-3.0, revive_ev=0.5,
    # Equity ladder (Airbag edition: Fast-Down / Slow-Up hysteresis)
    equity_ladder_rungs=None,
    equity_ladder_hold_days=5.0,
    # Hysteresis percentage airbag (takes precedence over the ladder when set).
    # pct_airbag_top_pct is a PERCENT (0.8 = 0.8%); logic shared with src/dynamic_loop.py.
    pct_airbag_top_pct=None,
    pct_airbag_hold_days=3.0,
    pct_airbag_tier_ratios=(0.2, 0.4, 1.0),
    pct_airbag_sample_sec=300.0,
    pct_airbag_min_u=5,
    pct_airbag_max_u=250,
    # Optional: per-ladder-rung top_pct (len == len(equity_ladder_rungs)); the
    # 7-rung ladder then picks WHICH percentage set is active, pct_airbag sizes it.
    pct_airbag_ladder_map=None,
):
    """Strictly causal 3-layer closed-loop replay (Fast + Medium Shadow Ledger + Slow Rebalance)."""
    t0 = time.time()
    ledger_start_min = start_min - lookback_days * 1440
    hard_disabled = set(hard_disabled if hard_disabled is not None else {"v4_56"})
    d_key = {"0s": "0", "1s": "1", "2s": "2", "7s": "7"}[delay]
    f_col = tbl_dict[f"f{d_key}"]
    pin_col = tbl_dict[f"px_in_{d_key}"]
    pout_col = tbl_dict[f"px_out_{d_key}"]
    trig_idx = tbl_dict["trig_idx"]; batch_seq = tbl_dict["batch_seq"]
    samebar = tbl_dict["samebar"]; fast_path = tbl_dict["fast_path"]
    play_col = tbl_dict["play"]; cid_col = tbl_dict["cell_id"]
    coin_col = tbl_dict["coin"]; H_col = tbl_dict["H"]
    dir_col = tbl_dict["dir"]; pr_col = tbl_dict["pr"]
    prio_col = tbl_dict["prio"]; sub_col = tbl_dict["sub_idx"]
    evpb_col = tbl_dict["evpb"]; eff_col = tbl_dict["eff"]
    esec_col = tbl_dict["entry_sec"]; vol60_col = tbl_dict["vol60"]
    dvol_col = tbl_dict["dvol_veto"]; gov_col = tbl_dict["gov_blocked"]

    cur_tiers = dict(json.loads((LIVE_ROOT / "config" / "tier_state.json").read_text(encoding="utf-8"))["cell_tiers"])
    soft_disabled = set()
    vol_stop_T = 0.0012704515462414628
    vol_half_T = 0.00095

    batches = defaultdict(list)
    for i in range(len(trig_idx)):
        m = trig_idx[i]
        if m < ledger_start_min or m >= end_min:
            continue
        if dvol_col[i] or gov_col[i]:
            continue
        if play_col[i] in hard_disabled:
            continue
        if disable_60m and H_col[i] == 60:
            continue
        if not samebar_on and samebar[i]:
            continue
        batches[(m, batch_seq[i])].append(i)

    ledger = []
    vol_hist = []
    pending_shadow = []
    cap_heap = []
    fast_minute_sent = set()
    cash = float(bankroll_u)
    pending_live = []
    peak_eq = min_eq = float(bankroll_u)
    max_dd = max_dd_pct = 0.0
    peak_d = dd_s = dd_e = None
    daily = defaultdict(lambda: [0, 0.0])
    daily_halted = set()
    by_month = defaultdict(lambda: [0, 0, 0, 0.0, 0.0])
    by_coin = defaultdict(lambda: [0, 0, 0, 0.0, 0.0])
    by_tenor = defaultdict(lambda: [0, 0, 0, 0.0, 0.0])
    by_path = defaultdict(lambda: [0, 0, 0, 0.0, 0.0])
    by_cell = defaultdict(lambda: [0, 0, 0, 0.0, 0.0])
    wins = losses = ties = insuf = half_cnt = rebal_cnt = 0
    staked_tot = pnl_tot = 0.0
    last_rebal_day = None
    seq = 0
    slip_mult = slip_bps * 1e-4

    # Equity ladder state (Airbag Fast-Down / Slow-Up, identical to src/dynamic_loop.py)
    eq_lvl = None
    up_since_s = None
    ladder_shifts = 0
    _hold_sec = max(0.0, float(equity_ladder_hold_days or 0.0)) * 86400.0
    if equity_ladder_rungs:
        eq_lvl = 0
        for _idx in range(1, len(equity_ladder_rungs)):
            _up = equity_ladder_rungs[_idx].get("up_u")
            if _up is not None and float(bankroll_u) >= float(_up):
                eq_lvl = _idx
            else:
                break

    # pct_airbag state (exactly the same step/stake functions as live)
    pct_on = pct_airbag_top_pct is not None
    pct_st = None
    pct_shifts = 0
    pct_min_anchor = None
    if pct_on:
        sys.path.insert(0, str(LIVE_ROOT / "src"))
        from dynamic_loop import pct_airbag_new_state, pct_airbag_stakes, pct_airbag_step  # noqa: E402
        _pct_hold_sec = max(0.0, float(pct_airbag_hold_days)) * 86400.0
        pct_st = pct_airbag_new_state()
        _pct_args = (float(pct_airbag_top_pct), tuple(pct_airbag_tier_ratios),
                     int(pct_airbag_min_u), int(pct_airbag_max_u))
        pct_airbag_step(pct_st, float(bankroll_u), start_min * 60, _pct_hold_sec,
                        float(pct_airbag_sample_sec))
        pct_min_anchor = float(bankroll_u)

    def _update_pct(eq_now, now_s):
        nonlocal pct_shifts, pct_min_anchor
        if not pct_on:
            return
        prev = pct_st["anchor_eq"]
        prev_st = pct_airbag_stakes(prev, *_pct_args) if prev is not None else None
        pct_airbag_step(pct_st, eq_now, now_s, _pct_hold_sec, float(pct_airbag_sample_sec))
        a = pct_st["anchor_eq"]
        if pct_min_anchor is None or a < pct_min_anchor:
            pct_min_anchor = a
        if prev_st is not None and pct_airbag_stakes(a, *_pct_args) != prev_st:
            pct_shifts += 1

    def _update_eq_ladder(eq_now, now_s):
        nonlocal eq_lvl, up_since_s, ladder_shifts
        if not equity_ladder_rungs or eq_lvl is None:
            return
        prev = eq_lvl
        # Fast DOWN (immediate airbag protection)
        if eq_lvl > 0 and equity_ladder_rungs[eq_lvl].get("down_u") is not None \
                and eq_now < float(equity_ladder_rungs[eq_lvl]["down_u"]):
            while eq_lvl > 0 and equity_ladder_rungs[eq_lvl].get("down_u") is not None \
                    and eq_now < float(equity_ladder_rungs[eq_lvl]["down_u"]):
                eq_lvl -= 1
            up_since_s = None
        # Slow UP (must hold >= next rung up_u for _hold_sec)
        elif eq_lvl + 1 < len(equity_ladder_rungs):
            _nxt_up = equity_ladder_rungs[eq_lvl + 1].get("up_u")
            if _nxt_up is not None and eq_now >= float(_nxt_up):
                if _hold_sec <= 0.0:
                    while eq_lvl + 1 < len(equity_ladder_rungs):
                        _u = equity_ladder_rungs[eq_lvl + 1].get("up_u")
                        if _u is not None and eq_now >= float(_u):
                            eq_lvl += 1
                        else:
                            break
                elif up_since_s is None:
                    up_since_s = now_s
                elif (now_s - up_since_s) >= _hold_sec:
                    eq_lvl += 1
                    up_since_s = None
            else:
                up_since_s = None
        else:
            up_since_s = None
        if eq_lvl != prev:
            ladder_shifts += 1

    def settle_all(now_s):
        nonlocal cash, peak_eq, min_eq, max_dd, max_dd_pct, peak_d, dd_s, dd_e
        nonlocal wins, losses, ties, staked_tot, pnl_tot
        while pending_shadow and pending_shadow[0][0] <= now_s:
            es, _, p, cid, upnl, v60 = heapq.heappop(pending_shadow)
            ledger.append((es, p, cid, upnl, v60))
        while pending_live and pending_live[0][0] <= now_s:
            es, _, st_u, pnl, res, p, coin, H, is_fp = heapq.heappop(pending_live)
            cash += st_u + pnl
            staked_tot += st_u; pnl_tot += pnl
            if res == 1: wins += 1
            elif res == -1: losses += 1
            else: ties += 1
            dy = day_cst_of(es); mo = dy[:7]
            daily[dy][0] += 1; daily[dy][1] += pnl
            for bk, key in ((by_month, mo), (by_coin, coin), (by_tenor, f"{H}m"),
                            (by_path, "fast_intrabar" if is_fp else "close_bar"), (by_cell, p)):
                b = bk[key]; b[0] += 1
                if res == 1: b[1] += 1
                elif res == -1: b[2] += 1
                b[3] += st_u; b[4] += pnl
            eq = cash + sum(x[2] for x in pending_live)
            if eq < min_eq: min_eq = eq
            if eq > peak_eq: peak_eq = eq; peak_d = dy
            dd = peak_eq - eq
            if dd > max_dd: max_dd = dd; dd_s = peak_d; dd_e = dy
            if peak_eq > 0 and dd / peak_eq > max_dd_pct: max_dd_pct = dd / peak_eq
            if daily_stop_pct is not None and daily[dy][1] <= -daily_stop_pct * max(bankroll_u, eq):
                daily_halted.add(dy)
            _update_eq_ladder(eq, es)
            _update_pct(eq, es)

    def run_slow(now_s):
        nonlocal vol_stop_T, vol_half_T, rebal_cnt
        cut_s = now_s - lookback_days * 86400
        # Prune & compute vol quantiles on UNFILTERED vol_hist (strictly causal, zero truncation ratchet!)
        if vol_hist and vol_hist[0][0] < cut_s - 7 * 86400:
            vol_hist[:] = [x for x in vol_hist if x[0] >= cut_s]
        vols = [v for (ts, v) in vol_hist if ts >= cut_s]
        if len(vols) >= 200:
            arr = np.array(vols, dtype=np.float64)
            vol_half_T = float(np.quantile(arr, vol_half_q))
            vol_stop_T = float(np.quantile(arr, vol_stop_q))
        by_c = defaultdict(lambda: [0, 0.0, None])
        for (es, p, cid, upnl, _v60) in ledger:
            if es < cut_s:
                continue
            b = by_c[p]; b[0] += 1; b[1] += upnl; b[2] = cid
        scored = []
        for p, (n, su, cid) in by_c.items():
            if n < min_cell_n:
                continue
            ev = (su / n) * 100.0
            scored.append((ev, n, p, cid))
            if p in soft_disabled:
                if ev >= revive_ev:
                    soft_disabled.discard(p)
            else:
                if soft_disable_ev is not None and ev < soft_disable_ev:
                    soft_disabled.add(p)
        scored.sort(key=lambda x: x[0])
        tot_n = sum(x[1] for x in scored)
        acc = 0
        for ev, n, p, cid in scored:
            acc += n
            cur_tiers[cid] = 0 if ev < 0.0 else (1 if acc <= tot_n * 0.65 and ev < 4.0 else 2)
        rebal_cnt += 1

    for (m, bseq) in sorted(batches.keys()):
        now_s = (m + 1) * 60
        settle_all(now_s)
        day_ord = (now_s + 8 * 3600) // 86400
        if m >= start_min and (last_rebal_day is None or day_ord - last_rebal_day >= rebal_days):
            run_slow(now_s)
            last_rebal_day = day_ord

        idxs = batches[(m, bseq)]
        is_fp = (bseq < 999999999)

        # Medium-layer shadow ledger:
        #   - Record UNFILTERED vol60 for causal quantile computation (never ratchet on already-truncated vols!)
        #   - Record ALL vol-eligible signals (including soft-disabled!) for shadow EV & revival tracking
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
                if p in seen: continue
                seen.add(p)
                pin, pout = pin_col[i], pout_col[i]
                if not (pin == pin and pout == pout and pin > 0 and pout > 0): continue
                d = int(dir_col[i]); pr = float(pr_col[i]); H = int(H_col[i]); fs = int(f_col[i])
                pin_eff = pin * (1.0 + d * slip_mult) if slip_mult else pin
                sg = d * (pout - pin_eff)
                upnl = pr if sg > 0 else (0.0 if sg == 0 else -1.0)
                seq += 1
                heapq.heappush(pending_shadow, (fs + H * 60, seq, p, cid_col[i], upnl, vol60_col[i]))

        if m < start_min:
            continue
        if day_cst_of(now_s) in daily_halted:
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
        surv.sort(key=lambda i: (-evpb_col[i], -eff_col[i], prio_col[i], sub_col[i], coin_col[i], cid_col[i]))
        while cap_heap and cap_heap[0] <= m:
            heapq.heappop(cap_heap)
        for i in surv:
            if len(cap_heap) >= max_open:
                continue
            fs = int(f_col[i])
            settle_all(fs)
            pin, pout = pin_col[i], pout_col[i]
            if not (pin == pin and pout == pout and pin > 0 and pout > 0):
                continue
            if pct_on:
                _update_pct(cash + sum(x[2] for x in pending_live), fs)
                if pct_airbag_ladder_map and eq_lvl is not None:
                    _top = float(pct_airbag_ladder_map[eq_lvl])
                    active_stakes = pct_airbag_stakes(pct_st["anchor_eq"], _top, *_pct_args[1:])
                else:
                    active_stakes = pct_airbag_stakes(pct_st["anchor_eq"], *_pct_args)
            elif equity_ladder_rungs and eq_lvl is not None:
                active_stakes = equity_ladder_rungs[eq_lvl]["stakes_u"]
            else:
                active_stakes = stakes
            st_u = float(active_stakes[int(cur_tiers.get(cid_col[i], 1))])
            if vol60_col[i] > vol_half_T:
                st_u = float(max(5, int(st_u) // 2))
                half_cnt += 1
            if cash < st_u:
                insuf += 1
                continue
            d = int(dir_col[i]); pr = float(pr_col[i]); H = int(H_col[i])
            pin_eff = pin * (1.0 + d * slip_mult) if slip_mult else pin
            sg = d * (pout - pin_eff)
            res, pnl = (1, round(pr * st_u, 2)) if sg > 0 else ((0, 0.0) if sg == 0 else (-1, -st_u))
            cash -= st_u
            heapq.heappush(cap_heap, m + H)
            if is_fp:
                fast_minute_sent.add((coin_col[i], m))
            seq += 1
            heapq.heappush(pending_live, (fs + H * 60, seq, st_u, pnl, res, play_col[i], coin_col[i], H, bool(fast_path[i])))

    settle_all(10 ** 12)

    def fmt_bk(bk):
        return {
            k: {
                "n": v[0], "wr": round(v[1]/(v[1]+v[2])*100, 2) if (v[1]+v[2]) else 0.0,
                "staked": round(v[3], 1), "pnl": round(v[4], 1),
                "ev": round(v[4]/v[3]*100, 2) if v[3] else 0.0,
            }
            for k, v in sorted(bk.items())
        }

    curve = []
    eq_c = float(bankroll_u)
    for dy in sorted(daily):
        eq_c += daily[dy][1]
        curve.append({"d": dy, "n": daily[dy][0], "p": round(daily[dy][1], 1), "e": round(eq_c, 1)})

    n_tot = wins + losses + ties
    return {
        "elapsed_ms": round((time.time() - t0) * 1000, 1),
        "n": n_tot, "wins": wins, "losses": losses, "ties": ties,
        "wr_pct": round(wins / (wins + losses) * 100, 2) if (wins + losses) else 0.0,
        "staked_u": round(staked_tot, 1), "pnl_u": round(pnl_tot, 1),
        "final_eq_u": round(bankroll_u + pnl_tot, 1),
        "return_pct": round(pnl_tot / bankroll_u * 100, 2),
        "ev_pct": round(pnl_tot / staked_tot * 100, 2) if staked_tot else 0.0,
        "min_eq_u": round(min_eq, 1), "peak_eq_u": round(peak_eq, 1),
        "max_dd_u": round(max_dd, 1), "max_dd_pct": round(max_dd_pct * 100, 2),
        "dd_window": f"{dd_s} ~ {dd_e}", "insuf_skips": insuf,
        "half_stake_orders": half_cnt, "halted_days": len(daily_halted),
        "rebalances": rebal_cnt, "end_soft_disabled": sorted(soft_disabled),
        "ladder_shifts": ladder_shifts,
        "pct_airbag": ({
            "top_pct": float(pct_airbag_top_pct), "hold_days": float(pct_airbag_hold_days),
            "end_anchor_eq": round(float(pct_st["anchor_eq"]), 1) if pct_st["anchor_eq"] is not None else None,
            "min_anchor_eq": round(float(pct_min_anchor), 1) if pct_min_anchor is not None else None,
            "end_stakes_u": pct_airbag_stakes(pct_st["anchor_eq"], *_pct_args),
            "stake_shifts": pct_shifts,
        } if pct_on else None),
        "end_ladder_rung": equity_ladder_rungs[eq_lvl]["name"] if (equity_ladder_rungs and eq_lvl is not None) else None,
        "profit_days": sum(1 for v in daily.values() if v[1] > 0),
        "loss_days": sum(1 for v in daily.values() if v[1] < 0),
        "by_path": fmt_bk(by_path), "by_coin": fmt_bk(by_coin),
        "by_tenor": fmt_bk(by_tenor), "by_month": fmt_bk(by_month),
        "by_cell": fmt_bk(by_cell), "curve": curve,
    }


def cmd_run(args):
    tbl_dict = load_cache(args.cache)
    s_min = parse_cst_ms(args.date_from) // 60000 if args.date_from else None
    e_min = (parse_cst_ms(args.date_to, end_of_day=True) // 60000) + 1 if args.date_to else None

    if args.disable is not None:
        disabled = {x.strip() for x in args.disable.split(",") if x.strip()}
    else:
        dc = LIVE_ROOT / "config" / "DISABLE_CELLS"
        disabled = {ln.strip() for ln in dc.read_text(encoding="utf-8").splitlines()
                    if ln.strip() and not ln.strip().startswith("#")} if dc.exists() else set()

    stakes = tuple(float(x) for x in args.stakes.split(","))
    vol_t = None if args.vol_gate.lower() == "off" else float(args.vol_gate)
    coins = set(args.coins.split(",")) if args.coins else None
    tenors = {int(x) for x in args.tenors.split(",")} if args.tenors else None
    tier_map = json.loads(Path(args.tiers).read_text(encoding="utf-8"))["cell_tiers"] if args.tiers else None

    if args.retier_train:
        ts_s, te_s = args.retier_train.split(":")
        tier_map, disabled, tr_res = build_real_tier_map(
            tbl_dict, parse_cst_ms(ts_s) // 60000, parse_cst_ms(te_s, end_of_day=True) // 60000 + 1,
            delay=args.delay, fast_path_on=(args.fast_path == "on"),
            samebar_on=(args.samebar == "on"), disable_60m=args.disable_60m,
            disabled_plays=disabled, vol_gate_t=vol_t,
            drop_ev_cut=args.drop_ev_below,
        )
        print(f"[retier] trained on {ts_s}..{te_s} (n={tr_res['n']}, auto_disabled={len(disabled)})")

    use_closed_loop = not args.static
    if use_closed_loop:
        if s_min is None or e_min is None:
            raise ValueError("3-layer closed-loop replay (default) requires --from and --to")
        ladder_rungs = None
        ladder_hold = 5.0
        if args.pct_airbag is not None and not (0.0 < args.pct_airbag <= 1.0):
            raise ValueError("--pct-airbag must be in (0, 1.0] percent (Kelly red line)")
        pct_map = None
        if args.pct_ladder_map:
            pct_map = [float(x) for x in args.pct_ladder_map.split(",")]
            if not all(0.0 < x <= 1.0 for x in pct_map):
                raise ValueError("--pct-ladder-map values must be in (0, 1.0]")
            if args.pct_airbag is None:
                args.pct_airbag = pct_map[0]
            args.equity_ladder = True
        if args.equity_ladder:
            sys.path.insert(0, str(LIVE_ROOT / "src"))
            from dynamic_loop import DEFAULT_EQUITY_LADDER  # noqa: E402
            ladder_rungs = DEFAULT_EQUITY_LADDER["rungs"]
            ladder_hold = float(DEFAULT_EQUITY_LADDER.get("up_hold_days", 5.0))
        res = replay_closed_loop(
            tbl_dict, start_min=s_min, end_min=e_min,
            delay=args.delay, slip_bps=args.slip_bps,
            samebar_on=(args.samebar == "on"),
            disable_60m=args.disable_60m,
            hard_disabled=disabled,
            stakes=stakes, bankroll_u=args.bankroll,
            vol_half_q=args.vol_half_q, vol_stop_q=args.vol_stop_q,
            daily_stop_pct=args.daily_stop_pct,
            lookback_days=args.lookback_days, rebal_days=args.rebal_days,
            soft_disable_ev=args.soft_disable_ev, revive_ev=args.revive_ev,
            equity_ladder_rungs=ladder_rungs,
            equity_ladder_hold_days=ladder_hold,
            pct_airbag_top_pct=args.pct_airbag,
            pct_airbag_hold_days=args.pct_hold_days,
            pct_airbag_ladder_map=pct_map,
        )
        _ltag = f" | ladder={res['end_ladder_rung']}({res['ladder_shifts']} shifts)" if args.equity_ladder else ""
        if res.get("pct_airbag"):
            _p = res["pct_airbag"]
            _ltag = (f" | pct_airbag={_p['top_pct']}% anchor_end={_p['end_anchor_eq']}U "
                     f"anchor_min={_p['min_anchor_eq']}U stakes_end={_p['end_stakes_u']} "
                     f"({_p['stake_shifts']} stake shifts)")
        print(f"\n[3-LAYER CLOSED-LOOP in {res['elapsed_ms']} ms] "
              f"n={res['n']} | WR={res['wr_pct']}% | PnL={res['pnl_u']:+.1f}U ({res['return_pct']:+.1f}%) | "
              f"Final={res['final_eq_u']:.1f}U | Min={res['min_eq_u']:.1f}U | "
              f"MaxDD={res['max_dd_u']:.1f}U ({res['max_dd_pct']}%) [{res['dd_window']}] | "
              f"EV={res['ev_pct']:+.2f}% | halts={res['halted_days']}d | rebal={res['rebalances']} | soft_off={len(res['end_soft_disabled'])}{_ltag}")
    else:
        res = replay_fast(
            tbl_dict, start_min=s_min, end_min=e_min,
            delay=args.delay, slip_bps=args.slip_bps,
            fast_path_on=(args.fast_path == "on"),
            samebar_on=(args.samebar == "on"),
            disable_60m=args.disable_60m,
            disabled_plays=disabled,
            allowed_coins=coins, allowed_tenors=tenors,
            vol_gate_t=vol_t, tier_map=tier_map, stakes=stakes,
            bankroll_u=args.bankroll,
        )
        print(f"\n[FAST REPLAY in {res['elapsed_ms']} ms] "
              f"n={res['n']} | WR={res['wr_pct']}% | PnL={res['pnl_u']:+.1f}U ({res['return_pct']:+.1f}%) | "
              f"Final={res['final_eq_u']:.1f}U | Min={res['min_eq_u']:.1f}U | "
              f"MaxDD={res['max_dd_u']:.1f}U ({res['max_dd_pct']}%) [{res['dd_window']}] | EV={res['ev_pct']:+.2f}%")
    print("  By Path :", res["by_path"])
    print("  By Coin :", res["by_coin"])
    print("  By Tenor:", res["by_tenor"])
    print("  By Month:")
    for mo, v in res["by_month"].items():
        print(f"    {mo}: n={v['n']:4d} WR={v['wr']:5.2f}% PnL={v['pnl']:+8.1f}U EV={v['ev']:+5.2f}%")
    if args.by_cell:
        print("\n  Top/Bottom Cells:")
        items = sorted(res["by_cell"].items(), key=lambda x: x[1]["pnl"])
        for p, v in items[:8] + items[-8:]:
            print(f"    {p:6s}: n={v['n']:4d} WR={v['wr']:5.2f}% PnL={v['pnl']:+8.1f}U EV={v['ev']:+5.2f}%")


def main():
    ap = argparse.ArgumentParser(description="Two-stage fast backtester for event-engine-a90-live")
    sp = ap.add_subparsers(dest="cmd", required=True)

    b = sp.add_parser("build", help="Stage 1: build Parquet signal cache using real src/engine.py")
    b.add_argument("--start", required=True, help="Start date CST (YYYY-MM-DD or 'YYYY-MM-DD HH:MM')")
    b.add_argument("--end", required=True, help="End date CST (YYYY-MM-DD or 'YYYY-MM-DD HH:MM')")
    b.add_argument("--name", required=True, help="Cache name (saved to tools/.cache/<name>.parquet)")
    b.set_defaults(func=cmd_build)

    r = sp.add_parser("run", help="Stage 2: instant (<0.5s) replay from Parquet cache")
    r.add_argument("--cache", required=True, help="Cache name built by Stage 1")
    r.add_argument("--from", dest="date_from", default=None, help="Filter start CST")
    r.add_argument("--to", dest="date_to", default=None, help="Filter end CST")
    r.add_argument("--delay", choices=("0s", "1s", "2s", "7s"), default="2s",
                   help="Latency model: default '2s' = fast_path +2s / close +3s (Tokyo ~0.3s + Binance +1s strike lock)")
    r.add_argument("--slip-bps", type=float, default=0.0, help="Adverse entry spread in bps")
    r.add_argument("--fast-path", choices=("on", "off"), default="on")
    r.add_argument("--samebar", choices=("on", "off"), default="on")
    r.add_argument("--disable-60m", action="store_true")
    r.add_argument("--disable", default=None, help="Comma-separated play list (default: config/DISABLE_CELLS)")
    r.add_argument("--coins", default=None, help="e.g. ETHUSDT or BTCUSDT,ETHUSDT")
    r.add_argument("--tenors", default=None, help="e.g. 10,30")
    r.add_argument("--stakes", default="10,20,50", help="Tier 0,1,2 stakes")
    r.add_argument("--bankroll", type=float, default=5000.0)
    r.add_argument("--vol-gate", default="0.0012704515462414628", help="a90 vol gate T or 'off'")
    r.add_argument("--tiers", default=None, help="Custom tier_state.json path")
    r.add_argument("--retier-train", default=None, help="Walk-forward train window YYYY-MM-DD:YYYY-MM-DD")
    r.add_argument("--drop-ev-below", type=float, default=None, help="Auto-disable cells with train EV%% < cut")
    r.add_argument("--closed-loop", action="store_true", default=True, help="3-layer causal closed-loop simulation (DEFAULT)")
    r.add_argument("--static", action="store_true", help="Legacy static replay without 3-layer dynamic closed-loop")
    r.add_argument("--lookback-days", type=int, default=60)
    r.add_argument("--rebal-days", type=int, default=14)
    r.add_argument("--vol-half-q", type=float, default=0.75)
    r.add_argument("--vol-stop-q", type=float, default=0.90)
    r.add_argument("--daily-stop-pct", type=float, default=0.15)
    r.add_argument("--soft-disable-ev", type=float, default=-3.0)
    r.add_argument("--revive-ev", type=float, default=0.5)
    r.add_argument("--equity-ladder", action="store_true",
                   help="Enable Scheme-1 6-rung wallet-equity hysteresis stake ladder")
    r.add_argument("--pct-airbag", type=float, default=None, metavar="TOP_PCT",
                   help="Hysteresis percentage airbag: top-tier stake = TOP_PCT%% of anchor equity "
                        "(tiers 0.2/0.4/1.0 x, clamp 5..250U; 0 < TOP_PCT <= 1.0). Overrides --equity-ladder")
    r.add_argument("--pct-hold-days", type=float, default=3.0,
                   help="pct_airbag slow-up window: rolling N-day minimum equity (default 3)")
    r.add_argument("--pct-ladder-map", default=None,
                   help="Comma list of top_pct per 7-rung ladder level, e.g. 0.5,0.5,0.5,0.8,0.8,1.0,1.0 "
                        "(ladder picks the percentage set; implies --equity-ladder)")
    r.add_argument("--by-cell", action="store_true")
    r.set_defaults(func=cmd_run)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
