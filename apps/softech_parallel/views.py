"""Admin API for the per-branch writer gates and the parity cases (shown on /sync, module 'sync')."""
from django.core.exceptions import PermissionDenied, ValidationError
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.pagination import CursorPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.branches.models import Branch
from config.writers import WRITER_FLAGS
from core.permissions import matrix_permission

from . import gates
from .models import ParityCase, WriterBranchGate
from .serializers import GateSerializer, ParityCaseSerializer, SwitchSerializer

SYNC_VIEW = matrix_permission('sync')                       # GET view
SYNC_SWITCH = matrix_permission('sync', post=('edit',))     # POST: switch-off = sync/edit; switch-on re-checked as admin below


class _GateCursor(CursorPagination):
    page_size = 100
    ordering = ('flag', 'branch_id', 'id')


class _ParityCursor(CursorPagination):
    page_size = 100
    ordering = ('-last_checked_at', '-id')


def _who(request):
    return getattr(request.user, 'staff_profile', None)


@api_view(['GET'])
@permission_classes([IsAuthenticated, SYNC_VIEW])
def gate_list(request):
    qs = (WriterBranchGate.objects
          .filter(flag__in=list(WRITER_FLAGS), branch__in=Branch.objects.live())
          .select_related('branch', 'changed_by__user'))
    pager = _GateCursor()
    page = pager.paginate_queryset(qs, request)
    data = GateSerializer(page, many=True, context={}).data
    return pager.get_paginated_response(data)


@api_view(['POST'])
@permission_classes([IsAuthenticated, SYNC_SWITCH])
def gate_switch(request):
    s = SwitchSerializer(data=request.data)
    if not s.is_valid():
        return Response({'code': 'invalid', 'detail': 'بيانات غير صالحة.', 'errors': s.errors},
                        status=status.HTTP_400_BAD_REQUEST)
    d = s.validated_data
    profile = _who(request)
    try:
        if d['on']:
            gate = gates.switch_on(d['flag'], d['branch_code'], by=profile, reason=d['reason'],
                                   owner_signed_off=d['owner_signed_off'])
        else:
            gate = gates.switch_off(d['flag'], d['branch_code'], reason=d['reason'], by=profile)
    except PermissionDenied as e:
        return Response({'detail': str(e) or 'ليس لديك صلاحية لهذا الإجراء'}, status=status.HTTP_403_FORBIDDEN)
    except ValidationError as e:
        return Response({'code': 'invalid', 'detail': ' '.join(e.messages)}, status=status.HTTP_400_BAD_REQUEST)
    except KeyError:
        return Response({'code': 'invalid', 'detail': 'مفتاح الكتابة غير معروف.'}, status=status.HTTP_400_BAD_REQUEST)
    gate = WriterBranchGate.objects.select_related('branch', 'changed_by__user').get(pk=gate.pk)
    return Response(GateSerializer(gate, context={}).data)


@api_view(['GET'])
@permission_classes([IsAuthenticated, SYNC_VIEW])
def parity_case_list(request):
    qs = ParityCase.objects.select_related('branch')
    p = request.query_params
    if p.get('status'):
        qs = qs.filter(status=p['status'])
    if p.get('workflow'):
        qs = qs.filter(workflow=p['workflow'])
    if p.get('branch'):
        qs = qs.filter(branch__softech_branch_id=p['branch'])
    pager = _ParityCursor()
    page = pager.paginate_queryset(qs, request)
    return pager.get_paginated_response(ParityCaseSerializer(page, many=True).data)
