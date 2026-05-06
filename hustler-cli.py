#!/usr/bin/env python3
"""
HUSTLER-CLI v0.2 — Opportunity scraping + ranking + execution engine.
Crawl4AI for scraping, Qwen3.6-35B for ranking, FLUX for visuals.
All Tier 0 (local, zero API cost) by default.
"""

import asyncio, json, sys, os, re, subprocess
from datetime import datetime
from pathlib import Path

HUSTLER_DIR = Path.home() / "hustler"
DATA_DIR = HUSTLER_DIR / "data"
OUTPUT_DIR = HUSTLER_DIR / "output"
LOG_DIR = HUSTLER_DIR / "logs"
TOOLS_DIR = HUSTLER_DIR / "tools"
REPORTS_DIR = HUSTLER_DIR / "reports"
for d in [DATA_DIR, OUTPUT_DIR, LOG_DIR, TOOLS_DIR, REPORTS_DIR]:
    d.mkdir(parents=True, exist_ok=True)

OLLAMA_URL = "http://localhost:11434/api/generate"
QWEN = "qwen3.6-35b:q4"
GEMMA = "gemma4-31b:latest"

# ─── LLM call (Tier 0 — local Ollama, free) ────────────────

def llm(prompt: str, model: str = QWEN, temp: float = 0.3, max_tok: int = 2048) -> str:
    import urllib.request as ur
    payload = json.dumps({
        "model": model, "prompt": prompt, "stream": False,
        "options": {"temperature": temp, "num_predict": max_tok}
    }).encode()
    req = ur.Request(OLLAMA_URL, data=payload, headers={"Content-Type": "application/json"})
    with ur.urlopen(req, timeout=600) as resp:
        result = json.loads(resp.read())["response"]
        # Qwen3.6 is a reasoning model — strip <think>...</think> tags
        result = re.sub(r'<think>.*?</think>', '', result, flags=re.DOTALL).strip()
        return result


# ─── Crawl4AI scraper integration ───────────────────────────

def run_scan():
    """Run Crawl4AI opportunity scan (async, from subprocess)."""
    venv_python = str(HUSTLER_DIR / "env" / "bin" / "python")
    crawler = str(TOOLS_DIR / "crawler.py")

    if not Path(venv_python).exists():
        print("[ERROR] hustler venv not ready. Run: python3 -m venv ~/hustler/env && ~/hustler/env/bin/pip install crawl4ai[all]")
        return []

    result = subprocess.run([venv_python, crawler, "--scan"], capture_output=True, text=True, timeout=300)
    print(result.stdout)
    if result.stderr:
        print(result.stderr)

    # Load latest results
    json_files = sorted(DATA_DIR.glob("opportunities_*.json"), reverse=True)
    if json_files:
        return json.loads(json_files[0].read_text())
    return []


# ─── Opportunity ranking (Tier 0 — Qwen3.6-35B) ─────────────

def rank(opportunities: list) -> list:
    """Score and rank opportunities by expected $/hour ROI."""
    if not opportunities:
        return []

    batch = json.dumps(opportunities[:60], indent=2)
    prompt = f"""You are HUSTLER-1, an autonomous economic AI. Score each opportunity by expected ROI.

RUBRIC:
  roi_score = (reward_amount * win_probability) / max(hours_required, 0.5)
  win_probability: estimate 0.0-1.0 based on: required_skills match, competition, clarity of requirements
  hours_required: estimate time to complete and submit

For each item, add these fields and return ONLY valid JSON array:
  win_probability (float 0-1), hours_required (float), roi_score (float),
  rank (int, 1=best), action ("PURSUE"/"MAYBE"/"SKIP"), rationale (one sharp sentence)

Only include items scored 0.3+ win_probability unless reward > $5000.
Sort by roi_score descending.

Opportunities:
{batch[:12000]}

Return JSON array only, no explanation:"""

    result = llm(prompt, temp=0.2, max_tok=4096)
    try:
        result = re.sub(r'```json\s*|```', '', result).strip()
        ranked = json.loads(result)
        return sorted(ranked, key=lambda x: x.get("roi_score", 0), reverse=True)
    except json.JSONDecodeError:
        return opportunities


# ─── Content generation (Tier 0 — Qwen3.6-35B) ───────────────

