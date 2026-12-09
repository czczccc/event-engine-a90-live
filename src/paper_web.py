#!/usr/bin/env python3
"""
Ultra-lightweight pure-stdlib Read-Only Web Dashboard for event-engine-a90-paper.
Listens on 127.0.0.1:18098 (proxied by Nginx at https://paper.czczccc.space).
Memory footprint: ~15 MB RSS. Zero mutations to engine state.
"""
import glob
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNTIME_DIR = os.path.join(BASE, "runtime")
LOGS_DIR = os.path.join(BASE, "logs")
CONFIG_PATH = os.path.join(BASE, "config", "config.json")
CST = timezone(timedelta(hours=8))

HOST = os.environ.get("PAPER_WEB_HOST", "127.0.0.1")
PORT = int(os.environ.get("PAPER_WEB_PORT", "18098"))


def _read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _service_active(name):
    try:
        out = subprocess.check_output(
            ["systemctl", "is-active", name], stderr=subprocess.DEVNULL, timeout=2
        ).decode().strip()
        return out
    except Exception:
        return "unknown"


def _fmt_cst(ts):
    if not ts:
        return "-"
    return datetime.fromtimestamp(float(ts), CST).strftime("%m-%d %H:%M:%S")


def _fmt_iso_cst(iso_str, fmt="%m-%d %H:%M:%S"):
    if not iso_str:
        return "-"
    try:
        s = str(iso_str).strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(CST).strftime(fmt)
    except Exception:
        return str(iso_str)[:19]


