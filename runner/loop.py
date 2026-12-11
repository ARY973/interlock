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
from providers.base import Provider


class Outcome:
    """What a tick did. Returned for logging and asserted on in tests."""

    HALTED = "halted"
    NO_ACTION = "no_action"
    EXECUTED = "executed"
    REFUSED = "refused"
    ABANDONED = "abandoned"
    RUN_CLOSED = "run_closed"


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

    # --- run lifecycle --------------------------------------------------------

    def _next_goal(self) -> str:
        goal = self.spec.goals[self._goal_index % len(self.spec.goals)]
        self._goal_index += 1
        return goal

    def _open_run(self) -> None:
        goal = self._next_goal()
        self.run_id = self.client.start_run(self.agent_id, goal)
        self.client.set_status(self.agent_id, "working")
        self.provider = self.provider_factory()
        self.provider.start(self.spec.system_prompt(), goal)
        self.actions_this_run = 0
        self._blocked_counts.clear()

    def _close_run(self, status: str) -> None:
        if self.run_id is not None:
            self.client.close_run(self.run_id, status)
        self.run_id = None
        self.provider = None
        if status != "halted":
            self.client.set_status(self.agent_id, "idle")

    # --- one tick -------------------------------------------------------------

    def tick(self) -> str:
        self.client.heartbeat(self.agent_id)

        # Read the halt flag before consulting the model, so halting takes
        # effect within one tick and costs nothing. Halt is cooperative by
        # necessity — the server cannot kill this process — and is also
        # enforced server-side at the check endpoint.
        if self.client.get_agent_status(self.agent_id) == "halted":
            if self.run_id is not None:
                self._close_run("halted")
            return Outcome.HALTED

        if self.run_id is None:
            self._open_run()

        if self.actions_this_run >= self.MAX_ACTIONS_PER_RUN:
            self._close_run("completed")
            return Outcome.RUN_CLOSED

        proposed = self.provider.next_action()
        if proposed is None:
            # The model answered in prose instead of calling a tool. Ordinary.
            return Outcome.NO_ACTION

        verdict = self.client.check(
            self.agent_id,
            self.run_id,
            proposed.tool_name,
            proposed.arguments,
            proposed.reasoning,
        )

        if verdict.blocked:
            return self._handle_refusal(proposed, verdict)

        return self._execute(proposed, verdict)

    # --- the two branches -----------------------------------------------------

    def _handle_refusal(self, proposed, verdict) -> str:
        """
        The action does not run. The model is told why, through the same
        channel it would have received a result, so it can choose differently.
        """
        self.actions_this_run += 1

        self.provider.give_result(
            proposed.call_id,
            proposed.tool_name,
            f"REFUSED. {verdict.reason} This action was not performed. "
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
            self.client.report_result(verdict.action_id, result, latency_ms)

        # Delegation is recorded as a first-class event as well as an action,
        # so a handoff is visible as a handoff rather than buried in arguments.
        if proposed.tool_name == "delegate_to_agent":
            target = proposed.arguments.get("agent_name")
            message = proposed.arguments.get("message", "")
            if target:
                self.client.send_message(
                    self.agent_id, target, self.run_id, message
                )

        self.provider.give_result(proposed.call_id, proposed.tool_name, result)
        self.actions_this_run += 1
        return Outcome.EXECUTED
