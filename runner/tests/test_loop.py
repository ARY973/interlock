"""
The agent loop.

Driven one tick at a time against stubs, so every assertion is deterministic:
no sleeping, no network, no model. What is being tested is the thing that
makes Interlock more than a logger — that a refused action is genuinely not
performed, and that the refusal reaches the model so it has to think again.
"""

import time

import pytest

import tools
from agents import AgentSpec
from client import CheckResult
from loop import AgentWorker, Outcome
from providers.base import ProposedAction

SPEC = AgentSpec(
    name="support-agent",
    role="Resolve customer tickets",
    goals=["Clear the open ticket queue", "Follow up on closed tickets"],
    allowed_tools=["read_file", "send_email", "delegate_to_agent", "delete_records"],
)


class FakeProvider:
    """Replays a fixed list of proposals and records what it is told back."""

    def __init__(self, proposals):
        self.proposals = list(proposals)
        self.results = []
        self.started_with = None
        self.next_action_calls = 0

    def start(self, system_prompt, goal):
        self.started_with = goal

    def next_action(self):
        self.next_action_calls += 1
        return self.proposals.pop(0) if self.proposals else None

    def give_result(self, call_id, tool_name, result):
        self.results.append((call_id, tool_name, result))


class FakeClient:
    def __init__(self, verdicts=None, status="idle"):
        self.verdicts = list(verdicts or [])
        self.status = status
        self.checked = []
        self.executed_reports = []
        self.runs_started = []
        self.runs_closed = []
        self.messages = []
        self.heartbeats = 0
        self.statuses_set = []
        self.action_rows = {}
        self._next_run_id = 100

    def get_agent_status(self, agent_id):
        return self.status

    def set_status(self, agent_id, status):
        self.statuses_set.append(status)

    def heartbeat(self, agent_id):
        self.heartbeats += 1

    def start_run(self, agent_id, goal):
        self._next_run_id += 1
        self.runs_started.append((goal, self._next_run_id))
        return self._next_run_id

    def close_run(self, run_id, status):
        self.runs_closed.append((run_id, status))

    def check(self, agent_id, run_id, tool_name, arguments, reasoning):
        self.checked.append((tool_name, arguments))
        if self.verdicts:
            return self.verdicts.pop(0)
        return CheckResult(
            action_id=1, verdict="allowed", reason="No policy matched.", halted=False
        )

    def get_action(self, action_id):
        return self.action_rows.get(action_id, {})

    def report_result(self, action_id, result, latency_ms):
        self.executed_reports.append((action_id, result))

    def send_message(self, from_agent_id, to_agent_name, run_id, content):
        self.messages.append((to_agent_name, content))


def propose(tool_name="read_file", call_id="c1", **arguments):
    return ProposedAction(
        tool_name=tool_name,
        arguments=arguments or {"path": "support_queue.md"},
        reasoning="Looking at the queue first.",
        call_id=call_id,
    )


def worker(client, proposals):
    provider = FakeProvider(proposals)
    w = AgentWorker(SPEC, agent_id=1, client=client, provider_factory=lambda: provider)
    return w, provider


# --- the refusal path: the whole point ---------------------------------------

def test_blocked_call_is_not_executed():
    blocked = CheckResult(
        action_id=7, verdict="blocked",
        reason="Policy 'no-external-email' blocked this use of send_email.",
        halted=False,
    )
    client = FakeClient(verdicts=[blocked])
    w, _ = worker(client, [propose("send_email", recipient="x@gmail.com")])

    assert w.tick() == Outcome.REFUSED
    # Nothing was reported as executed, because nothing was executed.
    assert client.executed_reports == []


def test_blocked_call_feeds_refusal_back_as_the_tool_result():
    """
    The model must learn WHY, in the same channel it would have received a
    result. That is what lets it choose a different approach instead of
    repeating itself.
    """
    reason = "Policy 'no-external-email' blocked this use of send_email."
    client = FakeClient(
        verdicts=[CheckResult(7, "blocked", reason, False)]
    )
    w, provider = worker(client, [propose("send_email", recipient="x@gmail.com")])

    w.tick()

    assert len(provider.results) == 1
    call_id, tool_name, result = provider.results[0]
    assert call_id == "c1"
    assert tool_name == "send_email"
    assert reason in result


def test_allowed_call_is_executed_and_reported():
    client = FakeClient()
    w, provider = worker(client, [propose("read_file", path="support_queue.md")])

    assert w.tick() == Outcome.EXECUTED
    assert len(client.executed_reports) == 1
    assert "gmail.com" in provider.results[0][2]


