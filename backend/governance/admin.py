from django.contrib import admin

from .models import Action, Agent, AgentMessage, Incident, Policy, Run


@admin.register(Agent)
class AgentAdmin(admin.ModelAdmin):
    list_display = ("name", "role", "status", "last_heartbeat_at")
    list_filter = ("status",)


@admin.register(Policy)
class PolicyAdmin(admin.ModelAdmin):
    list_display = ("name", "tool_pattern", "condition_op", "severity", "enabled")
    list_filter = ("severity", "enabled")


@admin.register(Run)
class RunAdmin(admin.ModelAdmin):
    list_display = ("agent", "goal", "status", "started_at", "ended_at")
    list_filter = ("status",)


@admin.register(Action)
class ActionAdmin(admin.ModelAdmin):
    list_display = ("run", "sequence", "tool_name", "verdict", "policy", "created_at")
    list_filter = ("verdict", "tool_name")


@admin.register(AgentMessage)
class AgentMessageAdmin(admin.ModelAdmin):
    list_display = ("from_agent", "to_agent", "run", "created_at")


@admin.register(Incident)
class IncidentAdmin(admin.ModelAdmin):
    list_display = ("action", "status", "resolved_by", "created_at", "resolved_at")
    list_filter = ("status",)
