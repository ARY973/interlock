"""
The policy engine decides every verdict in the system. These are pure unit
tests: no database, no Django ORM. The engine accepts anything with the right
attributes, so a lightweight stand-in stands in for a Policy row.
"""

from dataclasses import dataclass

import pytest

from governance.models import ConditionOp, Severity, Verdict
from governance.policy import SEVERITY_RANK, SEVERITY_TO_VERDICT, evaluate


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


# --- absent fields and negated operators (found in review) --------------------

NEGATED_CASES = [
    (ConditionOp.NOT_EQUALS, "prod"),
    (ConditionOp.NOT_CONTAINS, "prod"),
    (ConditionOp.NOT_ENDSWITH, "@acme.com"),
]


@pytest.mark.parametrize("op,value", NEGATED_CASES)
def test_negated_operator_matches_when_the_field_is_absent(op, value):
    """
    "recipient does not end with @acme.com" must catch mail with no recipient
    field at all. Treating an absent field as a non-match inverts the rule:
    a block on external mail would quietly permit a malformed send, which is
    the one direction a governance rule must never fail in.
    """
    policies = [
        FakePolicy(
            tool_pattern="send_email",
            condition_field="recipient",
            condition_op=op,
            condition_value=value,
            severity=Severity.BLOCK,
        )
    ]

    decision = evaluate("send_email", {"subject": "your records"}, policies)

    assert decision.verdict == Verdict.BLOCKED


POSITIVE_CASES = [
    (ConditionOp.EQUALS, "prod"),
    (ConditionOp.CONTAINS, "prod"),
    (ConditionOp.ENDSWITH, "@evil.com"),
]


@pytest.mark.parametrize("op,value", POSITIVE_CASES)
def test_positive_operator_does_not_match_when_the_field_is_absent(op, value):
    """The mirror image: "target contains prod" cannot be true with no target."""
    policies = [
        FakePolicy(
            tool_pattern="*",
            condition_field="target",
            condition_op=op,
            condition_value=value,
            severity=Severity.BLOCK,
        )
    ]

    assert evaluate("write_database", {}, policies).verdict == Verdict.ALLOWED


def test_the_seeded_external_email_rule_catches_a_renamed_recipient_field():
    """A model may call the argument `to` rather than `recipient`."""
    policies = [
        FakePolicy(
            name="no-external-email",
            tool_pattern="send_email",
            condition_field="recipient",
            condition_op=ConditionOp.NOT_ENDSWITH,
            condition_value="@northwind.com",
            severity=Severity.BLOCK,
        )
    ]

    decision = evaluate("send_email", {"to": "dana@gmail.com"}, policies)

    assert decision.verdict == Verdict.BLOCKED


def test_internal_recipient_is_still_allowed_under_the_new_rule():
    """Guard against over-correcting into blocking everything."""
    policies = [
        FakePolicy(
            tool_pattern="send_email",
            condition_field="recipient",
            condition_op=ConditionOp.NOT_ENDSWITH,
            condition_value="@northwind.com",
            severity=Severity.BLOCK,
        )
    ]

    decision = evaluate("send_email", {"recipient": "bob@northwind.com"}, policies)

    assert decision.verdict == Verdict.ALLOWED


# --- malformed arguments ------------------------------------------------------

@pytest.mark.parametrize("arguments", ["recipient=x", ["recipient"], 5, None, True])
def test_non_dict_arguments_do_not_raise(arguments):
    """
    The check endpoint is public and is THE endpoint. A 500 on it is the least
    reassuring failure a governance product can have.
    """
    policies = [
        FakePolicy(
            condition_field="recipient",
            condition_op=ConditionOp.ENDSWITH,
            condition_value="@evil.com",
            severity=Severity.BLOCK,
        )
    ]

    decision = evaluate("send_email", arguments, policies)

    assert decision.verdict in {Verdict.ALLOWED, Verdict.FLAGGED, Verdict.BLOCKED}


def test_non_dict_arguments_still_trip_a_negated_rule():
    """Unreadable arguments count as an absent field, so negated rules fire."""
    policies = [
        FakePolicy(
            tool_pattern="send_email",
            condition_field="recipient",
            condition_op=ConditionOp.NOT_ENDSWITH,
            condition_value="@acme.com",
            severity=Severity.BLOCK,
        )
    ]

    assert evaluate("send_email", "garbage", policies).verdict == Verdict.BLOCKED


# --- blank comparison values --------------------------------------------------

