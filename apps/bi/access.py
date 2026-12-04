"""
apps/bi/access.py — who may open owner Business Intelligence (server-side, two locks).

  1. Role lock: RBAC module `bi` (seeded: admin + accountant only) — `matrix_permission('bi')`.
  2. Named grant: an active BiAccess row for the caller's StaffProfile — `BiAccessPermission`.
Both must hold; a grant without the role, or the role without a grant, is a 403.
Managing grants: an active grant holder whose role is `admin`.
Data is company-level (R7 / B-1): no branch scoping anywhere in this module.
"""
from django.utils import timezone
from rest_framework.permissions import BasePermission

from core.permissions import matrix_allows

MODULE = 'bi'
MANAGER_ROLE = 'admin'


def _profile(user_or_request):
    user = getattr(user_or_request, 'user', user_or_request)
    return getattr(user, 'staff_profile', None)


def active_grant(profile):
    if not profile:
        return None
    from .models import BiAccess
    return BiAccess.objects.filter(staff=profile, revoked_at__isnull=True).first()


def has_access(profile) -> bool:
    """Both locks: the matrix grants `bi` view AND an active named grant exists."""
    return bool(profile and profile.is_active and matrix_allows(profile, MODULE, 'view')
                and active_grant(profile))


def can_manage_grants(profile) -> bool:
    return bool(has_access(profile) and profile.role == MANAGER_ROLE)


def can_open(user) -> bool:
    """For the sidebar flag on /api/auth/me/."""
    return has_access(_profile(user))


class BiAccessPermission(BasePermission):
    """The named-grant lock. Pair with matrix_permission('bi') (the role lock)."""
    message = 'ليس لديك صلاحية ذكاء الأعمال'

    def has_permission(self, request, view):
        profile = _profile(request)
        return bool(profile and profile.is_active and active_grant(profile))


def grant(staff, by, note=''):
    """Create an active grant (audited). Raises IntegrityError when one is already active."""
    from django.db import transaction

    from apps.audit.models import AuditLog

    from .models import BiAccess
    with transaction.atomic():
        g = BiAccess.objects.create(staff=staff, granted_by=by, note=str(note or '')[:255])
        AuditLog.log('bi_access_granted', user=by, obj=g, note=g.note,
                     extra={'staff_id': staff.pk, 'staff': staff.full_name})
    return g


def revoke(staff, by) -> None:
    """Revoke the staff member's active grant (audited). No active grant: nothing happens."""
    from apps.audit.models import AuditLog

    from .models import BiAccess
    g = BiAccess.objects.filter(staff=staff, revoked_at__isnull=True).first()
    if g is None:
        return
    g.revoked_at, g.revoked_by = timezone.now(), by
    g.save(update_fields=['revoked_at', 'revoked_by'])
    AuditLog.log('bi_access_revoked', user=by, obj=g, extra={'staff_id': staff.pk, 'staff': staff.full_name})
