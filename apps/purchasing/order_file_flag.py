"""
apps/purchasing/order_file_flag.py

«في ملفات الشراء» (docs/superpowers/specs/2026-12-04-order-file-flag-design.md): is an item already requested
(positive gap) on a purchasing order file — the demand pivot or the advanced/Croston supplier sheet — downloaded
in the last N days? Both downloads are kept as PivotSheetSnapshot rows (`sheet` = 'pivot' | 'croston').

    flags = OrderFlags(codes)            # once per export: ONE snapshot query, whatever the number of codes
    flags.headers                        # the two header texts
    flags.cells(code)                    # [text, date | None] per row
    flags.note                           # the line for the export's notes sheet

Read-only; never changes a gap or touches SOFTECH. N = SystemSetting `order_file_flag_days` (default 7, min 1);
the window is counted by local (Cairo) date, like the P-31 receipt check.
"""
import datetime as dt
from typing import Iterable

from django.utils import timezone

DEFAULT_DAYS = 7
SETTING_KEY = 'order_file_flag_days'
SHEET_AR = {'pivot': 'بيفوت', 'croston': 'كروستون'}
NOT_FOUND = 'غير موجود — يحتاج طلب منفصل'
DATE_HEADER = 'تاريخ آخر ملف'


def flag_days():
    try:
        from apps.config.models import SystemSetting
        return max(1, int(SystemSetting.get(SETTING_KEY, DEFAULT_DAYS)))
    except Exception:
        return DEFAULT_DAYS


def lookup(codes: Iterable, *, days=None) -> dict:
    """{code: {'sheet', 'date', 'qty'}} for the codes on a file sent in the window (newest file wins)."""
    from .models import PivotSheetSnapshot
    wanted = {str(c).strip() for c in codes if str(c).strip()}
    days = flag_days() if days is None else max(1, int(days))
    if not wanted:
        return {}
    since = timezone.localdate() - dt.timedelta(days=days)
    found = {}
    for s in (PivotSheetSnapshot.objects.filter(exported_at__date__gte=since)
              .only('sheet', 'exported_at', 'lines').order_by('-exported_at', '-pk')):
        when = timezone.localtime(s.exported_at).date()
        for l in (s.lines or []):
            code = l.get('item_code')
            if code in wanted and code not in found:
                found[code] = {'sheet': s.sheet, 'date': when, 'qty': float(l.get('total_gap') or 0)}
        if len(found) == len(wanted):
            break
    return found


def headers(days=None) -> list:
    days = flag_days() if days is None else days
    return [f'في ملفات الشراء (آخر {days} يوم)', DATE_HEADER]


def _qty(q):
    return str(int(q)) if float(q).is_integer() else f'{q:.1f}'


def cells(entry) -> list:
    """[text, date|None] for one lookup() entry (None = not on any file)."""
    if not entry:
        return [NOT_FOUND, None]
    d = entry['date']
    return [f"مطلوب — {SHEET_AR.get(entry['sheet'], entry['sheet'])} {d:%d/%m} ({_qty(entry['qty'])})", d]


def NOTE(days) -> str:
    return (f'في ملفات الشراء: هل الصنف مطلوب (فرق موجب) في ملف بيفوت أو كروستون نُزِّل خلال آخر {days} يوم — '
            'لمنع تكرار الطلب. «غير موجود» = يحتاج طلب منفصل.')


class OrderFlags:
    """Built once per export: one setting read + one snapshot query for all `codes`."""

    def __init__(self, codes: Iterable):
        self.days = flag_days()
        self._found = lookup(codes, days=self.days)
        self.headers = headers(self.days)
        self.note = NOTE(self.days)

    def cells(self, code) -> list:
        return cells(self._found.get(str(code).strip()))
