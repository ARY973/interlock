from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    ActionViewSet,
    AgentMessageViewSet,
    AgentViewSet,
    IncidentViewSet,
    PolicyViewSet,
    RunViewSet,
    stats,
)

router = DefaultRouter()
router.register("agents", AgentViewSet, basename="agent")
router.register("policies", PolicyViewSet, basename="policy")
router.register("runs", RunViewSet, basename="run")
router.register("actions", ActionViewSet, basename="action")
router.register("messages", AgentMessageViewSet, basename="agentmessage")
router.register("incidents", IncidentViewSet, basename="incident")

urlpatterns = [
    path("stats/", stats, name="stats"),
    path("", include(router.urls)),
]
