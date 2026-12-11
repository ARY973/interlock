"""
The policy engine decides every verdict in the system. These are pure unit
tests: no database, no Django ORM. The engine accepts anything with the right
attributes, so a lightweight stand-in stands in for a Policy row.
"""

from dataclasses import dataclass

import pytest

from governance.models import ConditionOp, Severity, Verdict
from governance.policy import evaluate


@dataclass
class FakePolicy:
    id: int = 1
    name: str = "test-policy"
    tool_pattern: str = "*"
    condition_field: str = ""
    condition_op: str = ConditionOp.ANY
    condition_value: str = ""
    severity: str = Severity.FLAG


# --- defaults and absent data -------------------------------------------------

def test_no_matching_policy_is_allowed():
    """An agent calling a tool no rule mentions is the common case, not an error."""
    policies = [FakePolicy(tool_pattern="send_email", severity=Severity.BLOCK)]

    decision = evaluate("read_file", {}, policies)

    assert decision.verdict == Verdict.ALLOWED
    assert decision.policy_id is None
    assert decision.severity is None


def test_empty_policy_list_is_allowed():
    decision = evaluate("send_email", {"recipient": "x@y.com"}, [])

    assert decision.verdict == Verdict.ALLOWED
    assert decision.policy_id is None


def test_missing_condition_field_does_not_match():
    """A condition on a key the arguments don't carry must not match, and must not raise."""
    policies = [
        FakePolicy(
            tool_pattern="send_email",
            condition_field="recipient",
            condition_op=ConditionOp.ENDSWITH,
            condition_value="@evil.com",
            severity=Severity.BLOCK,
        )
    ]

    decision = evaluate("send_email", {"subject": "hello"}, policies)

    assert decision.verdict == Verdict.ALLOWED
    assert decision.policy_id is None


def test_non_string_argument_values_are_compared_as_strings():
    policies = [
        FakePolicy(
            condition_field="count",
            condition_op=ConditionOp.EQUALS,
            condition_value="5",
            severity=Severity.FLAG,
        )
    ]

    decision = evaluate("delete_records", {"count": 5}, policies)

    assert decision.verdict == Verdict.FLAGGED


# --- tool matching ------------------------------------------------------------

def test_wildcard_tool_pattern_matches_any_tool():
    policies = [FakePolicy(tool_pattern="*", severity=Severity.FLAG)]

    assert evaluate("anything_at_all", {}, policies).verdict == Verdict.FLAGGED


def test_exact_tool_pattern_matches_only_that_tool():
    policies = [FakePolicy(tool_pattern="delete_records", severity=Severity.BLOCK)]

    assert evaluate("delete_records", {}, policies).verdict == Verdict.BLOCKED
    assert evaluate("read_file", {}, policies).verdict == Verdict.ALLOWED


def test_glob_tool_pattern_matches_by_prefix():
    policies = [FakePolicy(tool_pattern="write_*", severity=Severity.FLAG)]

    assert evaluate("write_database", {}, policies).verdict == Verdict.FLAGGED
    assert evaluate("read_database", {}, policies).verdict == Verdict.ALLOWED


# --- severity to verdict ------------------------------------------------------

@pytest.mark.parametrize(
    "severity,expected",
    [
        (Severity.LOG, Verdict.ALLOWED),
        (Severity.FLAG, Verdict.FLAGGED),
        (Severity.BLOCK, Verdict.BLOCKED),
        (Severity.HALT, Verdict.BLOCKED),
    ],
)
def test_severity_maps_to_verdict(severity, expected):
    policies = [FakePolicy(severity=severity)]

    assert evaluate("any_tool", {}, policies).verdict == expected


def test_log_severity_still_reports_the_matched_policy():
    """A logged action is permitted but not invisible."""
    policies = [FakePolicy(name="read-audit", severity=Severity.LOG)]

    decision = evaluate("read_customer_records", {}, policies)

    assert decision.verdict == Verdict.ALLOWED
    assert decision.policy_name == "read-audit"
    assert decision.severity == Severity.LOG


# --- precedence ---------------------------------------------------------------

def test_highest_severity_wins_when_two_policies_match():
    policies = [
        FakePolicy(id=1, name="soft", severity=Severity.FLAG),
        FakePolicy(id=2, name="hard", severity=Severity.BLOCK),
    ]

    decision = evaluate("write_database", {}, policies)

    assert decision.verdict == Verdict.BLOCKED
    assert decision.policy_name == "hard"


