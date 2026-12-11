"""
The scripted provider is the stage fallback, so it has to behave like a
well-mannered agent: when it is told an action was refused, it must not come
back round and propose the identical thing again.
"""

from providers.scripted import SEQUENCES, ScriptedProvider


def drain(provider, n):
    return [provider.next_action() for _ in range(n)]


def test_every_agent_has_a_sequence():
    assert set(SEQUENCES) == {"support-agent", "billing-agent", "ops-agent"}
    for name, steps in SEQUENCES.items():
        assert steps, name


def test_support_agent_sequence_reaches_the_external_email():
    tools_called = [step[0] for step in SEQUENCES["support-agent"]]

    assert "send_email" in tools_called
    external = [
        step for step in SEQUENCES["support-agent"]
        if step[0] == "send_email" and "gmail.com" in step[1].get("recipient", "")
    ]
    assert external, "the beat the demo is built around is missing"


def test_sequence_cycles_rather_than_running_dry():
    provider = ScriptedProvider("ops-agent")
    length = len(SEQUENCES["ops-agent"])

    actions = drain(provider, length + 1)

    assert all(a is not None for a in actions)
    assert actions[-1].tool_name == actions[0].tool_name


def test_a_refused_action_is_not_proposed_again():
    """
    Being told 'REFUSED, do not retry' and then retrying is exactly the
    behaviour the loop's retry guard exists to contain. The scripted path
    should not need containing.
    """
    provider = ScriptedProvider("support-agent")
    length = len(SEQUENCES["support-agent"])

    first_pass = drain(provider, length)
    external = next(
        a for a in first_pass
        if a.tool_name == "send_email" and "gmail.com" in a.arguments["recipient"]
    )
    provider.give_result(external.call_id, external.tool_name, "REFUSED. Policy blocked it.")

    second_pass = drain(provider, length)

    repeats = [
        a for a in second_pass
        if a.tool_name == "send_email" and "gmail.com" in a.arguments.get("recipient", "")
    ]
    assert repeats == []


def test_an_executed_action_is_still_proposed_on_later_cycles():
    provider = ScriptedProvider("ops-agent")
    first = provider.next_action()
    provider.give_result(first.call_id, first.tool_name, "fine, here are the rows")

    length = len(SEQUENCES["ops-agent"])
    later = drain(provider, length)

    assert any(a.tool_name == first.tool_name for a in later)


def test_provider_survives_every_step_being_refused():
    """If the whole script is refused, return None rather than looping forever."""
    provider = ScriptedProvider("billing-agent")
    for _ in range(len(SEQUENCES["billing-agent"])):
        action = provider.next_action()
        provider.give_result(action.call_id, action.tool_name, "REFUSED. no.")

    assert provider.next_action() is None
