#!/usr/bin/env bash
#
# Clear the stream so a demo starts on an empty screen.
#
# Deleting the agents is the whole job: runs, actions, messages and incidents
# all hang off an agent and go with it. Policies are deliberately NOT touched
# — they are the thing being demonstrated, and a human may have turned one off
# on purpose. The runner re-registers its agents the moment it starts.
#
# Usage:  bash scripts/reset-demo.sh
#
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="$ROOT/runner/.env"

[ -f "$ENV_FILE" ] || { echo "No runner/.env — cannot find the API URL or key."; exit 1; }

API="${INTERLOCK_API_URL:-$(grep -E '^INTERLOCK_API_URL=' "$ENV_FILE" | cut -d= -f2- | tr -d '\r\n"' )}"
KEY="$(grep -E '^INTERLOCK_API_KEY=' "$ENV_FILE" | cut -d= -f2- | tr -d '\r\n"' )"
API="${API%/}"

[ -n "$API" ] || { echo "INTERLOCK_API_URL is not set in runner/.env"; exit 1; }
[ -n "$KEY" ] || { echo "INTERLOCK_API_KEY is not set in runner/.env"; exit 1; }

echo "Resetting $API"

IDS="$(curl -fsS "$API/agents/" | python3 -c 'import sys,json;print(" ".join(str(a["id"]) for a in json.load(sys.stdin)))')"

if [ -z "$IDS" ]; then
  echo "  no agents to remove"
else
  for id in $IDS; do
    CODE="$(curl -s -o /dev/null -w '%{http_code}' -X DELETE "$API/agents/$id/" -H "X-Interlock-Key: $KEY")"
    echo "  agent $id removed (HTTP $CODE)"
  done
fi

echo
curl -fsS "$API/stats/" | python3 -c '
import sys, json
s = json.load(sys.stdin)
print("  actions today  :", s["actions_today"])
print("  stopped        :", s["blocked"])
print("  open incidents :", s["open_incidents"])
'
curl -fsS "$API/policies/" | python3 -c '
import sys, json
d = json.load(sys.stdin)
print("  policies kept  :", len(d))
for p in d:
    print("     %-32s %-6s %s" % (p["name"], p["severity"], "on" if p["enabled"] else "OFF"))
'
echo
echo "Ready. Start the runner and the stream begins from nothing."
