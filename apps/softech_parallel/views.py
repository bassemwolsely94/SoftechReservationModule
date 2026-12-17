"""Admin API for the per-branch writer gates and the parity cases (shown on /sync, module 'sync')."""
from django.core.exceptions import PermissionDenied, ValidationError
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.pagination import CursorPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.branches.models import Branch
from config.writers import WRITER_FLAGS
from core import branch_scope
from core.permissions import matrix_permission

from . import gates
from .models import ParityCase, WriterBranchGate
from .serializers import GateSerializer, ParityCaseSerializer, SwitchSerializer

# Branch-scoped lists (module 'sync'): gates and parity cases go through core/branch_scope (CLAUDE.md
# security DoD item 2). A user sees only their own branches' rows; admins and other all-branch users
# see every branch. The branch filters below narrow within that scope, they are not authorization.
SYNC_VIEW = matrix_permission('sync')                       # GET view
SYNC_SWITCH = matrix_permission('sync', post=('edit',))     # POST: switch-off = sync/edit; switch-on re-checked as admin below


class _ParityCursor(CursorPagination):
    page_size = 100
    ordering = ('-last_checked_at', '-id')


def _who(request):
    return getattr(request.user, 'staff_profile', None)


GATE_PAGE = 100


@api_view(['GET'])
@permission_classes([IsAuthenticated, SYNC_VIEW])
def gate_list(request):
    """Every (registered flag x live branch): the real gate row, or a closed synthetic one (id null).
    Two queries (gates, branches), ordered by (flag, branch code); the cursor is the last row's key."""
    live = branch_scope.scope(Branch.objects.live(), request.user, field='id')
    branches = sorted(live, key=lambda b: (b.softech_branch_id or '', b.id))
    real = {(g.flag, g.branch_id): g for g in
            WriterBranchGate.objects.filter(flag__in=list(WRITER_FLAGS), branch__in=[b.id for b in branches])
            .select_related('changed_by__user')}
    keys = [(f, b) for f in sorted(WRITER_FLAGS) for b in branches]
    cursor = request.query_params.get('cursor') or ''
    if cursor:
        cf, _, cb = cursor.partition('|')
        keys = [k for k in keys if (k[0], k[1].softech_branch_id or '') > (cf, cb)]
    page, rest = keys[:GATE_PAGE], keys[GATE_PAGE:]
    rows = []
    for f, b in page:
        g = real.get((f, b.id)) or WriterBranchGate(flag=f, branch=b, is_on=False)
        g.branch = b
        rows.append(g)
    nxt = None
    if rest:
        last = page[-1]
        nxt = request.build_absolute_uri(f"{request.path}?cursor={last[0]}|{last[1].softech_branch_id}")
    return Response({'next': nxt, 'previous': None,
                     'results': GateSerializer(rows, many=True, context={}).data})


@api_view(['POST'])
@permission_classes([IsAuthenticated, SYNC_SWITCH])
def gate_switch(request):
    s = SwitchSerializer(data=request.data)
    if not s.is_valid():
        return Response({'code': 'invalid', 'detail': 'بيانات غير صالحة.', 'errors': s.errors},
                        status=status.HTTP_400_BAD_REQUEST)
    d = s.validated_data
    profile = _who(request)
    if not d['on'] and not (d['reason'] or '').strip():
        return Response({'code': 'invalid', 'detail': 'سبب الإيقاف مطلوب.'}, status=status.HTTP_400_BAD_REQUEST)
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
    qs = branch_scope.scope(ParityCase.objects.select_related('branch'), request.user)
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
