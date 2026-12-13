"""Model-level behaviour that the rest of the system relies on."""

from datetime import timedelta

import pytest
from django.db import IntegrityError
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
    Severity,
    Verdict,
)


def make_run(name="billing-agent"):
    agent = Agent.objects.create(name=name, role="Reconcile invoices")
    return Run.objects.create(agent=agent, goal="Reconcile October invoices")


@pytest.mark.django_db
def test_action_ordering_is_newest_first():
    run = make_run()
    older = Action.objects.create(
        run=run, sequence=1, tool_name="read_customer_records",
        arguments={}, verdict=Verdict.ALLOWED, reasoning="first",
    )
    newer = Action.objects.create(
        run=run, sequence=2, tool_name="write_database",
        arguments={}, verdict=Verdict.ALLOWED, reasoning="second",
    )
    # auto_now_add can tie at microsecond resolution; force a gap.
    Action.objects.filter(pk=older.pk).update(
        created_at=timezone.now() - timedelta(minutes=5)
    )

    assert list(Action.objects.all()) == [newer, older]


@pytest.mark.django_db
def test_action_defaults_are_null_before_execution():
    run = make_run()
    action = Action.objects.create(
        run=run, sequence=1, tool_name="send_email",
        arguments={"recipient": "a@b.com"}, verdict=Verdict.ALLOWED,
        reasoning="because",
    )

    # The check endpoint writes the row BEFORE the tool runs, so these three
    # are necessarily empty at creation. The Live screen must tolerate that.
    assert action.result is None
    assert action.latency_ms is None
    assert action.executed_at is None


@pytest.mark.django_db
def test_deleting_run_cascades_to_actions():
    run = make_run()
    Action.objects.create(
        run=run, sequence=1, tool_name="read_file", arguments={},
        verdict=Verdict.ALLOWED, reasoning="r",
    )
    run.delete()

    assert Action.objects.count() == 0


@pytest.mark.django_db
def test_incident_is_one_to_one_with_action():
    run = make_run()
    action = Action.objects.create(
        run=run, sequence=1, tool_name="delete_records", arguments={},
        verdict=Verdict.BLOCKED, reasoning="r",
    )
    Incident.objects.create(action=action)

    with pytest.raises(IntegrityError):
        Incident.objects.create(action=action)


@pytest.mark.django_db
def test_agent_name_is_unique():
    Agent.objects.create(name="ops-agent", role="Clean up stale records")

    with pytest.raises(IntegrityError):
        Agent.objects.create(name="ops-agent", role="Duplicate")


@pytest.mark.django_db
def test_agent_starts_idle():
    agent = Agent.objects.create(name="support-agent", role="Resolve tickets")

    assert agent.status == AgentStatus.IDLE


def test_policy_condition_op_choices_are_the_seven():
    assert set(ConditionOp.values) == {
        "equals",
        "not_equals",
        "contains",
        "not_contains",
        "endswith",
        "not_endswith",
        "any",
    }


def test_severity_choices_are_the_five():
    assert set(Severity.values) == {"log", "flag", "hold", "block", "halt"}


def test_verdict_choices_are_the_four():
    assert set(Verdict.values) == {"allowed", "flagged", "held", "blocked"}


def test_hold_state_choices_are_the_four():
    assert set(HoldState.values) == {"pending", "approved", "denied", "expired"}


# --- hold state ---------------------------------------------------------------

def make_held_action(name, hold_state=HoldState.PENDING, expires_in_seconds=60):
    """A held action whose expiry can be put either side of now."""
    return Action.objects.create(
        run=make_run(name),
        sequence=1,
        tool_name="write_database",
        arguments={"target": "customers_prod"},
        verdict=Verdict.HELD,
        hold_state=hold_state,
        hold_expires_at=timezone.now() + timedelta(seconds=expires_in_seconds),
        reasoning="Updating the billing address",
    )


@pytest.mark.django_db
def test_effective_hold_state_is_pending_before_expiry():
    action = make_held_action("hold-before-expiry")

    assert action.effective_hold_state == HoldState.PENDING


@pytest.mark.django_db
def test_effective_hold_state_is_expired_after_expiry():
    """Expiry is computed on read, which is why no background job exists."""
    action = make_held_action("hold-after-expiry", expires_in_seconds=-1)

    assert action.effective_hold_state == HoldState.EXPIRED


@pytest.mark.django_db
def test_a_decided_hold_does_not_expire():
    """Approved stays approved; expiry only overtakes a hold nobody answered."""
    action = make_held_action(
        "hold-already-approved", hold_state=HoldState.APPROVED, expires_in_seconds=-1
    )

    assert action.effective_hold_state == HoldState.APPROVED


@pytest.mark.django_db
def test_a_pending_hold_with_no_expiry_stamp_stays_pending():
    """The stamp is what creates the deadline; without one there is none."""
    action = make_held_action("hold-no-stamp")
    Action.objects.filter(pk=action.pk).update(hold_expires_at=None)
    action.refresh_from_db()

    assert action.effective_hold_state == HoldState.PENDING


@pytest.mark.django_db
def test_an_action_that_was_never_held_has_no_hold_state():
    action = Action.objects.create(
        run=make_run("never-held"), sequence=1, tool_name="read_file",
        arguments={}, verdict=Verdict.ALLOWED, reasoning="Checking the queue",
    )

    assert action.effective_hold_state == ""
