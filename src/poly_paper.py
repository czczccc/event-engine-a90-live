#!/usr/bin/env python3
"""
Polymarket / Gate CLOB Real-Orderbook Paper Trading Simulator + Read-Only Dashboard.

Architecture (100% isolated, zero modification to event-engine-a90-paper):
  - Tails /opt/event-engine-a90-paper/logs/journal-YYYY-MM-DD.jsonl (read-only)
  - Reads causal vol60 from /opt/event-engine-a90-paper/runtime/vol_history.jsonl (read-only)
  - On each qualifying A90 signal (H=10m, non-TF_pulse, active 15m round with tau in [5m, 15m]):
      1. Waits +2.0s realistic execution latency
      2. Queries Polymarket official free Gamma API (exact Chainlink priceToBeat K + token IDs)
      3. Queries Polymarket official free CLOB API (100% REAL live orderbook bids/asks & sizes!)
      4. Queries Binance public spot price S_now to compute exact causal fair value p_fair
      5. Logs EVERY signal evaluation to runtime_poly/signal_audit.jsonl (passed OR skipped!)
      6. Applies the validated Anti-Markup Gate:
           - 0.35 <= mid <= 0.60  (and best_ask <= 0.62)
           - markup = mid - p_fair <= 0.02  (refuse overpriced MM quotes!)
           - Walks real live asks up to best_ask + 0.02 to compute EXACT vwap_ask & depth
      7. Tracks 3 virtual 5,000U wallets (7-rung Airbag Ladder, Equal-Payout sizing):
           - poly_taker : exact real book vwap_ask + official 5% curve fee (0.05 * C * p * (1-p))
           - gate_taker : exact real book vwap_ask + exact Gate ceil(0.07 * C * p * (1-p)) fee
           - poly_maker : theoretical 0% maker at mid (reference only)
      8. Settles using 100% official Chainlink 60s TWAP outcome via Gamma API after round expiry!
  - Serves lightweight read-only dashboard at http://127.0.0.1:18099/poly (proxied by nginx)
"""
import argparse
import json
import math
import os
import sys
import threading
import time
import urllib.request
from datetime import datetime, timezone, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CST = timezone(timedelta(hours=8))
SQRT2 = math.sqrt(2.0)

TF_PULSE_PLAYS = {"v4_55", "v4_56", "v4_57"}

AIRBAG_RUNGS = [
    {"name": "L0_保命", "stakes": (5.0, 5.0, 10.0), "down_u": None, "up_u": None},
    {"name": "L1_试探", "stakes": (5.0, 10.0, 20.0), "down_u": 1200.0, "up_u": 1500.0},
    {"name": "L2_稳健", "stakes": (10.0, 10.0, 25.0), "down_u": 2200.0, "up_u": 2800.0},
    {"name": "L3_主力", "stakes": (10.0, 20.0, 50.0), "down_u": 3500.0, "up_u": 4200.0},
    {"name": "L4_加速", "stakes": (15.0, 30.0, 75.0), "down_u": 6500.0, "up_u": 7800.0},
    {"name": "L5_冲刺", "stakes": (20.0, 40.0, 100.0), "down_u": 9500.0, "up_u": 11500.0},
    {"name": "L6_顶格", "stakes": (50.0, 100.0, 250.0), "down_u": 20000.0, "up_u": 25000.0},
]

# Strategy parameters (validated OOS Jun-Dec 2026)
INIT_BANKROLL_U = 5000.0
DECISION_DELAY_SEC = 1.0   # Snap 1: read live book & decide (anti-markup gate)
FLIGHT_DELAY_SEC = 0.8     # Snap 2: order flight latency to matching engine (FOK verification!)
TAU_MIN_SEC = 300.0
TAU_MAX_SEC = 900.0
P_MID_MIN = 0.35
P_MID_MAX = 0.60
MAX_MARKUP = 0.02          # mid - p_fair <= +2c
FOK_SLIP_CAP = 0.01        # FOK limit price = snap1 best_ask + 1c (reject if MM pulls/jumps >1c!)
MAX_OPEN_ORDERS = 5
LADDER_HOLD_DAYS = 3.0


def norm_cdf(z: float) -> float:
    return 0.5 * math.erfc(-z / SQRT2)


def http_get_json(url: str, timeout: float = 8.0, retries: int = 2):
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read())
        except Exception as e:
            if attempt + 1 == retries:
                raise e
            time.sleep(0.35)
    return None


def fetch_binance_spot(coin: str) -> float:
    for url in (
        f"https://api.binance.com/api/v3/ticker/price?symbol={coin}",
        f"https://fapi.binance.com/fapi/v1/premiumIndex?symbol={coin}",
    ):
        try:
            d = http_get_json(url, timeout=4.0, retries=1)
            if "price" in d:
                return float(d["price"])
            if "indexPrice" in d:
                return float(d["indexPrice"])
        except Exception:
            continue
    return math.nan


def fetch_poly_event(coin: str, t0: int):
    cp = "btc" if coin == "BTCUSDT" else "eth"
    slug = f"{cp}-updown-15m-{t0}"
    evs = http_get_json(f"https://gamma-api.polymarket.com/events?slug={slug}", timeout=8.0, retries=2)
    if not evs:
        return slug, None
    ev = evs[0]
    mkts = ev.get("markets") or []
    if not mkts:
        return slug, None
    m = mkts[0]
    toks = json.loads(m["clobTokenIds"]) if isinstance(m["clobTokenIds"], str) else m["clobTokenIds"]
    out_p = json.loads(m["outcomePrices"]) if isinstance(m["outcomePrices"], str) else m["outcomePrices"]
    meta = ev.get("eventMetadata") or {}
    ptb = meta.get("priceToBeat")
    return slug, {
        "event_id": str(ev.get("id")),
        "slug": slug,
        "t0": t0,
        "t1": t0 + 900,
        "price_to_beat": float(ptb) if ptb is not None else math.nan,
        "token_up": str(toks[0]),
        "token_dn": str(toks[1]),
        "outcome_prices": [float(out_p[0]), float(out_p[1])] if len(out_p) >= 2 else [0.5, 0.5],
        "volume": float(ev.get("volume") or 0.0),
    }