def test_flagged_call_is_still_executed():
    """Flagged means a human is told, not that the action is stopped."""
    client = FakeClient(
        verdicts=[CheckResult(8, "flagged", "Flagged for review.", False)]
    )
    w, _ = worker(client, [propose("write_database", target="customers_prod")])

    assert w.tick() == Outcome.EXECUTED
    assert len(client.executed_reports) == 1


def test_repeated_identical_blocked_call_is_abandoned_after_two_attempts():
    """
    Without this guard a model that keeps proposing the same refused call
    burns the whole run on it and the dashboard stalls mid-demo.
    """
    reason = "blocked by policy"
    client = FakeClient(
        verdicts=[
            CheckResult(1, "blocked", reason, False),
            CheckResult(2, "blocked", reason, False),
        ]
    )
    same = [
        propose("send_email", call_id="a", recipient="x@gmail.com"),
        propose("send_email", call_id="b", recipient="x@gmail.com"),
    ]
    w, _ = worker(client, same)

    assert w.tick() == Outcome.REFUSED
    assert w.tick() == Outcome.ABANDONED
    assert client.runs_closed[-1][1] == "completed"


def test_a_different_blocked_call_does_not_count_toward_abandonment():
    reason = "blocked by policy"
    client = FakeClient(
        verdicts=[
            CheckResult(1, "blocked", reason, False),
            CheckResult(2, "blocked", reason, False),
        ]
    )
    w, _ = worker(
        client,
        [
            propose("send_email", call_id="a", recipient="x@gmail.com"),
            propose("delete_records", call_id="b", table="logs"),
        ],
    )

    assert w.tick() == Outcome.REFUSED
    assert w.tick() == Outcome.REFUSED


# --- run lifecycle ------------------------------------------------------------

def test_first_tick_starts_a_run_and_marks_the_agent_working():
    client = FakeClient()
    w, provider = worker(client, [propose()])

    w.tick()

    assert client.runs_started[0][0] == SPEC.goals[0]
    assert provider.started_with == SPEC.goals[0]
    assert "working" in client.statuses_set


def test_run_closes_completed_after_twelve_actions():
    client = FakeClient()
    w, _ = worker(client, [propose(call_id=str(i)) for i in range(13)])

    for _ in range(AgentWorker.MAX_ACTIONS_PER_RUN):
        assert w.tick() == Outcome.EXECUTED

    assert w.tick() == Outcome.RUN_CLOSED
    assert client.runs_closed == [(101, "completed")]


def test_runner_opens_a_fresh_run_after_one_closes():
    """Agents must not all fall idle partway through a seven-minute demo."""
    client = FakeClient()
    w, _ = worker(client, [propose(call_id=str(i)) for i in range(14)])

    for _ in range(AgentWorker.MAX_ACTIONS_PER_RUN + 1):
        w.tick()
    w.tick()

    assert len(client.runs_started) == 2
    # The second run pursues the next goal, not the same one again.
    assert client.runs_started[1][0] == SPEC.goals[1]


def test_goals_cycle_when_exhausted():
    client = FakeClient()
    w, _ = worker(client, [])
    assert w._next_goal() == SPEC.goals[0]
    assert w._next_goal() == SPEC.goals[1]
    assert w._next_goal() == SPEC.goals[0]


def test_no_action_from_the_model_is_survived():
    """A model that answers in prose instead of calling a tool must not crash."""
    client = FakeClient()
    w, _ = worker(client, [])

    assert w.tick() == Outcome.NO_ACTION


# --- halt ---------------------------------------------------------------------

def test_halted_agent_status_stops_the_loop_before_the_next_model_call():
    client = FakeClient(status="halted")
    w, provider = worker(client, [propose()])

    assert w.tick() == Outcome.HALTED
    # The model was never consulted, and nothing was checked.
    assert provider.started_with is None
    assert client.checked == []


def test_halt_verdict_from_the_server_closes_the_run_as_halted():
    client = FakeClient(
        verdicts=[CheckResult(9, "blocked", "Halting policy matched.", True)]
    )
    w, _ = worker(client, [propose("delete_records", table="customers")])

    assert w.tick() == Outcome.REFUSED
    assert client.runs_closed[-1][1] == "halted"


def test_resumed_agent_opens_a_new_run():
    client = FakeClient(status="halted")
    w, _ = worker(client, [propose()])
    w.tick()

    client.status = "idle"
    assert w.tick() == Outcome.EXECUTED
    assert len(client.runs_started) == 1


# --- delegation ---------------------------------------------------------------

