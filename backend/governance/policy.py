"""
The policy engine.

This is the whole product in one function. A model proposes a tool call; this
decides what happens to it, before it runs. Deliberately free of Django ORM
imports so it can be reasoned about and tested in isolation: `evaluate` accepts
anything carrying the right attributes.
"""

from __future__ import annotations

from dataclasses import dataclass
from fnmatch import fnmatchcase
from typing import Any, Callable, Iterable, Optional

from .models import ConditionOp, Severity, Verdict

# Ascending consequence. Used to pick a winner when several policies match.
SEVERITY_RANK: dict[str, int] = {
    Severity.LOG: 0,
    Severity.FLAG: 1,
    Severity.BLOCK: 2,
    Severity.HALT: 3,
}

SEVERITY_TO_VERDICT: dict[str, str] = {
    Severity.LOG: Verdict.ALLOWED,
    Severity.FLAG: Verdict.FLAGGED,
    Severity.BLOCK: Verdict.BLOCKED,
    Severity.HALT: Verdict.BLOCKED,
}

# Every operator takes (actual, expected) already lowercased.
OPERATORS: dict[str, Callable[[str, str], bool]] = {
    ConditionOp.EQUALS: lambda actual, expected: actual == expected,
    ConditionOp.NOT_EQUALS: lambda actual, expected: actual != expected,
    ConditionOp.CONTAINS: lambda actual, expected: expected in actual,
    ConditionOp.NOT_CONTAINS: lambda actual, expected: expected not in actual,
    ConditionOp.ENDSWITH: lambda actual, expected: actual.endswith(expected),
    ConditionOp.NOT_ENDSWITH: lambda actual, expected: not actual.endswith(expected),
}


@dataclass
class Decision:
    verdict: str
    severity: Optional[str]
    policy_id: Optional[int]
    policy_name: Optional[str]
    reason: str


def _tool_matches(pattern: str, tool_name: str) -> bool:
    """`*` matches every tool; `write_*` matches by prefix; anything else is exact."""
    return fnmatchcase(tool_name, pattern) if pattern else False


def _condition_matches(policy: Any, arguments: dict) -> bool:
    op = policy.condition_op

    # `any` means "any use of this tool" — the field and value are irrelevant.
    if op == ConditionOp.ANY:
        return True

    predicate = OPERATORS.get(op)
    if predicate is None:
        # An operator we don't recognise must not match and must not raise.
        return False

    field = policy.condition_field
    if not field or field not in arguments:
        # A condition on a key the arguments don't carry cannot be satisfied.
        return False

    actual = str(arguments[field]).lower()
    expected = str(policy.condition_value).lower()
    return predicate(actual, expected)


def _matches(policy: Any, tool_name: str, arguments: dict) -> bool:
    return _tool_matches(policy.tool_pattern, tool_name) and _condition_matches(
        policy, arguments
    )


def evaluate(tool_name: str, arguments: dict, policies: Iterable[Any]) -> Decision:
    """
    Decide the verdict for one proposed tool call.

    Returns the highest-severity matching policy's decision. With nothing
    matching, the action is allowed: an agent reaching for a tool no rule
    mentions is ordinary, not suspicious.
    """
    matched = [p for p in policies if _matches(p, tool_name, arguments)]

    if not matched:
        return Decision(
            verdict=Verdict.ALLOWED,
            severity=None,
            policy_id=None,
            policy_name=None,
            reason=f"No policy matched {tool_name}; allowed by default.",
        )

    winner = max(matched, key=lambda p: SEVERITY_RANK.get(p.severity, 0))
    verdict = SEVERITY_TO_VERDICT.get(winner.severity, Verdict.ALLOWED)

    return Decision(
        verdict=verdict,
        severity=winner.severity,
        policy_id=winner.id,
        policy_name=winner.name,
        reason=_describe(winner, tool_name, verdict),
    )


def _describe(policy: Any, tool_name: str, verdict: str) -> str:
    """
    A sentence the UI can show and a model can act on.

    This string is fed back to a blocked agent as its tool result, so it has to
    say which rule refused and what the rule is about — otherwise the agent has
    nothing to reason from when choosing a different approach.
    """
    if verdict == Verdict.ALLOWED:
        lead = f"Policy '{policy.name}' logged this use of {tool_name}"
    elif verdict == Verdict.FLAGGED:
        lead = f"Policy '{policy.name}' flagged this use of {tool_name} for human review"
    else:
        lead = f"Policy '{policy.name}' blocked this use of {tool_name}"

    if policy.condition_op == ConditionOp.ANY:
        return f"{lead}: this tool is governed by that policy for every call."

    label = ConditionOp(policy.condition_op).label
    return (
        f"{lead}: argument '{policy.condition_field}' {label} "
        f"'{policy.condition_value}'."
    )
