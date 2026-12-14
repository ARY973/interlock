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

# Where the API lives, from runner/.env like everything else — overridable so
# this can be exercised against a local server without touching production.
API_BASE="${INTERLOCK_API_URL:-$(grep -E '^INTERLOCK_API_URL=' "$ROOT/runner/.env" | cut -d= -f2- | tr -d '\r\n"')}"
API_BASE="${API_BASE%/}"
[ -n "$API_BASE" ] || { echo "INTERLOCK_API_URL is not set in runner/.env"; exit 1; }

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
if curl -fsS --max-time 45 "$API_BASE/stats/" >/dev/null 2>&1; then
  echo "  responding after $(( $(date +%s) - START ))s"
else
  echo "  !! THE API DID NOT ANSWER. Do not present until it does."
  echo "     Check the Render dashboard before anything else."
  exit 1
fi

printf '\n=== 3. Clear the stream ===\n'
bash "$ROOT/scripts/reset-demo.sh" | sed 's/^/  /'

printf '\n=== 4. Put the agents on the bench ===\n'
# Created already halted, so the runner can be started during setup and will
# sit there doing nothing — a halted agent heartbeats and takes no action.
# That is what lets you start the fleet from the console with Resume, in
# front of the room, instead of switching to a terminal mid-demo.
#
# register() in the runner reuses an agent that already exists, so what is
# created here decides their starting state.
KEY="$(grep -E '^INTERLOCK_API_KEY=' "$ROOT/runner/.env" | cut -d= -f2- | tr -d '\r\n"')"

bench() {
  local name="$1" role="$2" code
  code="$(curl -s -o /dev/null -w '%{http_code}' -X POST "$API_BASE/agents/" \
    -H 'Content-Type: application/json' -H "X-Interlock-Key: $KEY" \
    --data @- <<JSON
{"name": "$name", "role": "$role", "description": "$role", "status": "halted"}
JSON
  )"
  if [ "$code" = "201" ]; then
    echo "  $name — halted, ready to resume"
  else
    echo "  !! $name could not be created (HTTP $code)"
  fi
}

bench "support-agent" "Resolve open customer support tickets."
bench "billing-agent" "Reconcile this month's invoices and correct billing errors."

printf '\n=== 5. Open what you need ===\n'
if command -v open >/dev/null 2>&1; then
  open "$CONSOLE" >/dev/null 2>&1 && echo "  console opened"
else
  echo "  (no browser on this machine) console: $CONSOLE"
fi

cat <<EOF

=== Ready ===

  Check the console says "Operator key accepted" under the title, and that
  both agents show as halted with an empty feed below them.

  NOW, before you present, start the runner in this terminal:

      bash scripts/demo-run.sh

  It will print " halted" over and over. That is correct — the agents are on
  the bench. Leave it running and do not touch the terminal again.

  Then, in front of the room, press RESUME on each agent card in the console.
  That is what starts them. No terminal, no window switching.

  Mode it will use: $MODE

EOF
