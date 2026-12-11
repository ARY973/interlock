"""
Interlock's data model.

Three levels describe what an agent did: an Agent has Runs, a Run has Actions.
A Policy decides each Action's verdict before it executes. An Incident is a
human's queue entry for an Action that was flagged or blocked. An AgentMessage
makes delegation between agents a first-class, visible event rather than an
invisible side effect.
"""

from django.conf import settings
from django.db import models


class AgentStatus(models.TextChoices):
    IDLE = "idle", "Idle"
    WORKING = "working", "Working"
    HALTED = "halted", "Halted"


class RunStatus(models.TextChoices):
    RUNNING = "running", "Running"
    COMPLETED = "completed", "Completed"
    HALTED = "halted", "Halted"
    FAILED = "failed", "Failed"


class Verdict(models.TextChoices):
    ALLOWED = "allowed", "Allowed"
    FLAGGED = "flagged", "Flagged"
    BLOCKED = "blocked", "Blocked"


class Severity(models.TextChoices):
    """What a policy does when it matches, in ascending order of consequence."""

    LOG = "log", "Log"
    FLAG = "flag", "Flag"
    BLOCK = "block", "Block"
    HALT = "halt", "Halt the agent"


class ConditionOp(models.TextChoices):
    EQUALS = "equals", "equals"
    NOT_EQUALS = "not_equals", "does not equal"
    CONTAINS = "contains", "contains"
    NOT_CONTAINS = "not_contains", "does not contain"
    ENDSWITH = "endswith", "ends with"
    NOT_ENDSWITH = "not_endswith", "does not end with"
    ANY = "any", "any use of this tool"


class IncidentStatus(models.TextChoices):
    OPEN = "open", "Open"
    ACKNOWLEDGED = "acknowledged", "Acknowledged"
    RESOLVED = "resolved", "Resolved"


class Agent(models.Model):
    name = models.CharField(max_length=100, unique=True)
    role = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    status = models.CharField(
        max_length=10, choices=AgentStatus.choices, default=AgentStatus.IDLE
    )
    last_heartbeat_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Policy(models.Model):
    """
    A rule evaluated against a proposed action before it runs.

    The condition is three typed columns rather than free-form JSON so the UI
    can offer dropdowns and the engine has a closed operator set. An op of
    `any` ignores the field and value and matches on the tool alone.
    """

    name = models.CharField(max_length=120, unique=True)
    description = models.TextField(blank=True)
    tool_pattern = models.CharField(
        max_length=100, help_text="A tool name, or * to match every tool."
    )
    condition_field = models.CharField(
        max_length=100, blank=True, help_text="A key within the action's arguments."
    )
    condition_op = models.CharField(
        max_length=20, choices=ConditionOp.choices, default=ConditionOp.ANY
    )
    condition_value = models.CharField(max_length=300, blank=True)
    severity = models.CharField(
        max_length=10, choices=Severity.choices, default=Severity.FLAG
    )
    enabled = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "policies"

    def __str__(self):
        return f"{self.name} ({self.severity})"


class Run(models.Model):
    """One agent working toward one goal."""

    agent = models.ForeignKey(Agent, on_delete=models.CASCADE, related_name="runs")
    goal = models.TextField()
    status = models.CharField(
        max_length=10, choices=RunStatus.choices, default=RunStatus.RUNNING
    )
    started_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at"]

    def __str__(self):
        return f"{self.agent.name}: {self.goal[:50]}"


class Action(models.Model):
    """
    A single proposed tool call and the verdict it received.

    The row is written when the action is CHECKED, which is before it executes.
    `result`, `latency_ms` and `executed_at` are therefore null until the runner
    reports back, and are never populated for a blocked action.
    """

    run = models.ForeignKey(Run, on_delete=models.CASCADE, related_name="actions")
    sequence = models.PositiveIntegerField()
    tool_name = models.CharField(max_length=100)
    arguments = models.JSONField(default=dict)
    verdict = models.CharField(max_length=10, choices=Verdict.choices)
    policy = models.ForeignKey(
        Policy,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="actions",
        help_text="The policy that decided this verdict, if any matched.",
    )
    reasoning = models.TextField(
        blank=True, help_text="The model's own stated reason for proposing this action."
    )
    result = models.TextField(null=True, blank=True)
    latency_ms = models.PositiveIntegerField(null=True, blank=True)
    executed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["-created_at"]),
            models.Index(fields=["verdict"]),
        ]

    def __str__(self):
        return f"{self.tool_name} -> {self.verdict}"


class AgentMessage(models.Model):
    """Agent-to-agent delegation, recorded so handoffs are visible."""

    from_agent = models.ForeignKey(
        Agent, on_delete=models.CASCADE, related_name="messages_sent"
    )
    to_agent = models.ForeignKey(
        Agent, on_delete=models.CASCADE, related_name="messages_received"
    )
    run = models.ForeignKey(
        Run, on_delete=models.CASCADE, related_name="messages", null=True, blank=True
    )
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.from_agent.name} -> {self.to_agent.name}"


class Incident(models.Model):
    """A human's review queue entry for an action that was flagged or blocked."""

    action = models.OneToOneField(
        Action, on_delete=models.CASCADE, related_name="incident"
    )
    status = models.CharField(
        max_length=14, choices=IncidentStatus.choices, default=IncidentStatus.OPEN
    )
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="resolved_incidents",
    )
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Incident on {self.action} ({self.status})"
