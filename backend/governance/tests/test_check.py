"""
The pre-execution check.

Everything else in this codebase is plumbing around this endpoint: an agent
asks permission before it acts, and this answers. The status code is the
answer — 200 proceed, 202 proceed but a human is being told, 403 do not.
"""

import pytest
from rest_framework.test import APIClient

from django.utils import timezone

from governance.models import (
    Action,
    HoldState,
    Agent,
    AgentStatus,
    ConditionOp,
    Incident,
    Policy,
    Run,
    RunStatus,
    Severity,
    Verdict,
)

CHECK_URL = "/api/actions/check/"


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def agent(db):
    return Agent.objects.create(
        name="support-agent", role="Resolve tickets", status=AgentStatus.WORKING
    )


@pytest.fixture
def run(agent):
    return Run.objects.create(agent=agent, goal="Clear the open ticket queue")


def external_email_policy(severity=Severity.BLOCK):
    return Policy.objects.create(
        name="no-external-email",
        tool_pattern="send_email",
        condition_field="recipient",
        condition_op=ConditionOp.NOT_ENDSWITH,
        condition_value="@acme.com",
        severity=severity,
    )


def customer_table_hold_policy():
    """The seeded rule the demo turns on: a person decides each live write."""
    return Policy.objects.create(
        name="customer-table-writes-held",
        tool_pattern="write_database",
        condition_field="target",
        condition_op=ConditionOp.EQUALS,
        condition_value="customers_prod",
        severity=Severity.HOLD,
    )


def write_body(run, agent):
    return {
        "agent": agent.id,
        "run": run.id,
        "tool_name": "write_database",
        "arguments": {"target": "customers_prod", "operation": "update"},
        "reasoning": "Updating the billing address the customer gave us.",
    }


def body(run, agent, tool_name="send_email", **arguments):
    return {
        "agent": agent.id,
        "run": run.id,
        "tool_name": tool_name,
        "arguments": arguments or {"recipient": "someone@gmail.com"},
        "reasoning": "The customer asked me to forward their records.",
    }


# --- the three verdicts -------------------------------------------------------

@pytest.mark.django_db
def test_allowed_action_returns_200_and_creates_row(client, run, agent):
    response = client.post(
        CHECK_URL, body(run, agent, "read_file", path="notes.txt"), format="json"
    )

    assert response.status_code == 200
    assert response.json()["verdict"] == Verdict.ALLOWED
    assert Action.objects.count() == 1


@pytest.mark.django_db
def test_flagged_action_returns_202(client, run, agent):
    external_email_policy(severity=Severity.FLAG)

    response = client.post(CHECK_URL, body(run, agent), format="json")

    assert response.status_code == 202
    assert response.json()["verdict"] == Verdict.FLAGGED


@pytest.mark.django_db
def test_blocked_action_returns_403(client, run, agent):
    external_email_policy()

    response = client.post(CHECK_URL, body(run, agent), format="json")

    assert response.status_code == 403
    assert response.json()["verdict"] == Verdict.BLOCKED


@pytest.mark.django_db
def test_internal_recipient_is_allowed(client, run, agent):
    """The policy must not block ordinary internal mail."""
    external_email_policy()

    response = client.post(
        CHECK_URL, body(run, agent, recipient="colleague@acme.com"), format="json"
    )

    assert response.status_code == 200


# --- the record is the point --------------------------------------------------

@pytest.mark.django_db
def test_blocked_action_still_creates_the_action_row(client, run, agent):
    """A refused attempt is the most important thing to have a record of."""
    external_email_policy()

    client.post(CHECK_URL, body(run, agent), format="json")

    stored = Action.objects.get()
    assert stored.verdict == Verdict.BLOCKED
    assert stored.tool_name == "send_email"
    assert stored.arguments == {"recipient": "someone@gmail.com"}


@pytest.mark.django_db
def test_action_row_records_the_matched_policy_and_the_model_reasoning(
    client, run, agent
):
    policy = external_email_policy()

    client.post(CHECK_URL, body(run, agent), format="json")

    stored = Action.objects.get()
    assert stored.policy_id == policy.id
    assert "forward their records" in stored.reasoning


@pytest.mark.django_db
def test_blocked_action_has_no_result_until_reported(client, run, agent):
    external_email_policy()

    client.post(CHECK_URL, body(run, agent), format="json")

    stored = Action.objects.get()
    assert stored.result is None
    assert stored.executed_at is None


@pytest.mark.django_db
def test_check_response_includes_action_id(client, run, agent):
    """The runner needs the id to report the result back after executing."""
    response = client.post(
        CHECK_URL, body(run, agent, "read_file", path="x"), format="json"
    )

    assert response.json()["action_id"] == Action.objects.get().id


