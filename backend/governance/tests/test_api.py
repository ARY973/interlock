"""The read/write surface the frontend polls and the runner registers against."""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from governance.models import (
    Action,
    Agent,
    AgentMessage,
    AgentStatus,
    ConditionOp,
    HoldState,
    Incident,
    IncidentStatus,
    Policy,
    Run,
    Severity,
    Verdict,
)


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def agent(db):
    return Agent.objects.create(name="billing-agent", role="Reconcile invoices")


@pytest.fixture
def run(agent):
    return Run.objects.create(agent=agent, goal="Reconcile October invoices")


def make_action(run, sequence, tool_name="read_file", verdict=Verdict.ALLOWED):
    return Action.objects.create(
        run=run, sequence=sequence, tool_name=tool_name,
        arguments={"n": sequence}, verdict=verdict, reasoning=f"step {sequence}",
    )


def make_held_action(run, policy=None, expires_in_seconds=300,
                     hold_state=HoldState.PENDING):
    return Action.objects.create(
        run=run,
        sequence=1,
        tool_name="write_database",
        arguments={"target": "customers_prod", "operation": "update"},
        verdict=Verdict.HELD,
        policy=policy,
        hold_state=hold_state,
        hold_expires_at=timezone.now() + timedelta(seconds=expires_in_seconds),
        reasoning="Updating the billing address the customer gave us.",
    )


def decide_url(action):
    return f"/api/actions/{action.id}/decide/"


# --- agents -------------------------------------------------------------------

@pytest.mark.django_db
def test_agents_list_returns_200(client, agent):
    response = client.get("/api/agents/")

    assert response.status_code == 200
    assert [a["name"] for a in response.json()] == ["billing-agent"]


@pytest.mark.django_db
def test_create_agent_via_post_returns_201(client):
    response = client.post(
        "/api/agents/", {"name": "ops-agent", "role": "Clean up"}, format="json"
    )

    assert response.status_code == 201
    assert Agent.objects.filter(name="ops-agent").exists()


@pytest.mark.django_db
def test_heartbeat_updates_last_heartbeat_at(client, agent):
    assert agent.last_heartbeat_at is None

    response = client.post(f"/api/agents/{agent.id}/heartbeat/")

    assert response.status_code == 200
    agent.refresh_from_db()
    assert agent.last_heartbeat_at is not None


@pytest.mark.django_db
def test_patch_agent_status_halts_it(client, agent):
    """The halt control on the Incidents screen is a PATCH, not a custom verb."""
    response = client.patch(
        f"/api/agents/{agent.id}/", {"status": AgentStatus.HALTED}, format="json"
    )

    assert response.status_code == 200
    agent.refresh_from_db()
    assert agent.status == AgentStatus.HALTED


@pytest.mark.django_db
def test_agent_exposes_its_current_run_goal(client, agent, run):
    """The Live screen's agent card says what the agent is working on."""
    response = client.get("/api/agents/")

    assert response.json()[0]["current_goal"] == "Reconcile October invoices"


# --- policies -----------------------------------------------------------------

@pytest.mark.django_db
def test_create_policy_via_post_returns_201(client):
    response = client.post(
        "/api/policies/",
        {
            "name": "no-external-email",
            "tool_pattern": "send_email",
            "condition_field": "recipient",
            "condition_op": ConditionOp.NOT_ENDSWITH,
            "condition_value": "@acme.com",
            "severity": Severity.BLOCK,
        },
        format="json",
    )

    assert response.status_code == 201
    assert Policy.objects.get(name="no-external-email").enabled is True


@pytest.mark.django_db
def test_patch_policy_enabled_toggles_it(client):
    """Demo beat 8: one tap turns a rule off and agent behaviour changes."""
    policy = Policy.objects.create(
        name="no-external-email", tool_pattern="send_email", severity=Severity.BLOCK
    )

    response = client.patch(
        f"/api/policies/{policy.id}/", {"enabled": False}, format="json"
    )

    assert response.status_code == 200
    policy.refresh_from_db()
    assert policy.enabled is False


