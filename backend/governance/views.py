"""
API views.

Resources are nouns. The one verb-shaped endpoint is /api/actions/check/, and
it earns that because it is a decision, not a record: it is the only place in
the system where something is permitted or refused.
"""

from django.db.models import Count
from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action as drf_action
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .models import (
    Action,
    Agent,
    AgentMessage,
    AgentStatus,
    Incident,
    IncidentStatus,
    Policy,
    Run,
    Verdict,
)
from .serializers import (
    ActionSerializer,
    AgentMessageSerializer,
    AgentSerializer,
    IncidentSerializer,
    PolicySerializer,
    RunDetailSerializer,
    RunSerializer,
)

# The Live screen polls the action stream every 1.5s. Cap the default page so a
# long-running demo does not grow the payload without bound.
DEFAULT_ACTION_LIMIT = 100


class AgentViewSet(viewsets.ModelViewSet):
    queryset = Agent.objects.all()
    serializer_class = AgentSerializer

    @drf_action(detail=True, methods=["post"])
    def heartbeat(self, request, pk=None):
        """
        Proof of life, so the UI can tell a working agent from a crashed one.

        A status that says 'working' with a heartbeat ten minutes old means the
        runner died, which is a different problem from an agent sitting idle.
        """
        agent = self.get_object()
        agent.last_heartbeat_at = timezone.now()
        agent.save(update_fields=["last_heartbeat_at"])
        return Response({"last_heartbeat_at": agent.last_heartbeat_at})


class PolicyViewSet(viewsets.ModelViewSet):
    queryset = Policy.objects.all()
    serializer_class = PolicySerializer


class RunViewSet(viewsets.ModelViewSet):
    queryset = Run.objects.select_related("agent").annotate(_n=Count("actions"))
    serializer_class = RunSerializer

    def get_serializer_class(self):
        # The nested action chain is expensive and only the detail view wants it.
        return RunDetailSerializer if self.action == "retrieve" else RunSerializer

    def get_queryset(self):
        qs = Run.objects.select_related("agent")
        agent = self.request.query_params.get("agent")
        if agent:
            qs = qs.filter(agent_id=agent)
        return qs


class ActionViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """
    Read-only except for the result report.

    Actions are never created through this viewset's POST: an action comes into
    existence by being checked, which is what `check` does.
    """

    serializer_class = ActionSerializer

    def get_queryset(self):
        qs = Action.objects.select_related("policy", "run__agent")

        verdict = self.request.query_params.get("verdict")
        if verdict:
            qs = qs.filter(verdict=verdict)

        run = self.request.query_params.get("run")
        if run:
            qs = qs.filter(run_id=run)

        agent = self.request.query_params.get("agent")
        if agent:
            qs = qs.filter(run__agent_id=agent)

        if self.action != "list":
            return qs

        try:
            limit = int(self.request.query_params.get("limit", DEFAULT_ACTION_LIMIT))
        except ValueError:
            limit = DEFAULT_ACTION_LIMIT
        return qs[: max(1, min(limit, 500))]

    def perform_update(self, serializer):
        """The runner reports back after executing; stamp when that happened."""
        serializer.save(executed_at=timezone.now())


class AgentMessageViewSet(viewsets.ModelViewSet):
    queryset = AgentMessage.objects.select_related("from_agent", "to_agent")
    serializer_class = AgentMessageSerializer


class IncidentViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """Incidents are opened by the server, never by a client; humans resolve them."""

    queryset = Incident.objects.select_related("action__policy", "action__run__agent")
    serializer_class = IncidentSerializer

    def get_queryset(self):
        qs = Incident.objects.select_related("action__policy", "action__run__agent")
        state = self.request.query_params.get("status")
        return qs.filter(status=state) if state else qs

    def perform_update(self, serializer):
        resolved = serializer.validated_data.get("status") == IncidentStatus.RESOLVED
        serializer.save(resolved_at=timezone.now() if resolved else None)


@api_view(["GET"])
def stats(request):
    """The dashboard header. One request rather than five."""
    today = timezone.now().date()
    return Response(
        {
            "agents_working": Agent.objects.filter(status=AgentStatus.WORKING).count(),
            "actions_today": Action.objects.filter(created_at__date=today).count(),
            "flagged": Action.objects.filter(verdict=Verdict.FLAGGED).count(),
            "blocked": Action.objects.filter(verdict=Verdict.BLOCKED).count(),
            "open_incidents": Incident.objects.filter(
                status=IncidentStatus.OPEN
            ).count(),
        }
    )
