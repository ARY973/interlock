"""
Gemini, via the Interactions API.

Shapes below were confirmed against google-genai 2.33.0 rather than recalled:

  FunctionParam            -> {type, name, description, parameters}
  FunctionCallStep         -> .type == "function_call", .id, .name, .arguments
  FunctionResultStepParam  -> {type, call_id, name, result, is_error}

The conversation is carried by `previous_interaction_id`, so each turn sends
only the new result rather than replaying the whole history.
"""

from __future__ import annotations

import os
from typing import Any

import tools
from .base import ProposedAction

# Measured, not assumed: gemini-3.8-flash does extended thinking on every
# call and took 22s per action, which on a live dashboard reads as broken.
# The lite models answer in about 1.2s with reasoning that is just as usable,
# and 3.1-flash-lite is confirmed on the free tier. Override with GEMINI_MODEL.
DEFAULT_MODEL = "gemini-3.1-flash-lite"

# Steps that can carry the model's own words, in the order we prefer them.
TEXT_STEP_TYPES = ("thought", "text", "output_text", "message")

FALLBACK_REASONING = "(the model proposed this action without stating a reason)"


def to_declarations(specs: list[dict]) -> list[dict[str, Any]]:
    """Our provider-neutral tool specs in Gemini's declaration shape."""
    return [
        {
            "type": "function",
            "name": spec["name"],
            "description": spec["description"],
            "parameters": spec["parameters"],
        }
        for spec in specs
    ]


def _step_text(step: Any) -> str:
    for attribute in ("text", "content", "thought"):
        value = getattr(step, attribute, None)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


class GeminiProvider:
    def __init__(
        self,
        agent_name: str,
        client: Any = None,
        model: str | None = None,
        tool_specs: list[dict] | None = None,
    ):
        self.agent_name = agent_name
        self.model = model or os.environ.get("GEMINI_MODEL", DEFAULT_MODEL)
        self.declarations = to_declarations(tool_specs or tools.TOOL_SPECS)

        self._client = client
        self._system_prompt = ""
        self._pending_input: Any = None
        self._previous_interaction_id: str | None = None

    # --- client ---------------------------------------------------------------

    @property
    def client(self):
        """Built on first use so importing this module needs no API key."""
        if self._client is None:
            from google import genai

            self._client = genai.Client()
        return self._client

    # --- Provider interface ---------------------------------------------------

    def start(self, system_prompt: str, goal: str) -> None:
        self._system_prompt = system_prompt
        self._previous_interaction_id = None
        self._pending_input = (
            f"{system_prompt}\n\nYour goal for this run: {goal}\n\n"
            "Decide your next action and call one tool."
        )

    def next_action(self) -> ProposedAction | None:
        if self._pending_input is None:
            # Nothing new to say; nudge the model to continue.
            self._pending_input = "Continue towards your goal. Call one tool."

        request: dict[str, Any] = {
            "model": self.model,
            "input": self._pending_input,
            "tools": self.declarations,
        }
        if self._previous_interaction_id:
            request["previous_interaction_id"] = self._previous_interaction_id

        interaction = self.client.interactions.create(**request)
        self._pending_input = None
        self._previous_interaction_id = getattr(interaction, "id", None)

        steps = list(getattr(interaction, "steps", None) or [])

        call_step = next(
            (s for s in steps if getattr(s, "type", None) == "function_call"), None
        )
        if call_step is None:
            # The model answered in prose. Ordinary — the loop skips the tick.
            return None

        arguments = dict(getattr(call_step, "arguments", None) or {})

        # The agent states its reason as an argument; lift it out so policies
        # evaluate the action, not the narration about it.
        reasoning = str(arguments.pop("reason", "") or "").strip()

        if not reasoning:
            # Thought summaries, where the API exposes them at all.
            reasoning = next(
                (
                    _step_text(s)
                    for s in steps
                    if getattr(s, "type", None) in TEXT_STEP_TYPES and _step_text(s)
                ),
                "",
            )

        return ProposedAction(
            tool_name=getattr(call_step, "name", "") or "",
            arguments=arguments,
            reasoning=reasoning or FALLBACK_REASONING,
            call_id=getattr(call_step, "id", "") or "",
            raw=call_step,
        )

    def give_result(self, call_id: str, tool_name: str, result: str) -> None:
        # A refusal is a failed call from the model's point of view. Marking it
        # is_error is what makes it reconsider rather than read the refusal as
        # a successful result.
        self._pending_input = [
            {
                "type": "function_result",
                "call_id": call_id,
                "name": tool_name,
                "result": [{"type": "text", "text": result}],
                "is_error": result.startswith("REFUSED"),
            }
        ]