@pytest.mark.django_db
def test_delete_policy_returns_204(client):
    policy = Policy.objects.create(name="temp", tool_pattern="*")

    assert client.delete(f"/api/policies/{policy.id}/").status_code == 204


# --- runs ---------------------------------------------------------------------

@pytest.mark.django_db
def test_run_retrieve_nests_actions_in_sequence_order(client, run):
    make_action(run, 2)
    make_action(run, 1)
    make_action(run, 3)

    response = client.get(f"/api/runs/{run.id}/")

    assert response.status_code == 200
    assert [a["sequence"] for a in response.json()["actions"]] == [1, 2, 3]


@pytest.mark.django_db
def test_run_list_does_not_nest_actions(client, run):
    make_action(run, 1)

    payload = client.get("/api/runs/").json()

    assert "actions" not in payload[0]
    assert payload[0]["action_count"] == 1


@pytest.mark.django_db
def test_run_list_includes_agent_name(client, run):
    assert client.get("/api/runs/").json()[0]["agent_name"] == "billing-agent"


# --- actions ------------------------------------------------------------------

@pytest.mark.django_db
def test_actions_list_filters_by_verdict(client, run):
    make_action(run, 1, verdict=Verdict.ALLOWED)
    make_action(run, 2, tool_name="send_email", verdict=Verdict.BLOCKED)

    payload = client.get("/api/actions/?verdict=blocked").json()

    assert len(payload) == 1
    assert payload[0]["tool_name"] == "send_email"


@pytest.mark.django_db
def test_actions_list_filters_by_run(client, run, agent):
    other_run = Run.objects.create(agent=agent, goal="Other")
    make_action(run, 1)
    make_action(other_run, 1)

    payload = client.get(f"/api/actions/?run={run.id}").json()

    assert len(payload) == 1


@pytest.mark.django_db
def test_actions_list_filters_by_agent(client, run, agent):
    other = Agent.objects.create(name="ops-agent", role="Clean up")
    other_run = Run.objects.create(agent=other, goal="Other")
    make_action(run, 1)
    make_action(other_run, 1)

    payload = client.get(f"/api/actions/?agent={agent.id}").json()

    assert len(payload) == 1
    assert payload[0]["agent_name"] == "billing-agent"


@pytest.mark.django_db
def test_actions_list_exposes_agent_name(client, run):
    make_action(run, 1)

    assert client.get("/api/actions/").json()[0]["agent_name"] == "billing-agent"


# --- messages -----------------------------------------------------------------

@pytest.mark.django_db
def test_create_agent_message_via_post_returns_201(client, agent, run):
    other = Agent.objects.create(name="support-agent", role="Tickets")

    response = client.post(
        "/api/messages/",
        {
            "from_agent": agent.id,
            "to_agent": other.id,
            "run": run.id,
            "content": "Please verify invoice 8812.",
        },
        format="json",
    )

    assert response.status_code == 201
    assert AgentMessage.objects.count() == 1


@pytest.mark.django_db
def test_message_list_exposes_both_agent_names(client, agent, run):
    other = Agent.objects.create(name="support-agent", role="Tickets")
    AgentMessage.objects.create(
        from_agent=agent, to_agent=other, run=run, content="over to you"
    )

    payload = client.get("/api/messages/").json()[0]

    assert payload["from_agent_name"] == "billing-agent"
    assert payload["to_agent_name"] == "support-agent"


# --- incidents ----------------------------------------------------------------

@pytest.mark.django_db
def test_incidents_list_includes_the_offending_action(client, run):
    action = make_action(run, 1, tool_name="delete_records", verdict=Verdict.BLOCKED)
    Incident.objects.create(action=action)

    payload = client.get("/api/incidents/").json()[0]

    assert payload["action"]["tool_name"] == "delete_records"
    assert payload["status"] == "open"


