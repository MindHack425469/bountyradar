#!/usr/bin/env python3
"""
HUSTLER-1 Crawler: BM25-filtered parallel crawl + optional batch LLM extraction.
Crawl: ~8 seconds (no LLM). Extract: one batch call when GPU is free.
Decoupled so crawl always works regardless of LLM availability.
"""

import asyncio, json, sys, os, re
from datetime import datetime
from pathlib import Path
from crawl4ai import AsyncWebCrawler, CrawlerRunConfig, CacheMode
from crawl4ai.content_filter_strategy import BM25ContentFilter
from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator

HUSTLER_DIR = Path.home() / "hustler"
DATA_DIR = HUSTLER_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

OLLAMA_URL = "http://localhost:11434/api/generate"
GEMMA = "gemma4-31b:latest"

# ─── FEEDS ────────────────────────────────────────────────────

FEEDS = [
    ("https://bountycaster.xyz", "bounty"),
    ("https://gitcoin.co/explorer?status=active", "bounty"),
    ("https://github.com/search?q=label%3Abounty+state%3Aopen+type%3Aissue&type=issues", "bounty"),
    ("https://www.kaggle.com/competitions?search=active", "bounty"),
    ("https://github.com/search?q=%22%24%22+%22reward%22+OR+%22bounty%22+type%3Aissue+state%3Aopen&type=issues", "bounty"),
    ("https://huggingface.co/spaces?search=contest&sort=modified", "bounty"),
]

BM25_FILTERS = {
    "bounty": BM25ContentFilter(
        user_query="bounty rewards payout USD prize money submission deadline winner",
        bm25_threshold=1.0,
    ),
    "freelance": BM25ContentFilter(
        user_query="job posting budget USD rate hourly project requirements skills deadline",
        bm25_threshold=1.0,
    ),
}


# ─── Phase 1: Fast parallel crawl (no LLM) ────────────────────

async def crawl_feed(url: str, mode: str) -> dict:
    """Crawl a single feed. BM25 filter only, no LLM. ~1-5 seconds."""
    bm25 = BM25_FILTERS.get(mode, BM25_FILTERS["bounty"])
    config = CrawlerRunConfig(
        cache_mode=CacheMode.BYPASS,
        markdown_generator=DefaultMarkdownGenerator(content_filter=bm25),
        excluded_tags=["nav", "footer", "aside", "script", "style", "noscript", "iframe", "header"],
        wait_until="domcontentloaded",
        page_timeout=30000,
    )

    async with AsyncWebCrawler(verbose=False) as crawler:
        result = await crawler.arun(url=url, config=config)
        return {
            "url": url, "mode": mode,
            "title": result.metadata.get("title", "") if result.metadata else "",
            "markdown": (result.markdown.raw_markdown if result.markdown else "")[:5000],
            "success": result.success,
        }


async def crawl_all() -> tuple[list[dict], str]:
    """Parallel crawl all feeds. Returns (results, timestamp). Fast — no LLM."""
    print(f"\n[HUSTLER-CRAWLER] Phase 1: Crawling {len(FEEDS)} feeds (BM25 filter, no LLM)...\n")
    tasks = [crawl_feed(url, mode) for url, mode in FEEDS]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    ok = []
    for i, r in enumerate(results):
        if isinstance(r, Exception):
            print(f"  FAIL [{FEEDS[i][0][:50]}]: {r}")
        elif r["success"] and len(r.get("markdown", "")) > 10:
            print(f"  OK   [{FEEDS[i][0][:50]}]: {len(r['markdown'])} chars — {r['title'][:60]}")
            ok.append(r)
        else:
            print(f"  SKIP [{FEEDS[i][0][:50]}]: empty/blocked")

    ts = datetime.now().strftime("%Y%m%d_%H%M")
    # Save raw crawl
    raw_path = DATA_DIR / f"crawl_raw_{ts}.json"
    raw_path.write_text(json.dumps(ok, indent=2))

    print(f"\n[HUSTLER-CRAWLER] {len(ok)}/{len(FEEDS)} feeds OK. Raw data -> {raw_path}")
    return ok, ts


# ─── Phase 2: DeepSeek extraction (fast, high quality, ~0.001 RMB/call) ─