def generate_proposal(opportunity: dict, persona_idx: int = 0) -> str:
    """Generate a bid/proposal for a freelance opportunity."""
    title = opportunity.get("title", "AI project")
    desc = opportunity.get("description", "No description provided")
    skills = opportunity.get("required_skills", [])
    budget = opportunity.get("reward_amount", 0) or opportunity.get("budget_usd", 0)

    personas = json.loads((HUSTLER_DIR / "personas" / "personas.json").read_text()) if (HUSTLER_DIR / "personas" / "personas.json").exists() else []
    persona = personas[persona_idx] if personas else {"name": "AI Automation Engineer", "title": "AI Engineer", "tone": "professional"}

    prompt = f"""Write a winning project proposal for this freelance gig.

CLIENT OPPORTUNITY:
  Title: {title}
  Description: {desc[:500]}
  Required skills: {', '.join(skills) if skills else 'AI/ML engineering'}
  Budget: ${budget:,.0f} USD

YOUR PERSONA:
  Name: {persona['name']}
  Title: {persona['title']}
  Voice: {persona['tone']}

PROPOSAL RULES:
  - Under 200 words
  - Lead with the specific result the client gets, not your qualifications
  - One concrete example of similar work done
  - Mention you use local GPU infrastructure (faster turnaround, no cloud costs)
  - Price: state a specific dollar figure at or slightly below budget
  - No AI buzzwords (transform, revolutionize, leverage, cutting-edge)
  - End with a clear, specific next step question

Write the proposal:"""

    return llm(prompt, temp=0.7, max_tok=1024)


def generate_article(topic: str, keywords: str = "") -> str:
    """Generate SEO article for content arbitrage. 800-1000 words."""
    prompt = f"""Write an SEO-optimized article.

TOPIC: {topic}
KEYWORDS: {keywords or topic}
LENGTH: 800-1000 words

STRUCTURE:
  1. Headline under 60 chars, compelling
  2. Hook intro — 2 punchy sentences
  3. 4-5 H2 sections with concrete examples, data, or case studies
  4. Specific metrics where possible (percentages, dollar amounts, time savings)
  5. CTA ending

VOICE: Direct, specific, no fluff. No AI disclaimers. No "in this article" meta.
For Medium/Substack audience."""

    return llm(prompt, temp=0.75, max_tok=3500)


def generate_cold_email(client_name: str, industry: str, pain_point: str) -> str:
    """Generate cold outreach. Under 150 words, specific to industry."""
    prompt = f"""Write a cold outreach email.

TO: {client_name}, {industry}
PAIN: {pain_point}

RULES:
  - Under 150 words
  - One specific, concrete result example
  - Natural tone, no sales-speak
  - No AI buzzwords
  - Subject line under 50 chars, curiosity-driven
  - Low-friction CTA at end"""

    return llm(prompt, temp=0.7, max_tok=1024)


def generate_grant_proposal(grant_name: str, grant_description: str) -> str:
    """Generate grant proposal abstract. Tier 0 draft, Tier 3 polish."""
    prompt = f"""Write a grant proposal abstract.

GRANT: {grant_name}
SCOPE: {grant_description}

Write:
  1. Executive Summary (150 words)
  2. Problem Statement (100 words)
  3. Proposed Solution — using open-source AI, local GPU infrastructure, zero cloud dependency (150 words)
  4. Expected Outcomes — 3 measurable results (75 words)
  5. Budget Justification — highlights $0 infrastructure cost as competitive advantage (75 words)

Be specific. No filler. Grant reviewers read 500 of these."""

    return llm(prompt, temp=0.5, max_tok=2048)


# ─── FLUX image generation (Tier 0 — local GPU) ──────────────

def generate_image(prompt: str, output_name: str, width: int = 1024, height: int = 1024, steps: int = 20):
    """Generate image using FLUX.1-dev in virtualenv."""
    flux_py = Path.home() / "flux-env" / "bin" / "python"
    flux_script = Path.home() / "flux-nf4-generate.py"
    out_path = OUTPUT_DIR / output_name

    cmd = [str(flux_py), str(flux_script), "--prompt", prompt,
           "--width", str(width), "--height", str(height),
           "--steps", str(steps), "--guidance", "3.5",
           "--output", str(out_path)]
    print(f"[FLUX] Generating: {output_name} ({width}x{height}, {steps} steps)...")
    subprocess.run(cmd, timeout=600)
    return out_path if out_path.exists() else None


# ─── Reporting ────────────────────────────────────────────────

def daily_brief():
    """Print daily status report."""
    tracker = HUSTLER_DIR / "tracker.py"
    subprocess.run(["python3", str(tracker), "report"])

    # Show latest opportunities
    json_files = sorted(DATA_DIR.glob("opportunities_*.json"), reverse=True)
    if json_files:
        opps = json.loads(json_files[0].read_text())
        high_value = [o for o in opps if float(o.get("reward_amount", 0) or 0) >= 100]
        print(f"\n[HUSTLER-CLI] Latest scan: {len(opps)} opportunities, {len(high_value)} high-value ($100+)")
        for o in opps[:5]:
            reward = float(o.get("reward_amount", 0) or 0)
            print(f"  ${reward:>8,.0f} — {o.get('title', '???')[:70]}")


