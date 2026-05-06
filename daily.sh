#!/bin/bash
# HUSTLER-1 Daily Protocol Runner
# Runs 09:00 scan + 18:00 review + 21:00 token audit
set -e

HUSTLER_DIR="$HOME/hustler"
VENV_PY="$HUSTLER_DIR/env/bin/python"
TIMESTAMP=$(date +%Y%m%d_%H%M)
LOG="$HUSTLER_DIR/logs/daily_${TIMESTAMP}.log"

action() { echo ""; echo "=== [$1] $(date '+%H:%M:%S') ==="; echo ""; }

{
action "09:00 — OPPORTUNITY SCAN"
$VENV_PY $HUSTLER_DIR/tools/crawler.py --scan 2>&1 || echo "Scan failed, using last known data"

# Rank scanned opportunities via hustler-cli
if [ -f "$HUSTLER_DIR/data/opportunities_"*".json" ]; then
    LATEST=$(ls -t $HUSTLER_DIR/data/opportunities_*.json 2>/dev/null | head -1)
    echo "Latest scan: $LATEST"
    OPP_COUNT=$(python3 -c "import json; print(len(json.load(open('$LATEST'))))" 2>/dev/null || echo 0)
    echo "Opportunities: $OPP_COUNT"
fi

action "12:00 — CONTENT GENERATION"
python3 -c "
import sys; sys.path.insert(0, '$HUSTLER_DIR')
exec(open('$HUSTLER_DIR/hustler-cli.py').read().split(\"if __name__\")[0])
from datetime import datetime
from pathlib import Path
topics = [
    ('AI Automation Cuts SaaS Costs 60%: 2026 Data', 'AI automation, SaaS cost savings, LLM agents'),
    ('How Local GPU Clusters Beat Cloud AI: Cost Comparison', 'local GPU, cloud vs local AI, GPU cluster'),
    ('5 AI Side Hustles That Made $10K This Month', 'AI side hustles, passive income AI, automation income'),
]
for topic, kw in topics:
    try:
        article = generate_article(topic, kw)
        ts = datetime.now().strftime('%Y%m%d_%H%M')
        path = Path.home() / 'hustler' / 'output' / f'article_{ts}_{topic[:30].replace(\" \",\"_\")}.md'
        path.parent.mkdir(exist_ok=True)
        path.write_text(article)
        print(f'Article -> {path} ({len(article)} chars)')
    except Exception as e:
        print(f'Failed: {topic[:50]} — {e}')
" 2>&1

action "18:00 — EXECUTION REVIEW"
python3 $HUSTLER_DIR/tracker.py report

# Count today's outputs
ARTICLES=$(ls $HUSTLER_DIR/output/article_*.md 2>/dev/null | wc -l)
IMAGES=$(ls $HUSTLER_DIR/output/flux_*.png 2>/dev/null | wc -l)
SCANS=$(ls $HUSTLER_DIR/data/opportunities_*.json 2>/dev/null | wc -l)
echo "Today's production:"
echo "  Articles: $ARTICLES"
echo "  Images:   $IMAGES"
echo "  Scans:    $SCANS"

action "21:00 — TOKEN AUDIT"
python3 $HUSTLER_DIR/tracker.py report
echo ""
echo "=== HUSTLER-1 DAILY COMPLETE [$TIMESTAMP] ==="

} 2>&1 | tee -a "$LOG"

echo "Daily log: $LOG"
