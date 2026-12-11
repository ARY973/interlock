"""
Who may change things.

Interlock's console is meant to be watched: the live view, the run chains and
the policy list are readable by anyone with the link, because a governance
system nobody can see is not much of one.

Writing is different. The policy table IS the product — anyone who can set a
blocking rule to `log`, or delete it, has silently turned the governance off —
and an agent's run history is an audit record. So every unsafe method needs
the operator key, supplied as `X-Interlock-Key`.

This is a shared secret, not user accounts. It is proportionate to what this
is: one operator, one runner, a public read-only audience. Per-user identity
is what the Supabase work would add.
"""

from django.conf import settings
from rest_framework.permissions import SAFE_METHODS, BasePermission


class ReadOnlyOrOperatorKey(BasePermission):
    message = (
        "This action changes governance state and needs the operator key. "
        "Send it as the X-Interlock-Key header."
    )

    def has_permission(self, request, view) -> bool:
        if request.method in SAFE_METHODS:
            return True

        configured = getattr(settings, "INTERLOCK_API_KEY", "") or ""

        if not configured:
            # Unset is a convenience for local work only. In a deployment an
            # absent key must close the door, not leave it open.
            return bool(settings.DEBUG)

        presented = request.headers.get("X-Interlock-Key", "")
        # Compared with compare_digest so the check does not leak the key's
        # length or prefix through timing.
        from hmac import compare_digest

        return bool(presented) and compare_digest(presented, configured)