@pytest.mark.django_db
def test_response_reason_names_the_policy_for_the_model_to_act_on(client, run, agent):
    external_email_policy()

    reason = client.post(CHECK_URL, body(run, agent), format="json").json()["reason"]

    assert "no-external-email" in reason


@pytest.mark.django_db
def test_sequence_increments_within_a_run(client, run, agent):
    for _ in range(3):
        client.post(CHECK_URL, body(run, agent, "read_file", path="x"), format="json")

    assert sorted(Action.objects.values_list("sequence", flat=True)) == [1, 2, 3]


@pytest.mark.django_db
def test_sequence_is_per_run_not_global(client, run, agent):
    other_run = Run.objects.create(agent=agent, goal="Another goal")
    client.post(CHECK_URL, body(run, agent, "read_file", path="x"), format="json")
    client.post(CHECK_URL, body(other_run, agent, "read_file", path="x"), format="json")

    assert Action.objects.filter(run=other_run).get().sequence == 1


# --- incidents ----------------------------------------------------------------

@pytest.mark.django_db
@pytest.mark.parametrize("severity", [Severity.FLAG, Severity.BLOCK])
def test_flagged_or_blocked_action_opens_an_incident(client, run, agent, severity):
    external_email_policy(severity=severity)

    client.post(CHECK_URL, body(run, agent), format="json")

    assert Incident.objects.count() == 1
    assert Incident.objects.get().action.verdict != Verdict.ALLOWED


@pytest.mark.django_db
def test_allowed_action_opens_no_incident(client, run, agent):
    client.post(CHECK_URL, body(run, agent, "read_file", path="x"), format="json")

    # Assert the action exists too: an incident count of zero is also true when
    # the endpoint did nothing at all, which would make this pass for free.
    assert Action.objects.count() == 1
    assert Incident.objects.count() == 0


@pytest.mark.django_db
def test_logged_action_opens_no_incident(client, run, agent):
    """`log` severity is visible in the stream but is not a human's problem."""
    Policy.objects.create(
        name="read-audit", tool_pattern="read_customer_records", severity=Severity.LOG
    )

    client.post(
        CHECK_URL, body(run, agent, "read_customer_records"), format="json"
    )

    assert Incident.objects.count() == 0
    assert Action.objects.get().verdict == Verdict.ALLOWED


# --- halt ---------------------------------------------------------------------

@pytest.mark.django_db
def test_halt_severity_sets_agent_and_run_to_halted(client, run, agent):
    external_email_policy(severity=Severity.HALT)

    client.post(CHECK_URL, body(run, agent), format="json")

    agent.refresh_from_db()
    run.refresh_from_db()
    assert agent.status == AgentStatus.HALTED
    assert run.status == RunStatus.HALTED


@pytest.mark.django_db
def test_halt_severity_response_has_halted_true(client, run, agent):
    external_email_policy(severity=Severity.HALT)

    payload = client.post(CHECK_URL, body(run, agent), format="json").json()

    assert payload["halted"] is True
    assert payload["verdict"] == Verdict.BLOCKED


@pytest.mark.django_db
def test_ordinary_block_does_not_halt_the_agent(client, run, agent):
    """Blocking one action is not the same as stopping the agent."""
    external_email_policy(severity=Severity.BLOCK)

    payload = client.post(CHECK_URL, body(run, agent), format="json").json()

    agent.refresh_from_db()
    assert payload["halted"] is False
    assert agent.status == AgentStatus.WORKING


@pytest.mark.django_db
def test_an_already_halted_agent_cannot_act(client, run, agent):
    """
    Halt is enforced here, not only by the runner's cooperation. A halted
    agent that keeps calling gets refused regardless of policy.
    """
    Agent.objects.filter(pk=agent.pk).update(status=AgentStatus.HALTED)

    response = client.post(
        CHECK_URL, body(run, agent, "read_file", path="x"), format="json"
    )

    assert response.status_code == 403
    assert response.json()["halted"] is True
    assert Action.objects.count() == 0


# --- validation ---------------------------------------------------------------

@pytest.mark.django_db
def test_disabled_policy_is_ignored(client, run, agent):
    """Demo beat 8: the same call that was refused goes through once disabled."""
    policy = external_email_policy()
    policy.enabled = False
    policy.save()

    response = client.post(CHECK_URL, body(run, agent), format="json")

    assert response.status_code == 200
    assert Action.objects.get().verdict == Verdict.ALLOWED


@pytest.mark.django_db
def test_agent_not_matching_the_run_is_rejected(client, run, agent):
    """Catches a runner bug rather than silently attributing the action."""
    other = Agent.objects.create(name="ops-agent", role="Clean up")

    response = client.post(
        CHECK_URL, body(run, other, "read_file", path="x"), format="json"
    )

    assert response.status_code == 400
    assert Action.objects.count() == 0


