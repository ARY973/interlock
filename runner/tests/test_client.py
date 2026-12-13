"""
The runner's side of the API.

These tests exist for one reason: `check` is the only place in the runner that
interprets the server's answer, and misreading it is the one bug that would
let an action run that should not have. A fake session stands in for the
network so every status code and body combination is reachable.
"""

import json

import pytest

from client import CheckResult, InterlockClient


class FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload
        self.text = json.dumps(payload)

    def json(self):
        return self._payload


class FakeSession:
    """Queues responses and records what was asked for."""

    def __init__(self):
        self.headers = {}
        self.queued = []
        self.calls = []

    def respond(self, status_code, payload):
        self.queued.append(FakeResponse(status_code, payload))

    def _answer(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        if not self.queued:
            raise AssertionError(f"unexpected {method} {url}")
        return self.queued.pop(0)

    def post(self, url, **kwargs):
        return self._answer("POST", url, **kwargs)

    def request(self, method, url, **kwargs):
        return self._answer(method, url, **kwargs)


@pytest.fixture
def client():
    instance = InterlockClient("https://example.test/api/", api_key="operator-key")
    instance.session = FakeSession()
    return instance


def check(client):
    return client.check(1, 2, "write_database", {"target": "customers_prod"}, "why")


def held_payload(**overrides):
    payload = {
        "action_id": 7,
        "verdict": "held",
        "policy": "customer-table-writes-held",
        "reason": "A person decides this one.",
        "halted": False,
        "hold_expires_at": "2026-12-13T23:59:00Z",
    }
    payload.update(overrides)
    return payload


# --- the four verdicts --------------------------------------------------------

def test_check_accepts_a_held_verdict(client):
    client.session.respond(202, held_payload())

    result = check(client)

    assert result.held is True
    assert result.blocked is False
    assert result.action_id == 7
    assert result.hold_expires_at == "2026-12-13T23:59:00Z"


def test_an_allowed_verdict_is_neither_held_nor_blocked(client):
    client.session.respond(200, {"action_id": 1, "verdict": "allowed",
                                 "reason": "", "halted": False})

    result = check(client)

    assert (result.held, result.blocked) == (False, False)


def test_a_blocked_verdict_is_blocked_and_not_held(client):
    client.session.respond(403, {"action_id": 1, "verdict": "blocked",
                                 "reason": "No external mail.", "halted": False})

    result = check(client)

    assert (result.held, result.blocked) == (False, True)


# --- disagreement and nonsense ------------------------------------------------

def test_a_403_still_overrides_a_disagreeing_body(client):
    """Held is a second non-allowed state; the refusal must still win."""
    client.session.respond(403, held_payload())

    result = check(client)

    assert result.blocked is True
    assert result.held is False


def test_an_unusable_verdict_raises(client):
    client.session.respond(200, {"action_id": 1, "verdict": "probably",
                                 "reason": "", "halted": False})

    with pytest.raises(RuntimeError, match="unusable verdict"):
        check(client)


def test_an_unexpected_status_raises(client):
    client.session.respond(500, {"detail": "boom"})

    with pytest.raises(RuntimeError):
        check(client)


def test_a_held_verdict_with_no_expiry_is_tolerated(client):
    """A server that omits the stamp must not crash the runner."""
    payload = held_payload()
    del payload["hold_expires_at"]
    client.session.respond(202, payload)

    assert check(client).hold_expires_at is None


# --- reading an action back ---------------------------------------------------

def test_get_action_returns_the_row(client):
    client.session.respond(200, {"id": 7, "hold_state": "approved",
                                 "effective_hold_state": "approved"})

    assert client.get_action(7)["effective_hold_state"] == "approved"


def test_get_action_asks_for_that_action(client):
    client.session.respond(200, {"id": 7})

    client.get_action(7)

    method, url, _ = client.session.calls[0]
    assert method == "GET"
    assert url == "https://example.test/api/actions/7/"


def test_the_operator_key_rides_on_the_session(client):
    assert client.session.headers == {} or "X-Interlock-Key" not in client.session.headers
    # The real session carried it; this fake replaced it. Prove the client puts
    # it on the session it was given at construction.
    fresh = InterlockClient("https://example.test/api/", api_key="operator-key")
    assert fresh.session.headers["X-Interlock-Key"] == "operator-key"