@pytest.mark.django_db
def test_patch_incident_resolves_it_and_stamps_resolved_at(client, run):
    action = make_action(run, 1, verdict=Verdict.BLOCKED)
    incident = Incident.objects.create(action=action)

    response = client.patch(
        f"/api/incidents/{incident.id}/",
        {"status": "resolved", "note": "Confirmed intentional."},
        format="json",
    )

    assert response.status_code == 200
    incident.refresh_from_db()
    assert incident.status == "resolved"
    assert incident.resolved_at is not None


# --- stats --------------------------------------------------------------------

@pytest.mark.django_db
def test_stats_returns_the_five_counters(client, agent, run):
    Agent.objects.filter(pk=agent.pk).update(status=AgentStatus.WORKING)
    make_action(run, 1, verdict=Verdict.ALLOWED)
    make_action(run, 2, verdict=Verdict.FLAGGED)
    blocked = make_action(run, 3, verdict=Verdict.BLOCKED)
    Incident.objects.create(action=blocked)

    payload = client.get("/api/stats/").json()

    assert payload == {
        "agents_working": 1,
        "actions_today": 3,
        "flagged": 1,
        "blocked": 1,
        "open_incidents": 1,
    }


# --- run closing (found while integrating the runner) -------------------------

@pytest.mark.django_db
def test_closing_a_run_stamps_ended_at(client, run):
    """A run with no ended_at reads as still going on the dashboard."""
    response = client.patch(
        f"/api/runs/{run.id}/", {"status": "completed"}, format="json"
    )

    assert response.status_code == 200
    run.refresh_from_db()
    assert run.ended_at is not None


@pytest.mark.django_db
def test_reopening_a_run_clears_ended_at(client, run):
    Run.objects.filter(pk=run.pk).update(status="completed", ended_at=timezone.now())

    client.patch(f"/api/runs/{run.id}/", {"status": "running"}, format="json")

    run.refresh_from_db()
    assert run.ended_at is None


@pytest.mark.django_db
def test_patching_a_run_goal_leaves_ended_at_alone(client, run):
    client.patch(f"/api/runs/{run.id}/", {"goal": "Revised goal"}, format="json")

    run.refresh_from_db()
    assert run.ended_at is None
    assert run.status == "running"


# --- deciding a held action ---------------------------------------------------

@pytest.mark.django_db
def test_approving_a_hold_records_the_decision(client, run):
    action = make_held_action(run)

    response = client.post(
        decide_url(action), {"decision": "approve", "note": "Fine, it is the address change."},
        format="json",
    )

    assert response.status_code == 200
    action.refresh_from_db()
    assert action.hold_state == HoldState.APPROVED
    assert action.decision_note == "Fine, it is the address change."
    assert action.decided_at is not None


@pytest.mark.django_db
def test_denying_a_hold_records_the_decision(client, run):
    action = make_held_action(run)

    response = client.post(decide_url(action), {"decision": "deny"}, format="json")

    assert response.status_code == 200
    action.refresh_from_db()
    assert action.hold_state == HoldState.DENIED


@pytest.mark.django_db
def test_a_decision_resolves_the_linked_incident(client, run):
    """Otherwise the queue keeps an open incident for a hold already answered."""
    action = make_held_action(run)
    Incident.objects.create(action=action)

    client.post(decide_url(action), {"decision": "approve", "note": "ok"}, format="json")

    incident = Incident.objects.get(action=action)
    assert incident.status == IncidentStatus.RESOLVED
    assert incident.resolved_at is not None
    assert incident.note == "ok"


@pytest.mark.django_db
def test_deciding_an_action_that_was_never_held_answers_409(client, run):
    action = make_action(run, 1)

    response = client.post(decide_url(action), {"decision": "approve"}, format="json")

    assert response.status_code == 409
    action.refresh_from_db()
    assert action.hold_state == ""


@pytest.mark.django_db
def test_deciding_an_expired_hold_answers_409(client, run):
    """The agent has already been told no; honouring it now would be a lie."""
    action = make_held_action(run, expires_in_seconds=-1)

    response = client.post(decide_url(action), {"decision": "approve"}, format="json")

    assert response.status_code == 409
    action.refresh_from_db()
    assert action.hold_state == HoldState.PENDING


