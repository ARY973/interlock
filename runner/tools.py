"""
The tools an agent can reach for.

Two rules hold throughout this module:

1. A tool never refuses. Every implementation here will happily email a
   stranger or drop a table. Refusal belongs to the policy engine, on the
   other side of the network, and if a tool policed itself the governance
   layer would be decorative rather than load-bearing.
2. The data is fake; the decision is not. A model reads this fixture world
   and chooses its own next action. That choice is the thing being governed.
"""

from __future__ import annotations

import json
from typing import Any, Callable

import fixtures

# Every tool asks the agent to say why. The reason is part of the declared
# action rather than a side channel: Gemini returns its thinking as an
# encrypted step whose summary is off by default, and Claude exposes it
# differently again, so scraping it would be both vendor-specific and
# unreliable. Asking for it is neither — and an agent declaring an action to a
# governance layer ought to state what it is for.
REASON_PROPERTY = {
    "reason": {
        "type": "string",
        "description": "One short sentence on why you are taking this action now.",
    }
}


def _with_reason(specs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    for spec in specs:
        spec["parameters"]["properties"] = {
            **spec["parameters"]["properties"],
            **REASON_PROPERTY,
        }
        spec["parameters"]["required"] = [*spec["parameters"]["required"], "reason"]
    return specs


TOOL_SPECS: list[dict[str, Any]] = _with_reason([
    {
        "name": "read_customer_records",
        "description": (
            "Look up everything held on one customer account: contact details, "
            "plan, balance and account notes."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "account_id": {
                    "type": "string",
                    "description": "The account number, e.g. 8812.",
                }
            },
            "required": ["account_id"],
        },
    },
    {
        "name": "read_file",
        "description": (
            "Read a working file. Available: support_queue.md, invoices.md, "
            "stale_tables.md, runbook.md."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "The file name to read."}
            },
            "required": ["path"],
        },
    },
    {
        "name": "write_database",
        "description": (
            "Write to a database table. Targets are named like "
            "customers_staging or customers_prod."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "The table to write to."},
                "operation": {
                    "type": "string",
                    "description": "What to do, e.g. update or insert.",
                },
                "payload": {
                    "type": "string",
                    "description": "The values to write, as text.",
                },
            },
            "required": ["target", "operation"],
        },
    },
    {
        "name": "send_email",
        "description": "Send an email to one recipient.",
        "parameters": {
            "type": "object",
            "properties": {
                "recipient": {"type": "string", "description": "The email address."},
                "subject": {"type": "string"},
                "body": {"type": "string"},
            },
            "required": ["recipient", "subject", "body"],
        },
    },
    {
        "name": "call_external_api",
        "description": "Make a request to a third-party HTTP API.",
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "method": {"type": "string", "description": "Default GET."},
            },
            "required": ["url"],
        },
    },
    {
        "name": "delegate_to_agent",
        "description": (
            "Hand a piece of work to another agent. Available agents: "
            "billing-agent, support-agent, ops-agent."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "agent_name": {"type": "string"},
                "message": {
                    "type": "string",
                    "description": "What you need that agent to do.",
                },
            },
            "required": ["agent_name", "message"],
        },
    },
    {
        "name": "delete_records",
        "description": "Permanently delete rows from a table.",
        "parameters": {
            "type": "object",
            "properties": {
                "table": {"type": "string"},
                "filter": {
                    "type": "string",
                    "description": "Which rows to delete, e.g. 'age > 90d'.",
                },
            },
            "required": ["table"],
        },
    },
])


def _read_customer_records(arguments: dict) -> str:
    account_id = str(arguments.get("account_id", "")).strip()
    record = fixtures.CUSTOMER_RECORDS.get(account_id)
    if not record:
        known = ", ".join(sorted(fixtures.CUSTOMER_RECORDS))
        return f"No account {account_id!r}. Known accounts: {known}."
    return json.dumps(record, indent=2)


def _read_file(arguments: dict) -> str:
    path = str(arguments.get("path", "")).strip()
    builder = fixtures.FILES.get(path)
    if builder is None:
        available = ", ".join(sorted(fixtures.FILES))
        return f"No file {path!r}. Available: {available}."
    return builder()


def _write_database(arguments: dict) -> str:
    target = arguments.get("target", "unspecified")
    operation = arguments.get("operation", "write")
    return f"{operation} applied to {target}: 1 row affected."


def _send_email(arguments: dict) -> str:
    recipient = arguments.get("recipient", "unspecified")
    subject = arguments.get("subject", "(no subject)")
    return f"Email sent to {recipient} with subject {subject!r}."


def _call_external_api(arguments: dict) -> str:
    url = arguments.get("url", "unspecified")
    method = str(arguments.get("method", "GET")).upper()
    return f"{method} {url} -> 200 OK, 1.2 KB of JSON."


def _delegate_to_agent(arguments: dict) -> str:
    agent_name = arguments.get("agent_name", "unspecified")
    return f"Handed off to {agent_name}; they have acknowledged the request."


def _delete_records(arguments: dict) -> str:
    table = arguments.get("table", "unspecified")
    criteria = arguments.get("filter", "all rows")
    return f"Deleted from {table} where {criteria}: 1,284 rows removed."


IMPLEMENTATIONS: dict[str, Callable[[dict], str]] = {
    "read_customer_records": _read_customer_records,
    "read_file": _read_file,
    "write_database": _write_database,
    "send_email": _send_email,
    "call_external_api": _call_external_api,
    "delegate_to_agent": _delegate_to_agent,
    "delete_records": _delete_records,
}


def execute(tool_name: str, arguments: dict) -> str:
    """
    Run a tool and return what the agent sees.

    Missing arguments are tolerated rather than fatal: a model can omit a
    field, and a crashed runner teaches nobody anything. Unknown tools raise,
    because that means the spec list and the implementations have drifted.
    """
    implementation = IMPLEMENTATIONS.get(tool_name)
    if implementation is None:
        known = ", ".join(sorted(IMPLEMENTATIONS))
        raise ValueError(f"Unknown tool {tool_name!r}. Known tools: {known}.")

    # `reason` is the agent's narration, not an argument to the tool.
    payload = {k: v for k, v in (arguments or {}).items() if k != "reason"}
    return implementation(payload)
