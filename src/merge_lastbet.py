#!/usr/bin/env python3
"""Merge cooling seed (last_bet) for the a90 live engine.

Inputs are READ-ONLY:
  1. pool seed JSON  - hk-02 /root/v52_lastbet_seed_20261202.json
     (frozen Dec 1, 44 streams from pool_w3full.pkl; inert at the v5.2
     swap because every H-window had expired)
  2. shadow state.json - /opt/event-engine-a90-shadow/state.json
     (the running shadow's own chain state; last_bet advances on every
     chain-accepted stream emission, exactly the cooling semantics)

Rule: fresher wins per stream key. Output is a live state.json with
ONLY {"last_bet": merged} - no engine_start_ms (the engine sets it to
its real start time on first boot; seeding a stale value would make
the M1 stale gate skip genuine live triggers).

Run at switch time AFTER stopping the shadow, so the shadow's
last_bet is final. Re-running is idempotent.

Usage:
  python3 merge_lastbet.py <pool_seed.json> <shadow_state.json> <out_state.json>
Report (counts + hot streams) goes to stdout as JSON.
"""
import json
import sys
import time

H_MAX = 60  # longest chain window (minutes); anything older is inert


def main():
    pool_path, shadow_path, out_path = sys.argv[1:4]
    pool = json.load(open(pool_path))
    shadow = json.load(open(shadow_path)).get("last_bet", {})
    merged = dict(pool)
    shadow_newer = 0
    for k, v in shadow.items():
        if k not in merged or v > merged[k]:
            merged[k] = v
            shadow_newer += 1
    now_idx = int(time.time() * 1000) // 60000
    hot = {k: v for k, v in merged.items() if now_idx - v <= H_MAX}
    report = {
        "pool_streams": len(pool),
        "shadow_streams": len(shadow),
        "overlap": len(set(pool) & set(shadow)),
        "pool_only": sorted(set(pool) - set(shadow)),
        "shadow_only": sorted(set(shadow) - set(pool)),
        "shadow_newer_values": shadow_newer,
        "merged_streams": len(merged),
        "max_last_bet": max(merged.values()) if merged else None,
        "hot_streams_within_60min": hot,
        "hot_count": len(hot),
        "note": "state.json written with last_bet only; engine sets "
                "engine_start_ms itself at first boot.",
    }
    with open(out_path, "w") as f:
        json.dump({"last_bet": merged}, f, indent=1, sort_keys=True)
    print(json.dumps(report, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