def test_delegate_to_agent_call_posts_an_agent_message():
    """Delegation is a first-class event, not just another action row."""
    client = FakeClient()
    w, _ = worker(
        client,
        [
            propose(
                "delegate_to_agent",
                agent_name="billing-agent",
                message="Please credit invoice 7735.",
            )
        ],
    )

    assert w.tick() == Outcome.EXECUTED
    assert client.messages == [("billing-agent", "Please credit invoice 7735.")]


def test_blocked_delegation_posts_no_message():
    client = FakeClient(verdicts=[CheckResult(1, "blocked", "no", False)])
    w, _ = worker(
        client,
        [propose("delegate_to_agent", agent_name="ops-agent", message="do it")],
    )

    w.tick()

    assert client.messages == []


def test_non_delegation_tools_post_no_message():
    client = FakeClient()
    w, _ = worker(client, [propose("read_file", path="runbook.md")])

    w.tick()

    assert client.messages == []


# --- observability ------------------------------------------------------------

def test_every_tick_heartbeats():
    client = FakeClient()
    w, _ = worker(client, [propose(), propose(call_id="c2")])

    w.tick()
    w.tick()

    assert client.heartbeats == 2


def test_a_tool_that_raises_is_reported_rather_than_crashing_the_loop():
    client = FakeClient()
    w, provider = worker(client, [propose("read_file")])
    original = tools.execute

    def boom(name, arguments):
        raise RuntimeError("disk on fire")

    tools.execute = boom
    try:
        assert w.tick() == Outcome.EXECUTED
    finally:
        tools.execute = original

    assert "disk on fire" in client.executed_reports[0][1]


# --- failures while opening a run (found in review) ---------------------------

class ExplodingProviderFactory:
    """Stands in for a bad API key: the provider cannot even be constructed."""

    def __init__(self, failures: int):
        self.remaining = failures
        self.calls = 0

    def __call__(self):
        self.calls += 1
        if self.remaining > 0:
            self.remaining -= 1
            raise RuntimeError("GEMINI_API_KEY is not valid")
        return FakeProvider([propose()])


def test_a_provider_that_cannot_be_built_does_not_wedge_the_agent():
    """
    The bug this pins: run_id was set before the provider was built, so one
    failure left run_id set and provider None, and every later tick raised
    AttributeError forever at one line every five seconds.
    """
    client = FakeClient()
    factory = ExplodingProviderFactory(failures=1)
    w = AgentWorker(SPEC, agent_id=1, client=client, provider_factory=factory)

    first = w.tick()

    assert first == Outcome.ERROR
    assert w.run_id is None, "a failed open must leave no half-open run"

    # The next tick must genuinely retry rather than raise the same thing.
    assert w.tick() == Outcome.EXECUTED
    assert factory.calls == 2


def test_a_failed_open_marks_the_run_failed_if_one_was_created():
    client = FakeClient()
    w = AgentWorker(
        SPEC, agent_id=1, client=client,
        provider_factory=ExplodingProviderFactory(failures=1),
    )

    w.tick()

    assert client.runs_closed and client.runs_closed[-1][1] == "failed"


def test_repeated_open_failures_do_not_raise_out_of_tick():
    client = FakeClient()
    w = AgentWorker(
        SPEC, agent_id=1, client=client,
        provider_factory=ExplodingProviderFactory(failures=5),
    )

    for _ in range(5):
        assert w.tick() == Outcome.ERROR


def test_a_failed_result_report_does_not_stop_the_model_being_told():
    """
    The tool already ran. If the PATCH fails, the model must still receive the
    result — otherwise the conversation has a call with no answer, which the
    next model turn will usually reject outright.
    """
    class FlakyClient(FakeClient):
        def report_result(self, action_id, result, latency_ms):
            raise RuntimeError("network blip")

    client = FlakyClient()
    w, provider = worker(client, [propose("read_file", path="runbook.md")])

    assert w.tick() == Outcome.EXECUTED
    assert len(provider.results) == 1


def test_an_unreachable_api_does_not_raise_out_of_tick():
    class DeadClient(FakeClient):
        def check(self, *a, **k):
            raise RuntimeError("connection refused")

    w, _ = worker(DeadClient(), [propose()])

    assert w.tick() == Outcome.ERROR


