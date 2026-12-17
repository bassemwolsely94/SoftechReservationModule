"""Wave 1 grid columns — /api/personal/grid-layouts/<grid>/: per-user column order on data grids.

Own data only (the `personal` prefix is EXEMPT in core/middleware/module_access.py and listed in
apps/tests/security/baselines/open_to_all_staff.txt): every staff member may keep a column order for
any grid key, because a layout holds column keys, not data or rights — the grid's own endpoints still
apply their module grants and branch scope. You read, change and reset only your own row; there is
no way to name another person's layout.
"""
import re

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import GridLayout

GRID_RE = re.compile(r'[a-z0-9_.-]{1,60}')   # fullmatch: no trailing newline slips through
MAX_COLUMNS = 80
MAX_KEY_LEN = 40


def clean_order(value):
    """The column keys in order, duplicates dropped (first one kept); ValueError on a bad body."""
    if not isinstance(value, list):
        raise ValueError('الترتيب يجب أن يكون قائمة بمفاتيح الأعمدة.')
    if len(value) > MAX_COLUMNS:
        raise ValueError(f'الحد الأقصى {MAX_COLUMNS} عموداً.')
    out, seen = [], set()
    for key in value:
        if not isinstance(key, str) or not key or len(key) > MAX_KEY_LEN:
            raise ValueError(f'مفتاح عمود غير صالح (نص من 1 إلى {MAX_KEY_LEN} حرفاً).')
        if key not in seen:
            seen.add(key)
            out.append(key)
    return out


@api_view(['GET', 'PUT', 'DELETE'])
@permission_classes([IsAuthenticated])
def grid_layout(request, grid):
    profile = getattr(request.user, 'staff_profile', None)
    if not profile:
        return Response({'detail': 'لا يوجد ملف موظف'}, status=403)
    if not GRID_RE.fullmatch(grid or ''):
        return Response({'detail': 'مفتاح جدول غير صالح.'}, status=400)

    if request.method == 'GET':
        row = GridLayout.objects.filter(staff=profile, grid=grid).only('order').first()
        return Response({'grid': grid, 'order': row.order if row else []})

    if request.method == 'DELETE':
        GridLayout.objects.filter(staff=profile, grid=grid).delete()
        return Response(status=204)

    try:
        order = clean_order(request.data.get('order') if hasattr(request.data, 'get') else None)
    except ValueError as e:
        return Response({'detail': str(e)}, status=400)
    GridLayout.objects.update_or_create(staff=profile, grid=grid, defaults={'order': order})
    return Response({'grid': grid, 'order': order})
