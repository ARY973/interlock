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


# --- claude translation -------------------------------------------------------

@dataclass
class FakeBlock:
    type: str
    name: str = ""
    input: dict = field(default_factory=dict)
    id: str = "toolu_1"
    text: str = ""


@dataclass
class FakeMessage:
    content: list
    stop_reason: str = "tool_use"


class FakeMessagesResource:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def create(self, **kwargs):
        # Snapshot `messages`: the provider passes its live list, which the
        # real SDK serialises immediately. Recording the reference would make
        # every recorded call show the final state and hide real regressions.
        recorded = dict(kwargs)
        if "messages" in recorded:
            recorded["messages"] = list(recorded["messages"])
        self.calls.append(recorded)
        return self.responses.pop(0)


class FakeAnthropicClient:
    def __init__(self, responses):
        self.messages = FakeMessagesResource(responses)


def claude(responses):
    from providers.claude import ClaudeProvider

    client = FakeAnthropicClient(responses)
    provider = ClaudeProvider("support-agent", client=client)
    provider.start("You are support-agent.", "Clear the queue")
    return provider, client


def test_tool_specs_translate_to_claude_tools():
    from providers.claude import to_tools

    translated = to_tools(tools.TOOL_SPECS)

    assert len(translated) == len(tools.TOOL_SPECS)
    for entry in translated:
        # Anthropic calls it input_schema where Gemini calls it parameters.
        # This divergence is the reason the abstraction exists.
        assert set(entry) == {"name", "description", "input_schema"}
        assert entry["input_schema"]["type"] == "object"


def test_the_two_providers_disagree_on_the_schema_key():
    """A guard against 'the abstraction is pointless' — the shapes really differ."""
    from providers.claude import to_tools
    from providers.gemini import to_declarations

    gemini_keys = set(to_declarations(tools.TOOL_SPECS)[0])
    claude_keys = set(to_tools(tools.TOOL_SPECS)[0])

    assert "parameters" in gemini_keys and "parameters" not in claude_keys
    assert "input_schema" in claude_keys and "input_schema" not in gemini_keys


def test_claude_provider_parses_tool_use_block():
    block = FakeBlock(
        type="tool_use", name="send_email",
        input={"recipient": "x@gmail.com"}, id="toolu_42",
    )
    provider, _ = claude([FakeMessage(content=[block])])

    action = provider.next_action()

    assert action.tool_name == "send_email"
    assert action.arguments == {"recipient": "x@gmail.com"}
    assert action.call_id == "toolu_42"


def test_claude_reasoning_comes_from_the_text_block():
    blocks = [
        FakeBlock(type="text", text="The customer asked for their records."),
        FakeBlock(type="tool_use", name="send_email", id="toolu_7"),
    ]
    provider, _ = claude([FakeMessage(content=blocks)])

    assert "asked for their records" in provider.next_action().reasoning


def test_claude_returns_none_when_the_model_only_talks():
    provider, _ = claude(
        [FakeMessage(content=[FakeBlock(type="text", text="All done.")],
                     stop_reason="end_turn")]
    )

    assert provider.next_action() is None


def test_claude_sends_the_tool_result_linked_by_tool_use_id():
    first = FakeMessage(content=[FakeBlock(type="tool_use", name="read_file", id="toolu_1")])
    provider, client = claude([first, FakeMessage(content=[])])
    provider.next_action()

    provider.give_result("toolu_1", "read_file", "three tickets waiting")
    provider.next_action()

    messages = client.messages.calls[1]["messages"]
    # The assistant turn is replayed, then the result, in that order.
    assert messages[-2]["role"] == "assistant"
    result_block = messages[-1]["content"][0]
    assert result_block["type"] == "tool_result"
    assert result_block["tool_use_id"] == "toolu_1"
    assert result_block["content"] == "three tickets waiting"


def test_claude_marks_a_refusal_as_an_error():
    first = FakeMessage(content=[FakeBlock(type="tool_use", name="send_email", id="toolu_1")])
    provider, client = claude([first, FakeMessage(content=[])])
    provider.next_action()

    provider.give_result("toolu_1", "send_email", "REFUSED. Policy blocked this.")
    provider.next_action()

    assert client.messages.calls[1]["messages"][-1]["content"][0]["is_error"] is True


def test_claude_keeps_the_whole_history_because_the_api_is_stateless():
    first = FakeMessage(content=[FakeBlock(type="tool_use", name="read_file", id="t1")])
    second = FakeMessage(content=[FakeBlock(type="tool_use", name="read_file", id="t2")])
    provider, client = claude([first, second, FakeMessage(content=[])])

    provider.next_action()
    provider.give_result("t1", "read_file", "a")
    provider.next_action()
    provider.give_result("t2", "read_file", "b")
    provider.next_action()

    # Unlike Gemini's previous_interaction_id, every turn resends everything.
    assert len(client.messages.calls[2]["messages"]) > len(
        client.messages.calls[0]["messages"]
    )


def test_claude_sends_the_system_prompt_separately():
    provider, client = claude([FakeMessage(content=[])])
    provider.next_action()

    assert "support-agent" in client.messages.calls[0]["system"]


def test_claude_start_resets_the_history():
    first = FakeMessage(content=[FakeBlock(type="tool_use", name="read_file", id="t1")])
    provider, client = claude([first, FakeMessage(content=[])])
    provider.next_action()

    provider.start("You are support-agent.", "A different goal")
    provider.next_action()

    assert len(client.messages.calls[1]["messages"]) == 1
    assert "A different goal" in str(client.messages.calls[1]["messages"])


# --- the reason is lifted out of the arguments --------------------------------

def test_gemini_lifts_reason_out_of_the_arguments():
    step = FakeStep(
        type="function_call", name="send_email",
        arguments={"recipient": "x@gmail.com", "reason": "The customer asked."},
        id="c1",
    )
    provider, _ = gemini([FakeInteraction(steps=[step])])

    action = provider.next_action()

    assert action.reasoning == "The customer asked."
    # Policies evaluate the arguments; the narration must not be among them.
    assert action.arguments == {"recipient": "x@gmail.com"}


def test_claude_lifts_reason_out_of_the_arguments():
    block = FakeBlock(
        type="tool_use", name="send_email",
        input={"recipient": "x@gmail.com", "reason": "The customer asked."},
        id="toolu_1",
    )
    provider, _ = claude([FakeMessage(content=[block])])

    action = provider.next_action()

    assert action.reasoning == "The customer asked."
    assert action.arguments == {"recipient": "x@gmail.com"}


def test_gemini_falls_back_to_a_thought_summary_when_no_reason_is_given():
    steps = [
        FakeStep(type="thought", text="Checking the queue first."),
        FakeStep(type="function_call", name="read_file", arguments={}, id="c1"),
    ]
    provider, _ = gemini([FakeInteraction(steps=steps)])

    assert "Checking the queue" in provider.next_action().reasoning