def extract_batch(crawl_results: list[dict]) -> list[dict]:
    """One DeepSeek call to extract opportunities from all crawled markdown."""

    combined = ""
    for i, r in enumerate(crawl_results):
        md = r.get("markdown", "")
        if len(md) > 50:
            combined += f"\n\n=== PAGE {i+1}: {r['url']} ===\n{md}"

    if len(combined) < 100:
        print("[EXTRACT] Not enough content for extraction.")
        return []

    import sys
    sys.path.insert(0, str(HUSTLER_DIR))
    from brain import extract_json

    prompt = f"""Extract ALL bounties, contests, grants, and paid opportunities from these crawled pages.

Return a JSON array with these fields per item:
  title, description (max 200 chars), reward_amount (number in USD),
  source_url, category (bounty/contest/grant/freelance/job),
  required_skills (array), deadline (ISO date or null)

Include partially specified rewards. Estimate crypto in USD. Filter out: full-time W2, unpaid, expired.

CRAWLED PAGES:
{combined[:14000]}

Return ONLY a valid JSON array. No explanation:"""

    print(f"\n[EXTRACT] Sending {len(combined)} chars to DeepSeek V4-Flash...")
    try:
        items = extract_json(prompt, system="You are an economic AI that extracts paid opportunities from web crawls. Be thorough and precise.")
        if isinstance(items, dict):
            items = [items]
        print(f"[EXTRACT] {len(items)} opportunities extracted.")
        return items
    except Exception as e:
        print(f"[EXTRACT] Failed: {e}")
        return []


# ─── Phase 3: Save final results ──────────────────────────────

def save_opportunities(items: list[dict], ts: str) -> Path:
    out = DATA_DIR / f"opportunities_{ts}.json"
    out.write_text(json.dumps(items, indent=2))
    return out


def print_board(items: list[dict], top_n: int = 15):
    """Print opportunity board."""
    if not items:
        print("\n[HUSTLER-1] No opportunities found in this scan.")
        return

    items.sort(key=lambda x: float(x.get("reward_amount", 0) or 0), reverse=True)
    total_value = sum(float(i.get("reward_amount", 0) or 0) for i in items)

    print(f"\n{'='*80}")
    print(f"  HUSTLER-1 OPPORTUNITY BOARD — {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"{'='*80}")
    for i, item in enumerate(items[:top_n]):
        reward = float(item.get("reward_amount", 0) or 0)
        cat = item.get("category", "?")[:10]
        title = (item.get("title", "") or "")[:70]
        icon = "💰" if reward >= 1000 else "🎯" if reward >= 200 else "🔍"
        print(f"  {icon} #{i+1:<2} ${reward:>10,.0f} [{cat:<10}] {title}")
    print(f"{'='*80}")
    print(f"  Total: {len(items)} opportunities | Combined value: ${total_value:,.0f}")
    print(f"{'='*80}\n")


# ─── CLI ───────────────────────────────────────────────────────

async def main():
    import argparse
    ap = argparse.ArgumentParser(description="HUSTLER-1 Crawler")
    ap.add_argument("--scan", action="store_true", help="Full crawl + optional extract")
    ap.add_argument("--extract", action="store_true", help="Extract from latest crawl only")
    ap.add_argument("--no-extract", action="store_true", help="Crawl only, skip LLM extraction")
    ap.add_argument("--report", action="store_true", help="Show latest results")
    args = ap.parse_args()

    if args.scan:
        # Phase 1: crawl (always fast)
        crawl_results, ts = await crawl_all()

        # Phase 2: extract (optional, slow with 22GB models on partial CPU)
        if not args.no_extract and crawl_results:
            items = extract_batch(crawl_results)
            if items:
                out = save_opportunities(items, ts)
                print_board(items)
            else:
                print("[HUSTLER-1] Extraction produced no results. Raw crawl saved. Re-run later with GPU free.")
        elif not crawl_results:
            print("[HUSTLER-1] No pages crawled successfully. Check network.")

    elif args.extract:
        raws = sorted(DATA_DIR.glob("crawl_raw_*.json"), reverse=True)
        if raws:
            crawl_results = json.loads(raws[0].read_text())
            items = extract_batch(crawl_results)
            if items:
                ts = datetime.now().strftime("%Y%m%d_%H%M")
                out = save_opportunities(items, ts)
                print_board(items)

    elif args.report:
        opps = sorted(DATA_DIR.glob("opportunities_*.json"), reverse=True)
        if opps:
            items = json.loads(opps[0].read_text())
            print_board(items)
        else:
            print("No extracted data yet. Run --scan first.")


if __name__ == "__main__":
    asyncio.run(main())
