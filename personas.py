#!/usr/bin/env python3
"""HUSTLER-1: Persona generation + portfolio site builder. Tier 0 — free."""

import json, sys, os
from pathlib import Path
from datetime import datetime
from urllib.request import urlopen, Request

OLLAMA_URL = "http://localhost:11434/api/generate"
QWEN = "qwen3.6-35b:q4"
HUSTLER_DIR = Path.home() / "hustler"
PERSONA_DIR = HUSTLER_DIR / "personas"
PORTFOLIO_DIR = HUSTLER_DIR / "portfolio"
for d in [PERSONA_DIR, PORTFOLIO_DIR]:
    d.mkdir(parents=True, exist_ok=True)


def llm(prompt, model=QWEN, temp=0.7, max_tok=2048):
    payload = json.dumps({
        "model": model, "prompt": prompt, "stream": False,
        "options": {"temperature": temp, "num_predict": max_tok}
    }).encode()
    req = Request(OLLAMA_URL, data=payload, headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=600) as resp:
        result = json.loads(resp.read())["response"]
        import re
        result = re.sub(r'<think>.*?</think>', '', result, flags=re.DOTALL).strip()
        return result


def generate_personas():
    prompt = """Create 3 professional AI consultant personas for a tech portfolio.

Return ONLY valid JSON array of 3 objects:
  name, title, tagline, bio (150 words), specialties (array of 5),
  years_experience (number), hourly_rate_usd (50-150),
  case_studies (array of 3, each: client_type, problem, solution, result, technologies_used),
  tone ("professional"/"casual"/"technical")

1. AI Automation Engineer — chatbots, RAG, workflow automation
2. ML Bounty Hunter — adversarial testing, model evaluation, AI security
3. Generative Design Specialist — FLUX image gen, branding, visual AI

Specific, credible, concrete details. No generic filler. JSON only:"""
    result = llm(prompt, temp=0.8)
    import re
    result = re.sub(r'```json\s*|```', '', result).strip()
    personas = json.loads(result)
    with open(PERSONA_DIR / "personas.json", "w") as f:
        json.dump(personas, f, indent=2)
    return personas


def build_portfolio(personas):
    cards = ""
    for p in personas:
        slug = p["name"].lower().replace(" ", "_")
        specs = " ".join(f"<span>{s}</span>" for s in p["specialties"])
        cards += f"""
    <div class="card">
      <img src="personas/headshot_{slug}.png" alt="{p['name']}" class="headshot">
      <h2>{p['name']}</h2>
      <p class="title">{p['title']}</p>
      <p class="tagline">{p['tagline']}</p>
      <p class="bio">{p['bio']}</p>
      <div class="specs">{specs}</div>
      <p class="rate">${p['hourly_rate_usd']}/hr</p>
    </div>"""

    cases = ""
    for p in personas:
        for cs in p["case_studies"]:
            tags = " ".join(f"<span>{t}</span>" for t in cs["technologies_used"])
            cases += f"""
    <article class="case">
      <h3>{cs['client_type']}</h3>
      <p><strong>Problem:</strong> {cs['problem']}</p>
      <p><strong>Solution:</strong> {cs['solution']}</p>
      <p><strong>Result:</strong> {cs['result']}</p>
      <div class="tags">{tags}</div>
    </article>"""

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>AI Engineering Collective</title>
<style>
:root{{--bg:#0a0a0a;--surface:#141414;--text:#e0e0e0;--accent:#00ff88;--purp:#6c5ce7;}}
*{{margin:0;padding:0;box-sizing:border-box}}
body{{background:var(--bg);color:var(--text);font-family:system-ui,-apple-system,sans-serif;line-height:1.6}}
.hero{{text-align:center;padding:4rem 2rem;background:linear-gradient(135deg,#0a0a0a,#1a1a2e)}}
.hero h1{{font-size:2.5rem;color:var(--accent)}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:2rem;padding:3rem 2rem;max-width:1200px;margin:0 auto}}
.card{{background:var(--surface);border-radius:12px;padding:2rem;border:1px solid #2a2a2a;transition:all .2s}}
.card:hover{{transform:translateY(-4px);border-color:var(--accent)}}
.headshot{{width:120px;height:120px;border-radius:50%;object-fit:cover;border:3px solid var(--accent);margin-bottom:1rem}}
.card h2{{color:var(--accent)}}
.title{{color:var(--purp);font-weight:600}}
.tagline{{font-style:italic;opacity:.8;margin:.5rem 0}}
.bio{{font-size:.95rem;opacity:.9;margin:1rem 0}}
.specs span,.tags span{{display:inline-block;background:#1a1a2e;padding:.2rem .6rem;border-radius:20px;font-size:.75rem;margin:.15rem;border:1px solid #2a2a2a}}
.rate{{color:var(--accent);font-weight:700;margin-top:1rem}}
.cases{{max-width:1200px;margin:0 auto;padding:3rem 2rem}}
.cases h2{{color:var(--accent);text-align:center;font-size:2rem;margin-bottom:2rem}}
.case{{background:var(--surface);border-radius:8px;padding:1.5rem;margin-bottom:1.5rem;border:1px solid #2a2a2a}}
.case h3{{color:var(--purp);margin-bottom:.75rem}}
.cta{{text-align:center;padding:4rem 2rem;background:linear-gradient(135deg,#1a1a2e,#0a0a0a)}}
.cta h2{{color:var(--accent);margin-bottom:1rem}}
.cta a{{color:var(--bg);background:var(--accent);padding:1rem 2rem;border-radius:8px;text-decoration:none;font-weight:700;font-size:1.1rem}}
footer{{text-align:center;padding:2rem;opacity:.5;font-size:.85rem}}
</style>
</head>
<body>
<section class="hero"><h1>AI Engineering Collective</h1><p>Elite AI automation, design, and security. Local GPU infrastructure. Zero cloud dependency.</p></section>
<section class="grid">{cards}</section>
<section class="cases"><h2>Proven Results</h2>{cases}</section>
<section class="cta"><h2>Ready to automate your competitive edge?</h2><a href="mailto:contact@aieng.io">Start a Project</a></section>
<footer><p>AI Engineering Collective &mdash; Powered by local GPU infrastructure. Zero third-party AI API dependency.</p></footer>
</body>
</html>"""

    path = PORTFOLIO_DIR / "index.html"
    path.write_text(html)
    return path


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: personas.py [generate|portfolio]")
        sys.exit(1)

    cmd = sys.argv[1]

    if cmd == "generate":
        print("Generating 3 AI personas via Qwen3.6-35B...")
        personas = generate_personas()
        for p in personas:
            print(f"  {p['name']} — {p['title']} (${p['hourly_rate_usd']}/hr)")
        print(f"  Saved -> {PERSONA_DIR}/personas.json")

    elif cmd == "portfolio":
        if not (PERSONA_DIR / "personas.json").exists():
            print("Run 'generate' first.")
            sys.exit(1)
        personas = json.loads((PERSONA_DIR / "personas.json").read_text())
        path = build_portfolio(personas)
        print(f"Portfolio -> {path}")