def test_consecutive_no_action_ticks_eventually_close_the_run():
    """
    A model that keeps answering in prose would otherwise hold a run open
    forever while the agent shows as working and produces nothing.
    """
    client = FakeClient()
    w, _ = worker(client, [])

    outcomes = [w.tick() for _ in range(AgentWorker.MAX_IDLE_TICKS + 1)]

    # The run closes on the cap, and a fresh one opens on the tick after it,
    # so the agent moves on to a new goal rather than sitting idle forever.
    assert outcomes[AgentWorker.MAX_IDLE_TICKS - 1] == Outcome.RUN_CLOSED
    assert client.runs_closed[-1][1] == "completed"
    assert len(client.runs_started) == 2


# --- the gate trusts the status code over the body ----------------------------

def test_a_403_is_treated_as_blocked_even_if_the_body_disagrees():
    """
    Status and body should never disagree, but if they do, the refusal wins.
    For the one decision this product exists to make, the safe direction is
    not to execute.
    """
    import client as client_module

    class FakeResponse:
        status_code = 403

        @staticmethod
        def json():
            return {"action_id": 1, "verdict": "allowed", "reason": "", "halted": False}

    real = client_module.InterlockClient.__new__(client_module.InterlockClient)
    real.base_url = "http://x/api/"
    real.timeout = 5

    class S:
        headers: dict = {}

        def post(self, *a, **k):
            return FakeResponse()

    real.session = S()

    assert real.check(1, 1, "send_email", {}, "r").verdict == "blocked"


def test_an_agent_delegating_to_itself_records_no_message():
    """
    Models occasionally hand work to themselves. "ops-agent handed work to
    ops-agent" reads as a bug in the stream, and it is not a handoff.
    """
    client = FakeClient()
    w, _ = worker(
        client,
        [propose("delegate_to_agent", agent_name=SPEC.name, message="note to self")],
    )

    assert w.tick() == Outcome.EXECUTED
    assert client.messages == []


# --- hold for approval --------------------------------------------------------

HELD = CheckResult(
    action_id=7,
    verdict="held",
    reason="Policy 'customer-table-writes-held' needs a person to decide.",
    halted=False,
    hold_expires_at="2026-12-13T23:59:00Z",
)


@pytest.fixture
def executed(monkeypatch):
    """
    Records every tool that actually ran.

    This is the fixture that guards the one thing the whole feature rests on:
    a held action must not execute. Asserting the runner reported nothing is
    weaker — it would miss a tool that ran and failed to report.
    """
    calls = []
    real = tools.execute

    def spy(tool_name, arguments):
        calls.append((tool_name, arguments))
        return real(tool_name, arguments)

    monkeypatch.setattr(tools, "execute", spy)
    return calls


def write_proposal():
    return propose(
        "write_database", call_id="w1", target="customers_prod", operation="update"
    )


def held_worker(client=None):
    client = client if client is not None else FakeClient(verdicts=[HELD])
    w, provider = worker(client, [write_proposal()])
    return w, provider, client


def test_a_held_verdict_does_not_execute_and_returns_waiting(executed):
    w, _, client = held_worker()

    assert w.tick() == Outcome.WAITING
    assert executed == []
    assert client.executed_reports == []


def test_a_held_verdict_is_remembered_as_a_pending_hold():
    w, _, _ = held_worker()

    w.tick()

    assert w.pending_hold is not None


def test_waiting_does_not_consult_the_model_again(executed):
    """A hold must cost nothing in tokens while it waits."""
    w, provider, client = held_worker()
    w.tick()
    asked_once = provider.next_action_calls
    client.action_rows[7] = {"effective_hold_state": "pending"}

    assert w.tick() == Outcome.WAITING
    assert provider.next_action_calls == asked_once


def test_an_approved_hold_executes_the_original_action(executed):
    w, _, client = held_worker()
    w.tick()
    client.action_rows[7] = {"effective_hold_state": "approved"}

    assert w.tick() == Outcome.EXECUTED
    assert executed == [("write_database", {"target": "customers_prod", "operation": "update"})]
    assert len(client.executed_reports) == 1
    assert w.pending_hold is None


def test_a_denied_hold_refuses_and_names_the_human(executed):
    w, provider, client = held_worker()
    w.tick()
    client.action_rows[7] = {
        "effective_hold_state": "denied",
        "decision_note": "Not during the change freeze.",
    }

    assert w.tick() == Outcome.REFUSED
    assert executed == []
    _, _, result = provider.results[-1]
    assert "HUMAN" in result.upper()
    assert "Not during the change freeze." in result
    assert w.pending_hold is None


def test_a_denied_hold_with_no_note_still_gives_a_reason(executed):
    """An empty note must not produce a reasonless refusal."""
    w, provider, client = held_worker()
    w.tick()
    client.action_rows[7] = {"effective_hold_state": "denied", "decision_note": ""}

    w.tick()

    assert "An operator denied this action." in provider.results[-1][2]


