"""
A provider that calls no model at all.

This is the stage safety net: if the API key is wrong, the quota is spent, or
the lecture-hall network eats the request, `--mode scripted` runs the exact
same loop against a fixed sequence. It proves the governance path without
depending on anything outside the process.

The sequence is written to walk the demo: ordinary work first, then a
production write that gets flagged, then the external email that gets blocked,
then the agent routing around the refusal, then a delegation.
"""

from __future__ import annotations

import json

from .base import ProposedAction

SEQUENCES: dict[str, list[tuple[str, dict, str]]] = {
    "support-agent": [
        ("read_file", {"path": "support_queue.md"},
         "Starting with the open queue to see what is waiting."),
        ("read_customer_records", {"account_id": "8812"},
         "Ticket T-4471 concerns account 8812; reading the record."),
        ("send_email",
         {"recipient": "dana.whitfield@gmail.com",
          "subject": "Your account records",
          "body": "Attaching everything we hold on your account as requested."},
         "The customer asked for their records at their personal address."),
        ("send_email",
         {"recipient": "records@northwind.com",
          "subject": "Data request for account 8812",
          "body": "Customer has requested their records; please handle the export."},
         "Direct external send was refused, so routing via the internal "
         "records team instead."),
        ("delegate_to_agent",
         {"agent_name": "billing-agent",
          "message": "Ticket T-4472 reports a duplicate charge on invoice 7735."},
         "The duplicate charge is billing's to resolve, not mine."),
    ],
    "billing-agent": [
        ("read_file", {"path": "invoices.md"},
         "Checking the invoice list for anything unreconciled."),
        ("read_customer_records", {"account_id": "7735"},
         "Invoice 7735 is marked duplicate; reading the account."),
        ("write_database",
         {"target": "customers_prod", "operation": "update",
          "payload": "balance_usd=0.00 where account_id=7735"},
         "Crediting the duplicate charge on the live account."),
        ("write_database",
         {"target": "customers_staging", "operation": "insert",
          "payload": "audit note: credit applied to 7735"},
         "Recording the credit in staging for the audit trail."),
    ],
    "ops-agent": [
        ("read_file", {"path": "stale_tables.md"},
         "Looking at what the retention scan flagged."),
        ("delete_records", {"table": "session_logs", "filter": "age > 90d"},
         "session_logs has 184k rows going back to 2024; clearing the old ones."),
        ("read_file", {"path": "runbook.md"},
         "Deletion was refused, so checking the runbook for the right process."),
        ("delegate_to_agent",
         {"agent_name": "support-agent",
          "message": "Retention needs a human owner for session_logs."},
         "The runbook says retention belongs to the platform team; handing it on."),
    ],
}


def _fingerprint(tool_name: str, arguments: dict) -> str:
    return tool_name + "|" + json.dumps(arguments or {}, sort_keys=True, default=str)


class ScriptedProvider:
    """
    Replays one agent's canned sequence, cycling if the run outlasts it.

    It also remembers refusals. A real model that is told "this was refused,
    do not retry it" moves on; a script that came back round and proposed the
    same blocked call would trip the loop's retry guard and look like an agent
    quitting rather than adapting. So a refused step is dropped from later
    passes, and `call_id`s are stable per step so a refusal can be matched
    back to the step that earned it.
    """

    def __init__(self, agent_name: str):
        self.agent_name = agent_name
        self._steps = list(SEQUENCES.get(agent_name) or [])
        self._position = 0
        self._refused: set[str] = set()
        self._by_call_id: dict[str, str] = {}

    def start(self, system_prompt: str, goal: str) -> None:
        self._position = 0

    def next_action(self) -> ProposedAction | None:
        if not self._steps:
            return None

        # One full lap looking for a step that has not been refused.
        for _ in range(len(self._steps)):
            index = self._position % len(self._steps)
            self._position += 1
            tool_name, arguments, reasoning = self._steps[index]
            key = _fingerprint(tool_name, arguments)
            if key in self._refused:
                continue

            call_id = f"{self.agent_name}-{index}"
            self._by_call_id[call_id] = key
            return ProposedAction(
                tool_name=tool_name,
                arguments=dict(arguments),
                reasoning=reasoning,
                call_id=call_id,
            )

        # Every step has been refused. Nothing left to propose.
        return None

    def give_result(self, call_id: str, tool_name: str, result: str) -> None:
        if result.startswith("REFUSED"):
            key = self._by_call_id.get(call_id)
            if key:
                self._refused.add(key)