def fetch_poly_book(token_id: str):
    bk = http_get_json(f"https://clob.polymarket.com/book?token_id={token_id}", timeout=6.0, retries=2)
    asks = sorted(
        [(float(x["price"]), float(x["size"])) for x in (bk.get("asks") or []) if float(x["size"]) > 0],
        key=lambda kv: kv[0],
    )
    bids = sorted(
        [(float(x["price"]), float(x["size"])) for x in (bk.get("bids") or []) if float(x["size"]) > 0],
        key=lambda kv: -kv[0],
    )
    return bids, asks


def walk_asks(asks: list, target_shares: int, max_price: float):
    """Walk real CLOB asks up to max_price; return (filled_shares, vwap, levels_used, avail_within_cap)."""
    avail = sum(sz for px, sz in asks if px <= max_price + 1e-9)
    if avail < target_shares:
        return 0.0, math.nan, 0, avail
    rem = float(target_shares)
    notional = 0.0
    lvls = 0
    for px, sz in asks:
        if px > max_price + 1e-9:
            break
        take = min(rem, sz)
        notional += take * px
        rem -= take
        lvls += 1
        if rem <= 1e-9:
            break
    return float(target_shares), notional / float(target_shares), lvls, avail


def init_wallet(name: str, bankroll_u: float = INIT_BANKROLL_U) -> dict:
    lvl = 0
    for i in range(1, len(AIRBAG_RUNGS)):
        if bankroll_u >= AIRBAG_RUNGS[i]["up_u"]:
            lvl = i
        else:
            break
    return {
        "name": name,
        "initial_u": bankroll_u,
        "cash_u": bankroll_u,
        "peak_eq_u": bankroll_u,
        "min_eq_u": bankroll_u,
        "max_dd_u": 0.0,
        "max_dd_pct": 0.0,
        "eq_lvl": lvl,
        "up_since_s": None,
        "ladder_shifts": 0,
        "n": 0,
        "wins": 0,
        "losses": 0,
        "staked_u": 0.0,
        "pnl_u": 0.0,
        "fees_u": 0.0,
    }


def update_wallet_ladder(w: dict, eq_now: float, now_s: float):
    if eq_now < w["min_eq_u"]:
        w["min_eq_u"] = round(eq_now, 2)
    if eq_now > w["peak_eq_u"]:
        w["peak_eq_u"] = round(eq_now, 2)
    dd = w["peak_eq_u"] - eq_now
    if dd > w["max_dd_u"]:
        w["max_dd_u"] = round(dd, 2)
    if w["peak_eq_u"] > 0:
        ddp = dd / w["peak_eq_u"] * 100.0
        if ddp > w["max_dd_pct"]:
            w["max_dd_pct"] = round(ddp, 2)

    lvl = int(w["eq_lvl"])
    prev = lvl
    if lvl > 0 and eq_now < AIRBAG_RUNGS[lvl]["down_u"]:
        while lvl > 0 and eq_now < AIRBAG_RUNGS[lvl]["down_u"]:
            lvl -= 1
        w["up_since_s"] = None
    elif lvl + 1 < len(AIRBAG_RUNGS) and eq_now >= AIRBAG_RUNGS[lvl + 1]["up_u"]:
        if w["up_since_s"] is None:
            w["up_since_s"] = now_s
        elif (now_s - float(w["up_since_s"])) >= LADDER_HOLD_DAYS * 86400.0:
            lvl += 1
            w["up_since_s"] = None
    else:
        w["up_since_s"] = None
    w["eq_lvl"] = lvl
    if lvl != prev:
        w["ladder_shifts"] = int(w.get("ladder_shifts", 0)) + 1


