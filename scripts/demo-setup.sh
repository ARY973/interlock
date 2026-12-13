#!/usr/bin/env bash
#
# Everything that has to be true before you present, in one command.
#
# Usage:  bash scripts/demo-setup.sh
#
# It does NOT unlock the console. The operator key lives in your browser's
# own storage and is not a per-demo step: unlock once, don't clear site data,
# and it stays unlocked. Automating it would mean putting the key somewhere a
# script can read, which is a worse trade than one paste.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONSOLE="https://interlock.expo.app"

printf '\n=== 1. Which mode can this machine run? ===\n'
PYV="$(python3 -c 'import sys;print("%d.%d"%sys.version_info[:2])' 2>/dev/null || echo "none")"
MAJOR="${PYV%%.*}"; MINOR="${PYV##*.}"
if [ "$PYV" = "none" ]; then
  echo "  python3 not found — scripted mode only."
  MODE="scripted"
elif [ "$MAJOR" -ge 3 ] && [ "$MINOR" -ge 10 ]; then
  echo "  python3 $PYV — live mode available."
  MODE="live"
else
  echo "  python3 $PYV — too old for the model SDK."
  echo "  SCRIPTED MODE. Same check endpoint, same rules, same holds; only the"
  echo "  model's choices are pre-decided. Say so once on stage and move on."
  MODE="scripted"
fi

printf '\n=== 2. Is the API awake? ===\n'
START=$(date +%s)
if curl -fsS --max-time 45 "https://interlock-api-083a.onrender.com/api/stats/" >/dev/null 2>&1; then
  echo "  responding after $(( $(date +%s) - START ))s"
else
  echo "  !! THE API DID NOT ANSWER. Do not present until it does."
  echo "     Check the Render dashboard before anything else."
  exit 1
fi

printf '\n=== 3. Clear the stream ===\n'
bash "$ROOT/scripts/reset-demo.sh" | sed 's/^/  /'

printf '\n=== 4. Open what you need ===\n'
if command -v open >/dev/null 2>&1; then
  open "$CONSOLE" >/dev/null 2>&1 && echo "  console opened"
else
  echo "  (no browser on this machine) console: $CONSOLE"
fi

cat <<EOF

=== Ready ===

  Check the console says "Operator key accepted" under the title.
  If it doesn't, paste the key in once — it stays for next time.

  When you are ready to start the agents, in this terminal:

      bash scripts/demo-run.sh

  That is the only command you run in front of the room.
  Mode it will use: $MODE

EOF
