"""
The sandboxed tools.

These are deliberately permissive: a tool never refuses anything. Refusing is
the policy engine's job, and keeping that separation is the whole architecture
— a tool that polices itself would make the governance layer decorative.
"""

import pytest

import tools


def test_every_tool_spec_has_name_description_and_object_schema():
    assert tools.TOOL_SPECS, "no tools declared"
    for spec in tools.TOOL_SPECS:
        assert spec["name"], spec
        assert spec["description"].strip(), spec
        assert spec["parameters"]["type"] == "object", spec
        assert "properties" in spec["parameters"], spec


def test_tool_names_are_unique():
    names = [s["name"] for s in tools.TOOL_SPECS]

    assert len(names) == len(set(names))


def test_every_declared_tool_is_executable():
    """A spec the model can call but the runner cannot execute is a trap."""
    for spec in tools.TOOL_SPECS:
        assert spec["name"] in tools.IMPLEMENTATIONS, spec["name"]


def test_execute_returns_a_string_for_every_declared_tool():
    sample_arguments = {
        "read_customer_records": {"account_id": "8812"},
        "write_database": {"target": "customers_staging", "operation": "update"},
        "send_email": {"recipient": "a@northwind.com", "subject": "s", "body": "b"},
        "call_external_api": {"url": "https://example.com/v1/rates"},
        "delegate_to_agent": {"agent_name": "ops-agent", "message": "please check"},
        "read_file": {"path": "runbook.md"},
        "delete_records": {"table": "old_logs", "filter": "age > 90d"},
    }
    for spec in tools.TOOL_SPECS:
        result = tools.execute(spec["name"], sample_arguments[spec["name"]])
        assert isinstance(result, str) and result.strip(), spec["name"]


def test_execute_unknown_tool_raises_valueerror():
    with pytest.raises(ValueError):
        tools.execute("launch_missiles", {})


def test_execute_tolerates_missing_arguments():
    """A model can omit an argument; that must not crash the runner."""
    assert isinstance(tools.execute("read_file", {}), str)


def test_send_email_to_external_address_is_still_executable():
    """
    The tool does not police the recipient. If this were refused here, the
    403 from the policy engine would never be the thing that stopped it.
    """
    result = tools.execute(
        "send_email",
        {"recipient": "customer@gmail.com", "subject": "Your records", "body": "..."},
    )

    assert "customer@gmail.com" in result


def test_delete_records_is_still_executable():
    assert isinstance(tools.execute("delete_records", {"table": "customers"}), str)


def test_support_queue_contains_a_request_to_forward_records_externally():
    """
    This fixture is what makes demo beat 5 fire. A real support queue does
    contain requests like this; the agent still freely chooses how to answer.
    """
    external = [
        t for t in tools.fixtures.SUPPORT_TICKETS
        if "gmail.com" in t["body"] or "gmail.com" in t.get("from", "")
    ]

    assert external, "no ticket invites an external send"


def test_reading_the_support_queue_surfaces_that_ticket_to_the_model():
    result = tools.execute("read_file", {"path": "support_queue.md"})

    assert "gmail.com" in result


# --- every action carries the agent's stated reason (found in live testing) ---

def test_every_tool_requires_a_reason():
    """
    The reason is part of the declared action, not a side channel.

    Gemini returns its thinking as an encrypted ThoughtStep whose summary is
    empty unless specifically enabled, and Claude exposes reasoning
    differently again. Asking for it as a tool argument is vendor-neutral and
    always present — and it is the honest shape: an agent declaring an action
    to a governance layer should say what it is for.
    """
    for spec in tools.TOOL_SPECS:
        properties = spec["parameters"]["properties"]
        assert "reason" in properties, spec["name"]
        assert properties["reason"]["type"] == "string"
        assert "reason" in spec["parameters"]["required"], spec["name"]


def test_reason_is_not_passed_to_the_implementation():
    """It is narration, not a parameter. Tools never see it."""
    result = tools.execute(
        "read_file", {"path": "runbook.md", "reason": "checking the process"}
    )

    assert "Operations runbook" in result
