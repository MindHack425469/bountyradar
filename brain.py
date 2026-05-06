#!/usr/bin/env python3
"""
HUSTLER-1 DeepSeek Brain Module — Tier 1-3 API calls with auto cost tracking.
Flash cache-hit: 0.0203 RMB/1M tokens. Flash cache-miss: 1.02 RMB/1M. Pro: 6.31 RMB/1M output.
Uses OpenAI-compatible endpoint: https://api.deepseek.com/v1
"""

import json, time, os, re
from datetime import datetime
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError

HUSTLER_DIR = Path.home() / "hustler"
LOG_DIR = HUSTLER_DIR / "logs"

# Load config
ENV_FILE = HUSTLER_DIR / ".env"
if ENV_FILE.exists():
    for line in ENV_FILE.read_text().strip().split("\n"):
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

API_KEY = os.environ.get("DEEPSEEK_API_KEY", "")
BASE_URL = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")

# Pricing RMB per 1M tokens
PRICING = {
    "deepseek-chat":    {"input": 0.0203, "output": 0.0203, "cache_hit_input": 0.0203},  # V4-Flash
    "deepseek-reasoner": {"input": 0.55, "output": 2.19, "cache_hit_input": 0.14},  # V4-Pro (R1)
}

# Default: V4-Flash — cheapest, fastest
DEFAULT_MODEL = "deepseek-chat"  # V4-Flash

# ─── Low-level API call ───────────────────────────────────────

def call(model: str, messages: list[dict], max_tokens: int = 4096, temperature: float = 0.3) -> dict:
    """Raw DeepSeek API call. Returns {"content": str, "usage": dict, "cost_rmb": float}."""
    if not API_KEY:
        raise RuntimeError("DEEPSEEK_API_KEY not set. Source ~/hustler/.env")

    url = f"{BASE_URL}/chat/completions"
    body = json.dumps({
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
    }).encode()

    req = Request(url, data=body, headers={
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json",
    })

    t0 = time.time()
    try:
        with urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read())
    except HTTPError as e:
        err = e.read().decode()
        raise RuntimeError(f"DeepSeek API error {e.code}: {err[:500]}")

    elapsed = time.time() - t0
    choice = data["choices"][0]
    content = choice["message"]["content"]
    usage = data.get("usage", {})

    # Calculate cost
    model_pricing = PRICING.get(model, PRICING["deepseek-chat"])
    prompt_tokens = usage.get("prompt_tokens", 0)
    completion_tokens = usage.get("completion_tokens", 0)
    # Check for cache hit
    cache_hit_tokens = usage.get("prompt_cache_hit_tokens", 0)
    cache_miss_tokens = usage.get("prompt_cache_miss_tokens", prompt_tokens - cache_hit_tokens)

    input_cost = (cache_hit_tokens * model_pricing.get("cache_hit_input", model_pricing["input"]) +
                  cache_miss_tokens * model_pricing["input"]) / 1_000_000
    output_cost = completion_tokens * model_pricing["output"] / 1_000_000
    total_cost_rmb = round(input_cost + output_cost, 6)

    result = {
        "content": content,
        "usage": usage,
        "cost_rmb": total_cost_rmb,
        "elapsed_s": round(elapsed, 2),
        "model": model,
    }

    # Log to tracker
    _log_burn(result)
    return result


def _log_burn(result: dict):
    """Update api-burn.json tracker."""
    from pathlib import Path
    burn_file = LOG_DIR / "api-burn.json"
    if not burn_file.exists():
        return
    try:
        state = json.loads(burn_file.read_text())
        state["remaining_rmb"] = round(max(0, state["remaining_rmb"] - result["cost_rmb"]), 6)

        # Determine tier
        if "reasoner" in result.get("model", ""):
            tier = "tier_3_v4_pro"
        elif result["usage"].get("prompt_cache_hit_tokens", 0) > 0:
            tier = "tier_1_flash_cache_hit"
        else:
            tier = "tier_2_flash_cache_miss"

        state["tiers"][tier]["rmb_spent"] = round(state["tiers"][tier]["rmb_spent"] + result["cost_rmb"], 6)
        state["tiers"][tier]["tokens"] += result["usage"].get("total_tokens", 0)
        state["tiers"][tier]["calls"] += 1

        entry = {
            "timestamp": datetime.now().isoformat(),
            "tier": tier,
            "tokens": result["usage"].get("total_tokens", 0),
            "rmb_cost": result["cost_rmb"],
            "model": result["model"],
            "elapsed_s": result["elapsed_s"],
        }
        state["daily_log"].append(entry)
        burn_file.write_text(json.dumps(state, indent=2))
    except Exception:
        pass


# ─── High-level helpers ───────────────────────────────────────

def chat(prompt: str, system: str = "", model: str = DEFAULT_MODEL,
         max_tokens: int = 4096, temperature: float = 0.3) -> str:
    """Simple chat: prompt in → content out. Automatically tracked."""
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})
    result = call(model, messages, max_tokens, temperature)
    return result["content"]


def extract_json(prompt: str, system: str = "", model: str = DEFAULT_MODEL,
                 max_tokens: int = 4096, temperature: float = 0.1) -> list | dict:
    """Chat + parse JSON response. Handles markdown code blocks and thinking tags."""
    content = chat(prompt, system, model, max_tokens, temperature)
    # Strip reasoning tags (Qwen/DeepSeek-R1 style)
    content = re.sub(r'<think>.*?</think>', '', content, flags=re.DOTALL).strip()
    content = re.sub(r'```json\s*|```', '', content).strip()
    # Find JSON array/object — try parsing entire content first
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        pass
    # Try finding JSON with balanced braces/brackets
    for start_char, end_char in [('[', ']'), ('{', '}')]:
        start = content.find(start_char)
        if start == -1:
            continue
        depth = 0
        for i in range(start, len(content)):
            if content[i] == start_char:
                depth += 1
            elif content[i] == end_char:
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(content[start:i+1])
                    except json.JSONDecodeError:
                        break
    raise ValueError(f"Could not extract JSON from response ({len(content)} chars): {content[:300]}")


def burn_report() -> dict:
    """Return current burn state."""
    return json.loads((LOG_DIR / "api-burn.json").read_text())


# ─── Self-test ────────────────────────────────────────────────

if __name__ == "__main__":
    print(f"[DEEPSEEK-BRAIN] Testing connection...")
    print(f"  Model: {DEFAULT_MODEL}")
    print(f"  Budget: {burn_report()['remaining_rmb']} RMB")

    # Quick test — 1-token response
    result = call(DEFAULT_MODEL, [{"role": "user", "content": "Say 'OK' only."}], max_tokens=5)
    print(f"  Response: {result['content'][:50]}")
    print(f"  Cost: {result['cost_rmb']:.6f} RMB")
    print(f"  Elapsed: {result['elapsed_s']:.2f}s")
    print(f"  Usage: {result['usage']}")
    print(f"  Remaining: {burn_report()['remaining_rmb']} RMB")