def _load_recent_journal(max_files=7):
    files = sorted(glob.glob(os.path.join(LOGS_DIR, "journal-*.jsonl")))[-max_files:]
    settles = []
    fills = []
    shifts = []
    for fp in files:
        try:
            with open(fp, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        r = json.loads(line)
                    except Exception:
                        continue
                    t = r.get("type")
                    if t == "SETTLE" and r.get("mode") == "paper":
                        settles.append(r)
                    elif t == "PAPER_FILL":
                        fills.append(r)
                    elif t == "EQUITY_LADDER_SHIFT":
                        shifts.append(r)
        except Exception:
            continue
    return settles, fills, shifts


def build_snapshot():
    now = time.time()
    cfg = _read_json(CONFIG_PATH, {}) or {}
    wallet = _read_json(os.path.join(RUNTIME_DIR, "paper_wallet.json"), {}) or {}
    state = _read_json(os.path.join(RUNTIME_DIR, "state.json"), {}) or {}
    dyn = _read_json(os.path.join(RUNTIME_DIR, "dynamic_state.json"), {}) or {}
    settles, fills, shifts = _load_recent_journal(max_files=14)

    pending_raw = state.get("pending") or []
    open_orders = []
    in_flight_u = 0.0
    for o in pending_raw:
        if not o.get("paper_sim") and o.get("mode") != "paper":
            continue
        st_u = float(o.get("stake_u", 0.0))
        in_flight_u += st_u
        exp_ts = o.get("paper_expiry_ts") or ((o.get("trig_idx", 0) + o.get("H", 10)) * 60)
        rem = max(0, int(float(exp_ts) - now))
        open_orders.append({
            "coin": o.get("coin"),
            "play": o.get("play"),
            "H": o.get("H"),
            "dir": "UP" if int(o.get("dir", 1)) > 0 else "DN",
            "stake_u": st_u,
            "strike": round(float(o.get("strike") or 0.0), 4),
            "pending_fill": bool(o.get("paper_pending_fill", False)),
            "drift_bps": o.get("paper_drift_bps"),
            "rem_sec": rem,
            "exp_cst": _fmt_cst(exp_ts),
        })

    cash_u = float(wallet.get("cash_u", 4000.0))
    init_u = float(wallet.get("initial_u", 4000.0))
    equity_u = round(cash_u + in_flight_u, 2)
    pnl_u = round(float(wallet.get("pnl_u", equity_u - init_u)), 2)
    ret_pct = round((equity_u - init_u) / init_u * 100.0, 2) if init_u > 0 else 0.0
    w = int(wallet.get("wins", 0))
    l = int(wallet.get("losses", 0))
    t = int(wallet.get("ties", 0))
    wr_pct = round(w / (w + l) * 100.0, 2) if (w + l) > 0 else 0.0
    staked_u = float(wallet.get("staked_u", 0.0))
    ev_pct = round(pnl_u / staked_u * 100.0, 2) if staked_u > 0 else 0.0
    dn = int(wallet.get("drift_n", 0))
    avg_drift_bps = round(float(wallet.get("drift_bps_sum", 0.0)) / dn, 3) if dn > 0 else 0.0

    # Airbag equity ladder status
    el_cfg = (cfg.get("dynamic_loop") or {}).get("equity_ladder") or {}
    rungs = el_cfg.get("rungs") or []
    cur_lvl = dyn.get("equity_ladder_level")
    if cur_lvl is None and rungs:
        cur_lvl = 0
        for idx in range(1, len(rungs)):
            if rungs[idx].get("up_u") is not None and equity_u >= float(rungs[idx]["up_u"]):
                cur_lvl = idx
            else:
                break
    cur_rung = rungs[cur_lvl] if (cur_lvl is not None and 0 <= cur_lvl < len(rungs)) else None
    up_since = dyn.get("equity_ladder_up_since_ts")
    hold_days = float(el_cfg.get("up_hold_days", 5.0))
    hold_progress_pct = None
    if up_since is not None and hold_days > 0:
        hold_progress_pct = round(min(100.0, max(0.0, (now - float(up_since)) / (hold_days * 86400.0) * 100.0)), 1)

    # Hysteresis percentage airbag (pct_airbag) status; takes precedence over
    # the 7-rung ladder in the engine when enabled.
    pct = None
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from dynamic_loop import _parse_pct_airbag, pct_airbag_stakes, pct_airbag_window_min
        dl_blk = cfg.get("dynamic_loop") or {}
        pa = _parse_pct_airbag(dl_blk.get("pct_airbag"))
        if pa.get("enabled") and dl_blk.get("enabled", True):
            pst = dyn.get("pct_airbag") or {}
            anchor = pst.get("anchor_eq")
            top = float(pa["top_pct"])
            lvl_name = None
            ltp = pa.get("ladder_top_pcts")
            if ltp and el_cfg.get("enabled") and len(rungs) == len(ltp) and cur_lvl is not None:
                top = float(ltp[cur_lvl])
                lvl_name = rungs[cur_lvl].get("name")
            hold_sec = float(pa["up_hold_days"]) * 86400.0
            wmin = pct_airbag_window_min(pst, now, hold_sec)
            started = pst.get("started_ts")
            observed_days = ((now - float(started)) / 86400.0) if started is not None else 0.0
            pct = {
                "top_pct": top,
                "ladder_rung": lvl_name,
                "tier_pcts": [round(top * r, 3) for r in pa["tier_ratios"]],
                "anchor_eq": None if anchor is None else round(float(anchor), 2),
                "stakes_u": pct_airbag_stakes(anchor, top, pa["tier_ratios"],
                                              pa["min_stake_u"], pa["max_stake_u"]),
                "half_stakes_u": [max(5, int(x) // 2) for x in pct_airbag_stakes(
                    anchor, top, pa["tier_ratios"], pa["min_stake_u"], pa["max_stake_u"])],
                "window_min_eq": None if wmin is None else round(wmin, 2),
                "up_hold_days": pa["up_hold_days"],
                "hold_progress_pct": round(min(100.0, max(0.0, observed_days / pa["up_hold_days"] * 100.0)), 1)
                if pa["up_hold_days"] > 0 else 100.0,
                "will_raise": bool(wmin is not None and anchor is not None and wmin > float(anchor)
                                   and observed_days >= pa["up_hold_days"]),
                "min_stake_u": pa["min_stake_u"], "max_stake_u": pa["max_stake_u"],
            }
    except Exception:
        pct = None

    # Equity curve points from settled trades
    curve = [{"t": _fmt_iso_cst(wallet.get("started_at"), "%m-%d %H:%M"), "eq": init_u}]
    for s in settles[-200:]:
        if s.get("paper_eq_u") is not None:
            curve.append({
                "t": _fmt_iso_cst(s.get("ts_utc"), "%m-%d %H:%M"),
                "eq": float(s["paper_eq_u"]),
            })
    if len(curve) == 1 or curve[-1]["eq"] != equity_u:
        curve.append({"t": datetime.fromtimestamp(now, CST).strftime("%m-%d %H:%M"), "eq": equity_u})

    # Recent settled trades (newest first)
    recent_trades = []
    for s in reversed(settles[-50:]):
        recent_trades.append({
            "time_cst": _fmt_cst(s.get("ts")) if s.get("ts") else _fmt_iso_cst(s.get("ts_utc")),
            "coin": s.get("coin"),
            "play": s.get("play"),
            "H": s.get("H"),
            "dir": str(s.get("dir", "")).upper(),
            "stake_u": s.get("stake_u"),
            "strike": round(float(s.get("strike") or 0.0), 4),
            "settle": round(float(s.get("settle") or 0.0), 4),
            "result": s.get("result"),
            "pnl_u": s.get("pnl_u"),
            "eq_u": s.get("paper_eq_u"),
            "drift_bps": s.get("adverse_drift_bps", 0.0),
        })

    # Recent engine log tail
    log_tail = []
    eng_log = os.path.join(LOGS_DIR, "engine.log")
    if os.path.exists(eng_log):
        try:
            with open(eng_log, encoding="utf-8", errors="replace") as f:
                lines = f.readlines()[-18:]
            log_tail = [ln.rstrip() for ln in lines]
        except Exception:
            pass

    return {
        "updated_cst": datetime.fromtimestamp(now, CST).strftime("%Y-%m-%d %H:%M:%S CST"),
        "service": _service_active("event-engine-a90-paper.service"),
        "mode": "A90_LIVE_LOOP (4000U 2s延迟闭环)",
        "paper_cfg": cfg.get("paper_sim") or {},
        "wallet": {
            "initial_u": init_u,
            "cash_u": round(cash_u, 2),
            "in_flight_u": round(in_flight_u, 2),
            "equity_u": equity_u,
            "pnl_u": pnl_u,
            "return_pct": ret_pct,
            "peak_eq_u": wallet.get("peak_eq_u", equity_u),
            "min_eq_u": wallet.get("min_eq_u", equity_u),
            "max_dd_u": wallet.get("max_dd_u", 0.0),
            "max_dd_pct": wallet.get("max_dd_pct", 0.0),
            "wins": w, "losses": l, "ties": t, "total": w + l + t,
            "wr_pct": wr_pct, "ev_pct": ev_pct, "staked_u": round(staked_u, 1),
            "avg_drift_bps": avg_drift_bps, "drift_n": dn,
            "cap_skips": wallet.get("cap_skips", 0),
            "insuf_skips": wallet.get("insuf_skips", 0),
            "started_at": wallet.get("started_at"),
        },
        "airbag": {
            "enabled": bool(el_cfg.get("enabled", False)),
            "up_hold_days": hold_days,
            "level": cur_lvl,
            "rung": cur_rung,
            "rungs": rungs,
            "hold_progress_pct": hold_progress_pct,
            "recent_shifts": shifts[-10:],
            "pct": pct,
        },
        "dynamic_loop": {
            "vol_half_T": dyn.get("vol_half_T"),
            "vol_stop_T": dyn.get("vol_stop_T"),
            "soft_disabled": dyn.get("soft_disabled") or [],
            "daily_halted_day": dyn.get("daily_halted_day"),
            "last_rebal_day": dyn.get("last_rebal_day"),
        },
        "open_orders": open_orders,
        "recent_trades": recent_trades,
        "curve": curve,
        "log_tail": log_tail,
    }


HTML_PAGE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>东京节点 · A90 动态闭环看板</title>
<style>
  :root {
    --bg: #0b0f17; --card: #131a27; --muted: #1b2436; --border: #243047;
    --text: #e6edf7; --sub: #8ea0bc; --green: #22c55e; --red: #ef4444;
    --amber: #f59e0b; --blue: #38bdf8;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { background: var(--bg); color: var(--text); font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif; padding: 20px; line-height: 1.5; }
  .wrap { max-width: 1200px; margin: 0 auto; }
  .header { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 18px; }
  .title { font-size: 20px; font-weight: 700; display: flex; align-items: center; gap: 10px; }
  .pill { font-size: 12px; padding: 3px 10px; border-radius: 999px; font-weight: 600; background: rgba(34,197,94,.16); color: var(--green); border: 1px solid rgba(34,197,94,.35); }
  .pill.off { background: rgba(239,68,68,.16); color: var(--red); border-color: rgba(239,68,68,.35); }
  .pill.tag { background: rgba(56,189,248,.14); color: var(--blue); border-color: rgba(56,189,248,.3); }
  .meta { color: var(--sub); font-size: 13px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; margin-bottom: 16px; }
  .card { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px; }
  .k { font-size: 12px; color: var(--sub); margin-bottom: 4px; }
  .v { font-size: 24px; font-weight: 700; letter-spacing: -0.02em; }
  .s { font-size: 12px; color: var(--sub); margin-top: 4px; }
  .pos { color: var(--green); } .neg { color: var(--red); } .warn { color: var(--amber); }
  .section { margin-bottom: 16px; }
  .sec-title { font-size: 14px; font-weight: 600; margin-bottom: 10px; display: flex; justify-content: space-between; align-items: center; color: #cbd5e1; }
  .rungs { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 8px; }
  .rung { background: var(--muted); border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; font-size: 12px; }
  .rung.active { border-color: var(--blue); background: rgba(56,189,248,.12); box-shadow: 0 0 0 1px rgba(56,189,248,.25); }
  .rung .rname { font-weight: 700; font-size: 13px; margin-bottom: 2px; }
  .rung .rstake { color: var(--blue); font-weight: 600; font-size: 14px; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--border); }
  th { color: var(--sub); font-weight: 600; font-size: 12px; }
  tr:last-child td { border-bottom: none; }
  .badge { display: inline-block; padding: 2px 7px; border-radius: 6px; font-size: 11px; font-weight: 600; }
  .b-win { background: rgba(34,197,94,.16); color: var(--green); }
  .b-lose { background: rgba(239,68,68,.16); color: var(--red); }
  .b-up { background: rgba(34,197,94,.14); color: var(--green); }
  .b-dn { background: rgba(239,68,68,.14); color: var(--red); }
  .chart-box { width: 100%; height: 180px; }
  .logbox { background: #090d14; border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 11.5px; color: #9fb0c9; max-height: 220px; overflow-y: auto; white-space: pre-wrap; word-break: break-all; }
  .empty { color: var(--sub); font-size: 13px; padding: 12px 0; text-align: center; }
</style>
</head>
<body>
<div class="wrap">
  <div class="header">
    <div class="title">
      <span>东京节点 · A90 动态闭环</span>
      <span id="svc-pill" class="pill">检查中...</span>
      <span class="pill tag">2.0s 真实延迟锁价</span>
    </div>
    <div class="meta" id="updated">加载中...</div>
  </div>

  <div class="grid">
    <div class="card">
      <div class="k">账户总净值（含在途单）</div>
      <div class="v" id="eq">-</div>
      <div class="s" id="eq-sub">-</div>
    </div>
    <div class="card">
      <div class="k">累计净盈亏 / 收益率</div>
      <div class="v" id="pnl">-</div>
      <div class="s" id="pnl-sub">-</div>
    </div>
    <div class="card">
      <div class="k">胜率 / 期望值 (EV)</div>
      <div class="v" id="wr">-</div>
      <div class="s" id="wr-sub">-</div>
    </div>
    <div class="card">
      <div class="k">最大回撤 / 最低净值</div>
      <div class="v" id="dd">-</div>
      <div class="s" id="dd-sub">-</div>
    </div>
    <div class="card">
      <div class="k">2s 延迟实测滑点均值</div>
      <div class="v" id="drift">-</div>
      <div class="s" id="drift-sub">-</div>
    </div>
  </div>

  <div class="card section">
    <div class="sec-title">
      <span id="ladder-title">安全气囊动态下注阶梯</span>
      <span id="dyn-meta" class="meta">-</span>
    </div>
    <div class="rungs" id="rungs"></div>
  </div>

  <div class="card section">
    <div class="sec-title">
      <span>资金净值曲线</span>
      <span id="curve-meta" class="meta">-</span>
    </div>
    <svg id="chart" class="chart-box" viewBox="0 0 1000 180" preserveAspectRatio="none"></svg>
  </div>

  <div class="card section">
    <div class="sec-title">
      <span>当前在途订单（上限 5 笔）</span>
      <span id="open-meta" class="meta">0 笔</span>
    </div>
    <div id="open-wrap"></div>
  </div>

  <div class="card section">
    <div class="sec-title">
      <span>最近结算记录（最新 50 笔）</span>
      <span id="trade-meta" class="meta">-</span>
    </div>
    <div style="overflow-x:auto" id="trades-wrap"></div>
  </div>

  <div class="card section">
    <div class="sec-title">
      <span>引擎实时日志（最新 18 行）</span>
      <span class="meta">每 5 秒自动刷新</span>
    </div>
    <div class="logbox" id="logbox">加载中...</div>
  </div>
</div>

<script>
function fmtU(v) { return (v >= 0 ? '+' : '') + Number(v).toFixed(2) + ' U'; }
function renderChart(pts) {
  const svg = document.getElementById('chart');
  if (!pts || pts.length < 2) {
    svg.innerHTML = '<text x="500" y="95" fill="#8ea0bc" font-size="14" text-anchor="middle">等待首笔订单结算后绘制曲线...</text>';
    return;
  }
  const ys = pts.map(p => p.eq);
  let mn = Math.min(...ys), mx = Math.max(...ys);
  if (mx - mn < 10) { mn -= 20; mx += 20; }
  const pad = (mx - mn) * 0.12;
  mn -= pad; mx += pad;
  const W = 1000, H = 180;
  const xy = pts.map((p, i) => [
    (i / (pts.length - 1)) * (W - 20) + 10,
    H - 15 - ((p.eq - mn) / (mx - mn)) * (H - 30)
  ]);
  const line = xy.map((p, i) => (i ? 'L' : 'M') + p[0].toFixed(1) + ',' + p[1].toFixed(1)).join(' ');
  const area = line + ` L${xy[xy.length-1][0].toFixed(1)},${H-10} L10,${H-10} Z`;
  const lastUp = pts[pts.length - 1].eq >= pts[0].eq;
  const col = lastUp ? '#22c55e' : '#ef4444';
  const fill = lastUp ? 'rgba(34,197,94,0.14)' : 'rgba(239,68,68,0.14)';
  svg.innerHTML = `
    <path d="${area}" fill="${fill}"/>
    <path d="${line}" fill="none" stroke="${col}" stroke-width="2.5"/>
    <text x="14" y="18" fill="#8ea0bc" font-size="12">最高 ${Math.max(...ys).toFixed(1)}U</text>
    <text x="14" y="172" fill="#8ea0bc" font-size="12">最低 ${Math.min(...ys).toFixed(1)}U</text>
  `;
}

async function refresh() {
  try {
    const r = await fetch('/api/status', {cache: 'no-store'});
    const d = await r.json();
    const w = d.wallet, ab = d.airbag, dl = d.dynamic_loop;
    const sp = document.getElementById('svc-pill');
    sp.textContent = d.service === 'active' ? '运行中 (active)' : '异常 (' + d.service + ')';
    sp.className = 'pill' + (d.service === 'active' ? '' : ' off');
    document.getElementById('updated').textContent = '更新：' + d.updated_cst;

    document.getElementById('eq').textContent = w.equity_u.toFixed(2) + ' U';
    document.getElementById('eq-sub').textContent = `可用 ${w.cash_u.toFixed(2)} U · 在途 ${w.in_flight_u.toFixed(2)} U · 初始 ${w.initial_u.toFixed(0)} U`;

    const pnlEl = document.getElementById('pnl');
    pnlEl.textContent = fmtU(w.pnl_u);
    pnlEl.className = 'v ' + (w.pnl_u > 0 ? 'pos' : (w.pnl_u < 0 ? 'neg' : ''));
    document.getElementById('pnl-sub').textContent = `收益率 ${(w.return_pct >= 0 ? '+' : '') + w.return_pct.toFixed(2)}% · 累计流水 ${w.staked_u} U`;

    document.getElementById('wr').textContent = w.total ? (w.wr_pct.toFixed(2) + '%') : '暂无成交';
    document.getElementById('wr-sub').textContent = `共 ${w.total} 笔（${w.wins}胜 ${w.losses}负 ${w.ties}平）· EV ${(w.ev_pct >= 0 ? '+' : '') + w.ev_pct.toFixed(2)}%`;

    document.getElementById('dd').textContent = w.max_dd_pct.toFixed(2) + '%';
    document.getElementById('dd-sub').textContent = `最大回撤 ${w.max_dd_u.toFixed(1)} U · 历史最低 ${w.min_eq_u.toFixed(1)} U`;

    document.getElementById('drift').textContent = w.drift_n ? ((w.avg_drift_bps >= 0 ? '+' : '') + w.avg_drift_bps.toFixed(2) + ' bp') : '待采样';
    document.getElementById('drift-sub').textContent = `采样 ${w.drift_n} 笔（>0 为延迟不利偏移）· 跳过 cap:${w.cap_skips} bal:${w.insuf_skips}`;

    const vh = dl.vol_half_T ? (dl.vol_half_T * 10000).toFixed(2) + 'bp' : '-';
    const vs = dl.vol_stop_T ? (dl.vol_stop_T * 10000).toFixed(2) + 'bp' : '-';
    document.getElementById('dyn-meta').textContent =
      `半仓线 ${vh} · 停单线 ${vs} · 自动软停 ${dl.soft_disabled.length} 个策略` +
      (!ab.pct && ab.hold_progress_pct !== null ? ` · 升档站稳进度 ${ab.hold_progress_pct}%` : '');

    if (ab.pct) {
      const p = ab.pct;
      const f1 = v => (v === null || v === undefined) ? '-' : Number(v).toFixed(1);
      document.getElementById('ladder-title').textContent =
        `百分比安全气囊（${p.ladder_rung ? '7 档当前 ' + p.ladder_rung + ' · ' : ''}最高档 ${p.top_pct}% · 往下秒降 · 近 ${p.up_hold_days} 天最低净值站稳才上调）`;
      const names = ['0 级', '1 级', '2 级'];
      document.getElementById('rungs').innerHTML = `
        <div class="rung active">
          <div class="rname">基准净值</div>
          <div class="rstake">${f1(p.anchor_eq)} U</div>
          <div class="s">近 ${p.up_hold_days} 天最低 ${f1(p.window_min_eq)} U${p.will_raise ? ' · 待上调' : ''}</div>
        </div>
        ${p.stakes_u.map((v, i) => `
        <div class="rung">
          <div class="rname">${names[i]}（${p.tier_pcts[i]}%）</div>
          <div class="rstake">${v} U</div>
          <div class="s">高波半仓 ${p.half_stakes_u[i]} U · 限 ${p.min_stake_u}~${p.max_stake_u} U</div>
        </div>`).join('')}
        <div class="rung">
          <div class="rname">观察期进度</div>
          <div class="rstake">${p.hold_progress_pct}%</div>
          <div class="s">满 ${p.up_hold_days} 天后才允许上调基准</div>
        </div>`;
    } else {
    document.getElementById('ladder-title').textContent =
      `安全气囊 ${(ab.rungs || []).length} 档动态下注阶梯（往下秒降保命 · 往上站稳 ${ab.up_hold_days} 天升档）`;
    document.getElementById('rungs').innerHTML = (ab.rungs || []).map((rg, i) => `
      <div class="rung ${i === ab.level ? 'active' : ''}">
        <div class="rname">${rg.name} ${i === ab.level ? '· 当前' : ''}</div>
        <div class="rstake">${rg.stakes_u.join(' / ')} U</div>
        <div class="s">${rg.up_u ? '升 ≥' + rg.up_u + 'U' : '保底档'} ${rg.down_u ? '· 降 <' + rg.down_u + 'U' : ''}</div>
      </div>
    `).join('');
    }

    renderChart(d.curve);
    document.getElementById('curve-meta').textContent = `点数 ${d.curve.length} · 峰值 ${w.peak_eq_u.toFixed(1)}U`;

    document.getElementById('open-meta').textContent = d.open_orders.length + ' 笔在途';
    if (!d.open_orders.length) {
      document.getElementById('open-wrap').innerHTML = '<div class="empty">当前无在途订单，等待信号触发...</div>';
    } else {
      document.getElementById('open-wrap').innerHTML = `<table>
        <thead><tr><th>币种</th><th>策略</th><th>周期</th><th>方向</th><th>注额</th><th>锁价基准</th><th>2s偏移</th><th>到期倒计时</th></tr></thead>
        <tbody>${d.open_orders.map(o => `<tr>
          <td>${o.coin}</td><td>${o.play}</td><td>${o.H}m</td>
          <td><span class="badge ${o.dir === 'UP' ? 'b-up' : 'b-dn'}">${o.dir === 'UP' ? '看涨' : '看跌'}</span></td>
          <td>${o.stake_u} U</td>
          <td>${o.pending_fill ? '2s延迟锁价中...' : o.strike}</td>
          <td>${o.drift_bps !== null && o.drift_bps !== undefined ? (o.drift_bps >= 0 ? '+' : '') + o.drift_bps.toFixed(2) + 'bp' : '-'}</td>
          <td>${o.rem_sec}s (${o.exp_cst})</td>
        </tr>`).join('')}</tbody></table>`;
    }

    document.getElementById('trade-meta').textContent = `显示最近 ${d.recent_trades.length} 笔`;
    if (!d.recent_trades.length) {
      document.getElementById('trades-wrap').innerHTML = '<div class="empty">暂无已结算订单，首笔信号触发并到期后将自动显示。</div>';
    } else {
      document.getElementById('trades-wrap').innerHTML = `<table>
        <thead><tr><th>时间 (CST)</th><th>币种</th><th>策略</th><th>周期</th><th>方向</th><th>注额</th><th>锁价 → 结算</th><th>2s偏移</th><th>结果</th><th>盈亏</th><th>净值</th></tr></thead>
        <tbody>${d.recent_trades.map(t => `<tr>
          <td>${t.time_cst}</td><td>${t.coin}</td><td>${t.play}</td><td>${t.H}m</td>
          <td><span class="badge ${t.dir === 'UP' ? 'b-up' : 'b-dn'}">${t.dir === 'UP' ? '涨' : '跌'}</span></td>
          <td>${t.stake_u}U</td><td>${t.strike} → ${t.settle}</td>
          <td>${(t.drift_bps >= 0 ? '+' : '') + Number(t.drift_bps).toFixed(2)}bp</td>
          <td><span class="badge ${t.result === 'win' ? 'b-win' : 'b-lose'}">${t.result}</span></td>
          <td class="${t.pnl_u >= 0 ? 'pos' : 'neg'}">${fmtU(t.pnl_u)}</td>
          <td>${t.eq_u ? Number(t.eq_u).toFixed(1) + 'U' : '-'}</td>
        </tr>`).join('')}</tbody></table>`;
    }

    document.getElementById('logbox').textContent = (d.log_tail || []).join('\n') || '暂无日志';
  } catch (e) {
    document.getElementById('updated').textContent = '刷新失败：' + e;
  }
}
refresh();
setInterval(refresh, 5000);
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return  # keep journal quiet

    def _send(self, code, ctype, body):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        p = urlparse(self.path).path
        if p in ("/", "/index.html"):
            self._send(200, "text/html; charset=utf-8", HTML_PAGE)
        elif p == "/api/status":
            self._send(200, "application/json; charset=utf-8",
                       json.dumps(build_snapshot(), ensure_ascii=False))
        elif p == "/health":
            self._send(200, "text/plain; charset=utf-8", "ok\n")
        else:
            self._send(404, "text/plain; charset=utf-8", "not found\n")


def main():
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"paper_web listening on http://{HOST}:{PORT}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