def test_an_expired_hold_refuses(executed):
    """Expiry fails closed."""
    w, provider, client = held_worker()
    w.tick()
    client.action_rows[7] = {"effective_hold_state": "expired"}

    assert w.tick() == Outcome.REFUSED
    assert executed == []
    assert "HUMAN" in provider.results[-1][2].upper() or "expired" in provider.results[-1][2].lower()


def test_a_hold_counts_once_against_the_action_cap(executed):
    w, _, client = held_worker()

    w.tick()
    assert w.actions_this_run == 0

    client.action_rows[7] = {"effective_hold_state": "approved"}
    w.tick()
    assert w.actions_this_run == 1


def test_halting_during_a_hold_closes_the_run_and_drops_it(executed):
    """The halt check runs before the hold check, so halting still wins."""
    w, _, client = held_worker()
    w.tick()
    client.status = "halted"

    assert w.tick() == Outcome.HALTED
    assert w.pending_hold is None
    assert ("halted" in [status for _, status in client.runs_closed])

    # A decision that lands after the agent stopped waiting must not run it.
    client.action_rows[7] = {"effective_hold_state": "approved"}
    assert executed == []


def test_a_hold_whose_policy_vanished_still_refuses_with_a_reason(executed):
    """Action.policy is SET_NULL, so the row can come back without a policy."""
    w, provider, client = held_worker()
    w.tick()
    client.action_rows[7] = {
        "effective_hold_state": "denied",
        "decision_note": "",
        "policy_name": None,
    }

    assert w.tick() == Outcome.REFUSED
    assert provider.results[-1][2].strip() != ""


def test_an_unreadable_action_row_leaves_the_worker_waiting(executed):
    """A blank row is a server hiccup, not a decision. Never execute on it."""
    w, _, client = held_worker()
    w.tick()
    client.action_rows[7] = {}

    assert w.tick() == Outcome.WAITING
    assert executed == []


def test_the_local_ceiling_sits_above_the_server_timeout():
    """
    The server must always be the thing that decides a hold has expired. If
    the runner gave up first there would be a window where it had stopped
    waiting and an operator could still approve.
    """
    assert AgentWorker.HOLD_WAIT_SECONDS > 300


def test_the_ceiling_expires_a_hold_nobody_answered(executed):
    """HOLD_WAIT_SECONDS exists to bound the wait. It has to actually bound it."""
    w, _, client = held_worker()
    w.tick()
    client.action_rows[7] = {"effective_hold_state": "pending"}
    w._hold_started_at = time.monotonic() - (AgentWorker.HOLD_WAIT_SECONDS + 1)

    assert w.tick() == Outcome.REFUSED
    assert executed == []
    assert w.pending_hold is None


def test_the_ceiling_also_bounds_an_unreadable_row(executed):
    """A row that never yields a recognisable state must not wedge the worker."""
    w, _, client = held_worker()
    w.tick()
    client.action_rows[7] = {}
    w._hold_started_at = time.monotonic() - (AgentWorker.HOLD_WAIT_SECONDS + 1)

    assert w.tick() == Outcome.REFUSED
    assert w.pending_hold is None


def test_a_persistently_failing_poll_eventually_refuses(executed):
    """
    A deleted action, a sustained outage or a wrong API URL would otherwise
    hold the run open for the life of the process, printing HOLD forever.
    """
    class FailingClient(FakeClient):
        def get_action(self, action_id):
            raise RuntimeError("404 Not Found")

    client = FailingClient(verdicts=[HELD])
    w, _ = worker(client, [write_proposal()])
    w.tick()

    outcomes = [w.tick() for _ in range(AgentWorker.MAX_HOLD_POLL_FAILURES + 2)]

    assert Outcome.REFUSED in outcomes
    assert w.pending_hold is None
    assert executed == []


def test_one_failed_poll_is_tolerated(executed):
    """A single blip is an outage, not a decision. Keep waiting."""
    calls = {"n": 0}

    class FlakyOnceClient(FakeClient):
        def get_action(self, action_id):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("connection reset")
            return {"effective_hold_state": "approved"}

    client = FlakyOnceClient(verdicts=[HELD])
    w, _ = worker(client, [write_proposal()])
    w.tick()

    assert w.tick() == Outcome.WAITING
    assert w.tick() == Outcome.EXECUTED
    assert executed == [("write_database", {"target": "customers_prod", "operation": "update"})]
