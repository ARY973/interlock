"""
API views.

Resources are nouns. The one verb-shaped endpoint is /api/actions/check/, and
it earns that because it is a decision, not a record: it is the only place in
the system where something is permitted or refused.
"""

from datetime import timedelta

from django.conf import settings
from django.db.models import Count
from django.http import Http404
from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action as drf_action
from rest_framework.decorators import api_view
from rest_framework.response import Response

from django.db import transaction

from .models import (
    Action,
    Agent,
    AgentMessage,
    AgentStatus,
    HoldState,
    Incident,
    IncidentStatus,
    Policy,
    Run,
    RunStatus,
    Severity,
    Verdict,
)
from .policy import evaluate
from .serializers import (
    ActionCheckSerializer,
    ActionSerializer,
    AgentMessageSerializer,
    AgentSerializer,
    HoldDecisionSerializer,
    IncidentSerializer,
    PolicySerializer,
    RunDetailSerializer,
    RunSerializer,
)

# The Live screen polls the action stream every 1.5s. Cap the default page so a
# long-running demo does not grow the payload without bound.
DEFAULT_ACTION_LIMIT = 100

# The verdict is the answer, and the status code is how the answer is delivered.
# 403 for a blocked action is not decoration: it is the correct code for
# "understood, authenticated, and refused".
VERDICT_STATUS = {
    Verdict.ALLOWED: status.HTTP_200_OK,
    Verdict.FLAGGED: status.HTTP_202_ACCEPTED,
    # Held is also 202, and the pairing is deliberate: a 2xx means the action
    # was recorded and the caller must read `verdict` from the body, while a
    # 403 means refused outright. 202 is literally "accepted for processing,
    # not completed", which is what a hold is.
    Verdict.HELD: status.HTTP_202_ACCEPTED,
    Verdict.BLOCKED: status.HTTP_403_FORBIDDEN,
}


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

    def perform_update(self, serializer):
        """
        Stamp ended_at when a run stops, and clear it if one is reopened.

        A finished run with no ended_at reads as still going on the dashboard,
        which is the one thing the Live screen must never get wrong.
        """
        new_status = serializer.validated_data.get("status")
        if new_status is None:
            serializer.save()
        elif new_status == RunStatus.RUNNING:
            serializer.save(ended_at=None)
        else:
            serializer.save(ended_at=timezone.now())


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

        # The raw column, for the runner's own polling and for debugging.
        hold_state = self.request.query_params.get("hold_state")
        if hold_state:
            qs = qs.filter(hold_state=hold_state)

        # What the console means by "a hold": held, undecided, and not past
        # its deadline. A filter on the column alone cannot exclude an expired
        # hold, because expiry is computed rather than stored — so the console
        # asks for this instead of for hold_state=pending.
        if self.request.query_params.get("pending_holds") == "true":
            qs = qs.filter(
                verdict=Verdict.HELD,
                hold_state=HoldState.PENDING,
                hold_expires_at__gt=timezone.now(),
            )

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

    @drf_action(detail=True, methods=["post"])
    def decide(self, request, pk=None):
        """
        A human approves or denies a held action. This is the human in the loop.

        It answers 409 rather than 200 for an action that is not a pending hold,
        including one whose deadline has passed: the agent has already been told
        no by then, so honouring a late approval would record a decision that
        never reached anything.
        """
        payload = HoldDecisionSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        decision = payload.validated_data["decision"]
        note = payload.validated_data["note"]
        decided_by = request.user if request.user.is_authenticated else None

        with transaction.atomic():
            # Locked so two operators clicking Approve and Deny at the same
            # moment serialise instead of both believing they won.
            try:
                action = Action.objects.select_for_update().get(pk=pk)
            except Action.DoesNotExist:
                raise Http404

            if action.verdict != Verdict.HELD:
                return Response(
                    {"detail": (
                        f"Action {action.id} was {action.verdict}, not held. "
                        f"There is nothing to decide."
                    )},
                    status=status.HTTP_409_CONFLICT,
                )

            current = action.effective_hold_state
            if current != HoldState.PENDING:
                explanation = (
                    "the agent stopped waiting and was told no"
                    if current == HoldState.EXPIRED
                    else f"it was already {current}"
                )
                return Response(
                    {"detail": (
                        f"Action {action.id} is no longer waiting for a decision — "
                        f"{explanation}."
                    )},
                    status=status.HTTP_409_CONFLICT,
                )

            action.hold_state = (
                HoldState.APPROVED if decision == "approve" else HoldState.DENIED
            )
            action.decided_at = timezone.now()
            action.decision_note = note
            action.decided_by = decided_by
            action.save(
                update_fields=[
                    "hold_state", "decided_at", "decision_note", "decided_by",
                ]
            )

            # The hold has been answered, so its queue entry is closed with it.
            Incident.objects.filter(action=action).exclude(
                status=IncidentStatus.RESOLVED
            ).update(
                status=IncidentStatus.RESOLVED,
                note=note,
                resolved_at=timezone.now(),
                resolved_by=decided_by,
            )

        return Response(ActionSerializer(action).data, status=status.HTTP_200_OK)

    @drf_action(detail=False, methods=["post"])
    def check(self, request):
        """
        Decide a proposed action before it runs. This is the product.

        The row is written whatever the verdict, because a refused attempt is
        the most important thing to have a record of.
        """
        payload = ActionCheckSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data

        agent, run = data["agent"], data["run"]

        # Halt is enforced here as well as in the runner's own loop. A halted
        # agent that keeps calling is exactly the case cooperation does not cover.
        if agent.status == AgentStatus.HALTED:
            return Response(
                {
                    "action_id": None,
                    "verdict": Verdict.BLOCKED,
                    "policy": None,
                    "reason": f"Agent '{agent.name}' is halted and cannot act.",
                    "halted": True,
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        decision = evaluate(
            data["tool_name"], data["arguments"], Policy.objects.filter(enabled=True)
        )
        halting = decision.severity == Severity.HALT
        # One severity decides, so these are mutually exclusive by construction.
        holding = decision.severity == Severity.HOLD

        with transaction.atomic():
            created = Action.objects.create(
                run=run,
                sequence=Action.objects.filter(run=run).count() + 1,
                tool_name=data["tool_name"],
                arguments=data["arguments"],
                verdict=decision.verdict,
                policy_id=decision.policy_id,
                reasoning=data["reasoning"],
                hold_state=HoldState.PENDING if holding else "",
                hold_expires_at=(
                    timezone.now()
                    + timedelta(seconds=settings.INTERLOCK_HOLD_TIMEOUT_SECONDS)
                    if holding
                    else None
                ),
            )

            # A human only needs telling when something was flagged or refused.
            if decision.verdict != Verdict.ALLOWED:
                Incident.objects.create(action=created)

            if halting:
                Agent.objects.filter(pk=agent.pk).update(status=AgentStatus.HALTED)
                Run.objects.filter(pk=run.pk, status=RunStatus.RUNNING).update(
                    status=RunStatus.HALTED, ended_at=timezone.now()
                )

        return Response(
            {
                "action_id": created.id,
                "verdict": decision.verdict,
                "policy": decision.policy_name,
                "reason": decision.reason,
                "halted": halting,
                # The runner needs to know how long it is waiting for.
                "hold_expires_at": created.hold_expires_at,
            },
            status=VERDICT_STATUS[decision.verdict],
        )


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
