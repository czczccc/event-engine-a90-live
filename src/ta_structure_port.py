# GENERATED verbatim extraction from ta_features.py (structure machinery)
import numpy as np
from datetime import datetime, timezone

T0 = int(datetime(2026, 3, 1, tzinfo=timezone.utc).timestamp() * 1000)

T1 = int(datetime(2026, 11, 4, tzinfo=timezone.utc).timestamp() * 1000)

NMIN = (T1 - T0) // 60000

LAB = {"other": 0, "box": 1, "up": 2, "dn": 3, "asc": 4, "desc": 5, "sym": 6}

W_BY_TF = {15: 64, 60: 48, 240: 30}

def tf_bars(tf):
    nb = NMIN // tf
    o = O[:nb * tf].reshape(nb, tf); h = H[:nb * tf].reshape(nb, tf)
    l = L[:nb * tf].reshape(nb, tf); c = C[:nb * tf].reshape(nb, tf); v = QV[:nb * tf].reshape(nb, tf)
    with np.errstate(all="ignore"):
        bh = np.nanmax(h, axis=1); bl = np.nanmin(l, axis=1)
    bc = np.where(np.isnan(c[:, -1]), np.nan, c[:, -1])
    bv = np.sum(v, axis=1)
    ok = np.sum(~np.isnan(c), axis=1) == tf
    return bh, bl, bc, bv, ok

def swings(bh, bl, k=2):
    nb = len(bh)
    sh = np.zeros(nb, bool); sl = np.zeros(nb, bool)
    for j in range(k, nb - k):
        if bh[j] == bh[j] and np.all(bh[j] > np.delete(bh[j - k:j + k + 1], k)): sh[j] = True
        if bl[j] == bl[j] and np.all(bl[j] < np.delete(bl[j - k:j + k + 1], k)): sl[j] = True
    return sh, sl

def structure(tf):
    bh, bl, bc, bv, okb = tf_bars(tf)
    nb = len(bh)
    logc = np.log(np.where(okb, bc, np.nan))
    dlog = np.abs(np.diff(logc, prepend=logc[0]))
    sig = np.full(nb, np.nan)
    for j in range(nb):
        w = dlog[max(1, j - 1439):j + 1]; w = w[~np.isnan(w)]
        if len(w) >= 50: sig[j] = 1.4826 * np.median(w) * 1e4  # bps
    sh, sl = swings(bh, bl)
    lab = np.zeros(nb, dtype=np.int8)
    up_i = np.full(nb, np.nan); up_s = np.zeros(nb); lo_i = np.full(nb, np.nan); lo_s = np.zeros(nb)
    sig_at = np.full(nb, np.nan)
    conf_h = []  # (swing_idx, price) confirmed, time-ordered
    conf_l = []
    W = W_BY_TF[tf]
    for j in range(nb):
        if j - 2 >= 0:
            if sh[j - 2]: conf_h.append((j - 2, bh[j - 2]))
            if sl[j - 2]: conf_l.append((j - 2, bl[j - 2]))
        if not okb[j] or np.isnan(sig[j]): continue
        sig_at[j] = sig[j]
        hw = [(i, p) for i, p in conf_h if i >= j - W + 1]
        lw = [(i, p) for i, p in conf_l if i >= j - W + 1]
        if len(hw) < 2 or len(lw) < 2: continue
        sp = sig[j] / 1e4 * bc[j]
        def fit(pts):
            x = np.array([p[0] - j for p in pts], float); y = np.array([p[1] for p in pts], float)
            if len(pts) == 2:
                s = (y[1] - y[0]) / (x[1] - x[0]); return y[0] - s * x[0], s
            A = np.vstack([np.ones_like(x), x]).T
            coef, *_ = np.linalg.lstsq(A, y, rcond=None)
            return coef[0], coef[1]
        ui, us = fit(hw[-3:]); li, ls = fit(lw[-3:])
        up_i[j], up_s[j], lo_i[j], lo_s[j] = ui, us, li, ls
        us_sig = (us / bc[j] * 1e4) / sig[j]; ls_sig = (ls / bc[j] * 1e4) / sig[j]
        def touches(is_high):
            cnt = 0
            for t in range(max(0, j - W + 1), j + 1):
                if not okb[t]: continue
                if is_high:
                    if abs(bh[t] - (ui + us * (t - j))) <= 0.25 * sp: cnt += 1
                else:
                    if abs(bl[t] - (li + ls * (t - j))) <= 0.25 * sp: cnt += 1
            return cnt
        th, tl_ = touches(True), touches(False)
        top_flat = abs(us_sig) <= 0.10; top_rise = us_sig >= 0.10; top_fall = us_sig <= -0.10
        bot_flat = abs(ls_sig) <= 0.10; bot_rise = ls_sig >= 0.10; bot_fall = ls_sig <= -0.10
        hh = hw[-1][1] - hw[-2][1] > 0.25 * sp; lh_ = hw[-1][1] - hw[-2][1] < -0.25 * sp
        hl = lw[-1][1] - lw[-2][1] > 0.25 * sp; ll = lw[-1][1] - lw[-2][1] < -0.25 * sp
        if top_flat and bot_rise and th >= 2 and tl_ >= 2: lab[j] = LAB["asc"]
        elif top_fall and bot_flat and th >= 2 and tl_ >= 2: lab[j] = LAB["desc"]
        elif top_fall and bot_rise and th >= 2 and tl_ >= 2: lab[j] = LAB["sym"]
        elif hh and hl: lab[j] = LAB["up"]
        elif lh_ and ll: lab[j] = LAB["dn"]
        elif top_flat and bot_flat and th >= 2 and tl_ >= 2: lab[j] = LAB["box"]
    # map to 1m grid: last completed TF bar
    idx1m = np.arange(NMIN)
    jb = (idx1m + 1) // tf - 1
    lab1 = np.where(jb >= 0, lab[np.maximum(jb, 0)], 0).astype(np.int8)
    lab1[jb < 0] = 0
    upv = np.where(jb >= 0, up_i[np.maximum(jb, 0)], np.nan)  # upper line value at TF bar jb (fit intercept is at x=jb)
    lov = np.where(jb >= 0, lo_i[np.maximum(jb, 0)], np.nan)
    sig1m = np.where(jb >= 0, sig_at[np.maximum(jb, 0)], np.nan)
    pos = (C - lov) / np.where(upv - lov > 0, upv - lov, np.nan)
    width = (upv - lov) / C * 1e4
    dup = (upv - C) / C * 1e4; ddn = (C - lov) / C * 1e4
    return dict(lab=lab1, pos=pos.astype(np.float32), width=width.astype(np.float32),
                dup=dup.astype(np.float32), ddn=ddn.astype(np.float32), sig=sig1m.astype(np.float32)), \
           dict(bh=bh, bl=bl, bc=bc, bv=bv, ok=okb, lab=lab, up_i=up_i, up_s=up_s,
                lo_i=lo_i, lo_s=lo_s, sig=sig, sh=sh, sl=sl)

def lab60_from_ohlc(O_, H_, L_, C_):
    global O, H, L, C, QV, NMIN
    O, H, L, C = O_, H_, L_, C_
    NMIN = len(C_)
    QV = np.zeros(NMIN)
    return structure(60)[0]['lab']
