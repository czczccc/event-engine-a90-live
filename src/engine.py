#!/usr/bin/env python3
# v6.5 LIVE engine (v65-nd-t7heavy-20261113), built 2026-11-13 from the
# challenger engine (w3-challenger-20261109). Composition ND_T7HEAVY:
# challenger 58 cells + guest families OI_CORE (tier 2, family cap 1,
# dynamically 3 when causal trend7d < 0) and WK_DENSE (tier 2, cap 3);
# CH1 build 2026-11-16 (ch1-20261116): v6.5 live engine e84fe47c
# + D30 governor RE-ENABLED (V65_NO_D30=False) + w3_01 removed
# from V4_CELLS (DIV_STOCH|fade|ETH|10). No other code change.
# Governors U30S + U30F + D30. Guest producers (eval_v65_guests)
# port the census
# generators scan_metrics.py (oichase) and scan_sweep.py (wk) verbatim
# in semantics; producer-level regeneration matched the census CSVs
# 324/324 and 153/153 before this port. Stakes {0:5, 1:10, 2:25}
# (user decision 2026-11-13). Deployment requires the trigger-layer
# zero-difference ISO audit (iso_audit_v65) to pass.
"""Event-contract LIVE engine v5.1 - hk-01 (STACK-ALL machine).

Composition: the frozen v4 whole machine (59 cells, ASM L3_FINAL2
assembly, L1a HTF states, L5 OI/funding states, L4 TF routes) plus
the v5 governance stack:
  * D30'-G1 (down-side): inside S4 & grind-typed subsegments, core
    long candidates are stopped and flipped to a 30m trend-follow
    short (play v5_D30) - V5_STAGE3_REPORT, ISO_AUDIT_V5 PASS;
  * U layer (up-side mirror, V5_STREAK_FIX): inside U4 &
    squeeze-typed subsegments (slow G1 3h form + fast F1 60m form),
    core short candidates are stopped and flipped to a 30m
    trend-follow long (play v5_U30).
Research anchor (stage-3 + streak_fix5, extended-window rebuild):
sub-window 2026-07-01->11-02 = 11,602 kept / WR 63.76% /
EV +1,810.2 units; ext window 16,752 kept / +2,265.8 units.
Pre-deployment gate: ISO_AUDIT_V51 (injection-mode replay must
reproduce the research STACK-ALL kept stream order-for-order).

Build provenance: derived from the v5 shadow engine
(md5 5619984ca3b453f1f8b3df1bdf1d9dc9, ISO_AUDIT_V5 PASS) with the
shadow hard locks removed and the v3 LIVE order path restored
VERBATIM from the v3 live engine (md5 a2d9446b8cd39a56cd63809b7ee326f7):
OrderClient.place, response helpers, the signed-API wallet balance
read, armed(), recon_snapshot() and the balance-caliber
recon_check() (user order 2026-11-05 06:36 CST: the wallet balance
is the only truth; reconciliation never stops the engine), plus the
2026-11-06 capguard (Binance code 93420018 -> ORDER_CAP_REJECTED
journal only, never a tenor disable, never a halt). Two surgical
additions beyond both parents, both inert in dry mode: (1) D/U
second-layer settlements book the same live recon flows as the
minute-close settlement path (the v5 shadow never ran live, so its
D settlement skipped the flow model; unbooked, every D/U win credit
would read as an unexplained surplus); (2) the v3 assembly-level
DISABLE_60M pre-filter, which the v4 assembly had dropped.

Live/dry is decided per order by armed(): token.json present +
ARM present + no HALT / TOKEN_EXPIRED marker. Stake is the one
sanctioned config item (config.json, stake_u in {5, 10, 25}); every
guardrail is hardcoded. Data: fapi indexPriceKlines (public),
perp quote volume both coins, BTC openInterestHist, plus the spot
1s second layer for TF cells and D/U pricing/settlement (Binance
settles event contracts on the index; the D/U second-level caliber
is the research sec_signed caliber, spot 1s as its live feed -
identical construction to the deployed v5 shadow).

v5.2 build (build_v52.py, from this baseline): drop cell
F24E__L1a_combo_du, add guest cell GX_BTC_15m_BF_H60
(15m body-fade x strong trend, EXP_G) with its generator
ported into _ingest (eval_gx15); daily counters renamed
daily_counters_v52.json. Nothing else differs.

v5.2 round-2 build (build_v52r2.py, from engine_v52):
the single accepted DVOL conditioning deletion -
TF_ETHETH_W30_q99_10m_combo candidates are vetoed in
DVOL panic minutes (own-coin Deribit DVOL hourly,
trailing-720h lpct/cpct >= 0.90; v52_r2_select marking
ported verbatim as dvol_mark). Live feed = the same
Deribit public DVOL series as the research data
(dvol_cache.json in BASE, refreshed in the poll loop);
replay harnesses inject the series directly.

v5.2 round-3 build (build_v52r3.py, from engine_v52r2):
add guest cell AX_ETH_W30q95_S10 (EXP_A taker-flow
fade: trailing-30m perp taker-buy share at its own
trailing-30d binned rank >= 0.95, 3h-slope rank > 2/3
background, fade short H10, census cooldown 10m;
eval_ax in _ingest) with its generator ported
verbatim; new perp taker-buy quote series (kline
field 10, ETH only, perptbq_<coin>.csv) feeds it.
Adopted under the 2026-11-07 user ruling (bleed-day
gate relaxed for this candidate only).

v5.2 round-4 build (build_v52r4.py, from engine_v52r3):
add guest cell AX_BTC_W30q95_S10 (the BTC twin of
the r3 AX cell: same EXP_A taker-flow fade -
trailing-30m perp taker-buy share at its own
trailing-30d binned rank >= 0.95, 3h-slope rank
> 2/3 background, fade short H10, census cooldown
10m; eval_axb in _ingest, state slot _axb) with
its generator ported verbatim; the perp taker-buy
quote series (kline field 10) now feeds BOTH
coins (r3: ETH only). Adopted under the
2026-11-07 10:45 user ruling (bleed-day gate
relaxed, same caliber as the ETH twin; its only
standard-gate failure on the r3 base was bleed
day 2026-06-05, -1.0 units).

v5.2 round-5 build (build_v52r5.py, from engine_v52r4):
cell v4_05 restored from its L1a state variant
(PC60E__L1a_align4h_against) to the ungated base
form PC60E - htf removed; PLAY_GATES has no entry
for the mother play, so the l1a pre-path stays a
no-op and the cell fires on the full mother stream.
The round-5 menu's only stacked change (all gates
passed on the R4 base: sub +4.0 / ext +19.0 units;
V52_ROUND5.md). evpb 0.1177 (base form, sub-window
per-bet EV 0.1177083333, n=384).
"""
import bisect
from array import array
import heapq
import csv
import glob
import hashlib
import hmac
import http.client
import itertools
import json
import math
import os
import pickle
import signal
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from datetime import datetime, timezone

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)
BASE = (os.path.dirname(SRC_DIR)
        if os.path.basename(SRC_DIR) == "src" else SRC_DIR)
CONFIG_DIR = os.path.join(BASE, "config")
CONTROL_DIR = os.path.join(BASE, "control")
DATA_DIR = os.path.join(BASE, "data")
RUNTIME_DIR = os.path.join(BASE, "runtime")
LOGS_DIR = os.path.join(BASE, "logs")
for _d in (CONFIG_DIR, CONTROL_DIR, DATA_DIR, RUNTIME_DIR, LOGS_DIR):
    os.makedirs(_d, exist_ok=True)
MIN_MS = 60000

# ---- audit-fix batch 2026-11-15 (M1/M2(b)/S1/S2/m1/m2/m3) ----
# TF_KEEP_SEC (S2): TF second-series rolling keep. Thresholds
# read the trailing 30d, so 32d (30d window + 2d margin) is
# the floor; detection reads forward from tf_cursor only.
TF_KEEP_SEC = 32 * 86400
# DRY_SETTLES_BASELINE (m2): dry-run settles baked into
# counters.settles at the 2026-11-14 v6.5 arming (62).
# Display-only reference — the engine never subtracts it
# from its own accounting; the panel reads settles from
# the journal, not from this counter (verified 2026-11-15).
DRY_SETTLES_BASELINE = 62


def _weekday_utc(ms):
    import datetime as _dt
    return _dt.datetime.utcfromtimestamp(ms / 1000).weekday()
MARK_MIN = 5
WARMUP_MIN = 90 * 1440          # trailing 90 days, in minutes
READY_N = 20000                 # study readiness gate on |r5| sample count
EPS = 0.0002                    # HISTORICAL tie band - no longer used
                                # anywhere in settlement (user order
                                # 2026-11-04: exact price comparison,
                                # matching Binance's actual settlement)
POLL_SEC = 60

POLL_PHASE = 35          # 2026-11-07 de-rate: this engine polls at
                              # second :35 of each minute (idle slot per
                              # V6_DATA_FEED_PROPOSAL); the five hk-02
                              # shadows hold phases 5/17/29/41/53 and
                              # the poll period is 60 s (was 20 s, all
                              # engines at once) after the 2026-11-07
                              # fapi IP ban.


def _poll_sleep():
    """Seconds until this engine's next poll phase (minute + POLL_PHASE)."""
    now = time.time()
    nxt = int(now // POLL_SEC) * POLL_SEC + POLL_PHASE
    if nxt <= now:
        nxt += POLL_SEC
    return max(1.0, nxt - now)


HOSTS = ["https://fapi.binance.com", "https://data-api.binance.vision"]
COINS = ["BTCUSDT", "ETHUSDT"]
LOG_KEEP_DAYS = 30
RUN_ANTI = 10                   # anti-overlap minutes for H=10 streams
BARS_KEEP = 2200                # bars retained per coin (fbk24 range
                                # deque references bars up to 1439 back)

# ---- guardrails / order constants ----
# Stake is the ONE sanctioned config item (config.json, stake_u in {5, 10, 25});
# every other guardrail here is hardcoded and cannot be loosened by config.
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
ALLOWED_STAKES = (5, 10, 15, 20, 25, 30, 40, 50, 75, 100, 250)
PAYOUT_10M = "0.80"
TIME_INCREMENTS = "TEN_MINUTE"
H_MIN = 10
CAPW = 10    # study5.assemble cap_window: the assembly 5-cap counts
             # [trig, trig+10min) occupancy for EVERY cell, incl. the
             # 30m/60m cells (research construction; see header note)
MAX_OPEN = 5
RECON_MISMATCH_PATH = os.path.join(CONTROL_DIR, "RECON_MISMATCH")
                                # legacy: since the 2026-11-05
                                # balance-caliber amendment this marker
                                # is never written and never stops the
                                # engine; the constant remains only so
                                # archived marker files keep a name
API_JSON_PATH = "/root/.binance/api.json"
RECON_TOL_U = 0.5               # recon tolerance (flow model, 2026-11-04):
                                # booked flows are exact (stake 10 / win
                                # credit 18 / lose 0 / tie 10), so 0.5U only
                                # absorbs balance-read timing jitter; any
                                # missing settlement credit moves >= 8U and
                                # still trips the mismatch stop
RECON_MIN_AGE_SEC = 120         # settlement credit lag guard
RECON_ATTRIB_GRACE_SEC = 600    # balance-caliber (2026-11-05): a
                                # missing settlement credit gets 10
                                # minutes to land before recon books
                                # the bet by the wallet figure
PLACE_VERIFY_READS = 8          # balance-verified placement: post-send
PLACE_VERIFY_SLEEP_SEC = 4      # balance re-reads (~8 x 4s window)
ORDER_URL = ("https://www.binance.com/bapi/futures/v2/private/future/"
             "event-contract/place-order")
TOKEN_PATH = os.path.join(CONTROL_DIR, "token.json")
ARM_PATH = os.path.join(CONTROL_DIR, "ARM")
BOOTSTRAP_SNAP_VERSION = "a90_snap_v1"
BOOTSTRAP_SNAP_MAX_AGE_SEC = 7 * 86400
_CS_FH_ATTRS = ("csv_fh", "perpvol_fh", "perptbq_fh", "oi_fh")
_SNAP_ENG_ATTRS = (
    "hist", "xpulse", "deferred",
    "_gx", "_ax", "_axb", "_w3",
    "_gov", "_govu",
    "htf_cache", "htf_derived", "pce_bounds_cache",
)

HALT_PATH = os.path.join(CONTROL_DIR, "HALT")
DISABLE_60M_PATH = os.path.join(CONTROL_DIR, "DISABLE_60M")
DISABLE_CELLS_PATH = os.path.join(CONFIG_DIR, "DISABLE_CELLS")
TOKEN_EXPIRED_PATH = os.path.join(CONTROL_DIR, "TOKEN_EXPIRED")
WEB_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36")
AUTH_HINTS = ("unauthorized", "not logged", "please log in", "login",
              "session", "csrf", "token", "signature")

# ---- v3 plays (round-8 assembly; v3_composition.json, 38 cells) ----
# play -> (tenor minutes H, timeIncrements, payoutRatio str, payout
# float, research cell id). UNVERIFIED order parameters (see header):
# "THIRTY_MINUTE" and "SIXTY_MINUTE" are inferred from the TEN_MINUTE
# naming pattern and have never been observed on the wire; the 30m
# payoutRatio "0.85" is likewise inferred. TEN_MINUTE / "0.80" are the
# only verified values. Any abnormal non-10m send HALTs everything.
PLAY_INFO = {
    # --- the 13 v2 cells, play names unchanged from v2 ---
    "btc_fbk4w5_fade":      (10, "TEN_MINUTE", "0.80", 0.80, "F5B"),
    "eth_fbk4w5_fade":      (10, "TEN_MINUTE", "0.80", 0.80, "F5E"),
    "btc_fbk4_fade":        (10, "TEN_MINUTE", "0.80", 0.80, "F4B"),
    "eth_fbk4_fade":        (10, "TEN_MINUTE", "0.80", 0.80, "F4E"),
    "btc_fbk2_fade":        (10, "TEN_MINUTE", "0.80", 0.80, "F2B"),
    "btc_fbk8_fade":        (10, "TEN_MINUTE", "0.80", 0.80, "F8B"),
    "eth_fbk8_fade":        (10, "TEN_MINUTE", "0.80", 0.80, "F8E"),
    "btc_fbk24_fade":       (10, "TEN_MINUTE", "0.80", 0.80, "F24B"),
    "eth_fbk24_fade":       (10, "TEN_MINUTE", "0.80", 0.80, "F24E"),
    "eth_pulseC975_fade":   (10, "TEN_MINUTE", "0.80", 0.80, "PCE"),
    "eth_pulseC975_fade60": (60, "ONE_HOUR", "0.85", 0.85, "PC60E"),
    "btc_run3q90_genuine":  (10, "TEN_MINUTE", "0.80", 0.80, "C1G"),
    "eth_dipBq975_bounce":  (10, "TEN_MINUTE", "0.80", 0.80, "DBE"),
    # --- 25 new cells (round-7 census / new families) ---
    "btc_fbk24w2_fade60":   (60, "ONE_HOUR", "0.85", 0.85, "fbk24w2_all|BTC|60"),
    "eth_fbk8w2_fade":      (10, "TEN_MINUTE", "0.80", 0.80, "fbk8w2_all|ETH|10"),
    "eth_fbk8w5_fade":      (10, "TEN_MINUTE", "0.80", 0.80, "fbk8w5_all|ETH|10"),
    "btc_fbk8w5_fade60":    (60, "ONE_HOUR", "0.85", 0.85, "fbk8w5_all|BTC|60"),
    "eth_fbk4x2_fade":      (10, "TEN_MINUTE", "0.80", 0.80, "fbk4x2_all|ETH|10"),
    "btc_fbk8w2_fade60":    (60, "ONE_HOUR", "0.85", 0.85, "fbk8w2_all|BTC|60"),
    "btc_fbk8w2_fade30":    (30, "THIRTY_MINUTE", "0.85", 0.85, "fbk8w2_all|BTC|30"),
    "btc_fbk8w6_fade":      (10, "TEN_MINUTE", "0.80", 0.80, "fbk8w6_all|BTC|10"),
    "eth_fbk4_fade30":      (30, "THIRTY_MINUTE", "0.85", 0.85, "fbk4_all|ETH|30"),
    "eth_clxR_fade30":      (30, "THIRTY_MINUTE", "0.85", 0.85, "clxR|ETH|30"),
    "btc_fbk4w2_fade60":    (60, "ONE_HOUR", "0.85", 0.85, "fbk4w2_all|BTC|60"),
    "btc_fbk4x2_fade":      (10, "TEN_MINUTE", "0.80", 0.80, "fbk4x2_all|BTC|10"),
    "btc_fbk4w5_fade60":    (60, "ONE_HOUR", "0.85", 0.85, "fbk4w5_all|BTC|60"),
    "eth_fbk4w2_fade60":    (60, "ONE_HOUR", "0.85", 0.85, "fbk4w2_all|ETH|60"),
    "btc_fbk2w2_fade30":    (30, "THIRTY_MINUTE", "0.85", 0.85, "fbk2w2_all|BTC|30"),
    "eth_fbk24w5_fade60":   (60, "ONE_HOUR", "0.85", 0.85, "fbk24w5_all|ETH|60"),
    "btc_vsBrkR_fade":      (10, "TEN_MINUTE", "0.80", 0.80, "vsBrkR|BTC|10"),
    "eth_fbk8w5_fade60":    (60, "ONE_HOUR", "0.85", 0.85, "fbk8w5_all|ETH|60"),
    "eth_runM_n3q95_fade30": (30, "THIRTY_MINUTE", "0.85", 0.85, "runM_n3_q95_r|ETH|30"),
    "btc_clxR_fade30":      (30, "THIRTY_MINUTE", "0.85", 0.85, "clxR|BTC|30"),
    "btc_xPulseR_fade60":   (60, "ONE_HOUR", "0.85", 0.85, "xPulseR_eth2btc|BTC|60"),
    "eth_vsBrkR_fade30":    (30, "THIRTY_MINUTE", "0.85", 0.85, "vsBrkR|ETH|30"),
    "eth_vsClxR_fade60":    (60, "ONE_HOUR", "0.85", 0.85, "vsClxR|ETH|60"),
    "eth_runM_n4q85_fade60": (60, "ONE_HOUR", "0.85", 0.85, "runM_n4_q85_r|ETH|60"),
    "btc_oiF_follow30":     (30, "THIRTY_MINUTE", "0.85", 0.85, "oiF|BTC|30"),
}
# Round-8 assembly priorities (v3_composition.json, verbatim - do not
# renumber). Unique within each coin; the cross-coin duplicate 91
# (DBE on ETH, btc_fbk4w2_fade60 on BTC) is by design.
PLAY_PRIO = {"btc_fbk4w5_fade": 0, "eth_fbk4w5_fade": 1,
             "btc_fbk4_fade": 2, "eth_fbk4_fade": 3,
             "btc_fbk2_fade": 4, "btc_fbk8_fade": 5, "eth_fbk8_fade": 6,
             "btc_fbk24_fade": 7, "eth_fbk24_fade": 8,
             "eth_pulseC975_fade": 9, "eth_pulseC975_fade60": 10,
             "btc_fbk24w2_fade60": 21, "eth_fbk8w2_fade": 24,
             "eth_fbk8w5_fade": 31, "btc_fbk8w5_fade60": 34,
             "eth_fbk4x2_fade": 35, "btc_fbk8w2_fade60": 38,
             "btc_fbk8w2_fade30": 57, "btc_fbk8w6_fade": 71,
             "eth_fbk4_fade30": 79, "eth_clxR_fade30": 85,
             "btc_run3q90_genuine": 90, "eth_dipBq975_bounce": 91,
             "btc_fbk4w2_fade60": 91, "btc_fbk4x2_fade": 102,
             "btc_fbk4w5_fade60": 103, "eth_fbk4w2_fade60": 109,
             "btc_fbk2w2_fade30": 111, "eth_fbk24w5_fade60": 112,
             "btc_vsBrkR_fade": 116, "eth_fbk8w5_fade60": 117,
             "eth_runM_n3q95_fade30": 119, "btc_clxR_fade30": 127,
             "btc_xPulseR_fade60": 135, "eth_vsBrkR_fade30": 136,
             "eth_vsClxR_fade60": 144, "eth_runM_n4q85_fade60": 148,
             "btc_oiF_follow30": 150}
# Research strat name per play (anti-overlap chain identity, and the
# stream the round-7 book settled per (strat, tenor)).
PLAY_STRAT = {
    "btc_fbk4w5_fade": "fbk4w5_all", "eth_fbk4w5_fade": "fbk4w5_all",
    "btc_fbk4_fade": "fbk4_all", "eth_fbk4_fade": "fbk4_all",
    "btc_fbk2_fade": "fbk2_all", "btc_fbk8_fade": "fbk8_all",
    "eth_fbk8_fade": "fbk8_all", "btc_fbk24_fade": "fbk24_all",
    "eth_fbk24_fade": "fbk24_all",
    "eth_pulseC975_fade": "pulseC975_r", "eth_pulseC975_fade60": "pulseC975_r",
    "btc_run3q90_genuine": "run_n3_q90_f", "eth_dipBq975_bounce": "dipB_q975",
    "btc_fbk24w2_fade60": "fbk24w2_all", "eth_fbk8w2_fade": "fbk8w2_all",
    "eth_fbk8w5_fade": "fbk8w5_all", "btc_fbk8w5_fade60": "fbk8w5_all",
    "eth_fbk4x2_fade": "fbk4x2_all", "btc_fbk8w2_fade60": "fbk8w2_all",
    "btc_fbk8w2_fade30": "fbk8w2_all", "btc_fbk8w6_fade": "fbk8w6_all",
    "eth_fbk4_fade30": "fbk4_all", "eth_clxR_fade30": "clxR",
    "btc_fbk4w2_fade60": "fbk4w2_all", "btc_fbk4x2_fade": "fbk4x2_all",
    "btc_fbk4w5_fade60": "fbk4w5_all", "eth_fbk4w2_fade60": "fbk4w2_all",
    "btc_fbk2w2_fade30": "fbk2w2_all", "eth_fbk24w5_fade60": "fbk24w5_all",
    "btc_vsBrkR_fade": "vsBrkR", "eth_fbk8w5_fade60": "fbk8w5_all",
    "eth_runM_n3q95_fade30": "runM_n3_q95_r", "btc_clxR_fade30": "clxR",
    "btc_xPulseR_fade60": "xPulseR_eth2btc", "eth_vsBrkR_fade30": "vsBrkR",
    "eth_vsClxR_fade60": "vsClxR", "eth_runM_n4q85_fade60": "runM_n4_q85_r",
    "btc_oiF_follow30": "oiF",
}
# Per-cell gates (v3_composition.json "gates" / "gate_variant_raw",
# applied to candidates before assembly, round8 apply_variant
# semantics). Keys: trap=(lo, hi) vratio band [lo, hi) excluded
# (INV1 multi-band form; the legacy trap is the (1.3, 2.0) band);
# weekday = Beijing weekdays excluded (Mon=0); bjblock = Beijing
# 4-hour blocks excluded (block = Beijing hour // 4; this one key
# carries both the legacy exclude_bjblock variants and INV2's
# exclude_hourblock_beijing_NEW - same numeric rule in the research
# gate code); state_excl / state_only = INV3-family ax_state routing
# (study7_lib.attach_axes states). vratio unmeasurable -> bet kept.
PLAY_GATES = {
    "btc_fbk4w5_fade": {"weekday": {0, 3}, "state_excl": {"vol_dn"},
                        "bjblock": {4}},
    "eth_fbk4w5_fade": {"trap": (1.2, 2.0),
                        "state_excl": {"drift_dn_lowvol", "drift_up_lowvol"}},
    "btc_fbk4_fade": {"bjblock": {2}},
    "eth_fbk4_fade": {"trap": (1.3, 2.0), "weekday": {0}, "bjblock": {3, 4}},
    "btc_fbk8_fade": {"trap": (1.5, 2.5), "bjblock": {0}},
    "eth_fbk8_fade": {"state_only": {"drift_dn_lowvol"}},
    "btc_fbk24_fade": {"state_only": {"vol_up"}},
    "eth_fbk24_fade": {"trap": (1.5, 2.5), "bjblock": {2}},
    "eth_pulseC975_fade": {"weekday": {2}, "bjblock": {5}},
    "btc_fbk24w2_fade60": {"trap": (1.3, 3.0)},
    "eth_fbk8w5_fade": {"trap": (1.3, 2.0)},
    "btc_fbk8w2_fade30": {"trap": (1.3, 2.0)},
    "btc_fbk8w6_fade": {"trap": (1.3, 2.0)},
    "eth_fbk4w2_fade60": {"trap": (1.3, 3.0)},
}
# fbk streams per coin: (range lookback L, reclaim window W, strat tag).
# Only the (L, W) pairs that feed a v3 cell on that coin are tracked
# (study7_gen generates every W in {2,3,4,5,6} for every L; the
# pending lists are independent per (L, W), so omitting unused pairs
# changes nothing).
FBK_STRATS = {"BTCUSDT": [(120, 2, "fbk2w2"), (120, 3, "fbk2"),
                          (240, 2, "fbk4w2"), (240, 3, "fbk4"),
                          (240, 5, "fbk4w5"), (240, 6, "fbk4w6"), (480, 2, "fbk8w2"),
                          (480, 3, "fbk8"), (480, 5, "fbk8w5"),
                          (480, 6, "fbk8w6"), (1440, 2, "fbk24w2"),
                          (1440, 3, "fbk24"), (1440, 5, "fbk24w5")],
              "ETHUSDT": [(240, 2, "fbk4w2"), (240, 3, "fbk4"),
                          (240, 4, "fbk4w4"), (240, 5, "fbk4w5"), (480, 2, "fbk8w2"),
                          (480, 3, "fbk8"), (480, 4, "fbk8w4"), (480, 5, "fbk8w5"),
                          (1440, 2, "fbk24w2"), (1440, 3, "fbk24"),
                          (1440, 5, "fbk24w5")]}
FBK_PLAYS = {}   # (coin, strat tag) -> [play names fed by the stream]
FBKX2_PLAYS = {}  # (coin, "fbk4x2") -> [re-poke subset plays]
for _play, _strat in PLAY_STRAT.items():
    if _strat.startswith("fbk") and _strat.endswith("_all"):
        _tag = _strat[:-4]
        _coin = "BTCUSDT" if _play.startswith("btc_") else "ETHUSDT"
        if _strat == "fbk4x2_all":
            FBKX2_PLAYS.setdefault((_coin, "fbk4x2"), []).append(_play)
        else:
            FBK_PLAYS.setdefault((_coin, _tag), []).append(_play)
VOL_BASE_MIN_N = 500   # study6_worker: the vratio baseline snapshot is
                       # taken once the trailing-30d mark sample count
                       # reaches 500


def log(msg):
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"[{ts}] {msg}", flush=True)


def _load_stake():
    """Stake config: config.json {"stake_u": 5|10|25}. Default 10 when
    the file is absent. An explicitly configured value outside
    ALLOWED_STAKES, or an unreadable config file, is a STARTUP
    ERROR (audit m3, 2026-11-15): the old silent fallback to
    10U hid a misconfiguration. The sanctioned live value
    stake_u=5 boots unchanged."""
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            v = json.load(f).get("stake_u")
    except FileNotFoundError:
        return 10, "config.json absent, default 10"
    except Exception as e:  # noqa: BLE001
        raise ValueError(
            f"config.json unreadable ({type(e).__name__}); refusing "
            "to start with an unknown stake (audit m3)") from e
    if v in ALLOWED_STAKES:
        return int(v), f"config.json stake_u={v}"
    raise ValueError(
        f"config.json stake_u={v!r} not in {ALLOWED_STAKES}; refusing "
        "to start (audit m3)")


STAKE_U, STAKE_CFG_NOTE = _load_stake()
STAKE_STR = str(STAKE_U)
WIN_PNL_U = round(0.8 * STAKE_U, 2)     # win pays stake x payoutRatio (0.80)
LOSE_PNL_U = -float(STAKE_U)            # loss costs the whole stake

# ================= v6 additions (build_v6.py) =================
# TA structure labels G5/G6 (verbatim port: ta_structure_port.py in this
# dir) + pluggable tiering. Tiering contract (config.json "tiering"):
#   {"mode": "group_roll"|"fixed_c"|"flat", "state_file": "tier_state.json"}
# Stakes are ABSOLUTE 5/10/25 by tier (registry tiering_layer v1.0;
# shape measured in TIER_SHAPE.md - mid 15->10 is the key lever).
def _v6_cfg():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return {}

V6_CFG = _v6_cfg()
TIERING_CFG = V6_CFG.get("tiering") or {"mode": "flat"}


def _load_tier_stakes(cfg):
    raw = (cfg or {}).get("stakes_u")
    if isinstance(raw, list) and len(raw) == 3 and all(
            isinstance(x, (int, float)) and int(x) in ALLOWED_STAKES
            for x in raw):
        return {0: int(raw[0]), 1: int(raw[1]), 2: int(raw[2])}
    return {0: 10, 1: 20, 2: 50}


TIER_STAKES = _load_tier_stakes(TIERING_CFG)
_tier_state = {"mtime": None, "data": None}
_fixed_map = {"mtime": None, "data": None}

def _load_json_hot(path, cache):
    try:
        m = os.path.getmtime(path)
    except OSError:
        return cache["data"]
    if cache["mtime"] != m:
        try:
            with open(path, encoding="utf-8") as f:
                cache["data"] = json.load(f)
            cache["mtime"] = m
        except Exception as e:  # noqa: BLE001
            log(f"v6 tiering: cannot read {path}: {e}")
    return cache["data"]

def resolve_stake(play, coin):
    """(stake_u, tier, mode) for an order of `play` on `coin`."""
    mode = TIERING_CFG.get("mode", "flat")
    if mode == "flat":
        return STAKE_U, None, "flat"
    if play in GUEST_PLAYS:
        # v6.5 guests: family tier pinned by composition spec.
        return TIER_STAKES.get(2, 5), 2, mode + ":guest_pin"
    cell = CELL_BY_PLAY.get(play)
    if cell is not None:
        key, gov = cell["cell_id"], None
    elif play.startswith("v5_D30"):
        key, gov = None, "D30"
    elif play.startswith("v5_U30"):
        key, gov = None, "U30"
    else:
        return STAKE_U, None, mode + ":unknown-play"
    if mode == "fixed_c":
        m = _load_json_hot(os.path.join(CONFIG_DIR, "fixed_c_map_v6.json"),
                           _fixed_map)
        t = ((m or {}).get("tier_by_cid") or {}).get(gov or key, 1)
        return TIER_STAKES.get(t, 5), t, "fixed_c"
    if mode == "group_roll":
        st = _load_json_hot(os.path.join(
            CONFIG_DIR, TIERING_CFG.get("state_file", "tier_state.json")),
            _tier_state)
        data = st or {}
        if gov:
            t = (data.get("governor_tiers") or {}).get(
                f"{coin[:3]}|{gov}")
            if t is None:
                t = (data.get("cell_tiers") or {}).get(gov, 1)
        else:
            t = (data.get("cell_tiers") or {}).get(key, 1)
        return TIER_STAKES.get(t, 5), t, "group_roll"
    return STAKE_U, None, mode + ":unrecognized"


def stake_for_order(order):
    """Stake an existing order record was placed at. Orders booked
    before the S1 change carry no stake_u field and were all placed
    at the flat base stake."""
    try:
        return float(order.get("stake_u", STAKE_U))
    except Exception:  # noqa: BLE001
        return float(STAKE_U)


def fmt_stake(v):
    """Order-amount string: 15.0 -> '15', 5.0 -> '5', 25.0 ->
    '25' (a mid-tier order body stays byte-identical to the
    pre-tier engine)."""
    s = f"{float(v):.2f}".rstrip("0").rstrip(".")
    return s if s else "0"


class _TaLabels:
    """1h structure labels (tf=60) for TA gates. Data: seed idx csv
    (research source, ta_seed_idx_<PAIR>.csv) merged with the engine's
    own bars csv (bars win on overlap). Causal by construction
    (verbatim port). Fail-open: any failure -> None -> the gate does
    not sit out; the failure is logged once per distinct error."""
    def __init__(self):
        self.lab = {}
        self.covered = {}
        self.err = None

    def _compute(self, coin):
        import numpy as np
        import ta_structure_port as _tap
        rows = {}
        seed = os.path.join(DATA_DIR, f"ta_seed_idx_{coin}.csv")
        if os.path.exists(seed):
            with open(seed) as f:
                next(f)
                for line in f:
                    p = line.split(",")
                    rows[int(p[0]) // 60000] = (float(p[1]), float(p[2]),
                                                float(p[3]))
        bars = os.path.join(DATA_DIR, f"bars_{coin}.csv")
        if os.path.exists(bars):
            with open(bars) as f:
                next(f)
                for line in f:
                    p = line.split(",")
                    rows[int(p[0]) // 60000] = (float(p[2]), float(p[3]),
                                                float(p[4]))
        if not rows:
            raise RuntimeError("no TA data rows")
        t0m = _tap.T0 // 60000
        n = max(rows) - t0m + 1
        H = np.full(n, np.nan); L = np.full(n, np.nan)
        C = np.full(n, np.nan)
        for m, (h, l, c) in rows.items():
            if m >= t0m:
                H[m - t0m] = h; L[m - t0m] = l; C[m - t0m] = c
        O = np.concatenate([[C[np.isfinite(C)][0]], C[:-1]])
        self.lab[coin] = _tap.lab60_from_ohlc(O, H, L, C)
        self.covered[coin] = max(rows)

    def label(self, coin, trig_idx):
        try:
            if coin not in self.covered or trig_idx > self.covered[coin]:
                self._compute(coin)
            import ta_structure_port as _tap
            i = trig_idx - _tap.T0 // 60000
            if 0 <= i < len(self.lab[coin]):
                return int(self.lab[coin][i])
        except Exception as e:  # noqa: BLE001
            if self.err != str(e):
                self.err = str(e)
                log(f"v6 TA labels unavailable ({type(e).__name__}: {e}); "
                    f"TA gates fail-open")
        return None

_TA = _TaLabels()

def ta_label_for(coin, trig_idx):
    return _TA.label(coin, trig_idx)

DAILY_LOSS_HALT_U = float("-inf")  # REVOKED 2026-11-04 17:19 CST by user
# order ("no auto-stop"): daily-loss auto-halt disabled - set to -inf so
# check_daily_loss_halt() can never fire; daily realized P&L is still
# booked to journal/state, it just never blocks orders or writes HALT.


def quantile(sorted_list, p):
    if not sorted_list:
        return None
    return sorted_list[min(len(sorted_list) - 1, int(p * len(sorted_list)))]


class Dist:
    """Trailing distribution of (mark_idx, value), study3.py semantics."""

    def __init__(self):
        self.items = []   # [(mark_idx, value)] in insertion order
        self.sorted = []
        self.head = 0

    def expire(self, cutoff_idx):
        while self.head < len(self.items) and self.items[self.head][0] <= cutoff_idx:
            v = self.items[self.head][1]
            j = bisect.bisect_left(self.sorted, v)
            if j < len(self.sorted) and self.sorted[j] == v:
                del self.sorted[j]
            self.head += 1
        if self.head > 4096 and self.head * 2 >= len(self.items):
            self.items = self.items[self.head:]
            self.head = 0

    def add(self, idx, v):
        self.items.append((idx, v))
        bisect.insort(self.sorted, v)

    def q(self, p):
        return quantile(self.sorted, p)

    def pct_of(self, v):
        # study7_worker Dist.pct_of (axes width percentile)
        if not self.sorted:
            return None
        return bisect.bisect_left(self.sorted, v) / len(self.sorted)

    def median(self):
        return quantile(self.sorted, 0.5)

    def __len__(self):
        return len(self.sorted)


def fetch_live_index_price(symbol):
    """Fetch real-time Binance Futures Index Price (fapi/v1/premiumIndex -> indexPrice),
    the exact reference price Binance Event Contracts use for strike & settlement."""
    url = f"https://fapi.binance.com/fapi/v1/premiumIndex?symbol={symbol}"
    req = urllib.request.Request(url, headers={"User-Agent": "event-engine/1.0"})
    with urllib.request.urlopen(req, timeout=6) as r:
        data = json.loads(r.read().decode())
    px = float(data["indexPrice"])
    ts_ms = int(data.get("time") or int(time.time() * 1000))
    return px, ts_ms


def _load_paper_sim_cfg():
    raw = (_v6_cfg().get("paper_sim") or {}) if isinstance(_v6_cfg(), dict) else {}
    return {
        "enabled": bool(raw.get("enabled", False)),
        "initial_bankroll_u": float(raw.get("initial_bankroll_u", 4000.0)),
        "order_delay_sec": max(0.0, float(raw.get("order_delay_sec", 2.0))),
        "adverse_slip_bps": max(0.0, float(raw.get("adverse_slip_bps", 0.0))),
    }


def fetch_klines(pair, limit, start_ms=None):
    q = f"pair={pair}&interval=1m&limit={limit}"
    if start_ms is not None:
        q += f"&startTime={start_ms}"
    last_err = first_err = None
    for host in HOSTS:
        url = f"{host}/fapi/v1/indexPriceKlines?{q}"
        req = urllib.request.Request(url, headers={"User-Agent": "event-engine/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=12) as r:
                return json.loads(r.read().decode())
        except Exception as e:  # noqa: BLE001 - try next host, report later
            last_err = e
            if first_err is None:
                first_err = e
    raise first_err if first_err is not None else last_err


def fetch_perp_klines(pair, limit, start_ms=None):
    """Perp (USD-M futures) 1m klines - only the quote volume (field 7)
    is consumed, as the vratio / volume-surge input (both coins)."""
    q = f"symbol={pair}&interval=1m&limit={limit}"
    if start_ms is not None:
        q += f"&startTime={start_ms}"
    last_err = first_err = None
    for host in HOSTS:
        url = f"{host}/fapi/v1/klines?{q}"
        req = urllib.request.Request(url, headers={"User-Agent": "event-engine/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=12) as r:
                return json.loads(r.read().decode())
        except Exception as e:  # noqa: BLE001 - try next host, report later
            last_err = e
            if first_err is None:
                first_err = e
    raise first_err if first_err is not None else last_err


def fetch_oi_hist(pair, limit=100):
    """Futures-metrics open interest (fapi openInterestHist, 5m
    period): the live continuation of the vision metrics series
    (sumOpenInterestValue) that study7_extra consumed. Returns rows
    of (timestamp_ms, sum_open_interest_value)."""
    q = f"symbol={pair}&period=5m&limit={limit}"
    last_err = None
    for host in HOSTS:
        url = f"{host}/futures/data/openInterestHist?{q}"
        req = urllib.request.Request(url, headers={"User-Agent": "event-engine/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=12) as r:
                rows = json.loads(r.read().decode())
            return [(int(x["timestamp"]), float(x["sumOpenInterestValue"]))
                    for x in rows]
        except Exception as e:  # noqa: BLE001 - try next host
            last_err = e
    raise last_err


class CoinState:
    def __init__(self, coin):
        self.coin = coin
        self.bars = {}            # bar_idx -> (o, h, l, c), recent only
        self.last_closed_idx = None
        self.partial = None       # (bar_idx, o, h, l, c) in-progress bar
        self.partial_ts = None    # wall-clock time of last partial refresh
        self.d5 = Dist()
        self.d15 = Dist()
        self.d20 = Dist()
        self.d25 = Dist()
        self.drv = Dist()
        self.r5_hist = {}         # mark_idx -> r5 (signed) or None
        self.snap = {}            # mark_idx -> threshold snapshot dict
        self.vol = {}             # mark_idx -> "high"/"low"/None
        self.last_mark = None     # last processed mark idx
        self.windows = []         # armed run windows (BTC run3 only, v2)
        # fake-breakout state, per (L, W) stream (study6_gen pass 2):
        # rolling L-bar range deques over the contiguous segment, and a
        # pending-poke list per (L, W) - the W variants of one L evolve
        # independently, exactly as in the generator.
        self.fbk_maxdq = {}       # L -> deque of bar idx (decreasing highs)
        self.fbk_mindq = {}       # L -> deque of bar idx (increasing lows)
        self.fbk_pend = {}        # (L, W) -> {"up": [(poke, lvl)], "dn": []}
        for (L, W, _tag) in FBK_STRATS[coin]:
            self.fbk_maxdq.setdefault(L, deque())
            self.fbk_mindq.setdefault(L, deque())
            self.fbk_pend[(L, W)] = {"up": [], "dn": []}
        self.fbk_seg_start = None
        self.fbk_prev_idx = None
        # vratio state (perp quote volume; v3 populates BOTH coins -
        # BTC fbk cells carry trap bands too, and vsBrkR/vsClxR read
        # each coin's own volume)
        self.qv = {}              # bar_idx -> perp quote volume (USDT)
        self.tbq = {}             # bar_idx -> perp taker-buy quote
                                  # volume (USDT); AX input (r3 ETH / r4 BTC)
        self.dvol = Dist()        # (mark_idx, vsum5), trailing 30 days
        self.vol_base = None      # forward-filled 30d median of vsum5
        self.vol_next_mark = None # next 5m mark awaiting volume
                                  # processing (advances on perp data
                                  # alone, NOT on index-bar presence -
                                  # study6_worker samples every mark)
        # v3 axes / state-routing state (study7_lib.build_axes +
        # attach_axes): width-240 percentile distribution sampled at
        # 5m marks (trailing 30d) and its forward-filled percentile.
        self.dw = Dist()          # (mark_idx, width240), trailing 30d
        self.wpct = None          # forward-filled width percentile
        self.wpct_last_mark = None
        # v3 clxR state (study7_newfam): trailing-90d |ret240|
        # distribution at marks and its forward-filled q75 snapshot
        # (snapshot-before-add at each mark).
        self.d240 = Dist()
        self.clx_thr = None
        # v3 extra-family state (study7_extra): |ret15| distribution
        # with the extra book's own feed order (evaluate -> add ->
        # expire), and the BTC open-interest change distribution.
        self.d15x = Dist()
        self.doi = Dist()         # (mark_idx, oi 1h change), BTC only
        self.oi = {}              # bar_idx -> futures-metrics OI value
        self.oi_keys = []         # sorted(self.oi), maintained on add
        self.oi_path = os.path.join(DATA_DIR, f"oi_{coin}.csv")
        self.oi_fh = None
        self.csv_path = os.path.join(DATA_DIR, f"bars_{coin}.csv")
        self.csv_fh = None
        self.perpvol_path = os.path.join(DATA_DIR, f"perpvol_{coin}.csv")
        self.perpvol_fh = None
        self.perptbq_path = os.path.join(DATA_DIR, f"perptbq_{coin}.csv")
        self.perptbq_fh = None


# ================= order client =================

class TokenMissing(Exception):
    pass


class AuthFailed(Exception):
    pass


def find_strike(obj, depth=0):
    """Recursively look for a strike-like field in a response payload."""
    if depth > 4:
        return None
    keys = ("strikePrice", "strike", "exercisePrice", "openPrice",
            "entryPrice", "price")
    if isinstance(obj, dict):
        for k in keys:
            if k in obj:
                try:
                    v = float(obj[k])
                    if v > 0:
                        return v
                except (TypeError, ValueError):
                    pass
        for v in obj.values():
            r = find_strike(v, depth + 1)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_strike(v, depth + 1)
            if r is not None:
                return r
    return None


class OrderClient:
    """Web-session bapi place-order client. Fail-closed: without a valid
    token.json it raises TokenMissing and sends nothing.
    Uses a persistent HTTPS keep-alive connection (single-attempt POST,
    never retried) to eliminate cold TCP/TLS handshake latency on low-RTT
    hosts."""

    KEEPALIVE_MAX_IDLE_SEC = 20.0

    def __init__(self):
        self._lock = threading.Lock()
        self._conn = None
        self._conn_ts = 0.0
        parts = urllib.parse.urlsplit(ORDER_URL)
        self._host = parts.netloc
        self._path = parts.path + (f"?{parts.query}" if parts.query else "")

    def _close_conn(self):
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:  # noqa: BLE001
                pass
            self._conn = None
            self._conn_ts = 0.0

    def load_token(self):
        if not os.path.exists(TOKEN_PATH):
            raise TokenMissing("token.json absent")
        try:
            with open(TOKEN_PATH) as f:
                t = json.load(f)
            p20t = t["p20t"]
            csrf = t["csrftoken"]
        except Exception as e:  # noqa: BLE001
            raise TokenMissing(f"token.json unreadable: {type(e).__name__}")
        exp = t.get("expirationTimestamp")
        if exp:
            try:
                if int(exp) <= int(time.time()):
                    raise AuthFailed("token expirationTimestamp in the past")
            except (TypeError, ValueError):
                pass
        return p20t, csrf

    def place(self, coin, direction, time_increments, payout_ratio,
              amount_str=None):
        """Returns (http_status, raw_body_text, parsed_json_or_None, sent_body).
        Raises TokenMissing / AuthFailed before or on auth failure."""
        p20t, csrf = self.load_token()
        body = {"orderAmount": amount_str if amount_str is not None else STAKE_STR,
                "timeIncrements": time_increments,
                "symbolName": coin,
                "payoutRatio": payout_ratio,
                "direction": "LONG" if direction > 0 else "SHORT"}
        payload = json.dumps(body).encode()
        headers = {"content-type": "application/json",
                   "clienttype": "web",
                   "csrftoken": csrf,
                   "cookie": f"p20t={p20t}",
                   "user-agent": WEB_UA,
                   "connection": "keep-alive"}
        with self._lock:
            now = time.time()
            if (self._conn is None
                    or now - self._conn_ts > self.KEEPALIVE_MAX_IDLE_SEC):
                self._close_conn()
                self._conn = http.client.HTTPSConnection(self._host, timeout=15)
            try:
                self._conn.request("POST", self._path, body=payload,
                                   headers=headers)
                resp = self._conn.getresponse()
                raw = resp.read().decode(errors="replace")
                status = resp.status
                self._conn_ts = time.time()
                if resp.will_close:
                    self._close_conn()
            except Exception:
                self._close_conn()
                raise
        if status in (401, 403):
            raise AuthFailed(f"HTTP {status}")
        return status, raw, _try_json(raw), body


def _try_json(raw):
    try:
        return json.loads(raw)
    except Exception:  # noqa: BLE001
        return None


def response_success(parsed):
    if not isinstance(parsed, dict):
        return False
    if parsed.get("success") is True:
        return True
    code = parsed.get("code")
    return code in (0, "0", "000000")


def response_auth_like(status, raw, parsed):
    if status in (401, 403):
        return True
    text = raw.lower() if raw else ""
    return any(h in text for h in AUTH_HINTS) and not response_success(parsed)


def futures_usdt_wallet_balance():
    """Read-only leg of the three-way reconciliation: the master USD-M
    futures USDT wallet balance via the official API (key read locally
    from API_JSON_PATH, never logged)."""
    with open(API_JSON_PATH) as f:
        cred = json.load(f)
    key = cred["api_key"]
    sec = cred["api_secret"].encode()
    p = {"timestamp": int(time.time() * 1000), "recvWindow": 10000}
    qs = urllib.parse.urlencode(p)
    sig = hmac.new(sec, qs.encode(), hashlib.sha256).hexdigest()
    req = urllib.request.Request(
        "https://fapi.binance.com/fapi/v2/balance?" + qs + "&signature=" + sig,
        headers={"X-MBX-APIKEY": key})
    with urllib.request.urlopen(req, timeout=15) as r:
        rows = json.loads(r.read().decode())
    for b in rows:
        if b.get("asset") == "USDT":
            return float(b["balance"])
    return 0.0


# Transplant note (2026-11-07): the income arbiter block below
# and the Engine._arbiter_* methods were transplanted verbatim
# from the v5.1 live engine (md5 759f100bb2e333a06898a739e813219f)
# after the delivered v6 engine was found to contain no arbiter
# implementation at all - see V6_PATCH_20261107.md.
# ================= income arbiter (installed 2026-11-07) =================
# User pick 2026-11-07 02:06 CST: "install the income arbiter into
# the live engine (dual-book gray rollout)" - ARBITER_SHADOW_REPORT
# section 6 is the spec. The arbiter adjudicates placement and
# win/loss from the exchange's signed income ledger (fapi/v1/income
# EVENT_CONTRACTS_ORDER / EVENT_CONTRACTS_PAYOUT rows) bound by
# tradeId, replacing wallet-balance-delta bookkeeping, whose
# same-second race is proven (v4_34, 2026-11-06 16:36:07 UTC).
# The binding core is transplanted from the shadow arbiter (itself
# transplanted from the panel enrich builder; 26/26 historical
# binds + the v4_34 overturn reproduced before install).
#
# Gray rollout via config.json "arbiter_mode":
#   "off"    - pure native bookkeeping (the rollback position;
#              every arbiter hook is a no-op);
#   "dual"   - dual book: the native book stays effective, the
#              arbiter book is computed live at all four points
#              (deduction bind, win/loss verdict, slot release,
#              per-trade recon) and every divergence is journaled
#              (ARBITER_*) and counted - alert only, never a halt;
#   "arbiter"- the arbiter book becomes the book of record at the
#              same four points (bind-first placement with the
#              balance check as fallback, payout-row verdicts,
#              Binance-processed-second slot release); the native
#              paths remain as fallback.
# The mode is re-read from config.json on every engine loop pass,
# so flipping the key IS the rollback switch - no code change and
# no restart needed. Income unreachable / key invalid -> automatic
# fallback to the native path + ARBITER_FALLBACK journal, never a
# halt (balance-is-truth order 2026-11-05, unchanged).
ARBITER_BIND_PRE_MS = 3000      # income row may precede the response stamp
ARBITER_BIND_POST_MS = 45000    # ... or follow it (shadow-arbiter window)
ARBITER_GRACE_SEC = 300         # payout-row grace before a "lose" verdict (Jason 2026-11-27: 600->300, losing pre-settlement wait ~5-6 min)
ARBITER_RELEASE_LAG_MS = 10000  # Binance slot-release lag (calibrated 2026-12-02, cap replay: release = processed-second + tenor + 10s reproduces 12/12 live 93420018 rejections; +0s only 4/12)
ARBITER_INCOME_REFRESH_SEC = 20 # hot-path income cache cadence
ARBITER_INCOME_LOOKBACK_MS = 6 * 3600 * 1000
ARBITER_WATCH_TTL_SEC = 3600    # unresolved bind-watch lifetime


def _load_arbiter_mode():
    """(mode, note) from config.json "arbiter_mode"; an absent or
    invalid key -> "off" (pre-install behavior is the default)."""
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            v = json.load(f).get("arbiter_mode")
        if v in ("off", "dual", "arbiter"):
            return v, f"config.json arbiter_mode={v}"
        if v is None:
            return "off", "config.json has no arbiter_mode, default off"
        return "off", f"config.json arbiter_mode={v!r} invalid, default off"
    except FileNotFoundError:
        return "off", "config.json absent, arbiter off"
    except Exception as e:  # noqa: BLE001
        return "off", f"config.json unreadable ({type(e).__name__}), arbiter off"


# ---- a90 volatility gate (2026-12-04, vol_dd_20261204) ----
# vol60 = std (ddof=1) of the trailing 60 one-minute log returns ending
# at the signal bar's close; skip the candidate iff vol60 > T.
# Threshold T is the EXACT 90th percentile of vol60 over the POOLED
# v52 kept set (both coins together, [2026-08-31, 2026-11-30)):
#   T = 0.0012704515462414628
# (NOT per-coin p90: the coins' own p90s differ - inc's is
# 0.0012441098405030087. dd_static.py takes the percentile over all
# 8,667 kept rows pooled. The rounded literal 0.00127 moves two
# boundary rows / 1.5U static - never use it.)
# Config (config.json, hot re-read on mtime change, same pattern as
# _load_arbiter_mode):
#   "VOL_GATE_ENABLED": true/false (absent -> true)
#   "VOL_GATE_T": float (absent/invalid -> exact T above; the gate
#   stays ON unless explicitly disabled - fail-closed direction)
VOL_GATE_T_EXACT = 0.0012704515462414628
_VOL_GATE_CACHE = {"key": None, "enabled": True, "T": VOL_GATE_T_EXACT}


def _load_vol_gate():
    """(enabled, T, note) for the a90 vol gate. Re-reads config.json
    only when its (mtime_ns, size) changed; keeps the last good values
    on any read error, so a torn config can neither silently disable
    the gate nor crash the loop."""
    try:
        st = os.stat(CONFIG_PATH)
        key = (st.st_mtime_ns, st.st_size)
    except OSError:
        return (_VOL_GATE_CACHE["enabled"], _VOL_GATE_CACHE["T"],
                "config.json absent, vol gate unchanged")
    if key == _VOL_GATE_CACHE["key"]:
        return (_VOL_GATE_CACHE["enabled"], _VOL_GATE_CACHE["T"],
                "vol gate cached")
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception as e:  # noqa: BLE001
        return (_VOL_GATE_CACHE["enabled"], _VOL_GATE_CACHE["T"],
                f"config.json unreadable ({type(e).__name__}), "
                "vol gate unchanged")
    enabled = cfg.get("VOL_GATE_ENABLED", True)
    if not isinstance(enabled, bool):
        enabled = True
    raw_t = cfg.get("VOL_GATE_T", VOL_GATE_T_EXACT)
    try:
        t = float(raw_t)
        if not (t > 0):
            raise ValueError("non-positive T")
    except (TypeError, ValueError):
        t = VOL_GATE_T_EXACT
        note = (f"VOL_GATE_T={raw_t!r} invalid, fallback exact "
                f"T={VOL_GATE_T_EXACT}")
    else:
        note = (f"config.json VOL_GATE_ENABLED={enabled} "
                f"VOL_GATE_T={t!r}")
    _VOL_GATE_CACHE.update({"key": key, "enabled": enabled, "T": t})
    log("VOL_GATE config: " + note)
    return enabled, t, note


# ---- fast-path / governor hot config (2026-12-07 optimization) ----
# Hot re-read on config.json mtime change (same safe caching pattern as
# _load_vol_gate):
#   "FAST_PATH_ENABLED": true/false (default true)
#     - Intrabar 1s fast dispatch for fbk_pending_partial & ETH TF (v4_55/57)
#     - Async wallet balance cache to avoid pre-send HTTP blocking
#   "GOV_FLIP_ORDERS": true/false (default false)
#     - When false, D30/U30 still block counter-trend core orders
#       (GOV_LONG_STOP / GOV_SHORT_STOP) but do NOT emit flip orders.
#   "CLOSE_DELAY_SEC": float (default 1.5, clamped [0.2, 10.0])
_FAST_CFG_CACHE = {
    "key": None,
    "fast_path": True,
    "gov_flip": False,
    "close_delay": 1.5,
}


def _load_fast_cfg():
    """(fast_path_enabled, gov_flip_orders, close_delay_sec)."""
    try:
        st = os.stat(CONFIG_PATH)
        key = (st.st_mtime_ns, st.st_size)
    except OSError:
        return (_FAST_CFG_CACHE["fast_path"], _FAST_CFG_CACHE["gov_flip"],
                _FAST_CFG_CACHE["close_delay"])
    if key == _FAST_CFG_CACHE["key"]:
        return (_FAST_CFG_CACHE["fast_path"], _FAST_CFG_CACHE["gov_flip"],
                _FAST_CFG_CACHE["close_delay"])
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception:  # noqa: BLE001
        return (_FAST_CFG_CACHE["fast_path"], _FAST_CFG_CACHE["gov_flip"],
                _FAST_CFG_CACHE["close_delay"])
    fp = cfg.get("FAST_PATH_ENABLED", True)
    if not isinstance(fp, bool):
        fp = True
    gf = cfg.get("GOV_FLIP_ORDERS", False)
    if not isinstance(gf, bool):
        gf = False
    raw_cd = cfg.get("CLOSE_DELAY_SEC", 1.5)
    try:
        cd = max(0.2, min(10.0, float(raw_cd)))
    except (TypeError, ValueError):
        cd = 1.5
    _FAST_CFG_CACHE.update({
        "key": key, "fast_path": fp, "gov_flip": gf, "close_delay": cd})
    log(f"FAST_CFG config: FAST_PATH_ENABLED={fp} "
        f"GOV_FLIP_ORDERS={gf} CLOSE_DELAY_SEC={cd}")
    return fp, gf, cd


def signed_income_rows(income_type, start_ms):
    """All income rows of one type from start_ms (paginated;
    transplanted from the shadow arbiter). Raises on transport or
    API failure - callers treat that as 'income down'."""
    with open(API_JSON_PATH) as f:
        cred = json.load(f)
    out, cur = [], int(start_ms)
    while True:
        params = {"incomeType": income_type, "startTime": cur,
                  "limit": 1000, "timestamp": int(time.time() * 1000),
                  "recvWindow": 10000}
        qs = urllib.parse.urlencode(params)
        sig = hmac.new(cred["api_secret"].encode(), qs.encode(),
                       hashlib.sha256).hexdigest()
        req = urllib.request.Request(
            "https://fapi.binance.com/fapi/v1/income?" + qs +
            "&signature=" + sig,
            headers={"X-MBX-APIKEY": cred["api_key"]})
        with urllib.request.urlopen(req, timeout=12) as r:
            rows = json.loads(r.read().decode())
        if not rows:
            break
        out.extend(rows)
        if len(rows) < 1000:
            break
        nxt = max(int(r["time"]) for r in rows) + 1
        if nxt <= cur:
            break
        cur = nxt
    return out


def arbiter_match_order_row(rows, amount, resp_ms, claimed_tids):
    """Greedy single-order bind (shadow-arbiter semantics): income
    == -amount and row time within [-3s, +45s] of the response
    stamp; rows already claimed by another order are skipped.
    rows: normalized [{time, income, trade_id}] sorted by time."""
    if resp_ms is None:
        return None
    for row in rows:
        if row["trade_id"] in claimed_tids:
            continue
        if abs(row["income"] + amount) > 1e-9:
            continue
        if resp_ms - ARBITER_BIND_PRE_MS <= row["time"] <= \
                resp_ms + ARBITER_BIND_POST_MS:
            return row
    return None


def arbiter_payout_verdict(payout_income, stake):
    """(result, pnl) from a bound PAYOUT row: a win pays stake +
    profit; an exact-stake payout is the product's tie refund."""
    pnl = round(payout_income - stake, 4)
    if payout_income > stake + 1e-6:
        return "win", pnl
    if abs(payout_income - stake) <= 1e-6:
        return "tie", 0.0
    return "win_partial", pnl


# ================= engine =================

class Engine:
    def __init__(self):
        self.state_path = os.path.join(RUNTIME_DIR, "state.json")
        self.journal_dir = LOGS_DIR
        self.coins = {c: CoinState(c) for c in COINS}
        self.client = OrderClient()
        self.engine_start_ms = None
        self.last_bet = {}        # stream key -> trig bar_idx (anti-overlap)
        self.pending = []         # order dicts awaiting settlement
        self.settled_keys = set() # "play|coin|trig_idx|10"
        self.deferred = []        # dn-hivol candidates awaiting vol resolution
        # study4 assembly gate: candidates buffer per trig minute until
        # both coins have closed that minute, then flush_minute() runs
        # assemble() for it. Not persisted: a restart drops at most the
        # current minute's unflushed candidates.
        self.minute_buf = {}      # trig_idx -> [candidate dict]
        # audit M2(b) (2026-11-15): last minute presented to
        # assembly, persisted in state.json; a restart never
        # re-flushes a minute <= this watermark.
        self.last_flushed_idx = -1
        self.xpulse = {}          # mark_idx -> ETH pulse sign (xPulseR
                                  # source events awaiting flush)
        # expiry idx (trig+10) of accepted orders, for the assembly cap;
        # rebuilt from persisted pending orders in __init__ below.
        self.open_exp = deque()
        self.counters = {"signals": 0, "would_orders": 0, "sent_orders": 0,
                         "send_failed": 0, "skips": 0, "settles": 0,
                         "voids": 0, "opp_cancels": 0, "data_gaps": 0,
                         "filtered_lowvol_dn": 0, "assembly_conflict": 0,
                         "assembly_dup": 0, "assembly_cap": 0,
                         "assembly_gate": 0, "product_cap": 0,
                         "dvol_panic_veto": 0, "vol_gate_skip": 0,
                         "surge_short_skip": 0}
        # per-UTC-day accounting (persisted)
        self.day = {"date": None, "placed_dry": 0, "placed_live": 0,
                    "realized_dry": 0.0, "realized_live": 0.0}
        # three-way reconciliation state (persisted)
        self.recon = {"baseline": None, "pending_predicted": 0.0,
                      "pending": [],  # pending: {key, pnl, ts} (net-P&L view)
                      "flows": []}    # flows: {key, kind, amount, ts}
                                    # (wallet-flow view: stake -10 at
                                    # placement, settle credit pnl+stake)
        self.last_fetch_ok = time.time()
        # income arbiter (installed 2026-11-07): mode from
        # config.json (off/dual/arbiter - the config key is the
        # rollback switch), watch list persisted in state, the
        # income cache is in-memory only.
        self.arbiter_mode, self.arbiter_mode_note = _load_arbiter_mode()
        # a90 vol gate (2026-12-04): hot re-read config, see _load_vol_gate.
        self._vol_gate = _load_vol_gate()
        log(f"vol gate a90: enabled={self._vol_gate[0]} "
            f"T={self._vol_gate[1]!r} ({self._vol_gate[2]})")
        self._fast_cfg = _load_fast_cfg()
        log(f"fast path: enabled={self._fast_cfg[0]} "
            f"gov_flip={self._fast_cfg[1]} close_delay={self._fast_cfg[2]}s")
        # a90 audit 2026-12-04 (restart hardening): while True, no
        # flush may run - replay_csv/gap_fill only build state.
        self._bootstrap_active = False
        # Fast-path intrabar state (2026-12-07):
        # (coin, trig_idx) -> {"dir", "play"} for orders already filled
        # intrabar so flush_minute skips duplicate/conflicting candidates.
        self._fast_minute_sent = {}
        self._bal_cache = {"bal": None, "ts": 0.0}
        self._bal_lock = threading.Lock()
        self._last_live_order_event_ts = 0.0
        self._live_eq_guard_sec = 4.0
        self._paper_cfg = _load_paper_sim_cfg()
        self._paper_lock = threading.RLock()
        self._paper_fill_q = deque()
        self._paper_wallet = None
        if self._paper_cfg["enabled"]:
            self._paper_load_wallet()
            log(f"paper_sim: ENABLED (bankroll={self._paper_wallet['cash_u']:.2f}U, "
                f"delay={self._paper_cfg['order_delay_sec']:.1f}s, "
                f"slip={self._paper_cfg['adverse_slip_bps']:.1f}bps)")
        self._ws_wake = threading.Event()
        self._ws_spot1s_q = deque()
        # QQ Mail async alert notifier (reads config/email.json; safe no-op if unconfigured)
        try:
            from notifier import EmailNotifier
            self.notifier = EmailNotifier(os.path.join(CONFIG_DIR, "email.json"))
        except Exception as _ne:  # noqa: BLE001
            self.notifier = None
            log(f"notifier: init failed ({type(_ne).__name__}: {_ne})")
        # 3-layer dynamic closed-loop controller (2026-12-07):
        # Fast (vol half-stake + emergency daily stop),
        # Medium (unfiltered vol_history + shadow ledger + daily report),
        # Slow (14-day rolling rebalance + shadow revival).
        try:
            from dynamic_loop import DynamicLoopManager
            self.dyn = DynamicLoopManager(
                CONFIG_PATH, RUNTIME_DIR, LOGS_DIR, notifier=self.notifier)
        except Exception as _de:  # noqa: BLE001
            self.dyn = None
            log(f"dynamic_loop: init failed ({type(_de).__name__}: {_de})")
        # (coin, signal_bar) -> vol60 memo; bars are append-only and a
        # signal bar is always in the past, so a cached value never
        # goes stale; pruned to the newest 512 entries.
        self._vol60_cache = {}
        self.arbiter_watch = {}
        self._inc_cache = {"order": [], "payout": {},
                           "fetched_ms": 0, "ok": False}
        self._arb_down = False
        self._arb_recon_acc = {"n": 0, "native": 0.0,
                               "arbiter": 0.0, "div": 0}
        self._arb_recon_last = 0.0
        # Per-order income verdicts (tradeId-bound), recorded by
        # _arbiter_record_verdict - the ONLY attribution source
        # the balance flipper may use (2026-11-11 fix: balance-
        # subset guessing mis-attributed a -72U window, flipping
        # w3_01 win->lose while the truly unpaid wins sat
        # elsewhere). key -> {"result", "pnl_u", "trade_id"};
        # persisted alongside the recon window.
        self._arb_verdicts = {}
        self.load_state()
        for _k in ("arbiter_bound", "arbiter_divergences",
                   "arbiter_fallbacks", "arbiter_settles"):
            self.counters.setdefault(_k, 0)
        self.open_exp = deque(sorted(p["trig_idx"] + CAPW
                                     for p in self.pending))
        # ---- v4 shadow state ----
        self.hist = {}
        self.htf_cache = {}
        self.htf_derived = {}
        self.pce_bounds_cache = {}
        self.l5 = {}
        self.sec_oracle = {}
        self.tf_series = {}
        self.tf_close = {}
        self.dvol_series = {}   # v5.2r2: coin ->
        # {"ts": [hour-start ms], "c": [DVOL close]}
        self._dvol_marks = {}   # (coin, cs_sec) ->
        # (lpct, cpct) | None
        self.tf_thr_pulse = {}
        self.tf_thr_imb = {}
        self.tf_lastkept = {}
        self.tf_bounds_cache = {}
        self._l5_poll_n = 0
        self.debug_gated = [] if os.environ.get("EC_DEBUG_GATED") else None
        _v4sv = getattr(self, "_v4_saved", {}) or {}
        self.tf_cursor = dict(_v4sv.get("tf_cursor", {}))
        if _v4sv.get("cap_heap"):
            self.cap_heap = list(_v4sv["cap_heap"])
            heapq.heapify(self.cap_heap)
        else:
            self.cap_heap = sorted(
                p["trig_idx"] + PLAY_INFO[p["play"]][0]
                for p in self.pending)
            heapq.heapify(self.cap_heap)

    # ---------- persistence / journal ----------
    def _load_state_file(self, path):
        """Parse one state file; None if missing or unreadable.
        A corrupt state file must never kill startup (audit S1)."""
        try:
            with open(path) as f:
                return json.load(f)
        except FileNotFoundError:
            return None
        except Exception as e:  # noqa: BLE001
            log(f"state file unreadable: {path} "
                f"({type(e).__name__}: {e})")
            return None

    def load_state(self):
        # --- audit S1 (2026-11-15): three-level fallback — live
        # file, then state.json.bak, then a fresh start
        # (engine_start=now, which the M1 stale gate makes safe).
        # A corrupt state.json previously crash-looped the
        # engine (audit drill 3: JSONDecodeError, exit=1).
        s = self._load_state_file(self.state_path)
        if s is None and os.path.exists(self.state_path + ".bak"):
            log("state.json unreadable or absent, trying "
                "state.json.bak")
            s = self._load_state_file(self.state_path + ".bak")
        if s is None:
            if os.path.exists(self.state_path):
                log("state.json AND state.json.bak unreadable; "
                    "fresh start (engine_start=now)")
            s = {}
        if s:
            self.engine_start_ms = s.get("engine_start_ms")
            self.last_bet = s.get("last_bet", {})
            self.pending = s.get("pending", [])
            self.settled_keys = set(s.get("settled_keys", []))
            self.deferred = s.get("deferred", [])
            self.counters.update(s.get("counters", {}))
            if s.get("day"):
                self.day.update(s["day"])
            if s.get("recon"):
                self.recon.update(s["recon"])
            self._v4_saved = s.get("v4", {}) or {}
            self._v5day_saved = s.get("v5day", {}) or {}
            self.arbiter_watch = s.get("arbiter_watch", {}) or {}
            self._arb_verdicts = s.get("arb_verdicts", {}) or {}
            self._v65_flushed_saved = (s.get("v65", {}) or {}).get(
                "flushed")
            try:
                self.last_flushed_idx = int(s.get(
                    "last_flushed_idx", -1))
            except (TypeError, ValueError):
                self.last_flushed_idx = -1
        if self.engine_start_ms is None:
            self.engine_start_ms = int(time.time() * 1000)
            log("engine first start recorded: " +
                datetime.fromtimestamp(self.engine_start_ms / 1000,
                                       timezone.utc).isoformat())

    def save_state(self):
        cutoff = int(time.time() * 1000) - 45 * 86400 * 1000
        self.settled_keys = {k for k in self.settled_keys
                             if int(k.split("|")[2]) * MIN_MS >= cutoff}
        s = {"engine_start_ms": self.engine_start_ms,
             "last_bet": self.last_bet,
             "pending": self.pending,
             "settled_keys": sorted(self.settled_keys),
             "deferred": self.deferred, "counters": self.counters,
             "arbiter_watch": self.arbiter_watch,
             "arb_verdicts": self._arb_verdicts,
             "day": self.day, "recon": self.recon,
             "v4": {"cap_heap": list(self.cap_heap),
                    "tf_cursor": self.tf_cursor}}
        s["v5day"] = (getattr(self, "_gov", None) or {}).get("day", {})
        s["v65"] = {"flushed": self._v65_st()["flushed"]}
        # audit M2(b) (2026-11-15): restart watermark, persisted
        # with the same atomic write as the rest of the state.
        s["last_flushed_idx"] = self.last_flushed_idx
        tmp = self.state_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(s, f)
        # --- audit S1 (2026-11-15): keep the previous good
        # state as state.json.bak BEFORE the atomic replace, so
        # a torn live file falls back instead of crash-looping.
        # The live write itself stays tmp + os.replace.
        try:
            if os.path.exists(self.state_path):
                import shutil
                shutil.copyfile(self.state_path,
                                self.state_path + ".bak")
        except Exception as e:  # noqa: BLE001 - stale .bak beats no .bak
            log(f"state backup failed: {type(e).__name__}: {e}")
        os.replace(tmp, self.state_path)

    def journal(self, rec):
        rec = dict(rec)
        rec.setdefault("ts_utc", datetime.now(timezone.utc).isoformat())
        day = rec["ts_utc"][:10]
        path = os.path.join(self.journal_dir, f"journal-{day}.jsonl")
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec

    # ---------- guardrail state ----------
    @staticmethod
    def _marker(path):
        return os.path.exists(path)

    def _write_marker(self, path, reason):
        with open(path, "w") as f:
            f.write(datetime.now(timezone.utc).isoformat() + " " + reason + "\n")

    def halted(self):
        # Balance-caliber amendment (user order 2026-11-05 06:36 CST):
        # reconciliation can NEVER stop the engine - the wallet balance
        # is the only truth and every discrepancy is resolved inside
        # recon_check by note + attribution + re-baseline, so
        # RECON_MISMATCH is no longer a stop marker. The stops that
        # remain are send-channel / manual ones: HALT (manual stop,
        # 30m send abnormality) and TOKEN_EXPIRED (session dead).
        return self._marker(HALT_PATH) or self._marker(TOKEN_EXPIRED_PATH)

    def armed(self):
        """Live sending requires token.json present (client revalidates on
        every send) AND ARM present AND no stop markers."""
        if self.halted():
            return False
        if not self._marker(ARM_PATH):
            return False
        if not os.path.exists(TOKEN_PATH):
            return False
        return True

    def roll_day(self, trig_idx):
        d = datetime.fromtimestamp(trig_idx * MIN_MS / 1000,
                                   timezone.utc).strftime("%Y-%m-%d")
        if self.day["date"] != d:
            self.day = {"date": d, "placed_dry": 0, "placed_live": 0,
                        "realized_dry": 0.0, "realized_live": 0.0}

    # ---------- three-way reconciliation (leg 3: official-API balance) ----------
    def recon_snapshot(self, reason):
        try:
            bal = futures_usdt_wallet_balance()
        except Exception as e:  # noqa: BLE001
            self.journal({"type": "RECON_ERROR", "reason": reason,
                          "detail": f"{type(e).__name__}: {e}"})
            log(f"recon snapshot failed ({reason}): {type(e).__name__}")
            return False
        self.recon["baseline"] = bal
        self.journal({"type": "RECON_BASELINE", "reason": reason,
                      "balance_u": bal})
        log(f"recon baseline ({reason}): {bal:.2f}U")
        return True

    def recon_check(self):
        """Balance-caliber reconciliation (user order 2026-11-05 06:36
        CST: judge placement and win/loss by the balance, and never
        stop again). The wallet balance is the ONLY truth; the
        index-price self-settlement booked at settle time is a
        prediction that this check confronts with the actual balance
        movement over the window's booked flows:
          |residual| <= tol  -> RECON_OK, re-baseline;
          residual > tol     -> first attribute the surplus to this
                                window's predicted-LOSS settlements
                                whose win credit (stake x (1+payout))
                                explains it exactly (knife-edge flip:
                                Binance's second-level settlement price
                                paid a bet the minute-close prediction
                                called a loss) - flip them to WIN in
                                the ledger (SETTLE_CORRECTION +
                                RECON_NOTE). Any unexplained remainder
                                is RECON_EXTERNAL (external inflow);
          residual < -tol, settlements in window
                             -> missing credit(s): while the newest
                                settlement flow is younger than
                                RECON_ATTRIB_GRACE_SEC, defer (the
                                credit may simply lag); afterwards
                                attribute the shortfall to predicted-
                                WIN/TIE settlements (flip to LOSE: an
                                unpaid win is booked exactly as the
                                wallet sees it - a loss) when a subset
                                explains it, else RECON_NOTE the
                                unexplained shortfall. Either way the
                                baseline re-aligns to the wallet and
                                the engine CONTINUES - no marker, no
                                halt, ever;
          residual < -tol, no settlements in window
                             -> RECON_EXTERNAL (funds left the wallet
                                outside the engine), re-baseline.
        TOKEN_EXPIRED / HALT stops are untouched: those are send-
        channel failures, not reconciliation outcomes."""
        if not self.armed():
            return
        flows = self.recon.get("flows", [])
        pend = self.recon.get("pending", [])
        stamps = [f["ts"] for f in flows] + [p["ts"] for p in pend]
        if stamps and time.time() - max(stamps) < RECON_MIN_AGE_SEC:
            return  # settlement credit may lag; check next heartbeat
        if self.recon.get("baseline") is None:
            self.recon_snapshot("first_check")
            return
        try:
            bal = futures_usdt_wallet_balance()
        except Exception as e:  # noqa: BLE001
            log(f"recon check fetch failed: {type(e).__name__}")
            return
        base = self.recon["baseline"]
        actual = bal - base
        expected = sum(f["amount"] for f in flows)
        residual = actual - expected
        keys = [f["key"] for f in flows]
        settle_flows = [f for f in flows if f["kind"] == "settle"]
        if abs(residual) <= RECON_TOL_U:
            if flows:
                self.journal({"type": "RECON_OK",
                              "expected_u": round(expected, 4),
                              "actual_u": round(actual, 4),
                              "diff_u": round(residual, 4),
                              "n_flows": len(flows), "keys": keys})
                log(f"recon OK: expected {expected:+.2f}U actual "
                    f"{actual:+.2f}U residual {residual:+.3f}U "
                    f"flows={len(flows)}")
            self._recon_rebaseline(bal)
        elif residual > 0:
            if self._income_verdicts_outstanding(settle_flows):
                log(f"recon: surplus {residual:+.2f}U but income "
                    f"verdicts for this window are still landing; "
                    f"deferring attribution (income-only flips, "
                    f"never balance-guessed)")
                return
            flips = self._income_attributed_flips(settle_flows,
                                                  "lose_to_win")
            if flips:
                self._apply_flips(flips)
                self.journal({"type": "RECON_NOTE",
                              "kind": "income_flip_to_win",
                              "expected_u": round(expected, 4),
                              "actual_u": round(actual, 4),
                              "diff_u": round(residual, 4),
                              "flipped": [c["key"] for c in flips],
                              "balance_u": bal,
                              "note": "wallet paid win credit(s) the "
                                      "booked settlement called "
                                      "losses; flipped per official "
                                      "income verdict bound by "
                                      "tradeId (income is truth; "
                                      "attribution fix 2026-11-11)"})
                log(f"recon NOTE: surplus {residual:+.2f}U - "
                    f"{len(flips)} income-verdict flip(s) to win; "
                    f"ledger corrected, re-baselined")
                residual -= sum(c["delta"] for c in flips)
            if residual > RECON_TOL_U:
                self.journal({"type": "RECON_EXTERNAL",
                              "delta_u": round(residual, 4),
                              "expected_u": round(expected, 4),
                              "actual_u": round(actual, 4),
                              "balance_u": bal,
                              "note": "balance rose beyond booked engine flows - external inflow assumed",
                              "keys": keys})
                log(f"recon: external inflow {residual:+.2f}U beyond "
                    f"booked flows, re-baselined")
            self._recon_rebaseline(bal)
        elif settle_flows:
            newest_settle = max(f["ts"] for f in settle_flows)
            age = time.time() - newest_settle
            if age < RECON_ATTRIB_GRACE_SEC:
                log(f"recon: shortfall {residual:+.2f}U but newest "
                    f"settlement is {age:.0f}s old (< "
                    f"{RECON_ATTRIB_GRACE_SEC}s grace); deferring "
                    f"attribution - the credit may still land")
                return
            if self._income_verdicts_outstanding(settle_flows):
                log(f"recon: shortfall {residual:+.2f}U but income "
                    f"verdicts for this window are still landing; "
                    f"deferring attribution (income-only flips, "
                    f"never balance-guessed)")
                return
            flips = self._income_attributed_flips(settle_flows,
                                                  "win_to_lose")
            if flips:
                self._apply_flips(flips)
                self.journal({"type": "RECON_NOTE",
                              "kind": "income_flip_to_lose",
                              "expected_u": round(expected, 4),
                              "actual_u": round(actual, 4),
                              "diff_u": round(residual, 4),
                              "flipped": [c["key"] for c in flips],
                              "balance_u": bal,
                              "note": "win credit(s) never arrived "
                                      "per official income bound by "
                                      "tradeId; booked as losses "
                                      "exactly as the wallet sees "
                                      "it, baseline re-aligned, "
                                      "engine continues (user order "
                                      "2026-11-05; attribution fix "
                                      "2026-11-11)"})
                log(f"recon NOTE: shortfall {residual:+.2f}U - "
                    f"{len(flips)} income-verdict flip(s) to "
                    f"lose; re-baselined, engine continues")
                residual -= sum(c["delta"] for c in flips)
            if residual < -RECON_TOL_U:
                self.journal({"type": "RECON_NOTE",
                              "kind": "unexplained_shortfall",
                              "expected_u": round(expected, 4),
                              "actual_u": round(actual, 4),
                              "diff_u": round(residual, 4),
                              "balance_u": bal,
                              "note": "settlement shortfall not "
                                      "attributable per official "
                                      "income to any window order "
                                      "(payout compression, partial "
                                      "credit, or funds left "
                                      "mid-window are candidates); "
                                      "written to the wallet figure, "
                                      "baseline re-aligned, engine "
                                      "continues - reconciliation "
                                      "never stops the engine (user "
                                      "order 2026-11-05)",
                              "keys": keys})
                log(f"recon NOTE: unexplained shortfall "
                    f"{residual:+.2f}U written to wallet truth, "
                    f"re-baselined, engine continues")
            self._recon_rebaseline(bal)
        else:
            self.journal({"type": "RECON_EXTERNAL",
                          "delta_u": round(residual, 4),
                          "expected_u": round(expected, 4),
                          "actual_u": round(actual, 4),
                          "balance_u": bal,
                          "note": "balance moved beyond booked engine flows with no settlements in window - external (user transfer etc.)",
                          "keys": keys})
            log(f"recon: external movement {residual:+.2f}U (no "
                f"settlements in window), re-baselined")
            self._recon_rebaseline(bal)


    def _recon_rebaseline(self, bal):
        """Re-align the recon baseline to the wallet truth and clear
        the window. Balance-caliber amendment (2026-11-05): EVERY
        recon outcome ends here - recon never stops the engine."""
        gone = {f["key"] for f in self.recon.get("flows", [])}
        gone |= {p["key"] for p in self.recon.get("pending", [])}
        for k in gone:
            self._arb_verdicts.pop(k, None)
        self.recon["baseline"] = bal
        self.recon["flows"] = []
        self.recon["pending"] = []
        self.recon["pending_predicted"] = 0.0

    def _income_attributed_flips(self, settle_flows, want):
        """Per-order income attribution for the balance flipper
        (2026-11-11 fix, user order: adjudicate every order by
        official income bound by tradeId - never guess from the
        balance total). Returns flip dicts in _apply_flips shape
        for exactly those window settle flows whose booked verdict
        disagrees with the recorded income verdict in the wanted
        direction:
          want == "win_to_lose": booked win/tie, income says lose;
          want == "lose_to_win": booked lose, income says win/tie
          (or a partial payout).
        The delta is the income pnl minus the booked pnl, so the
        ledger lands exactly on the income figure rather than on
        a stake x (1+payout) reconstruction. Orders with no
        recorded income verdict are NEVER returned: an
        unattributed residual is journaled as unexplained, never
        force-fitted onto an innocent order. (Root cause of the
        2026-11-11 manual corrections: the retired subset matcher
        flipped {v4_17, w3_01} because 36+36 was the fewest-flips
        subset matching a -72U gap, while the truly unpaid
        v4_48/v4_51 wins stayed booked as wins and w3_01 - whose
        payout HAD arrived - was flipped to a loss.)"""
        flips = []
        booked = {p["key"]: float(p["pnl"])
                  for p in self.recon.get("pending", [])}
        for f in settle_flows:
            key = f["key"]
            v = self._arb_verdicts.get(key)
            if v is None:
                continue
            amt = f["amount"]
            kp = key.split("|")
            stake = resolve_stake(kp[0], kp[1])[0] \
                if len(kp) > 1 else float(STAKE_U)
            if want == "win_to_lose":
                if amt <= RECON_TOL_U or v["result"] != "lose":
                    continue
                booked_pnl = booked.get(key, amt - stake)
                frm = "win" if booked_pnl > RECON_TOL_U else "tie"
                flips.append({"key": key, "from": frm, "to": "lose",
                              "delta": round(v["pnl_u"] - booked_pnl,
                                             4)})
            else:  # lose_to_win
                if abs(amt) > RECON_TOL_U or v["result"] not in (
                        "win", "tie", "win_partial"):
                    continue
                booked_pnl = booked.get(key, -stake)
                flips.append({"key": key, "from": "lose",
                              "to": v["result"],
                              "delta": round(v["pnl_u"] - booked_pnl,
                                             4)})
        return flips

    def _income_verdicts_outstanding(self, settle_flows):
        """True while any window settle flow still lacks a recorded
        income verdict young enough that the verdict may still
        land: a win's payout posts at expiry, a loss verdict needs
        the 600s no-payout grace after expiry, and binds can lag
        to the watch TTL. Attribution waits for income; it never
        guesses in the meantime (recon deferral is the designed
        pattern - cf. the RECON_ATTRIB_GRACE_SEC deferral above).
        Past the horizon an unverdicted order is simply never
        flipped and any residual goes to the unexplained note."""
        horizon = ARBITER_WATCH_TTL_SEC + ARBITER_GRACE_SEC
        now = time.time()
        for f in settle_flows:
            if f["key"] in self._arb_verdicts:
                continue
            if now - f["ts"] < horizon:
                return True
        return False

    def _apply_flips(self, flips):
        """Correct the ledger to the wallet truth: a flipped bet's
        day P&L and recon prediction move by the full credit delta,
        and every flip leaves a SETTLE_CORRECTION audit record (the
        original SETTLE prediction record is never rewritten)."""
        for c in flips:
            self.day["realized_live"] += c["delta"]
            self.recon["pending_predicted"] += c["delta"]
            # audit m1 (2026-11-15): a flip-only correction is
            # still a divergence against the native settlement
            # — count it, so arbiter_divergences matches the
            # SETTLE_CORRECTION ledger (was 3 vs 4 on 11-14).
            self.counters["arbiter_divergences"] = \
                self.counters.get("arbiter_divergences", 0) + 1
            for p in self.recon.get("pending", []):
                if p["key"] == c["key"]:
                    p["pnl"] += c["delta"]
            self.journal({"type": "SETTLE_CORRECTION",
                          "signal_id": c["key"],
                          "from_result": c["from"],
                          "to_result": c["to"],
                          "pnl_delta_u": round(c["delta"], 4),
                          "basis": "official income verdict by "
                                   "tradeId at reconciliation - "
                                   "income is the only attribution "
                                   "(user orders 2026-11-05, "
                                   "2026-11-11)"})
            log(f"SETTLE_CORRECTION {c['key']}: {c['from']}->"
                f"{c['to']} pnl delta {c['delta']:+.2f}U "
                f"(balance-attributed)")

    def check_daily_loss_halt(self):
        if self.day["realized_live"] <= DAILY_LOSS_HALT_U \
                and not self._marker(HALT_PATH):
            reason = (f"daily realized live P&L {self.day['realized_live']:.2f}U "
                      f"<= {DAILY_LOSS_HALT_U}U on {self.day['date']}")
            self._write_marker(HALT_PATH, reason)
            self.journal({"type": "HALT", "reason": reason})
            log("HALT: " + reason)

    # ---------- perp volume (vratio input, both coins in v3) ----------
    def load_perpvol(self, cs):
        if not os.path.exists(cs.perpvol_path):
            return
        with open(cs.perpvol_path) as f:
            r = csv.reader(f)
            next(r, None)
            for row in r:
                try:
                    cs.qv[int(row[0]) // MIN_MS] = float(row[1])
                except (ValueError, IndexError):
                    continue
        log(f"{cs.coin}: perpvol loaded, {len(cs.qv)} minutes")

    def ensure_perpvol_history(self, cs):
        """The vratio baseline needs ~30 days of 5m-mark volume sums.
        Load the local csv; if it does not reach back 40 days, backfill
        from the public perp klines API (45 days) and rewrite the csv."""
        self.load_perpvol(cs)
        now_idx = int(time.time() * 1000) // MIN_MS
        if cs.qv and min(cs.qv) <= now_idx - 40 * 1440:
            return
        start = (now_idx - 45 * 1440) * MIN_MS
        pages = 0
        while pages < 40:
            try:
                rows = fetch_perp_klines(cs.coin, 1500, start_ms=start)
            except Exception as e:  # noqa: BLE001 - backfill must never kill startup; local history is kept
                log(f"{cs.coin}: perp backfill SKIPPED ({type(e).__name__}: {e}); continuing with local history")
                break
            if not rows:
                break
            now_ms = int(time.time() * 1000)
            got = 0
            for row in rows:
                open_ms = int(row[0])
                if open_ms + MIN_MS > now_ms:
                    break
                cs.qv[open_ms // MIN_MS] = float(row[7])
                got += 1
            pages += 1
            if got == 0 or len(rows) < 1500:
                break
            start = int(rows[-1][0]) + MIN_MS
            time.sleep(0.35)
        with open(cs.perpvol_path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["open_time_ms", "quote_volume"])
            for idx in sorted(cs.qv):
                w.writerow([idx * MIN_MS, f"{cs.qv[idx]:.5f}"])
        log(f"{cs.coin}: perpvol backfilled, {len(cs.qv)} minutes")

    def ingest_perp_bar(self, cs, open_ms, qv, pclose=None):
        idx = open_ms // MIN_MS
        if pclose is not None:
            # v6.5: perp closes feed the OI drift30 state. Recorded
            # from the SAME kline fetch that already feeds qv/tbq -
            # no extra requests.
            st = self._v65_st()
            st["perp_close"].setdefault(cs.coin, {})[idx] = pclose
            fh = st["pc_fh"].get(cs.coin)
            if fh is None:
                fh = open(os.path.join(
                    DATA_DIR, f"perpclose_{cs.coin}.csv"), "a")
                st["pc_fh"][cs.coin] = fh
            fh.write(f"{open_ms},{pclose}\n")
            fh.flush()
        if idx in cs.qv:
            return
        cs.qv[idx] = qv
        if cs.perpvol_fh is not None:
            cs.perpvol_fh.write(f"{open_ms},{qv:.5f}\n")
            cs.perpvol_fh.flush()


    # ---------- perp taker-buy volume (v5.2 r3 ETH / r4 BTC: AX input) ----------
    def load_perptbq(self, cs):
        if not os.path.exists(cs.perptbq_path):
            return
        with open(cs.perptbq_path) as f:
            r = csv.reader(f)
            next(r, None)
            for row in r:
                try:
                    cs.tbq[int(row[0]) // MIN_MS] = float(row[1])
                except (ValueError, IndexError):
                    continue
        log(f"{cs.coin}: perptbq loaded, {len(cs.tbq)} minutes")

    def ensure_perptbq_history(self, cs):
        """Mirror of ensure_perpvol_history for kline field 10
        (taker-buy quote volume): the AX ranks need ~30 days of
        trailing windows. Load the local csv; if it does not reach
        back 40 days, backfill from the public perp klines API
        (45 days) and rewrite the csv."""
        self.load_perptbq(cs)
        now_idx = int(time.time() * 1000) // MIN_MS
        if cs.tbq and min(cs.tbq) <= now_idx - 40 * 1440:
            return
        start = (now_idx - 45 * 1440) * MIN_MS
        pages = 0
        while pages < 40:
            try:
                rows = fetch_perp_klines(cs.coin, 1500, start_ms=start)
            except Exception as e:  # noqa: BLE001 - backfill must never kill startup; local history is kept
                log(f"{cs.coin}: perp backfill SKIPPED ({type(e).__name__}: {e}); continuing with local history")
                break
            if not rows:
                break
            now_ms = int(time.time() * 1000)
            got = 0
            for row in rows:
                open_ms = int(row[0])
                if open_ms + MIN_MS > now_ms:
                    break
                cs.tbq[open_ms // MIN_MS] = float(row[10])
                got += 1
            pages += 1
            if got == 0 or len(rows) < 1500:
                break
            start = int(rows[-1][0]) + MIN_MS
            time.sleep(0.35)
        with open(cs.perptbq_path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["open_time_ms", "taker_buy_quote_volume"])
            for idx in sorted(cs.tbq):
                w.writerow([idx * MIN_MS, f"{cs.tbq[idx]:.5f}"])
        log(f"{cs.coin}: perptbq backfilled, {len(cs.tbq)} minutes")

    def ingest_perp_tbq(self, cs, open_ms, tbq):
        idx = open_ms // MIN_MS
        if idx in cs.tbq:
            return
        cs.tbq[idx] = tbq
        if cs.perptbq_fh is not None:
            cs.perptbq_fh.write(f"{open_ms},{tbq:.5f}\n")
            cs.perptbq_fh.flush()

    # ---------- open interest (oiF input, BTC only) ----------
    def load_oi(self, cs):
        """Load the OI seed/persistence csv (ts_ms, sum_open_interest_
        value) - the same futures-metrics series study7_extra consumed
        (vision archive, column sum_open_interest_value)."""
        if not os.path.exists(cs.oi_path):
            return
        with open(cs.oi_path) as f:
            r = csv.reader(f)
            next(r, None)
            for row in r:
                try:
                    idx = int(row[0]) // MIN_MS
                    if idx not in cs.oi:
                        bisect.insort(cs.oi_keys, idx)
                    cs.oi[idx] = float(row[1])
                except (ValueError, IndexError):
                    continue
        log(f"{cs.coin}: oi loaded, {len(cs.oi)} points")

    def ingest_oi(self, cs, ts_ms, value):
        idx = ts_ms // MIN_MS
        if idx not in cs.oi:
            bisect.insort(cs.oi_keys, idx)
        cs.oi[idx] = value
        if cs.oi_fh is not None:
            cs.oi_fh.write(f"{ts_ms},{value:.5f}\n")
            cs.oi_fh.flush()

    def oi_at(self, cs, idx):
        """Forward-filled OI value at minute idx (last metrics point
        at or before idx), study7_extra ff_array semantics."""
        j = bisect.bisect_right(cs.oi_keys, idx) - 1
        if j < 0:
            return None
        return cs.oi[cs.oi_keys[j]]

    # ---------- data bootstrap (mirrors tracker) ----------
    def build_bars_from_seed(self, cs):
        seed_files = sorted(glob.glob(os.path.join(DATA_DIR, "seed", f"{cs.coin}_*_ohlc.csv")))
        rows = {}
        for fn in seed_files:
            with open(fn) as f:
                r = csv.reader(f)
                next(r)
                for row in r:
                    rows[int(row[0])] = (float(row[1]), float(row[2]), float(row[3]))
        prev_c = None
        with open(cs.csv_path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["open_time_ms", "open", "high", "low", "close"])
            for ts in sorted(rows):
                h, l, c = rows[ts]
                o = prev_c if prev_c is not None else c
                w.writerow([ts, f"{o:.8f}", f"{h:.8f}", f"{l:.8f}", f"{c:.8f}"])
                prev_c = c
        log(f"{cs.coin}: seeded bars csv from {len(seed_files)} files, {len(rows)} bars")

    def gap_fill(self, cs):
        if cs.last_closed_idx is None:
            return
        start = cs.last_closed_idx * MIN_MS + MIN_MS
        pages = 0
        while pages < 60:
            try:
                rows = fetch_klines(cs.coin, 1500, start_ms=start)
            except Exception as e:  # noqa: BLE001 - gap fill must never kill startup; hole is logged and left for a later fill
                log(f"{cs.coin}: gap fill SKIPPED hole {start}..now ({type(e).__name__}: {e}); continuing from last_closed_idx={cs.last_closed_idx}")
                return
            if not rows:
                break
            now_ms = int(time.time() * 1000)
            got = 0
            for row in rows:
                open_ms = int(row[0])
                if open_ms + MIN_MS > now_ms:
                    break
                self.ingest_closed_bar(cs, open_ms,
                                       (float(row[1]), float(row[2]),
                                        float(row[3]), float(row[4])))
                got += 1
            pages += 1
            if got == 0 or len(rows) < 1500:
                break
            start = int(rows[-1][0]) + MIN_MS
            time.sleep(0.35)
        log(f"{cs.coin}: gap fill done, last_closed_idx={cs.last_closed_idx}")

    def append_bar(self, cs, open_ms, ohlc, write_csv):
        idx = open_ms // MIN_MS
        if cs.last_closed_idx is not None and idx <= cs.last_closed_idx:
            return
        cs.bars[idx] = ohlc
        cs.last_closed_idx = idx
        self._hist_append(cs.coin, idx, ohlc)
        if len(cs.bars) > BARS_KEEP:
            for k in sorted(cs.bars)[:-BARS_KEEP]:
                del cs.bars[k]
        if write_csv and cs.csv_fh is not None:
            o, h, l, c = ohlc
            cs.csv_fh.write(f"{open_ms},{o:.8f},{h:.8f},{l:.8f},{c:.8f}\n")
            cs.csv_fh.flush()

    # ---------- helpers ----------
    def close_at(self, cs, idx):
        b = cs.bars.get(idx)
        return b[3] if b else None

    def span_present(self, cs, a, b):
        return all((a + k) in cs.bars for k in range(b - a + 1))

    def ret_at(self, cs, m, x):
        if not self.span_present(cs, m - x, m):
            return None
        c0 = self.close_at(cs, m - x)
        c1 = self.close_at(cs, m)
        if not c0 or c1 is None:
            return None
        return c1 / c0 - 1.0

    # ---------- mark step: distributions, vol state, arming ----------
    def vsum5(self, cs, i):
        """Sum of perp quote volume over minutes i-4..i; None unless all
        five minutes are present (study6_worker build_features pc==5)."""
        tot = 0.0
        for j in range(i - 4, i + 1):
            v = cs.qv.get(j)
            if v is None:
                return None
            tot += v
        return tot

    def mark_step(self, cs, m):
        """Process 5m mark m (bar m has just closed). Mirrors study6_gen's
        mark loop order: rets -> expire -> vol/volume snapshots ->
        threshold snapshot -> generation (pulse/dip eval) -> adds ->
        arm run windows."""
        cs.last_mark = m
        r5 = self.ret_at(cs, m, 5)
        r15 = self.ret_at(cs, m, 15)
        r20 = self.ret_at(cs, m, 20)
        r25 = self.ret_at(cs, m, 25)
        rv = None
        if self.span_present(cs, m - 60, m):
            s = 0.0
            ok = True
            for j in range(m - 59, m + 1):
                c_prev = self.close_at(cs, j - 1)
                c_cur = self.close_at(cs, j)
                if not c_prev or c_cur is None:
                    ok = False
                    break
                s += abs(math.log(c_cur / c_prev))
            if ok:
                rv = s
        cutoff = m - WARMUP_MIN
        for d in (cs.d5, cs.d15, cs.d20, cs.d25, cs.drv, cs.d240):
            d.expire(cutoff)
        if rv is not None:
            med = cs.drv.median()
            cs.vol[m] = ("high" if rv > med else "low") if med is not None else None
        cs.snap[m] = {"q90_20": cs.d20.q(0.90), "q90_25": cs.d25.q(0.90),
                      "q975_5": cs.d5.q(0.975), "q99_5": cs.d5.q(0.99),
                      "q90_15": cs.d15.q(0.90), "q975_15": cs.d15.q(0.975),
                      "q85_20": cs.d20.q(0.85), "q95_15": cs.d15.q(0.95)}
        for old in [k for k in cs.snap if k < m - 40]:
            del cs.snap[old]
        for old in [k for k in cs.vol if k < m - 40]:
            del cs.vol[old]
        self.eval_pulse_dip(cs, m, r5, r15)
        self.eval_runM(cs, m, r5)
        self.eval_extra_marks(cs, m)
        if r5 is not None:
            cs.d5.add(m, abs(r5))
        if r15 is not None:
            cs.d15.add(m, abs(r15))
        if r20 is not None:
            cs.d20.add(m, abs(r20))
        if r25 is not None:
            cs.d25.add(m, abs(r25))
        if rv is not None:
            cs.drv.add(m, rv)
        r240 = self.ret_at(cs, m, 240)
        if r240 is not None:
            cs.d240.add(m, abs(r240))
        cs.r5_hist[m] = r5
        for old in [k for k in cs.r5_hist if k < m - 40]:
            del cs.r5_hist[old]
        self.resolve_deferred(cs, m)
        self.arm_windows(cs, m)

    def vol_mark_step(self, cs, m):
        """vratio baseline for one 5m mark (study6_worker
        build_features): expire the 30d mark-volume dist, snapshot the
        median BEFORE adding this mark's own vsum5; the snapshot value
        forward-fills into cs.vol_base."""
        cs.dvol.expire(m - 30 * 1440)
        vs = self.vsum5(cs, m)
        if vs is not None and len(cs.dvol) >= VOL_BASE_MIN_N:
            cs.vol_base = cs.dvol.median()
        if vs is not None:
            cs.dvol.add(m, vs)

    def advance_vol_marks(self, cs, upto_idx):
        """Advance volume marks on perp data alone. The research
        samples the volume baseline at EVERY 5m mark (its vsum5 needs
        only perp volume), independent of index-bar presence; gating
        it on index bars (an earlier build did, via mark_step) dropped
        samples at bars missing from the index archive and skewed the
        baseline median - ISO audit v2 finding D1. Runs before the
        minute flush so a trap read at trig tm always sees every mark
        <= tm processed."""
        if cs.vol_next_mark is None:
            cs.vol_next_mark = (upto_idx // MARK_MIN) * MARK_MIN
        while cs.vol_next_mark <= upto_idx:
            self.vol_mark_step(cs, cs.vol_next_mark)
            cs.vol_next_mark += MARK_MIN

    def _chain_fire(self, bk, trig_idx, H):
        """study6 settleH anti-overlap: accept iff trig >= last + H;
        the chain advances only on accepted stream events."""
        last = self.last_bet.get(bk)
        if last is not None and trig_idx < last + H:
            return False
        self.last_bet[bk] = trig_idx
        return True

    def eval_pulse_dip(self, cs, m, r5, r15):
        """Round-6 R6b close-confirmed families (ETH cells in v3):
        pulseC975_r fade at 10m and 60m (independent chains per tenor),
        dipB_q975 bounce at 10m. Thresholds from snap[m] (pre-add);
        entry = close of the mark bar. Generation gate mirrors the
        generator: trailing-90d |r5| sample count >= READY_N and the
        mark at/after engine start."""
        if cs.coin != "ETHUSDT":
            return
        if m * MIN_MS < self.engine_start_ms:
            return
        if len(cs.d5) < READY_N:
            return
        sn = cs.snap.get(m)
        if not sn:
            return
        entry = self.close_at(cs, m)
        if entry is None:
            return
        if r5 is not None and sn.get("q975_5") is not None \
                and abs(r5) >= sn["q975_5"]:
            s = 1 if r5 > 0 else -1
            side = "up" if s > 0 else "dn"
            # xPulseR source event (study7_newfam): the SAME pulseC975
            # trigger on ETH, recorded independently of the PCE/PC60E
            # chains; materialized into a BTC candidate at flush time.
            self.xpulse[m] = s
            self.counters["signals"] += 1
            if self._chain_fire("pulseC975_r|ETHUSDT|10", m, 10):
                self.emit_candidate("eth_pulseC975_fade", cs.coin, m,
                                    entry, -s, side,
                                    ax_state=self._ax_state(cs, m))
            if self._chain_fire("pulseC975_r|ETHUSDT|60", m, 60):
                self.emit_candidate("eth_pulseC975_fade60", cs.coin, m,
                                    entry, -s, side,
                                    ax_state=self._ax_state(cs, m))
        if r15 is not None and sn.get("q975_15") is not None \
                and r15 <= -sn["q975_15"]:
            self.counters["signals"] += 1
            if self._chain_fire("dipB_q975|ETHUSDT|10", m, 10):
                self.emit_candidate("eth_dipBq975_bounce", cs.coin, m,
                                    entry, 1, "dn",
                                    ax_state=self._ax_state(cs, m))

    # ---------- v5.3R guest: AGEHI record-high fade (BTC) ----
    def eval_agehi(self, cs, idx):
        """TP_BTC_AGEHI trigger, ported verbatim from the guest
        stream generation (/tmp/v53_guests.py, minute-aligned
        approximation of the two-point B-arm): on the spot 1s
        series' 10s grid, a sample that exceeds the max of the
        previous 10800 grid samples (30h) and falls in the last
        20s of its minute (grid seconds :40/:50) flags that
        minute for a 10m short. Evaluated one bar late (at bar
        idx for minute idx-1) so the minute's seconds are final
        in the live feed; in replay the series is preloaded and
        the lag is immaterial. No anti-overlap chain: the
        research stream is raw, and the assembler's per-minute
        grouping + shared cap arbitrate, as in runX."""
        if cs.coin != "BTCUSDT":
            return
        ser = self.tf_series.get(cs.coin)
        if ser is None:
            return
        st = getattr(cs, "agehi", None)
        if st is None:
            st = cs.agehi = {"next_wsec": None, "maxdq": deque(),
                             "j": 0, "flags": set()}
        last = ser["last"]
        start = ser["start"]
        if st["next_wsec"] is None:
            w0 = start + ((-start) % 10)
            st["next_wsec"] = w0
            st["j"] = w0 // 10
        # last grid sample of minute idx-1 is its :50 second
        target = (idx - 1 - WIN_MIN0) * 60 + 50
        dq = st["maxdq"]
        while st["next_wsec"] <= target:
            w = st["next_wsec"]
            i = w - start
            if i >= len(last):
                break               # seconds not fed yet; retry later
            v = last[i]
            j = st["j"]
            while dq and dq[0][0] <= j - 10800:
                dq.popleft()
            if v == v:              # NaN samples never check/push
                if j >= 10802 and dq and v > dq[0][1] and \
                        (TF_START + w) % 60 >= 40:
                    st["flags"].add((TF_START + w) // 60)
                while dq and dq[-1][1] <= v:
                    dq.pop()
                dq.append((j, v))
            st["next_wsec"] = w + 10
            st["j"] = j + 1
        st["flags"] = {mm for mm in st["flags"] if mm >= idx - 2}
        m = idx - 1
        if m in st["flags"]:
            st["flags"].discard(m)
            if m * MIN_MS >= self.engine_start_ms:
                entry = self.close_at(cs, m)
                if entry:
                    self.counters["signals"] += 1
                    self.emit_candidate(
                        "btc_agehi_short", cs.coin, m, entry, -1,
                        "dn", ax_state=self._ax_state(cs, m))

    # ---------- v3 mark families: runM fades (study7_gen R6a) ----------
    def eval_runM(self, cs, m, r5):
        """runM market-entry run fades (ETH cells in v3): at mark m,
        nb consecutive same-sign 5m bars with amplitude |ret_{5nb}|
        >= snap[m] quantile of the trailing-90d |ret_{5nb}| dist
        (snapshot-before-add) -> fade at cl[m]. Mirrors gen R6a with
        the engine's mark indexing (gen evaluates signal mark mm at
        loop mark mm+5; the seq/threshold inputs are identical)."""
        if cs.coin != "ETHUSDT":
            return
        if m * MIN_MS < self.engine_start_ms:
            return
        if len(cs.d5) < READY_N:
            return
        sn = cs.snap.get(m)
        if not sn:
            return
        entry = self.close_at(cs, m)
        if entry is None:
            return
        for nb, qkey, qtag, play in (
                (3, "q95_15", "q95", "eth_runM_n3q95_fade30"),
                (4, "q85_20", "q85", "eth_runM_n4q85_fade60")):
            thr = sn.get(qkey)
            if thr is None:
                continue
            seq = [cs.r5_hist.get(m - 5 * k) for k in range(nb - 1, 0, -1)]
            seq.append(r5)
            if any(x is None for x in seq):
                continue
            if not (all(x > 0 for x in seq) or all(x < 0 for x in seq)):
                continue
            if not self.span_present(cs, m - 5 * nb, m):
                continue
            ref = self.close_at(cs, m - 5 * nb)
            if not ref:
                continue
            amp = entry / ref - 1.0
            s = 1 if seq[0] > 0 else -1
            if (amp > 0) != (s > 0):
                continue
            if abs(amp) < thr:
                continue
            H = PLAY_INFO[play][0]
            self.counters["signals"] += 1
            if self._chain_fire(f"runM_n{nb}_{qtag}_r|{cs.coin}|{H}", m, H):
                self.emit_candidate(play, cs.coin, m, entry, -s,
                                    "up" if s > 0 else "dn")

    # ---------- v3 helpers for the extra / new families ----------
    def _range240_before(self, cs, idx):
        """Trailing-240m range over bars strictly before idx
        (study7_lib.build_axes RH/RL[240] at idx), from the bars the
        engine holds; (None, None) when no bar is present."""
        rh = None
        rl = None
        for j in range(idx - 240, idx):
            b = cs.bars.get(j)
            if b is None:
                continue
            rh = b[1] if rh is None else max(rh, b[1])
            rl = b[2] if rl is None else min(rl, b[2])
        return rh, rl

    def _vratio_raw(self, cs, tm):
        """Unrounded vratio (study7_extra trigger semantics; the
        rounded form in _vratio_at is the worker attach_feats value
        used by the trap gates and ax_state)."""
        vs = self.vsum5(cs, tm)
        if vs is None or not cs.vol_base:
            return None
        return vs / cs.vol_base

    def _ax_state(self, cs, tm):
        """study7_lib.attach_axes ax_state at minute tm, from the
        forward-filled width percentile, the bet-minute vratio
        (rounded, as attach_feats books it) and ret60 at the signal
        close."""
        wpct = cs.wpct
        vr = self._vratio_at(cs, tm)
        c = self.close_at(cs, tm)
        c60 = self.close_at(cs, tm - 60)
        r60 = (c / c60 - 1.0) if (c is not None and c60) else None
        if wpct is not None and wpct <= 0.25:
            return "sideways_narrow"
        if vr is not None and r60 is not None:
            if vr >= 1.3 and r60 >= 0.003:
                return "vol_up"
            if vr >= 1.3 and r60 <= -0.003:
                return "vol_dn"
            if vr < 0.7 and -0.005 < r60 < 0:
                return "drift_dn_lowvol"
            if vr < 0.7 and 0 < r60 < 0.005:
                return "drift_up_lowvol"
        return "other"

    def _mark_prep(self, cs, idx):
        """Mark-time causal snapshots that must be in place BEFORE
        bar idx can fire fbk candidates (attach_axes wpct uses the
        width sample AT the signal mark; the clxR threshold forward-
        fill includes the signal mark's own snapshot-before-add).
        Called once per 5m mark from fbk_closed_bar, while the L=240
        range deques still hold exactly the axes window [idx-240,
        idx-1]. The d240 ADD for the mark happens in mark_step."""
        if cs.wpct_last_mark == idx:
            return
        cs.wpct_last_mark = idx
        cs.dw.expire(idx - 30 * 1440)
        maxdq = cs.fbk_maxdq.get(240)
        mindq = cs.fbk_mindq.get(240)
        if maxdq and mindq:
            while maxdq and maxdq[0] < idx - 240:
                maxdq.popleft()
            while mindq and mindq[0] < idx - 240:
                mindq.popleft()
        c = self.close_at(cs, idx)
        if maxdq and mindq and c:
            rh = cs.bars[maxdq[0]][1]
            rl = cs.bars[mindq[0]][2]
            if rh > rl:
                w = (rh - rl) / c
                if len(cs.dw) >= 500:
                    cs.wpct = cs.dw.pct_of(w)
                cs.dw.add(idx, w)
        cs.d240.expire(idx - WARMUP_MIN)
        cs.clx_thr = cs.d240.q(0.75)

    # ---------- v3 extra families (study7_extra): vsBrkR/vsClxR/oiF ----------
    def eval_extra_marks(self, cs, m):
        """Volume-surge / volume-climax / OI-surge triggers at mark m,
        with the extra book's own distribution order: triggers are
        evaluated against the dists as they stand, this mark's
        samples are added afterwards, expiry last. Generation is
        gated on engine start; the dist feeds always run."""
        coin = cs.coin
        c_m = self.close_at(cs, m)
        c_15 = self.close_at(cs, m - 15)
        r15e = (c_m / c_15 - 1.0) if (c_m is not None and c_15) else None
        oichg = None
        if coin == "BTCUSDT":
            oi_m = self.oi_at(cs, m)
            oi_p = self.oi_at(cs, m - 60)
            if oi_m is not None and oi_p:
                oichg = oi_m / oi_p - 1.0
        if m * MIN_MS >= self.engine_start_ms and c_m is not None:
            vr = self._vratio_raw(cs, m)
            # --- volume breakout fade (vsBrkR) ---
            if vr is not None and vr >= 2.0:
                rh, rl = self._range240_before(cs, m)
                if rh is not None and rl is not None:
                    d = side = None
                    if c_m > rh:
                        d, side = -1, "up"
                    elif c_m < rl:
                        d, side = 1, "dn"
                    if d is not None:
                        self.counters["signals"] += 1
                        plays = ("btc_vsBrkR_fade", "btc_vsBrkR_fade30",
                                 "btc_vsBrkR_fade60") if coin == "BTCUSDT" \
                            else ("eth_vsBrkR_fade30",)
                        for play in plays:
                            H = PLAY_INFO[play][0]
                            if self._chain_fire(f"vsBrkR|{coin}|{H}", m, H):
                                self.emit_candidate(
                                    play, coin, m, c_m, d, side,
                                    ax_state=self._ax_state(cs, m))
            # --- volume climax fade (vsClxR, ETH 60m cell) ---
            if coin == "ETHUSDT" and vr is not None and vr >= 2.5 \
                    and r15e is not None:
                q90 = cs.d15x.q(0.90)
                if q90 is not None and abs(r15e) >= q90:
                    s = 1 if r15e > 0 else -1
                    self.counters["signals"] += 1
                    if self._chain_fire("vsClxR|ETHUSDT|60", m, 60):
                        self.emit_candidate("eth_vsClxR_fade60", coin, m,
                                            c_m, -s,
                                            "up" if s > 0 else "dn",
                                            ax_state=self._ax_state(cs, m))
            # --- OI surge follow (oiF, BTC 30m cell) ---
            if coin == "BTCUSDT" and oichg is not None \
                    and len(cs.doi) >= 2000:
                q95 = cs.doi.q(0.95)
                r60 = self.ret_at(cs, m, 60)
                if q95 is not None and oichg >= q95 and r60 is not None \
                        and abs(r60) >= 0.002:
                    s = 1 if r60 > 0 else -1
                    self.counters["signals"] += 1
                    if self._chain_fire("oiF|BTCUSDT|30", m, 30):
                        self.emit_candidate("btc_oiF_follow30", coin, m,
                                            c_m, s,
                                            "up" if s > 0 else "dn",
                                            ax_state=self._ax_state(cs, m))
        # extra-book feeds (after trigger evaluation), then expiry
        if r15e is not None:
            cs.d15x.add(m, abs(r15e))
        if oichg is not None:
            cs.doi.add(m, oichg)
        cut = m - WARMUP_MIN
        cs.d15x.expire(cut)
        cs.doi.expire(cut)

    # ---------- v3 climax extremes (study7_newfam clxR) ----------
    def eval_clx(self, cs, idx):
        """clxR at EVERY closed minute idx: close in the top/bottom
        5% of the trailing-240m range (bars < idx) with a same-sign
        ret240 beyond the forward-filled trailing-90d q75 of |ret240|
        -> fade at cl[idx]. H=30 cells on both coins."""
        if idx * MIN_MS < self.engine_start_ms:
            return
        thr = cs.clx_thr
        if thr is None:
            return
        r240 = self.ret_at(cs, idx, 240)
        if r240 is None:
            return
        rh, rl = self._range240_before(cs, idx)
        if rh is None or rl is None or rh <= rl:
            return
        c = self.close_at(cs, idx)
        if c is None:
            return
        pos = (c - rl) / (rh - rl)
        d = side = None
        if pos >= 0.95 and r240 > 0 and abs(r240) >= thr:
            d, side = -1, "up"
        elif pos <= 0.05 and r240 < 0 and abs(r240) >= thr:
            d, side = 1, "dn"
        if d is None:
            return
        play = "btc_clxR_fade30" if cs.coin == "BTCUSDT" \
            else "eth_clxR_fade30"
        self.counters["signals"] += 1
        if self._chain_fire(f"clxR|{cs.coin}|30", idx, 30):
            self.emit_candidate(play, cs.coin, idx, c, d, side)

    # ---------- run-follow windows (v2: BTC run3 only, for C1G) ----------
    def arm_windows(self, cs, a):
        """Arm run spans (bars a+1 .. a+5) using the snapshot at mark a.
        v2 keeps only the BTC run3 q90 stream (it feeds cell C1G); the
        generator's other run streams feed no v2 cell."""
        cs.windows = []
        if len(cs.d5) < READY_N:
            return
        sn = cs.snap.get(a)
        if not sn:
            return
        nbs = ((3, "q90_20"),) if cs.coin == "BTCUSDT" else ()
        for nb, qkey in nbs:
            thr = sn.get(qkey)
            if thr is None:
                continue
            seq = [cs.r5_hist.get(a - 5 * k) for k in range(nb - 1, -1, -1)]
            if any(x is None for x in seq):
                continue
            if not (all(x > 0 for x in seq) or all(x < 0 for x in seq)):
                continue
            s = 1 if seq[0] > 0 else -1
            ref = self.close_at(cs, a - 5 * nb)
            if ref is None:
                continue
            cs.windows.append({
                "strat": f"run{nb}q90", "start": a + 1, "end": a + 5,
                "mark": a, "ref": ref, "s": s,
                "in_lvl": ref * (1 + s * thr), "opp_lvl": ref * (1 - s * thr),
                "decided": False})

    def eval_window_bar(self, cs, w, bar_idx, ohlc):
        """Evaluate one bar against armed run window w. True if decided."""
        if w["decided"] or bar_idx < w["start"] or bar_idx > w["end"]:
            return False
        o, h, l, c = ohlc
        s = w["s"]
        if s > 0:
            t_in = h >= w["in_lvl"]
            t_opp = l <= w["opp_lvl"]
        else:
            t_in = l <= w["in_lvl"]
            t_opp = h >= w["opp_lvl"]
        if t_in and t_opp:
            self.counters["voids"] += 1
            w["decided"] = True
            log(f"{cs.coin} {w['strat']}: VOID at bar {bar_idx} (both levels in one bar)")
            return True
        if t_in:
            w["decided"] = True
            self.fire_run(cs, w, bar_idx, w["in_lvl"])
            return True
        if t_opp:
            self.counters["opp_cancels"] += 1
            w["decided"] = True
            return True
        return False


    # ---------- C1G firing (BTC run3 genuine-touch subset) ----------
    def fire_run(self, cs, w, trig_idx, entry):
        """BTC run_n3_q90_f stream, study6 settleH chain semantics: the
        chain advances on every ACCEPTED stream event of either
        direction (the research settles the plain bidirectional stream
        first; C1G is a subset taken afterwards). Only UP events emit a
        candidate; the fav<=0 genuine-touch filter itself is applied at
        flush time (study6_patch2 filters the settled stream), when the
        signal-completion close is final."""
        coin = cs.coin
        trig_ms = trig_idx * MIN_MS
        if trig_ms < self.engine_start_ms:
            return  # history replay: state building only
        s = w["s"]
        side = "up" if s > 0 else "dn"
        self.counters["signals"] += 1
        if not self._chain_fire("run_n3_q90_f|BTCUSDT|10", trig_idx, 10):
            return  # anti-overlap on the bidirectional stream
        if s > 0:
            self.emit_candidate("btc_run3q90_genuine", coin, trig_idx,
                                entry, s, side)

    def resolve_deferred(self, cs, m):
        """v1 leftover hook (variant B's deferred vol resolution). v2
        never defers; any legacy entries in a restored state are
        dropped - v2's C1G fav filter runs at flush time instead."""
        if self.deferred:
            self.deferred = [d for d in self.deferred
                             if d["coin"] != cs.coin]

    # ---------- fake-breakout fades (per (L, W) stream, BTC + ETH) ----------
    def fire_fbk(self, cs, tag, trig_idx, entry, direction, side, samebar,
                 x2=False, intrabar_fast=False, fast_batch=None):
        """One fbk stream event -> one candidate per cell the stream
        feeds (a stream's tenor variants share the event; the
        anti-overlap chains are per (strat, coin, tenor), exactly as
        study7_worker.settleH runs them). x2=True additionally emits
        the fbk4x2 re-poke subset event (fbk4 stream only). ax_state
        is captured here, at fire time: the axes inputs (forward-
        filled wpct, the bet-minute vratio, ret60) are exact at this
        point and would drift by flush time."""
        coin = cs.coin
        if trig_idx * MIN_MS < self.engine_start_ms:
            return
        self.counters["signals"] += 1
        plays = list(FBK_PLAYS.get((coin, tag), []))
        if x2:
            plays += FBKX2_PLAYS.get((coin, "fbk4x2"), [])
        if not plays:
            return
        state = self._ax_state(cs, trig_idx)
        fast_cands = []
        use_fast = (intrabar_fast
                    and not getattr(self, "_bootstrap_active", False)
                    and _load_fast_cfg()[0])
        trig_ms = int(time.time() * 1000) if use_fast else None
        for play in plays:
            H = PLAY_INFO[play][0]
            if self._chain_fire(f"{PLAY_STRAT[play]}|{coin}|{H}",
                                trig_idx, H):
                if use_fast:
                    fast_cands.append({
                        "play": play, "coin": coin, "trig_idx": trig_idx,
                        "entry": entry, "dir": direction, "side": side,
                        "samebar": samebar, "ax_state": state,
                        "entry_sec": int(trig_ms // 1000),
                    })
                else:
                    self.emit_candidate(play, coin, trig_idx, entry,
                                        direction, side, samebar=samebar,
                                        ax_state=state)
        if fast_cands:
            if fast_batch is not None:
                fast_batch.extend(fast_cands)
            else:
                self._fast_dispatch_intrabar(fast_cands, trig_idx, trig_ms)

    def fbk_pending_partial(self, cs, bar_idx, ohlc):
        """Intrabar: a pending poke returns the moment the edge is
        touched, per (L, W) stream. When FAST_PATH_ENABLED is True,
        all pending returns triggered on this tick are batched together
        so _fast_dispatch_intrabar selects the true highest-priority
        cell (preventing low-priority streams earlier in FBK_STRATS
        from hijacking the minute)."""
        o, h, l, c = ohlc
        fast_batch = []
        for (L, W, tag) in FBK_STRATS[cs.coin]:
            pend = cs.fbk_pend[(L, W)]
            for edge in ("up", "dn"):
                keep = []
                for (p, lvl, pc) in pend[edge]:
                    if bar_idx - p > W:
                        keep.append((p, lvl, pc))  # expiry decided at close
                        continue
                    if edge == "up" and l <= lvl:
                        self.fire_fbk(cs, tag, bar_idx, lvl, -1, "up",
                                      samebar=False,
                                      x2=(L == 240 and W == 3 and pc >= 2),
                                      intrabar_fast=True,
                                      fast_batch=fast_batch)
                        continue
                    if edge == "dn" and h >= lvl:
                        self.fire_fbk(cs, tag, bar_idx, lvl, 1, "dn",
                                      samebar=False,
                                      x2=(L == 240 and W == 3 and pc >= 2),
                                      intrabar_fast=True,
                                      fast_batch=fast_batch)
                        continue
                    keep.append((p, lvl, pc))
                pend[edge] = keep
        if fast_batch:
            self._fast_dispatch_intrabar(
                fast_batch, bar_idx, int(time.time() * 1000))

    def fbk_closed_bar(self, cs, idx, ohlc):
        """study6_gen pass-2 semantics per closed bar, per (L, W)
        stream: collect this bar's events (pending returns + same-bar
        pokes), pass each stream's events through its anti-overlap
        chain in settleH order - same-minute events sorted by
        (entry, dir, side, samebar) - then roll the L-bar ranges."""
        o, h, l, c = ohlc
        if idx % MARK_MIN == 0:
            self._mark_prep(cs, idx)
        if cs.fbk_prev_idx is not None and idx != cs.fbk_prev_idx + 1:
            for dq in cs.fbk_maxdq.values():
                dq.clear()
            for dq in cs.fbk_mindq.values():
                dq.clear()
            for pend in cs.fbk_pend.values():
                pend["up"] = []
                pend["dn"] = []
            cs.fbk_seg_start = idx
        if cs.fbk_seg_start is None:
            cs.fbk_seg_start = idx
        strats = FBK_STRATS[cs.coin]
        Ls = sorted({L for (L, _W, _t) in strats})
        cands = {tag: [] for (_L, _W, tag) in strats}
        # (1) pending returns on final bar values (intrabar-fired removed)
        for (L, W, tag) in strats:
            pend = cs.fbk_pend[(L, W)]
            for edge in ("up", "dn"):
                keep = []
                for (p, lvl, pc) in pend[edge]:
                    if idx - p > W:
                        continue  # expired: never returned within W bars
                    if edge == "up" and l <= lvl:
                        cands[tag].append((lvl, -1, "up", False,
                                           L == 240 and W == 3 and pc >= 2))
                        continue
                    if edge == "dn" and h >= lvl:
                        cands[tag].append((lvl, 1, "dn", False,
                                           L == 240 and W == 3 and pc >= 2))
                        continue
                    keep.append((p, lvl, pc))
                pend[edge] = keep
        # (2) new pokes vs the prior-L-bar range, per L; one poke feeds
        # every W variant of that L (same-bar event or pending entry)
        prev = cs.bars.get(idx - 1)
        for L in Ls:
            if idx - cs.fbk_seg_start < L:
                continue
            maxdq = cs.fbk_maxdq[L]
            mindq = cs.fbk_mindq[L]
            if not maxdq or not mindq or prev is None:
                continue
            rh = cs.bars[maxdq[0]][1]
            rl = cs.bars[mindq[0]][2]
            if rh <= rl:
                continue
            c_prev = prev[3]
            up_poke = c_prev <= rh and h > rh
            dn_poke = c_prev >= rl and l < rl
            if up_poke and dn_poke:
                self.counters["voids"] += 1
                log(f"{cs.coin} fbk L={L}: VOID at bar {idx} "
                    f"(pokes both edges in one bar)")
                continue
            if up_poke:
                if c <= rh:
                    for (LL, W, tag) in strats:
                        if LL == L:
                            # fbk4x2 subset (study7_gen): a same-bar poke
                            # fired while a (240,3) pending for this edge
                            # was live is also an x2 event.
                            x2 = (L == 240 and W == 3 and bool(
                                cs.fbk_pend[(240, 3)]["up"]))
                            cands[tag].append((rh, -1, "up", True, x2))
                else:
                    for (LL, W, tag) in strats:
                        if LL == L:
                            pc = 1
                            if L == 240 and W == 3 \
                                    and cs.fbk_pend[(L, W)]["up"]:
                                pc = max(x[2] for x in
                                         cs.fbk_pend[(L, W)]["up"]) + 1
                            cs.fbk_pend[(L, W)]["up"].append((idx, rh, pc))
            elif dn_poke:
                if c >= rl:
                    for (LL, W, tag) in strats:
                        if LL == L:
                            x2 = (L == 240 and W == 3 and bool(
                                cs.fbk_pend[(240, 3)]["dn"]))
                            cands[tag].append((rl, 1, "dn", True, x2))
                else:
                    for (LL, W, tag) in strats:
                        if LL == L:
                            pc = 1
                            if L == 240 and W == 3 \
                                    and cs.fbk_pend[(L, W)]["dn"]:
                                pc = max(x[2] for x in
                                         cs.fbk_pend[(L, W)]["dn"]) + 1
                            cs.fbk_pend[(L, W)]["dn"].append((idx, rl, pc))
        # (3) chain pass per stream in settleH (tm, ep, dir, side, sb) order
        for (L, W, tag) in strats:
            for (entry, d, side, sb, x2) in sorted(
                    cands[tag], key=lambda t: (t[0], t[1], t[2], t[3])):
                self.fire_fbk(cs, tag, idx, entry, d, side, samebar=sb,
                              x2=x2)
        # (4) roll the range windows with this bar
        for L in Ls:
            maxdq = cs.fbk_maxdq[L]
            mindq = cs.fbk_mindq[L]
            while maxdq and cs.bars[maxdq[-1]][1] <= h:
                maxdq.pop()
            maxdq.append(idx)
            while mindq and cs.bars[mindq[-1]][2] >= l:
                mindq.pop()
            mindq.append(idx)
            cut = idx - (L - 1)
            while maxdq and maxdq[0] < cut:
                maxdq.popleft()
            while mindq and mindq[0] < cut:
                mindq.popleft()
        cs.fbk_prev_idx = idx

    # ---------- study4 assembly gate ----------
    def emit_candidate(self, play, coin, trig_idx, entry, direction, side,
                       samebar=None, ax_state=None):
        """Signal-layer output. A candidate is NOT an order yet: it waits
        in the per-minute buffer until both coins have closed that
        minute, then flush_minute() runs study4 assemble() over it."""
        self.minute_buf.setdefault(trig_idx, []).append(
            {"play": play, "coin": coin, "trig_idx": trig_idx,
             "entry": entry, "dir": direction, "side": side,
             "samebar": samebar, "ax_state": ax_state})

    def _journal_skip(self, c, reason, extra=None):
        H, inc, pr, _pf, _cell = PLAY_INFO[c["play"]]
        base = {"signal_id": f"{c['play']}|{c['coin']}|{c['trig_idx']}|{H}",
                "play": c["play"], "coin": c["coin"],
                "trig_idx": c["trig_idx"],
                "trig_utc": datetime.fromtimestamp(c["trig_idx"] * MIN_MS / 1000,
                                                   timezone.utc).isoformat(),
                "dir": "up" if c["dir"] > 0 else "dn", "side": c["side"],
                "entry": c["entry"], "stake_u": resolve_stake(c["play"], c["coin"])[0],
                "payout_ratio": pr, "time_increments": inc, "H": H}
        if c["samebar"] is not None:
            base["samebar"] = c["samebar"]
        if extra:
            base.update(extra)
        self.journal(dict(base, type="SKIP", reason=reason))

    # ---------- per-arm gates (study6_patch2 stream filters) ----------
    @staticmethod
    def _bj_weekday(trig_idx):
        days_bj = (trig_idx * MIN_MS + 8 * 3600000) // 86400000
        return int((days_bj + 3) % 7)          # Mon=0 .. Sun=6, Beijing

    @staticmethod
    def _bj_block(trig_idx):
        return int(((trig_idx * MIN_MS // 3600000 + 8) % 24) // 4)

    def _vratio_at(self, cs, tm):
        """study6_worker attach_feats vratio at minute tm: 5m perp
        quote-volume sum over tm-4..tm over the forward-filled
        trailing-30d median baseline, rounded to 3 decimals; None
        when unmeasurable (research keeps the bet then)."""
        vs = self.vsum5(cs, tm)
        if vs is None or not cs.vol_base:
            return None
        return round(vs / cs.vol_base, 3)

    def _gate_drop(self, c):
        """Round-8 per-cell gates (PLAY_GATES, from v3_composition.json
        gate variants; round8 apply_variant semantics), applied to the
        settled streams BEFORE assembly - mirrored here on candidates
        before flush grouping. Returns a drop reason or None."""
        play = c["play"]
        tm = c["trig_idx"]
        g = PLAY_GATES.get(play)
        if g:
            if "weekday" in g and self._bj_weekday(tm) in g["weekday"]:
                return "gate_weekday"
            if "bjblock" in g and self._bj_block(tm) in g["bjblock"]:
                return "gate_bjblock"
            if "trap" in g:
                lo, hi = g["trap"]
                vr = self._vratio_at(self.coins[c["coin"]], tm)
                if vr is not None and lo <= vr < hi:
                    return "gate_vratio_trap"
            if "state_excl" in g and c.get("ax_state") in g["state_excl"]:
                return "gate_state_excl"
            if "state_only" in g and c.get("ax_state") not in g["state_only"]:
                return "gate_state_only"
        if play == "btc_run3q90_genuine":
            # C1G genuine-touch filter (study6_lib.run_correct): keep
            # iff fav_bps <= 0, fav vs the signal-completion close.
            cs = self.coins["BTCUSDT"]
            m5 = ((tm + 4) // 5) * 5
            sig = self.close_at(cs, m5 - 5)
            if sig is not None and c["entry"]:
                fav_bps = round(1 * (sig / c["entry"] - 1.0) * 1e4, 1)
                if fav_bps > 0:
                    return "gate_c1g_fav"
        return None


    # ================= v4 shadow: history store =================
    # Per-coin full-history minute bars (array('d'), NaN = missing),
    # indexed by absolute minute. hi/lo are masked to NaN before
    # 2026-07-01 to mirror the research data form (study7_lib.load_pair
    # has hi/lo None before 2026-07-01); closes are the true index
    # closes throughout. Feeds the L1a HTF states and the PCE pretrend.
    def _hist_append(self, coin, idx, ohlc):
        st = self.hist.get(coin)
        if st is None:
            st = self.hist[coin] = {"t0": idx, "h": array("d"),
                                    "l": array("d"), "c": array("d")}
        pos = idx - st["t0"]
        if pos < 0:
            return
        nan = float("nan")
        while len(st["c"]) <= pos:
            st["h"].append(nan)
            st["l"].append(nan)
            st["c"].append(nan)
        o, h, l, c = ohlc
        if idx < WIN_MIN0:
            h = l = nan
        st["h"][pos] = h
        st["l"][pos] = l
        st["c"][pos] = c
        tc = self.tf_close.get(coin)
        if tc is None:
            tc = self.tf_close[coin] = {}
        tc[idx] = c

    def _hist_at(self, coin, idx, field):
        st = self.hist.get(coin)
        if st is None:
            return None
        pos = idx - st["t0"]
        if pos < 0 or pos >= len(st["c"]):
            return None
        v = st[field][pos]
        return None if v != v else v

    def _hist_close(self, coin, idx):
        return self._hist_at(coin, idx, "c")

    # ================= v4 shadow: L1a HTF states =================
    # Verbatim port of v4build/L1a/l1a_run.py build_states/state_at.
    # Blocks are indexed by engine block K = abs_minute // TF (the
    # research block index differs only by the constant T_SEED offset,
    # which divides both TFs exactly).
    def _htf_block_raw(self, coin, TF, K):
        """(C, Hb, Lb, vol) for block K, computed from the hist store."""
        st = self.hist.get(coin)
        if st is None:
            return (None, None, None, None)
        t0 = st["t0"]
        nan = float("nan")
        closes = []
        hs = []
        ls = []
        for m in range(K * TF, (K + 1) * TF):
            pos = m - t0
            if 0 <= pos < len(st["c"]):
                closes.append(st["c"][pos])
                hs.append(st["h"][pos])
                ls.append(st["l"][pos])
            else:
                closes.append(nan)
                hs.append(nan)
                ls.append(nan)
        avail = [v for v in closes if v == v]
        if avail:
            C = avail[-1]
        else:
            C = self._htf_C_prev(coin, TF, K)
        hv = [v for v in hs if v == v]
        lv = [v for v in ls if v == v]
        Hb = max(hv) if hv else None
        Lb = min(lv) if lv else None
        rets = []
        for i in range(1, TF):
            a, b = closes[i - 1], closes[i]
            if a == a and b == b and a > 0 and b > 0:
                rets.append(math.log(b / a))
        vol = None
        if len(rets) >= 60:
            mu = sum(rets) / len(rets)
            vol = math.sqrt(sum((x - mu) ** 2 for x in rets) / len(rets))
        return (C, Hb, Lb, vol)

    def _htf_C_prev(self, coin, TF, K):
        cache = self.htf_cache.setdefault((coin, TF), {})
        prev = cache.get(K - 1)
        if prev is not None:
            return prev[0]
        return None

    def _htf_raw(self, coin, TF, K):
        cache = self.htf_cache.setdefault((coin, TF), {})
        if K in cache:
            return cache[K]
        st = self.hist.get(coin)
        if st is None:
            return (None, None, None, None)
        startK = st["t0"] // TF
        k = startK
        if cache:
            k = max(cache) + 1
        while k <= K:
            cache[k] = self._htf_block_raw(coin, TF, k)
            k += 1
        return cache[K]

    def _htf_derived(self, coin, TF, b):
        """(sign, trend4, pos_tercile, vol_tercile) at block b."""
        key = (coin, TF, b)
        if key in self.htf_derived:
            return self.htf_derived[key]
        C = self._htf_raw(coin, TF, b)[0]
        Cw = [self._htf_raw(coin, TF, b - i)[0] for i in range(24, -1, -1)]
        # Cw[0] = C[b-24] ... Cw[24] = C[b]
        ma20 = None
        slope = None
        if all(v is not None for v in Cw[5:]):
            ma20 = sum(Cw[5:]) / 20.0
        if all(v is not None for v in Cw):
            slope = sum(Cw[5:]) / 20.0 - sum(Cw[:20]) / 20.0
        sign = None
        t4 = None
        if C is not None and ma20 is not None:
            sign = "up" if C > ma20 else "dn"
            if slope is not None:
                if sign == "up":
                    t4 = "strong_up" if slope > 0 else "weak_up"
                else:
                    t4 = "strong_dn" if slope < 0 else "weak_dn"
        pos = None
        if b >= 19 and C is not None:
            hw = [self._htf_raw(coin, TF, b - i)[1] for i in range(19, -1, -1)]
            lw = [self._htf_raw(coin, TF, b - i)[2] for i in range(19, -1, -1)]
            hv = [v for v in hw if v is not None]
            lv = [v for v in lw if v is not None]
            if len(hv) >= 10 and len(lv) >= 10:
                h20, l20 = max(hv), min(lv)
                if h20 > l20:
                    p = (C - l20) / (h20 - l20)
                    pos = "lo" if p < 1 / 3 else "mid" if p < 2 / 3 else "hi"
        vol = None
        vb = self._htf_raw(coin, TF, b)[3]
        if vb is not None:
            w = [self._htf_raw(coin, TF, b - i)[3]
                 for i in range(min(89, b - (self.hist[coin]["t0"] // TF)), -1, -1)]
            wv = [v for v in w if v is not None]
            if len(wv) >= 45:
                share = sum(1 for v in wv if v < vb) / len(wv)
                vol = "lo" if share < 1 / 3 else "mid" if share < 2 / 3 else "hi"
        out = (sign, t4, pos, vol)
        self.htf_derived[key] = out
        return out

    def htf_value(self, coin, trig_abs, axis, direction):
        """L1a axis value for a bet triggered at absolute minute
        trig_abs (research tm = trig_abs - T_SEED minutes)."""
        if axis == "combo":
            s4 = self.htf_value(coin, trig_abs, "sign4h", direction)
            s1 = self.htf_value(coin, trig_abs, "sign1d", direction)
            if s4 is None or s1 is None:
                return None
            return s4[0] + s1[0]
        TF = 240 if axis.endswith("4h") else 1440
        b = trig_abs // TF - 1
        if b < 0:
            return None
        sign, t4, pos, vol = self._htf_derived(coin, TF, b)
        base = axis[:-2]
        if base == "sign":
            return sign
        if base == "trend4":
            return t4
        if base == "pos":
            return pos
        if base == "vol":
            return vol
        if base == "align":
            if sign is None:
                return None
            want = "up" if direction > 0 else "dn"
            return "with" if sign == want else "against"
        return None

    # ================= v4 shadow: PCE pretrend =================
    # Verbatim port of asm_verify_final.py pce_group (ETH index closes).
    def _pre_at(self, abs_min):
        a = self._hist_close("ETHUSDT", abs_min - 60)
        b = self._hist_close("ETHUSDT", abs_min - 65)
        if a is None or b is None or b == 0:
            return None
        return a / b - 1.0

    def _pce_bounds(self, day):
        if day in self.pce_bounds_cache:
            return self.pce_bounds_cache[day]
        vals = []
        for m in range((day - 30) * 1440, day * 1440):
            v = self._pre_at(m)
            if v is not None:
                vals.append(v)
        out = None
        if len(vals) >= 100:
            vals.sort()
            out = (np_quantile(vals, 1 / 3), np_quantile(vals, 2 / 3))
        self.pce_bounds_cache[day] = out
        return out

    def pce_group(self, cand):
        entry_sec = (cand["trig_idx"] + 1) * 60
        v = self._pre_at(entry_sec // 60 - 1)
        if v is None:
            return "unknown"
        b = self._pce_bounds(entry_sec // 86400)
        if b is None:
            return "unknown"
        q1, q2 = b
        cat = 0 if v <= q1 else (1 if v <= q2 else 2)
        if cat == 1:
            return "neutral"
        pulse = 1 if cand["side"] == "up" else -1
        if (pulse > 0 and cat == 2) or (pulse < 0 and cat == 0):
            return "aligned"
        return "wrong"

    # ================= v4 shadow: L5 OI / funding states =================
    # Verbatim port of v4build/L5/l5_build.py (5-min grid, asof prints,
    # trailing-30d-grid tercile buckets).
    def l5_load(self, coin, prints, funding):
        st = self.l5.setdefault(coin, {"prints": [], "fund": [],
                                       "grid_upto": -1, "oi_g": [],
                                       "lsr_g": [], "fund_g": [],
                                       "bcache": {}})
        st["prints"] = sorted(prints)
        st["fund"] = sorted(funding)

    def _l5_extend_grid(self, coin, gi_target):
        st = self.l5[coin]
        pts = st["prints"]
        fts = st["fund"]
        nan = float("nan")
        while st["grid_upto"] < gi_target:
            gi = st["grid_upto"] + 1
            gt = L5_GRID0 + gi * L5_STEP
            i = bisect.bisect_right(pts, (gt, float("inf"), float("inf"))) - 1
            if i >= 0 and gt - pts[i][0] <= 15 * 60000:
                st["oi_g"].append(pts[i][1])
                st["lsr_g"].append(pts[i][2])
            else:
                st["oi_g"].append(nan)
                st["lsr_g"].append(nan)
            j = bisect.bisect_right(fts, (gt, float("inf"))) - 1
            if j >= 0 and gt - fts[j][0] <= 8 * 3600000:
                st["fund_g"].append(fts[j][1])
            else:
                st["fund_g"].append(nan)
            oi_g = st["oi_g"]
            if gi >= 48 and oi_g[gi] == oi_g[gi] \
                    and oi_g[gi - 48] == oi_g[gi - 48] and oi_g[gi - 48] != 0:
                st.setdefault("doi4", [float("nan")] * gi).append(
                    oi_g[gi] / oi_g[gi - 48] - 1.0)
            else:
                st.setdefault("doi4", [float("nan")] * gi).append(nan)
            st["grid_upto"] = gi

    def _l5_series(self, coin, axis):
        st = self.l5[coin]
        if axis == "fund":
            return st["fund_g"]
        if axis == "oi4":
            return st["doi4"]
        raise ValueError(axis)

    def l5_bucket(self, coin, trig_abs, axis):
        ms = trig_abs * MIN_MS
        gi = (ms - L5_GRID0) // L5_STEP
        if gi < 0:
            return None
        st = self.l5.get(coin)
        if st is None:
            return None
        key = (gi, axis)
        if key in st["bcache"]:
            return st["bcache"][key]
        self._l5_extend_grid(coin, gi)
        ser = self._l5_series(coin, axis)
        v = ser[gi] if gi < len(ser) else float("nan")
        out = None
        if v == v:
            win = [x for x in ser[max(0, gi - 8640):gi] if x == x]
            if len(win) >= 288:
                win.sort()
                q1 = np_quantile(win, 1 / 3)
                q2 = np_quantile(win, 2 / 3)
                out = 0 if v < q1 else (1 if v <= q2 else 2)
        st["bcache"][key] = out
        return out

    # ================= v4 shadow: entry_sec oracle =================
    # Spot 1s hi/lo layer (research round8_prep touch semantics).
    def _touch_entry_sec(self, cand):
        trig = cand["trig_idx"]
        sec0 = trig * 60
        orc = self.sec_oracle.get(cand["coin"])
        if orc is None:
            return sec0 + 60
        start = orc["start"]
        hi = orc["hi"]
        lo = orc["lo"]
        ep = cand["entry"]

        def _h(s):
            i = s - start
            return hi[i] if 0 <= i < len(hi) else float("nan")

        def _l(s):
            i = s - start
            return lo[i] if 0 <= i < len(lo) else float("nan")

        def _touch(s):
            h, l = _h(s), _l(s)
            return h == h and l == l and l <= ep <= h

        if cand.get("samebar"):
            poke = None
            for s in range(sec0, sec0 + 60):
                h, l = _h(s), _l(s)
                if h != h or l != l:
                    continue
                if (cand["side"] == "up" and h > ep) or \
                        (cand["side"] == "dn" and l < ep):
                    poke = s
                    break
            if poke is None:
                return sec0 + 59
            for s in range(poke + 1, sec0 + 60):
                if _touch(s):
                    return s
            return poke
        for s in range(sec0, sec0 + 60):
            if _touch(s):
                return s
        if PLAY_STRAT.get(cand["play"]) == "run_n3_q90_f":
            return sec0 + 59
        return sec0

    def _entry_sec(self, cand):
        if cand["play"] in GUEST_ESEC_PLAYS:
            # v5.3R reselected guests: research rows carry an
            # expiry-second esec (build_v53r.py section 7).
            return (cand["trig_idx"] + PLAY_INFO[cand["play"]][0]) * 60
        strat = PLAY_STRAT.get(cand["play"])
        if strat and (strat.startswith("fbk") or strat == "run_n3_q90_f"):
            return self._touch_entry_sec(cand)
        return (cand["trig_idx"] + 1) * 60

    # ================= v4 shadow: cell gates / expansion =================
    def _cell_gate(self, cand, cell):
        """asm_verify_final.gate() semantics on the composition
        gate_variant_raw (exclude form). True = keep."""
        g = cell["gate"]
        if not g:
            return True
        trig = cand["trig_idx"]
        if "weekday_excl" in g and self._bj_weekday(trig) in g["weekday_excl"]:
            return False
        if "bjblock_excl" in g and self._bj_block(trig) in g["bjblock_excl"]:
            return False
        if "hourblock_excl" in g and self._bj_block(trig) in g["hourblock_excl"]:
            return False
        for k in ("trap_band", "trapband"):
            if k in g:
                vr = self._vratio_at(self.coins[cand["coin"]], trig)
                if vr is not None and g[k][0] <= vr < g[k][1]:
                    return False
        if "state_excl" in g and cand.get("ax_state") in g["state_excl"]:
            return False
        if "state_only" in g and cand.get("ax_state") not in g["state_only"]:
            return False
        if "side" in g and cand["side"] != g["side"]:
            return False
        if g.get("pretrend"):
            if self.pce_group(cand) not in ("aligned", "neutral"):
                return False
        tg = cell.get("ta_gate")
        if tg:
            lab = ta_label_for(cand["coin"], trig)
            if lab is not None and lab == tg["excl_label"]:
                return False
        return True

    def _expand_cell(self, cand, cell):
        kind = cell["kind"]
        if kind in ("l1a", "l5", "l5l1a"):
            if self._gate_drop(cand) is not None:
                return None
        elif kind == "raw":
            if not self._cell_gate(cand, cell):
                return None
        if cell["htf"] is not None:
            val = self.htf_value(cand["coin"], cand["trig_idx"],
                                 cell["htf"]["axis"], cand["dir"])
            mode = cell["htf"]["mode"]
            vals = cell["htf"]["values"]
            if mode == "keep" and val not in vals:
                return None
            if mode == "exclude" and (val is None or val in vals):
                return None
            if mode == "comp" and val in vals:
                return None
        if cell["l5"] is not None:
            b = self.l5_bucket(cand["coin"], cand["trig_idx"],
                               cell["l5"]["axis"])
            if b not in cell["l5"]["buckets"]:
                return None
        return {"play": cell["play"], "coin": cand["coin"],
                "trig_idx": cand["trig_idx"], "entry": cand["entry"],
                "dir": cand["dir"], "side": cand["side"],
                "samebar": cand.get("samebar"),
                "ax_state": cand.get("ax_state"),
                "entry_sec": self._entry_sec(cand)}


    # ================= v6.5 guest producers (ND_T7HEAVY) ==============
    # Verbatim-semantics ports of the census generators:
    #   OI_CORE  : scan_metrics.py oichase (metrics 5m rows, |oi_chg_1h|
    #              vs trailing-30d quantile of itself, follow sign of
    #              perp drift30) - validated 324/324 rows vs census.
    #   WK_DENSE : scan_sweep.py fam=wk (index 1m |ret_k| vs trailing
    #              30d quantile sampled every 10 min, weekend-only fade)
    #              - validated 153/153 rows vs census.
    # Candidates are keyed to the research bet minute (fire minute for
    # OI, ms_of(j) for WK) and carry entry_sec = (trig+1)*60, matching
    # the research esec = ms//1000 + 60.

    def _v65_st(self):
        st = getattr(self, "_v65", None)
        if st is None:
            _fl = getattr(self, "_v65_flushed_saved", None)
            st = self._v65 = {
                "fam_open": {"OI": [], "WK": []},
                "flushed": -1 if _fl is None else int(_fl),
                "oi": {}, "wk": {}, "perp_close": {}, "pc_fh": {},
                "trend_cache": {}, "cd": {}}
        return st

    @staticmethod
    def _v65_quantile(vals, q):
        """pandas/numpy linear-interpolation quantile of finite vals."""
        s = sorted(vals)
        n = len(s)
        if n == 0:
            return None
        pos = q * (n - 1)
        lo = int(pos)
        hi = min(lo + 1, n - 1)
        return s[lo] + (pos - lo) * (s[hi] - s[lo])

    def _v65_perp_close_at(self, coin, abs_min):
        return self._v65_st()["perp_close"].get(coin, {}).get(abs_min)

    def _v65_seed_perp_close(self):
        """Live start: load recorded perp closes + backfill the tail
        from the same klines endpoint (one-off, 1500 bars per coin)."""
        st = self._v65_st()
        for coin, cs in self.coins.items():
            path = os.path.join(DATA_DIR, f"perpclose_{coin}.csv")
            if os.path.exists(path):
                try:
                    with open(path) as f:
                        for line in f:
                            a = line.strip().split(",")
                            if len(a) == 2:
                                st["perp_close"].setdefault(coin, {})[
                                    int(a[0]) // MIN_MS] = float(a[1])
                except Exception:
                    pass
            try:
                rows = fetch_perp_klines(coin, 1500)
                d = st["perp_close"].setdefault(coin, {})
                for row in rows or []:
                    d[int(row[0]) // MIN_MS] = float(row[4])
            except Exception as e:
                log(f"v65 perp close backfill {coin} failed: {e}")
            log(f"v65 perp closes {coin}: "
                f"{len(st['perp_close'].get(coin, {}))} minutes")

    # ---------- family caps (duel veto port) ----------
    def _v65_trend7d_neg(self, coin, ms):
        """Causal trend7d: hourly closes from index bars, trend =
        c / mean(last 168 hourly closes incl. current) - 1, evaluated
        at the last COMPLETED hour before the signal hour. (The frozen
        research CSV lookup uses the signal hour's own final close -
        unknowable live; measured in-window delta of the causal
        convention: 3 kept rows of 9288, tiered +52.5U, DD unchanged.
        See the v6.5 build report.)"""
        st = self._v65_st()
        h_last = (int(ms) // 3600000) * 3600000 - 3600000
        key = (coin, h_last)
        if key in st["trend_cache"]:
            return st["trend_cache"][key]
        cs = self.coins[coin]
        closes = []
        ok = True
        for h in range(h_last - 167 * 3600000, h_last + 1, 3600000):
            c = self.close_at(cs, h // 60000 + 59)
            if c is None:
                ok = False
                break
            closes.append(c)
        neg = bool(ok and closes[-1] / (sum(closes) / len(closes)) - 1 < 0)
        if len(st["trend_cache"]) > 4096:
            st["trend_cache"].clear()
        st["trend_cache"][key] = neg
        return neg

    def _v65_fam_veto(self, c, m):
        """assemble2 veto port: consulted after the shared 5-cap, in
        survivor order; expiry list in ms pruned to > signal ms.
        Returns True if the candidate may proceed."""
        st = self._v65_st()
        fam = GUEST_FAM[c["play"]]
        t = c["trig_idx"] * MIN_MS
        open_f = st["fam_open"][fam]
        open_f[:] = [e for e in open_f if e > t]
        if fam == "WK":
            cap = 3
        else:
            cap = 3 if self._v65_trend7d_neg(c["coin"], t) else 1
        if len(open_f) >= cap:
            return False
        open_f.append(t + PLAY_INFO[c["play"]][0] * MIN_MS)
        return True

    def _v65_fam_unappend(self, c, m):
        st = self._v65_st()
        fam = GUEST_FAM[c["play"]]
        exp = c["trig_idx"] * MIN_MS + PLAY_INFO[c["play"]][0] * MIN_MS
        open_f = st["fam_open"][fam]
        if exp in open_f:
            open_f.remove(exp)

    # ---------- emission ----------
    def _v65_emit(self, play, coin, trig_idx, entry, direction):
        # --- v52t guard begin (2026-11-18, main-chat approved) ---
        if play not in CELL_BY_PLAY:
            # The CH1 chassis carries hardcoded guest producers
            # (_V65_OI_CIDS / _V65_WK_CIDS) whose v65_oi*/v65_wk*
            # plays are real cells in the CH1 build but are NOT
            # part of this build's composition (CELL_BY_PLAY is
            # built from V4_CELLS only). They must never reach
            # the assembly pool (KeyError in _gov_cand_ms).
            # Skip with a journal trace.
            self.counters["guest_nocell"] = (
                self.counters.get("guest_nocell", 0) + 1)
            self.journal({"type": "GUEST_NOCELL", "play": play,
                          "coin": coin, "trig_idx": trig_idx})
            return False
        # --- v52t guard end ---
        st = self._v65_st()
        if trig_idx * MIN_MS < self.engine_start_ms:
            # engine_start stale gate, parity with the incumbent
            # producers (gx15gate fix 2026-11-09): guest candidates
            # produced by history replay must never reach the live
            # order path. (2026-11-14: a needrestart engine restart
            # replayed ~2 months of guest backlog into live orders
            # because this emitter had no stale gate.)
            self.counters["guest_stale"] = (
                self.counters.get("guest_stale", 0) + 1)
            self.journal({"type": "GUEST_STALE", "play": play,
                          "coin": coin, "trig_idx": trig_idx})
            return False
        if trig_idx <= st["flushed"]:
            self.counters["guest_late"] = \
                self.counters.get("guest_late", 0) + 1
            self.journal({"type": "GUEST_LATE", "play": play,
                          "coin": coin, "trig_idx": trig_idx})
            return False
        self.minute_buf.setdefault(trig_idx, []).append(
            {"play": play, "coin": coin, "trig_idx": trig_idx,
             "entry": entry, "dir": direction,
             "side": "up" if direction > 0 else "dn",
             "samebar": None, "ax_state": None,
             "entry_sec": (trig_idx + 1) * 60})
        self.counters["signals"] = self.counters.get("signals", 0) + 1
        return True

    def _v65_cd_ok(self, st, play, fire_ms, H):
        last = st["cd"].get(play)
        if last is not None and fire_ms - last < H * MIN_MS:
            return False
        st["cd"][play] = fire_ms
        return True

    # ---------- OI_CORE ----------
    _V65_OI_CIDS = {("BTCUSDT", 0.99): (("v65_oi1", 30), ("v65_oi3", 60)),
                    ("BTCUSDT", 0.995): (("v65_oi2", 30), ("v65_oi4", 60)),
                    ("ETHUSDT", 0.995): (("v65_oi5", 10),),
                    ("ETHUSDT", 0.99): (("v65_oi6", 30),)}

    def _v65_oi_process(self, cs, idx):
        st = self._v65_st()
        o = st["oi"].setdefault(cs.coin, {"last_ts": 0, "hist": [],
                                          "chg": [], "ptr": 0})
        prints = self.l5.get(cs.coin, {}).get("prints") or []
        horizon = (idx + 1) * MIN_MS
        n = len(prints)
        ptr = o["ptr"]
        if ptr > n:
            ptr = 0
        while ptr < n and prints[ptr][0] <= o["last_ts"]:
            ptr += 1
        while ptr < n:
            ts, oi, _lsr = prints[ptr]
            if ts + 300000 > horizon:
                break
            ptr += 1
            # keep the 5m grid time-aligned across gaps (placeholder
            # rows carry oi=None -> chg NaN, exactly like a NaN row in
            # the census series; gapless input is unaffected)
            while o["hist"] and ts > o["hist"][-1][0] + 300000:
                nts = o["hist"][-1][0] + 300000
                o["hist"].append((nts, None))
                o["chg"].append(None)
            o["last_ts"] = ts
            o["hist"].append((ts, oi))
            i = len(o["hist"]) - 1
            prev = o["hist"][i - 12][1] if i >= 12 else None
            chg = (oi / prev - 1.0) if (prev and oi) else None
            o["chg"].append(chg)
            fire_ms = ts + 300000
            if chg is None or fire_ms < V65_GUEST_FROM_MS:
                continue
            a = abs(chg)
            win = [v for v in (abs(x) if x is not None else None
                               for x in o["chg"][max(0, i - 8640):i])
                   if v is not None]
            if len(win) < 4320:
                continue
            midx = ts // MIN_MS
            pc1 = self._v65_perp_close_at(cs.coin, midx)
            pc0 = self._v65_perp_close_at(cs.coin, midx - 30)
            if not pc1 or not pc0:
                continue
            import math as _math
            d30 = _math.log(pc1) - _math.log(pc0)
            if not _math.isfinite(d30) or d30 == 0:
                continue
            direction = 1 if d30 > 0 else -1
            trig = fire_ms // MIN_MS
            entry = self.close_at(cs, trig - 1)
            if entry is None:
                entry = pc1
            for q in (0.99, 0.995):
                thr = self._v65_quantile(win, q)
                if thr is None or a < thr:
                    continue
                for play, H in self._V65_OI_CIDS.get((cs.coin, q), ()):
                    if self._v65_cd_ok(st, play, fire_ms, H):
                        self._v65_emit(play, cs.coin, trig, entry,
                                       direction)
        o["ptr"] = ptr

    # ---------- WK_DENSE ----------
    _V65_WK_CIDS = {("ETHUSDT", 10, 0.99): (("v65_wk1", 30),),
                    ("ETHUSDT", 5, 0.995): (("v65_wk2", 30),
                                            ("v65_wk3", 60)),
                    ("ETHUSDT", 5, 0.9975): (("v65_wk4", 30),),
                    ("ETHUSDT", 20, 0.995): (("v65_wk5", 60),),
                    ("ETHUSDT", 10, 0.9975): (("v65_wk6", 30),),
                    ("ETHUSDT", 15, 0.9975): (("v65_wk7", 30),
                                              ("v65_wk8", 60)),
                    ("BTCUSDT", 30, 0.99): (("v65_wk9", 30),),
                    ("ETHUSDT", 20, 0.9975): (("v65_wk10", 60),),
                    ("BTCUSDT", 15, 0.9975): (("v65_wk11", 10),)}
    _V65_WK_KS = (5, 10, 15, 20, 30)
    _V65_WK_QS = (0.99, 0.995, 0.9975)

    def _v65_wk_process(self, cs, idx):
        import math as _math
        st = self._v65_st()
        w = st["wk"].setdefault(cs.coin, {"vals": {}, "pend": {},
                                          "appl": {}})
        # trailing-quantile state: samples every 10 min on the ns grid
        if (idx - V65_NS_G0_MIN) % 10 == 0:
            for k in self._V65_WK_KS:
                c1 = self.close_at(cs, idx)
                c0 = self.close_at(cs, idx - k)
                r = (_math.log(c1) - _math.log(c0)) \
                    if (c1 and c0) else None
                for q in self._V65_WK_QS:
                    key = (k, q)
                    vals = w["vals"].setdefault(key, [])
                    # applicable threshold becomes the quantile that
                    # was pending from the previous sample (shift 1),
                    # then this sample's quantile becomes pending
                    w["appl"][key] = w["pend"].get(key)
                    vals.append(abs(r) if r is not None else None)
                    if len(vals) > 4400:
                        del vals[:len(vals) - 4400]
                    fin = [v for v in vals[-4320:] if v is not None]
                    w["pend"][key] = (self._v65_quantile(fin, q)
                                      if len(fin) >= 2160 else None)
        fire_ms = (idx + 1) * MIN_MS
        if fire_ms < V65_GUEST_FROM_MS:
            return
        if _weekday_utc(fire_ms) < 5:
            return
        c1 = self.close_at(cs, idx)
        if not c1:
            return
        for (coin2, k, q), cids in self._V65_WK_CIDS.items():
            if coin2 != cs.coin:
                continue
            thr = w["appl"].get((k, q))
            if thr is None:
                continue
            c0 = self.close_at(cs, idx - k)
            if not c0:
                continue
            r = _math.log(c1) - _math.log(c0)
            if abs(r) < thr or r == 0:
                continue
            direction = -1 if r > 0 else 1        # fade
            for play, H in cids:
                if self._v65_cd_ok(st, play, fire_ms, H):
                    self._v65_emit(play, cs.coin, idx + 1, c1, direction)

    def eval_v65_guests(self, cs, idx):
        try:
            self._v65_oi_process(cs, idx)
        except Exception as e:
            self.counters["v65_oi_err"] = \
                self.counters.get("v65_oi_err", 0) + 1
            log(f"v65 oi process {cs.coin}@{idx} failed: {e}")
        try:
            self._v65_wk_process(cs, idx)
        except Exception as e:
            self.counters["v65_wk_err"] = \
                self.counters.get("v65_wk_err", 0) + 1
            log(f"v65 wk process {cs.coin}@{idx} failed: {e}")

    # ================= v4 shadow: TF (L4) module =================
    # Verbatim port of v4_w3_par detect + l4_main trend_cat / imb_state /
    # htf_state / route rules. Series are spot 1s (last, qv, tbq) in
    # window-second coordinates (0 = 2026-07-01 00:00 UTC).
    def tf_trend60(self, wmin):
        """ETH index 60-min trend at window minute wmin. Research
        builds this series from the monthly close archive (which
        covers the 2026-10-28/29 OHLC hole days), so it reads the
        dedicated close series tf_close, not the OHLC hist store."""
        if wmin - 60 < 0:
            return None
        tc = self.tf_close.get("ETHUSDT", {})
        a = tc.get(WIN_MIN0 + wmin)
        b = tc.get(WIN_MIN0 + wmin - 60)
        if a is None or b is None or b == 0:
            return None
        return a / b - 1.0

    def tf_trend_bounds(self, day):
        if day in self.tf_bounds_cache:
            return self.tf_bounds_cache[day]
        vals = []
        for wm in range((day - 30) * 1440, day * 1440):
            v = self.tf_trend60(wm)
            if v is not None:
                vals.append(v)
        out = None
        if vals:
            vals.sort()
            out = (np_quantile(vals, 1 / 3), np_quantile(vals, 2 / 3))
        self.tf_bounds_cache[day] = out
        return out

    def tf_trend_cat(self, entry_wsec):
        mc = entry_wsec // 60 - 1
        v = self.tf_trend60(mc)
        if v is None:
            return -1
        b = self.tf_trend_bounds(entry_wsec // 86400)
        if b is None:
            return -1
        if v <= b[0]:
            return 0
        if v <= b[1]:
            return 1
        return 2

    def tf_imb_state(self, entry_wsec, bet_dir):
        ser = self.tf_series.get("ETHUSDT")
        if ser is None or "imb60" not in ser:
            return "unknown"
        idx = entry_wsec - 1 - ser["start"]
        if idx < 0 or idx >= len(ser["imb60"]):
            return "unknown"
        thr = self.tf_thr_imb.get(entry_wsec // 86400)
        if thr is None:
            return "unknown"
        v = ser["imb60"][idx]
        q = ser["qv60"][idx]
        if v != v or q != q or q < thr["floor"]:
            return "unknown"
        lab = "sell" if v <= thr["q33"] else "buy" if v > thr["q67"] else "neutral"
        if (bet_dir > 0 and lab == "buy") or (bet_dir < 0 and lab == "sell"):
            return "aligned"
        if (bet_dir > 0 and lab == "sell") or (bet_dir < 0 and lab == "buy"):
            return "counter"
        return "neutral"

    def tf_htf_aligned(self, entry_wsec, pulse):
        bar_end_min = (entry_wsec // 14400) * 240
        last_c = self._hist_close("ETHUSDT", WIN_MIN0 + bar_end_min - 1)
        prev_c = self._hist_close("ETHUSDT", WIN_MIN0 + bar_end_min - 241)
        if last_c is None or prev_c is None or prev_c == 0:
            return False
        tr = last_c / prev_c - 1.0
        return tr != 0 and (1 if tr > 0 else -1) == pulse

    def _tf_event(self, src, W, q, pulse, ev_wsec, intrabar_fast=False,
                  fast_batch=None):
        entry_wsec = ev_wsec + 1
        cat = self.tf_trend_cat(entry_wsec)
        if (pulse > 0 and cat != 2) or (pulse < 0 and cat != 0):
            return
        cell = TF_CELL_BY_CFG.get((src, W, q))
        if cell is None:
            return
        bet_dir = -pulse
        st = self.tf_imb_state(entry_wsec, bet_dir)
        route = cell["tf"]["route"]
        if route == "keep_counter":
            if st != "counter":
                return
        elif route == "combo":
            if st != "counter" or not self.tf_htf_aligned(entry_wsec, pulse):
                return
        ser = self.tf_series.get("ETHUSDT")
        ep = None
        if ser is not None and 0 <= entry_wsec - ser["start"] < len(ser["last"]):
            ep = ser["last"][entry_wsec - ser["start"]]
        if ep is None or ep != ep:
            if ser is not None and 0 <= ev_wsec - ser["start"] < len(ser["last"]):
                ep = ser["last"][ev_wsec - ser["start"]]
        if ep is None or ep != ep:
            ep = 0.0
        trig_abs = WIN_MIN0 + entry_wsec // 60
        # --- audit M1 depth gate (2026-11-15): a TF pulse
        # replayed from history (state/cursor lost) must never
        # reach minute_buf. The on_signal gate is the primary
        # fence; this is the second fence at the producer, so a
        # stale pulse cannot even enter the assembly buffer.
        if trig_abs * MIN_MS < self.engine_start_ms:
            self.counters["tf_stale"] = \
                self.counters.get("tf_stale", 0) + 1
            return
        cand = {"play": cell["play"], "coin": "ETHUSDT", "trig_idx": trig_abs,
                "entry": float(ep), "dir": bet_dir,
                "side": "up" if pulse > 0 else "dn", "samebar": False,
                "ax_state": "other", "entry_sec": TF_START + entry_wsec}
        if (intrabar_fast
                and not getattr(self, "_bootstrap_active", False)
                and _load_fast_cfg()[0]):
            if fast_batch is not None:
                fast_batch.append(cand)
            else:
                self._fast_dispatch_intrabar([cand], trig_abs,
                                             int(time.time() * 1000))
            return
        self.minute_buf.setdefault(trig_abs, []).append(cand)

    def _tf_fast_ingest_sec(self, coin, sec, cl, qv, tbq, hi_, lo_):
        """Ingest one closed 1-second spot bar from WebSocket in O(1)
        and immediately fire TF pulse detection (v4_55 / v4_57) when
        FAST_PATH_ENABLED is True."""
        ser = self.tf_series.get(coin)
        if ser is None or "last" not in ser:
            return
        wsec = sec - TF_START
        i = wsec - ser["start"]
        if i < 0:
            return
        while i >= len(ser["last"]):
            ser["last"].append(float("nan"))
            ser["hi"].append(float("nan"))
            ser["lo"].append(float("nan"))
            if "qv" in ser:
                ser["qv"].append(0.0)
                ser["tbq"].append(0.0)
            if "imb60" in ser:
                ser["imb60"].append(float("nan"))
                ser["qv60"].append(float("nan"))
        ser["last"][i] = cl
        ser["hi"][i] = hi_
        ser["lo"][i] = lo_
        if "qv" in ser:
            ser["qv"][i] = qv
            ser["tbq"][i] = tbq
        if "imb60" in ser and i >= 59:
            sq = sum(ser["qv"][i - 59:i + 1])
            st_ = sum(ser["tbq"][i - 59:i + 1])
            ser["qv60"][i] = sq
            ser["imb60"][i] = st_ / sq if sq > 0 else float("nan")
        # Keep detection cursor strictly monotonic so tf_live_poll
        # never re-detects this second.
        cur = self.tf_cursor.get(coin)
        if cur is not None and wsec < cur:
            return
        self.tf_cursor[coin] = wsec + 1
        if getattr(self, "_bootstrap_active", False):
            return
        day = wsec // 86400
        if (coin, 30, day) not in self.tf_thr_pulse:
            self.tf_compute_thresholds(day)
        last = ser["last"]
        start = ser["start"]
        if cl == cl:
            tf_batch = []
            for W in (30, 60):
                thr = self.tf_thr_pulse.get((coin, W, day))
                if thr is None or wsec - W < start:
                    continue
                pw = last[i - W]
                if pw != pw or pw == 0:
                    continue
                r = cl / pw - 1.0
                for qname, thi, tlo in (
                        ("q99", thr[2], thr[1]),
                        ("q995", thr[3], thr[0])):
                    if r >= thi:
                        k = (coin, W, qname, 1)
                        if wsec - self.tf_lastkept.get(k, -10 ** 9) >= 600:
                            self.tf_lastkept[k] = wsec
                            self._tf_event(coin, W, qname, 1, wsec,
                                           intrabar_fast=True,
                                           fast_batch=tf_batch)
                    if r <= tlo:
                        k = (coin, W, qname, -1)
                        if wsec - self.tf_lastkept.get(k, -10 ** 9) >= 600:
                            self.tf_lastkept[k] = wsec
                            self._tf_event(coin, W, qname, -1, wsec,
                                           intrabar_fast=True,
                                           fast_batch=tf_batch)
            if tf_batch:
                trig_ms = int(time.time() * 1000)
                by_m = {}
                for c in tf_batch:
                    by_m.setdefault(c["trig_idx"], []).append(c)
                for m_k, grp in by_m.items():
                    self._fast_dispatch_intrabar(grp, m_k, trig_ms)

    def tf_process_to(self, target_wsec):
        """Advance pulse detection over both source series up to
        target_wsec (exclusive). Thresholds must be present in
        self.tf_thr_pulse / self.tf_thr_imb (injected by the audit
        harness, or computed by tf_compute_thresholds in live mode)."""
        for src in ("BTCUSDT", "ETHUSDT"):
            ser = self.tf_series.get(src)
            if ser is None:
                continue
            cur = self.tf_cursor.get(src)
            if cur is None:
                cur = ser["start"]
            last = ser["last"]
            start = ser["start"]
            end = min(target_wsec, start + len(last))
            s = cur
            while s < end:
                day = s // 86400
                i = s - start
                p = last[i]
                if p == p:
                    for W in (30, 60):
                        thr = self.tf_thr_pulse.get((src, W, day))
                        if thr is None or s - W < start:
                            continue
                        pw = last[i - W]
                        if pw != pw or pw == 0:
                            continue
                        r = p / pw - 1.0
                        for qname, thi, tlo in (
                                ("q99", thr[2], thr[1]),
                                ("q995", thr[3], thr[0])):
                            if r >= thi:
                                k = (src, W, qname, 1)
                                if s - self.tf_lastkept.get(k, -10 ** 9) >= 600:
                                    self.tf_lastkept[k] = s
                                    self._tf_event(src, W, qname, 1, s)
                            if r <= tlo:
                                k = (src, W, qname, -1)
                                if s - self.tf_lastkept.get(k, -10 ** 9) >= 600:
                                    self.tf_lastkept[k] = s
                                    self._tf_event(src, W, qname, -1, s)
                s += 1
            self.tf_cursor[src] = s

    def tf_through_wsec(self):
        if not self.tf_cursor:
            return None
        return min(self.tf_cursor.values())

    def tf_compute_thresholds(self, day):
        """Live-mode daily thresholds, stdlib port of the research
        formulas (v4_w3_par.detect_worker / v4_w5_prep)."""
        for src in ("BTCUSDT", "ETHUSDT"):
            ser = self.tf_series.get(src)
            if ser is None:
                continue
            last = ser["last"]
            start = ser["start"]
            for W in (30, 60):
                if (src, W, day) in self.tf_thr_pulse:
                    continue
                vals = []
                lo = max((day - 30) * 86400, W)
                for s in range(lo, day * 86400):
                    i = s - start
                    if 0 <= i < len(last) and i - W >= 0:
                        a, b = last[i], last[i - W]
                        if a == a and b == b and b != 0:
                            vals.append(a / b - 1.0)
                if len(vals) < 1000:
                    continue
                vals.sort()
                self.tf_thr_pulse[(src, W, day)] = (
                    np_quantile(vals, 0.005), np_quantile(vals, 0.01),
                    np_quantile(vals, 0.99), np_quantile(vals, 0.995))
        ser = self.tf_series.get("ETHUSDT")
        if ser is not None and "imb60" in ser and day not in self.tf_thr_imb:
            imb = ser["imb60"]
            qv = ser["qv60"]
            start = ser["start"]
            si = []
            sq = []
            lo = (day - 30) * 86400 + 59
            for s in range(lo, day * 86400, 10):
                i = s - start
                if 0 <= i < len(imb):
                    if imb[i] == imb[i]:
                        si.append(imb[i])
                    if qv[i] == qv[i]:
                        sq.append(qv[i])
            if len(si) >= 1000 and sq:
                si.sort()
                sqs = sorted(sq)
                med = sqs[len(sqs) // 2] if len(sqs) % 2 else \
                    0.5 * (sqs[len(sqs) // 2 - 1] + sqs[len(sqs) // 2])
                if med == med:
                    self.tf_thr_imb[day] = {
                        "q33": np_quantile(si, 1 / 3),
                        "q67": np_quantile(si, 2 / 3),
                        "floor": 0.5 * med}

    # ================= v4 shadow: live second-series feeds =================
    def _tf_trim(self, coin):
        """S2 (2026-11-15): rolling trim of the TF second series.
        Every live reader uses tail data only — detection reads
        forward from tf_cursor, thresholds read the trailing
        30d, D/U settlement reads the order's own entry
        seconds — so the head older than TF_KEEP_SEC (32d:
        30d threshold window + 2d margin) is dead weight.
        Trimming caps the series (and RSS) instead of growing
        ~9.7MB/day forever. All indexes are relative to
        ser["start"], so advancing start keeps every reader
        correct; the caller refreshes sec_oracle right after.
        Fail-closed: never trim past the detection cursor
        (minus a 1h margin), and never trim when the arrays
        are not all the same length."""
        ser = self.tf_series.get(coin)
        if ser is None:
            return
        n = len(ser["last"])
        if n <= TF_KEEP_SEC:
            return
        names = ("last", "hi", "lo", "qv", "tbq", "imb60", "qv60")
        if any(ser.get(k) is None or len(ser[k]) != n
               for k in names if k in ser):
            log(f"tf trim skipped {coin}: series lengths differ")
            return
        drop = n - TF_KEEP_SEC
        cur = self.tf_cursor.get(coin)
        if cur is None:
            return
        drop = min(drop, max(0, cur - ser["start"] - 3600))
        if drop <= 0:
            return
        ser["start"] += drop
        for k in names:
            arr = ser.get(k)
            if arr is not None:
                del arr[:drop]
        self.counters["tf_trimmed_secs"] = \
            self.counters.get("tf_trimmed_secs", 0) + drop

    def tf_live_poll(self):
        """Spot 1s klines via the public data mirror; appends new
        seconds to the TF series (last/qv/tbq) and advances detection.
        Failures only degrade the TF cells."""
        try:
            now_s = int(time.time())
            for coin in ("BTCUSDT", "ETHUSDT"):
                rows = fetch_spot_1s(coin, 1000)
                if not rows:
                    continue
                ser = self.tf_series.get(coin)
                if ser is None:
                    continue
                for sec, cl, qv, tbq, hi_, lo_ in rows:
                    wsec = sec - TF_START
                    i = wsec - ser["start"]
                    if i < 0:
                        continue
                    while i >= len(ser["last"]):
                        ser["last"].append(float("nan"))
                        ser["hi"].append(float("nan"))
                        ser["lo"].append(float("nan"))
                        if "qv" in ser:
                            ser["qv"].append(0.0)
                            ser["tbq"].append(0.0)
                        if "imb60" in ser:
                            # keep imb60/qv60 the same length as the
                            # second series so _tf_rebuild_imb stays
                            # on its incremental tail path instead of
                            # recomputing the full series every poll
                            ser["imb60"].append(float("nan"))
                            ser["qv60"].append(float("nan"))
                    ser["last"][i] = cl
                    ser["hi"][i] = hi_
                    ser["lo"][i] = lo_
                    if "qv" in ser:
                        ser["qv"][i] = qv
                        ser["tbq"][i] = tbq
                # audit S2 (2026-11-15): rolling trim BEFORE the
                # imb rebuild and the oracle refresh, so both
                # see the post-trim start (start+len is
                # invariant under a trim).
                self._tf_trim(coin)
                self._tf_rebuild_imb(coin)
                self.sec_oracle[coin] = {"start": TF_START + ser["start"],
                                         "hi": ser["hi"], "lo": ser["lo"]}
            today = (now_s - TF_START) // 86400
            self.tf_compute_thresholds(today)
            target = min(ser["start"] + len(ser["last"])
                         for ser in self.tf_series.values()) - 2
            if target > 0:
                self.tf_process_to(target)
        except Exception as e:  # noqa: BLE001
            log(f"tf live poll failed: {type(e).__name__}: {e}")

    def _tf_rebuild_imb(self, coin):
        ser = self.tf_series.get(coin)
        if ser is None or "qv" not in ser:
            return
        qv = ser["qv"]
        tbq = ser["tbq"]
        n = len(qv)
        imb = ser.get("imb60")
        qv60 = ser.get("qv60")
        if imb is None or len(imb) != n:
            imb = array("d", [float("nan")] * n)
            qv60 = array("d", [float("nan")] * n)
            ser["imb60"] = imb
            ser["qv60"] = qv60
            from_i = 0
        else:
            from_i = max(0, n - 120)
        sq = 0.0
        st_ = 0.0
        warm = max(0, from_i - 59)
        for i in range(warm, n):
            sq += qv[i]
            st_ += tbq[i]
            if i - 60 >= warm:
                sq -= qv[i - 60]
                st_ -= tbq[i - 60]
            if i >= from_i and i >= 59:
                qv60[i] = sq
                imb[i] = st_ / sq if sq > 0 else float("nan")

    def l5_live_poll(self):
        """Forward L5 prints/funding via fapi public data endpoints;
        appended points persist to the seed CSVs in BASE."""
        try:
            for coin in ("BTCUSDT", "ETHUSDT"):
                oi_rows = fetch_metrics_hist(coin, "openInterestHist", 96)
                lsr_rows = fetch_metrics_hist(
                    coin, "topLongShortPositionRatio", 96)
                lsr_map = {ts: v for ts, v in lsr_rows}
                st = self.l5.setdefault(
                    coin, {"prints": [], "fund": [], "grid_upto": -1,
                           "oi_g": [], "lsr_g": [], "fund_g": [],
                           "bcache": {}})
                have = {p[0] for p in st["prints"]}
                newp = []
                for ts, oi in oi_rows:
                    if ts in lsr_map and ts not in have:
                        newp.append((ts, oi, lsr_map[ts]))
                if newp:
                    st["prints"] = sorted(st["prints"] + newp)
                    with open(os.path.join(
                            DATA_DIR, f"l5_metrics_{coin}.csv"), "a") as f:
                        for ts, oi, lsr in newp:
                            f.write(f"{ts},{oi:.10f},{lsr:.10f}\n")
                fr = fetch_funding_hist(coin, 24)
                havef = {p[0] for p in st["fund"]}
                newf = [r for r in fr if r[0] not in havef]
                if newf:
                    st["fund"] = sorted(st["fund"] + newf)
                    with open(os.path.join(
                            DATA_DIR, f"l5_funding_{coin}.csv"), "a") as f:
                        for ts, rate in newf:
                            f.write(f"{ts},{rate:.10f}\n")
        except Exception as e:  # noqa: BLE001
            log(f"l5 live poll failed: {type(e).__name__}: {e}")

    def _v4_live_seed(self):
        """Live-mode seeding (the audit harness injects its own series
        instead): L5 seed CSVs and TF second-series seed bins."""
        for coin in ("BTCUSDT", "ETHUSDT"):
            mp = os.path.join(DATA_DIR, f"l5_metrics_{coin}.csv")
            fp = os.path.join(DATA_DIR, f"l5_funding_{coin}.csv")
            if os.path.exists(mp):
                prints = []
                with open(mp) as f:
                    for line in f:
                        a = line.strip().split(",")
                        if len(a) == 3:
                            prints.append((int(a[0]), float(a[1]),
                                           float(a[2])))
                fund = []
                if os.path.exists(fp):
                    with open(fp) as f:
                        for line in f:
                            a = line.strip().split(",")
                            if len(a) == 2:
                                fund.append((int(a[0]), float(a[1])))
                self.l5_load(coin, prints, fund)
                log(f"l5 seed {coin}: {len(prints)} prints, "
                    f"{len(fund)} funding rows")
            tp = os.path.join(DATA_DIR, f"tf_seed_{coin}.json")
            if os.path.exists(tp):
                meta = json.load(open(tp))
                ser = {"start": int(meta["start_wsec"])}
                for name in ("last", "hi", "lo", "qv", "tbq"):
                    bp = os.path.join(DATA_DIR, f"tf_seed_{coin}_{name}.bin")
                    if os.path.exists(bp):
                        arr = array("d")
                        with open(bp, "rb") as f:
                            arr.frombytes(f.read())
                        ser[name] = arr
                self.tf_series[coin] = ser
                if "qv" in ser:
                    self._tf_rebuild_imb(coin)
                if all(k in ser for k in ("last", "hi", "lo")):
                    if not self.tf_cursor.get(coin):
                        self.tf_cursor[coin] = ser["start"] + \
                            len(ser["last"]) - 120
                    self.sec_oracle[coin] = {
                        "start": TF_START + ser["start"],
                        "hi": ser["hi"], "lo": ser["lo"]}
                    log(f"tf seed {coin}: {len(ser['last'])} seconds "
                        f"from wsec {ser['start']}")
                else:
                    # incomplete seed bins degrade TF cells only,
                    # never kill startup (2026-11-07 hardening)
                    log(f"tf seed {coin}: incomplete series "
                        f"{sorted(ser)}; TF seeding skipped")


    # ================= v5 governor: D30'-G1 =================
    # Sub-segments = stage-1 S4 segments (BTC break of the prior-24h
    # low + BTC rebound_frac <= 0.30 + own ret240 percentile <= 35,
    # 5-min grid, gap <= 35 min merged, span >= 25 min) typed GRIND by
    # eff_ratio_3h >= own q50 AND bounce_share_3h <= own q50 (GOV_THR_G1,
    # per-coin full-ext-window distributions), same merge rules.
    # Inside a sub-segment, each (pair, candidate-ms) group of gated
    # LONG candidates spawns one 30m trend-follow SHORT (D30) sourced
    # at the group's min(priority, sub_index, cell_id) long, priced at
    # the spot-1s last of esec = src_ms//1000 + 60, settled at
    # esec + 1800 on the same series (research caliber verbatim).
    # A D candidate at (coin, minute) removes ALL native longs at
    # that (coin, minute) before assembly (stage-3 side_choice).
    # Segment source: "injected" (gov_subsegs.json in BASE - audit
    # replay with research intervals) or "online" (live default:
    # causal segment machine over the engine's own close history).
    # DEPLOYED online form (strict, causal): a grind point is a
    # grid point where the S4 state itself is ON and the shape test
    # passes - a pointwise subset of the research grind points
    # (research membership is segment-interval based, which is only
    # knowable in hindsight). Sub-segments are derived from the
    # recorded points with the research merge/span rules and cover
    # [first, last + 5] once their span reaches 25 min. Measured on
    # the ISO audit replay: every online governance action is a
    # research action (D candidates 163/163 aligned, zero false),
    # at ~40% of the research dose - the missed actions sit in
    # segment-interior state gaps and pre-confirmation heads, which
    # no causal machine can cover. Richer causal emulations
    # (interval tracking with tentative coverage) were replayed and
    # rejected: they bought recall with 30-50% unvalidated actions,
    # which would make the shadow's evidence unattributable.
    _GOV_T0MIN = 29632320        # 2026-05-05 00:00 UTC, grid origin

    def _gov_state(self):
        g = getattr(self, "_gov", None)
        if g is None:
            g = self._gov = {"mode": None, "subsegs": None, "pairs": {},
                             "day": getattr(self, "_v5day_saved", {}) or {},
                             "btc_feat": None}
            p = os.path.join(DATA_DIR, "gov_subsegs.json")
            if os.path.exists(p):
                with open(p) as f:
                    raw = json.load(f)
                g["subsegs"] = {k: [(int(a), int(b)) for a, b in v]
                                for k, v in raw.items()}
                g["mode"] = "injected"
            else:
                g["mode"] = "online"
            log(f"v5 governor mode: {g['mode']}")
        return g

    def _gov_seg_of(self, pair, ms):
        g = self._gov_state()
        if g["mode"] == "injected":
            for a, b in g["subsegs"].get(pair, ()):
                if a <= ms <= b:
                    return (a, b)
            return None
        st = g["pairs"].get(pair)
        if st is None:
            return None
        gi = int(ms) // 60000
        for a, b, is_last in self._gov_sub_runs(st):
            if b - a < 25:
                continue
            if a <= gi <= b + 5:
                return (a * 60000, (b + 5) * 60000)
        return None

    def _gov_sub_runs(self, st):
        # grind-point runs (merge gap <= 35) over the recorded points
        runs = []
        for gpt in st["gpts"]:
            g = gpt[0]
            if runs and g - runs[-1][1] <= 35:
                runs[-1][1] = g
            else:
                runs.append([g, g])
        return [(a, b, k == len(runs) - 1)
                for k, (a, b) in enumerate(runs)]

    def _gov_cand_ms(self, c):
        # research pool ms: TF cells carry their entry second; every
        # other cell is minute-aligned to its trigger minute.
        if CELL_BY_PLAY[c["play"]].get("kind") == "tf":
            return int(c["entry_sec"]) * 1000
        return c["trig_idx"] * MIN_MS

    def _gov_last_at(self, coin, esec):
        ser = self.tf_series.get(coin)
        if not ser:
            return None
        i = esec - TF_START - ser["start"]
        if 0 <= i < len(ser["last"]):
            v = ser["last"][i]
            if v == v:
                return float(v)
        return None

    def _v5_govern(self, expanded, m):
        if not expanded:
            return expanded
        if V65_NO_D30:
            # v6.5 drops D30: no flips, no side-choice drops. The
            # online segment machine still advances (state stays
            # warm for forensics); behavior equals the research
            # subset() with the D30 layer removed.
            g0 = self._gov_state()
            if g0["mode"] == "online":
                self._gov_advance(m)
            return expanded
        g = self._gov_state()
        if g["mode"] == "online":
            _closed = [cs.last_closed_idx for cs in self.coins.values()
                       if cs.last_closed_idx is not None]
            if _closed:
                self._gov_advance(min(m, min(_closed)))
        by_coin = {}
        for c in expanded:
            by_coin.setdefault(c["coin"], []).append(c)
        drop = set()
        adds = []
        for coin, cs_ in by_coin.items():
            groups = {}
            for c in cs_:
                if c["dir"] != 1:
                    continue
                ms = self._gov_cand_ms(c)
                seg = self._gov_seg_of(coin, ms)
                if seg is not None:
                    groups.setdefault(ms, []).append((c, seg))
            if not groups:
                continue
            created = False
            emit_flips = _load_fast_cfg()[1]
            for ms, lst in groups.items():
                src, seg = min(lst, key=lambda cs2: (
                    CELL_BY_PLAY[cs2[0]["play"]]["priority"],
                    CELL_BY_PLAY[cs2[0]["play"]]["sub_index"],
                    CELL_BY_PLAY[cs2[0]["play"]]["cell_id"]))
                created = True
                if not emit_flips:
                    continue
                esec = ms // 1000 + 60
                entry = self._gov_last_at(coin, esec)
                scell = CELL_BY_PLAY[src["play"]]
                if entry is None:
                    self.journal({"type": "GOV_D_NOPRICE", "coin": coin,
                                  "trig_idx": m, "esec": esec,
                                  "src_play": src["play"]})
                    continue
                dc = {"play": "v5_D30", "coin": coin, "trig_idx": m,
                      "entry": entry, "dir": -1, "side": "dn",
                      "samebar": None, "ax_state": None,
                      "entry_sec": esec,
                      "gov_prio": scell["priority"],
                      "gov_sub": scell["sub_index"] + 0.5,
                      "gov_evpb": 0.2215, "gov_eff": 0.007383333333333334}  # V52-REPRO 2026-12-01: D30 paper value (evpb_beat1130)
                adds.append(dc)
                self.journal({"type": "GOV_D_CAND", "coin": coin,
                              "trig_idx": m,
                              "trig_utc": datetime.fromtimestamp(
                                  m * MIN_MS / 1000,
                                  timezone.utc).isoformat(),
                              "esec": esec, "src_play": src["play"],
                              "src_cell": scell["cell_id"], "src_ms": ms,
                              "prio": dc["gov_prio"], "sub": dc["gov_sub"],
                              "subseg": [seg[0], seg[1]], "mode": g["mode"]})
            if created:
                for c in cs_:
                    if c["dir"] == 1:
                        drop.add(id(c))
                        self.counters["gov_blocks"] = \
                            self.counters.get("gov_blocks", 0) + 1
                        self._v5_tally("block", c, None)
                        self.journal({"type": "GOV_LONG_STOP",
                                      "play": c["play"], "coin": coin,
                                      "trig_idx": m,
                                      "trig_utc": datetime.fromtimestamp(
                                          m * MIN_MS / 1000,
                                          timezone.utc).isoformat(),
                                      "reason": "v5_gov_d30g1_side_choice"})
        if drop:
            expanded = [c for c in expanded if id(c) not in drop]
        return expanded + adds

    # ---------- online segment machine (live mode) ----------
    def _gov_pair(self, pair):
        g = self._gov_state()
        st = g["pairs"].get(pair)
        if st is None:
            st = g["pairs"][pair] = {
                "t0": None, "next": None, "cl": array("d"),
                "csr": array("d", [0.0]), "csa": array("d", [0.0]),
                "cb": array("d", [0.0]), "cpb": array("d", [0.0]),
                "csd": array("d", [0.0]), "r240": array("d"),
                "grid_next": None, "gpts": [], "seg_conf": [],
                "gpts_u": [], "gpts_uf": [], "seg_conf_u": [],
                "seg_conf_uf": [], "now": None}
        return st

    def _gov_append_min(self, pair, idx):
        st = self._gov_pair(pair)
        cl = st["cl"]
        v = self._hist_close(pair, idx)
        v = float("nan") if v is None else float(v)
        pos = idx - st["t0"]
        prev = cl[pos - 1] if pos >= 1 else float("nan")
        cl.append(v)
        r = v / prev - 1.0 if (prev == prev and v == v and prev != 0) \
            else float("nan")
        st["csr"].append(st["csr"][-1] + (r if r == r else 0.0))
        st["csa"].append(st["csa"][-1] + (abs(r) if r == r else 0.0))
        st["csd"].append(st["csd"][-1] + (abs(v - prev)
                                          if (v == v and prev == prev)
                                          else 0.0))
        if pos >= 240:
            b0 = cl[pos - 240]
            st["r240"].append(v / b0 - 1.0 if (b0 == b0 and v == v
                                               and b0 != 0)
                              else float("nan"))
        else:
            st["r240"].append(float("nan"))
        j = idx - 30
        if j >= st["t0"]:
            jp = j - st["t0"]
            cj = cl[jp]
            b = 0.0
            pb = 0.0
            if cj == cj:
                vals = [x for x in cl[jp:jp + 31] if x == x]
                if vals and max(vals) >= cj * 1.003:
                    b = 1.0
                if vals and min(vals) <= cj * 0.997:
                    pb = 1.0
            st["cb"].append(st["cb"][-1] + b)
            st["cpb"].append(st["cpb"][-1] + pb)
        st["next"] = idx + 1

    def _gov_btc_feat(self, gpos):
        g = self._gov_state()
        bf = g.get("btc_feat")
        if bf is not None and bf[0] == gpos:
            return bf[1], bf[2]
        bst = self._gov_pair("BTCUSDT")
        bcl = bst["cl"]
        bi = gpos - bst["t0"]
        brk = 0.0
        reb = float("nan")
        if 0 <= bi < len(bcl):
            bc = bcl[bi]
            if bc == bc and bi >= 1440:
                win = [x for x in bcl[bi - 1440:bi] if x == x]
                if len(win) >= 1152 and bc < min(win):
                    brk = 1.0
            if bi >= 179:
                seg = bcl[bi - 179:bi + 1]
                vals = [(k, x) for k, x in enumerate(seg) if x == x]
                if vals:
                    jk, jv = min(vals, key=lambda kv: kv[1])
                    peak = max(x for k, x in vals if k <= jk)
                    if peak:
                        fall = jv / peak - 1.0
                        if fall < -0.001:
                            reb = (bc / jv - 1.0) / abs(fall) \
                                if jv else float("nan")
        g["btc_feat"] = (gpos, brk, reb)
        return brk, reb

    def _gov_features(self, pair, gpos):
        """(s4_on, eff_ratio_3h, bounce_share_3h) at grid minute gpos,
        stage-1/stage-2 formulas on the appended close arrays."""
        st = self._gov_pair(pair)
        cl = st["cl"]
        i = gpos - st["t0"]
        if i < 0 or i >= len(cl):
            return (False, float("nan"), float("nan"))
        eff = float("nan")
        if i >= 179:
            den = st["csa"][i + 1] - st["csa"][i - 179]
            if den > 0:
                eff = abs(st["csr"][i + 1] - st["csr"][i - 179]) / den
        bnc = float("nan")
        if i >= 210 and i - 29 < len(st["cb"]):
            bnc = (st["cb"][i - 29] - st["cb"][i - 209]) / 180.0
        brk, reb = self._gov_btc_feat(gpos)
        pct = float("nan")
        if i >= 240:
            v = st["r240"][i]
            if v == v:
                nref = 0
                nbelow = 0
                for k in range(1, 720):
                    p = i - 60 * k
                    if p < 0:
                        break
                    rv = st["r240"][p]
                    if rv == rv:
                        nref += 1
                        if rv < v:
                            nbelow += 1
                if nref >= 100:
                    pct = 100.0 * nbelow / nref
        on = (brk == 1.0 and reb == reb and reb <= 0.30
              and pct == pct and pct <= 35)
        return (on, eff, bnc)

    def _gov_grid_point(self, pair, g):
        st = self._gov_pair(pair)
        on, eff, bnc = self._gov_features(pair, g)
        st["now"] = g
        te, tb = GOV_THR_G1[pair]
        grind = bool(on and eff == eff and bnc == bnc
                     and eff >= te and bnc <= tb)
        if grind:
            st["gpts"].append([g, 0])
        if os.environ.get("EC_GOV_DEBUG"):
            self.journal({"type": "GOV_GRID", "pair": pair, "g": g,
                          "on": bool(on),
                          "eff": None if eff != eff else eff,
                          "bnc": None if bnc != bnc else bnc,
                          "grind": bool(grind)})
        for a, b, is_last in self._gov_sub_runs(st):
            if b - a >= 25 and a not in st["seg_conf"]:
                st["seg_conf"].append(a)
                self.journal({"type": "GOV_SEG", "event": "confirmed",
                              "pair": pair, "seg_start_min": a,
                              "confirm_min": g, "eff": eff, "bnc": bnc,
                              "mode": "online"})

    def _gov_advance(self, upto_min):
        for pair in ("BTCUSDT", "ETHUSDT"):
            st = self._gov_pair(pair)
            if st["t0"] is None:
                h = self.hist.get(pair)
                if h is None:
                    continue
                st["t0"] = h["t0"]
                st["next"] = h["t0"]
                st["grid_next"] = h["t0"]
            while st["next"] <= upto_min:
                self._gov_append_min(pair, st["next"])
        for pair in ("BTCUSDT", "ETHUSDT"):
            st = self._gov_pair(pair)
            if st["t0"] is None:
                continue
            g = st["grid_next"]
            while g <= upto_min:
                if g >= self._GOV_T0MIN and (g - self._GOV_T0MIN) % 5 == 0:
                    self._gov_grid_point(pair, g)
                    self._govu_grid_point(pair, g)
                g += 1
            st["grid_next"] = g

    # ---------- D settlement (spot-second caliber) ----------
    def _v5_settle_d(self, cs):
        ser = self.tf_series.get(cs.coin)
        if not ser:
            return
        last = ser["last"]
        start = ser["start"]
        done = []
        settled_live = []
        for order in self.pending:
            if order["coin"] != cs.coin or "d_esec" not in order:
                continue
            esec = order["d_esec"]
            i0 = esec - TF_START - start
            i1 = i0 + 1800
            if i0 < 0 or i1 >= len(last):
                continue
            a, b = float(last[i0]), float(last[i1])
            if not (a == a and b == b) or a <= 0:
                continue
            mv = b / a - 1.0
            ostake = stake_for_order(order)
            win_pnl = round(0.85 * ostake, 2)
            if mv < 0:
                result, pnl = "win", win_pnl
            elif mv == 0:
                result, pnl = "tie", 0.0
            else:
                result, pnl = "lose", -ostake
            if order["mode"] == "live" and self.arbiter_mode != "off":
                result, pnl = self._arbiter_settle_decide(
                    order, result, pnl)
            rec = {"type": "SETTLE", "signal_id": order["key"],
                   "play": order["play"], "coin": order["coin"],
                   "mode": order["mode"], "H": 30,
                   "payout_ratio": "0.85",
                   "trig_utc": datetime.fromtimestamp(
                       order["trig_idx"] * MIN_MS / 1000,
                       timezone.utc).isoformat(),
                   "settle_utc": datetime.fromtimestamp(
                       esec + 1800, timezone.utc).isoformat(),
                   "dir": "dn", "side": order["side"], "strike": a,
                   "strike_src": "spot_sec_gov", "settle": b,
                   "result": result, "pnl_u": pnl,
                   "signed_ret_pct": round(-mv * 100, 5)}
            self.journal(rec)
            self.settled_keys.add(order["key"])
            self.counters["settles"] += 1
            if order["mode"] == "live":
                self.day["realized_live"] += pnl
                # Balance-caliber recon (v5.1 live port): a D order
                # is a real wallet flow - book its settle credit
                # exactly like the minute-close settlement path, or
                # recon would read every D win as an unexplained
                # surplus and start flipping innocent bets.
                self.recon["pending"].append(
                    {"key": order["key"], "pnl": pnl, "ts": time.time()})
                self.recon["pending_predicted"] += pnl
                self.recon["flows"].append(
                    {"key": order["key"], "kind": "settle",
                     "amount": pnl + ostake, "ts": time.time(),
                     "result": result,
                     "signed_ret_pct": rec["signed_ret_pct"]})
            else:
                self.day["realized_dry"] += pnl
            self._v5_tally("settle", order, pnl)
            done.append(order["key"])
            if order["mode"] == "live":
                settled_live.append((result, pnl))
            log(f"{order['coin']} v5_D30: SETTLE[{order['mode']}] "
                f"{result} pnl={pnl:+.1f}U strike={a:.4f} settle={b:.4f}")
        if done:
            ds = set(done)
            self.pending = [p for p in self.pending
                            if p["key"] not in ds]
        if settled_live:
            self._last_live_order_event_ts = time.time()
            for _res, _pnl in settled_live:
                self.check_daily_loss_halt()
                if getattr(self, "dyn", None) is not None:
                    _eq_now = self._live_equity_u()
                    self.dyn.on_live_settle(
                        _res, _pnl, equity_u=_eq_now,
                        journal_fn=self.journal, log_fn=log)
                    if _eq_now is not None:
                        self.dyn.update_equity_ladder(
                            _eq_now, journal_fn=self.journal, log_fn=log)


    # ================= v5.1: up-side mirror governor (U) =================
    # STACK-ALL (V5_STREAK_FIX): U4 = BTC close breaks the prior-24h
    # HIGH + pullback fraction of the 3h rise <= 0.30 + own-coin
    # ret240 percentile >= 65 (the S4 anchor mirrored). Squeeze
    # typing inside U4: slow G1 = eff_ratio_3h high + pullback_
    # share_3h low; fast F1 = eff_ratio_1h high + pullback_share_1h
    # low (60m forms, streak_fix4). Weapon: flip a core short
    # candidate inside a squeeze subsegment to a 30m trend-follow
    # long (play v5_U30, esec = src ms + 60s, spot-1s caliber like
    # the D arm); the flip implies every short of that coin in that
    # minute is stopped (research side_choice_U semantics, mirrored
    # from _v5_govern). Sources are mother candidates only - a D30
    # order is never a U source (research build_U draws on CANDS),
    # though a D30 candidate IS dropped when a U flip fires on its
    # (coin, minute), exactly like research.
    def _govu_state(self):
        g = getattr(self, "_govu", None)
        if g is None:
            g = self._govu = {"mode": None, "subsegs": None,
                              "subsegs_fast": None}
            p = os.path.join(DATA_DIR, "gov_usubsegs.json")
            if os.path.exists(p):
                with open(p) as f:
                    raw = json.load(f)
                g["subsegs"] = {k: [(int(a), int(b)) for a, b in v]
                                for k, v in raw.items()}
                g["mode"] = "injected"
                pf = os.path.join(DATA_DIR, "gov_usubsegs_fast.json")
                if os.path.exists(pf):
                    with open(pf) as f:
                        rawf = json.load(f)
                    g["subsegs_fast"] = {
                        k: [(int(a), int(b)) for a, b in v]
                        for k, v in rawf.items()}
            else:
                g["mode"] = "online"
            log(f"v5.1 U-governor mode: {g['mode']}")
        return g

    def _govu_sub_runs(self, st, key):
        # squeeze-point runs (merge gap <= 35) over the recorded
        # points of one U layer - mirror of _gov_sub_runs.
        runs = []
        for gpt in st[key]:
            g = gpt[0]
            if runs and g - runs[-1][1] <= 35:
                runs[-1][1] = g
            else:
                runs.append([g, g])
        return [(a, b, k == len(runs) - 1)
                for k, (a, b) in enumerate(runs)]

    def _govu_seg_of(self, pair, ms, layer):
        gu = self._govu_state()
        if gu["mode"] == "injected":
            segs = gu["subsegs"] if layer == "slow" \
                else gu["subsegs_fast"]
            for a, b in (segs or {}).get(pair, ()):
                if a <= ms <= b:
                    return (a, b)
            return None
        st = (self._gov_state()["pairs"] or {}).get(pair)
        if st is None:
            return None
        gi = int(ms) // 60000
        key = "gpts_u" if layer == "slow" else "gpts_uf"
        for a, b, is_last in self._govu_sub_runs(st, key):
            if b - a < 25:
                continue
            if a <= gi <= b + 5:
                return (a * 60000, (b + 5) * 60000)
        return None

    def _govu_btc_feat(self, gpos):
        """(break_up, pullback_frac) of BTC at grid minute gpos -
        mirror of _gov_btc_feat with the research U formulas
        (streak_fix btc_up_feats): peak of the trailing 180 closes,
        trough before the peak, pull = peak/close - 1 over
        rise = peak/trough - 1."""
        g = self._gov_state()
        bf = g.get("btc_feat_u")
        if bf is not None and bf[0] == gpos:
            return bf[1], bf[2]
        bst = self._gov_pair("BTCUSDT")
        bcl = bst["cl"]
        bi = gpos - bst["t0"]
        brk = 0.0
        pull = float("nan")
        if 0 <= bi < len(bcl):
            bc = bcl[bi]
            if bc == bc and bi >= 1440:
                win = [x for x in bcl[bi - 1440:bi] if x == x]
                if len(win) >= 1152 and bc > max(win):
                    brk = 1.0
            if bi >= 179:
                seg = bcl[bi - 179:bi + 1]
                vals = [(k, x) for k, x in enumerate(seg) if x == x]
                if vals:
                    jk, jv = max(vals, key=lambda kv: kv[1])
                    trough = min(x for k, x in vals if k <= jk)
                    if trough and bc:
                        rise = jv / trough - 1.0
                        if rise > 0.001:
                            pull = (jv / bc - 1.0) / rise
        g["btc_feat_u"] = (gpos, brk, pull)
        return brk, pull

    def _govu_features(self, pair, gpos):
        """(u4_on, eff_ratio_3h, pullback_share_3h, eff_ratio_1h,
        pullback_share_1h) at grid minute gpos. The 3h features are
        the same arrays _gov_features reads; pullback_share is the
        exact mirror of bounce_share on the cpb flag cumsum;
        eff_ratio_1h is the price-difference form of streak_fix4
        eff_win(px, 60) on the csd cumsum."""
        st = self._gov_pair(pair)
        cl = st["cl"]
        i = gpos - st["t0"]
        nan = float("nan")
        if i < 0 or i >= len(cl):
            return (False, nan, nan, nan, nan)
        eff = nan
        if i >= 179:
            den = st["csa"][i + 1] - st["csa"][i - 179]
            if den > 0:
                eff = abs(st["csr"][i + 1] - st["csr"][i - 179]) / den
        psh = nan
        if i >= 210 and i - 29 < len(st["cpb"]):
            psh = (st["cpb"][i - 29] - st["cpb"][i - 209]) / 180.0
        eff1 = nan
        if i >= 60:
            a, b = cl[i], cl[i - 60]
            if a == a and b == b:
                path = st["csd"][i + 1] - st["csd"][i - 59]
                if path > 0:
                    eff1 = abs(a - b) / path
        psh1 = nan
        if i >= 90 and i - 29 < len(st["cpb"]):
            psh1 = (st["cpb"][i - 29] - st["cpb"][i - 89]) / 60.0
        brk, pull = self._govu_btc_feat(gpos)
        pct = nan
        if i >= 240:
            v = st["r240"][i]
            if v == v:
                nref = 0
                nbelow = 0
                for k in range(1, 720):
                    p = i - 60 * k
                    if p < 0:
                        break
                    rv = st["r240"][p]
                    if rv == rv:
                        nref += 1
                        if rv < v:
                            nbelow += 1
                if nref >= 100:
                    pct = 100.0 * nbelow / nref
        on = (brk == 1.0 and pull == pull and pull <= 0.30
              and pct == pct and pct >= 65)
        return (on, eff, psh, eff1, psh1)

    def _govu_grid_point(self, pair, g):
        st = self._gov_pair(pair)
        on, eff, psh, eff1, psh1 = self._govu_features(pair, g)
        te, tb = GOV_THR_U_G1[pair]
        if bool(on and eff == eff and psh == psh
                and eff >= te and psh <= tb):
            st["gpts_u"].append([g, 0])
        te1, tb1 = GOV_THR_UF_F1[pair]
        if bool(on and eff1 == eff1 and psh1 == psh1
                and eff1 >= te1 and psh1 <= tb1):
            st["gpts_uf"].append([g, 0])
        if os.environ.get("EC_GOVU_DEBUG"):
            self.journal({"type": "GOV_U_GRID", "pair": pair, "g": g,
                          "on": bool(on),
                          "eff": None if eff != eff else eff,
                          "psh": None if psh != psh else psh,
                          "eff1": None if eff1 != eff1 else eff1,
                          "psh1": None if psh1 != psh1 else psh1})
        for key, ckey, layer in (("gpts_u", "seg_conf_u", "slow"),
                                 ("gpts_uf", "seg_conf_uf", "fast")):
            for a, b, is_last in self._govu_sub_runs(st, key):
                if b - a >= 25 and a not in st[ckey]:
                    st[ckey].append(a)
                    self.journal({"type": "GOV_U_SEG",
                                  "event": "confirmed", "pair": pair,
                                  "layer": layer, "seg_start_min": a,
                                  "confirm_min": g, "mode": "online"})

    def _v51_govern_u(self, expanded, m):
        if not expanded:
            return expanded
        gu = self._govu_state()
        by_coin = {}
        for c in expanded:
            by_coin.setdefault(c["coin"], []).append(c)
        drop = set()
        adds = []
        for coin, cs_ in by_coin.items():
            groups = {}
            for c in cs_:
                if c["dir"] != -1 or c["play"] == "v5_D30" \
                        or c["play"] in GUEST_PLAYS:
                    continue
                ms = self._gov_cand_ms(c)
                layers = []
                seg_s = self._govu_seg_of(coin, ms, "slow")
                if seg_s is not None:
                    layers.append(("slow", seg_s))
                # v5.3 coin split: the research U30 stream set
                # carries the fast layer on BTC only; on ETH U30F
                # was eliminated (slow layer only).
                seg_f = None if coin == "ETHUSDT" else \
                    self._govu_seg_of(coin, ms, "fast")
                if seg_f is not None:
                    layers.append(("fast", seg_f))
                if layers:
                    groups.setdefault(ms, []).append((c, layers))
            if not groups:
                continue
            created = False
            emit_flips = _load_fast_cfg()[1]
            for ms, lst in groups.items():
                src, layers = min(lst, key=lambda cs2: (
                    CELL_BY_PLAY[cs2[0]["play"]]["priority"],
                    CELL_BY_PLAY[cs2[0]["play"]]["sub_index"],
                    CELL_BY_PLAY[cs2[0]["play"]]["cell_id"]))
                created = True
                if not emit_flips:
                    continue
                esec = ms // 1000 + 60
                entry = self._gov_last_at(coin, esec)
                scell = CELL_BY_PLAY[src["play"]]
                if entry is None:
                    self.journal({"type": "GOV_U_NOPRICE", "coin": coin,
                                  "trig_idx": m, "esec": esec,
                                  "src_play": src["play"]})
                    continue
                uc = {"play": "v5_U30", "coin": coin, "trig_idx": m,
                      "entry": entry, "dir": 1, "side": "up",
                      "samebar": None, "ax_state": None,
                      "entry_sec": esec,
                      "gov_prio": scell["priority"],
                      "gov_sub": scell["sub_index"] + 0.5,
                      "gov_evpb": 0.0, "gov_eff": 0.0}
                adds.append(uc)
                self.journal({"type": "GOV_U_CAND", "coin": coin,
                              "trig_idx": m,
                              "trig_utc": datetime.fromtimestamp(
                                  m * MIN_MS / 1000,
                                  timezone.utc).isoformat(),
                              "esec": esec, "src_play": src["play"],
                              "src_cell": scell["cell_id"], "src_ms": ms,
                              "prio": uc["gov_prio"], "sub": uc["gov_sub"],
                              "layers": [x[0] for x in layers],
                              "segs": {x[0]: [x[1][0], x[1][1]]
                                       for x in layers},
                              "mode": gu["mode"]})
            if created:
                for c in cs_:
                    if c["dir"] == -1 and c["play"] != "v5_U30":
                        drop.add(id(c))
                        self.counters["gov_u_blocks"] = \
                            self.counters.get("gov_u_blocks", 0) + 1
                        self._v5_tally("ublock", c, None)
                        self.journal({"type": "GOV_SHORT_STOP",
                                      "play": c["play"], "coin": coin,
                                      "trig_idx": m,
                                      "trig_utc": datetime.fromtimestamp(
                                          m * MIN_MS / 1000,
                                          timezone.utc).isoformat(),
                                      "reason": "v51_govu_flip_side_choice"})
        if drop:
            expanded = [c for c in expanded if id(c) not in drop]
        return expanded + adds

    # ---------- U settlement (spot-second caliber, long mirror) ----------
    def _v51_settle_u(self, cs):
        ser = self.tf_series.get(cs.coin)
        if not ser:
            return
        last = ser["last"]
        start = ser["start"]
        done = []
        settled_live = []
        for order in self.pending:
            if order["coin"] != cs.coin or "u_esec" not in order:
                continue
            esec = order["u_esec"]
            i0 = esec - TF_START - start
            i1 = i0 + 1800
            if i0 < 0 or i1 >= len(last):
                continue
            a, b = float(last[i0]), float(last[i1])
            if not (a == a and b == b) or a <= 0:
                continue
            mv = b / a - 1.0
            ostake = stake_for_order(order)
            win_pnl = round(0.85 * ostake, 2)
            if mv > 0:
                result, pnl = "win", win_pnl
            elif mv == 0:
                result, pnl = "tie", 0.0
            else:
                result, pnl = "lose", -ostake
            if order["mode"] == "live" and self.arbiter_mode != "off":
                result, pnl = self._arbiter_settle_decide(
                    order, result, pnl)
            rec = {"type": "SETTLE", "signal_id": order["key"],
                   "play": order["play"], "coin": order["coin"],
                   "mode": order["mode"], "H": 30,
                   "payout_ratio": "0.85",
                   "trig_utc": datetime.fromtimestamp(
                       order["trig_idx"] * MIN_MS / 1000,
                       timezone.utc).isoformat(),
                   "settle_utc": datetime.fromtimestamp(
                       esec + 1800, timezone.utc).isoformat(),
                   "dir": "up", "side": order["side"], "strike": a,
                   "strike_src": "spot_sec_gov", "settle": b,
                   "result": result, "pnl_u": pnl,
                   "signed_ret_pct": round(mv * 100, 5)}
            self.journal(rec)
            self.settled_keys.add(order["key"])
            self.counters["settles"] += 1
            if order["mode"] == "live":
                self.day["realized_live"] += pnl
                self.recon["pending"].append(
                    {"key": order["key"], "pnl": pnl, "ts": time.time()})
                self.recon["pending_predicted"] += pnl
                self.recon["flows"].append(
                    {"key": order["key"], "kind": "settle",
                     "amount": pnl + ostake, "ts": time.time(),
                     "result": result,
                     "signed_ret_pct": rec["signed_ret_pct"]})
            else:
                self.day["realized_dry"] += pnl
            self._v5_tally("settle", order, pnl)
            done.append(order["key"])
            if order["mode"] == "live":
                settled_live.append((result, pnl))
            log(f"{order['coin']} v5_U30: SETTLE[{order['mode']}] "
                f"{result} pnl={pnl:+.1f}U strike={a:.4f} settle={b:.4f}")
        if done:
            ds = set(done)
            self.pending = [p for p in self.pending
                            if p["key"] not in ds]
        if settled_live:
            self._last_live_order_event_ts = time.time()
            for _res, _pnl in settled_live:
                self.check_daily_loss_halt()
                if getattr(self, "dyn", None) is not None:
                    _eq_now = self._live_equity_u()
                    self.dyn.on_live_settle(
                        _res, _pnl, equity_u=_eq_now,
                        journal_fn=self.journal, log_fn=log)
                    if _eq_now is not None:
                        self.dyn.update_equity_ladder(
                            _eq_now, journal_fn=self.journal, log_fn=log)

    # ---------- per-Beijing-day tallies / three-way counters file ----------
    def _v5_tally(self, kind, obj, pnl):
        g = self._gov_state()
        trig = obj["trig_idx"]
        day = datetime.fromtimestamp(
            trig * MIN_MS / 1000 + 8 * 3600,
            timezone.utc).strftime("%Y-%m-%d")
        d = g["day"].setdefault(day, {"would_orders": 0, "settles": 0,
                                      "wins": 0, "losses": 0, "ties": 0,
                                      "net_u": 0.0, "d_orders": 0,
                                      "u_orders": 0, "gov_long_stops": 0,
                                      "gov_short_stops": 0})
        if kind == "order":
            d["would_orders"] += 1
            if obj["play"] == "v5_D30":
                d["d_orders"] += 1
            if obj["play"] == "v5_U30":
                d["u_orders"] += 1
        elif kind == "ublock":
            d["gov_short_stops"] += 1
        elif kind == "settle":
            d["settles"] += 1
            d["net_u"] = round(d["net_u"] + float(pnl), 2)
            if pnl > 0:
                d["wins"] += 1
            elif pnl < 0:
                d["losses"] += 1
            else:
                d["ties"] += 1
        else:
            d["gov_long_stops"] += 1
        out = {"updated_utc": datetime.now(timezone.utc).isoformat(),
               "stake_u": STAKE_U, "gov_mode": g["mode"],
               "gov_u_mode": self._govu_state()["mode"],
               "counters": self.counters, "days": g["day"]}
        tmp = os.path.join(RUNTIME_DIR, "daily_counters_v52.json.tmp")
        with open(tmp, "w") as f:
            json.dump(out, f)
        os.replace(tmp, os.path.join(RUNTIME_DIR, "daily_counters_v52.json"))


    # ================= v5.2: GX 15m body-fade (BTC) =================
    # Verbatim port of the EXP_G / v52_gen_ag2 G-family generator for
    # GX_BTC_15m_BF_H60: a complete 15m bar whose |body| is extreme
    # both as a share of its own range and in bps of its open (each
    # >= the trailing-30d q90 of its own series; 30d = 2880 15m bars,
    # window strictly past bars, min 1440 samples, pandas-linear
    # quantiles), with the 3h slope at the bar's last minute above
    # its trailing-30d q66, is faded at that bar's close (H=60). The
    # 15m open is the close of the minute before the bucket (the
    # research open proxy). Only complete buckets (15 contiguous
    # minutes) enter the series; the series starts 2026-05-01 (the
    # research data start). State is maintained incrementally inside
    # _ingest, so startup replay and live feed build it identically.
    GX_W = 2880             # 30d of 15m bars
    GX_MP = 1440            # min window samples before thresholds exist
    GX_MAY1 = 29626560      # 2026-05-01 00:00 UTC, absolute minute

    @staticmethod
    def _gx_q(srt, q):
        m = len(srt)
        pos = q * (m - 1)
        lo = int(math.floor(pos))
        hi = int(math.ceil(pos))
        if hi == lo:
            return srt[lo]
        return srt[lo] + (srt[hi] - srt[lo]) * (pos - lo)

    def _gx_state(self):
        st = getattr(self, "_gx", None)
        if st is None:
            st = self._gx = {
                "bucket": None, "cnt": 0, "first": None,
                "hi": None, "lo": None, "open_ref": None,
                "last_close": None, "closes": deque(),
                "win": {"bf": deque(), "bb": deque(), "sl": deque()},
                "srt": {"bf": [], "bb": [], "sl": []}}
        return st

    def eval_gx15(self, cs, idx, ohlc):
        st = self._gx_state()
        _o, h, l, c = ohlc
        dq = st["closes"]
        dq.append((idx, c))
        while dq and dq[0][0] < idx - 240:
            dq.popleft()
        bucket = idx - (idx % 15)
        if bucket != st["bucket"]:
            # A new bucket starts; an unfinished previous bucket is
            # incomplete by construction and is discarded (it never
            # enters the series), exactly as in the generator.
            st["bucket"] = bucket
            st["cnt"] = 1
            st["first"] = idx
            st["hi"] = h
            st["lo"] = l
            st["open_ref"] = st["last_close"]
        else:
            st["cnt"] += 1
            if h > st["hi"]:
                st["hi"] = h
            if l < st["lo"]:
                st["lo"] = l
        st["last_close"] = c
        if (idx + 1) % 15 != 0:
            return
        # This bar closes the bucket: finalize it.
        complete = (st["cnt"] == 15 and st["first"] == bucket)
        open_ref, hh, ll = st["open_ref"], st["hi"], st["lo"]
        st["bucket"] = None
        st["cnt"] = 0
        st["first"] = None
        if bucket < self.GX_MAY1 or not complete or open_ref is None:
            return
        nan = float("nan")
        body = c - open_ref
        rng = hh - ll
        bf = abs(body) / rng if rng > 0 else nan
        bb = abs(body) / open_ref * 1e4 if open_ref > 0 else nan
        c180 = None
        for j, v in reversed(dq):
            if j == idx - 180:
                c180 = v
                break
            if j < idx - 180:
                break
        sl = (c / c180 - 1.0) * 1e4 if c180 else nan
        sbf, sbb, ssl = st["srt"]["bf"], st["srt"]["bb"], st["srt"]["sl"]
        # engine_start stale gate (gx15gate fix 2026-11-09): parity
        # with every other producer - state above/below always runs,
        # only the emit is suppressed for pre-start triggers.
        if (len(sbf) >= self.GX_MP and len(sbb) >= self.GX_MP
                and len(ssl) >= self.GX_MP and bf == bf and bb == bb
                and sl == sl and body != 0
                and idx * MIN_MS >= self.engine_start_ms
                and bf >= self._gx_q(sbf, 0.90)
                and bb >= self._gx_q(sbb, 0.90)
                and sl > self._gx_q(ssl, 2.0 / 3.0)):
            d = -1 if body > 0 else 1
            self.emit_candidate("btc_gx15_fade60", "BTCUSDT", idx, c,
                                d, "up" if body > 0 else "dn")
        for key, v in (("bf", bf), ("bb", bb), ("sl", sl)):
            fifo = st["win"][key]
            srt = st["srt"][key]
            fifo.append(v)
            if v == v:
                bisect.insort(srt, v)
            if len(fifo) > self.GX_W:
                old = fifo.popleft()
                if old == old:
                    k = bisect.bisect_left(srt, old)
                    if k < len(srt) and srt[k] == old:
                        srt.pop(k)


    # ================= v5.2 r2: DVOL feed + panic veto =================
    # Round-2 conditioning (V52_ROUND2 §5.4): the single accepted
    # slice deletion - TF_ETHETH_W30_q99_10m_combo (play v4_57)
    # candidates do not fire when the signal minute's DVOL zone is
    # panic (own-coin Deribit DVOL, trailing-720h: lpct >= 0.90 or
    # cpct >= 0.90), exactly the v52_r2_select zfilter semantics
    # (unmarked minutes keep the candidate). The marking is a
    # verbatim port of v52_r2_select.dvol_mark (EXP2_J arm-2): the
    # DVOL hour bar last completed at the signal minute close;
    # lpct = share of the 720 hourly closes strictly before that
    # bar that are <= its close; cpct = same for the 24h-change
    # series; marks exist only from series index 745. The feed is
    # the SAME Deribit public series the research data came from
    # (get_volatility_index_data, resolution=3600; a 168h overlap
    # fetched live from hk-02 was value-identical to the research
    # npz, verified 2026-11-07) - no proxy series is substituted.
    # Live mode only: run() loads dvol_cache.json and refreshes it
    # from Deribit inside the poll loop; replay harnesses inject
    # self.dvol_series directly and never touch the network.
    DVOL_MIN_I = 745
    DVOL_WIN = 720

    def dvol_mark(self, coin, cs_sec):
        ser = self.dvol_series.get(coin)
        if not ser:
            return None
        ck = (coin, cs_sec)
        if ck in self._dvol_marks:
            return self._dvol_marks[ck]
        ts, cv = ser["ts"], ser["c"]
        hstart = (cs_sec // 3600) * 3600 * 1000 - 3600000
        i = bisect.bisect_left(ts, hstart)
        v = None
        if i < len(ts) and ts[i] == hstart and i >= self.DVOL_MIN_I:
            cur = cv[i]
            w0 = i - self.DVOL_WIN
            lp = sum(1 for x in cv[w0:i] if x <= cur) / self.DVOL_WIN
            chg = cur - cv[i - 24]
            cp = sum(1 for j in range(w0, i)
                     if cv[j] - cv[j - 24] <= chg) / self.DVOL_WIN
            v = (lp, cp)
        self._dvol_marks[ck] = v
        return v

    def _dvol_cache_path(self):
        return os.path.join(DATA_DIR, "dvol_cache.json")

    def dvol_load_cache(self):
        try:
            with open(self._dvol_cache_path()) as f:
                raw = json.load(f)
            for coin, rows in raw.items():
                rows = sorted((int(t), float(c)) for t, c in rows)
                self.dvol_series[coin] = {
                    "ts": [t for t, _c in rows],
                    "c": [c for _t, c in rows]}
            log("DVOL cache loaded: " + ", ".join(
                f"{c} {len(s['ts'])}h" for c, s in
                sorted(self.dvol_series.items())))
        except FileNotFoundError:
            log("DVOL cache absent (first start)")
        except Exception as e:  # noqa: BLE001 - feed never kills engine
            log(f"DVOL cache load error: {type(e).__name__}: {e}")

    def dvol_refresh(self):
        """Fetch trailing-45d DVOL hourly bars (closed bars only)
        from Deribit for both coins and persist the cache.
        Fail-soft: raises on error; the caller keeps the previous
        series, so the veto simply stays fail-open (the research
        'unmarked' semantics) until a refresh lands."""
        now_ms = int(time.time() * 1000)
        start_ms = now_ms - 45 * 86400 * 1000
        out = {}
        for coin in COINS:
            rows = {}
            t = start_ms
            while t < now_ms:
                e = min(t + 15 * 86400 * 1000, now_ms)
                for ts_ms, close in fetch_dvol_hist(coin[:3], t, e):
                    if ts_ms + 3600000 <= now_ms:
                        rows[ts_ms] = close
                t = e
            if len(rows) < self.DVOL_MIN_I:
                raise ValueError(
                    f"DVOL {coin}: only {len(rows)} closed bars")
            srt = sorted(rows.items())
            out[coin] = {"ts": [a for a, _b in srt],
                         "c": [b for _a, b in srt]}
        self.dvol_series = out
        self._dvol_marks = {}
        tmp = self._dvol_cache_path() + ".tmp"
        with open(tmp, "w") as f:
            json.dump({c: [[t, v] for t, v in zip(s["ts"], s["c"])]
                       for c, s in out.items()}, f)
        os.replace(tmp, self._dvol_cache_path())
        log("DVOL refreshed: " + ", ".join(
            f"{c} {len(s['ts'])}h last={s['c'][-1]}"
            for c, s in sorted(out.items())))


    # ================= v5.2 r3: AX taker-flow fade (ETH) =================
    # Verbatim port of the EXP_A generator (exp_a_flow.run_coin) for
    # AX_ETH_W30q95_S10 - see build_v52r3.py for the full spec. The
    # state machine steps EVERY minute by absolute index (catch-up
    # over minutes with no ETH bar), maintaining the two binned
    # trailing-43200 count windows exactly with the generator's
    # ranks_hist discipline (rank at t vs window [t-43200, t-1],
    # then drop bin[t-43200] and add bin[t]). State is rebuilt from
    # the bars/perp series on every boot via replay, like GX.
    AX_WIN = 43200            # trailing-30d rank window (minutes)
    AX_MINCNT = 20000         # ranks_hist mincnt
    AX_SH_BINS = 2000         # share rank bins over [0, 1]
    AX_SL_BINS = 1600         # slope rank bins over [-0.08, 0.08]
    AX_CD = 10                # census cooldown = H (minutes)

    def _axf_state(self):
        st = getattr(self, "_ax", None)
        if st is None:
            st = self._ax = {
                "last": None,          # last processed minute idx
                "bins": {},            # idx -> (share_bin, slope_bin)
                "sh_fw": [0] * (self.AX_SH_BINS + 2),
                "sl_fw": [0] * (self.AX_SL_BINS + 2),
                "sh_tot": 0, "sl_tot": 0,
                "last_acc": None}      # cooldown: last accepted trigger
        return st

    @staticmethod
    def _fw_add(fw, nbins, i, delta):
        i += 1
        while i <= nbins:
            fw[i] += delta
            i += i & -i

    @staticmethod
    def _fw_prefix(fw, i):
        if i < 0:
            return 0
        s = 0
        i += 1
        while i > 0:
            s += fw[i]
            i -= i & -i
        return s

    def _ax_rank(self, fw, tot, b):
        below = self._fw_prefix(fw, b - 1)
        own = self._fw_prefix(fw, b) - below
        return (below + 0.5 * own) / tot

    def _ax_minute(self, cs, j):
        st = self._axf_state()
        # sh30: trailing-30m perp taker-buy quote share over minutes
        # [j-29, j]; finite only if all 30 minutes are valid
        # (qv present and > 0, tbq present) and the qv sum is > 0.
        sq = 0.0
        stq = 0.0
        ok = True
        for k in range(j - 29, j + 1):
            q = cs.qv.get(k)
            t = cs.tbq.get(k)
            if q is None or t is None or not (q > 0):
                ok = False
                break
            sq += q
            stq += t
        sh_bin = -1
        if ok and sq > 0:
            v = stq / sq
            b = int((min(max(v, 0.0), 1.0) - 0.0) / (1.0 - 0.0)
                    * self.AX_SH_BINS)
            sh_bin = self.AX_SH_BINS - 1 if b > self.AX_SH_BINS - 1 else b
        # 3h log-slope of the index close (generator: idx 1m close).
        sl_bin = -1
        c1 = self.close_at(cs, j)
        c0 = self.close_at(cs, j - 180)
        if c1 is not None and c0:
            v = math.log(c1 / c0)
            b = int((min(max(v, -0.08), 0.08) - (-0.08))
                    / (0.08 - (-0.08)) * self.AX_SL_BINS)
            sl_bin = self.AX_SL_BINS - 1 if b > self.AX_SL_BINS - 1 else b
        st["bins"][j] = (sh_bin, sl_bin)
        # Ranks + trigger (generator computes ranks only from
        # EVAL0 = engine_start_ms; windows/cooldown engage there).
        if j * MIN_MS >= self.engine_start_ms:
            rk = None
            if sh_bin >= 0 and st["sh_tot"] >= self.AX_MINCNT:
                rk = self._ax_rank(st["sh_fw"], st["sh_tot"], sh_bin)
            if rk is not None and rk >= 0.95:
                if st["last_acc"] is None or j - st["last_acc"] >= self.AX_CD:
                    st["last_acc"] = j
                    up = False
                    if sl_bin >= 0 and st["sl_tot"] >= self.AX_MINCNT:
                        up = self._ax_rank(st["sl_fw"], st["sl_tot"],
                                           sl_bin) > 2.0 / 3.0
                    if up and c1 is not None:
                        self.counters["signals"] += 1
                        self.emit_candidate("eth_ax30_fade10",
                                            "ETHUSDT", j, c1, -1, "up")
        # Slide both windows: drop minute j-WIN, add minute j (the
        # generator's post-rank update in ranks_hist).
        old = st["bins"].pop(j - self.AX_WIN, None)
        if old is not None:
            if old[0] >= 0:
                self._fw_add(st["sh_fw"], self.AX_SH_BINS, old[0], -1)
                st["sh_tot"] -= 1
            if old[1] >= 0:
                self._fw_add(st["sl_fw"], self.AX_SL_BINS, old[1], -1)
                st["sl_tot"] -= 1
        if sh_bin >= 0:
            self._fw_add(st["sh_fw"], self.AX_SH_BINS, sh_bin, 1)
            st["sh_tot"] += 1
        if sl_bin >= 0:
            self._fw_add(st["sl_fw"], self.AX_SL_BINS, sl_bin, 1)
            st["sl_tot"] += 1

    def eval_ax(self, cs, idx):
        st = self._axf_state()
        if st["last"] is None:
            st["last"] = idx - 1
        for j in range(st["last"] + 1, idx + 1):
            self._ax_minute(cs, j)
        st["last"] = idx

    # ================= ENGINE_PORT_20261109: w3 guest producers ======
    # eval_divstoch: verbatim port of the ta2 census DIV_STOCH
    # detector (ta2_features.py, definitions frozen 2026-11-07).
    #   * 15m bars are aggregated from calendar 1m index bars; a 15m
    #     bar is valid iff >=12 of its 15 minutes carry a close AND
    #     the segment's last-minute close is present. Signal minute =
    #     the 15m bar's last minute (absolute idx % 15 == 14; the
    #     research grid origin 2026-03-01Z is 15-aligned).
    #   * K15 = Stochastic %K(14) over the 15m bars (rolling
    #     high/low, >=7 of 14 finite else undefined), smoothed by a
    #     3-bar mean of the finite values (>=2 finite else undefined).
    #   * A price extreme at 15m bar t: C15 strictly beyond the
    #     prior 39 bars' finite range (>=35 finite required), bar
    #     valid.
    #   * Divergence: K15 at the new extreme weaker than at the
    #     previous same-type extreme (lower for highs, higher for
    #     lows). The cell is the FADE arm (bet against the extreme).
    # eval_wknd: verbatim port of combo T1 x G4 x G6exp
    # (COMBO_CENSUS flagship; ta2 BB_TOUCH + combo_run g6 +
    # combo_main WKND mask):
    #   * Bollinger(20, 2) on 1m closes: rolling mean and
    #     E[x^2]-mean^2 variance over the last 20 calendar minutes,
    #     both requiring >=15 finite closes.
    #   * Touch = first close beyond the band (the previous close is
    #     compared against the CURRENT bar's band), 60-bar per-side
    #     cooldown; fade arm.
    #   * G4: the bar-open minute's Beijing calendar day is Sat/Sun.
    #   * G6exp: BW[i] / BW[i-5] >= 1.03, BW = (UP-DN)/mid.
    # NOTE on the WKND caliber: the frozen stream that entered the
    # challenger pool is CLOSED-bar (every guest row has
    # esec = bar close and was close-priced at L=6); the
    # intra-bar-priced weekend cell in asm batch A is the sibling
    # WKND_BB25_BTC_H30, which is NOT in this composition. See
    # ENGINE_PORT_20261109.md.
    # Both state machines step every calendar minute by absolute
    # index (the eval_ax port pattern): minutes with no bar enter
    # as NaN, exactly as in the research arrays, and state is
    # rebuilt from the bars replay on every boot.
    def _w3_state(self):
        st = getattr(self, "_w3", None)
        if st is None:
            st = self._w3 = {
                "last": None,
                "wk_closes": deque(maxlen=26),
                "wk_bw": deque(maxlen=6),
                "wk_last_touch": {1: None, -1: None},
                "dv_seg": None, "dv_cnt": 0, "dv_h": None,
                "dv_l": None, "dv_lastclose": None,
                "dv_h15": deque(maxlen=14),
                "dv_l15": deque(maxlen=14),
                "dv_rawk": deque(maxlen=3),
                "dv_c15": deque(maxlen=40),
                "dv_ext": {1: None, -1: None},
            }
        return st

    def _w3_close_seg(self, st):
        """Finalize the open 15m segment (one research 15m bar)."""
        sj = st["dv_seg"]
        ok = st["dv_cnt"] >= 12 and st["dv_lastclose"] is not None
        h15 = st["dv_h"] if ok else None
        l15 = st["dv_l"] if ok else None
        c15 = st["dv_lastclose"] if ok else None
        st["dv_h15"].append(h15)
        st["dv_l15"].append(l15)
        fh = [v for v in st["dv_h15"] if v is not None]
        fl = [v for v in st["dv_l15"] if v is not None]
        hh = max(fh) if len(fh) >= 7 else None
        ll = min(fl) if len(fl) >= 7 else None
        rawk = None
        if hh is not None and ll is not None and c15 is not None \
                and hh > ll:
            rawk = 100.0 * (c15 - ll) / (hh - ll)
        st["dv_rawk"].append(rawk)
        fk = [v for v in st["dv_rawk"] if v is not None]
        k15 = sum(fk) / len(fk) if len(fk) >= 2 else None
        st["dv_c15"].append(c15)
        flag = 0
        if ok and len(st["dv_c15"]) >= 40:
            prior = [v for v in list(st["dv_c15"])[:-1]
                     if v is not None]
            if len(prior) >= 35:
                if c15 > max(prior):
                    flag = 1
                elif c15 < min(prior):
                    flag = -1
        if flag:
            prev = st["dv_ext"][flag]
            if prev is not None and k15 is not None \
                    and prev[1] is not None:
                div = k15 < prev[1] if flag == 1 else k15 > prev[1]
                if div:
                    trig = 15 * sj + 14
                    if trig * MIN_MS >= self.engine_start_ms:
                        self.counters["signals"] += 1
                        self.emit_candidate(
                            "eth_divstoch_fade10", "ETHUSDT", trig,
                            c15, -flag, "up" if flag > 0 else "dn")
            st["dv_ext"][flag] = (sj, k15)

    def _w3_minute(self, cs, j):
        st = self._w3_state()
        bar = cs.bars.get(j)
        if bar is None:
            h = l = c = None
        else:
            _o, h, l, c = bar
        # ---- WKND: BB(20,2) touch on this calendar minute ----
        closes = st["wk_closes"]
        prev_c = closes[-1] if closes else None
        closes.append(c)
        win = [v for v in list(closes)[-20:] if v is not None]
        up = dn = bw = None
        if len(win) >= 15:
            mid = sum(win) / len(win)
            var = sum(v * v for v in win) / len(win) - mid * mid
            sd = math.sqrt(var) if var > 0 else 0.0
            up = mid + 2.0 * sd
            dn = mid - 2.0 * sd
            if mid > 0:
                bw = (up - dn) / mid
        st["wk_bw"].append(bw)
        touch = 0
        if c is not None and prev_c is not None and up is not None:
            lt = st["wk_last_touch"]
            if c >= up and prev_c < up \
                    and (lt[1] is None or j - lt[1] >= 60):
                touch = 1
                lt[1] = j
            elif c <= dn and prev_c > dn \
                    and (lt[-1] is None or j - lt[-1] >= 60):
                touch = -1
                lt[-1] = j
        if touch and self._bj_weekday(j) >= 5:
            bws = list(st["wk_bw"])
            bw5 = bws[0] if len(bws) >= 6 else None
            if bw is not None and bw5 is not None and bw5 > 0 \
                    and bw / bw5 >= 1.03 \
                    and j * MIN_MS >= self.engine_start_ms:
                self.counters["signals"] += 1
                self.emit_candidate("eth_wknd_fade30", "ETHUSDT", j,
                                    c, -touch,
                                    "up" if touch > 0 else "dn")
        # ---- DIV_STOCH: fold the minute into its 15m segment ----
        seg = j // 15
        if st["dv_seg"] is None:
            st["dv_seg"] = seg
        elif seg != st["dv_seg"]:
            self._w3_close_seg(st)
            st["dv_seg"] = seg
            st["dv_cnt"] = 0
            st["dv_h"] = None
            st["dv_l"] = None
            st["dv_lastclose"] = None
        if bar is not None:
            st["dv_cnt"] += 1
            st["dv_h"] = h if st["dv_h"] is None \
                else max(st["dv_h"], h)
            st["dv_l"] = l if st["dv_l"] is None \
                else min(st["dv_l"], l)
            if j % 15 == 14:
                st["dv_lastclose"] = c

    def eval_divstoch(self, cs, idx):
        st = self._w3_state()
        if st["last"] is None:
            st["last"] = idx - 1
        for j in range(st["last"] + 1, idx + 1):
            self._w3_minute(cs, j)
        st["last"] = idx

    def eval_wknd(self, cs, idx):
        # Shares the _w3 calendar-minute machine with eval_divstoch
        # (WKND emission happens inside _w3_minute); calling both
        # from _ingest is idempotent - the second call is a no-op
        # for minutes already stepped.
        self.eval_divstoch(cs, idx)

    # ================= v5.2 r4: AX taker-flow fade (BTC) =================
    # Verbatim port of the EXP_A generator (exp_a_flow.run_coin) for
    # AX_BTC_W30q95_S10 - see build_v52r4.py for the full spec. The
    # state machine steps EVERY minute by absolute index (catch-up
    # over minutes with no BTC bar), maintaining the two binned
    # trailing-43200 count windows exactly with the generator's
    # ranks_hist discipline (rank at t vs window [t-43200, t-1],
    # then drop bin[t-43200] and add bin[t]). State is rebuilt from
    # the bars/perp series on every boot via replay, like GX.
    AX_WIN = 43200            # trailing-30d rank window (minutes)
    AX_MINCNT = 20000         # ranks_hist mincnt
    AX_SH_BINS = 2000         # share rank bins over [0, 1]
    AX_SL_BINS = 1600         # slope rank bins over [-0.08, 0.08]
    AX_CD = 10                # census cooldown = H (minutes)
    AX_CD30 = 30              # v5.3: BTC AX cell is H30 only

    def _axb_state(self):
        st = getattr(self, "_axb", None)
        if st is None:
            st = self._axb = {
                "last": None,          # last processed minute idx
                "bins": {},            # idx -> (share_bin, slope_bin)
                "sh_fw": [0] * (self.AX_SH_BINS + 2),
                "sl_fw": [0] * (self.AX_SL_BINS + 2),
                "sh_tot": 0, "sl_tot": 0,
                "last_acc": None}      # cooldown: last accepted trigger
        return st

    @staticmethod
    def _fw_add(fw, nbins, i, delta):
        i += 1
        while i <= nbins:
            fw[i] += delta
            i += i & -i

    @staticmethod
    def _fw_prefix(fw, i):
        if i < 0:
            return 0
        s = 0
        i += 1
        while i > 0:
            s += fw[i]
            i -= i & -i
        return s

    def _ax_rank(self, fw, tot, b):
        below = self._fw_prefix(fw, b - 1)
        own = self._fw_prefix(fw, b) - below
        return (below + 0.5 * own) / tot

    def _axb_minute(self, cs, j):
        st = self._axb_state()
        # sh30: trailing-30m perp taker-buy quote share over minutes
        # [j-29, j]; finite only if all 30 minutes are valid
        # (qv present and > 0, tbq present) and the qv sum is > 0.
        sq = 0.0
        stq = 0.0
        ok = True
        for k in range(j - 29, j + 1):
            q = cs.qv.get(k)
            t = cs.tbq.get(k)
            if q is None or t is None or not (q > 0):
                ok = False
                break
            sq += q
            stq += t
        sh_bin = -1
        if ok and sq > 0:
            v = stq / sq
            b = int((min(max(v, 0.0), 1.0) - 0.0) / (1.0 - 0.0)
                    * self.AX_SH_BINS)
            sh_bin = self.AX_SH_BINS - 1 if b > self.AX_SH_BINS - 1 else b
        # 3h log-slope of the index close (generator: idx 1m close).
        sl_bin = -1
        c1 = self.close_at(cs, j)
        c0 = self.close_at(cs, j - 180)
        if c1 is not None and c0:
            v = math.log(c1 / c0)
            b = int((min(max(v, -0.08), 0.08) - (-0.08))
                    / (0.08 - (-0.08)) * self.AX_SL_BINS)
            sl_bin = self.AX_SL_BINS - 1 if b > self.AX_SL_BINS - 1 else b
        st["bins"][j] = (sh_bin, sl_bin)
        # Ranks + trigger (generator computes ranks only from
        # EVAL0 = engine_start_ms; windows/cooldown engage there).
        if j * MIN_MS >= self.engine_start_ms:
            rk = None
            if sh_bin >= 0 and st["sh_tot"] >= self.AX_MINCNT:
                rk = self._ax_rank(st["sh_fw"], st["sh_tot"], sh_bin)
            if rk is not None and rk >= 0.95:
                if st["last_acc"] is None or j - st["last_acc"] >= self.AX_CD30:
                    st["last_acc"] = j
                    up = False
                    if sl_bin >= 0 and st["sl_tot"] >= self.AX_MINCNT:
                        up = self._ax_rank(st["sl_fw"], st["sl_tot"],
                                           sl_bin) > 2.0 / 3.0
                    if up and c1 is not None:
                        self.counters["signals"] += 1
                        self.emit_candidate("btc_ax30_fade30",
                                            "BTCUSDT", j, c1, -1, "up")
        # Slide both windows: drop minute j-WIN, add minute j (the
        # generator's post-rank update in ranks_hist).
        old = st["bins"].pop(j - self.AX_WIN, None)
        if old is not None:
            if old[0] >= 0:
                self._fw_add(st["sh_fw"], self.AX_SH_BINS, old[0], -1)
                st["sh_tot"] -= 1
            if old[1] >= 0:
                self._fw_add(st["sl_fw"], self.AX_SL_BINS, old[1], -1)
                st["sl_tot"] -= 1
        if sh_bin >= 0:
            self._fw_add(st["sh_fw"], self.AX_SH_BINS, sh_bin, 1)
            st["sh_tot"] += 1
        if sl_bin >= 0:
            self._fw_add(st["sl_fw"], self.AX_SL_BINS, sl_bin, 1)
            st["sl_tot"] += 1

    def eval_axb(self, cs, idx):
        st = self._axb_state()
        if st["last"] is None:
            st["last"] = idx - 1
        for j in range(st["last"] + 1, idx + 1):
            self._axb_minute(cs, j)
        st["last"] = idx

    # ---------- a90 volatility gate (2026-12-04) ----------
    def _vol60(self, coin, sig_bar):
        """Trailing-60m log-return std (ddof=1) ending at the close of
        bar sig_bar, per-coin closes from cs.bars. Returns None unless
        all 61 closes (sig_bar-60..sig_bar) are present.

        Definition (dd_static.py build_std_maps / attach_vol, the a90
        backtest): lr = log(close).diff(); std = rolling(60,
        min_periods=60).std(ddof=1) keyed by the bar's open_time, so
        the value at sig_bar is the std of the 60 log returns ending
        at sig_bar's close (closes sig_bar-60..sig_bar). Computed here
        with math.log in float64; agrees with the numpy reference to
        ~1e-12, far below any threshold-boundary effect."""
        cs = self.coins.get(coin)
        if cs is None:
            return None
        key = (coin, sig_bar)
        if key in self._vol60_cache:
            return self._vol60_cache[key]
        closes = []
        for j in range(sig_bar - 60, sig_bar + 1):
            b = cs.bars.get(j)
            if b is None or b[3] <= 0:
                return None
            closes.append(b[3])
        rets = [math.log(closes[i + 1] / closes[i]) for i in range(60)]
        mean = sum(rets) / 60.0
        var = sum((r - mean) ** 2 for r in rets) / 59.0
        v = math.sqrt(var)
        self._vol60_cache[key] = v
        if len(self._vol60_cache) > 512:
            for k in sorted(self._vol60_cache)[:len(self._vol60_cache) - 512]:
                del self._vol60_cache[k]
        return v

    def _ret60(self, coin, idx):
        """Return the 60-minute close-to-close return through closed bar idx."""
        cs = self.coins.get(coin)
        if cs is None:
            return None
        b_now = cs.bars.get(idx)
        b_prev = cs.bars.get(idx - 60)
        if b_now is None or b_prev is None:
            return None
        prev_close = float(b_prev[3])
        if prev_close > 0:
            return float(b_now[3]) / prev_close - 1.0
        return None

    def _effective_vol60(self, coin, sig_bar):
        """Return own-coin vol60, or cross-coin max(BTC, ETH) vol60 when
        G1b cross_coin_vol_gate is enabled (validated across 2021-2026)."""
        v = self._vol60(coin, sig_bar)
        if v is None:
            return None
        dyn = getattr(self, "dyn", None)
        if dyn is None or not dyn.cross_coin_vol_enabled():
            return v
        vmax = v
        for oc in self.coins:
            if oc == coin:
                continue
            ov = self._vol60(oc, sig_bar)
            if ov is None:
                ov = self._vol60(oc, sig_bar - 1)
            if ov is not None and ov > vmax:
                vmax = ov
        return vmax

    def _vol_gate_drop(self, c):
        """a90 gate on one expanded candidate. Returns
        (drop, vol60, sig_bar, T): drop=True iff the candidate must
        leave the pool before governance/assembly. Signal bar
        (backtest anchor, verified 2026-12-04 against the static a90
        arm: anchor B reproduces n=7800 / flat 6172.5U exactly, anchor
        A gives 7763 / 6161.0U): pool-ms minute - 1, where pool ms is
        the engine's own _gov_cand_ms (TF: entry_sec; others:
        trig_idx). Both branches reduce to trig_idx - 1; _gov_cand_ms
        is used so the mapping stays single-sourced. Missing vol
        (fewer than 61 closes, i.e. replay start) drops too - the
        backtest drops missing-vol rows from the kept set the same
        way. A candidate whose pool ms cannot be mapped drops as
        well: fail-closed, never guess a window."""
        enabled, t, _note = _load_vol_gate()
        if not enabled:
            return False, None, None, t
        if getattr(self, "dyn", None) is not None:
            t = self.dyn.effective_vol_stop_T(t)
        try:
            sig_bar = self._gov_cand_ms(c) // MIN_MS - 1
        except Exception:  # noqa: BLE001 - unmappable candidate
            return True, None, None, t
        v = self._effective_vol60(c["coin"], sig_bar)
        if v is None or v > t:
            return True, v, sig_bar, t
        return False, v, sig_bar, t

    def _surge_short_drop(self, c, idx):
        ret60 = self._ret60(c["coin"], idx)
        if not self.dyn.should_block_surge_short(c["dir"], ret60):
            return False
        self.counters["surge_short_skip"] = self.counters.get("surge_short_skip", 0) + 1
        self.counters["skips"] = self.counters.get("skips", 0) + 1
        self._journal_skip(c, "surge_short_block", extra={"ret60": round(ret60, 6)})
        log(f"{c['coin']} {c['play']}: SKIP surge_short_block ret60={ret60:+.2%}")
        return True

    def _dyn_record_shadows(self, expanded, m, entry_ts=None):
        """Record vol-eligible, conflict-free signals into the Medium-layer
        shadow ledger (including soft-disabled plays and surge-blocked shorts)."""
        dyn = getattr(self, "dyn", None)
        if dyn is None or not expanded or getattr(self, "_bootstrap_active", False):
            return
        by_c = {}
        for c in expanded:
            by_c.setdefault(c["coin"], []).append(c)
        for coin, g in by_c.items():
            if len({c["dir"] for c in g}) > 1:
                continue
            cs = self.coins.get(coin)
            px = None
            if cs is not None:
                p = getattr(cs, "partial", None)
                if p is not None and len(p) == 5 and p[0] >= m:
                    try:
                        if float(p[4]) > 0:
                            px = float(p[4])
                    except (TypeError, ValueError):
                        pass
                if px is None:
                    px = self.close_at(cs, m)
            seen = set()
            for c in g:
                pl = c["play"]
                if pl in seen or pl not in CELL_BY_PLAY:
                    continue
                seen.add(pl)
                cell = CELL_BY_PLAY[pl]
                ep = px if (px is not None and px > 0) else c.get("entry")
                dyn.record_shadow_open(
                    pl, cell["cell_id"], coin, cell["H"], c["dir"],
                    cell["payout"], m, ep,
                    is_soft_disabled=dyn.is_soft_disabled(pl),
                    entry_ts=entry_ts,
                )

    # ---------- fast-path intrabar dispatch (2026-12-07) ----------
    def _fast_dispatch_intrabar(self, cands, m, trigger_ms):
        """Low-latency (<1s) dispatch for intrabar signals (fbk_pending_partial
        and ETH 1s WS TF pulses v4_55/v4_57). Applies the full guardrail stack
        (expansion/L1a/L5, DVOL veto, a90 vol60 gate, D30/U30 blocking,
        DISABLE_CELLS, DISABLE_60M, per-(coin,minute) dedup, MAX_OPEN cap)
        and fires on_signal immediately on the main thread."""
        if not cands or getattr(self, "_bootstrap_active", False):
            return
        if m <= self.last_flushed_idx:
            return
        expanded = []
        for c in cands:
            if c["play"].startswith(("v4_", "v65_")):
                expanded.append(c)
                continue
            for cell in CELLS_BY_MOTHER.get(c["play"], ()):
                cc = self._expand_cell(c, cell)
                if cc is not None:
                    expanded.append(cc)
        if not expanded:
            return
        # DVOL panic veto (v4_57)
        if any(c["play"] == "v4_57" for c in expanded):
            kept = []
            for c in expanded:
                if c["play"] == "v4_57":
                    mk = self.dvol_mark(c["coin"], (m + 1) * 60)
                    if mk is not None and (mk[0] >= 0.90 or mk[1] >= 0.90):
                        self.counters["skips"] += 1
                        self.counters["dvol_panic_veto"] += 1
                        self._journal_skip(c, "dvol_panic_veto")
                        continue
                kept.append(c)
            expanded = kept
        # a90 vol gate (sig_bar = m - 1, already closed and memoized)
        if expanded:
            kept = []
            for c in expanded:
                _drop, _v60, _sig, _t = self._vol_gate_drop(c)
                if _drop:
                    self.counters["skips"] += 1
                    self.counters["vol_gate_skip"] = \
                        self.counters.get("vol_gate_skip", 0) + 1
                    self._journal_skip(
                        c, "vol_gate_skip",
                        extra={"vol60": _v60, "vol_gate_T": _t,
                               "signal_bar": _sig,
                               "vol_missing": _v60 is None,
                               "fast_path": True})
                    continue
                kept.append(c)
            expanded = kept
        if not expanded:
            return
        # D30 / U30 governance (blocking always active; flip emission
        # obeys GOV_FLIP_ORDERS in config.json)
        expanded = self._v5_govern(expanded, m)
        expanded = self._v51_govern_u(expanded, m)
        _dc = self._disabled_cells()
        if expanded and _dc:
            kept = []
            for c in expanded:
                if c["play"] in _dc:
                    self.counters["skips"] += 1
                    self.counters["cell_disabled"] = \
                        self.counters.get("cell_disabled", 0) + 1
                    self._journal_skip(c, "cell_disabled_user_stop")
                    continue
                kept.append(c)
            expanded = kept
        if expanded and self._60m_disabled():
            expanded = [c for c in expanded
                        if CELL_BY_PLAY[c["play"]]["H"] != 60]
        if not expanded:
            return
        _fp_entry_ts = ((float(trigger_ms) / 1000.0) if trigger_ms is not None else time.time()) + 2.0
        self._dyn_record_shadows(expanded, m, entry_ts=_fp_entry_ts)
        if getattr(self, "dyn", None) is not None:
            kept = []
            for c in expanded:
                if self.dyn.is_soft_disabled(c["play"]):
                    self.counters["skips"] += 1
                    self.counters["dyn_soft_disabled"] = \
                        self.counters.get("dyn_soft_disabled", 0) + 1
                    self._journal_skip(c, "dynamic_soft_disabled")
                    continue
                if self._surge_short_drop(c, m - 1):
                    continue
                kept.append(c)
            expanded = kept
            if not expanded:
                return
        by_coin = {}
        for c in expanded:
            by_coin.setdefault(c["coin"], []).append(c)
        survivors = []
        for coin, g in by_coin.items():
            if (coin, m) in self._fast_minute_sent:
                for c in g:
                    self.counters["skips"] += 1
                    self.counters["fast_path_dup"] = \
                        self.counters.get("fast_path_dup", 0) + 1
                    self._journal_skip(c, "fast_path_already_filled")
                continue
            if len({c["dir"] for c in g}) > 1:
                for c in g:
                    self.counters["assembly_conflict"] += 1
                    self.counters["skips"] += 1
                    self._journal_skip(c, "assembly_conflict")
                continue

            def _base_key(c):
                cell = CELL_BY_PLAY[c["play"]]
                return (c.get("gov_prio", cell["priority"]),
                        c.get("gov_sub", cell["sub_index"]),
                        cell["cell_id"])

            base = min(g, key=_base_key)
            H0 = CELL_BY_PLAY[base["play"]]["H"]
            same = [c for c in g if CELL_BY_PLAY[c["play"]]["H"] == H0]
            win = min(same, key=lambda c: (c["entry_sec"],) + _base_key(c))
            for c in g:
                if c is not win:
                    self.counters["assembly_dup"] += 1
                    self.counters["skips"] += 1
                    self._journal_skip(c, "assembly_dup")
            survivors.append(win)
        survivors.sort(key=lambda c: (
            -c.get("gov_evpb", CELL_BY_PLAY[c["play"]]["evpb"]),
            -c.get("gov_eff", CELL_BY_PLAY[c["play"]]["eff"]),
            c.get("gov_prio", CELL_BY_PLAY[c["play"]]["priority"]),
            c.get("gov_sub", CELL_BY_PLAY[c["play"]]["sub_index"]),
            c["coin"],
            CELL_BY_PLAY[c["play"]]["cell_id"]))
        while self.cap_heap and self.cap_heap[0] <= m:
            heapq.heappop(self.cap_heap)
        for c in survivors:
            if len(self.cap_heap) >= MAX_OPEN:
                self.counters["assembly_cap"] += 1
                self.counters["skips"] += 1
                self._journal_skip(c, "cap_open_5")
                continue
            if self.on_signal(c["play"], c["coin"], c["trig_idx"],
                              c["entry"], c["dir"], c["side"],
                              samebar=c["samebar"],
                              entry_sec=c.get("entry_sec"),
                              trigger_ms=trigger_ms,
                              fast_path=True):
                heapq.heappush(self.cap_heap,
                               m + CELL_BY_PLAY[c["play"]]["H"])
                self._fast_minute_sent[(c["coin"], m)] = {
                    "dir": c["dir"], "play": c["play"]}
                self.counters["fast_path_orders"] = \
                    self.counters.get("fast_path_orders", 0) + 1
                # Prune old entries (>120 minutes)
                if len(self._fast_minute_sent) > 256:
                    cut = m - 120
                    for k in [k for k in self._fast_minute_sent if k[1] < cut]:
                        del self._fast_minute_sent[k]

    def flush_minute(self, m):
        """v4 assembly (ASM L3_FINAL2): expand the minute's mother
        candidates into v4 cell candidates (mother v3 gates for the
        L1a/L5 split cells, the cells' own gate variants for raw
        cells, HTF/L5 state filters for split cells), group by coin,
        conflict-skip opposite directions, dedup by baseline-priority
        tenor then earliest entry_sec, and run the shared 5-cap on
        true tenor occupancy in ASM cap order."""
        # --- audit M2(b) (2026-11-15): restart watermark. A
        # minute already flushed in a previous run is never
        # re-decided: its assembly verdict — including a
        # conflict/cap SKIP — stands, so a restart cannot
        # resurrect a rejected signal (the 2026-11-14 w3_01
        # revival attempts). Cost: if the process dies between
        # flush_minute(m) and the next save_state, minute m's
        # signals are lost (<= 1 minute of signals); the
        # watermark is only as fresh as the last saved state.
        if m <= self.last_flushed_idx:
            self.minute_buf.pop(m, None)
            self.counters["watermark_skip"] = \
                self.counters.get("watermark_skip", 0) + 1
            self.journal({"type": "WATERMARK_SKIP", "minute": m,
                          "watermark": self.last_flushed_idx})
            return
        self.last_flushed_idx = m
        _v65st = self._v65_st()
        if m > _v65st["flushed"]:
            _v65st["flushed"] = m
        cands = self.minute_buf.pop(m, [])
        # xPulseR materialization (unchanged from v3): an ETH
        # pulseC975 event recorded at mark m becomes a BTC fade
        # candidate at BTC's close of the same minute.
        if m in self.xpulse:
            s = self.xpulse.pop(m)
            entry = self.close_at(self.coins["BTCUSDT"], m)
            if entry is not None:
                self.counters["signals"] += 1
                if self._chain_fire("xPulseR_eth2btc|BTCUSDT|60", m, 60):
                    cands.append(
                        {"play": "btc_xPulseR_fade60", "coin": "BTCUSDT",
                         "trig_idx": m, "entry": entry, "dir": -s,
                         "side": "up" if s > 0 else "dn",
                         "samebar": None, "ax_state": None})
        for old in [k for k in self.xpulse if k < m - 10]:
            del self.xpulse[old]
        if not cands:
            return
        expanded = []
        for c in cands:
            if c["play"].startswith(("v4_", "v65_")):
                expanded.append(c)
                continue
            for cell in CELLS_BY_MOTHER.get(c["play"], ()):
                cc = self._expand_cell(c, cell)
                if cc is not None:
                    expanded.append(cc)
        # v5.2 r2 DVOL panic veto (V52_ROUND2 §5.4):
        # TF W30 combo candidates whose signal minute
        # sits in the own-coin DVOL panic zone leave the
        # pool before governance/assembly (research
        # zfilter position) and are journaled as SKIP
        # so the deleted slice stays accounted forward.
        if any(c["play"] == "v4_57" for c in expanded):
            kept = []
            for c in expanded:
                if c["play"] == "v4_57":
                    mk = self.dvol_mark(c["coin"],
                                        (m + 1) * 60)
                    if mk is not None and (mk[0] >= 0.90
                                            or mk[1] >= 0.90):
                        self.counters["skips"] += 1
                        self.counters["dvol_panic_veto"] += 1
                        self._journal_skip(c,
                                           "dvol_panic_veto")
                        continue
                kept.append(c)
            expanded = kept
        # a90 vol gate (2026-12-04, vol_dd_20261204): skip candidates
        # whose own-coin trailing-60m log-return std (signal-bar
        # anchor, see _vol_gate_drop) exceeds the active stop threshold.
        # Same research zfilter position as the DVOL veto above:
        # after expansion, before governance/assembly, so a blocked
        # candidate cannot conflict-skip, dup-skip, cap-count or
        # occupy a governance cooldown slot - and never reaches
        # on_signal / WOULD_ORDER. (The stream anti-overlap chain
        # already advanced at emit time, exactly as in research:
        # the pool is built from already-chain-filtered streams, so
        # a filtered row's chain slot was consumed before filtering.)
        if expanded:
            kept = []
            for c in expanded:
                _drop, _v60, _sig, _t = self._vol_gate_drop(c)
                if _drop:
                    self.counters["skips"] += 1
                    self.counters["vol_gate_skip"] = \
                        self.counters.get("vol_gate_skip", 0) + 1
                    self._journal_skip(
                        c, "vol_gate_skip",
                        extra={"vol60": _v60,
                               "vol_gate_T": _t,
                               "signal_bar": _sig,
                               "vol_missing": _v60 is None})
                    continue
                kept.append(c)
            expanded = kept
        if self.debug_gated is not None:
            self.debug_gated.extend(expanded)
        expanded = self._v5_govern(expanded, m)
        expanded = self._v51_govern_u(expanded, m)
        _dc = self._disabled_cells()
        if expanded and _dc:
            kept = []
            for c in expanded:
                if c["play"] in _dc:
                    self.counters["skips"] += 1
                    self.counters["cell_disabled"] = \
                        self.counters.get("cell_disabled", 0) + 1
                    self._journal_skip(c, "cell_disabled_user_stop")
                    continue
                kept.append(c)
            expanded = kept
        if expanded and self._60m_disabled():
            # DISABLE_60M runtime state (v3 parity): 60m cells
            # behave as if they did not exist - dropped before
            # grouping so a disabled 60m candidate can never
            # conflict-skip, dup-skip or cap-count a 10m/30m one.
            expanded = [c for c in expanded
                        if CELL_BY_PLAY[c["play"]]["H"] != 60]
        if not expanded:
            return
        _cl_entry_ts = float((m + 1) * 60) + 3.0
        self._dyn_record_shadows(expanded, m, entry_ts=_cl_entry_ts)
        if getattr(self, "dyn", None) is not None:
            kept = []
            for c in expanded:
                if self.dyn.is_soft_disabled(c["play"]):
                    self.counters["skips"] += 1
                    self.counters["dyn_soft_disabled"] = \
                        self.counters.get("dyn_soft_disabled", 0) + 1
                    self._journal_skip(c, "dynamic_soft_disabled")
                    continue
                if self._surge_short_drop(c, m - 1):
                    continue
                kept.append(c)
            expanded = kept
            if not expanded:
                return
        by_coin = {}
        for c in expanded:
            by_coin.setdefault(c["coin"], []).append(c)
        survivors = []
        for coin, g in by_coin.items():
            if (coin, m) in self._fast_minute_sent:
                for c in g:
                    self.counters["skips"] += 1
                    self.counters["fast_path_dup"] = \
                        self.counters.get("fast_path_dup", 0) + 1
                    self._journal_skip(c, "fast_path_already_filled")
                continue
            if len({c["dir"] for c in g}) > 1:
                for c in g:
                    self.counters["assembly_conflict"] += 1
                    self.counters["skips"] += 1
                    self._journal_skip(c, "assembly_conflict")
                continue

            def _base_key(c):
                cell = CELL_BY_PLAY[c["play"]]
                return (c.get("gov_prio", cell["priority"]),
                        c.get("gov_sub", cell["sub_index"]),
                        cell["cell_id"])

            base = min(g, key=_base_key)
            H0 = CELL_BY_PLAY[base["play"]]["H"]
            same = [c for c in g if CELL_BY_PLAY[c["play"]]["H"] == H0]
            win = min(same, key=lambda c: (c["entry_sec"],) + _base_key(c))
            for c in g:
                if c is not win:
                    self.counters["assembly_dup"] += 1
                    self.counters["skips"] += 1
                    self._journal_skip(c, "assembly_dup")
            survivors.append(win)
        survivors.sort(key=lambda c: (-c.get("gov_evpb", CELL_BY_PLAY[c["play"]]["evpb"]),
                                      -c.get("gov_eff", CELL_BY_PLAY[c["play"]]["eff"]),
                                      c.get("gov_prio", CELL_BY_PLAY[c["play"]]["priority"]),
                                      c.get("gov_sub", CELL_BY_PLAY[c["play"]]["sub_index"]),
                                      c["coin"],
                                      CELL_BY_PLAY[c["play"]]["cell_id"]))
        while self.cap_heap and self.cap_heap[0] <= m:
            heapq.heappop(self.cap_heap)
        for c in survivors:
            if len(self.cap_heap) >= MAX_OPEN:
                self.counters["assembly_cap"] += 1
                self.counters["skips"] += 1
                self._journal_skip(c, "cap_open_5")
                continue
            _v65_guest = c["play"] in GUEST_FAM
            if _v65_guest and not self._v65_fam_veto(c, m):
                self.counters["skips"] = self.counters.get("skips", 0) + 1
                self.counters["family_cap"] = \
                    self.counters.get("family_cap", 0) + 1
                self._journal_skip(c, "family_cap")
                continue
            if self.on_signal(c["play"], c["coin"], c["trig_idx"],
                              c["entry"], c["dir"], c["side"],
                              samebar=c["samebar"],
                              entry_sec=c.get("entry_sec")):
                heapq.heappush(self.cap_heap,
                               m + CELL_BY_PLAY[c["play"]]["H"])
            elif _v65_guest:
                # veto passed but the order did not go out: the
                # family slot was never really taken (research keeps
                # unconditionally after veto; journaled if it happens)
                self._v65_fam_unappend(c, m)
                self.counters["fam_unappend"] = \
                    self.counters.get("fam_unappend", 0) + 1


    def _maybe_flush(self):
        """Flush every buffered minute both coins have fully closed
        and the TF second-layer has processed (v4: TF candidates for
        minute m are only final once detection passed the minute)."""
        # --- a90 audit 2026-12-04 (restart hardening): while bootstrap
        # is replaying CSV bars / gap-filling, NOTHING flushes.
        # Replay and gap-fill only build state; the first flush happens
        # in the live loop after bootstrap, through the normal gates
        # (M1 + stale_skip + stale_live_index + vol gate). This is the
        # layer that makes the Dec-3 resume accident structurally
        # impossible: no order decision can be taken on a replayed bar.
        if getattr(self, "_bootstrap_active", False):
            return
        if any(cs.last_closed_idx is None for cs in self.coins.values()):
            return
        limit = min(cs.last_closed_idx for cs in self.coins.values())
        through = self.tf_through_wsec()
        for m in sorted(k for k in self.minute_buf if k <= limit):
            if through is not None and (m + 1 - WIN_MIN0) * 60 > through:
                continue
            self.flush_minute(m)

    # ---------- order intent: guardrails -> journal -> (send) -> ledger ----------
    def on_signal(self, play, coin, trig_idx, entry, direction, side,
                  samebar=None, entry_sec=None, trigger_ms=None,
                  fast_path=False):
        """Place one assembly survivor. Returns True iff an order was
        created (and so occupies an assembly-cap slot)."""
        H, inc, pr_str, pr_float, _cell = PLAY_INFO[play]
        key = f"{play}|{coin}|{trig_idx}|{H}"
        if key in self.settled_keys or any(p["key"] == key for p in self.pending):
            return False
        # --- audit M1 (2026-11-15): unified stale gate, the
        # single order funnel. Any signal whose trigger minute
        # predates this process's engine_start_ms is history
        # replay, never a live order — whichever producer
        # emitted it (TF, guest, w3, v4). engine_start_ms
        # survives clean restarts in state.json, so this only
        # bites when state was lost/rebuilt and engine_start_ms
        # reset to now. Fresh signals are unaffected: their
        # trig minute is >= the process start minute.
        if trig_idx * MIN_MS < self.engine_start_ms:
            self.counters["stale_gate"] = \
                self.counters.get("stale_gate", 0) + 1
            self.counters["skips"] += 1
            self.journal({"type": "SKIP",
                          "reason": "stale_trig_before_engine_start",
                          "signal_id": key, "play": play, "coin": coin,
                          "trig_idx": trig_idx,
                          "trig_utc": datetime.fromtimestamp(
                              trig_idx * MIN_MS / 1000,
                              timezone.utc).isoformat(),
                          "dir": "up" if direction > 0 else "dn",
                          "side": side, "entry": entry})
            log(f"{coin} {play}: SKIP (stale trig before engine_start) "
                f"bar={trig_idx}")
            return False
        # --- audit 2026-12-03: restart stale-trigger gate. The M1
        # gate above anchors on engine_start_ms, which survives
        # restarts in state.json, so it cannot catch signals from a
        # pause gap (2026-12-03: 6.5h-old triggers fired as live
        # orders after the resume). A trigger bar more than 2
        # minutes behind the live edge is history, never a live
        # order - whichever producer emitted it.
        _live_edge = int(time.time() * 1000) // MIN_MS
        if _live_edge - trig_idx > 2:
            self.counters["stale_skip"] = \
                self.counters.get("stale_skip", 0) + 1
            self.counters["skips"] += 1
            self.journal({"type": "SKIP",
                          "reason": "stale_skip",
                          "signal_id": key, "play": play, "coin": coin,
                          "trig_idx": trig_idx,
                          "trig_utc": datetime.fromtimestamp(
                              trig_idx * MIN_MS / 1000,
                              timezone.utc).isoformat(),
                          "live_edge": _live_edge,
                          "lag_min": _live_edge - trig_idx,
                          "dir": "up" if direction > 0 else "dn",
                          "side": side, "entry": entry})
            log(f"{coin} {play}: SKIP (stale trigger, live edge "
                f"{_live_edge} trig={trig_idx} "
                f"lag={_live_edge - trig_idx}m)")
            return False
        self.roll_day(trig_idx)
        _stake, _tier, _tmode = resolve_stake(play, coin)
        _half_stake = False
        _eq_rung = None
        _anchor_eq = None
        _dyn = getattr(self, "dyn", None)
        if _dyn is not None and _dyn.is_enabled():
            _eq_now = self._live_equity_u()
            if _eq_now is not None:
                _dyn.update_equity_ladder(
                    _eq_now, journal_fn=self.journal, log_fn=log)
            _cid = CELL_BY_PLAY.get(play, {}).get("cell_id", play)
            _dt = _dyn.resolve_dynamic_tier(_cid, _tier)
            if _dt is not None:
                if _dt != _tier:
                    _tier = _dt
                    _tmode = "dynamic_loop"
            _eq_stakes, _eq_rung, _eq_ref = _dyn.resolve_equity_stakes(TIER_STAKES)
            if _tier in _eq_stakes:
                _stake = _eq_stakes[_tier]
                if _eq_rung is not None:
                    _tmode = f"{_dyn.stake_sizing_mode() or 'equity_ladder'}:{_eq_rung}"
                    if _dyn.pct_airbag_enabled() and _eq_ref is not None:
                        _anchor_eq = round(float(_eq_ref), 2)
            _v60_now = self._effective_vol60(coin, trig_idx - 1)
            if _dyn.should_half_stake(_v60_now):
                _stake = max(5, int(_stake) // 2)
                _half_stake = True
        base = {"signal_id": key, "play": play, "coin": coin,
                "trig_idx": trig_idx,
                "trig_utc": datetime.fromtimestamp(trig_idx * MIN_MS / 1000,
                                                   timezone.utc).isoformat(),
                "dir": "up" if direction > 0 else "dn", "side": side,
                "entry": entry, "stake_u": _stake, "tier": _tier,
                "tiering_mode": _tmode, "half_stake": _half_stake,
                "payout_ratio": pr_str, "time_increments": inc, "H": H}
        if _eq_rung is not None:
            base["equity_rung"] = _eq_rung
        if _anchor_eq is not None:
            base["anchor_eq"] = _anchor_eq
        if samebar is not None:
            base["samebar"] = samebar
        if entry_sec is not None:
            base["entry_sec"] = entry_sec
        if fast_path:
            base["fast_path"] = True
        if trigger_ms is not None:
            base["trigger_ms"] = int(trigger_ms)
        # --- guardrails (hardcoded). The strategy 5-cap lives in the
        # assembly gate on accepted-order occupancy [trig, trig+10)
        # (study5.assemble cap_window=10, all cells incl. 60m); the
        # daily cap does not exist. A separate product-rule guard
        # below blocks a live send when 5 live orders are genuinely
        # unexpired (Binance's own cap) - dry path unaffected. ---
        if play in self._disabled_cells():
            self.counters["skips"] += 1
            self.counters["cell_disabled"] = \
                self.counters.get("cell_disabled", 0) + 1
            self.journal(dict(base, type="SKIP",
                              reason="cell_disabled_user_stop"))
            log(f"{coin} {play}: SKIP (cell disabled by user stop) "
                f"bar={trig_idx}")
            return False
        if H == 60 and self._60m_disabled():
            self.counters["skips"] += 1
            self.journal(dict(base, type="SKIP",
                              reason="tenor_60m_disabled"))
            log(f"{coin} {play}: SKIP (60m tenor disabled) "
                f"bar={trig_idx}")
            return False
        if self.halted():
            self.counters["skips"] += 1
            self.journal(dict(base, type="SKIP", reason="halted_marker_present"))
            log(f"{coin} {play}: SKIP (halted) bar={trig_idx}")
            return False
        self.check_daily_loss_halt()
        if self._marker(HALT_PATH):
            self.counters["skips"] += 1
            self.journal(dict(base, type="SKIP", reason="daily_loss_halt"))
            return False
        if _dyn is not None and _dyn.is_emergency_halted():
            self.counters["skips"] += 1
            self.counters["emergency_daily_stop"] = \
                self.counters.get("emergency_daily_stop", 0) + 1
            self.journal(dict(base, type="SKIP", reason="emergency_daily_stop"))
            log(f"{coin} {play}: SKIP (emergency daily stop) bar={trig_idx}")
            return False
        # --- would-order (always journaled) ---
        live = self.armed()
        mode = "live" if live else "dry"
        send_ms = int(time.time() * 1000)
        base["send_ms"] = send_ms
        if trigger_ms is not None:
            base["latency_ms"] = send_ms - int(trigger_ms)
        self.journal(dict(base, type="WOULD_ORDER", mode=mode))
        self._v5_tally("order", base, None)
        self.counters["would_orders"] += 1
        log(f"{coin} {play}: WOULD_ORDER[{mode}] bar={trig_idx} "
            f"dir={base['dir']} entry={entry:.4f} stake={_stake}U")
        # Strike = live index at order placement (seconds after the
        # trigger bar close), not the bar close itself. Binance strikes
        # the contract at the price when the bet is placed; the bar
        # close is only the signal price. Fall back to entry when no
        # fresh live partial is available (replay / dry / ws lag).
        _live_px = None
        _cs = self.coins.get(coin)
        if _cs is not None:
            _p = getattr(_cs, "partial", None)
            if _p is not None and len(_p) == 5 and _p[0] >= trig_idx:
                try:
                    _v = float(_p[4])
                    if _v > 0:
                        _live_px = _v
                except (TypeError, ValueError):
                    _live_px = None
        _strike = _live_px if _live_px is not None else entry
        _strike_src = ("place_live_index" if _live_px is not None
                       else "signal_level")
        # --- audit 2026-12-03: stale-index gate. place_live_index
        # is cs.partial[4]; partial is refreshed only on the main
        # thread's poll/wait cycle, so it freezes during a long
        # backlog flush (2026-12-03: one snapshot served all 5
        # burst orders). Never strike an order off a partial older
        # than 10s.
        if _live_px is not None:
            _partial_age = time.time() - (_cs.partial_ts or 0)
            if _partial_age > 10:
                self.counters["stale_index_skip"] = \
                    self.counters.get("stale_index_skip", 0) + 1
                self.counters["skips"] += 1
                self.journal(dict(base, type="SKIP",
                                  reason="stale_live_index",
                                  live_px=_live_px,
                                  partial_idx=_p[0],
                                  partial_age_s=round(_partial_age, 1)))
                log(f"{coin} {play}: SKIP (stale live index, "
                    f"age={_partial_age:.1f}s bar={trig_idx})")
                return False
        order = {"key": key, "play": play, "coin": coin,
                 "trig_idx": trig_idx, "entry": entry,
                 "dir": direction, "side": side, "H": H,
                 "settle_idx": trig_idx + H, "mode": mode,
                 "payout": pr_float, "time_increments": inc,
                 "strike": _strike, "strike_src": _strike_src,
                 "stake_u": _stake}
        if samebar is not None:
            order["samebar"] = samebar
        if play == "v5_D30" and entry_sec is not None:
            order["d_esec"] = entry_sec
        if play == "v5_U30" and entry_sec is not None:
            order["u_esec"] = entry_sec
        if not live:
            if self._paper_cfg.get("enabled"):
                return self._paper_place_order(order, base, trig_idx)
            self.day["placed_dry"] += 1
            self.pending.append(order)
            return True
        # --- product-rule guard: never hold >5 genuinely unexpired
        # live contracts (can only bind for the non-10m cells, whose
        # assembly occupancy window is 10 minutes by research
        # construction) ---
        unexpired = sum(1 for p in self.pending
                        if p["mode"] == "live"
                        and p["settle_idx"] > trig_idx)
        if self.arbiter_mode != "off":
            # Slot release, arbiter leg: Binance frees a slot at
            # processed-second + tenor (the bound income row's
            # time), later than the native trig + H - the release-basis gap
            # behind the 93420018 cap rejections. Dual mode only
            # journals disagreements; arbiter mode books the
            # Binance figure.
            arb_unexpired = sum(
                1 for p in self.pending
                if p["mode"] == "live"
                and p.get("arb_release_ms")
                and p["arb_release_ms"] > int(time.time() * 1000))
            if arb_unexpired != unexpired:
                self.journal(dict(base, type="ARBITER_SLOT",
                                  native_unexpired=unexpired,
                                  arbiter_unexpired=arb_unexpired,
                                  note="slot release: native "
                                       "frees at trig+H, Binance "
                                       "at processed-second + "
                                       "tenor"))
            if self.arbiter_mode == "arbiter":
                unexpired = max(unexpired, arb_unexpired)
        if unexpired >= MAX_OPEN:
            self.counters["product_cap"] += 1
            self.counters["skips"] += 1
            self.journal(dict(base, type="SKIP",
                              reason="product_cap_5_unexpired"))
            log(f"{coin} {play}: SKIP (product cap: {unexpired} live "
                f"unexpired) bar={trig_idx}")
            return False
        # --- balance-verified placement (user order 2026-11-05
        # 06:36 CST): use fresh background wallet cache when
        # FAST_PATH_ENABLED to avoid 200-400ms pre-send HTTP blocking;
        # fall back to synchronous read if cache is cold/stale. ---
        bal_pre = None
        _use_cached_bal = False
        if _load_fast_cfg()[0]:
            with self._bal_lock:
                _cb = self._bal_cache["bal"]
                _ct = self._bal_cache["ts"]
            if _cb is not None and (time.time() - _ct) <= 15.0:
                bal_pre = _cb
                _use_cached_bal = True
        if not _use_cached_bal:
            try:
                bal_pre = futures_usdt_wallet_balance()
                with self._bal_lock:
                    self._bal_cache["bal"] = bal_pre
                    self._bal_cache["ts"] = time.time()
            except Exception as e:  # noqa: BLE001
                log(f"{coin} {play}: pre-send balance read failed "
                    f"({type(e).__name__}); placement falls back to the "
                    f"API response alone")
        # --- pre-send insufficient balance guard (prevents doomed POST
        # and prevents 30m/60m reject from falsely triggering HALT_NON10M) ---
        if bal_pre is not None and bal_pre < float(_stake):
            if _use_cached_bal:
                try:
                    bal_pre = futures_usdt_wallet_balance()
                    with self._bal_lock:
                        self._bal_cache["bal"] = bal_pre
                        self._bal_cache["ts"] = time.time()
                except Exception:  # noqa: BLE001
                    pass
            if bal_pre is not None and bal_pre < float(_stake):
                self.counters["skips"] += 1
                self.counters["insufficient_balance"] = (
                    self.counters.get("insufficient_balance", 0) + 1)
                self.journal(dict(base, type="SKIP",
                                  reason="insufficient_balance",
                                  bal_pre=round(bal_pre, 2),
                                  stake_u=_stake))
                log(f"{coin} {play}: SKIP (insufficient balance "
                    f"{bal_pre:.2f}U < {_stake}U) bar={trig_idx}")
                if getattr(self, "notifier", None) is not None:
                    self.notifier.notify_async(
                        subject=f"下单余额不足提醒（当前 {bal_pre:.2f}U < 需 {_stake}U）",
                        body_text=(
                            f"检测到合约账户可用余额不足，已安全跳过本次下单（不会触发系统锁死）。\n\n"
                            f"- 策略：{coin} {play} ({H}m {'看涨' if direction > 0 else '看跌'})\n"
                            f"- 所需注额：{_stake} U（半仓触发：{'是' if _half_stake else '否'}）\n"
                            f"- 当前余额：{bal_pre:.2f} U\n"
                            f"- 提示：等待在途订单结算回款或补充保证金后将自动恢复下单。"
                        ),
                        cooldown_key="insufficient_balance",
                        cooldown_sec=1800,
                        log_fn=log,
                    )
                return False
        # --- live send (single attempt, never retried) ---
        try:
            status, raw, parsed, sent_body = self.client.place(
                coin, direction, inc, pr_str,
                amount_str=fmt_stake(_stake))
        except TokenMissing:
            self.counters["send_failed"] += 1
            self.journal(dict(base, type="ORDER_FAILED",
                              reason="TOKEN_MISSING"))
            log(f"{coin} {play}: ORDER_FAILED TOKEN_MISSING (armed but no token)")
            self.settled_keys.add(key)
            return False
        except AuthFailed as e:
            self._expire_token(f"client auth failure: {e}")
            self.counters["send_failed"] += 1
            self.journal(dict(base, type="ORDER_FAILED",
                              reason="AUTH_FAILED", detail=str(e)))
            self.settled_keys.add(key)
            return False
        except Exception as e:  # noqa: BLE001 - network etc: stop this order
            self.counters["send_failed"] += 1
            self.journal(dict(base, type="ORDER_FAILED",
                              reason="EXCEPTION",
                              detail=f"{type(e).__name__}: {e}"))
            log(f"{coin} {play}: ORDER_FAILED exception {type(e).__name__}")
            self.settled_keys.add(key)
            self._halt_non10m(H, f"send exception {type(e).__name__}")
            return False
        self.journal(dict(base, type="ORDER_RESPONSE", http_status=status,
                          request_body=sent_body, response_raw=raw))
        resp_ms = int(time.time() * 1000)
        order["resp_ms"] = resp_ms
        if response_auth_like(status, raw, parsed):
            self._expire_token(f"auth-like response HTTP {status}")
            self.counters["send_failed"] += 1
            self.settled_keys.add(key)
            return False
        if not response_success(parsed):
            self.counters["send_failed"] += 1
            self.journal(dict(base, type="ORDER_REJECTED",
                              http_status=status))
            log(f"{coin} {play}: ORDER_REJECTED HTTP {status} (see journal)")
            self.settled_keys.add(key)
            if isinstance(parsed, dict) and \
                    str(parsed.get("code")) == "93420018":
                # Cap rejection (guardrail fix, user order
                # 2026-11-06): Binance code 93420018 "open order
                # number has reached maximum limit" refuses THIS
                # order only - zero deduction, the tenor and the
                # send channel are fine. The failed send is already
                # counted above; NEVER disable a tenor, NEVER halt.
                # (On 2026-11-05 this code was misread as a tenor
                # abnormality twice: DISABLE_60M at 12:41Z and the
                # HALT_NON10M full stop at 14:56Z.)
                self.journal(dict(base, type="ORDER_CAP_REJECTED",
                                  code="93420018",
                                  http_status=status))
                log(f"{coin} {play}: ORDER_CAP_REJECTED 93420018 "
                    f"(concurrent-order cap; send_failed only, "
                    f"no guardrail action)")
                return False
            self._halt_non10m(H, f"order rejected HTTP {status}",
                              detail=(raw or "")[:300])
            if getattr(self, "notifier", None) is not None:
                self.notifier.notify_async(
                    subject=f"下单被币安拒绝告警 ({coin} {play}, HTTP {status})",
                    body_text=(
                        f"实盘下单收到交易所拒绝响应：\n\n"
                        f"- 策略：{coin} {play} ({H}m, {_stake}U)\n"
                        f"- HTTP 状态：{status}\n"
                        f"- 原始返回：{(raw or '')[:400]}"
                    ),
                    cooldown_key=f"order_rejected_{H}",
                    cooldown_sec=900,
                    log_fn=log,
                )
            return False
        strike = find_strike(parsed)
        if strike is not None:
            order["strike"] = strike
            order["strike_src"] = "place_order_response"
        verdict = self._verify_stake_deduction(bal_pre, trig_idx, _stake)
        arb_row = None
        if self.arbiter_mode == "arbiter" and \
                self._arbiter_income_refresh(force=True):
            # Arbiter book of record: a bound income ORDER row is
            # proof of placement even when the wallet delta is
            # masked by a same-second credit (the v4_34 race).
            arb_row = self._arbiter_try_bind(_stake, resp_ms)
        if verdict == "not_deducted" and arb_row is None:
            self.counters["send_failed"] += 1
            self.counters["balance_unconfirmed"] = \
                self.counters.get("balance_unconfirmed", 0) + 1
            self.journal(dict(base, type="ORDER_NOT_PLACED",
                              reason="balance_no_stake_deduction",
                              note="API returned success but the "
                                   "wallet never dropped by the "
                                   "stake; booked as never placed - "
                                   "no concurrency slot, no "
                                   "settlement wait (balance is "
                                   "truth, user order 2026-11-05)"))
            log(f"{coin} {play}: ORDER_NOT_PLACED (API success, no "
                f"stake deduction in wallet) bar={trig_idx}")
            self._arbiter_after_response(base, None, False, resp_ms)
            self.settled_keys.add(key)
            return False
        if verdict == "masked":
            self.journal(dict(base, type="ORDER_PLACED_MASKED",
                              note="stake deduction not directly "
                                   "visible; a concurrent settlement "
                                   "credit can mask it - booked as "
                                   "placed, recon flow model "
                                   "remains the backstop"))
        elif verdict == "unchecked":
            self.journal(dict(base, type="ORDER_PLACED_UNCHECKED",
                              note="pre-send balance read "
                                   "unavailable; booked on the API "
                                   "response alone"))
        self.day["placed_live"] += 1
        self.counters["sent_orders"] += 1
        if _dyn is not None:
            _dyn.on_live_order_placed(
                latency_ms=base.get("latency_ms"), half_stake=_half_stake)
        self.recon["flows"].append(
            {"key": key, "kind": "stake", "amount": -float(_stake),
             "ts": time.time()})  # stake leaves the wallet at placement
        self.pending.append(order)
        self._last_live_order_event_ts = time.time()
        log(f"{coin} {play}: ORDER_SENT bar={trig_idx} strike={order['strike']} "
            f"src={order['strike_src']}")
        if arb_row is not None:
            self.journal(dict(base, type="ORDER_PLACED_ARBITER",
                              trade_id=arb_row["trade_id"],
                              note="the balance check said "
                                   "not_deducted but the income "
                                   "ORDER row binds; booked as "
                                   "placed on the arbiter book "
                                   "(arbiter_mode=arbiter)"))
        self._arbiter_after_response(base, order, True, resp_ms,
                                     row=arb_row)
        return True

    # ---------- income arbiter (installed 2026-11-07) ----------
    def _arbiter_refresh_mode(self):
        """Re-read config.json "arbiter_mode" (the rollback
        switch); journal + log on change."""
        mode, note = _load_arbiter_mode()
        if mode != self.arbiter_mode:
            old = self.arbiter_mode
            self.arbiter_mode = mode
            self.arbiter_mode_note = note
            self.journal({"type": "ARBITER_MODE", "from": old,
                          "to": mode, "note": note})
            log(f"arbiter mode {old} -> {mode} ({note})")
        return self.arbiter_mode

    def _arbiter_income_refresh(self, force=False):
        """Refresh the hot-path income cache (ORDER rows + PAYOUT
        rows by tradeId, trailing 6h). Returns True when the cache
        is usable. A failure is an income-down episode: journaled
        once, hooks degrade to the native path, never a halt."""
        now_ms = int(time.time() * 1000)
        if not force and self._inc_cache["ok"] and \
                now_ms - self._inc_cache["fetched_ms"] < \
                ARBITER_INCOME_REFRESH_SEC * 1000:
            return True
        try:
            start = now_ms - ARBITER_INCOME_LOOKBACK_MS
            raw_o = signed_income_rows("EVENT_CONTRACTS_ORDER", start)
            raw_p = signed_income_rows("EVENT_CONTRACTS_PAYOUT", start)
        except Exception as e:  # noqa: BLE001
            if not self._arb_down:
                self._arb_down = True
                self.counters["arbiter_fallbacks"] = \
                    self.counters.get("arbiter_fallbacks", 0) + 1
                self.journal({"type": "ARBITER_FALLBACK",
                              "detail": f"{type(e).__name__}: {e}",
                              "note": "income unreachable; the "
                                      "native balance path remains "
                                      "effective, sending continues"})
                log(f"arbiter: income fetch failed "
                    f"({type(e).__name__}); native fallback")
            return False
        orders = sorted(
            ({"time": int(r["time"]), "income": float(r["income"]),
              "trade_id": str(r.get("tradeId"))}
             for r in raw_o if float(r["income"]) < 0),
            key=lambda x: x["time"])
        payouts = {}
        for r in raw_p:
            payouts[str(r.get("tradeId"))] = {
                "time": int(r["time"]), "income": float(r["income"])}
        self._inc_cache = {"order": orders, "payout": payouts,
                           "fetched_ms": now_ms, "ok": True}
        if self._arb_down:
            self._arb_down = False
            self.journal({"type": "ARBITER_RECOVERED",
                          "note": "income reachable again"})
            log("arbiter: income reachable again")
        return True

    def _arbiter_claimed_tids(self):
        tids = set()
        for p in self.pending:
            if p.get("arb_trade_id"):
                tids.add(p["arb_trade_id"])
        for w in self.arbiter_watch.values():
            if w.get("trade_id"):
                tids.add(w["trade_id"])
        return tids

    def _arbiter_try_bind(self, stake, resp_ms):
        return arbiter_match_order_row(
            self._inc_cache["order"], float(stake), resp_ms,
            self._arbiter_claimed_tids())

    def _arbiter_register_bind(self, base, order, placed, row, late):
        """Record a successful tradeId bind: stamp the pending
        order (slot release = Binance processed second + tenor + 10s lag),
        journal ARBITER_BIND, and - when the native book denied
        an order the ledger proves was placed - the RACE_MISBOOK
        divergence (the v4_34 class)."""
        tid = row["trade_id"]
        if order is not None:
            order["arb_trade_id"] = tid
            order["arb_order_ms"] = row["time"]
            order["arb_release_ms"] = row["time"] + \
                int(base["H"]) * MIN_MS + ARBITER_RELEASE_LAG_MS
        self.counters["arbiter_bound"] = \
            self.counters.get("arbiter_bound", 0) + 1
        ev = dict(base)
        ev.update({"type": "ARBITER_BIND", "trade_id": tid,
                   "order_time_ms": row["time"],
                   "release_ms": row["time"] + int(base["H"]) * MIN_MS + ARBITER_RELEASE_LAG_MS,
                   "placed_native": placed, "late": late})
        self.journal(ev)
        if not placed:
            self.counters["arbiter_divergences"] = \
                self.counters.get("arbiter_divergences", 0) + 1
            ev = dict(base)
            ev.update({"type": "ARBITER_DIVERGENCE",
                       "class": "RACE_MISBOOK", "trade_id": tid,
                       "note": "engine booked ORDER_NOT_PLACED by "
                               "wallet delta; income proves the "
                               "stake was deducted (same-second "
                               "race class, cf. v4_34)"})
            self.journal(ev)
            log(f"{base['coin']} {base['play']}: ARBITER_DIVERGENCE "
                f"RACE_MISBOOK trade_id={tid} (native said not "
                f"placed, income says placed)")

    def _arbiter_after_response(self, base, order, placed, resp_ms,
                                row=None):
        """Post-response arbiter hook (live sends only). In dual
        mode the native verdict already stands and this computes
        the arbiter book entry; unbound orders go to the watch
        list and resolve in _arbiter_tick."""
        if self.arbiter_mode == "off":
            return
        if row is None and self._arbiter_income_refresh(force=True):
            row = self._arbiter_try_bind(base["stake_u"], resp_ms)
        if row is not None:
            self._arbiter_register_bind(base, order, placed, row,
                                        late=False)
        else:
            self.arbiter_watch[base["signal_id"]] = {
                "kind": "bind", "key": base["signal_id"],
                "play": base["play"], "coin": base["coin"],
                "H": base["H"], "stake": float(base["stake_u"]),
                "resp_ms": resp_ms, "placed": placed,
                "trade_id": None, "created": time.time()}

    def _arbiter_verdict_now(self, trade_id, order_ms, H, stake):
        """Arbiter win/loss verdict from the income cache, or None
        while the bet is still open / the payout row may still
        land (600s grace after expiry - the shadow-arbiter rule)."""
        if not trade_id:
            return None
        pay = self._inc_cache["payout"].get(trade_id)
        if pay:
            result, pnl = arbiter_payout_verdict(pay["income"],
                                                 float(stake))
            return {"result": result, "pnl_u": pnl,
                    "payout_time_ms": pay["time"],
                    "payout_income": pay["income"]}
        if order_ms and int(time.time() * 1000) > \
                order_ms + int(H) * MIN_MS + ARBITER_GRACE_SEC * 1000:
            return {"result": "lose", "pnl_u": -float(stake),
                    "payout_time_ms": None, "payout_income": None}
        return None

    def _arbiter_record_verdict(self, key, play, coin, tid, verdict,
                                native_result, native_pnl, late):
        self._arb_verdicts[key] = {
            "result": verdict["result"], "pnl_u": verdict["pnl_u"],
            "trade_id": tid}
        agree = (verdict["result"] == native_result and
                 abs(verdict["pnl_u"] - float(native_pnl)) <= 0.011)
        self.counters["arbiter_settles"] = \
            self.counters.get("arbiter_settles", 0) + 1
        self.journal({"type": "ARBITER_SETTLE", "signal_id": key,
                      "play": play, "coin": coin, "trade_id": tid,
                      "arb_result": verdict["result"],
                      "arb_pnl_u": verdict["pnl_u"],
                      "payout_time_ms": verdict["payout_time_ms"],
                      "native_result": native_result,
                      "native_pnl_u": native_pnl,
                      "agree": agree, "late": late,
                      "mode": self.arbiter_mode})
        acc = self._arb_recon_acc
        acc["n"] += 1
        acc["native"] += float(native_pnl)
        acc["arbiter"] += verdict["pnl_u"]
        if not agree:
            acc["div"] += 1
            self.counters["arbiter_divergences"] = \
                self.counters.get("arbiter_divergences", 0) + 1
            self.journal({"type": "ARBITER_DIVERGENCE",
                          "signal_id": key, "trade_id": tid,
                          "class": "VERDICT_DIFF",
                          "note": f"engine booked {native_result} "
                                  f"{float(native_pnl):+.2f}U; "
                                  f"income says {verdict['result']} "
                                  f"{verdict['pnl_u']:+.2f}U"})
            log(f"{coin} {play}: ARBITER_DIVERGENCE VERDICT_DIFF "
                f"native={native_result} arbiter={verdict['result']}")

    def _arbiter_settle_decide(self, order, native_result,
                               native_pnl):
        """Settlement hook shared by all three settle paths. Dual
        mode: returns the native verdict unchanged and journals
        the arbiter verdict alongside it (or defers it to the
        watch list). Arbiter mode: the payout-row verdict becomes
        the booked one. Dry orders never reach the arbiter."""
        if self.arbiter_mode == "off" or order["mode"] != "live":
            return native_result, native_pnl
        key = order["key"]
        stake = stake_for_order(order)
        tid = order.get("arb_trade_id")
        verdict = None
        if tid and self._arbiter_income_refresh():
            verdict = self._arbiter_verdict_now(
                tid, order.get("arb_order_ms"), order["H"], stake)
        if verdict is None:
            self.arbiter_watch[key] = {
                "kind": "verdict", "key": key,
                "play": order["play"], "coin": order["coin"],
                "H": order["H"], "stake": stake,
                "resp_ms": order.get("resp_ms"), "trade_id": tid,
                "order_ms": order.get("arb_order_ms"),
                "native_result": native_result,
                "native_pnl": native_pnl, "created": time.time()}
            return native_result, native_pnl
        self._arbiter_record_verdict(key, order["play"],
                                     order["coin"], tid, verdict,
                                     native_result, native_pnl,
                                     late=False)
        if self.arbiter_mode == "arbiter":
            return verdict["result"], verdict["pnl_u"]
        return native_result, native_pnl

    def _arbiter_tick(self):
        """Per-loop arbiter maintenance: mode re-read (the
        rollback switch), watch resolution (late binds + deferred
        verdicts), per-trade recon flush. Fully exception-shielded:
        the arbiter can never break the trading loop."""
        try:
            if self._arbiter_refresh_mode() == "off":
                return
            if self.arbiter_watch and \
                    self._arbiter_income_refresh():
                now = time.time()
                for key in list(self.arbiter_watch):
                    w = self.arbiter_watch.get(key)
                    if w is None:
                        continue
                    if w["kind"] == "bind":
                        row = self._arbiter_try_bind(
                            w["stake"], w["resp_ms"])
                        if row is not None:
                            order = next(
                                (p for p in self.pending
                                 if p["key"] == key), None)
                            base = {"signal_id": key,
                                    "play": w["play"],
                                    "coin": w["coin"], "H": w["H"],
                                    "stake_u": w["stake"]}
                            self._arbiter_register_bind(
                                base, order, w["placed"], row,
                                late=True)
                            del self.arbiter_watch[key]
                        elif now - w["created"] > \
                                ARBITER_WATCH_TTL_SEC:
                            self.journal({
                                "type": "ARBITER_BIND_FAILED",
                                "signal_id": key,
                                "placed_native": w["placed"],
                                "note": "no income ORDER row bound "
                                        "within TTL"})
                            if w["placed"]:
                                self.counters[
                                    "arbiter_divergences"] = \
                                    self.counters.get(
                                        "arbiter_divergences",
                                        0) + 1
                                self.journal({
                                    "type": "ARBITER_DIVERGENCE",
                                    "signal_id": key,
                                    "class": "MISSING_INCOME",
                                    "note": "engine acknowledges "
                                            "this bet but no "
                                            "income ORDER row ever "
                                            "bound"})
                            del self.arbiter_watch[key]
                    elif w["kind"] == "verdict":
                        if not w.get("trade_id") and \
                                w.get("resp_ms"):
                            row = self._arbiter_try_bind(
                                w["stake"], w["resp_ms"])
                            if row is not None:
                                w["trade_id"] = row["trade_id"]
                                w["order_ms"] = row["time"]
                        v = self._arbiter_verdict_now(
                            w.get("trade_id"), w.get("order_ms"),
                            w["H"], w["stake"])
                        if v is not None:
                            self._arbiter_record_verdict(
                                key, w["play"], w["coin"],
                                w["trade_id"], v,
                                w["native_result"],
                                w["native_pnl"], late=True)
                            del self.arbiter_watch[key]
                        elif now - w["created"] > \
                                ARBITER_WATCH_TTL_SEC + \
                                ARBITER_GRACE_SEC:
                            self.journal({
                                "type": "ARBITER_VERDICT_UNRESOLVED",
                                "signal_id": key,
                                "note": "no payout row and no "
                                        "bind past grace + TTL; "
                                        "arbiter verdict "
                                        "abandoned, the native "
                                        "book stands"})
                            del self.arbiter_watch[key]
            # per-trade recon (the arbiter leg of reconciliation):
            # flush accumulated verdict comparisons at most once
            # a minute; in dual mode this is an audit trail only -
            # the balance recon above stays effective.
            acc = self._arb_recon_acc
            if acc["n"] and time.time() - self._arb_recon_last >= 60:
                self._arb_recon_last = time.time()
                self.journal({"type": "ARBITER_RECON",
                              "n_checked": acc["n"],
                              "native_pnl_u": round(acc["native"], 4),
                              "arbiter_pnl_u": round(acc["arbiter"], 4),
                              "delta_u": round(acc["arbiter"] -
                                               acc["native"], 4),
                              "divergences": acc["div"],
                              "mode": self.arbiter_mode})
                self._arb_recon_acc = {"n": 0, "native": 0.0,
                                       "arbiter": 0.0, "div": 0}
        except Exception as e:  # noqa: BLE001 - arbiter never breaks loop
            log(f"arbiter tick error: {type(e).__name__}: {e}")

    def _verify_stake_deduction(self, bal_pre, trig_idx, stake_u=None):
        """Balance proof of placement (user order 2026-11-05 06:36
        CST). Returns:
          confirmed    - the wallet dropped by ~the stake after the
                         success response: the order really exists;
          masked       - no clean drop visible, but live orders that
                         matured by this bar could have landed win
                         credits inside the check window and hidden
                         the deduction; booked as placed, with the
                         recon flow model as backstop;
          not_deducted - no drop and nothing to mask it: the order
                         never really existed, whatever the API said;
          unchecked    - no pre-send balance to compare against."""
        if bal_pre is None:
            return "unchecked"
        need = (float(stake_u) if stake_u is not None else float(STAKE_U)) - RECON_TOL_U
        bal_now = bal_pre
        for i in range(PLACE_VERIFY_READS):
            if i:
                time.sleep(PLACE_VERIFY_SLEEP_SEC)
            try:
                bal_now = futures_usdt_wallet_balance()
            except Exception:  # noqa: BLE001
                continue
            if bal_pre - bal_now >= need:
                return "confirmed"
        masked_max = 0.0
        for p in self.pending:
            if p["mode"] == "live" and p["settle_idx"] <= trig_idx:
                masked_max += stake_for_order(p) * (1.0 + p.get("payout", 0.85))
        if bal_pre - bal_now + masked_max >= need:
            return "masked"
        return "not_deducted"

    def _disabled_cells(self):
        """User-ordered per-cell stop (2026-11-15): plays listed one
        per line in the DISABLE_CELLS marker file are dropped from
        assembly exactly like disabled-60m cells - they never
        conflict-skip, dup-skip or cap-count the others. Hot-read
        (mtime-cached): editing the file takes effect without a
        restart; deleting it restores every cell."""
        try:
            mt = os.path.getmtime(DISABLE_CELLS_PATH)
        except OSError:
            return ()
        cache = getattr(self, "_dc_cache", None)
        if cache is not None and cache[0] == mt:
            return cache[1]
        try:
            with open(DISABLE_CELLS_PATH, encoding="utf-8") as f:
                cells = tuple(sorted(
                    {ln.strip() for ln in f
                     if ln.strip() and not ln.startswith("#")}))
        except OSError:
            cells = ()
        self._dc_cache = (mt, cells)
        return cells

    def _60m_disabled(self):
        """Runtime 60m kill-switch (user order 2026-11-05): True
        while the persistent DISABLE_60M marker exists. The marker
        is written by _disable_60m after a 60m send abnormality,
        survives restarts, and only a human removes it. Checked at
        startup, at every assembly flush and before every send."""
        return self._marker(DISABLE_60M_PATH)

    def _disable_60m(self, why, detail=None):
        """Guardrail downgrade for the 60m tenor ONLY: a 60m send
        abnormality disables all 60m cells at runtime (persistent
        DISABLE_60M marker + a TENOR_60M_DISABLED journal event
        carrying the rejection evidence) and lets 10m/30m continue
        - no HALT. Deliberately narrow: 30m abnormalities keep the
        standing _halt_non10m full stop below, 10m keeps its
        per-order stop, token/recon guardrails are untouched."""
        if self._marker(DISABLE_60M_PATH):
            return
        reason = (f"60m tenor order abnormal ({why}) - all 60m "
                  f"cells disabled until manual review; 10m/30m "
                  f"unaffected")
        self._write_marker(DISABLE_60M_PATH, reason)
        ev = {"type": "TENOR_60M_DISABLED", "reason": reason}
        if detail:
            ev["detail"] = detail
        self.journal(ev)
        log("TENOR_60M_DISABLED: " + reason)
        if getattr(self, "notifier", None) is not None:
            self.notifier.notify_async(
                subject="告警：60分钟周期已被自动暂停 (DISABLE_60M)",
                body_text=f"{reason}\n\n详情：{detail or '无'}",
                cooldown_key="disable_60m",
                cooldown_sec=1800,
                log_fn=log,
            )

    def _halt_non10m(self, H, why, detail=None):
        """Deployment rule (2026-11-04, generalized for v3): the
        non-10m tenors' timeIncrements values ("THIRTY_MINUTE",
        "SIXTY_MINUTE") are UNVERIFIED - inferred from the TEN_MINUTE
        naming pattern, never observed on the wire - so ANY abnormal
        outcome on a 30m or 60m send stops ALL sending at once (HALT)
        for human review - no trial and error with real orders.
        No-op for 10m orders (their failure handling is the standing
        per-order stop). This is v2's _halt_60m with the guard widened
        from H==60 to every non-10m tenor, as the v3 build order
        specifies.

        Downgrade (user order 2026-11-05): the H==60 branch no
        longer halts - it disables the 60m tenor only (see
        _disable_60m). The full stop below now applies to H==30
        alone (30m was live-verified, so a 30m abnormality means
        a different problem and must not silently continue)."""
        if H == 60:
            self._disable_60m(why, detail)
            return
        if H == 10:
            return
        reason = f"{H}m tenor order abnormal ({why}) - all sending stopped per deployment rule"
        if not self._marker(HALT_PATH):
            self._write_marker(HALT_PATH, reason)
        self.journal({"type": "HALT_NON10M", "reason": reason})
        log("HALT_NON10M: " + reason)
        if getattr(self, "notifier", None) is not None:
            self.notifier.notify_async(
                subject="严重告警：实盘已触发全局停机 (HALT)",
                body_text=f"{reason}\n\n详情：{detail or '无'}\n请排查原因后手动删除 control/HALT 恢复。",
                cooldown_key="halt_non10m",
                cooldown_sec=1800,
                log_fn=log,
            )

    def _expire_token(self, reason):
        was_expired = self._marker(TOKEN_EXPIRED_PATH)
        if not was_expired:
            self._write_marker(TOKEN_EXPIRED_PATH, reason)
        self.journal({"type": "TOKEN_EXPIRED", "reason": reason})
        log("TOKEN_EXPIRED: " + reason + " - sending stopped, no retries")
        if not was_expired:
            # On Linux VPS with session/auto_relogin_qr.sh, automatically capture a fresh
            # login QR code and email it to the owner; otherwise send plain expiry alert.
            _auto_qr = os.path.join(BASE, "session", "auto_relogin_qr.sh")
            if os.name == "posix" and os.path.isfile(_auto_qr):
                try:
                    import subprocess
                    _cmd = (["systemd-run", "--unit=binance-relogin-qr",
                             "--collect", "--no-block", "bash", _auto_qr,
                             f"engine_token_expired:{reason}"]
                            if os.path.exists("/usr/bin/systemd-run")
                            else ["bash", _auto_qr,
                                  f"engine_token_expired:{reason}"])
                    subprocess.Popen(
                        _cmd,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        start_new_session=True,
                    )
                    log("TOKEN_EXPIRED: launched session/auto_relogin_qr.sh to email fresh QR code")
                    return
                except Exception as _qe:  # noqa: BLE001
                    log(f"TOKEN_EXPIRED: auto_relogin_qr.sh launch failed ({_qe})")
            if getattr(self, "notifier", None) is not None:
                self.notifier.notify_async(
                    subject="紧急：币安登录会话已失效，实盘已暂停 (TOKEN_EXPIRED)",
                    body_text=(
                        f"下单接口返回鉴权失效，引擎已写入 control/TOKEN_EXPIRED 安全停发。\n\n"
                        f"- 原因：{reason}\n"
                        f"- 处理：请在服务器运行 session/qr_login.mjs 扫码重登。"
                    ),
                    cooldown_key="token_expired",
                    cooldown_sec=600,
                    log_fn=log,
                )

    # ---------- settlement (self-booked, public index price) ----------
    def settle_ready(self, cs):
        self._v5_settle_d(cs)
        self._v51_settle_u(cs)
        still = []
        settled_live = []
        for order in self.pending:
            if order["coin"] != cs.coin:
                continue
            if order.get("paper_sim"):
                still.append(order)
                continue
            if "d_esec" in order or "u_esec" in order:
                still.append(order)
                continue
            b = cs.bars.get(order["settle_idx"])
            if b is None:
                still.append(order)
                continue
            settle_c = b[3]
            # Settlement caliber = Binance's actual settlement (user
            # order 2026-11-04): exact comparison of the expiry index
            # price vs the strike, NO tie band - real money flows have
            # no band (win credits stake x (1+payout), lose 0), so a
            # banded self-settlement would systematically disagree
            # with the wallet on near-tie orders. Win iff the expiry
            # price is strictly in the bet's direction; an exact price
            # equality is the only tie (stake refunded).
            signed = order["dir"] * (settle_c - order["strike"])
            mv = settle_c / order["strike"] - 1.0
            ostake = stake_for_order(order)
            win_pnl = round(order.get("payout", 0.8) * ostake, 2)
            if signed > 0:
                result, pnl = "win", win_pnl
            elif signed == 0:
                result, pnl = "tie", 0.0
            else:
                result, pnl = "lose", -ostake
            if order["mode"] == "live" and self.arbiter_mode != "off":
                result, pnl = self._arbiter_settle_decide(
                    order, result, pnl)
            rec = {"type": "SETTLE",
                   "signal_id": order["key"], "play": order["play"],
                   "coin": order["coin"], "mode": order["mode"],
                   "H": order["H"],
                   "payout_ratio": PLAY_INFO[order["play"]][2],
                   "trig_utc": datetime.fromtimestamp(order["trig_idx"] * MIN_MS / 1000, timezone.utc).isoformat(),
                   "settle_utc": datetime.fromtimestamp(order["settle_idx"] * MIN_MS / 1000, timezone.utc).isoformat(),
                   "dir": "up" if order["dir"] > 0 else "dn",
                   "side": order["side"], "strike": order["strike"],
                   "strike_src": order["strike_src"], "settle": settle_c,
                   "result": result, "pnl_u": pnl,
                   "signed_ret_pct": round(signed * 100, 5)}
            if "samebar" in order:
                rec["samebar"] = order["samebar"]
            self.journal(rec)
            self.settled_keys.add(order["key"])
            self.counters["settles"] += 1
            if order["mode"] == "live":
                self.day["realized_live"] += pnl
                self.recon["pending"].append(
                    {"key": order["key"], "pnl": pnl, "ts": time.time()})
                self.recon["pending_predicted"] += pnl
                # wallet credit at settlement = pnl + the
                # order's own stake (S1-tiered since 2026-11-06)
                self.recon["flows"].append(
                    {"key": order["key"], "kind": "settle",
                     "amount": pnl + ostake, "ts": time.time(),
                     "result": result,
                     "signed_ret_pct": rec["signed_ret_pct"]})
            else:
                self.day["realized_dry"] += pnl
            self._v5_tally("settle", order, pnl)
            log(f"{order['coin']} {order['play']}: SETTLE[{order['mode']}] "
                f"{result} pnl={pnl:+.1f}U strike={order['strike']:.4f} "
                f"settle={settle_c:.4f}")
            if order["mode"] == "live":
                settled_live.append((result, pnl))
        others = [p for p in self.pending if p["coin"] != cs.coin]
        self.pending = others + still
        if settled_live:
            self._last_live_order_event_ts = time.time()
            for _res, _pnl in settled_live:
                self.check_daily_loss_halt()
                if getattr(self, "dyn", None) is not None:
                    _eq_now = self._live_equity_u()
                    self.dyn.on_live_settle(
                        _res, _pnl, equity_u=_eq_now,
                        journal_fn=self.journal, log_fn=log)
                    if _eq_now is not None:
                        self.dyn.update_equity_ladder(
                            _eq_now, journal_fn=self.journal, log_fn=log)

    # ---------- ingest ----------
    def _ingest(self, cs, open_ms, ohlc, write_csv, count_gaps):
        idx = open_ms // MIN_MS
        if cs.last_closed_idx is not None and idx <= cs.last_closed_idx:
            return
        for w in cs.windows:
            if not w["decided"] and w["start"] <= idx <= w["end"]:
                self.eval_window_bar(cs, w, idx, ohlc)
        self.append_bar(cs, open_ms, ohlc, write_csv)
        ended = [w for w in cs.windows if idx >= w["end"]]
        for w in ended:
            if not w["decided"] and count_gaps \
                    and not self.span_present(cs, w["start"], w["end"]):
                self.counters["data_gaps"] += 1
        cs.windows = [w for w in cs.windows if idx < w["end"]]
        self.fbk_closed_bar(cs, idx, ohlc)
        if idx % MARK_MIN == 0:
            # volume baseline BEFORE the mark step: v3's mark-time
            # triggers (vsBrkR/vsClxR) read vol_base at the mark
            # itself (v2 only needed it by flush time). Idempotent -
            # the call below still runs for non-mark minutes.
            self.advance_vol_marks(cs, idx)
            self.mark_step(cs, idx)
        self.advance_vol_marks(cs, idx)
        self.eval_clx(cs, idx)
        if cs.coin == "BTCUSDT":
            self.eval_gx15(cs, idx, ohlc)
            self.eval_axb(cs, idx)
            self.eval_agehi(cs, idx)
        if cs.coin == "ETHUSDT":
            self.eval_ax(cs, idx)
            self.eval_divstoch(cs, idx)
            self.eval_wknd(cs, idx)
        if _GUEST_PLAYS_LIVE:
            self.eval_v65_guests(cs, idx)
        self.settle_ready(cs)
        if getattr(self, "dyn", None) is not None \
                and not getattr(self, "_bootstrap_active", False):
            _v60_cl = self._vol60(cs.coin, idx)
            self.dyn.record_vol60(cs.coin, idx, (idx + 1) * 60, _v60_cl)
            self.dyn.settle_shadow(cs.coin, idx, ohlc[3], now_sec=(idx + 1) * 60)
            self.dyn.on_minute_tick(journal_fn=self.journal, log_fn=log)
            if self.dyn.wants_minute_equity():
                # pct_airbag: sample equity every closed minute so the
                # rolling N-day floor sees intraday dips, not only settles.
                _eq_min = self._live_equity_u()
                if _eq_min is not None:
                    self.dyn.update_equity_ladder(
                        _eq_min, journal_fn=self.journal, log_fn=log)
        self._maybe_flush()

    def ingest_closed_bar(self, cs, open_ms, ohlc):
        self._ingest(cs, open_ms, ohlc, write_csv=True, count_gaps=True)

    def replay_csv(self, cs):
        last_idx = None
        with open(cs.csv_path) as f:
            r = csv.reader(f)
            next(r)
            for row in r:
                open_ms = int(row[0])
                ohlc = (float(row[1]), float(row[2]), float(row[3]), float(row[4]))
                self._ingest(cs, open_ms, ohlc, write_csv=False, count_gaps=False)
                last_idx = open_ms // MIN_MS
        sn = cs.snap.get(cs.last_mark, {})
        n_pend = sum(len(p["up"]) + len(p["dn"])
                     for p in cs.fbk_pend.values())
        log(f"{cs.coin}: replay done, last_idx={last_idx}, "
            f"n5={len(cs.d5)} n15={len(cs.d15)} n20={len(cs.d20)} "
            f"n25={len(cs.d25)} nrv={len(cs.drv)} q90_20={sn.get('q90_20')} "
            f"q975_5={sn.get('q975_5')} q975_15={sn.get('q975_15')} "
            f"vol_base={cs.vol_base} fbk_pend={n_pend}")

    # ---------- main ----------
    def bootstrap(self):
        # --- a90 audit 2026-12-04: replay/gap-fill build state only.
        # _maybe_flush is suppressed until this method returns (see
        # _maybe_flush); the finally below guarantees the flag clears
        # even if a coin's replay raises.
        self._bootstrap_active = True
        log("bootstrap starting: replay + gap-fill build state only, "
            "flush suppressed until bootstrap done")
        try:
            self._bootstrap_inner()
        finally:
            self._bootstrap_active = False
            log("bootstrap done: flush suppression lifted, live loop "
                "takes over through the normal gates")

    def bootstrap_snap_path(self):
        return os.path.join(RUNTIME_DIR, "bootstrap_snapshot.pkl")

    def save_bootstrap_snapshot(self):
        """Atomically persist warm indicator & governor state so restarts
        resume in ~3-5s instead of re-replaying 90 days of 1m bars."""
        t0 = time.time()
        try:
            if any(cs.last_closed_idx is None for cs in self.coins.values()):
                return False
            coin_dicts = {}
            for coin, cs in self.coins.items():
                d = dict(cs.__dict__)
                for fh_k in _CS_FH_ATTRS:
                    d[fh_k] = None
                coin_dicts[coin] = d
            eng_state = {}
            for k in _SNAP_ENG_ATTRS:
                if hasattr(self, k):
                    eng_state[k] = getattr(self, k)
            payload = {
                "version": BOOTSTRAP_SNAP_VERSION,
                "saved_at": time.time(),
                "coins": coin_dicts,
                "eng": eng_state,
            }
            path = self.bootstrap_snap_path()
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp = f"{path}.tmp.{os.getpid()}"
            with open(tmp, "wb") as f:
                pickle.dump(payload, f, protocol=pickle.HIGHEST_PROTOCOL)
            os.replace(tmp, path)
            sz_mb = os.path.getsize(path) / (1024 * 1024)
            lms = {c: cs.last_closed_idx for c, cs in self.coins.items()}
            log(f"bootstrap snapshot saved -> {path} ({sz_mb:.1f} MB in "
                f"{time.time() - t0:.2f}s, last_idx={lms})")
            return True
        except Exception as e:  # noqa: BLE001
            log(f"bootstrap snapshot save failed ({type(e).__name__}: {e})")
            return False

    def try_load_bootstrap_snapshot(self):
        """Fail-closed restore of bootstrap_snapshot.pkl. Any missing/stale/
        corrupt snapshot safely falls back to full 90-day CSV replay."""
        if os.environ.get("EC_NO_SNAPSHOT") == "1":
            log("bootstrap snapshot disabled via EC_NO_SNAPSHOT=1")
            return False
        path = self.bootstrap_snap_path()
        if not os.path.exists(path):
            return False
        t0 = time.time()
        try:
            with open(path, "rb") as f:
                payload = pickle.load(f)
            if not isinstance(payload, dict) or \
                    payload.get("version") != BOOTSTRAP_SNAP_VERSION:
                log("bootstrap snapshot version mismatch; falling back to full replay")
                return False
            age = time.time() - float(payload.get("saved_at") or 0.0)
            if age < -300 or age > BOOTSTRAP_SNAP_MAX_AGE_SEC:
                log(f"bootstrap snapshot stale (age={age:.0f}s); falling back to full replay")
                return False
            coin_dicts = payload.get("coins") or {}
            if set(coin_dicts.keys()) != set(self.coins.keys()):
                log("bootstrap snapshot coin set mismatch; falling back to full replay")
                return False
            for coin, d in coin_dicts.items():
                if d.get("last_closed_idx") is None:
                    log(f"bootstrap snapshot missing last_closed_idx for {coin}; falling back")
                    return False
            for coin, d in coin_dicts.items():
                cs = self.coins[coin]
                cs.__dict__.update(d)
                for fh_k in _CS_FH_ATTRS:
                    setattr(cs, fh_k, None)
                cs.csv_path = os.path.join(DATA_DIR, f"bars_{coin}.csv")
                cs.perpvol_path = os.path.join(DATA_DIR, f"perpvol_{coin}.csv")
                cs.perptbq_path = os.path.join(DATA_DIR, f"perptbq_{coin}.csv")
                cs.oi_path = os.path.join(DATA_DIR, f"oi_{coin}.csv")
            for k, v in (payload.get("eng") or {}).items():
                if k in _SNAP_ENG_ATTRS:
                    setattr(self, k, v)
            lms = {c: cs.last_closed_idx for c, cs in self.coins.items()}
            log(f"bootstrap snapshot restored in {time.time() - t0:.2f}s "
                f"(age={age:.0f}s, last_idx={lms})")
            return True
        except Exception as e:  # noqa: BLE001
            log(f"bootstrap snapshot load failed ({type(e).__name__}: {e}); "
                f"falling back to full replay")
            return False

    def _replay_csv_incremental(self, cs):
        """Fast tail replay of bars_*.csv rows strictly newer than cs.last_closed_idx."""
        if not os.path.exists(cs.csv_path) or cs.last_closed_idx is None:
            return 0
        last_qv = max(cs.qv) if cs.qv else -1
        if os.path.exists(cs.perpvol_path):
            with open(cs.perpvol_path) as f:
                r = csv.reader(f); next(r, None)
                for row in r:
                    try:
                        idx = int(row[0]) // MIN_MS
                        if idx > last_qv:
                            cs.qv[idx] = float(row[1])
                    except (ValueError, IndexError):
                        continue
        last_tbq = max(cs.tbq) if cs.tbq else -1
        if os.path.exists(cs.perptbq_path):
            with open(cs.perptbq_path) as f:
                r = csv.reader(f); next(r, None)
                for row in r:
                    try:
                        idx = int(row[0]) // MIN_MS
                        if idx > last_tbq:
                            cs.tbq[idx] = float(row[1])
                    except (ValueError, IndexError):
                        continue
        if cs.coin == "BTCUSDT" and os.path.exists(cs.oi_path):
            last_oi = cs.oi_keys[-1] if cs.oi_keys else -1
            with open(cs.oi_path) as f:
                r = csv.reader(f); next(r, None)
                for row in r:
                    try:
                        idx = int(row[0]) // MIN_MS
                        if idx > last_oi:
                            if idx not in cs.oi:
                                bisect.insort(cs.oi_keys, idx)
                            cs.oi[idx] = float(row[1])
                    except (ValueError, IndexError):
                        continue
        base_idx = cs.last_closed_idx
        replayed = 0
        with open(cs.csv_path) as f:
            r = csv.reader(f); next(r, None)
            for row in r:
                try:
                    open_ms = int(row[0])
                except (ValueError, IndexError):
                    continue
                if open_ms // MIN_MS <= base_idx:
                    continue
                ohlc = (float(row[1]), float(row[2]), float(row[3]), float(row[4]))
                self._ingest(cs, open_ms, ohlc, write_csv=False, count_gaps=False)
                replayed += 1
        log(f"{cs.coin}: incremental csv catchup done (+{replayed} bars, "
            f"last_idx={cs.last_closed_idx})")
        return replayed

    def _bootstrap_inner(self):
        restored = self.try_load_bootstrap_snapshot()
        if restored:
            for cs in self.coins.values():
                if not os.path.exists(cs.csv_path):
                    self.build_bars_from_seed(cs)
                cs.csv_fh = open(cs.csv_path, "a")
                cs.perpvol_fh = open(cs.perpvol_path, "a")
                cs.perptbq_fh = open(cs.perptbq_path, "a")
                if cs.coin == "BTCUSDT":
                    if not os.path.exists(cs.oi_path):
                        with open(cs.oi_path, "w") as f:
                            f.write("ts_ms,oi_value\n")
                    cs.oi_fh = open(cs.oi_path, "a")
                self._replay_csv_incremental(cs)
                self.gap_fill(cs)
                if cs.last_closed_idx is not None:
                    cut = cs.last_closed_idx - 45 * 1440
                    for k in [k for k in cs.qv if k < cut]:
                        del cs.qv[k]
                    for k in [k for k in cs.tbq if k < cut]:
                        del cs.tbq[k]
        else:
            for cs in self.coins.values():
                if not os.path.exists(cs.csv_path):
                    self.build_bars_from_seed(cs)
                cs.csv_fh = open(cs.csv_path, "a")
                # v3: perp volume is an input on BOTH coins (BTC trap
                # bands, vsBrkR/vsClxR, BTC ax_state vratio)
                self.ensure_perpvol_history(cs)
                cs.perpvol_fh = open(cs.perpvol_path, "a")
                self.ensure_perptbq_history(cs)
                cs.perptbq_fh = open(cs.perptbq_path, "a")
                if cs.coin == "BTCUSDT":
                    self.load_oi(cs)
                    if not os.path.exists(cs.oi_path):
                        with open(cs.oi_path, "w") as f:
                            f.write("ts_ms,oi_value\n")
                    cs.oi_fh = open(cs.oi_path, "a")
                self.replay_csv(cs)
                self.gap_fill(cs)
                if cs.last_closed_idx is not None:
                    cut = cs.last_closed_idx - 45 * 1440
                    for k in [k for k in cs.qv if k < cut]:
                        del cs.qv[k]
                    for k in [k for k in cs.tbq if k < cut]:
                        del cs.tbq[k]
        if self.armed() and not self.recon.get("pending") and not self.recon.get("flows"):
            self.recon_snapshot("startup")
        if self._60m_disabled():
            log("DISABLE_60M marker present at startup: 60m cells "
                "disabled, 10m/30m live (only a human removes "
                "the marker to re-enable 60m)")
        self.save_state()

    def cleanup_journals(self):
        cutoff = time.time() - LOG_KEEP_DAYS * 86400
        for fn in glob.glob(os.path.join(self.journal_dir, "journal-*.jsonl")):
            if os.path.getmtime(fn) < cutoff:
                os.remove(fn)
                log(f"removed old journal {fn}")

    def poll_once(self):
        now_ms = int(time.time() * 1000)
        # Perp volume FIRST (both coins in v3): volume marks advance
        # during index-bar ingest, so the just-closed minutes' quote
        # volume must already be booked when the trap / volume
        # triggers read it at the mark and at the flush.
        for cs in self.coins.values():
            for row in fetch_perp_klines(cs.coin, 6):
                open_ms = int(row[0])
                if open_ms + MIN_MS <= now_ms:
                    self.ingest_perp_bar(cs, open_ms, float(row[7]),
                                         float(row[4]))
                    self.ingest_perp_tbq(cs, open_ms, float(row[10]))
        # BTC open interest (oiF input): 5m metrics points; a failed
        # fetch only degrades oiF, never the index loop.
        try:
            btc = self.coins["BTCUSDT"]
            for ts_ms, val in fetch_oi_hist(btc.coin, 12):
                if ts_ms + 5 * MIN_MS <= now_ms:
                    self.ingest_oi(btc, ts_ms, val)
        except Exception as e:  # noqa: BLE001
            log(f"oi fetch failed: {type(e).__name__}")
        for cs in self.coins.values():
            rows = fetch_klines(cs.coin, 6)
            self.last_fetch_ok = time.time()
            now_ms = int(time.time() * 1000)
            for row in rows:
                open_ms = int(row[0])
                ohlc = (float(row[1]), float(row[2]), float(row[3]), float(row[4]))
                idx = open_ms // MIN_MS
                if open_ms + MIN_MS <= now_ms:
                    self.ingest_closed_bar(cs, open_ms, ohlc)
                else:
                    cs.partial = (idx,) + ohlc
                    cs.partial_ts = time.time()
                    if getattr(self, "dyn", None) is not None \
                            and not getattr(self, "_bootstrap_active", False):
                        self.dyn.observe_price(cs.coin, cs.partial_ts, ohlc[3])
                    for w in cs.windows:
                        if not w["decided"] and w["start"] <= idx <= w["end"]:
                            self.eval_window_bar(cs, w, idx, ohlc)
                    self.fbk_pending_partial(cs, idx, ohlc)
        self._maybe_flush()

        # v4 shadow second-layer / L5 feeds (failures degrade only
        # the TF / L5 cells, never the minute loop)
        self.tf_live_poll()
        self._l5_poll_n += 1
        # v6.5: L5 poll every cycle. OI_CORE guest signals ARE
        # metrics-row events; the 15-cycle cadence would stale them
        # by up to ~15 min. Same single fetcher (fetch_metrics_hist),
        # no new request source.
        self.l5_live_poll()

    # ================= event-driven driver =================
    # Only the loop timing changes: poll_once above is byte-identical
    # to the audited polling build. A websocket thread watches the
    # Binance USD-M market stream (futures kline_1m closes + index
    # price kline partials). When both coins' futures klines for a
    # new minute have closed, _event_wait returns at once and the
    # next poll_once processes that minute immediately; streamed
    # index partial bars meanwhile drive the same intrabar window /
    # fbk-pending evaluation poll_once performs with REST partials.
    # If the stream is silent the wait expires after POLL_SEC and
    # the loop is exactly the legacy one; poll_once's REST fetches
    # (limit=6) backfill missed minutes, and a longer feed outage
    # still ends in the legacy "no fetch for 10 min" exit, whose
    # systemd restart re-enters through bootstrap gap_fill.
    def _ws_start(self):
        self._ws_lock = threading.Lock()
        self._ws_closed = {}           # coin -> last closed minute idx
        self._ws_idx_partial = {}      # coin -> (idx, o, h, l, c)
        self._ws_partial_applied = {}  # coin -> last applied bar tuple
        self._ws_last_msg = 0.0
        self._ws_connected = False
        self._event_drive = os.environ.get("EC_EVENT_DRIVE", "1") != "0"
        if not self._event_drive:
            log("event drive disabled (EC_EVENT_DRIVE=0); "
                "legacy 20s poll loop")
            return
        try:
            import websockets  # noqa: F401
        except Exception as e:  # noqa: BLE001
            log(f"websockets unavailable ({e}); legacy poll loop")
            self._event_drive = False
            return
        threading.Thread(target=self._ws_thread_main, daemon=True,
                         name="ws-market").start()
        log("event drive: websocket market-stream thread started")
        if _load_fast_cfg()[0]:
            threading.Thread(target=self._ws_spot1s_main, daemon=True,
                             name="ws-spot1s").start()
            log("fast path: websocket ethusdt@kline_1s thread started")
            threading.Thread(target=self._bal_cache_loop, daemon=True,
                             name="bal-cache").start()
            log("fast path: async wallet balance cache thread started")

    def _ws_spot1s_main(self):
        """Real-time ETHUSDT 1-second spot kline stream for sub-second
        TF pulse dispatch (v4_55 / v4_57)."""
        import asyncio

        async def _run():
            url = "wss://stream.binance.com:9443/ws/ethusdt@kline_1s"
            backoff = 1.0
            while True:
                try:
                    import websockets
                    async with websockets.connect(
                            url, ping_interval=20,
                            ping_timeout=20) as ws:
                        backoff = 1.0
                        log("fast path: ws spot1s connected")
                        async for raw in ws:
                            try:
                                d = json.loads(raw)
                                k = d.get("k") or {}
                                if k.get("x"):
                                    item = (
                                        "ETHUSDT",
                                        int(k["t"]) // 1000,
                                        float(k["c"]),
                                        float(k["q"]),
                                        float(k["Q"]),
                                        float(k["h"]),
                                        float(k["l"]),
                                    )
                                    with self._ws_lock:
                                        self._ws_spot1s_q.append(item)
                                        if len(self._ws_spot1s_q) > 3600:
                                            self._ws_spot1s_q.popleft()
                                    self._ws_wake.set()
                            except Exception:  # noqa: BLE001
                                pass
                except Exception as e:  # noqa: BLE001
                    log(f"fast path: ws spot1s error {type(e).__name__}: {e}")
                await asyncio.sleep(backoff)
                backoff = min(30.0, backoff * 2)

        try:
            asyncio.run(_run())
        except Exception as e:  # noqa: BLE001
            log(f"fast path: ws spot1s thread died {type(e).__name__}: {e}")

    def _ws_spot1s_drain(self):
        """Drain queued 1s spot klines on the main thread."""
        items = []
        with self._ws_lock:
            while self._ws_spot1s_q:
                items.append(self._ws_spot1s_q.popleft())
        for coin, sec, cl, qv, tbq, hi_, lo_ in items:
            self._tf_fast_ingest_sec(coin, sec, cl, qv, tbq, hi_, lo_)

    # ---------- realistic delayed-strike paper simulator ----------
    def _paper_wallet_path(self):
        return os.path.join(RUNTIME_DIR, "paper_wallet.json")

    def _paper_load_wallet(self):
        init_u = float(self._paper_cfg.get("initial_bankroll_u", 4000.0))
        path = self._paper_wallet_path()
        w = {
            "initial_u": init_u,
            "cash_u": init_u,
            "peak_eq_u": init_u,
            "min_eq_u": init_u,
            "max_dd_u": 0.0,
            "max_dd_pct": 0.0,
            "wins": 0, "losses": 0, "ties": 0,
            "staked_u": 0.0, "pnl_u": 0.0,
            "insuf_skips": 0, "cap_skips": 0,
            "drift_bps_sum": 0.0, "drift_n": 0,
            "started_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    d = json.load(f)
                if isinstance(d, dict) and "cash_u" in d:
                    w.update(d)
            except Exception as e:  # noqa: BLE001
                log(f"paper_sim: load wallet failed ({e}); starting fresh at {init_u}U")
        self._paper_wallet = w
        self._paper_save_wallet()

    def _paper_save_wallet(self):
        if self._paper_wallet is None:
            return
        with self._paper_lock:
            self._paper_wallet["updated_at"] = datetime.now(timezone.utc).isoformat()
            path = self._paper_wallet_path()
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp = f"{path}.tmp.{os.getpid()}"
            try:
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(self._paper_wallet, f, indent=2, ensure_ascii=False)
                os.replace(tmp, path)
            except Exception as e:  # noqa: BLE001
                log(f"paper_sim: save wallet failed ({e})")

    def _paper_equity_u(self):
        if self._paper_wallet is None:
            return None
        with self._paper_lock:
            in_flight = sum(
                stake_for_order(o) for o in self.pending
                if o.get("paper_sim")
            )
            return float(self._paper_wallet["cash_u"]) + float(in_flight)

    def _paper_place_order(self, order, base, trig_idx):
        """Realistic Event Contract paper execution:
        enforces MAX_OPEN=5 unexpired slots + virtual 4000U wallet balance,
        then sleeps `order_delay_sec` (default 2.0s) in a background thread
        to lock strike against the REAL live Binance Futures Index Price."""
        now = time.time()
        with self._paper_lock:
            unexpired = sum(
                1 for p in self.pending
                if p.get("paper_sim") and (
                    p.get("paper_pending_fill")
                    or (p.get("paper_expiry_ts") or 0.0) > now
                )
            )
            if unexpired >= MAX_OPEN:
                self.counters["product_cap"] += 1
                self.counters["skips"] += 1
                self._paper_wallet["cap_skips"] = self._paper_wallet.get("cap_skips", 0) + 1
                self.journal(dict(base, type="SKIP", reason="paper_product_cap_5"))
                log(f"{order['coin']} {order['play']}: PAPER SKIP (5 unexpired open) bar={trig_idx}")
                return False
            st_u = float(stake_for_order(order))
            if self._paper_wallet["cash_u"] < st_u:
                self.counters["skips"] += 1
                self._paper_wallet["insuf_skips"] = self._paper_wallet.get("insuf_skips", 0) + 1
                self._paper_save_wallet()
                self.journal(dict(base, type="SKIP", reason="paper_insufficient_balance",
                                  cash_u=round(self._paper_wallet["cash_u"], 2), stake_u=st_u))
                log(f"{order['coin']} {order['play']}: PAPER SKIP (cash {self._paper_wallet['cash_u']:.2f}U < {st_u}U)")
                return False
            self._paper_wallet["cash_u"] = round(self._paper_wallet["cash_u"] - st_u, 2)
            order["mode"] = "paper"
            order["paper_sim"] = True
            order["paper_pending_fill"] = True
            order["paper_submit_ts"] = now
            order["paper_signal_px"] = float(order["strike"])
            order["paper_expiry_ts"] = now + float(self._paper_cfg["order_delay_sec"]) + int(order["H"]) * 60.0
            self.day["placed_dry"] += 1
            self.pending.append(order)
            self._paper_save_wallet()

        delay_s = float(self._paper_cfg.get("order_delay_sec", 2.0))
        slip_bps = float(self._paper_cfg.get("adverse_slip_bps", 0.0))

        def _bg_delayed_fill():
            if delay_s > 0:
                time.sleep(delay_s)
            fill_ts = time.time()
            px = None
            src = "paper_delayed_index"
            try:
                px, _ = fetch_live_index_price(order["coin"])
                src = f"paper_delayed_{delay_s:.1f}s_fapi_index"
            except Exception:  # noqa: BLE001
                cs = self.coins.get(order["coin"])
                p = getattr(cs, "partial", None) if cs is not None else None
                if p is not None and len(p) == 5 and p[4]:
                    px = float(p[4])
                    src = f"paper_delayed_{delay_s:.1f}s_ws_index"
            if px is None or px <= 0:
                px = float(order["paper_signal_px"])
                src = "paper_fallback_signal"
            if slip_bps > 0:
                px = px * (1.0 + int(order["dir"]) * slip_bps * 1e-4)
            sig_px = float(order["paper_signal_px"])
            # Signed adverse drift in bps (>0 means price moved AGAINST us during delay)
            drift_bps = (int(order["dir"]) * (px / sig_px - 1.0) * 10000.0) if sig_px > 0 else 0.0
            with self._paper_lock:
                order["strike"] = px
                order["strike_src"] = src
                order["paper_fill_ts"] = fill_ts
                order["paper_expiry_ts"] = fill_ts + int(order["H"]) * 60.0
                order["paper_drift_bps"] = round(drift_bps, 3)
                order["paper_pending_fill"] = False
                self._paper_wallet["drift_bps_sum"] = round(
                    self._paper_wallet.get("drift_bps_sum", 0.0) + drift_bps, 3)
                self._paper_wallet["drift_n"] = self._paper_wallet.get("drift_n", 0) + 1
                self._paper_fill_q.append({
                    "key": order["key"], "play": order["play"], "coin": order["coin"],
                    "H": order["H"], "dir": "up" if order["dir"] > 0 else "dn",
                    "stake_u": stake_for_order(order),
                    "signal_px": sig_px, "strike": px, "strike_src": src,
                    "delay_ms": round((fill_ts - order["paper_submit_ts"]) * 1000.0, 1),
                    "adverse_drift_bps": round(drift_bps, 3),
                    "expiry_utc": datetime.fromtimestamp(order["paper_expiry_ts"], timezone.utc).isoformat(),
                })
            self._ws_wake.set()

        threading.Thread(target=_bg_delayed_fill, daemon=True, name="paper-fill").start()
        if getattr(self, "dyn", None) is not None:
            self.dyn.on_live_order_placed(
                latency_ms=round(delay_s * 1000.0, 1),
                half_stake=bool(base.get("half_stake", False)),
            )
        return True

    def _paper_sim_tick(self):
        """Main-thread drain of delayed paper fills + exact-second expiry settlement."""
        if not self._paper_cfg.get("enabled") or self._paper_wallet is None:
            return
        # 1. Drain completed fill records -> journal & log on main thread
        fills = []
        with self._paper_lock:
            while self._paper_fill_q:
                fills.append(self._paper_fill_q.popleft())
        for f in fills:
            self.journal(dict(f, type="PAPER_FILL"))
            log(f"{f['coin']} {f['play']}: PAPER_FILL stake={f['stake_u']:.0f}U "
                f"strike={f['strike']:.4f} (sig={f['signal_px']:.4f}, "
                f"delay={f['delay_ms']:.0f}ms, adv_drift={f['adverse_drift_bps']:+.2f}bps)")
        if fills:
            self._paper_save_wallet()

        # 2. Settle any paper orders whose exact expiry timestamp has arrived
        now = time.time()
        due = []
        with self._paper_lock:
            for o in self.pending:
                if not o.get("paper_sim") or o.get("paper_pending_fill"):
                    continue
                exp_ts = o.get("paper_expiry_ts")
                if exp_ts is None:
                    exp_ts = float((o["trig_idx"] + o["H"]) * 60)
                    o["paper_expiry_ts"] = exp_ts
                if now >= float(exp_ts):
                    due.append(o)
        if not due:
            return

        # Fetch live index price once per coin for all due orders
        px_by_coin = {}
        for c in {o["coin"] for o in due}:
            try:
                px_by_coin[c], _ = fetch_live_index_price(c)
            except Exception:  # noqa: BLE001
                cs = self.coins.get(c)
                p = getattr(cs, "partial", None) if cs is not None else None
                if p is not None and len(p) == 5 and p[4]:
                    px_by_coin[c] = float(p[4])
                elif cs is not None and cs.last_closed_idx is not None:
                    b = cs.bars.get(cs.last_closed_idx)
                    if b:
                        px_by_coin[c] = float(b[3])

        settled_keys = set()
        for o in due:
            settle_c = px_by_coin.get(o["coin"])
            if settle_c is None or settle_c <= 0:
                continue
            strike = float(o["strike"])
            signed = int(o["dir"]) * (settle_c - strike)
            ostake = stake_for_order(o)
            win_pnl = round(float(o.get("payout", 0.8)) * ostake, 2)
            if signed > 0:
                result, pnl = "win", win_pnl
            elif signed == 0:
                result, pnl = "tie", 0.0
            else:
                result, pnl = "lose", -ostake
            with self._paper_lock:
                self._paper_wallet["cash_u"] = round(self._paper_wallet["cash_u"] + ostake + pnl, 2)
                self._paper_wallet["staked_u"] = round(self._paper_wallet["staked_u"] + ostake, 2)
                self._paper_wallet["pnl_u"] = round(self._paper_wallet["pnl_u"] + pnl, 2)
                if result == "win":
                    self._paper_wallet["wins"] += 1
                elif result == "lose":
                    self._paper_wallet["losses"] += 1
                else:
                    self._paper_wallet["ties"] += 1
                settled_keys.add(o["key"])
            self.pending = [p for p in self.pending if p.get("key") != o["key"]]
            eq = self._paper_equity_u()
            with self._paper_lock:
                if eq > self._paper_wallet["peak_eq_u"]:
                    self._paper_wallet["peak_eq_u"] = round(eq, 2)
                if eq < self._paper_wallet["min_eq_u"]:
                    self._paper_wallet["min_eq_u"] = round(eq, 2)
                dd = self._paper_wallet["peak_eq_u"] - eq
                if dd > self._paper_wallet["max_dd_u"]:
                    self._paper_wallet["max_dd_u"] = round(dd, 2)
                if self._paper_wallet["peak_eq_u"] > 0:
                    ddp = round(dd / self._paper_wallet["peak_eq_u"] * 100.0, 2)
                    if ddp > self._paper_wallet["max_dd_pct"]:
                        self._paper_wallet["max_dd_pct"] = ddp
            self._paper_save_wallet()
            self.settled_keys.add(o["key"])
            self.counters["settles"] += 1
            self.day["realized_dry"] += pnl
            rec = {
                "type": "SETTLE", "signal_id": o["key"], "play": o["play"],
                "coin": o["coin"], "mode": "paper", "H": o["H"],
                "payout_ratio": (PLAY_INFO[o["play"]][2]
                                 if o["play"] in PLAY_INFO
                                 else f"{float(o.get('payout', 0.8)):.2f}"),
                "dir": "up" if o["dir"] > 0 else "dn",
                "stake_u": ostake, "strike": strike, "strike_src": o.get("strike_src"),
                "settle": settle_c, "result": result, "pnl_u": pnl,
                "paper_eq_u": round(eq, 2),
                "adverse_drift_bps": o.get("paper_drift_bps", 0.0),
            }
            self.journal(rec)
            self._v5_tally("settle", o, pnl)
            log(f"{o['coin']} {o['play']}: SETTLE[paper] {result} pnl={pnl:+.1f}U "
                f"strike={strike:.4f} settle={settle_c:.4f} eq={eq:.2f}U "
                f"(cum={self._paper_wallet['pnl_u']:+.1f}U)")
            if getattr(self, "dyn", None) is not None:
                self.dyn.on_live_settle(
                    result, pnl, equity_u=eq,
                    journal_fn=self.journal, log_fn=log)
                self.dyn.update_equity_ladder(
                    eq, journal_fn=self.journal, log_fn=log)
        if settled_keys:
            self.save_state()

    def _live_equity_u(self):
        """Total account equity = free cash + stakes locked in unexpired orders.
        In paper_sim mode (unarmed), returns virtual paper wallet equity so the
        Airbag equity ladder runs identically to live."""
        if self._paper_cfg.get("enabled") and not self.armed():
            return self._paper_equity_u()
        with self._bal_lock:
            bal = self._bal_cache.get("bal")
            ts = self._bal_cache.get("ts", 0.0)
        now = time.time()
        if bal is None or (now - ts) > 30.0:
            return None
        # Guard against stale _bal_cache right after a live place/settle:
        # require a fresh balance poll at least _live_eq_guard_sec after the
        # most recent live order event so pct_airbag never sees a transient
        # fake dip while Binance payout / _bal_cache_loop catches up.
        guard_sec = float(getattr(self, "_live_eq_guard_sec", 4.0))
        last_ev = float(getattr(self, "_last_live_order_event_ts", 0.0))
        if last_ev > 0.0 and ts < last_ev + guard_sec:
            return None
        in_flight = sum(
            stake_for_order(o) for o in self.pending
            if o.get("mode") == "live"
        )
        return float(bal) + float(in_flight)

    def _bal_cache_loop(self):
        """Background wallet balance refresher so live on_signal does not
        block 200-400ms on a pre-send balance read."""
        while True:
            try:
                _need_bal = (
                    _load_fast_cfg()[0]
                    or (getattr(self, "dyn", None) is not None
                        and self.dyn.wants_minute_equity())
                )
                if (self.armed()
                        and os.path.exists(API_JSON_PATH)
                        and _need_bal):
                    bal = futures_usdt_wallet_balance()
                    with self._bal_lock:
                        self._bal_cache["bal"] = bal
                        self._bal_cache["ts"] = time.time()
            except Exception:  # noqa: BLE001
                pass
            time.sleep(5.0)

    def _ws_thread_main(self):
        import asyncio

        async def _run():
            url = ("wss://fstream.binance.com/market/stream?streams="
                   "btcusdt@kline_1m/ethusdt@kline_1m/"
                   "btcusdt@indexPriceKline_1m/ethusdt@indexPriceKline_1m")
            backoff = 1.0
            while True:
                try:
                    import websockets
                    async with websockets.connect(
                            url, ping_interval=20,
                            ping_timeout=20) as ws:
                        backoff = 1.0
                        self._ws_connected = True
                        log("event drive: ws connected")
                        async for raw in ws:
                            try:
                                self._ws_on_msg(raw)
                            except Exception:  # noqa: BLE001
                                pass
                except Exception as e:  # noqa: BLE001
                    log(f"event drive: ws error {type(e).__name__}: {e}")
                self._ws_connected = False
                await asyncio.sleep(backoff)
                backoff = min(30.0, backoff * 2)

        try:
            asyncio.run(_run())
        except Exception as e:  # noqa: BLE001
            log(f"event drive: ws thread died {type(e).__name__}: {e}")

    def _ws_on_msg(self, raw):
        d = json.loads(raw)
        stream = d.get("stream", "")
        data = d.get("data") or {}
        k = data.get("k") or {}
        if not k:
            return
        idx = int(k["t"]) // MIN_MS
        with self._ws_lock:
            self._ws_last_msg = time.time()
            if stream.endswith("@kline_1m"):
                coin = data.get("s")
                if k.get("x") and coin and \
                        idx > self._ws_closed.get(coin, -1):
                    self._ws_closed[coin] = idx
                    self._ws_wake.set()
            elif stream.endswith("@indexPriceKline_1m"):
                coin = data.get("ps")
                if coin:
                    self._ws_idx_partial[coin] = (
                        idx, float(k["o"]), float(k["h"]),
                        float(k["l"]), float(k["c"]))
                    self._ws_wake.set()

    def _ws_partial_pass(self):
        """Apply the freshest streamed index partial bar exactly the
        way poll_once applies a REST partial bar."""
        with self._ws_lock:
            snap = dict(self._ws_idx_partial)
        for cs in self.coins.values():
            bar = snap.get(cs.coin)
            if not bar:
                continue
            idx, o, h, l, c = bar
            if cs.last_closed_idx is None or \
                    idx != cs.last_closed_idx + 1:
                continue
            if self._ws_partial_applied.get(cs.coin) == bar:
                continue
            self._ws_partial_applied[cs.coin] = bar
            ohlc = (o, h, l, c)
            cs.partial = (idx,) + ohlc
            cs.partial_ts = time.time()
            if getattr(self, "dyn", None) is not None \
                    and not getattr(self, "_bootstrap_active", False):
                self.dyn.observe_price(cs.coin, cs.partial_ts, ohlc[3])
            for w in cs.windows:
                if not w["decided"] and w["start"] <= idx <= w["end"]:
                    self.eval_window_bar(cs, w, idx, ohlc)
            self.fbk_pending_partial(cs, idx, ohlc)

    def _event_wait(self, secs):
        """Sleep up to `secs`; return early once both coins report a
        futures-kline close beyond the last ingested minute. Streamed
        index partials are applied about once a second meanwhile."""
        if not getattr(self, "_event_drive", False):
            time.sleep(secs)
            return
        end = time.time() + secs
        base = {c: (cs.last_closed_idx
                    if cs.last_closed_idx is not None else -1)
                for c, cs in self.coins.items()}
        last_partial = 0.0
        flush_retry_at = time.time() + 3.0 if self.minute_buf else None
        # A just-closed index bar fetched in the first ~1-2s can still
        # be revised by late constituent prints (observed 0.017% on a
        # bar high, enough to flip a knife-edge fbk touch); the
        # polling build's slower phase always fetched the finalized
        # bar. Hold the close-triggered pass until the bar settles.
        settle_until = None
        while True:
            if getattr(self, "_shutdown_requested", False):
                return
            now = time.time()
            if now >= end:
                return
            with self._ws_lock:
                closed = dict(self._ws_closed)
            if all(closed.get(c, -1) > base[c] for c in base):
                if settle_until is None:
                    m_new = min(closed[c] for c in base)
                    _cfg_cd = _load_fast_cfg()[2]
                    delay = float(os.environ.get("EC_CLOSE_DELAY",
                                                 str(_cfg_cd)))
                    settle_until = (m_new + 1) * (MIN_MS / 1000.0) + delay
                if now >= settle_until:
                    return
            if flush_retry_at is not None and now >= flush_retry_at:
                # The ingest pass's flush attempt can miss the TF
                # gate by ~1s of second-layer progress; one TF update
                # + flush retry a few seconds later clears it in the
                # same minute instead of one wait cycle later.
                flush_retry_at = None
                try:
                    self.tf_live_poll()
                    self._maybe_flush()
                except Exception as e:  # noqa: BLE001
                    log(f"flush retry failed: {type(e).__name__}: {e}")
            woke = self._ws_wake.is_set()
            if woke:
                self._ws_wake.clear()
            if woke or (now - last_partial >= 1.0):
                last_partial = now
                try:
                    self._ws_spot1s_drain()
                except Exception as e:  # noqa: BLE001
                    log(f"ws spot1s drain failed: "
                        f"{type(e).__name__}: {e}")
                try:
                    self._ws_partial_pass()
                except Exception as e:  # noqa: BLE001
                    log(f"ws partial pass failed: "
                        f"{type(e).__name__}: {e}")
                try:
                    self._paper_sim_tick()
                except Exception as e:  # noqa: BLE001
                    log(f"paper_sim tick failed: "
                        f"{type(e).__name__}: {e}")
            wait_t = min(0.2, max(0.01, end - time.time()))
            if settle_until is not None:
                wait_t = min(wait_t, max(0.01, settle_until - time.time()))
            self._ws_wake.wait(timeout=wait_t)

    def run(self):
        self.bootstrap()
        self._v4_live_seed()
        self._v65_seed_perp_close()
        self.dvol_load_cache()
        try:
            self.dvol_refresh()
        except Exception as e:  # noqa: BLE001
            log(f"DVOL initial refresh error: "
                f"{type(e).__name__}: {e}")
        self.cleanup_journals()
        try:
            _lm = min(cs.last_closed_idx for cs in self.coins.values())
            if _lm is not None:
                self._gov_advance(_lm)
                log(f"governance pre-advanced to minute {_lm} "
                    f"(D/U online from the first live minute)")
        except Exception as e:  # noqa: BLE001
            log(f"governance pre-advance failed: "
                f"{type(e).__name__}: {e}")
        self.save_bootstrap_snapshot()
        self._shutdown_requested = False

        def _on_term(signum, _frame):
            self._shutdown_requested = True
            self._ws_wake.set()
            log(f"signal {signum} received: scheduling graceful state + snapshot flush")

        for _sig in (signal.SIGTERM, signal.SIGINT):
            try:
                signal.signal(_sig, _on_term)
            except Exception:  # noqa: BLE001
                pass
        log(f"stake config: {STAKE_U}U ({STAKE_CFG_NOTE}); win pays "
            f"stake x payout (10m +{0.8 * STAKE_U:.1f}U / 30m "
            f"+{0.85 * STAKE_U:.1f}U / 60m +{0.85 * STAKE_U:.1f}U) lose "
            f"{LOSE_PNL_U:+.1f}U "
            f"daily-loss-halt DISABLED (revoked by user order "
            f"2026-11-04 17:19 CST)")
        log(f"income arbiter: mode={self.arbiter_mode} "
            f"({self.arbiter_mode_note}) - dual-book gray rollout "
            f"(ARBITER_SHADOW_REPORT sec.6); rollback = set "
            f"config.json arbiter_mode=off")
        self.journal({"type": "ARBITER_MODE",
                      "mode": self.arbiter_mode,
                      "note": self.arbiter_mode_note,
                      "stage": "dual-book gray"
                      if self.arbiter_mode == "dual"
                      else self.arbiter_mode})
        log(f"live loop started (v6 shadow: v5.3-resel 58 cells + "
            f"D30 + U30 + TA-G6 gate on fbk4x2-BTC-10m; "
            f"tiering={TIERING_CFG.get('mode')} base stake={STAKE_U}U; "
            f"armed={self.armed()} - dry-run unless token.json + ARM "
            f"present and no stop markers)")
        self._timing = {}
        if os.environ.get("EC_TIMING"):
            _of = self.flush_minute

            def _tf(m, _o=_of):
                r = _o(m)
                self._timing[m] = time.time()
                return r

            self.flush_minute = _tf
            log("EC_TIMING on: flush completion time per minute "
                "will be logged")
        self._ws_start()
        n = 0
        last_beat = 0.0
        last_snap = time.time()
        while not getattr(self, "_shutdown_requested", False):
            try:
                self.poll_once()
                self._paper_sim_tick()
                # poll_once attempts the flush before its TF update,
                # so TF-gated minutes only flush on a later pass;
                # re-attempt now that the TF layer has advanced -
                # same idempotent flush, one pass earlier.
                self._maybe_flush()
                self.save_state()
                self._arbiter_tick()
            except Exception as e:  # noqa: BLE001
                log(f"poll error: {type(e).__name__}: {e}")
                if isinstance(e, urllib.error.URLError):
                    # transport outage (e.g. Binance IP ban): a restart
                    # cannot fix an external outage and only hammers the
                    # endpoint -- hold 60s with stale bars (no new signals)
                    # until fetch recovers
                    log("fetch outage: holding 60s, no restart")
                    time.sleep(60)
                    continue
                if time.time() - self.last_fetch_ok > 600:
                    log("no successful fetch for 10 min; exiting for systemd restart")
                    sys.exit(1)
            if self._timing:
                for _m in sorted(self._timing):
                    _done = self._timing[_m]
                    log(f"TIMING min={_m} close_wall={(_m + 1) * 60} "
                        f"flush_done={_done:.3f} "
                        f"latency={_done - (_m + 1) * 60:.2f}")
                self._timing.clear()
            if os.environ.get("EC_TIMING"):
                _lb = min(cs.last_closed_idx
                          for cs in self.coins.values())
                _prev = getattr(self, "_timing_lb", None)
                if _lb is not None and (_prev is None or _lb > _prev):
                    _now = time.time()
                    for _m in range(
                            (_prev + 1) if _prev is not None else _lb,
                            _lb + 1):
                        log(f"TIMING_PASS min={_m} "
                            f"close_wall={(_m + 1) * 60} "
                            f"processed_by={_now:.3f} "
                            f"latency={_now - (_m + 1) * 60:.2f}")
                    self._timing_lb = _lb
            n += 1
            if time.time() - last_snap >= 1800:
                last_snap = time.time()
                self.save_bootstrap_snapshot()
            if n % 15 == 0 or time.time() - last_beat >= 300:
                last_beat = time.time()
                try:
                    self.dvol_refresh()
                except Exception as e:  # noqa: BLE001
                    log(f"DVOL refresh error: "
                        f"{type(e).__name__}: {e}")
                try:
                    self.recon_check()
                except Exception as e:  # noqa: BLE001 - recon never kills loop
                    log(f"recon check error: {type(e).__name__}: {e}")
                parts = []
                for cs in self.coins.values():
                    sn = cs.snap.get(cs.last_mark, {})
                    win = ",".join(w["strat"] + ("*" if w["decided"] else "")
                                   for w in cs.windows) or "-"
                    n_pend = sum(len(p["up"]) + len(p["dn"])
                                 for p in cs.fbk_pend.values())
                    parts.append(
                        f"{cs.coin} lastbar={cs.last_closed_idx} "
                        f"n25={len(cs.d25)} q90_20={sn.get('q90_20')} "
                        f"q975_5={sn.get('q975_5')} "
                        f"q975_15={sn.get('q975_15')} "
                        f"vol_base={cs.vol_base} "
                        f"win={win} fbk_pend={n_pend}")
                log("heartbeat | " + " | ".join(parts) +
                    f" | armed={self.armed()} stake={STAKE_U}U "
                    f"open={len(self.pending)} day={self.day} "
                    f"recon_base={self.recon.get('baseline')} "
                    f"recon_pend={len(self.recon.get('pending', []))} "
                    f"counters={self.counters}")
                self.cleanup_journals()
            if getattr(self, "_shutdown_requested", False):
                break
            self._event_wait(POLL_SEC)
        log("graceful shutdown: flushing state and bootstrap snapshot...")
        try:
            self.save_state()
        except Exception:  # noqa: BLE001
            pass
        self.save_bootstrap_snapshot()
        log("graceful shutdown complete")



# ================= v5.1 LIVE build =================
# v4 whole machine (v4_composition.json, 59 cells) + D30'-G1
# governor + U layer (STACK-ALL), running LIVE. Dry vs live is
# decided per order by armed() (token.json + ARM + no stop
# markers), exactly like the v3 live engine it replaces; the
# config carries only the sanctioned stake_u.
SHADOW_V4 = False
SHADOW_V5 = False
BUILD_V51 = True   # v5.1 live: v4 59 cells + D30'-G1 + U (ISO_AUDIT_V51)
WIN_MIN0 = 29632320          # 2026-05-05 00:00 UTC, absolute minute (v5 ext window)
TF_START = 1777939200        # 2026-05-05 00:00 UTC, epoch seconds (v5)
L5_GRID0 = 1770163200000     # 2026-02-04 00:00 UTC, epoch ms (v5)
L5_STEP = 300000             # 5 minutes in ms

_cfg_mode = None
if os.path.exists(CONFIG_PATH):
    try:
        with open(CONFIG_PATH, encoding="utf-8") as _f:
            _cfg_mode = json.load(_f).get("mode")
    except Exception:
        _cfg_mode = None
# v5.1 live build: a "mode" key is not part of the live config
# contract (stake_u only); armed() alone gates sending.


def np_quantile(sorted_vals, p):
    """numpy.quantile (linear interpolation) on an ascending-sorted
    sequence."""
    n = len(sorted_vals)
    if n == 0:
        return float("nan")
    if n == 1:
        return float(sorted_vals[0])
    pos = p * (n - 1)
    lo = int(pos)
    frac = pos - lo
    if lo + 1 >= n:
        return float(sorted_vals[-1])
    return float(sorted_vals[lo] + frac * (sorted_vals[lo + 1]
                                            - sorted_vals[lo]))


def fetch_dvol_hist(currency, start_ms, end_ms):
    """Deribit DVOL hourly candles [(ts_ms, close)] -
    the same public endpoint/series the EXP2_J research
    data came from (get_volatility_index_data,
    resolution=3600, no auth)."""
    url = ("https://www.deribit.com/api/v2/public/"
           "get_volatility_index_data"
           f"?currency={currency}"
           f"&start_timestamp={start_ms}"
           f"&end_timestamp={end_ms}&resolution=3600")
    req = urllib.request.Request(
        url, headers={"User-Agent": "event-v4shadow/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        rows = json.loads(r.read().decode())["result"]["data"]
    return [(int(row[0]), float(row[4])) for row in rows]


def fetch_spot_1s(pair, limit):
    """Spot 1s klines from the public data mirror: returns
    [(open_sec, close, quote_vol, taker_buy_quote_vol, high, low)]."""
    url = ("https://data-api.binance.vision/api/v3/klines"
           f"?symbol={pair}&interval=1s&limit={limit}")
    req = urllib.request.Request(url, headers={"User-Agent": "event-v4shadow/1.0"})
    with urllib.request.urlopen(req, timeout=12) as r:
        rows = json.loads(r.read().decode())
    return [(int(row[0]) // 1000, float(row[4]), float(row[7]),
             float(row[10]), float(row[2]), float(row[3])) for row in rows]


def fetch_metrics_hist(pair, endpoint, limit):
    """fapi public futures-data series: [(ts_ms, value)] -
    sumOpenInterest for openInterestHist, longShortRatio for
    topLongShortPositionRatio."""
    url = ("https://fapi.binance.com/futures/data/" + endpoint +
           f"?symbol={pair}&period=5m&limit={limit}")
    req = urllib.request.Request(url, headers={"User-Agent": "event-v4shadow/1.0"})
    with urllib.request.urlopen(req, timeout=12) as r:
        rows = json.loads(r.read().decode())
    field = "sumOpenInterest" if endpoint == "openInterestHist" \
        else "longShortRatio"
    return [(int(row["timestamp"]), float(row[field])) for row in rows]


def fetch_funding_hist(pair, limit):
    url = ("https://fapi.binance.com/fapi/v1/fundingRate"
           f"?symbol={pair}&limit={limit}")
    req = urllib.request.Request(url, headers={"User-Agent": "event-v4shadow/1.0"})
    with urllib.request.urlopen(req, timeout=12) as r:
        rows = json.loads(r.read().decode())
    return [(int(row["fundingTime"]), float(row["fundingRate"]))
            for row in rows]


V4_CELLS = [{'play': 'v4_00', 'cell_id': 'C1G__L1a_trend41d_strong_dn__xL5keep', 'coin': 'BTCUSDT', 'H': 10, 'payout': 0.8, 'priority': 90.0, 'sub_index': 0, 'evpb': 0.0068, 'eff': 0.0006799999999999999, 'gate': None, 'htf': {'axis': 'trend41d', 'mode': 'keep', 'values': ['strong_dn']}, 'l5': {'axis': 'fund', 'buckets': [2]}, 'mother_play': 'btc_run3q90_genuine', 'kind': 'l5l1a', 'gated_n_full': 56}, {'play': 'v4_02', 'cell_id': 'xPulseR_eth2btc|BTC|60__L1a_vol4h_hi__xL5keep', 'coin': 'BTCUSDT', 'H': 60, 'payout': 0.85, 'priority': 135.0, 'sub_index': 0, 'evpb': 0.1529, 'eff': 0.0025483333333333334, 'gate': None, 'htf': {'axis': 'vol4h', 'mode': 'keep', 'values': ['hi']}, 'l5': {'axis': 'oi4', 'buckets': [0]}, 'mother_play': 'btc_xPulseR_fade60', 'kind': 'l5l1a', 'gated_n_full': 66}, {'play': 'v4_03', 'cell_id': 'PCE', 'coin': 'ETHUSDT', 'H': 10, 'payout': 0.8, 'priority': 9.0, 'sub_index': 0, 'evpb': 0.1491, 'eff': 0.014910000000000001, 'gate': {'bjblock_excl': [5], 'trap_band': [1.3, 2.0], 'state_excl': ['other'], 'pretrend': True}, 'htf': None, 'l5': None, 'mother_play': 'eth_pulseC975_fade', 'kind': 'raw', 'gated_n_full': 197}, {'play': 'v4_04', 'cell_id': 'fbk24w2_all|BTC|60__L1a_sign1d_dn', 'coin': 'BTCUSDT', 'H': 60, 'payout': 0.85, 'priority': 21.0, 'sub_index': 0, 'evpb': 0.2161, 'eff': 0.0036, 'gate': None, 'htf': {'axis': 'sign1d', 'mode': 'keep', 'values': ['dn']}, 'l5': None, 'mother_play': 'btc_fbk24w2_fade60', 'kind': 'l1a', 'gated_n_full': 143}, {'play': 'v4_05', 'cell_id': 'PC60E', 'coin': 'ETHUSDT', 'H': 60, 'payout': 0.85, 'priority': 10.0, 'sub_index': 0, 'evpb': 0.1177, 'eff': 0.001962, 'gate': None, 'htf': None, 'l5': None, 'mother_play': 'eth_pulseC975_fade60', 'kind': 'l1a', 'gated_n_full': 600}, {'play': 'v4_06', 'cell_id': 'fbk8w2_all|ETH|10', 'coin': 'ETHUSDT', 'H': 10, 'payout': 0.8, 'priority': 24.0, 'sub_index': 0, 'evpb': 0.0884, 'eff': 0.00884, 'gate': {'weekday_excl': [1, 5, 6], 'bjblock_excl': [0, 2, 5], 'state_excl': ['vol_up']}, 'htf': None, 'l5': None, 'mother_play': 'eth_fbk8w2_fade', 'kind': 'raw', 'gated_n_full': 235}, {'play': 'v4_07', 'cell_id': 'clxR|BTC|30__L1a_pos4h_lo', 'coin': 'BTCUSDT', 'H': 30, 'payout': 0.85, 'priority': 127.0, 'sub_index': 0, 'evpb': 0.0599, 'eff': 0.0019966666666666666, 'gate': None, 'htf': {'axis': 'pos4h', 'mode': 'keep', 'values': ['lo']}, 'l5': None, 'mother_play': 'btc_clxR_fade30', 'kind': 'l1a', 'gated_n_full': 202}, {'play': 'v4_08', 'cell_id': 'fbk4w5_all|BTC|60__L1a_vol1d_hi', 'coin': 'BTCUSDT', 'H': 60, 'payout': 0.85, 'priority': 103.0, 'sub_index': 0, 'evpb': 0.1725, 'eff': 0.002875, 'gate': None, 'htf': {'axis': 'vol1d', 'mode': 'keep', 'values': ['hi']}, 'l5': None, 'mother_play': 'btc_fbk4w5_fade60', 'kind': 'l1a', 'gated_n_full': 298}, {'play': 'v4_09', 'cell_id': 'clxR|ETH|30__L1a_pos1d_hi', 'coin': 'ETHUSDT', 'H': 30, 'payout': 0.85, 'priority': 85.0, 'sub_index': 0, 'evpb': 0.2333, 'eff': 0.007776666666666667, 'gate': None, 'htf': {'axis': 'pos1d', 'mode': 'keep', 'values': ['hi']}, 'l5': None, 'mother_play': 'eth_clxR_fade30', 'kind': 'l1a', 'gated_n_full': 372}, {'play': 'v4_10', 'cell_id': 'fbk24w5_all|BTC|60', 'coin': 'BTCUSDT', 'H': 60, 'payout': 0.85, 'priority': 23.0, 'sub_index': 0, 'evpb': 0.0444, 'eff': 0.00074, 'gate': {'weekday_excl': [1], 'trap_band': [1.3, 2.0]}, 'htf': None, 'l5': None, 'mother_play': 'btc_fbk24w5_fade60', 'kind': 'raw', 'gated_n_full': 349}, {'play': 'v4_11', 'cell_id': 'runM_n4_q85_r|ETH|60__L1a_vol1d_hi', 'coin': 'ETHUSDT', 'H': 60, 'payout': 0.85, 'priority': 148.0, 'sub_index': 0, 'evpb': 0.0685, 'eff': 0.0011416666666666667, 'gate': None, 'htf': {'axis': 'vol1d', 'mode': 'keep', 'values': ['hi']}, 'l5': None, 'mother_play': 'eth_runM_n4q85_fade60', 'kind': 'l1a', 'gated_n_full': 241}, {'play': 'v4_12', 'cell_id': 'fbk8w5_all|ETH|10', 'coin': 'ETHUSDT', 'H': 10, 'payout': 0.8, 'priority': 31.0, 'sub_index': 0, 'evpb': 0.0393, 'eff': 0.00393, 'gate': {'weekday_excl': [1, 6], 'bjblock_excl': [1], 'trap_band': [1.3, 2.0]}, 'htf': None, 'l5': None, 'mother_play': 'eth_fbk8w5_fade', 'kind': 'raw', 'gated_n_full': 796}, {'play': 'v4_13', 'cell_id': 'F4E', 'coin': 'ETHUSDT', 'H': 10, 'payout': 0.8, 'priority': 3.0, 'sub_index': 0, 'evpb': 0.0043, 'eff': 0.00043, 'gate': {'weekday_excl': [0, 2], 'bjblock_excl': [3, 4], 'trap_band': [1.3, 2.0], 'state_excl': ['other']}, 'htf': None, 'l5': None, 'mother_play': 'eth_fbk4_fade', 'kind': 'raw', 'gated_n_full': 796}, {'play': 'v4_14', 'cell_id': 'fbk4x2_all|ETH|10', 'coin': 'ETHUSDT', 'H': 10, 'payout': 0.8, 'priority': 35.0, 'sub_index': 0, 'evpb': 0.0415, 'eff': 0.00415, 'gate': {'weekday_excl': [0, 1], 'bjblock_excl': [4]}, 'htf': None, 'l5': None, 'mother_play': 'eth_fbk4x2_fade', 'kind': 'raw', 'gated_n_full': 658}, {'play': 'v4_15', 'cell_id': 'fbk4w2_all|ETH|60__L1a_combo_du', 'coin': 'ETHUSDT', 'H': 60, 'payout': 0.85, 'priority': 109.0, 'sub_index': 0, 'evpb': 0.1295, 'eff': 0.0021583333333333333, 'gate': None, 'htf': {'axis': 'combo', 'mode': 'keep', 'values': ['du']}, 'l5': None, 'mother_play': 'eth_fbk4w2_fade60', 'kind': 'l1a', 'gated_n_full': 183}, {'play': 'v4_16', 'cell_id': 'fbk4w2_all|BTC|60__L1a_vol4h_hi', 'coin': 'BTCUSDT', 'H': 60, 'payout': 0.85, 'priority': 91.0, 'sub_index': 0, 'evpb': 0.0996, 'eff': 0.0016599999999999998, 'gate': None, 'htf': {'axis': 'vol4h', 'mode': 'keep', 'values': ['hi']}, 'l5': None, 'mother_play': 'btc_fbk4w2_fade60', 'kind': 'l1a', 'gated_n_full': 304}, {'play': 'v4_17', 'cell_id': 'F5E', 'coin': 'ETHUSDT', 'H': 10, 'payout': 0.8, 'priority': 1.0, 'sub_index': 0, 'evpb': 0.0489, 'eff': 0.00489, 'gate': {'weekday_excl': [4, 5], 'bjblock_excl': [1, 2], 'trapband': [1.2, 2.0], 'state_excl': ['drift_dn_lowvol']}, 'htf': None, 'l5': None, 'mother_play': 'eth_fbk4w5_fade', 'kind': 'raw', 'gated_n_full': 954}, {'play': 'v4_18', 'cell_id': 'fbk4_all|ETH|30__L1a_pos4h_hi', 'coin': 'ETHUSDT', 'H': 30, 'payout': 0.85, 'priority': 79.0, 'sub_index': 0, 'evpb': 0.0853, 'eff': 0.0028433333333333336, 'gate': None, 'htf': {'axis': 'pos4h', 'mode': 'keep', 'values': ['hi']}, 'l5': None, 'mother_play': 'eth_fbk4_fade30', 'kind': 'l1a', 'gated_n_full': 456}, {'play': 'v4_19', 'cell_id': 'fbk4w5_all|BTC|60__L1a_vol4h_hi', 'coin': 'BTCUSDT', 'H': 60, 'payout': 0.85, 'priority': 103.0, 'sub_index': 0, 'evpb': 0.0828, 'eff': 0.00138, 'gate': None, 'htf': {'axis': 'vol4h', 'mode': 'keep', 'values': ['hi']}, 'l5': None, 'mother_play': 'btc_fbk4w5_fade60', 'kind': 'l1a', 'gated_n_full': 309}, {'play': 'v4_20', 'cell_id': 'xPulseR_eth2btc|BTC|60__L1a_vol1d_lo', 'coin': 'BTCUSDT', 'H': 60, 'payout': 0.85, 'priority': 135.0, 'sub_index': 0, 'evpb': 0.1164, 'eff': 0.00194, 'gate': None, 'htf': {'axis': 'vol1d', 'mode': 'keep', 'values': ['lo']}, 'l5': None, 'mother_play': 'btc_xPulseR_fade60', 'kind': 'l1a', 'gated_n_full': 100}, {'play': 'v4_21', 'cell_id': 'C1G__L5keep', 'coin': 'BTCUSDT', 'H': 10, 'payout': 0.8, 'priority': 90.0, 'sub_index': 0, 'evpb': 0.1497, 'eff': 0.015, 'gate': None, 'htf': None, 'l5': {'axis': 'fund', 'buckets': [2]}, 'mother_play': 'btc_run3q90_genuine', 'kind': 'l5', 'gated_n_full': 155}, {'play': 'v4_22', 'cell_id': 'fbk8w5_all|BTC|60', 'coin': 'BTCUSDT', 'H': 60, 'payout': 0.85, 'priority': 34.0, 'sub_index': 0, 'evpb': 0.0933, 'eff': 0.001555, 'gate': {'bjblock_excl': [1]}, 'htf': None, 'l5': None, 'mother_play': 'btc_fbk8w5_fade60', 'kind': 'raw', 'gated_n_full': 737}, {'play': 'v4_23', 'cell_id': 'C1G__L1a_vol4h_mid', 'coin': 'BTCUSDT', 'H': 10, 'payout': 0.8, 'priority': 90.0, 'sub_index': 0, 'evpb': 0.1442, 'eff': 0.0144, 'gate': None, 'htf': {'axis': 'vol4h', 'mode': 'keep', 'values': ['mid']}, 'l5': None, 'mother_play': 'btc_run3q90_genuine', 'kind': 'l1a', 'gated_n_full': 129}, {'play': 'v4_24', 'cell_id': 'clxR|BTC|30__L1a_combo_du', 'coin': 'BTCUSDT', 'H': 30, 'payout': 0.85, 'priority': 127.0, 'sub_index': 0, 'evpb': 0.1052, 'eff': 0.0035066666666666666, 'gate': None, 'htf': {'axis': 'combo', 'mode': 'keep', 'values': ['du']}, 'l5': None, 'mother_play': 'btc_clxR_fade30', 'kind': 'l1a', 'gated_n_full': 152}, {'play': 'v4_25', 'cell_id': 'fbk8w2_all|BTC|60', 'coin': 'BTCUSDT', 'H': 60, 'payout': 0.85, 'priority': 38.0, 'sub_index': 0, 'evpb': 0.1061, 'eff': 0.0017683333333333333, 'gate': {'weekday_excl': [1]}, 'htf': None, 'l5': None, 'mother_play': 'btc_fbk8w2_fade60', 'kind': 'raw', 'gated_n_full': 678}, {'play': 'v4_26', 'cell_id': 'fbk24w5_all|ETH|60__L1a_vol4h_mid', 'coin': 'ETHUSDT', 'H': 60, 'payout': 0.85, 'priority': 112.0, 'sub_index': 0, 'evpb': 0.0091, 'eff': 0.00015166666666666668, 'gate': None, 'htf': {'axis': 'vol4h', 'mode': 'keep', 'values': ['mid']}, 'l5': None, 'mother_play': 'eth_fbk24w5_fade60', 'kind': 'l1a', 'gated_n_full': 107}, {'play': 'v4_27', 'cell_id': 'fbk24_all|ETH|30', 'coin': 'ETHUSDT', 'H': 30, 'payout': 0.85, 'priority': 61.0, 'sub_index': 0, 'evpb': 0.0336, 'eff': 0.00112, 'gate': {'state_excl': ['other']}, 'htf': None, 'l5': None, 'mother_play': 'eth_fbk24_fade30', 'kind': 'raw', 'gated_n_full': 386}, {'play': 'v4_28', 'cell_id': 'vsBrkR|ETH|30__L1a_trend44h_strong_up', 'coin': 'ETHUSDT', 'H': 30, 'payout': 0.85, 'priority': 136.0, 'sub_index': 0, 'evpb': 0.11, 'eff': 0.0036666666666666666, 'gate': None, 'htf': {'axis': 'trend44h', 'mode': 'keep', 'values': ['strong_up']}, 'l5': None, 'mother_play': 'eth_vsBrkR_fade30', 'kind': 'l1a', 'gated_n_full': 211}, {'play': 'v4_29', 'cell_id': 'F5B', 'coin': 'BTCUSDT', 'H': 10, 'payout': 0.8, 'priority': 0.0, 'sub_index': 0, 'evpb': 0.0482, 'eff': 0.00482, 'gate': {'weekday_excl': [0, 2, 3, 4], 'bjblock_excl': [4], 'state_excl': ['vol_dn']}, 'htf': None, 'l5': None, 'mother_play': 'btc_fbk4w5_fade', 'kind': 'raw', 'gated_n_full': 678}, {'play': 'v4_30', 'cell_id': 'F24E__L1a_vol4h_loX', 'coin': 'ETHUSDT', 'H': 10, 'payout': 0.8, 'priority': 8.0, 'sub_index': 1, 'evpb': -0.0034, 'eff': 0.0, 'gate': None, 'htf': {'axis': 'vol4h', 'mode': 'comp', 'values': ['lo']}, 'l5': None, 'mother_play': 'eth_fbk24_fade', 'kind': 'l1a', 'gated_n_full': 298}, {'play': 'v4_31', 'cell_id': 'fbk24_all|BTC|30', 'coin': 'BTCUSDT', 'H': 30, 'payout': 0.85, 'priority': 66.0, 'sub_index': 0, 'evpb': 0.0689, 'eff': 0.002296666666666667, 'gate': {'trap_band': [1.3, 2.0]}, 'htf': None, 'l5': None, 'mother_play': 'btc_fbk24_fade30', 'kind': 'raw', 'gated_n_full': 498}, {'play': 'v4_32', 'cell_id': 'fbk4w4_all|ETH|30', 'coin': 'ETHUSDT', 'H': 30, 'payout': 0.85, 'priority': 80.0, 'sub_index': 0, 'evpb': -0.0081, 'eff': 0.0, 'gate': {'bjblock_excl': [1], 'trapband': [1.5, 2.5], 'state_excl': ['drift_dn_lowvol']}, 'htf': None, 'l5': None, 'mother_play': 'eth_fbk4w4_fade30', 'kind': 'raw', 'gated_n_full': 1059}, {'play': 'v4_33', 'cell_id': 'fbk4w2_all|ETH|60__L1a_align4h_against', 'coin': 'ETHUSDT', 'H': 60, 'payout': 0.85, 'priority': 109.0, 'sub_index': 0, 'evpb': 0.0164, 'eff': 0.0002733333333333334, 'gate': None, 'htf': {'axis': 'align4h', 'mode': 'keep', 'values': ['against']}, 'l5': None, 'mother_play': 'eth_fbk4w2_fade60', 'kind': 'l1a', 'gated_n_full': 381}, {'play': 'v4_34', 'cell_id': 'runM_n3_q95_r|ETH|30', 'coin': 'ETHUSDT', 'H': 30, 'payout': 0.85, 'priority': 119.0, 'sub_index': 0, 'evpb': 0.0527, 'eff': 0.0017566666666666666, 'gate': {'weekday_excl': [1], 'bjblock_excl': [3], 'trap_band': [1.3, 2.0], 'trapband': [1.3, 1.8]}, 'htf': None, 'l5': None, 'mother_play': 'eth_runM_n3q95_fade30', 'kind': 'raw', 'gated_n_full': 392}, {'play': 'v4_35', 'cell_id': 'fbk8w2_all|BTC|10', 'coin': 'BTCUSDT', 'H': 10, 'payout': 0.8, 'priority': 76.0, 'sub_index': 0, 'evpb': 0.0399, 'eff': 0.00399, 'gate': {'bjblock_excl': [0]}, 'htf': None, 'l5': None, 'mother_play': 'btc_fbk8w2_fade', 'kind': 'raw', 'gated_n_full': 1355}, {'play': 'v4_36', 'cell_id': 'fbk4w2_all|ETH|60__L1a_combo_duX__xL5keep', 'coin': 'ETHUSDT', 'H': 60, 'payout': 0.85, 'priority': 109.0, 'sub_index': 1, 'evpb': -0.0073, 'eff': 0.0, 'gate': None, 'htf': {'axis': 'combo', 'mode': 'comp', 'values': ['du']}, 'l5': {'axis': 'oi4', 'buckets': [0, 2]}, 'mother_play': 'eth_fbk4w2_fade60', 'kind': 'l5l1a', 'gated_n_full': 394}, {'play': 'v4_37', 'cell_id': 'fbk4w6_all|BTC|60', 'coin': 'BTCUSDT', 'H': 60, 'payout': 0.85, 'priority': 96.0, 'sub_index': 0, 'evpb': 0.0686, 'eff': 0.0011433333333333332, 'gate': {'trap_band': [1.3, 2.0]}, 'htf': None, 'l5': None, 'mother_play': 'btc_fbk4w6_fade60', 'kind': 'raw', 'gated_n_full': 1019}, {'play': 'v4_38', 'cell_id': 'fbk4x2_all|BTC|10', 'coin': 'BTCUSDT', 'H': 10, 'payout': 0.8, 'priority': 102.0, 'sub_index': 0, 'evpb': 0.0354, 'eff': 0.00354, 'gate': {'weekday_excl': [1], 'trapband': [1.3, 1.8]}, 'htf': None, 'l5': None, 'mother_play': 'btc_fbk4x2_fade', 'kind': 'raw', 'gated_n_full': 1139}, {'play': 'v4_39', 'cell_id': 'vsBrkR|BTC|10', 'coin': 'BTCUSDT', 'H': 10, 'payout': 0.8, 'priority': 116.0, 'sub_index': 0, 'evpb': 0.0732, 'eff': 0.00732, 'gate': {'bjblock_excl': [4]}, 'htf': None, 'l5': None, 'mother_play': 'btc_vsBrkR_fade', 'kind': 'raw', 'gated_n_full': 575}, {'play': 'v4_40', 'cell_id': 'fbk8w6_all|BTC|10__L1a_vol4h_hiX', 'coin': 'BTCUSDT', 'H': 10, 'payout': 0.8, 'priority': 71.0, 'sub_index': 1, 'evpb': 0.1099, 'eff': 0.011, 'gate': None, 'htf': {'axis': 'vol4h', 'mode': 'comp', 'values': ['hi']}, 'l5': None, 'mother_play': 'btc_fbk8w6_fade', 'kind': 'l1a', 'gated_n_full': 1106}, {'play': 'v4_41', 'cell_id': 'oiF|BTC|30', 'coin': 'BTCUSDT', 'H': 30, 'payout': 0.85, 'priority': 150.0, 'sub_index': 0, 'evpb': 0.0319, 'eff': 0.0010633333333333332, 'gate': {'bjblock_excl': [4], 'state_excl': ['drift_up_lowvol'], 'side': 'up'}, 'htf': None, 'l5': None, 'mother_play': 'btc_oiF_follow30', 'kind': 'raw', 'gated_n_full': 232}, {'play': 'v4_42', 'cell_id': 'fbk24w5_all|BTC|10', 'coin': 'BTCUSDT', 'H': 10, 'payout': 0.8, 'priority': 86.0, 'sub_index': 0, 'evpb': 0.1081, 'eff': 0.0108, 'gate': {'weekday_excl': [4]}, 'htf': None, 'l5': None, 'mother_play': 'btc_fbk24w5_fade', 'kind': 'raw', 'gated_n_full': 666}, {'play': 'v4_43', 'cell_id': 'runM_n4_q85_r|ETH|60__L5keep', 'coin': 'ETHUSDT', 'H': 60, 'payout': 0.85, 'priority': 148.0, 'sub_index': 0, 'evpb': 0.0923, 'eff': 0.0015383333333333332, 'gate': None, 'htf': None, 'l5': {'axis': 'fund', 'buckets': [2]}, 'mother_play': 'eth_runM_n4q85_fade60', 'kind': 'l5', 'gated_n_full': 309}, {'play': 'v4_44', 'cell_id': 'fbk8w5_all|ETH|60', 'coin': 'ETHUSDT', 'H': 60, 'payout': 0.85, 'priority': 117.0, 'sub_index': 0, 'evpb': 0.0091, 'eff': 0.00015166666666666668, 'gate': {'weekday_excl': [6], 'bjblock_excl': [1, 3]}, 'htf': None, 'l5': None, 'mother_play': 'eth_fbk8w5_fade60', 'kind': 'raw', 'gated_n_full': 488}, {'play': 'v4_45', 'cell_id': 'fbk8w2_all|BTC|30__L1a_vol1d_hiX', 'coin': 'BTCUSDT', 'H': 30, 'payout': 0.85, 'priority': 57.0, 'sub_index': 1, 'evpb': 0.0515, 'eff': 0.0017166666666666665, 'gate': None, 'htf': {'axis': 'vol1d', 'mode': 'comp', 'values': ['hi']}, 'l5': None, 'mother_play': 'btc_fbk8w2_fade30', 'kind': 'l1a', 'gated_n_full': 701}, {'play': 'v4_46', 'cell_id': 'F8B__L1a_combo_udX', 'coin': 'BTCUSDT', 'H': 10, 'payout': 0.8, 'priority': 5.0, 'sub_index': 1, 'evpb': 0.0333, 'eff': 0.0033300000000000005, 'gate': None, 'htf': {'axis': 'combo', 'mode': 'comp', 'values': ['ud']}, 'l5': None, 'mother_play': 'btc_fbk8_fade', 'kind': 'l1a', 'gated_n_full': 963}, {'play': 'v4_47', 'cell_id': 'fbk8_all|ETH|30', 'coin': 'ETHUSDT', 'H': 30, 'payout': 0.85, 'priority': 64.0, 'sub_index': 0, 'evpb': 0.0387, 'eff': 0.00129, 'gate': {'weekday_excl': [5], 'bjblock_excl': [0, 1], 'trap_band': [1.3, 2.0]}, 'htf': None, 'l5': None, 'mother_play': 'eth_fbk8_fade30', 'kind': 'raw', 'gated_n_full': 572}, {'play': 'v4_48', 'cell_id': 'F2B', 'coin': 'BTCUSDT', 'H': 10, 'payout': 0.8, 'priority': 4.0, 'sub_index': 0, 'evpb': -0.0165, 'eff': 0.0, 'gate': {'state_excl': ['drift_up_lowvol']}, 'htf': None, 'l5': None, 'mother_play': 'btc_fbk2_fade', 'kind': 'raw', 'gated_n_full': 3799}, {'play': 'v4_49', 'cell_id': 'fbk2w2_all|BTC|30', 'coin': 'BTCUSDT', 'H': 30, 'payout': 0.85, 'priority': 111.0, 'sub_index': 0, 'evpb': 0.0303, 'eff': 0.00101, 'gate': {'weekday_excl': [5]}, 'htf': None, 'l5': None, 'mother_play': 'btc_fbk2w2_fade30', 'kind': 'raw', 'gated_n_full': 2102}, {'play': 'v4_50', 'cell_id': 'vsBrkR|BTC|30', 'coin': 'BTCUSDT', 'H': 30, 'payout': 0.85, 'priority': 141.0, 'sub_index': 0, 'evpb': 0.021, 'eff': 0.0007, 'gate': {'weekday_excl': [0, 6], 'state_excl': ['vol_up']}, 'htf': None, 'l5': None, 'mother_play': 'btc_vsBrkR_fade30', 'kind': 'raw', 'gated_n_full': 280}, {'play': 'v4_51', 'cell_id': 'F4B', 'coin': 'BTCUSDT', 'H': 10, 'payout': 0.8, 'priority': 2.0, 'sub_index': 0, 'evpb': 0.0166, 'eff': 0.00166, 'gate': {'weekday_excl': [1, 4], 'hourblock_excl': [2]}, 'htf': None, 'l5': None, 'mother_play': 'btc_fbk4_fade', 'kind': 'raw', 'gated_n_full': 1396}, {'play': 'v4_52', 'cell_id': 'fbk8w4_all|ETH|60', 'coin': 'ETHUSDT', 'H': 60, 'payout': 0.85, 'priority': 115.0, 'sub_index': 0, 'evpb': 0.0249, 'eff': 0.00041499999999999995, 'gate': {'trapband': [1.3, 1.8]}, 'htf': None, 'l5': None, 'mother_play': 'eth_fbk8w4_fade60', 'kind': 'raw', 'gated_n_full': 697}, {'play': 'v4_53', 'cell_id': 'vsClxR|ETH|60', 'coin': 'ETHUSDT', 'H': 60, 'payout': 0.85, 'priority': 144.0, 'sub_index': 0, 'evpb': 0.0617, 'eff': 0.0010283333333333334, 'gate': {'weekday_excl': [2, 5], 'bjblock_excl': [3], 'state_excl': ['sideways_narrow']}, 'htf': None, 'l5': None, 'mother_play': 'eth_vsClxR_fade60', 'kind': 'raw', 'gated_n_full': 495}, {'play': 'v4_54', 'cell_id': 'vsBrkR|BTC|60', 'coin': 'BTCUSDT', 'H': 60, 'payout': 0.85, 'priority': 145.0, 'sub_index': 0, 'evpb': 0.0726, 'eff': 0.00121, 'gate': {'trapband': [1.5, 2.5]}, 'htf': None, 'l5': None, 'mother_play': 'btc_vsBrkR_fade60', 'kind': 'raw', 'gated_n_full': 408}, {'play': 'v4_55', 'cell_id': 'TF_ETHETH_W60_q995_10m_keep_counter', 'coin': 'ETHUSDT', 'H': 10, 'payout': 0.8, 'priority': 1036.0, 'sub_index': 0, 'evpb': 0.0091, 'eff': 0.00091, 'gate': None, 'htf': None, 'l5': None, 'mother_play': None, 'kind': 'tf', 'gated_n_full': 886, 'tf': {'src': 'ETH', 'W': 60, 'q': 'q995', 'route': 'keep_counter'}}, {'play': 'v4_56', 'cell_id': 'TF_BTCETH_W60_q99_10m_keep_counter', 'coin': 'ETHUSDT', 'H': 10, 'payout': 0.8, 'priority': 1039.0, 'sub_index': 0, 'evpb': 0.0281, 'eff': 0.00281, 'gate': None, 'htf': None, 'l5': None, 'mother_play': None, 'kind': 'tf', 'gated_n_full': 1099, 'tf': {'src': 'BTC', 'W': 60, 'q': 'q99', 'route': 'keep_counter'}}, {'play': 'v4_57', 'cell_id': 'TF_ETHETH_W30_q99_10m_combo', 'coin': 'ETHUSDT', 'H': 10, 'payout': 0.8, 'priority': 1000.0, 'sub_index': 0, 'evpb': 0.0612, 'eff': 0.00612, 'gate': None, 'htf': None, 'l5': None, 'mother_play': None, 'kind': 'tf', 'gated_n_full': 740, 'tf': {'src': 'ETH', 'W': 30, 'q': 'q99', 'route': 'combo'}}, {'play': 'v4_58', 'cell_id': 'F8E', 'coin': 'ETHUSDT', 'H': 10, 'payout': 0.8, 'priority': 6.0, 'sub_index': 0, 'evpb': -0.1, 'eff': 0.0, 'gate': {'state_only': ['drift_dn_lowvol']}, 'htf': None, 'l5': None, 'mother_play': 'eth_fbk8_fade', 'kind': 'raw', 'gated_n_full': 4}, {'play': 'v4_59', 'cell_id': 'GX_BTC_15m_BF_H60', 'coin': 'BTCUSDT', 'H': 60, 'payout': 0.85, 'priority': 2060.0, 'sub_index': 106, 'evpb': 0.2025, 'eff': 0.0033750000000000004, 'gate': None, 'htf': None, 'l5': None, 'mother_play': 'btc_gx15_fade60', 'kind': 'raw', 'gated_n_full': 122}, {'play': 'v4_60', 'cell_id': 'AX_ETH_W30q95_S10', 'coin': 'ETHUSDT', 'H': 10, 'payout': 0.8, 'priority': 2040.0, 'sub_index': 104, 'evpb': 0.0772, 'eff': 0.00772, 'gate': None, 'htf': None, 'l5': None, 'mother_play': 'eth_ax30_fade10', 'kind': 'raw', 'gated_n_full': 712}, {'play': 'v4_61', 'cell_id': 'AX_BTC_W30q95_S10', 'coin': 'BTCUSDT', 'H': 10, 'payout': 0.8, 'priority': 2010.0, 'sub_index': 101, 'evpb': 0.0527, 'eff': 0.00527, 'gate': None, 'htf': None, 'l5': None, 'mother_play': 'btc_ax30_fade10', 'kind': 'raw', 'gated_n_full': 713}]

V4_NEW_PLAYS = {'fbk24w5_all|BTC|60': ('btc_fbk24w5_fade60', 60, 'fbk24w5_all'), 'fbk24_all|ETH|30': ('eth_fbk24_fade30', 30, 'fbk24_all'), 'fbk24_all|BTC|30': ('btc_fbk24_fade30', 30, 'fbk24_all'), 'fbk4w4_all|ETH|30': ('eth_fbk4w4_fade30', 30, 'fbk4w4_all'), 'fbk8w2_all|BTC|10': ('btc_fbk8w2_fade', 10, 'fbk8w2_all'), 'fbk4w6_all|BTC|60': ('btc_fbk4w6_fade60', 60, 'fbk4w6_all'), 'fbk24w5_all|BTC|10': ('btc_fbk24w5_fade', 10, 'fbk24w5_all'), 'fbk8_all|ETH|30': ('eth_fbk8_fade30', 30, 'fbk8_all'), 'vsBrkR|BTC|30': ('btc_vsBrkR_fade30', 30, 'vsBrkR'), 'fbk8w4_all|ETH|60': ('eth_fbk8w4_fade60', 60, 'fbk8w4_all'), 'vsBrkR|BTC|60': ('btc_vsBrkR_fade60', 60, 'vsBrkR')}

_INC_BY_H = {10: "TEN_MINUTE", 30: "THIRTY_MINUTE", 60: "ONE_HOUR"}
for _key, (_play, _H, _strat) in V4_NEW_PLAYS.items():
    PLAY_INFO[_play] = (_H, _INC_BY_H[_H], "0.80" if _H == 10 else "0.85",
                        0.80 if _H == 10 else 0.85, _key)
    PLAY_STRAT[_play] = _strat
    PLAY_PRIO[_play] = 900
    _coin = "BTCUSDT" if _play.startswith("btc_") else "ETHUSDT"
    if _strat == "fbk4x2_all":
        FBKX2_PLAYS.setdefault((_coin, "fbk4x2"), []).append(_play)
    elif _strat.startswith("fbk"):
        FBK_PLAYS.setdefault((_coin, _strat[:-4]), []).append(_play)
for _c in V4_CELLS:
    PLAY_INFO[_c["play"]] = (_c["H"], _INC_BY_H[_c["H"]],
                             "0.80" if _c["H"] == 10 else "0.85",
                             _c["payout"], _c["cell_id"])
    PLAY_PRIO[_c["play"]] = _c["priority"]
CELLS_BY_MOTHER = {}
for _c in V4_CELLS:
    if _c["mother_play"]:
        CELLS_BY_MOTHER.setdefault(_c["mother_play"], []).append(_c)
CELL_BY_PLAY = {c["play"]: c for c in V4_CELLS}
# ---- v5 (D30'-G1) build additions ----
# Stage-2 EVPB/EFFD (extended-window research caliber) replace the
# frozen ASM values so the assembly cap race orders exactly like the
# stage-2/3 research assemble() did.
EVPB_EFF_V5 = {'C1G__L1a_trend41d_strong_dn__xL5keep': [0.0068, 0.0006799999999999999], 'F24E__L1a_combo_du': [0.2409090909090912, 0.02409090909090912], 'xPulseR_eth2btc|BTC|60__L1a_vol4h_hi__xL5keep': [0.1529, 0.0025483333333333334], 'PCE': [0.1491, 0.014910000000000001], 'fbk24w2_all|BTC|60__L1a_sign1d_dn': [0.2081632653061229, 0.003469387755102048], 'PC60E': [0.11770833333333335, 0.001961805555555556], 'fbk8w2_all|ETH|10': [0.0884, 0.00884], 'clxR|BTC|30__L1a_pos4h_lo': [0.0599, 0.0019966666666666666], 'fbk4w5_all|BTC|60__L1a_vol1d_hi': [0.1725, 0.002875], 'clxR|ETH|30__L1a_pos1d_hi': [0.2333, 0.007776666666666667], 'fbk24w5_all|BTC|60': [0.0444, 0.00074], 'runM_n4_q85_r|ETH|60__L1a_vol1d_hi': [0.0685, 0.0011416666666666667], 'fbk8w5_all|ETH|10': [0.0393, 0.00393], 'F4E': [0.0043, 0.00043], 'fbk4x2_all|ETH|10': [0.0415, 0.00415], 'fbk4w2_all|ETH|60__L1a_combo_du': [0.1295, 0.0021583333333333333], 'fbk4w2_all|BTC|60__L1a_vol4h_hi': [0.0996, 0.0016599999999999998], 'F5E': [0.0489, 0.00489], 'fbk4_all|ETH|30__L1a_pos4h_hi': [0.0853, 0.0028433333333333336], 'fbk4w5_all|BTC|60__L1a_vol4h_hi': [0.0828, 0.00138], 'xPulseR_eth2btc|BTC|60__L1a_vol1d_lo': [0.1164, 0.00194], 'C1G__L5keep': [0.14967741935483903, 0.014967741935483902], 'fbk8w5_all|BTC|60': [0.0933, 0.001555], 'C1G__L1a_vol4h_mid': [0.14418604651162822, 0.014418604651162823], 'clxR|BTC|30__L1a_combo_du': [0.1052, 0.0035066666666666666], 'fbk8w2_all|BTC|60': [0.1061, 0.0017683333333333333], 'fbk24w5_all|ETH|60__L1a_vol4h_mid': [0.0091, 0.00015166666666666668], 'fbk24_all|ETH|30': [0.0336, 0.00112], 'vsBrkR|ETH|30__L1a_trend44h_strong_up': [0.11, 0.0036666666666666666], 'F5B': [0.0482, 0.00482], 'F24E__L1a_vol4h_loX': [-0.0034, 0.0], 'fbk24_all|BTC|30': [0.0689, 0.002296666666666667], 'fbk4w4_all|ETH|30': [-0.0081, 0.0], 'fbk4w2_all|ETH|60__L1a_align4h_against': [0.0164, 0.0002733333333333334], 'runM_n3_q95_r|ETH|30': [0.0527, 0.0017566666666666666], 'fbk8w2_all|BTC|10': [0.0399, 0.00399], 'fbk4w2_all|ETH|60__L1a_combo_duX__xL5keep': [-0.0073, 0.0], 'fbk4w6_all|BTC|60': [0.0686, 0.0011433333333333332], 'fbk4x2_all|BTC|10': [0.0354, 0.00354], 'vsBrkR|BTC|10': [0.0732, 0.00732], 'fbk8w6_all|BTC|10__L1a_vol4h_hiX': [0.11143114311431027, 0.011143114311431026], 'oiF|BTC|30': [0.0319, 0.0010633333333333332], 'fbk24w5_all|BTC|10': [0.10933333333333228, 0.010933333333333229], 'runM_n4_q85_r|ETH|60__L5keep': [0.0923, 0.0015383333333333332], 'fbk8w5_all|ETH|60': [0.0091, 0.00015166666666666668], 'fbk8w2_all|BTC|30__L1a_vol1d_hiX': [0.0515, 0.0017166666666666665], 'F8B__L1a_combo_udX': [0.0333, 0.0033300000000000005], 'fbk8_all|ETH|30': [0.0387, 0.00129], 'F2B': [-0.0165, 0.0], 'fbk2w2_all|BTC|30': [0.0303, 0.00101], 'vsBrkR|BTC|30': [0.021, 0.0007], 'F4B': [0.0166, 0.00166], 'fbk8w4_all|ETH|60': [0.0249, 0.00041499999999999995], 'vsClxR|ETH|60': [0.0617, 0.0010283333333333334], 'vsBrkR|BTC|60': [0.0726, 0.00121], 'TF_ETHETH_W60_q995_10m_keep_counter': [0.0091, 0.00091], 'TF_BTCETH_W60_q99_10m_keep_counter': [0.0281, 0.00281], 'TF_ETHETH_W30_q99_10m_combo': [0.0612, 0.00612], 'F8E': [-0.1, 0.0], 'AX_BTC_W30q95_S30': [0.06766169154228854, 0.0022553897180762846], 'PC60E__L1a_align4h_against': [0.20442708333333393, 0.0034071180555555656], 'R6_BTC_fbk24_60': [0.07793764988009592, 0.07793764988009592], 'TP_BTC_AGEHI': [0.039, 0.039], 'R6_ETH_fbk24w5_30': [0.07589285714285714, 0.07589285714285714], 'DIV_STOCH|fade|ETH|10': [0.0511, 0.0511], 'WKND_FADE_ETH30': [0.12039355992844364, 0.12039355992844364], 'MT_BTC_oichase_99_follow_H30': [0.20396825396825397, 0.6914187253750672], 'MT_BTC_oichase_995_follow_H30': [0.1212121212121212, 0.36217171329170184], 'MT_BTC_oichase_99_follow_H60': [0.14523809523809522, 0.46094581691671144], 'MT_BTC_oichase_995_follow_H60': [0.20652173913043478, 0.2524227092639134], 'MT_ETH_oichase_995_follow_H10': [0.09800000000000003, 1.0974900402778844], 'MT_ETH_oichase_99_follow_H30': [0.073015873015873, 0.6914187253750672], 'SWWK_ETH_k10_q990_fade_H30': [0.09843749999999998, 0.351196812888923], 'SWWK_ETH_k5_q995_fade_H30': [0.28076923076923077, 0.28534741047224993], 'SWWK_ETH_k5_q995_fade_H60': [0.15624999999999997, 0.2633976096666923], 'SWWK_ETH_k5_q997_fade_H30': [0.19705882352941173, 0.18657330684724036], 'SWWK_ETH_k20_q995_fade_H60': [0.38749999999999996, 0.13169880483334614], 'SWWK_ETH_k10_q997_fade_H30': [0.009090909090909078, 0.12072390443056728], 'SWWK_ETH_k15_q997_fade_H30': [0.23333333333333328, 0.0987741036250096], 'SWWK_ETH_k15_q997_fade_H60': [0.23333333333333328, 0.0987741036250096], 'SWWK_BTC_k30_q990_fade_H30': [0.2333333333333333, 0.06584940241667307], 'SWWK_ETH_k20_q997_fade_H60': [0.85, 0.054874502013894225], 'SWWK_BTC_k15_q997_fade_H10': [-0.09999999999999998, 0.02194980080555769], 'GX_BTC_15m_BF_H60': [0.2025, 0.0033750000000000004], 'D30': [0.2215, 0.007383333333333334], 'U30F': [0.2614, 0.008713333333333333], 'U30S': [0.2238, 0.00746]}
for _c in V4_CELLS:
    _e = EVPB_EFF_V5.get(_c["cell_id"])
    if _e is not None:
        _c["evpb"], _c["eff"] = _e[0], _e[1]
PLAY_INFO["v5_D30"] = (30, "THIRTY_MINUTE", "0.85", 0.85, "D30")
PLAY_PRIO["v5_D30"] = 0.0
CELL_BY_PLAY["v5_D30"] = {"play": "v5_D30", "cell_id": "D30",
                          "coin": None, "H": 30, "payout": 0.85,
                          "priority": 0.0, "sub_index": 0.0,
                          "evpb": 0.0, "eff": 0.0, "gate": None,
                          "htf": None, "l5": None, "mother_play": None,
                          "kind": "gov", "gated_n_full": 0}
# Grind typing thresholds (stage 3, G1): per-coin own full-ext-window
# distribution quantiles (eff_ratio_3h >= q50, bounce_share_3h <= q50).
GOV_THR_G1 = {'BTCUSDT': (0.0692472480069032, 0.09444444444444444), 'ETHUSDT': (0.06551620086001997, 0.18333333333333332)}

# ---- v5.1 (STACK-ALL) build additions: U30 flip play ----
PLAY_INFO["v5_U30"] = (30, "THIRTY_MINUTE", "0.85", 0.85, "U30")
PLAY_PRIO["v5_U30"] = 0.0
CELL_BY_PLAY["v5_U30"] = {"play": "v5_U30", "cell_id": "U30",
                          "coin": None, "H": 30, "payout": 0.85,
                          "priority": 0.0, "sub_index": 0.0,
                          "evpb": 0.0, "eff": 0.0, "gate": None,
                          "htf": None, "l5": None, "mother_play": None,
                          "kind": "gov", "gated_n_full": 0}
# Squeeze typing thresholds: per-coin own full-ext-window
# distribution medians - slow G1 (streak_fix thr_u, eff_ratio_3h /
# pullback_share_3h) and fast F1 (streak_fix4 thr_uf, 1h forms).
GOV_THR_U_G1 = {'BTCUSDT': (0.0692472480069032, 0.1), 'ETHUSDT': (0.06551620086001997, 0.18888888888888888)}
GOV_THR_UF_F1 = {'BTCUSDT': (0.12458697970155862, 0.016666666666666666), 'ETHUSDT': (0.11610702574936398, 0.11666666666666667)}

# ---- v5.2 build additions: GX guest cell mother ----
PLAY_INFO["btc_gx15_fade60"] = (60, "ONE_HOUR", "0.85", 0.85, "GX_BTC_15m_BF_H60")
PLAY_PRIO["btc_gx15_fade60"] = 2060.0

# ---- v5.2 r3 build additions: AX guest cell mother ----
PLAY_INFO["eth_ax30_fade10"] = (10, "TEN_MINUTE", "0.80", 0.8, "AX_ETH_W30q95_S10")
PLAY_PRIO["eth_ax30_fade10"] = 2040.0

# ---- v5.2 r4 build additions: AX BTC guest cell mother ----
PLAY_INFO["btc_ax30_fade10"] = (10, "TEN_MINUTE", "0.80", 0.8, "AX_BTC_W30q95_S10")
PLAY_PRIO["btc_ax30_fade10"] = 2010.0

GUEST_ESEC_PLAYS = {"btc_fbk24_fade60", "eth_fbk24w5_fade30",
                    "btc_agehi_short"}

# ---- v5.3 build additions: AX BTC H30 mother ----
PLAY_INFO["btc_ax30_fade30"] = (30, "THIRTY_MINUTE", "0.85", 0.85,
                                "AX_BTC_W30q95_S30")
PLAY_PRIO["btc_ax30_fade30"] = 2190.0

# ---- v5.3R build additions: reselected guest mothers ----
PLAY_INFO["btc_fbk24_fade60"] = (60, "ONE_HOUR", "0.85", 0.85,
                                  "fbk24_all|BTC|60")
PLAY_PRIO["btc_fbk24_fade60"] = 0.07793764988009592
PLAY_STRAT["btc_fbk24_fade60"] = "fbk24_all"
FBK_PLAYS.setdefault(("BTCUSDT", "fbk24"),
                     []).append("btc_fbk24_fade60")
PLAY_INFO["eth_fbk24w5_fade30"] = (30, "THIRTY_MINUTE", "0.85", 0.85,
                                    "fbk24w5_all|ETH|30")
PLAY_PRIO["eth_fbk24w5_fade30"] = 0.07589285714285714
PLAY_STRAT["eth_fbk24w5_fade30"] = "fbk24w5_all"
FBK_PLAYS.setdefault(("ETHUSDT", "fbk24w5"),
                     []).append("eth_fbk24w5_fade30")
PLAY_INFO["btc_agehi_short"] = (10, "TEN_MINUTE", "0.80", 0.8,
                                 "TP_BTC_AGEHI")

# ---- challenger w3 build additions ----
# PLAY_INFO/PLAY_PRIO registration for the two challenger cells.
# Producers: eval_divstoch / eval_wknd (ENGINE_PORT_20261109 port,
# see the w3 guest producers section).
PLAY_INFO["eth_divstoch_fade10"] = (10, "TEN_MINUTE", "0.80", 0.8,
                                    "DIV_STOCH|fade|ETH|10")
PLAY_PRIO["eth_divstoch_fade10"] = 0.0511
PLAY_INFO["eth_wknd_fade30"] = (30, "THIRTY_MINUTE", "0.85", 0.85,
                                "WKND_FADE_ETH30")
PLAY_PRIO["eth_wknd_fade30"] = 0.12039355992844364

# ---- v6.5 build additions ----
# Guest families of ND_T7HEAVY. Plays are family-tiered (tier 2) by
# composition spec and are never flip sources for the U governor.
V65_NO_D30 = False
GUEST_FAM = {'v65_oi1': 'OI', 'v65_oi2': 'OI', 'v65_oi3': 'OI', 'v65_oi4': 'OI', 'v65_oi5': 'OI', 'v65_oi6': 'OI', 'v65_wk1': 'WK', 'v65_wk2': 'WK', 'v65_wk3': 'WK', 'v65_wk4': 'WK', 'v65_wk5': 'WK', 'v65_wk6': 'WK', 'v65_wk7': 'WK', 'v65_wk8': 'WK', 'v65_wk9': 'WK', 'v65_wk10': 'WK', 'v65_wk11': 'WK'}
GUEST_PLAYS = frozenset(GUEST_FAM)
_GUEST_PLAYS_LIVE = any(p in CELL_BY_PLAY for p in GUEST_PLAYS)
# Guest generation caliber (census): candidates exist only from the
# census anchor start; thresholds/sample state warm over full history
# but emission + cooldown start at this ms (scan filter-then-cooldown).
V65_GUEST_FROM_MS = 1786310400000          # 2026-08-10 00:00 UTC (W3A)
V65_NS_G0_MIN = 28707840                   # ns_lib G0 // 60000

PLAY_PRIO["btc_agehi_short"] = 0.039
PLAY_STRAT["btc_agehi_short"] = "TP_AGEHI"

TF_CELL_BY_CFG = {}
for _c in V4_CELLS:
    if _c["kind"] == "tf":
        TF_CELL_BY_CFG[(_c["tf"]["src"] + "USDT", _c["tf"]["W"],
                        _c["tf"]["q"])] = _c

if __name__ == "__main__":
    Engine().run()