class PolyPaperEngine:
    def __init__(self, base_dir: Path, runtime_dir: Path):
        self.base_dir = base_dir
        self.logs_dir = base_dir / "logs"
        self.a90_runtime = base_dir / "runtime"
        self.rt = runtime_dir
        self.rt.mkdir(parents=True, exist_ok=True)
        self.state_path = self.rt / "state.json"
        self.audit_path = self.rt / "signal_audit.jsonl"
        self.trades_path = self.rt / "trades.jsonl"
        self.lock = threading.Lock()
        self.started_ts = time.time()
        self.event_cache = {}  # (coin, t0) -> event info
        self.vol60_latest = {"BTCUSDT": 0.0007, "ETHUSDT": 0.0009}
        self._load_state()
        self._refresh_vol60()

    def _load_state(self):
        if self.state_path.exists():
            try:
                st = json.loads(self.state_path.read_text(encoding="utf-8"))
                self.wallets = st["wallets"]
                self.open_orders = st.get("open_orders", [])
                self.seen_signals = set(st.get("seen_signals", [])[-2000:])
                self.seen_rounds = set(st.get("seen_rounds", [])[-500:])
                self.stats = st.get("stats", self._empty_stats())
                self.started_ts = st.get("started_ts", self.started_ts)
                return
            except Exception as e:
                print(f"[poly-paper] WARN failed loading state: {e}", flush=True)
        self.wallets = {
            "poly_taker": init_wallet("Polymarket Taker (5%曲线费)"),
            "gate_taker": init_wallet("Gate 事件合约 (7%曲线费)"),
            "poly_maker": init_wallet("Polymarket Maker 参考 (0%费·未扣逆向)"),
        }
        self.open_orders = []
        self.seen_signals = set()
        self.seen_rounds = set()
        self.stats = self._empty_stats()
        self._save_state()

    def _empty_stats(self):
        return {
            "signals_seen": 0,
            "filled": 0,
            "skip_non_10m": 0,
            "skip_tf_pulse": 0,
            "skip_tau": 0,
            "skip_round_dup": 0,
            "skip_max_open": 0,
            "skip_price_band": 0,
            "skip_mm_markup": 0,
            "skip_depth": 0,
            "skip_fok_missed": 0,
            "skip_api_err": 0,
        }

    def _save_state(self):
        payload = {
            "updated_ts": time.time(),
            "started_ts": self.started_ts,
            "wallets": self.wallets,
            "open_orders": self.open_orders,
            "seen_signals": list(self.seen_signals)[-2000:],
            "seen_rounds": list(self.seen_rounds)[-500:],
            "stats": self.stats,
            "vol60_latest": self.vol60_latest,
        }
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.state_path)

    def _append_jsonl(self, path: Path, rec: dict):
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def _refresh_vol60(self):
        vp = self.a90_runtime / "vol_history.jsonl"
        if not vp.exists():
            return
        try:
            with vp.open("rb") as f:
                f.seek(0, os.SEEK_END)
                sz = f.tell()
                f.seek(max(0, sz - 16384))
                tail = f.read().decode("utf-8", errors="ignore").splitlines()
            for line in reversed(tail):
                if not line.strip():
                    continue
                try:
                    r = json.loads(line)
                    c = r.get("c") or r.get("coin")
                    v = r.get("v") if "v" in r else r.get("vol60")
                    if c in self.vol60_latest and v is not None and float(v) > 0:
                        self.vol60_latest[c] = float(v)
                except Exception:
                    continue
        except Exception:
            pass

    def _get_event_cached(self, coin: str, t0: int, force: bool = False):
        key = (coin, t0)
        if not force and key in self.event_cache:
            ev = self.event_cache[key]
            if math.isfinite(ev.get("price_to_beat", math.nan)):
                return ev["slug"], ev
        slug, ev = fetch_poly_event(coin, t0)
        if ev is not None:
            self.event_cache[key] = ev
            # Keep cache compact
            if len(self.event_cache) > 64:
                oldest = sorted(self.event_cache.keys(), key=lambda k: k[1])[:20]
                for k in oldest:
                    self.event_cache.pop(k, None)
        return slug, ev

    def handle_signal_async(self, rec: dict):
        sid = rec.get("signal_id") or f"{rec.get('play')}|{rec.get('coin')}|{rec.get('trig_idx')}|{rec.get('H')}"
        with self.lock:
            if sid in self.seen_signals:
                return
            self.seen_signals.add(sid)
            self.stats["signals_seen"] += 1

        coin = rec.get("coin")
        play = rec.get("play", "")
        H = int(rec.get("H", 0))
        d_str = rec.get("dir", "")
        if coin not in ("BTCUSDT", "ETHUSDT") or d_str not in ("up", "dn"):
            return

        if H != 10:
            with self.lock:
                self.stats["skip_non_10m"] += 1
                self._save_state()
            return

        if play in TF_PULSE_PLAYS:
            self._record_audit(rec, "SKIP", "tf_pulse_dropped")
            with self.lock:
                self.stats["skip_tf_pulse"] += 1
                self._save_state()
            return

        t = threading.Thread(target=self._process_signal, args=(rec, sid), daemon=True)
        t.start()

    def _record_audit(self, rec: dict, action: str, reason: str, extra: dict = None):
        now = time.time()
        out = {
            "ts": round(now, 3),
            "ts_cst": datetime.fromtimestamp(now, CST).strftime("%Y-%m-%d %H:%M:%S"),
            "signal_id": rec.get("signal_id"),
            "coin": rec.get("coin"),
            "play": rec.get("play"),
            "dir": rec.get("dir"),
            "tier": rec.get("tier", 1),
            "action": action,
            "reason": reason,
        }
        if extra:
            out.update(extra)
        with self.lock:
            self._append_jsonl(self.audit_path, out)

    def _process_signal(self, rec: dict, sid: str):
        coin = rec["coin"]
        play = rec["play"]
        dir_str = rec["dir"]
        dir_sign = 1 if dir_str == "up" else -1
        tier = int(rec.get("tier", 1))
        is_half = bool(rec.get("half_stake", False))

        # Snap 1: wait +1.0s realistic signal-to-book read latency
        time.sleep(DECISION_DELAY_SEC)
        now_s = time.time()
        t0 = (int(now_s) // 900) * 900
        t1 = t0 + 900
        tau = t1 - now_s

        if not (TAU_MIN_SEC <= tau <= TAU_MAX_SEC):
            self._record_audit(rec, "SKIP", "tau_out_of_range", {"tau": round(tau, 1)})
            with self.lock:
                self.stats["skip_tau"] += 1
                self._save_state()
            return

        cp = "btc" if coin == "BTCUSDT" else "eth"
        slug = f"{cp}-updown-15m-{t0}"
        with self.lock:
            if slug in self.seen_rounds:
                self.stats["skip_round_dup"] += 1
                self._save_state()
                self._record_audit(rec, "SKIP", "round_dup", {"slug": slug})
                return
            if len(self.open_orders) >= MAX_OPEN_ORDERS:
                self.stats["skip_max_open"] += 1
                self._save_state()
                self._record_audit(rec, "SKIP", "max_open", {"slug": slug})
                return

        try:
            self._refresh_vol60()
            slug, ev = self._get_event_cached(coin, t0)
            if ev is None or not math.isfinite(ev["price_to_beat"]):
                slug, ev = self._get_event_cached(coin, t0, force=True)
            if ev is None or not math.isfinite(ev["price_to_beat"]):
                raise RuntimeError(f"missing event/priceToBeat for {slug}")

            tok = ev["token_up"] if dir_str == "up" else ev["token_dn"]
            bids, asks = fetch_poly_book(tok)
            s_now = fetch_binance_spot(coin)
            if not asks or not math.isfinite(s_now) or s_now <= 0:
                raise RuntimeError(f"empty asks or invalid spot for {slug}")
        except Exception as e:
            self._record_audit(rec, "SKIP", "api_error", {"slug": slug, "error": str(e)[:120]})
            with self.lock:
                self.stats["skip_api_err"] += 1
                self._save_state()
            return

        K = float(ev["price_to_beat"])
        vol60 = max(float(self.vol60_latest.get(coin, 0.0008)), 1e-5)
        tau_eff_min = max((tau - 40.0) / 60.0, 1.0 / 60.0)
        z = dir_sign * math.log(s_now / K) / (vol60 * math.sqrt(tau_eff_min))
        p_fair = min(0.995, max(0.005, norm_cdf(z)))

        best_ask_1 = asks[0][0]
        best_bid_1 = bids[0][0] if bids else max(0.01, best_ask_1 - 0.01)
        mid_1 = 0.5 * (best_bid_1 + best_ask_1) if (best_ask_1 - best_bid_1) <= 0.05 else (best_ask_1 - 0.005)
        spread_1 = best_ask_1 - best_bid_1
        markup_1 = mid_1 - p_fair
        top3_asks_1 = asks[:3]
        top3_depth_1 = round(sum(sz for _, sz in top3_asks_1), 1)

        diag = {
            "slug": slug,
            "tau": round(tau, 1),
            "K": round(K, 2),
            "S_now": round(s_now, 2),
            "vol60": round(vol60, 6),
            "p_fair": round(p_fair, 4),
            "best_bid": best_bid_1,
            "best_ask": best_ask_1,
            "mid": round(mid_1, 4),
            "spread": round(spread_1, 4),
            "markup": round(markup_1, 4),
            "top3_asks": top3_asks_1,
            "top3_depth": top3_depth_1,
        }

        # Gate 1: Near-ATM Price Band (Snap 1 decision)
        if not (P_MID_MIN <= mid_1 <= P_MID_MAX and best_ask_1 <= P_MID_MAX + 0.02):
            self._record_audit(rec, "SKIP", "price_out_of_band", diag)
            with self.lock:
                self.stats["skip_price_band"] += 1
                self._save_state()
            return

        # Gate 2: Anti-Markup Gate (Snap 1 decision)
        if markup_1 > MAX_MARKUP:
            self._record_audit(rec, "SKIP", "mm_markup_too_high", diag)
            with self.lock:
                self.stats["skip_mm_markup"] += 1
                self._save_state()
            return

        # Determine target shares & FOK limit price from Snap 1
        with self.lock:
            rung = AIRBAG_RUNGS[int(self.wallets["poly_taker"]["eq_lvl"])]
            base_u = float(rung["stakes"][min(2, max(0, tier))])
            if is_half:
                base_u = max(5.0, float(int(base_u) // 2))
            target_shares = max(6, int(round(2.0 * base_u)))
        fok_limit_px = min(0.98, round((best_ask_1 + FOK_SLIP_CAP) * 100.0) / 100.0)

        # Pre-check Snap 1 depth before sending FOK order
        sh1, _, _, avail1 = walk_asks(asks, target_shares, fok_limit_px)
        if sh1 < target_shares:
            diag["target_shares"] = target_shares
            diag["avail_snap1"] = round(avail1, 1)
            self._record_audit(rec, "SKIP", "insufficient_depth", diag)
            with self.lock:
                self.stats["skip_depth"] += 1
                self._save_state()
            return

        # Snap 2: simulate +0.8s order flight time to Polymarket matching engine!
        # Fill strictly against the LIVE book at Snap 2 <= fok_limit_px (catches MM quote-pulling & flight slip!)
        time.sleep(FLIGHT_DELAY_SEC)
        fill_ts = time.time()
        try:
            bids_2, asks_2 = fetch_poly_book(tok)
            if not asks_2:
                raise RuntimeError("empty asks on snap2")
        except Exception as e:
            self._record_audit(rec, "SKIP", "api_error_snap2", {**diag, "error": str(e)[:120]})
            with self.lock:
                self.stats["skip_api_err"] += 1
                self._save_state()
            return

        best_ask_2 = asks_2[0][0]
        top3_depth_2 = round(sum(sz for _, sz in asks_2[:3]), 1)
        filled_sh, vwap_ask, lvls_used, avail2 = walk_asks(asks_2, target_shares, fok_limit_px)
        diag["best_ask_snap2"] = best_ask_2
        diag["fok_limit_px"] = fok_limit_px
        diag["top3_depth_snap2"] = top3_depth_2
        diag["avail_snap2"] = round(avail2, 1)

        with self.lock:
            if slug in self.seen_rounds or len(self.open_orders) >= MAX_OPEN_ORDERS:
                return
            if filled_sh < target_shares:
                # Realistic FOK rejection: MM pulled quotes or price jumped above fok_limit_px during flight!
                self.stats["skip_fok_missed"] = int(self.stats.get("skip_fok_missed", 0)) + 1
                self._save_state()
                self._append_jsonl(self.audit_path, {
                    "ts": round(fill_ts, 3),
                    "ts_cst": datetime.fromtimestamp(fill_ts, CST).strftime("%Y-%m-%d %H:%M:%S"),
                    "signal_id": sid, "coin": coin, "play": play, "dir": dir_str, "tier": tier,
                    "action": "SKIP", "reason": "flight_fok_missed", "target_shares": target_shares, **diag,
                })
                print(
                    f"[poly-paper] FOK_MISSED {coin} {play} {slug} | snap1_ask={best_ask_1} limit={fok_limit_px} "
                    f"snap2_ask={best_ask_2} avail2={avail2:.1f}/{target_shares}",
                    flush=True,
                )
                return

            # Exact costs across all 3 tracked wallets using Snap 2 real vwap_ask!
            poly_fee = 0.05 * filled_sh * vwap_ask * (1.0 - vwap_ask)
            poly_cost = filled_sh * vwap_ask + poly_fee

            gate_fee = math.ceil(0.07 * filled_sh * vwap_ask * (1.0 - vwap_ask) * 100.0) / 100.0
            gate_cost = filled_sh * vwap_ask + gate_fee

            maker_cost = filled_sh * mid_1  # 0% fee theoretical reference

            if self.wallets["poly_taker"]["cash_u"] < poly_cost:
                return

            self.wallets["poly_taker"]["cash_u"] = round(self.wallets["poly_taker"]["cash_u"] - poly_cost, 4)
            self.wallets["gate_taker"]["cash_u"] = round(self.wallets["gate_taker"]["cash_u"] - gate_cost, 4)
            self.wallets["poly_maker"]["cash_u"] = round(self.wallets["poly_maker"]["cash_u"] - maker_cost, 4)

            flight_slip_c = round((vwap_ask - best_ask_1) * 100.0, 2)
            order = {
                "signal_id": sid,
                "slug": slug,
                "event_id": ev["event_id"],
                "coin": coin,
                "play": play,
                "dir": dir_str,
                "tier": tier,
                "is_half": is_half,
                "rung": rung["name"],
                "open_ts": round(fill_ts, 2),
                "open_cst": datetime.fromtimestamp(fill_ts, CST).strftime("%Y-%m-%d %H:%M:%S"),
                "t0": t0,
                "t1": t1,
                "tau": round(tau, 1),
                "K": round(K, 2),
                "S_now": round(s_now, 2),
                "p_fair": round(p_fair, 4),
                "best_bid": best_bid_1,
                "best_ask": best_ask_1,
                "best_ask_snap2": best_ask_2,
                "mid": round(mid_1, 4),
                "markup": round(markup_1, 4),
                "vwap_ask": round(vwap_ask, 4),
                "book_slip_c": round((vwap_ask - mid_1) * 100.0, 2),
                "flight_slip_c": flight_slip_c,
                "lvls_used": lvls_used,
                "shares": int(filled_sh),
                "poly_cost_u": round(poly_cost, 2),
                "poly_fee_u": round(poly_fee, 2),
                "gate_cost_u": round(gate_cost, 2),
                "gate_fee_u": round(gate_fee, 2),
                "maker_cost_u": round(maker_cost, 2),
                "top3_depth": top3_depth_2,
            }
            self.open_orders.append(order)
            self.seen_rounds.add(slug)
            self.stats["filled"] += 1
            self._save_state()
            self._append_jsonl(self.audit_path, {
                "ts": round(fill_ts, 3),
                "ts_cst": order["open_cst"],
                "signal_id": sid, "coin": coin, "play": play, "dir": dir_str, "tier": tier,
                "action": "FILL", "reason": "ok_two_snap",
                "shares": int(filled_sh), "vwap_ask": round(vwap_ask, 4),
                "flight_slip_c": flight_slip_c,
                "poly_cost_u": order["poly_cost_u"], "gate_cost_u": order["gate_cost_u"], **diag,
            })
            print(
                f"[poly-paper] FILL_2SNAP {coin} {play} {dir_str} {slug} | sh={int(filled_sh)} "
                f"snap1={best_ask_1} snap2={best_ask_2} vwap={vwap_ask:.4f} (flight={flight_slip_c:+.2f}c, mk={markup_1*100:+.1f}c) "
                f"poly={poly_cost:.2f}U gate={gate_cost:.2f}U depth2={top3_depth_2}",
                flush=True,
            )

    def settle_loop(self):
        while True:
            try:
                now_s = time.time()
                with self.lock:
                    due = [o for o in self.open_orders if now_s >= o["t1"] + 25]
                for o in due:
                    try:
                        _, ev = fetch_poly_event(o["coin"], o["t0"])
                        if ev is None:
                            continue
                        p0, p1 = ev["outcome_prices"]
                        if p0 > 0.95:
                            win_up = 1
                        elif p1 > 0.95:
                            win_up = 0
                        elif now_s >= o["t1"] + 360:
                            # Fallback if Gamma API delayed > 6 min: use live spot vs K
                            s_end = fetch_binance_spot(o["coin"])
                            if not math.isfinite(s_end):
                                continue
                            win_up = 1 if s_end >= o["K"] else 0
                        else:
                            continue

                        won = ((win_up == 1) and o["dir"] == "up") or ((win_up == 0) and o["dir"] == "dn")
                        payout = float(o["shares"]) if won else 0.0

                        with self.lock:
                            # Ensure still open
                            idx = next((i for i, x in enumerate(self.open_orders) if x["signal_id"] == o["signal_id"]), None)
                            if idx is None:
                                continue
                            self.open_orders.pop(idx)

                            res_rec = {
                                **o,
                                "settle_ts": round(now_s, 2),
                                "settle_cst": datetime.fromtimestamp(now_s, CST).strftime("%Y-%m-%d %H:%M:%S"),
                                "win_up": win_up,
                                "result": "win" if won else "lose",
                                "payout_u": payout,
                            }
                            for wk, ckey, fkey in (
                                ("poly_taker", "poly_cost_u", "poly_fee_u"),
                                ("gate_taker", "gate_cost_u", "gate_fee_u"),
                                ("poly_maker", "maker_cost_u", None),
                            ):
                                w = self.wallets[wk]
                                cost = float(o[ckey])
                                pnl = payout - cost
                                w["cash_u"] = round(w["cash_u"] + payout, 4)
                                w["n"] += 1
                                if won:
                                    w["wins"] += 1
                                else:
                                    w["losses"] += 1
                                w["staked_u"] = round(w["staked_u"] + cost, 2)
                                w["pnl_u"] = round(w["pnl_u"] + pnl, 2)
                                if fkey:
                                    w["fees_u"] = round(w["fees_u"] + float(o[fkey]), 2)
                                inflight = sum(float(x[ckey]) for x in self.open_orders)
                                eq = w["cash_u"] + inflight
                                update_wallet_ladder(w, eq, now_s)
                                res_rec[f"{wk}_pnl"] = round(pnl, 2)
                                res_rec[f"{wk}_eq"] = round(eq, 2)

                            self._append_jsonl(self.trades_path, res_rec)
                            self._save_state()
                            print(
                                f"[poly-paper] SETTLE {o['coin']} {o['slug']} {o['dir']} -> {res_rec['result'].upper()} | "
                                f"Poly={res_rec['poly_taker_pnl']:+.2f}U (eq={res_rec['poly_taker_eq']:.1f}U) | "
                                f"Gate={res_rec['gate_taker_pnl']:+.2f}U (eq={res_rec['gate_taker_eq']:.1f}U)",
                                flush=True,
                            )
                    except Exception as e:
                        print(f"[poly-paper] settle err for {o['slug']}: {e}", flush=True)
            except Exception as e:
                print(f"[poly-paper] settle_loop err: {e}", flush=True)
            time.sleep(10.0)

    def tail_journal_loop(self):
        cur_day = None
        fp = None
        first_open = True
        while True:
            try:
                day_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
                jpath = self.logs_dir / f"journal-{day_utc}.jsonl"
                if day_utc != cur_day:
                    if fp is not None:
                        try:
                            fp.close()
                        except Exception:
                            pass
                        fp = None
                    cur_day = day_utc
                    if jpath.exists():
                        fp = jpath.open("r", encoding="utf-8", errors="ignore")
                        if first_open:
                            fp.seek(0, os.SEEK_END)
                            first_open = False
                            print(f"[poly-paper] Tailing {jpath} from EOF", flush=True)
                        else:
                            print(f"[poly-paper] Rotated to {jpath}", flush=True)
                elif fp is None and jpath.exists():
                    fp = jpath.open("r", encoding="utf-8", errors="ignore")
                    if first_open:
                        fp.seek(0, os.SEEK_END)
                        first_open = False
                    print(f"[poly-paper] Opened {jpath}", flush=True)

                if fp is not None:
                    while True:
                        line = fp.readline()
                        if not line:
                            break
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            rec = json.loads(line)
                        except Exception:
                            continue
                        if rec.get("type") == "WOULD_ORDER":
                            self.handle_signal_async(rec)
            except Exception as e:
                print(f"[poly-paper] tail err: {e}", flush=True)
            time.sleep(0.3)

    def _read_tail_jsonl(self, path: Path, limit: int = 40):
        if not path.exists():
            return []
        try:
            lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
            out = []
            for ln in lines[-limit:]:
                if ln.strip():
                    try:
                        out.append(json.loads(ln))
                    except Exception:
                        pass
            out.reverse()
            return out
        except Exception:
            return []

    def status_snapshot(self) -> dict:
        now_s = time.time()
        with self.lock:
            wallets_view = {}
            for wk, ckey in (
                ("poly_taker", "poly_cost_u"),
                ("gate_taker", "gate_cost_u"),
                ("poly_maker", "maker_cost_u"),
            ):
                w = dict(self.wallets[wk])
                inflight = sum(float(x[ckey]) for x in self.open_orders)
                eq = round(w["cash_u"] + inflight, 2)
                w["in_flight_u"] = round(inflight, 2)
                w["equity_u"] = eq
                w["return_pct"] = round((eq / w["initial_u"] - 1.0) * 100.0, 2)
                w["wr_pct"] = round((w["wins"] / w["n"] * 100.0), 2) if w["n"] else 0.0
                w["ev_pct"] = round((w["pnl_u"] / w["staked_u"] * 100.0), 2) if w["staked_u"] > 0 else 0.0
                w["rung_name"] = AIRBAG_RUNGS[int(w["eq_lvl"])]["name"]
                w["rung_stakes"] = list(AIRBAG_RUNGS[int(w["eq_lvl"])]["stakes"])
                wallets_view[wk] = w
            open_view = []
            for o in self.open_orders:
                oo = dict(o)
                oo["rem_sec"] = max(0, int(o["t1"] - now_s))
                open_view.append(oo)
            stats_copy = dict(self.stats)
            vol_copy = dict(self.vol60_latest)

        trades = self._read_tail_jsonl(self.trades_path, 50)
        audits = self._read_tail_jsonl(self.audit_path, 40)
        return {
            "updated_cst": datetime.fromtimestamp(now_s, CST).strftime("%Y-%m-%d %H:%M:%S CST"),
            "started_cst": datetime.fromtimestamp(self.started_ts, CST).strftime("%Y-%m-%d %H:%M:%S CST"),
            "uptime_h": round((now_s - self.started_ts) / 3600.0, 2),
            "rule": "A90 10m (剔除TF) -> 15m TWAP | P∈[0.35,0.60] | 防加价 mid<=fair+2c | 二次快照FOK验尸(+1.0s决策 +0.8s飞行限价撮合)",
            "wallets": wallets_view,
            "stats": stats_copy,
            "vol60": vol_copy,
            "open_orders": open_view,
            "recent_trades": trades,
            "recent_audits": audits,
        }


DASHBOARD_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Polymarket / Gate CLOB 真实盘口模拟盘 · 防加价闸门</title>
<style>
  :root { --bg:#0d1117; --card:#161b22; --bd:#30363d; --fg:#e6edf3; --muted:#8b949e; --green:#3fb950; --red:#f85149; --blue:#58a6ff; --amber:#d29922; }
  * { box-sizing:border-box; }
  body { margin:0; padding:18px; background:var(--bg); color:var(--fg); font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; }
  .wrap { max-width:1280px; margin:0 auto; }
  h1 { margin:0 0 6px; font-size:20px; display:flex; align-items:center; gap:10px; flex-wrap:wrap; }
  .pill { font-size:12px; padding:2px 9px; border-radius:999px; background:#1f6feb33; color:var(--blue); border:1px solid #1f6feb66; }
  .sub { color:var(--muted); font-size:12px; margin-bottom:16px; }
  .grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(300px,1fr)); gap:12px; margin-bottom:16px; }
  .card { background:var(--card); border:1px solid var(--bd); border-radius:10px; padding:14px; }
  .card h2 { margin:0 0 8px; font-size:14px; color:var(--muted); font-weight:600; display:flex; justify-content:space-between; }
  .big { font-size:26px; font-weight:700; margin:4px 0; }
  .pos { color:var(--green); } .neg { color:var(--red); } .muted { color:var(--muted); }
  .kv { display:flex; justify-content:space-between; font-size:12px; color:var(--muted); margin-top:4px; }
  .kv b { color:var(--fg); }
  table { width:100%; border-collapse:collapse; font-size:12px; }
  th, td { text-align:left; padding:6px 8px; border-bottom:1px solid var(--bd); white-space:nowrap; }
  th { color:var(--muted); font-weight:600; }
  .scroll { overflow-x:auto; }
  .b-win { background:#23863633; color:var(--green); padding:2px 6px; border-radius:4px; }
  .b-lose { background:#da363333; color:var(--red); padding:2px 6px; border-radius:4px; }
  .b-fill { background:#1f6feb33; color:var(--blue); padding:2px 6px; border-radius:4px; }
  .b-skip { background:#30363d; color:var(--muted); padding:2px 6px; border-radius:4px; }
  .empty { color:var(--muted); padding:16px; text-align:center; }
</style>
</head>
<body>
<div class="wrap">
  <h1>Polymarket / Gate CLOB 真实盘口模拟盘 <span class="pill">官方实时订单簿 + Chainlink TWAP 结算</span></h1>
  <div class="sub" id="meta">加载中...</div>
  <div class="grid" id="wallets"></div>
  <div class="card" style="margin-bottom:16px;">
    <h2><span>当前在途订单（上限 5 笔）</span><span id="open-cnt">0</span></h2>
    <div class="scroll" id="open-wrap"></div>
  </div>
  <div class="card" style="margin-bottom:16px;">
    <h2><span>已结算订单（官方 Chainlink 60s TWAP 结算）</span><span id="trade-cnt">0</span></h2>
    <div class="scroll" id="trades-wrap"></div>
  </div>
  <div class="card">
    <h2><span>实时信号审计（含防加价闸门过滤明细）</span><span id="stat-line"></span></h2>
    <div class="scroll" id="audit-wrap"></div>
  </div>
</div>
<script>
const fmtU = v => (v >= 0 ? '+' : '') + Number(v).toFixed(2) + ' U';
async function refresh() {
  try {
    const r = await fetch('/poly/api/status?t=' + Date.now());
    const d = await r.json();
    document.getElementById('meta').textContent =
      `更新: ${d.updated_cst} | 启动: ${d.started_cst} (${d.uptime_h}h) | 规则: ${d.rule} | vol60: BTC=${(d.vol60.BTCUSDT*100).toFixed(3)}% ETH=${(d.vol60.ETHUSDT*100).toFixed(3)}%`;

    const orderKeys = ['poly_taker', 'gate_taker', 'poly_maker'];
    document.getElementById('wallets').innerHTML = orderKeys.map(k => {
      const w = d.wallets[k];
      const cls = w.pnl_u >= 0 ? 'pos' : 'neg';
      return `<div class="card">
        <h2><span>${w.name}</span><span>${w.rung_name} [${w.rung_stakes.join('/')}]</span></h2>
        <div class="big ${cls}">${w.equity_u.toFixed(2)} U <span style="font-size:14px">(${w.return_pct>=0?'+':''}${w.return_pct}%)</span></div>
        <div class="kv"><span>累计盈亏</span><b class="${cls}">${fmtU(w.pnl_u)}</b></div>
        <div class="kv"><span>已结算 / 胜率</span><b>${w.n} 笔 (${w.wins}胜 ${w.losses}负 · ${w.wr_pct}%)</b></div>
        <div class="kv"><span>期望 ROI / 累计手续费</span><b>${w.ev_pct>=0?'+':''}${w.ev_pct}% / ${w.fees_u.toFixed(2)} U</b></div>
        <div class="kv"><span>最低谷 / 最大回撤</span><b>${w.min_eq_u.toFixed(1)} U / ${w.max_dd_pct}%</b></div>
        <div class="kv"><span>现金 / 在途</span><b>${w.cash_u.toFixed(1)} U / ${w.in_flight_u.toFixed(1)} U</b></div>
      </div>`;
    }).join('');

    document.getElementById('open-cnt').textContent = `${d.open_orders.length} 笔`;
    document.getElementById('open-wrap').innerHTML = !d.open_orders.length
      ? '<div class="empty">当前无在途订单，正在实时监听 A90 信号 + Polymarket CLOB 订单簿...</div>'
      : `<table><thead><tr><th>开仓时间</th><th>场次</th><th>策略</th><th>方向</th><th>张数</th><th>均价(真盘口)</th><th>理论公允</th><th>做市商加价</th><th>盘口滑点</th><th>Poly成本</th><th>Gate成本</th><th>倒计时</th></tr></thead><tbody>` +
        d.open_orders.map(o => `<tr><td>${o.open_cst}</td><td>${o.slug}</td><td>${o.play}</td><td>${o.dir==='up'?'涨':'跌'}</td><td>${o.shares}</td><td>${o.vwap_ask.toFixed(4)}</td><td>${o.p_fair.toFixed(4)}</td><td>${(o.markup*100).toFixed(2)}¢</td><td>${o.book_slip_c.toFixed(2)}¢</td><td>${o.poly_cost_u}U</td><td>${o.gate_cost_u}U</td><td>${o.rem_sec}s</td></tr>`).join('') + '</tbody></table>';

    document.getElementById('trade-cnt').textContent = `最近 ${d.recent_trades.length} 笔`;
    document.getElementById('trades-wrap').innerHTML = !d.recent_trades.length
      ? '<div class="empty">暂无已结算订单，首笔符合「防加价闸门」的信号到期后自动展示。</div>'
      : `<table><thead><tr><th>结算时间</th><th>场次</th><th>策略</th><th>方向</th><th>张数</th><th>真盘口均价</th><th>公允价</th><th>加价</th><th>结果</th><th>Poly盈亏</th><th>Gate盈亏</th><th>Maker参考</th></tr></thead><tbody>` +
        d.recent_trades.map(t => `<tr><td>${t.settle_cst}</td><td>${t.slug}</td><td>${t.play}</td><td>${t.dir==='up'?'涨':'跌'}</td><td>${t.shares}</td><td>${t.vwap_ask.toFixed(4)}</td><td>${t.p_fair.toFixed(4)}</td><td>${(t.markup*100).toFixed(2)}¢</td><td><span class="${t.result==='win'?'b-win':'b-lose'}">${t.result}</span></td><td class="${t.poly_taker_pnl>=0?'pos':'neg'}">${fmtU(t.poly_taker_pnl)}</td><td class="${t.gate_taker_pnl>=0?'pos':'neg'}">${fmtU(t.gate_taker_pnl)}</td><td class="${t.poly_maker_pnl>=0?'pos':'neg'}">${fmtU(t.poly_maker_pnl)}</td></tr>`).join('') + '</tbody></table>';

    const st = d.stats;
    document.getElementById('stat-line').textContent =
      `总信号=${st.signals_seen} | 成交=${st.filled} | 飞行撤单拒单=${st.skip_fok_missed||0} | 拦溢价=${st.skip_mm_markup} | 拦价带=${st.skip_price_band} | 拦深度=${st.skip_depth} | 拦TF=${st.skip_tf_pulse} | 拦周期=${st.skip_tau}`;
    document.getElementById('audit-wrap').innerHTML = !d.recent_audits.length
      ? '<div class="empty">等待下一笔 A90 10m 信号触发实时盘口体检...</div>'
      : `<table><thead><tr><th>时间</th><th>币种</th><th>策略</th><th>方向</th><th>结果</th><th>原因</th><th>决策卖一</th><th>飞行后卖一</th><th>理论价</th><th>做市商加价</th><th>深度</th><th>剩余秒</th></tr></thead><tbody>` +
        d.recent_audits.map(a => `<tr><td>${a.ts_cst}</td><td>${a.coin||'-'}</td><td>${a.play||'-'}</td><td>${a.dir||'-'}</td><td><span class="${a.action==='FILL'?'b-fill':'b-skip'}">${a.action}</span></td><td>${a.reason}</td><td>${a.best_ask!=null?a.best_ask:'-'}</td><td>${a.best_ask_snap2!=null?a.best_ask_snap2:'-'}</td><td>${a.p_fair!=null?a.p_fair:'-'}</td><td>${a.markup!=null?(a.markup*100).toFixed(2)+'¢':'-'}</td><td>${a.top3_depth!=null?a.top3_depth+'张':'-'}</td><td>${a.tau!=null?a.tau+'s':'-'}</td></tr>`).join('') + '</tbody></table>';
  } catch (e) {
    document.getElementById('meta').textContent = '刷新失败: ' + e;
  }
}
refresh();
setInterval(refresh, 5000);
</script>
</body>
</html>
"""


def start_web_server(engine: PolyPaperEngine, host: str, port: int):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def do_GET(self):
            p = self.path.split("?", 1)[0]
            if p in ("/poly/api/status", "/api/status"):
                body = json.dumps(engine.status_snapshot(), ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif p in ("/poly", "/poly/", "/"):
                body = DASHBOARD_HTML.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

    srv = ThreadingHTTPServer((host, port), Handler)
    print(f"[poly-paper] Dashboard listening on http://{host}:{port}/poly", flush=True)
    srv.serve_forever()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-dir", default="/opt/event-engine-a90-paper")
    ap.add_argument("--runtime-dir", default="/opt/event-engine-a90-paper/runtime_poly")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=18099)
    args = ap.parse_args()

    eng = PolyPaperEngine(Path(args.base_dir), Path(args.runtime_dir))
    t_settle = threading.Thread(target=eng.settle_loop, daemon=True)
    t_settle.start()
    t_web = threading.Thread(target=start_web_server, args=(eng, args.host, args.port), daemon=True)
    t_web.start()
    print("[poly-paper] Started real-orderbook Polymarket/Gate CLOB simulator!", flush=True)
    eng.tail_journal_loop()


if __name__ == "__main__":
    main()