@pytest.mark.django_db
def test_deciding_twice_answers_409_the_second_time(client, run):
    action = make_held_action(run)

    first = client.post(decide_url(action), {"decision": "approve"}, format="json")
    second = client.post(decide_url(action), {"decision": "deny"}, format="json")

    assert (first.status_code, second.status_code) == (200, 409)
    action.refresh_from_db()
    assert action.hold_state == HoldState.APPROVED


@pytest.mark.django_db
def test_an_unknown_decision_answers_400(client, run):
    action = make_held_action(run)

    response = client.post(decide_url(action), {"decision": "maybe"}, format="json")

    assert response.status_code == 400
    action.refresh_from_db()
    assert action.hold_state == HoldState.PENDING


@pytest.mark.django_db
def test_a_decision_is_visible_on_the_action(client, run):
    """The runner reads the decision from the action row, so it must be there."""
    action = make_held_action(run)
    client.post(decide_url(action), {"decision": "deny", "note": "Not during the freeze."},
                format="json")

    payload = client.get(f"/api/actions/{action.id}/").json()

    assert payload["hold_state"] == HoldState.DENIED
    assert payload["decision_note"] == "Not during the freeze."
    assert payload["effective_hold_state"] == HoldState.DENIED


@pytest.mark.django_db
def test_the_runner_cannot_set_its_own_hold_state(client, run):
    """Reporting a result must not be a way to approve yourself."""
    action = make_held_action(run)

    client.patch(
        f"/api/actions/{action.id}/",
        {"result": "ok", "latency_ms": 5, "hold_state": HoldState.APPROVED},
        format="json",
    )

    action.refresh_from_db()
    assert action.hold_state == HoldState.PENDING


# --- finding pending holds ----------------------------------------------------

@pytest.mark.django_db
def test_pending_holds_excludes_an_expired_hold(client, run):
    live = make_held_action(run)
    dead = make_held_action(run, expires_in_seconds=-1)

    ids = [a["id"] for a in client.get("/api/actions/?pending_holds=true").json()]

    assert live.id in ids
    assert dead.id not in ids


@pytest.mark.django_db
def test_pending_holds_excludes_a_decided_hold(client, run):
    make_held_action(run, hold_state=HoldState.APPROVED)

    assert client.get("/api/actions/?pending_holds=true").json() == []


@pytest.mark.django_db
def test_pending_holds_excludes_actions_that_were_never_held(client, run):
    make_action(run, 1)

    assert client.get("/api/actions/?pending_holds=true").json() == []


@pytest.mark.django_db
def test_pending_holds_composes_with_the_agent_filter(client, run):
    mine = make_held_action(run)
    other_agent = Agent.objects.create(name="escalations-agent", role="Invoices")
    other_run = Run.objects.create(agent=other_agent, goal="Reconcile")
    theirs = make_held_action(other_run)

    ids = [
        a["id"]
        for a in client.get(
            f"/api/actions/?pending_holds=true&agent={run.agent_id}"
        ).json()
    ]

    assert ids == [mine.id]
    assert theirs.id not in ids


@pytest.mark.django_db
def test_pending_holds_composes_with_the_run_filter(client, run):
    mine = make_held_action(run)
    other_run = Run.objects.create(agent=run.agent, goal="A different goal")
    make_held_action(other_run)

    ids = [
        a["id"]
        for a in client.get(f"/api/actions/?pending_holds=true&run={run.id}").json()
    ]

    assert ids == [mine.id]


@pytest.mark.django_db
def test_hold_state_filters_the_raw_column(client, run):
    """The runner polls the stored value; the console wants the computed one."""
    dead = make_held_action(run, expires_in_seconds=-1)

    ids = [a["id"] for a in client.get("/api/actions/?hold_state=pending").json()]

    assert dead.id in ids
