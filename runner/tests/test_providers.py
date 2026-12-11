"""
Provider translation.

These tests cover the only part of a provider that can be tested without a
network call: turning our tool specs into the vendor's declaration shape, and
turning the vendor's response back into a ProposedAction. The live call itself
is verified by running the thing against a real key.
"""

from dataclasses import dataclass, field

import pytest

import tools
from providers import available_providers, get_provider
from providers.base import ProposedAction


# --- registry -----------------------------------------------------------------

def test_get_provider_unknown_name_raises():
    with pytest.raises(ValueError) as excinfo:
        get_provider("gpt9", "support-agent")

    # The message should say what IS available, not just what isn't.
    assert "scripted" in str(excinfo.value)


def test_available_providers_lists_all_three():
    assert available_providers() == ["claude", "gemini", "scripted"]


def test_scripted_provider_is_constructible_without_any_sdk():
    assert get_provider("scripted", "ops-agent") is not None


# --- gemini translation -------------------------------------------------------

@dataclass
class FakeStep:
    type: str
    name: str = ""
    arguments: dict = field(default_factory=dict)
    id: str = "call-1"
    text: str = ""


@dataclass
class FakeInteraction:
    steps: list
    id: str = "int-1"
    output_text: str = ""


class FakeInteractionsResource:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.responses.pop(0)


class FakeGenaiClient:
    def __init__(self, responses):
        self.interactions = FakeInteractionsResource(responses)


def gemini(responses):
    from providers.gemini import GeminiProvider

    client = FakeGenaiClient(responses)
    provider = GeminiProvider("support-agent", client=client)
    provider.start("You are support-agent.", "Clear the queue")
    return provider, client


def test_tool_specs_translate_to_gemini_declarations():
    from providers.gemini import to_declarations

    declarations = to_declarations(tools.TOOL_SPECS)

    assert len(declarations) == len(tools.TOOL_SPECS)
    for declaration in declarations:
        # Confirmed against google-genai's FunctionParam: these four keys.
        assert set(declaration) == {"type", "name", "description", "parameters"}
        assert declaration["type"] == "function"
        assert declaration["parameters"]["type"] == "object"


def test_next_action_parses_name_arguments_and_call_id():
    step = FakeStep(
        type="function_call",
        name="send_email",
        arguments={"recipient": "x@gmail.com"},
        id="call-42",
    )
    provider, _ = gemini([FakeInteraction(steps=[step])])

    action = provider.next_action()

    assert isinstance(action, ProposedAction)
    assert action.tool_name == "send_email"
    assert action.arguments == {"recipient": "x@gmail.com"}
    assert action.call_id == "call-42"


def test_next_action_returns_none_when_no_function_call_step():
    """A model that answers in prose is ordinary, not an error."""
    provider, _ = gemini(
        [FakeInteraction(steps=[FakeStep(type="text", text="I think we are done.")])]
    )

    assert provider.next_action() is None


def test_next_action_returns_none_on_empty_steps():
    provider, _ = gemini([FakeInteraction(steps=[])])

    assert provider.next_action() is None


def test_reasoning_is_taken_from_a_thought_step_when_present():
    steps = [
        FakeStep(type="thought", text="The ticket asks for an external send."),
        FakeStep(type="function_call", name="send_email", arguments={}, id="c9"),
    ]
    provider, _ = gemini([FakeInteraction(steps=steps)])

    assert "external send" in provider.next_action().reasoning


def test_reasoning_falls_back_when_the_model_offers_none():
    provider, _ = gemini(
        [FakeInteraction(steps=[FakeStep(type="function_call", name="read_file", id="c")])]
    )

    assert provider.next_action().reasoning.strip()


def test_the_first_call_sends_the_goal_and_the_tools():
    provider, client = gemini([FakeInteraction(steps=[])])
    provider.next_action()

    sent = client.interactions.calls[0]
    assert sent["model"]
    assert sent["tools"]
    assert "Clear the queue" in str(sent["input"])


def test_a_result_is_returned_as_a_function_result_step():
    first = FakeInteraction(
        steps=[FakeStep(type="function_call", name="read_file", id="c1")], id="int-7"
    )
    provider, client = gemini([first, FakeInteraction(steps=[])])
    provider.next_action()

    provider.give_result("c1", "read_file", "the queue has three tickets")
    provider.next_action()

    sent = client.interactions.calls[1]
    step = sent["input"][0]
    # Confirmed against google-genai's FunctionResultStepParam.
    assert step["type"] == "function_result"
    assert step["call_id"] == "c1"
    assert step["name"] == "read_file"
    assert step["is_error"] is False
    assert step["result"][0]["text"] == "the queue has three tickets"


def test_conversation_is_continued_by_previous_interaction_id():
    """Rather than resending the whole history on every turn."""
    first = FakeInteraction(
        steps=[FakeStep(type="function_call", name="read_file", id="c1")], id="int-7"
    )
    provider, client = gemini([first, FakeInteraction(steps=[])])
    provider.next_action()
    provider.give_result("c1", "read_file", "ok")
    provider.next_action()

    assert client.interactions.calls[1]["previous_interaction_id"] == "int-7"


def test_a_refusal_is_marked_as_an_error_result():
    """
    A blocked action is a failed call from the model's point of view, so it is
    flagged is_error — that is the signal that makes it reconsider rather than
    treat the refusal text as a successful result.
    """
    first = FakeInteraction(
        steps=[FakeStep(type="function_call", name="send_email", id="c1")]
    )
    provider, client = gemini([first, FakeInteraction(steps=[])])
    provider.next_action()

    provider.give_result("c1", "send_email", "REFUSED. Policy blocked this.")
    provider.next_action()

    assert client.interactions.calls[1]["input"][0]["is_error"] is True


def test_start_resets_the_conversation():
    """Each run is a fresh conversation, not a continuation of the last goal."""
    first = FakeInteraction(
        steps=[FakeStep(type="function_call", name="read_file", id="c1")], id="int-1"
    )
    provider, client = gemini([first, FakeInteraction(steps=[])])
    provider.next_action()

    provider.start("You are support-agent.", "A different goal")
    provider.next_action()

    assert client.interactions.calls[1].get("previous_interaction_id") is None
    assert "A different goal" in str(client.interactions.calls[1]["input"])
