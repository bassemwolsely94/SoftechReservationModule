"""
Owner BI API (/api/bi/). Every view: [IsAuthenticated, matrix_permission('bi'), BiAccessPermission]
(role lock + named-grant lock). Company-level data — no branch scoping (R7 / B-1).

  GET       access/               {can_open, can_manage_grants}
  GET|POST  grants/               named grant holders (admin grant-holders only)
  POST      grants/<id>/revoke/
"""
from django.db import IntegrityError
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from core.permissions import matrix_permission

from . import access
from .access import BiAccessPermission
from .models import BiAccess

BI = [IsAuthenticated, matrix_permission('bi'), BiAccessPermission]


def _deny():
    return Response({'detail': 'ليس لديك صلاحية — Not allowed'}, status=status.HTTP_403_FORBIDDEN)


def _bad(msg):
    return Response({'detail': msg}, status=status.HTTP_400_BAD_REQUEST)


def _grant_json(g):
    return {'id': g.id, 'staff_id': g.staff_id, 'staff_name': g.staff.full_name, 'role': g.staff.role,
            'note': g.note, 'granted_by': g.granted_by.full_name if g.granted_by_id else '',
            'granted_at': g.granted_at, 'revoked_by': g.revoked_by.full_name if g.revoked_by_id else '',
            'revoked_at': g.revoked_at}


@api_view(['GET'])
@permission_classes(BI)
def access_info(request):
    profile = request.user.staff_profile
    return Response({'can_open': True, 'can_manage_grants': access.can_manage_grants(profile)})


@api_view(['GET', 'POST'])
@permission_classes(BI)
def grants(request):
    profile = request.user.staff_profile
    if not access.can_manage_grants(profile):
        return _deny()
    if request.method == 'GET':
        qs = BiAccess.objects.select_related('staff__user', 'granted_by__user', 'revoked_by__user')[:200]
        return Response({'rows': [_grant_json(g) for g in qs]})
    from apps.users.models import StaffProfile
    try:
        staff_id = int(request.data.get('staff_id'))
    except (TypeError, ValueError):
        return _bad('معرّف الموظف غير صالح — invalid staff_id')
    staff = StaffProfile.objects.filter(pk=staff_id, is_active=True).select_related('user').first()
    if staff is None:
        return _bad('موظف غير موجود — unknown staff')
    if BiAccess.objects.filter(staff=staff, revoked_at__isnull=True).exists():
        return _bad('لديه الصلاحية بالفعل — already granted')
    try:
        g = access.grant(staff, profile, request.data.get('note') or '')
    except IntegrityError:                     # a concurrent grant won the unique constraint
        return _bad('لديه الصلاحية بالفعل — تم منحها للتو')
    return Response(_grant_json(g), status=status.HTTP_201_CREATED)


@api_view(['POST'])
@permission_classes(BI)
def grant_revoke(request, pk):
    profile = request.user.staff_profile
    if not access.can_manage_grants(profile):
        return _deny()
    g = BiAccess.objects.filter(pk=pk, revoked_at__isnull=True).select_related('staff__user').first()
    if g is None:
        return Response({'detail': 'غير موجود — Not found'}, status=status.HTTP_404_NOT_FOUND)
    access.revoke(g.staff, profile)
    g.refresh_from_db()
    return Response(_grant_json(g))