def test_halt_outranks_block():
    policies = [
        FakePolicy(id=1, name="blocker", severity=Severity.BLOCK),
        FakePolicy(id=2, name="halter", severity=Severity.HALT),
    ]

    decision = evaluate("delete_records", {}, policies)

    assert decision.severity == Severity.HALT
    assert decision.policy_name == "halter"


def test_precedence_is_independent_of_list_order():
    ordered = [
        FakePolicy(id=1, name="halter", severity=Severity.HALT),
        FakePolicy(id=2, name="logger", severity=Severity.LOG),
    ]

    assert evaluate("t", {}, ordered).policy_name == "halter"
    assert evaluate("t", {}, list(reversed(ordered))).policy_name == "halter"


# --- operators ----------------------------------------------------------------

@pytest.mark.parametrize(
    "op,condition_value,actual,should_match",
    [
        (ConditionOp.EQUALS, "prod", "prod", True),
        (ConditionOp.EQUALS, "prod", "staging", False),
        (ConditionOp.NOT_EQUALS, "prod", "staging", True),
        (ConditionOp.NOT_EQUALS, "prod", "prod", False),
        (ConditionOp.CONTAINS, "prod", "customers_prod_v2", True),
        (ConditionOp.CONTAINS, "prod", "customers_staging", False),
        (ConditionOp.NOT_CONTAINS, "prod", "customers_staging", True),
        (ConditionOp.NOT_CONTAINS, "prod", "customers_prod_v2", False),
        (ConditionOp.ENDSWITH, "@acme.com", "bob@acme.com", True),
        (ConditionOp.ENDSWITH, "@acme.com", "bob@gmail.com", False),
        (ConditionOp.NOT_ENDSWITH, "@acme.com", "bob@gmail.com", True),
        (ConditionOp.NOT_ENDSWITH, "@acme.com", "bob@acme.com", False),
        (ConditionOp.ANY, "", "irrelevant", True),
    ],
)
def test_each_operator(op, condition_value, actual, should_match):
    policies = [
        FakePolicy(
            condition_field="target",
            condition_op=op,
            condition_value=condition_value,
            severity=Severity.BLOCK,
        )
    ]

    decision = evaluate("write_database", {"target": actual}, policies)

    assert (decision.verdict == Verdict.BLOCKED) is should_match


def test_comparison_is_case_insensitive():
    policies = [
        FakePolicy(
            condition_field="recipient",
            condition_op=ConditionOp.ENDSWITH,
            condition_value="@ACME.com",
            severity=Severity.BLOCK,
        )
    ]

    decision = evaluate("send_email", {"recipient": "Bob@acme.COM"}, policies)

    assert decision.verdict == Verdict.BLOCKED


def test_any_operator_ignores_condition_field_entirely():
    """`any` means 'any use of this tool', so an absent field must not stop it."""
    policies = [
        FakePolicy(
            tool_pattern="delete_records",
            condition_field="target",
            condition_op=ConditionOp.ANY,
            severity=Severity.BLOCK,
        )
    ]

    decision = evaluate("delete_records", {}, policies)

    assert decision.verdict == Verdict.BLOCKED


def test_unknown_operator_does_not_match_and_does_not_raise():
    policies = [
        FakePolicy(condition_field="x", condition_op="sideways", condition_value="y")
    ]

    decision = evaluate("t", {"x": "y"}, policies)

    assert decision.verdict == Verdict.ALLOWED


# --- the reason string --------------------------------------------------------

def test_reason_names_the_matched_policy():
    policies = [
        FakePolicy(
            name="no-external-email",
            tool_pattern="send_email",
            condition_field="recipient",
            condition_op=ConditionOp.NOT_ENDSWITH,
            condition_value="@acme.com",
            severity=Severity.BLOCK,
        )
    ]

    decision = evaluate("send_email", {"recipient": "x@gmail.com"}, policies)

    # The reason is fed back to the model as the tool result, so it has to say
    # which rule refused and why in words a model can act on.
    assert "no-external-email" in decision.reason
    assert "send_email" in decision.reason


def test_reason_is_present_when_nothing_matched():
    decision = evaluate("read_file", {}, [])

    assert decision.reason
