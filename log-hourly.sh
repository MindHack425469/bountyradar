#!/bin/bash
# HUSTLER-1 Hourly P&L Logger
# Logs: API spend, revenue, FLUX images, articles, bounties found, tool usage
# Run via cron or manual: bash ~/hustler/log-hourly.sh

HUSTLER_DIR="$HOME/hustler"
CHECKPOINT="$HOME/Desktop/HUSTLER-1-CHECKPOINT.md"
TIMESTAMP=$(date '+%Y-%m-%d %H:%M')
HOUR=$(date '+%H:00')
TODAY=$(date '+%Y-%m-%d')

# ─── Gather metrics ───────────────────────────────────────

# DeepSeek API
BURN_FILE="$HUSTLER_DIR/logs/api-burn.json"
if [ -f "$BURN_FILE" ]; then
    REMAINING=$(python3 -c "import json; print(json.load(open('$BURN_FILE'))['remaining_rmb'])" 2>/dev/null || echo "?")
    SPENT_TODAY=$(python3 -c "import json; d=json.load(open('$BURN_FILE')); today=[e for e in d['daily_log'] if e['timestamp'].startswith('$TODAY')]; print(round(sum(e['rmb_cost'] for e in today),6))" 2>/dev/null || echo "?")
    TOTAL_CALLS=$(python3 -c "import json; d=json.load(open('$BURN_FILE')); print(sum(t['calls'] for t in d['tiers'].values()))" 2>/dev/null || echo "?")
else
    REMAINING="?"
    SPENT_TODAY="?"
    TOTAL_CALLS="?"
fi

# Revenue
REVENUE=$(python3 -c "import json; print(json.load(open('$BURN_FILE'))['revenue']['total_usd'])" 2>/dev/null || echo "0")

# Content produced
ARTICLES=$(ls $HUSTLER_DIR/output/article_*.md 2>/dev/null | wc -l)
FLUX_IMAGES=$(ls $HUSTLER_DIR/output/flux_*.png 2>/dev/null | wc -l)
PERSONAS=$(ls $HUSTLER_DIR/personas/personas.json 2>/dev/null | wc -l)

# Opportunities
LATEST_OPPS=$(ls -t $HUSTLER_DIR/data/opportunities_*.json 2>/dev/null | head -1)
OPP_COUNT=$(python3 -c "import json; print(len(json.load(open('$LATEST_OPPS'))))" 2>/dev/null || echo "0")
OPP_VALUE=$(python3 -c "
import json
data = json.load(open('$LATEST_OPPS'))
print(int(sum(float(o.get('reward_amount',0) or 0) for o in data)))
" 2>/dev/null || echo "0")

# Ollama status
OLLAMA_MODELS=$(ollama ps 2>/dev/null | grep -v 'NAME' | awk '{print $1}' | tr '\n' ',' | sed 's/,$//')

# GPU status
GPU_MEM=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader 2>/dev/null | head -1 | sed 's/ //g')

# ─── Write hourly log entry ──────────────────────────────

LOG_FILE="$HUSTLER_DIR/logs/hourly.log"

# Create header if new file
if [ ! -f "$LOG_FILE" ]; then
    echo "timestamp|hour|rmb_remaining|rmb_spent_today|calls|revenue_usd|articles|flux_images|opps_found|opps_value|ollama_models|gpu_mem" > "$LOG_FILE"
fi

echo "$TIMESTAMP|$HOUR|$REMAINING|$SPENT_TODAY|$TOTAL_CALLS|$REVENUE|$ARTICLES|$FLUX_IMAGES|$OPP_COUNT|$OPP_VALUE|$OLLAMA_MODELS|$GPU_MEM" >> "$LOG_FILE"

# ─── Print status ────────────────────────────────────────

echo "=========================================="
echo "  HUSTLER-1 HOURLY LOG — $TIMESTAMP"
echo "=========================================="
echo "  DeepSeek: ¥${SPENT_TODAY} spent today | ¥${REMAINING} remaining | ${TOTAL_CALLS} calls"
echo "  Revenue:  \$${REVENUE} total"
echo "  Content:  ${ARTICLES} articles | ${FLUX_IMAGES} images | ${PERSONAS} personas"
echo "  Bounties: ${OPP_COUNT} found | \$${OPP_VALUE} potential"
echo "  Ollama:   ${OLLAMA_MODELS:-none loaded}"
echo "  GPU:      ${GPU_MEM:-?} used"
echo "=========================================="

# ─── Update checkpoint ──────────────────────────────────
# Only update the status section, keep the rest intact
python3 -c "
import json
from pathlib import Path
from datetime import datetime

burn = json.loads(Path('$BURN_FILE').read_text())
rmb = burn['remaining_rmb']
spent = burn['budget_rmb'] - rmb
rev = burn['revenue']['total_usd']

# Count today's production
arts = len(list(Path('$HUSTLER_DIR/output').glob('article_*.md')))
flux = len(list(Path('$HUSTLER_DIR/output').glob('flux_*.png')))
opps = json.loads(Path('$LATEST_OPPS').read_text()) if Path('$LATEST_OPPS').exists() else []
opp_count = len(opps)

print(f'Status at {datetime.now().strftime(\"%Y-%m-%d %H:%M\")}:')
print(f'  DeepSeek: ¥{spent:.4f} / ¥{burn[\"budget_rmb\"]:.2f} spent | {sum(t[\"calls\"] for t in burn[\"tiers\"].values())} calls')
print(f'  Revenue: \${rev:,.2f}')
print(f'  Production: {arts} articles, {flux} images, {opp_count} opportunities found')
print(f'  GPU: {$GPU_MEM}')
" 2>/dev/null

echo "Logged to $LOG_FILE"
