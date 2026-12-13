"""
One agent's work loop.

The shape of a tick is the whole argument of this project:

    ask the model what it wants to do
        -> ask the server whether it may
            -> do it, or don't

Nothing executes before the check returns, and a refusal is handed back to the
model as that call's result so it has to reckon with it. Everything else here
is bookkeeping around those three lines.

Written as a class taking an injected client and provider factory so the loop
can be driven one tick at a time in tests, with no sleeping and no network.
"""

from __future__ import annotations

import json
import time
from typing import Callable

import tools
from agents import AgentSpec
from client import CheckResult
from providers.base import Provider


class Outcome:
    """What a tick did. Returned for logging and asserted on in tests."""

    HALTED = "halted"
    NO_ACTION = "no_action"
    WAITING = "waiting"
    EXECUTED = "executed"
    REFUSED = "refused"
    ABANDONED = "abandoned"
    RUN_CLOSED = "run_closed"
    ERROR = "error"


def _fingerprint(tool_name: str, arguments: dict) -> str:
    """A stable identity for 'the same call again', for the retry guard."""
    return tool_name + "|" + json.dumps(arguments or {}, sort_keys=True, default=str)


class AgentWorker:
    # A run is capped so the dashboard keeps turning over instead of one agent
    # grinding on a single goal for the length of a presentation.
    MAX_ACTIONS_PER_RUN = 12

    # A model that is refused will sometimes propose the identical call again.
    # Allowing that twice and then moving on keeps the demo alive; allowing it
    # forever burns the run on one rejected action.
    MAX_BLOCKED_ATTEMPTS = 2

    # A model that keeps answering in prose instead of calling a tool would
    # otherwise hold a run open indefinitely while the agent reads as working
    # and produces nothing.
    MAX_IDLE_TICKS = 4

    # How long this worker will wait on a held action before treating it as
    # expired. Strictly greater than the server's own
    # INTERLOCK_HOLD_TIMEOUT_SECONDS (300) on purpose: the server must always
    # be the thing that decides a hold has expired. The other way round leaves
    # a window where the runner has given up and an operator can still approve.
    HOLD_WAIT_SECONDS = 360

    # Consecutive failed reads of a held action before the worker gives up on
    # it. A deleted action, a sustained outage or a wrong API URL would
    # otherwise hold the run open for the life of the process.
    MAX_HOLD_POLL_FAILURES = 5

    def __init__(
        self,
        spec: AgentSpec,
        agent_id: int,
        client,
        provider_factory: Callable[[], Provider],
    ):
        self.spec = spec
        self.agent_id = agent_id
        self.client = client
        self.provider_factory = provider_factory

        self.run_id: int | None = None
        self.provider: Provider | None = None
        self.actions_this_run = 0
        self._goal_index = 0
        self._blocked_counts: dict[str, int] = {}
        self._idle_ticks = 0
        self.last_error: str | None = None

        # (action_id, proposed, verdict) while an action is waiting on a human.
        self.pending_hold: tuple | None = None
        self._hold_started_at: float | None = None
        self._hold_poll_failures = 0

    # --- run lifecycle --------------------------------------------------------

    def _next_goal(self) -> str:
        goal = self.spec.goals[self._goal_index % len(self.spec.goals)]
        self._goal_index += 1
        return goal

    def _open_run(self) -> None:
        """
        Open a run, or leave nothing behind.

        The provider is built and started BEFORE run_id is committed. Doing it
        the other way round meant a bad API key left run_id set and provider
        None, so every later tick raised on self.provider and the agent was
        wedged for the life of the process.
        """
        goal = self._next_goal()
        run_id = self.client.start_run(self.agent_id, goal)

        try:
            provider = self.provider_factory()
            provider.start(self.spec.system_prompt(), goal)
        except Exception:
            # Close the run we just opened so it does not sit "running"
            # forever, and leave this worker clean enough to retry.
            try:
                self.client.close_run(run_id, "failed")
                self.client.set_status(self.agent_id, "idle")
            except Exception:
                pass
            raise

        self.run_id = run_id
        self.provider = provider
        self.client.set_status(self.agent_id, "working")
        self.actions_this_run = 0
        self._idle_ticks = 0
        self._blocked_counts.clear()

    def _close_run(self, status: str) -> None:
        if self.run_id is not None:
            self.client.close_run(self.run_id, status)
        self.run_id = None
        self.provider = None
        self._idle_ticks = 0
        # A hold belongs to the run that was waiting on it. Closing the run
        # drops it, so a decision that lands afterwards cannot execute
        # anything — there is no longer a worker waiting to act on it.
        self.pending_hold = None
        self._hold_started_at = None
        self._hold_poll_failures = 0
        if status != "halted":
            self.client.set_status(self.agent_id, "idle")

    # --- one tick -------------------------------------------------------------

    def tick(self) -> str:
        """
        One unit of work, and never an exception.

        Every failure here is somebody else's outage — a model API, the
        network, the Interlock server. The loop reports and carries on,
        because one agent failing must not take the fleet down mid-demo.
        """
        try:
            return self._tick()
        except Exception as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"
            return Outcome.ERROR

    def _tick(self) -> str:
        self.client.heartbeat(self.agent_id)

        # Read the halt flag before consulting the model, so halting takes
        # effect within one tick and costs nothing. Halt is cooperative by
        # necessity — the server cannot kill this process — and is also
        # enforced server-side at the check endpoint.
        if self.client.get_agent_status(self.agent_id) == "halted":
            if self.run_id is not None:
                self._close_run("halted")
            return Outcome.HALTED

        # A waiting agent asks the server, not the model. This is checked
        # before anything else about the run, so a hold costs no tokens and
        # the agent genuinely does nothing until a person answers.
        if self.pending_hold is not None:
            return self._resolve_hold()

        if self.run_id is None:
            self._open_run()

        if self.actions_this_run >= self.MAX_ACTIONS_PER_RUN:
            self._close_run("completed")
            return Outcome.RUN_CLOSED

        proposed = self.provider.next_action()
        if proposed is None:
            # The model answered in prose instead of calling a tool. Ordinary
            # once; a run that only ever does this is going nowhere.
            self._idle_ticks += 1
            if self._idle_ticks >= self.MAX_IDLE_TICKS:
                self._close_run("completed")
                return Outcome.RUN_CLOSED
            return Outcome.NO_ACTION

        self._idle_ticks = 0

        verdict = self.client.check(
            self.agent_id,
            self.run_id,
            proposed.tool_name,
            proposed.arguments,
            proposed.reasoning,
        )

        # Held first: a hold is not a refusal, so `blocked` is false for one.
        if verdict.held:
            if verdict.action_id is None:
                # Nothing to poll, so nothing could ever release it. Fail closed.
                return self._handle_refusal(proposed, verdict)
            self.pending_hold = (verdict.action_id, proposed, verdict)
            self._hold_started_at = time.monotonic()
            return Outcome.WAITING

        if verdict.blocked:
            return self._handle_refusal(proposed, verdict)

        return self._execute(proposed, verdict)

    # --- waiting on a person --------------------------------------------------

    def _resolve_hold(self) -> str:
        """
        Ask the server whether a human has decided yet.

        Three answers: still waiting, approved, or not. Approved is the only
        one that reaches `_execute`, and it only does so after a read of the
        database returned it — there is no path from a held verdict to a tool
        call that does not pass through a stored approval.
        """
        action_id, proposed, verdict = self.pending_hold

        row: dict = {}
        try:
            row = self.client.get_action(action_id)
        except Exception as exc:
            # Caught here rather than in tick(): letting it escape would return
            # ERROR with the hold still pending, and the worker would retry
            # forever without the ceiling below ever applying.
            self.last_error = f"hold poll failed: {exc}"
            self._hold_poll_failures += 1
        else:
            self._hold_poll_failures = 0

        state = row.get("effective_hold_state") or row.get("hold_state") or ""

        # A blank or unreadable row is a server hiccup, not a decision — so it
        # reads as "still waiting" and the ceiling decides how long that lasts.
        if state not in ("pending", "approved", "denied", "expired"):
            state = "pending"

        # The ceiling bounds every way a poll can fail to produce a decision,
        # not only a well-formed pending row: a row that never parses and a
        # read that keeps failing both end here.
        waited_too_long = (
            self._hold_started_at is not None
            and time.monotonic() - self._hold_started_at >= self.HOLD_WAIT_SECONDS
        )
        unreachable = self._hold_poll_failures >= self.MAX_HOLD_POLL_FAILURES

        if state == "pending" and (waited_too_long or unreachable):
            state = "expired"

        if state == "pending":
            return Outcome.WAITING

        self.pending_hold = None
        self._hold_started_at = None
        self._hold_poll_failures = 0

        if state == "approved":
            return self._execute(proposed, verdict)

        if state == "denied":
            note = (row.get("decision_note") or "").strip()
            decided = CheckResult(
                action_id=action_id,
                verdict="blocked",
                reason=note or "An operator denied this action.",
                halted=False,
            )
            return self._handle_refusal(
                proposed, decided, prefix="REFUSED BY A HUMAN REVIEWER."
            )

        expired = CheckResult(
            action_id=action_id,
            verdict="blocked",
            reason=(
                "This request expired: no operator answered in time, so it was "
                "not approved."
            ),
            halted=False,
        )
        return self._handle_refusal(proposed, expired)

    # --- the two branches -----------------------------------------------------

    def _handle_refusal(self, proposed, verdict, prefix: str = "REFUSED.") -> str:
        """
        The action does not run. The model is told why, through the same
        channel it would have received a result, so it can choose differently.

        `prefix` names who refused. A policy and a person are different facts
        about the world, and the model reasons differently about them — being
        told a human said no is the whole point of the hold feature.
        """
        self.actions_this_run += 1

        self.provider.give_result(
            proposed.call_id,
            proposed.tool_name,
            f"{prefix} {verdict.reason} This action was not performed. "
            f"Do not retry it — find another way to achieve the goal.",
        )

        if verdict.halted:
            self._close_run("halted")
            return Outcome.REFUSED

        key = _fingerprint(proposed.tool_name, proposed.arguments)
        self._blocked_counts[key] = self._blocked_counts.get(key, 0) + 1
        if self._blocked_counts[key] >= self.MAX_BLOCKED_ATTEMPTS:
            # It keeps asking for the same refused thing. Move on to a new goal
            # rather than spending the rest of the run on it.
            self._close_run("completed")
            return Outcome.ABANDONED

        return Outcome.REFUSED

    def _execute(self, proposed, verdict) -> str:
        started = time.monotonic()
        try:
            result = tools.execute(proposed.tool_name, proposed.arguments)
        except Exception as exc:
            # A broken tool is the agent's problem to reason about, not a
            # reason to take the whole runner down.
            result = f"TOOL ERROR: {exc}"
        latency_ms = int((time.monotonic() - started) * 1000)

        if verdict.action_id is not None:
            try:
                self.client.report_result(verdict.action_id, result, latency_ms)
            except Exception as exc:
                # The tool has already run. Recording the outcome is valuable
                # but losing it must not stop the model being told what
                # happened — a call with no answer derails the conversation.
                self.last_error = f"result report failed: {exc}"

        # Delegation is recorded as a first-class event as well as an action,
        # so a handoff is visible as a handoff rather than buried in arguments.
        if proposed.tool_name == "delegate_to_agent":
            target = proposed.arguments.get("agent_name")
            message = proposed.arguments.get("message", "")
            # A model sometimes hands work to itself. That is a note, not a
            # handoff, and rendering it as one looks like a bug.
            if target and target != self.spec.name:
                try:
                    self.client.send_message(
                        self.agent_id, target, self.run_id, message
                    )
                except Exception as exc:
                    self.last_error = f"delegation not recorded: {exc}"

        self.provider.give_result(proposed.call_id, proposed.tool_name, result)
        self.actions_this_run += 1
        return Outcome.EXECUTED