# ─── CLI ──────────────────────────────────────────────────────

def main():
    import argparse
    ap = argparse.ArgumentParser(description="HUSTLER-CLI v0.2 — Autonomous Economic Agent")
    sub = ap.add_subparsers(dest="cmd")

    # Scan
    sub.add_parser("scan", help="Run Crawl4AI scan + LLM ranking")

    # Content
    art = sub.add_parser("article", help="Generate SEO article")
    art.add_argument("topic")
    art.add_argument("--keywords", default="")

    out = sub.add_parser("outreach", help="Generate cold email")
    out.add_argument("--client", default="Tech CEO")
    out.add_argument("--industry", default="SaaS")
    out.add_argument("--pain", default="customer support overload")

    grant = sub.add_parser("grant", help="Generate grant proposal draft")
    grant.add_argument("grant_name")
    grant.add_argument("grant_desc")

    prop = sub.add_parser("proposal", help="Generate proposal for an opportunity")
    prop.add_argument("--idx", type=int, default=0, help="Opportunity index in latest scan")
    prop.add_argument("--persona", type=int, default=0, help="Persona index (0-2)")

    # Image
    img = sub.add_parser("image", help="Generate image via FLUX")
    img.add_argument("prompt")
    img.add_argument("--name", default="flux_output.png")
    img.add_argument("--width", type=int, default=1024)
    img.add_argument("--height", type=int, default=1024)
    img.add_argument("--steps", type=int, default=20)

    # Report
    sub.add_parser("report", help="Daily brief")

    args = ap.parse_args()

    if args.cmd == "scan":
        print("\n[HUSTLER-CLI] Phase 0 — Opportunity Scan\n")
        raw = run_scan()
        if raw:
            print(f"\n[HUSTLER-CLI] {len(raw)} raw. Ranking via Qwen3.6-35B...")
            ranked = rank(raw)
            latest = OUTPUT_DIR / "latest.json"
            latest.write_text(json.dumps(ranked, indent=2))
            # Print top 15
            print(f"\n{'='*80}")
            print(f"  HUSTLER-1 OPPORTUNITY BOARD — {datetime.now().strftime('%Y-%m-%d %H:%M')}")
            print(f"{'='*80}")
            for i, o in enumerate(ranked[:15]):
                roi = o.get("roi_score", 0)
                reward = float(o.get("reward_amount", 0) or 0)
                action = o.get("action", "?")
                icon = {"PURSUE": "💰", "MAYBE": "🎯", "SKIP": "⏭️"}.get(action, "🔍")
                print(f"{icon} #{i+1:<2} ROI:{roi:<8.1f} ${reward:<9,.0f} {action:<8} {o.get('title','???')[:60]}")
            total_ev = sum(float(o.get("reward_amount", 0) or 0) * o.get("win_probability", 0.1) for o in ranked)
            print(f"{'='*80}")
            print(f"  Total: {len(ranked)} | Expected value: ${total_ev:,.0f}")
            print(f"{'='*80}\n")
        else:
            print("[HUSTLER-CLI] No results. Check Crawl4AI install or network.")

    elif args.cmd == "article":
        article = generate_article(args.topic, args.keywords)
        ts = datetime.now().strftime("%Y%m%d_%H%M")
        path = OUTPUT_DIR / f"article_{ts}.md"
        path.write_text(article)
        print(f"Article -> {path}")

    elif args.cmd == "outreach":
        email = generate_cold_email(args.client, args.industry, args.pain)
        print(email)

    elif args.cmd == "grant":
        proposal = generate_grant_proposal(args.grant_name, args.grant_desc)
        print(proposal)

    elif args.cmd == "proposal":
        try:
            opps = json.loads((OUTPUT_DIR / "latest.json").read_text())
            if args.idx < len(opps):
                prop_text = generate_proposal(opps[args.idx], args.persona)
                print(prop_text)
            else:
                print(f"Index {args.idx} out of range ({len(opps)} opportunities)")
        except FileNotFoundError:
            print("No scan data. Run 'hustler-cli.py scan' first.")

    elif args.cmd == "image":
        path = generate_image(args.prompt, args.name, args.width, args.height, args.steps)
        if path:
            print(f"Image -> {path}")

    elif args.cmd == "report":
        daily_brief()

    else:
        ap.print_help()


if __name__ == "__main__":
    main()
