"""GET/PUT /api/transfers/routes/ — the per-branch-pair route table (direct / via HQ)."""
from django.db import transaction
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.models import AuditLog
from apps.branches.models import Branch
from apps.users import roles

from .models import TransferRoute
from .views import TRANSFERS

MODES = {m for m, _ in TransferRoute.MODE_CHOICES}


def _operational():
    """The pair universe: retail branches (Branch.objects.retail() = live() minus HQ — a route
    between HQ and a branch has no direct/via-HQ choice; closed/CC/pending are excluded too)."""
    return list(Branch.objects.retail().ordered())


class TransferRouteView(APIView):
    permission_classes = [IsAuthenticated, TRANSFERS]

    def get(self, request):
        branches = _operational()
        stored = {(r.from_branch_id, r.to_branch_id): r.mode for r in TransferRoute.objects.all()}
        pairs = []
        for a in branches:
            for b in branches:
                if a.pk == b.pk:
                    continue
                mode = stored.get((a.pk, b.pk))
                pairs.append({
                    'from': a.softech_branch_id, 'to': b.softech_branch_id,
                    'from_name': a.display_name, 'to_name': b.display_name,
                    'mode': mode or TransferRoute.MODE_VIA_HQ, 'is_set': mode is not None,
                })
        profile = getattr(request.user, 'staff_profile', None)
        can_edit = bool(profile is not None and profile.role in roles.TRANSFER_ROUTE_EDITOR_ROLES)
        return Response({'pairs': pairs, 'can_edit': can_edit})

    def put(self, request):
        profile = getattr(request.user, 'staff_profile', None)
        if profile is None or profile.role not in roles.TRANSFER_ROUTE_EDITOR_ROLES:
            return Response({'detail': 'تعديل مسارات التحويل متاح للإدارة والمشتريات فقط'}, status=403)
        body = request.data.get('pairs') if isinstance(request.data, dict) else None
        if not isinstance(body, list) or not body:
            return Response({'detail': 'قائمة المسارات مطلوبة'}, status=400)
        by_code = {b.softech_branch_id: b for b in _operational()}
        wanted = {}   # (from_pk, to_pk) -> (from, to, mode); a repeated pair keeps the last mode
        for p in body:
            f, t, mode = (str(p.get('from', '')), str(p.get('to', '')), p.get('mode')) if isinstance(p, dict) else ('', '', None)
            label = f'{f} → {t}'
            if f not in by_code or t not in by_code:
                return Response({'detail': f'المسار {label}: فرع غير صالح أو غير مُفعّل'}, status=400)
            if f == t:
                return Response({'detail': f'المسار {label}: الفرعان متطابقان'}, status=400)
            if mode not in MODES:
                return Response({'detail': f'المسار {label}: نوع المسار غير صالح'}, status=400)
            wanted[(by_code[f].pk, by_code[t].pk)] = (by_code[f], by_code[t], mode)
        changed = 0
        with transaction.atomic():
            current = {(r.from_branch_id, r.to_branch_id): r for r in TransferRoute.objects.select_for_update()}
            for key, (a, b, mode) in wanted.items():
                row = current.get(key)
                before = row.mode if row else TransferRoute.MODE_VIA_HQ
                if row is not None and row.mode == mode:
                    continue
                if row is None:
                    row = TransferRoute(from_branch=a, to_branch=b)
                row.mode, row.updated_by = mode, profile
                row.save()
                changed += 1
                AuditLog.log('transfer_route_changed', user=profile, obj=row, request=request,
                             changes={'mode': [before, mode]},
                             extra={'from': a.softech_branch_id, 'to': b.softech_branch_id},
                             note=f'{a.softech_branch_id} → {b.softech_branch_id}')
        return Response({'changed': changed})
