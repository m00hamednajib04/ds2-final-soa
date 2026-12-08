"""Role-based access control for DRF views."""

from rest_framework.permissions import BasePermission

from accounts.models import Role


class HasRole(BasePermission):
    """Allow authenticated users whose role is in ``allowed_roles``."""

    allowed_roles: tuple[str, ...] = ()
    message = "Your role is not allowed to perform this action."

    def has_permission(self, request, view) -> bool:
        user = request.user
        return bool(user and user.is_authenticated and user.role in self.allowed_roles)


def roles(*allowed: str) -> type[HasRole]:
    """Build a permission class for the given roles, e.g. ``roles(Role.STUDENT)``."""
    name = "Allow" + "Or".join(r.title().replace("_", "") for r in allowed)
    return type(name, (HasRole,), {"allowed_roles": tuple(allowed)})


IsStudent = roles(Role.STUDENT)
IsEmployer = roles(Role.EMPLOYER)
IsReviewer = roles(Role.REVIEWER)
IsAgentService = roles(Role.AGENT_SERVICE)
IsReviewerOrAgent = roles(Role.REVIEWER, Role.AGENT_SERVICE)
