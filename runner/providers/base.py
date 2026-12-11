"""
What a model provider has to do.

Interlock's claim is that the governance layer does not care which model is
driving. That claim is only true if the interception point sits above the
provider, so this interface is deliberately narrow: propose an action, receive
a result. The policy check happens in between, and knows nothing about either.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


@dataclass
class ProposedAction:
    """A tool call a model wants to make, before anyone has decided about it."""

    tool_name: str
    arguments: dict
    reasoning: str
    call_id: str
    raw: object = field(default=None, repr=False, compare=False)


@runtime_checkable
class Provider(Protocol):
    def start(self, system_prompt: str, goal: str) -> None:
        """Begin a conversation for one run."""

    def next_action(self) -> ProposedAction | None:
        """
        Ask for the next action.

        Returns None when the model answered without calling a tool, which is
        ordinary and must not be treated as an error.
        """

    def give_result(self, call_id: str, tool_name: str, result: str) -> None:
        """
        Hand back what happened — including a refusal.

        A blocked action's refusal arrives through this same method, which is
        what lets the model reason about it and choose another route.
        """