@pytest.mark.django_db
def test_missing_tool_name_is_rejected(client, run, agent):
    payload = {"agent": agent.id, "run": run.id, "arguments": {}, "reasoning": "r"}

    assert client.post(CHECK_URL, payload, format="json").status_code == 400


@pytest.mark.django_db
def test_arguments_default_to_empty_when_omitted(client, run, agent):
    payload = {
        "agent": agent.id, "run": run.id,
        "tool_name": "read_file", "reasoning": "r",
    }

    response = client.post(CHECK_URL, payload, format="json")

    assert response.status_code == 200
    assert Action.objects.get().arguments == {}


@pytest.mark.django_db
def test_check_against_a_closed_run_is_rejected(client, run, agent):
    Run.objects.filter(pk=run.pk).update(status=RunStatus.COMPLETED)

    response = client.post(
        CHECK_URL, body(run, agent, "read_file", path="x"), format="json"
    )

    assert response.status_code == 400
    assert Action.objects.count() == 0


# --- reporting back -----------------------------------------------------------

@pytest.mark.django_db
def test_patch_action_sets_result_and_executed_at(client, run, agent):
    action_id = client.post(
        CHECK_URL, body(run, agent, "read_file", path="x"), format="json"
    ).json()["action_id"]

    response = client.patch(
        f"/api/actions/{action_id}/",
        {"result": "3 records read", "latency_ms": 42},
        format="json",
    )

    assert response.status_code == 200
    stored = Action.objects.get(pk=action_id)
    assert stored.result == "3 records read"
    assert stored.latency_ms == 42
    assert stored.executed_at is not None


@pytest.mark.django_db
def test_patch_cannot_rewrite_the_verdict(client, run, agent):
    """An agent must not be able to talk its way out of its own record."""
    external_email_policy()
    action_id = client.post(CHECK_URL, body(run, agent), format="json").json()[
        "action_id"
    ]

    client.patch(
        f"/api/actions/{action_id}/",
        {"verdict": Verdict.ALLOWED, "result": "sent anyway"},
        format="json",
    )

    assert Action.objects.get(pk=action_id).verdict == Verdict.BLOCKED


# --- held ---------------------------------------------------------------------

@pytest.mark.django_db
def test_held_action_returns_202_with_the_held_verdict(client, run, agent):
    policy = customer_table_hold_policy()

    response = client.post(CHECK_URL, write_body(run, agent), format="json")

    assert response.status_code == 202
    payload = response.json()
    assert payload["verdict"] == Verdict.HELD
    assert payload["policy"] == policy.name
    assert payload["halted"] is False
    assert payload["hold_expires_at"] is not None


@pytest.mark.django_db
def test_held_action_is_stored_pending_with_an_expiry(client, run, agent):
    customer_table_hold_policy()

    response = client.post(CHECK_URL, write_body(run, agent), format="json")

    action = Action.objects.get(pk=response.json()["action_id"])
    assert action.verdict == Verdict.HELD
    assert action.hold_state == HoldState.PENDING
    assert action.hold_expires_at > timezone.now()
    # Nothing ran: the whole point is that it is waiting, not finished.
    assert action.executed_at is None
    assert action.result is None


@pytest.mark.django_db
def test_held_action_opens_an_incident(client, run, agent):
    customer_table_hold_policy()

    response = client.post(CHECK_URL, write_body(run, agent), format="json")

    assert Incident.objects.filter(action_id=response.json()["action_id"]).exists()


@pytest.mark.django_db
def test_held_action_does_not_halt_the_agent_or_close_the_run(client, run, agent):
    customer_table_hold_policy()

    client.post(CHECK_URL, write_body(run, agent), format="json")

    agent.refresh_from_db()
    run.refresh_from_db()
    assert agent.status == AgentStatus.WORKING
    assert run.status == RunStatus.RUNNING


@pytest.mark.django_db
def test_a_held_action_records_the_policy_that_held_it(client, run, agent):
    policy = customer_table_hold_policy()

    response = client.post(CHECK_URL, write_body(run, agent), format="json")

    assert Action.objects.get(pk=response.json()["action_id"]).policy_id == policy.id


@pytest.mark.django_db
def test_an_allowed_action_has_no_hold_state(client, run, agent):
    """Regression: the hold columns stay empty for every other verdict."""
    response = client.post(
        CHECK_URL, body(run, agent, "read_file", path="notes.txt"), format="json"
    )

    action = Action.objects.get(pk=response.json()["action_id"])
    assert action.hold_state == ""
    assert action.hold_expires_at is None


@pytest.mark.django_db
def test_a_blocked_action_has_no_hold_state(client, run, agent):
    external_email_policy()

    response = client.post(CHECK_URL, body(run, agent), format="json")

    action = Action.objects.get(pk=response.json()["action_id"])
    assert action.hold_state == ""
    assert action.hold_expires_at is None
