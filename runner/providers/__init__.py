"""Provider registry. `--provider` picks one by name."""

from __future__ import annotations

from typing import Callable

from .base import ProposedAction, Provider
from .scripted import ScriptedProvider

__all__ = ["ProposedAction", "Provider", "get_provider", "available_providers"]


def _scripted(agent_name: str, **_: object) -> Provider:
    return ScriptedProvider(agent_name)


def _gemini(agent_name: str, **kwargs: object) -> Provider:
    from .gemini import GeminiProvider  # imported lazily: the SDK is optional

    return GeminiProvider(agent_name, **kwargs)


def _claude(agent_name: str, **kwargs: object) -> Provider:
    from .claude import ClaudeProvider  # imported lazily: the SDK is optional

    return ClaudeProvider(agent_name, **kwargs)


FACTORIES: dict[str, Callable[..., Provider]] = {
    "scripted": _scripted,
    "gemini": _gemini,
    "claude": _claude,
}


def available_providers() -> list[str]:
    return sorted(FACTORIES)


def get_provider(name: str, agent_name: str, **kwargs: object) -> Provider:
    factory = FACTORIES.get(name)
    if factory is None:
        raise ValueError(
            f"Unknown provider {name!r}. Available: {', '.join(available_providers())}."
        )
    return factory(agent_name, **kwargs)