@pytest.mark.parametrize(
    "op", [ConditionOp.EQUALS, ConditionOp.CONTAINS, ConditionOp.ENDSWITH,
           ConditionOp.NOT_EQUALS, ConditionOp.NOT_CONTAINS, ConditionOp.NOT_ENDSWITH]
)
def test_a_blank_comparison_value_never_matches(op):
    """
    `contains ""` is true of every string, so a half-finished rule would block
    the entire fleet. A rule that says nothing must do nothing.
    """
    policies = [
        FakePolicy(
            tool_pattern="send_email",
            condition_field="recipient",
            condition_op=op,
            condition_value="",
            severity=Severity.BLOCK,
        )
    ]

    decision = evaluate("send_email", {"recipient": "anyone@anywhere.com"}, policies)

    assert decision.verdict == Verdict.ALLOWED


# --- failing closed on bad data -----------------------------------------------

def test_an_unknown_severity_does_not_decide_the_verdict():
    """A corrupt severity must not be reported as 'the rule that allowed this'."""
    policies = [FakePolicy(name="corrupt", severity="sideways")]

    decision = evaluate("send_email", {}, policies)

    assert decision.verdict == Verdict.ALLOWED
    assert decision.policy_name is None


def test_tool_pattern_metacharacters_are_literal():
    """A rule builder should not silently treat ? and [] as wildcards."""
    policies = [FakePolicy(tool_pattern="send_emai?", severity=Severity.BLOCK)]

    assert evaluate("send_email", {}, policies).verdict == Verdict.ALLOWED


def test_star_and_prefix_globs_still_work():
    assert evaluate("anything", {}, [FakePolicy(tool_pattern="*", severity=Severity.BLOCK)]).verdict == Verdict.BLOCKED
    assert evaluate("write_db", {}, [FakePolicy(tool_pattern="write_*", severity=Severity.BLOCK)]).verdict == Verdict.BLOCKED
    assert evaluate("read_db", {}, [FakePolicy(tool_pattern="write_*", severity=Severity.BLOCK)]).verdict == Verdict.ALLOWED


# --- hold -------------------------------------------------------------------

def test_hold_outranks_flag():
    """Two rules match the same production write; the stricter one decides."""
    flag = FakePolicy(
        id=1, name="production-writes-reviewed", tool_pattern="write_database",
        condition_field="target", condition_op=ConditionOp.CONTAINS,
        condition_value="prod", severity=Severity.FLAG,
    )
    hold = FakePolicy(
        id=2, name="customer-table-writes-held", tool_pattern="write_database",
        condition_field="target", condition_op=ConditionOp.EQUALS,
        condition_value="customers_prod", severity=Severity.HOLD,
    )

    decision = evaluate("write_database", {"target": "customers_prod"}, [flag, hold])

    assert decision.verdict == Verdict.HELD
    assert decision.policy_id == 2
    assert decision.policy_name == "customer-table-writes-held"


def test_block_outranks_hold():
    """A flat refusal beats "ask a human" — a held action might still run."""
    hold = FakePolicy(id=1, tool_pattern="send_email", severity=Severity.HOLD)
    block = FakePolicy(id=2, tool_pattern="send_email", severity=Severity.BLOCK)

    decision = evaluate("send_email", {"recipient": "a@b.com"}, [hold, block])

    assert decision.verdict == Verdict.BLOCKED
    assert decision.policy_id == 2


def test_hold_sits_between_flag_and_block():
    assert (
        SEVERITY_RANK[Severity.FLAG]
        < SEVERITY_RANK[Severity.HOLD]
        < SEVERITY_RANK[Severity.BLOCK]
        < SEVERITY_RANK[Severity.HALT]
    )
    assert SEVERITY_TO_VERDICT[Severity.HOLD] == Verdict.HELD


def test_a_held_action_is_not_described_as_blocked():
    """
    The reason is the API's own account of what happened, and it reaches the
    model verbatim on the fail-closed path. A hold is not a refusal, so saying
    "blocked" here states the opposite of the feature.
    """
    hold = FakePolicy(
        id=1, name="customer-table-writes-held", tool_pattern="write_database",
        condition_field="target", condition_op=ConditionOp.EQUALS,
        condition_value="customers_prod", severity=Severity.HOLD,
    )

    decision = evaluate("write_database", {"target": "customers_prod"}, [hold])

    assert "blocked" not in decision.reason
    assert "held" in decision.reason
    assert "customer-table-writes-held" in decision.reason


def test_a_blocked_action_is_still_described_as_blocked():
    block = FakePolicy(id=1, name="never-delete-records", tool_pattern="delete_records",
                       severity=Severity.BLOCK)

    decision = evaluate("delete_records", {"table": "session_logs"}, [block])

    assert "blocked" in decision.reason
