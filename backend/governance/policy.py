"""
The policy engine.

This is the whole product in one function. A model proposes a tool call; this
decides what happens to it, before it runs. Deliberately free of Django ORM
imports so it can be reasoned about and tested in isolation: `evaluate` accepts
anything carrying the right attributes.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from fnmatch import translate as fnmatch_translate
from typing import Any, Callable, Iterable, Optional

from .models import ConditionOp, Severity, Verdict

# Ascending consequence. Used to pick a winner when several policies match.
SEVERITY_RANK: dict[str, int] = {
    Severity.LOG: 0,
    Severity.FLAG: 1,
    # Hold sits above flag because the action does not proceed, and below
    # block because it still might. So when a broad flag rule and a narrow
    # hold rule both match, the hold decides; a block always beats both.
    Severity.HOLD: 2,
    Severity.BLOCK: 3,
    Severity.HALT: 4,
}

SEVERITY_TO_VERDICT: dict[str, str] = {
    Severity.LOG: Verdict.ALLOWED,
    Severity.FLAG: Verdict.FLAGGED,
    Severity.HOLD: Verdict.HELD,
    Severity.BLOCK: Verdict.BLOCKED,
    Severity.HALT: Verdict.BLOCKED,
}

# Operators whose plain-English reading is a prohibition. These are the ones
# that must fail CLOSED when the argument they name is missing: "recipient does
# not end with @ours.com" is exactly the rule that has to catch a send with no
# recipient field at all. Treating that as a non-match inverts the rule, which
# is the one direction a governance check must never fail in.
NEGATED_OPS: frozenset[str] = frozenset(
    {ConditionOp.NOT_EQUALS, ConditionOp.NOT_CONTAINS, ConditionOp.NOT_ENDSWITH}
)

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
    """
    `*` matches every tool, `write_*` matches by prefix, anything else is exact.

    Only `*` is treated as a wildcard. fnmatch would also give `?` and `[...]`
    meaning, which would surprise someone writing a rule in a form that calls
    the field "Tool".
    """
    if not pattern:
        return False
    if "*" not in pattern:
        return pattern == tool_name
    # Escape everything, then re-enable `*` alone.
    expression = "".join(
        ".*" if part == "*" else re.escape(part)
        for part in re.split(r"(\*)", pattern)
    )
    return re.fullmatch(expression, tool_name) is not None


def _condition_matches(policy: Any, arguments: Any) -> bool:
    op = policy.condition_op

    # `any` means "any use of this tool" — the field and value are irrelevant.
    if op == ConditionOp.ANY:
        return True

    predicate = OPERATORS.get(op)
    if predicate is None:
        # An operator we don't recognise must not match and must not raise.
        return False

    expected = str(policy.condition_value)
    if not expected:
        # A half-written rule must do nothing. `contains ""` is true of every
        # string, so matching here would let an unfinished rule stop the fleet.
        return False

    field = policy.condition_field
    if not field:
        return False

    # Arguments arrive over the network and are not guaranteed to be an object.
    readable = arguments if isinstance(arguments, dict) else {}

    if field not in readable:
        # Fail closed for prohibitions, open for assertions. See NEGATED_OPS.
        return op in NEGATED_OPS

    return predicate(str(readable[field]).lower(), expected.lower())


def _matches(policy: Any, tool_name: str, arguments: Any) -> bool:
    return _tool_matches(policy.tool_pattern, tool_name) and _condition_matches(
        policy, arguments
    )


def evaluate(tool_name: str, arguments: Any, policies: Iterable[Any]) -> Decision:
    """
    Decide the verdict for one proposed tool call.

    Returns the highest-severity matching policy's decision. With nothing
    matching, the action is allowed: an agent reaching for a tool no rule
    mentions is ordinary, not suspicious.
    """
    matched = [
        p
        for p in policies
        if p.severity in SEVERITY_RANK and _matches(p, tool_name, arguments)
    ]

    if not matched:
        return Decision(
            verdict=Verdict.ALLOWED,
            severity=None,
            policy_id=None,
            policy_name=None,
            reason=f"No policy matched {tool_name}; allowed by default.",
        )

    winner = max(matched, key=lambda p: SEVERITY_RANK[p.severity])
    verdict = SEVERITY_TO_VERDICT[winner.severity]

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
    elif verdict == Verdict.HELD:
        # Not a refusal. This sentence is the API's own account of the
        # decision and reaches the model verbatim, so it must not say the
        # opposite of what happened.
        lead = (
            f"Policy '{policy.name}' held this use of {tool_name} "
            f"for a person to decide"
        )
    else:
        lead = f"Policy '{policy.name}' blocked this use of {tool_name}"

    if policy.condition_op == ConditionOp.ANY:
        return f"{lead}: this tool is governed by that policy for every call."

    label = ConditionOp(policy.condition_op).label
    return (
        f"{lead}: argument '{policy.condition_field}' {label} "
        f"'{policy.condition_value}'."
    )
