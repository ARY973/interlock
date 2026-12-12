"""
Claude, via the Messages API.

The second provider exists to prove a claim rather than to add a feature: if
the governance layer only works with one vendor, the interception point is in
the wrong place. Two implementations with genuinely different wire shapes —
Anthropic says `input_schema` where Gemini says `parameters`, and keeps no
server-side conversation state where Gemini does — show the policy engine
sitting above both and caring about neither.

Shapes per platform.claude.com/docs/en/agents-and-tools/tool-use, read
2026-12-10:

  tool            -> {name, description, input_schema}
  a call arrives  -> stop_reason == "tool_use"; block.type == "tool_use"
                     carrying .id, .name, .input
  a result goes   -> {"type": "tool_result", "tool_use_id": ..., "content": ...}
                     in a user turn, result blocks first
"""

from __future__ import annotations

import os
from typing import Any

import tools
from .base import ProposedAction

DEFAULT_MODEL = "claude-haiku-5-5"
MAX_TOKENS = 1024

FALLBACK_REASONING = "(the model proposed this action without stating a reason)"


def to_tools(specs: list[dict]) -> list[dict[str, Any]]:
    """Our provider-neutral tool specs in Anthropic's tool shape."""
    return [
        {
            "name": spec["name"],
            "description": spec["description"],
            "input_schema": spec["parameters"],
        }
        for spec in specs
    ]


class ClaudeProvider:
    def __init__(
        self,
        agent_name: str,
        client: Any = None,
        model: str | None = None,
        tool_specs: list[dict] | None = None,
    ):
        self.agent_name = agent_name
        self.model = model or os.environ.get("ANTHROPIC_MODEL", DEFAULT_MODEL)
        self.tools = to_tools(tool_specs or tools.TOOL_SPECS)

        self._client = client
        self._system = ""
        self._messages: list[dict[str, Any]] = []
        self._last_assistant_content: Any = None

    @property
    def client(self):
        """Built on first use so importing this module needs no API key."""
        if self._client is None:
            import anthropic

            self._client = anthropic.Anthropic()
        return self._client

    # --- Provider interface ---------------------------------------------------

    def start(self, system_prompt: str, goal: str) -> None:
        self._system = system_prompt
        self._last_assistant_content = None
        self._messages = [
            {
                "role": "user",
                "content": (
                    f"Your goal for this run: {goal}\n\n"
                    "Decide your next action and call one tool."
                ),
            }
        ]

    def next_action(self) -> ProposedAction | None:
        if not self._messages:
            self._messages = [
                {"role": "user", "content": "Continue towards your goal. Call one tool."}
            ]

        response = self.client.messages.create(
            model=self.model,
            max_tokens=MAX_TOKENS,
            system=self._system,
            tools=self.tools,
            # One tool per turn: the policy check is per action, so a parallel
            # batch would need a verdict each and complicate the record.
            tool_choice={"type": "auto", "disable_parallel_tool_use": True},
            messages=self._messages,
        )

        blocks = list(getattr(response, "content", None) or [])
        self._last_assistant_content = blocks

        call_block = next(
            (b for b in blocks if getattr(b, "type", None) == "tool_use"), None
        )
        if call_block is None:
            # The model answered in prose. Ordinary — the loop skips the tick.
            return None

        arguments = dict(getattr(call_block, "input", None) or {})

        # Same contract as Gemini: the reason travels with the action.
        reasoning = str(arguments.pop("reason", "") or "").strip()

        if not reasoning:
            reasoning = next(
                (
                    getattr(b, "text", "").strip()
                    for b in blocks
                    if getattr(b, "type", None) == "text"
                    and getattr(b, "text", "").strip()
                ),
                "",
            )

        return ProposedAction(
            tool_name=getattr(call_block, "name", "") or "",
            arguments=arguments,
            reasoning=reasoning or FALLBACK_REASONING,
            call_id=getattr(call_block, "id", "") or "",
            raw=call_block,
        )

    def give_result(self, call_id: str, tool_name: str, result: str) -> None:
        # The API is stateless, so the assistant's own turn has to be replayed
        # before the result, and result blocks must come first in the user turn.
        if self._last_assistant_content is not None:
            self._messages.append(
                {"role": "assistant", "content": self._last_assistant_content}
            )
            self._last_assistant_content = None

        self._messages.append(
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": call_id,
                        "content": result,
                        "is_error": result.startswith("REFUSED"),
                    }
                ],
            }
        )
