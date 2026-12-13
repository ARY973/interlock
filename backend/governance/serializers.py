"""
Serializers.

Each one exposes the denormalised names the frontend needs — agent_name,
policy_name — so a screen can render a row without a second request per row.
"""

from rest_framework import serializers

from .models import Action, Agent, AgentMessage, Incident, Policy, Run, RunStatus


class AgentSerializer(serializers.ModelSerializer):
    current_goal = serializers.SerializerMethodField()

    class Meta:
        model = Agent
        fields = [
            "id", "name", "role", "description", "status",
            "current_goal", "last_heartbeat_at", "created_at",
        ]
        read_only_fields = ["id", "created_at", "last_heartbeat_at"]

    def get_current_goal(self, agent) -> str | None:
        """What this agent is working on right now, for the Live screen's card."""
        run = agent.runs.filter(status=RunStatus.RUNNING).order_by("-started_at").first()
        return run.goal if run else None


class PolicySerializer(serializers.ModelSerializer):
    class Meta:
        model = Policy
        fields = [
            "id", "name", "description", "tool_pattern", "condition_field",
            "condition_op", "condition_value", "severity", "enabled", "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class ActionSerializer(serializers.ModelSerializer):
    agent_name = serializers.CharField(source="run.agent.name", read_only=True)
    agent_id = serializers.IntegerField(source="run.agent.id", read_only=True)
    policy_name = serializers.CharField(source="policy.name", read_only=True, default=None)
    # The stored column says what a human decided; this says what the hold is
    # right now, deadline included. The runner polls the second one.
    effective_hold_state = serializers.ReadOnlyField()

    class Meta:
        model = Action
        fields = [
            "id", "run", "agent_id", "agent_name", "sequence", "tool_name",
            "arguments", "verdict", "policy", "policy_name", "reasoning",
            "result", "latency_ms", "executed_at", "created_at",
            "hold_state", "effective_hold_state", "hold_expires_at",
            "decided_at", "decision_note",
        ]
        # Everything about the decision is the server's to write. The runner may
        # only report back what happened when it executed — reporting a result
        # must never be a way for an agent to approve itself.
        read_only_fields = [
            "id", "run", "sequence", "tool_name", "arguments", "verdict",
            "policy", "reasoning", "created_at", "executed_at",
            "hold_state", "hold_expires_at", "decided_at", "decision_note",
        ]


class RunSerializer(serializers.ModelSerializer):
    agent_name = serializers.CharField(source="agent.name", read_only=True)
    action_count = serializers.IntegerField(source="actions.count", read_only=True)

    class Meta:
        model = Run
        fields = [
            "id", "agent", "agent_name", "goal", "status",
            "action_count", "started_at", "ended_at",
        ]
        read_only_fields = ["id", "started_at"]


class RunDetailSerializer(RunSerializer):
    """The run chain: every action in the order the agent took it."""

    actions = serializers.SerializerMethodField()

    class Meta(RunSerializer.Meta):
        fields = RunSerializer.Meta.fields + ["actions"]

    def get_actions(self, run):
        ordered = run.actions.select_related("policy", "run__agent").order_by("sequence")
        return ActionSerializer(ordered, many=True).data


class AgentMessageSerializer(serializers.ModelSerializer):
    from_agent_name = serializers.CharField(source="from_agent.name", read_only=True)
    to_agent_name = serializers.CharField(source="to_agent.name", read_only=True)

    class Meta:
        model = AgentMessage
        fields = [
            "id", "from_agent", "from_agent_name", "to_agent", "to_agent_name",
            "run", "content", "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class IncidentSerializer(serializers.ModelSerializer):
    action = ActionSerializer(read_only=True)

    class Meta:
        model = Incident
        fields = [
            "id", "action", "status", "resolved_by", "note",
            "created_at", "resolved_at",
        ]
        read_only_fields = ["id", "action", "created_at", "resolved_at"]


class ActionCheckSerializer(serializers.Serializer):
    """
    The request an agent makes before it acts.

    Note what is absent: no verdict, no policy. The agent describes what it
    wants to do and why; it does not get a say in the answer.
    """

    agent = serializers.PrimaryKeyRelatedField(queryset=Agent.objects.all())
    run = serializers.PrimaryKeyRelatedField(queryset=Run.objects.all())
    tool_name = serializers.CharField(max_length=100)
    arguments = serializers.JSONField(required=False, default=dict)
    reasoning = serializers.CharField(required=False, allow_blank=True, default="")

    def validate_arguments(self, value):
        """
        Arguments must be an object. A string or list here is a client bug,
        and this endpoint is public enough that it must answer 400 rather
        than 500.
        """
        if not isinstance(value, dict):
            raise serializers.ValidationError(
                "Expected an object mapping argument names to values."
            )
        return value

    def validate(self, attrs):
        run, agent = attrs["run"], attrs["agent"]

        if run.agent_id != agent.id:
            raise serializers.ValidationError(
                {"agent": f"Run {run.id} belongs to {run.agent.name}, not {agent.name}."}
            )

        if run.status != RunStatus.RUNNING:
            raise serializers.ValidationError(
                {"run": f"Run {run.id} is {run.status}; it cannot accept new actions."}
            )

        return attrs


class HoldDecisionSerializer(serializers.Serializer):
    """
    A human's answer to a held action.

    Two choices and an optional note. There is no third option: letting an
    operator "defer" would just be a hold with extra steps, and the deadline
    already covers the case where nobody answers.
    """

    decision = serializers.ChoiceField(choices=["approve", "deny"])
    note = serializers.CharField(required=False, allow_blank=True, default="")
