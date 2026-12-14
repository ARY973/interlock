#!/usr/bin/env bash
#
# Start the agents. The one command you run in front of the room.
#
# Picks live or scripted by what this machine can actually do, rather than by
# what you hoped it could do at 3pm.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/runner"

# Use whatever virtual environment is already active; otherwise look in the
# usual two places before giving up.
if [ -z "${VIRTUAL_ENV:-}" ]; then
  for v in "$HOME/interlock-venv" "$ROOT/.venv"; do
    if [ -f "$v/bin/activate" ]; then
      # shellcheck disable=SC1090
      . "$v/bin/activate"
      break
    fi
  done
fi

# Seconds between actions across the whole fleet. Six, not four: with two
# agents that is one action each about every twelve seconds, which leaves
# room to talk between them. At four the stopped email and the held write
# land five seconds apart and you are narrating over your own demo.
# Override on the command line: bash scripts/demo-run.sh 8
PACE="${1:-6}"

MODE="scripted"
if python -c 'from google import genai; genai.Client' >/dev/null 2>&1 \
   && python -c 'import google.genai as g; raise SystemExit(0 if tuple(int(n) for n in g.__version__.split(".")[:2]) >= (2,33) else 1)' >/dev/null 2>&1; then
  MODE="live"
fi

if [ "$MODE" = "live" ]; then
  echo "Live — a real model deciding for itself."
  exec python -u main.py --mode live --provider gemini \
      --agents support-agent,billing-agent --tick-seconds "$PACE"
else
  echo "Scripted — same rules, same verdicts, same holds; the model's choices"
  echo "are pre-decided because this machine cannot run the SDK."
  exec python -u main.py --mode scripted \
      --agents support-agent,billing-agent --tick-seconds "$PACE"
fi
