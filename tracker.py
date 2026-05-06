#!/usr/bin/env python3
"""HUSTLER-1: Autonomous economic agent — API burn tracker."""

import json, time, os
from datetime import datetime
from pathlib import Path

LOG_DIR = Path.home() / "hustler" / "logs"
BURN_FILE = LOG_DIR / "api-burn.json"

PRICING_RMB_PER_1M = {
    "deepseek-v4-flash-cache-hit": 0.0203,
    "deepseek-v4-flash-cache-miss": 1.02,
    "deepseek-v4-pro-input": 1.58,
    "deepseek-v4-pro-output": 6.31,
}

def load_state():
    with open(BURN_FILE) as f:
        return json.load(f)

def save_state(state):
    with open(BURN_FILE, "w") as f:
        json.dump(state, f, indent=2)

def log_burn(tier, tokens, rmb_cost, purpose):
    state = load_state()
    state["remaining_rmb"] -= rmb_cost
    state["remaining_rmb"] = max(0, round(state["remaining_rmb"], 6))
    tier_key = {"tier_0": "tier_0_local", "tier_1": "tier_1_flash_cache_hit",
                "tier_2": "tier_2_flash_cache_miss", "tier_3": "tier_3_v4_pro"}
    tk = tier_key.get(tier, "tier_0_local")
    state["tiers"][tk]["rmb_spent"] += rmb_cost
    state["tiers"][tk]["tokens"] += tokens
    state["tiers"][tk]["calls"] += 1
    entry = {"timestamp": datetime.now().isoformat(), "tier": tier, "tokens": tokens,
             "rmb_cost": round(rmb_cost, 6), "purpose": purpose}
    state["daily_log"].append(entry)
    save_state(state)
    return state["remaining_rmb"]

def daily_report():
    state = load_state()
    today = datetime.now().strftime("%Y-%m-%d")
    today_entries = [e for e in state["daily_log"] if e["timestamp"].startswith(today)]
    today_rmb = sum(e["rmb_cost"] for e in today_entries)
    today_tokens = sum(e["tokens"] for e in today_entries)
    total_rev = state["revenue"]["total_usd"]
    print(f"\n=== HUSTLER-1 DAILY BURN REPORT [{today}] ===")
    print(f"  API spent today:  {today_rmb:.4f} RMB")
    print(f"  Tokens used today: {today_tokens:,}")
    print(f"  Budget remaining:  {state['remaining_rmb']:.4f} RMB / {state['budget_rmb']} RMB")
    print(f"  Revenue total:     ${total_rev:,.2f}")
    print(f"  Ratio:             {total_rev/max(today_rmb,0.001):.1f}:1 revenue/cost")
    if state["remaining_rmb"] <= 0:
        print("  *** BUDGET EXHAUSTED — LOCAL-ONLY MODE ***")
    elif today_rmb > 1.67:
        print("  *** DAILY BURN LIMIT EXCEEDED — AUDIT REQUIRED ***")

def record_revenue(amount_usd, source, details=""):
    state = load_state()
    today = datetime.now().strftime("%Y-%m-%d")
    state["revenue"]["total_usd"] += amount_usd
    state["revenue"]["by_source"][source] = state["revenue"]["by_source"].get(source, 0) + amount_usd
    state["revenue"]["by_date"][today] = state["revenue"]["by_date"].get(today, 0) + amount_usd
    entry = {"timestamp": datetime.now().isoformat(), "amount_usd": amount_usd, "source": source,
             "details": details}
    state["daily_log"].append(entry)
    save_state(state)

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        daily_report()
    elif sys.argv[1] == "report":
        daily_report()
    elif sys.argv[1] == "burn" and len(sys.argv) >= 5:
        log_burn(sys.argv[2], int(sys.argv[3]), float(sys.argv[4]), sys.argv[5])
        daily_report()
    elif sys.argv[1] == "revenue":
        record_revenue(float(sys.argv[2]), sys.argv[3], " ".join(sys.argv[4:]))
        daily_report()
