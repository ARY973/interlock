"""
Who may change things.

This deployment is public and permanent, and the policy table is the product:
a stranger who can PATCH a policy to `log`, or DELETE it, has turned the
governance off. Reading stays open — a governance console that observers can
watch is the point — but every write needs the operator key.
"""

import pytest
from django.test import override_settings
from rest_framework.test import APIClient

from governance.models import Agent, Policy, Severity

KEY = "test-operator-key"
AUTH = {"HTTP_X_INTERLOCK_KEY": KEY}


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def policy(db):
    return Policy.objects.create(
        name="no-external-email", tool_pattern="send_email", severity=Severity.BLOCK
    )


@pytest.fixture
def agent(db):
    return Agent.objects.create(name="support-agent", role="Tickets")


# --- reads stay open ----------------------------------------------------------

@override_settings(INTERLOCK_API_KEY=KEY)
@pytest.mark.django_db
@pytest.mark.parametrize(
    "path", ["/api/agents/", "/api/policies/", "/api/runs/", "/api/actions/",
             "/api/incidents/", "/api/messages/", "/api/stats/"]
)
def test_anonymous_reads_are_allowed(client, path):
    assert client.get(path).status_code == 200


# --- writes are refused without the key ---------------------------------------

@override_settings(INTERLOCK_API_KEY=KEY)
@pytest.mark.django_db
def test_anonymous_cannot_delete_a_policy(client, policy):
    assert client.delete(f"/api/policies/{policy.id}/").status_code == 403
    assert Policy.objects.filter(pk=policy.pk).exists()


@override_settings(INTERLOCK_API_KEY=KEY)
@pytest.mark.django_db
def test_anonymous_cannot_weaken_a_policy(client, policy):
    """The attack that matters: turn the blocking rule into a logging one."""
    response = client.patch(
        f"/api/policies/{policy.id}/", {"severity": "log"}, format="json"
    )

    assert response.status_code == 403
    policy.refresh_from_db()
    assert policy.severity == Severity.BLOCK


@override_settings(INTERLOCK_API_KEY=KEY)
@pytest.mark.django_db
def test_anonymous_cannot_disable_a_policy(client, policy):
    assert client.patch(
        f"/api/policies/{policy.id}/", {"enabled": False}, format="json"
    ).status_code == 403


@override_settings(INTERLOCK_API_KEY=KEY)
@pytest.mark.django_db
def test_anonymous_cannot_delete_an_agent_and_its_audit_trail(client, agent):
    assert client.delete(f"/api/agents/{agent.id}/").status_code == 403
    assert Agent.objects.filter(pk=agent.pk).exists()


@override_settings(INTERLOCK_API_KEY=KEY)
@pytest.mark.django_db
def test_anonymous_cannot_halt_an_agent(client, agent):
    assert client.patch(
        f"/api/agents/{agent.id}/", {"status": "halted"}, format="json"
    ).status_code == 403


@override_settings(INTERLOCK_API_KEY=KEY)
@pytest.mark.django_db
def test_anonymous_cannot_inject_an_action(client, agent):
    assert client.post("/api/actions/check/", {}, format="json").status_code == 403


@override_settings(INTERLOCK_API_KEY=KEY)
@pytest.mark.django_db
def test_a_wrong_key_is_refused(client, policy):
    assert client.delete(
        f"/api/policies/{policy.id}/", HTTP_X_INTERLOCK_KEY="wrong"
    ).status_code == 403


# --- the key works ------------------------------------------------------------

@override_settings(INTERLOCK_API_KEY=KEY)
@pytest.mark.django_db
def test_the_key_permits_a_write(client, policy):
    response = client.patch(
        f"/api/policies/{policy.id}/", {"enabled": False}, format="json", **AUTH
    )

    assert response.status_code == 200
    policy.refresh_from_db()
    assert policy.enabled is False


@override_settings(INTERLOCK_API_KEY=KEY)
@pytest.mark.django_db
def test_the_key_permits_a_policy_check(client, agent):
    from governance.models import Run

    run = Run.objects.create(agent=agent, goal="g")
    response = client.post(
        "/api/actions/check/",
        {"agent": agent.id, "run": run.id, "tool_name": "read_file",
         "arguments": {}, "reasoning": "r"},
        format="json", **AUTH,
    )

    assert response.status_code == 200


# --- the unconfigured case ----------------------------------------------------

@override_settings(INTERLOCK_API_KEY="", DEBUG=True)
@pytest.mark.django_db
def test_local_development_without_a_key_can_still_write(client, policy):
    """Unset key in DEBUG means local work needs no ceremony."""
    assert client.patch(
        f"/api/policies/{policy.id}/", {"enabled": False}, format="json"
    ).status_code == 200


@override_settings(INTERLOCK_API_KEY="", DEBUG=False)
@pytest.mark.django_db
def test_production_without_a_key_refuses_every_write(client, policy):
    """A misconfigured deployment must fail closed, never wide open."""
    assert client.delete(f"/api/policies/{policy.id}/").status_code == 403
    assert client.patch(
        f"/api/policies/{policy.id}/", {"enabled": False},
        format="json", HTTP_X_INTERLOCK_KEY="anything",
    ).status_code == 403


# --- the browser has to be allowed to SEND the key (found on deploy) ---------

def test_the_operator_key_header_is_cors_allowed():
    """
    django-cors-headers only permits a fixed default set of request headers.
    A custom one is blocked by the browser's preflight unless it is added, so
    on a cross-origin deployment every write from the console would fail —
    while local development, same-origin, would look perfectly fine.
    """
    from django.conf import settings

    assert "x-interlock-key" in [h.lower() for h in settings.CORS_ALLOW_HEADERS]
