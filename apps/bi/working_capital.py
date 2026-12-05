"""Monthly cash and working-capital history (owner BI S2).

Month-end balances come from the first source that has them: entered > official > GL (closed month)
> captured (provisional). A missing balance is None, never 0. Days are trailing-3-month:
balance / (3-month cost of sales or net sales) x calendar days of those 3 months. Reads PostgreSQL
only (S1 tables, the GL, P-41, P-42 and the P-40 opening balance); nothing is read from or written
to SOFTECH. Month-end capture covers receivables, payables and cash for the month that just ended
only (P-41/P-42 have no as-of); inventory comes from entered, official or closed-GL figures."""
import calendar
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.utils import timezone

from apps.audit.models import AuditLog

from . import grid
from .models import OfficialFigure, WorkingCapitalFigure
from .official import FigureError, _staff_audit, money

FIELDS = ('cash', 'inventory', 'receivables', 'payables')
ZERO = Decimal('0.00')
ONE_DP = Decimal('0.1')

# GL statement lines (apps/finance/gl/statements.financial_position()['bs']) behind each field.
# financial_position already returns liabilities as positive amounts (credit balance x -1).
# payables = trade suppliers + notes payable; `creditors` (taxes, social insurance, other non-trade) is left out.
GL_LINES = {'cash': ('cash',), 'inventory': ('inventory',), 'receivables': ('receivables',),
            'payables': ('suppliers', 'notes_payable')}


def _last_day(year, month):
    return date(year, month, calendar.monthrange(year, month)[1])


def _prev(year, month):
    return (year - 1, 12) if month == 1 else (year, month - 1)


def _next(year, month):
    return (year + 1, 1) if month == 12 else (year, month + 1)


def _entry(amount, source, provisional=False):
    return {'amount': amount, 'source': source, 'provisional': provisional}


def month_end(year: int, month: int) -> dict:
    """{field: {'amount', 'source', 'provisional'} | None}, first source wins (ruling R7)."""
    out = dict.fromkeys(FIELDS)
    rows = {(r.field, r.source): r for r in WorkingCapitalFigure.objects.filter(year=year, month=month)}
    period = 'FY' if month == 12 else 'H1' if month == 6 else None
    official = {}
    if period:
        official = {f.line.code: f.amount for f in
                    OfficialFigure.objects.filter(year=year, period=period, line__code__in=FIELDS)
                    .select_related('line')}
    gl_bs = None
    from . import actuals
    if actuals._gl_closed(year, month):
        from apps.finance.gl import statements
        gl_bs = statements.financial_position(_last_day(year, month))
    for f in FIELDS:
        if (f, 'entered') in rows:
            out[f] = _entry(rows[(f, 'entered')].amount, 'entered')
        elif f in official:
            out[f] = _entry(official[f], 'official')
        elif gl_bs is not None and any(k in gl_bs for k in GL_LINES[f]):
            out[f] = _entry(sum((Decimal(gl_bs.get(k) or 0) for k in GL_LINES[f]), ZERO), 'gl')
        elif (f, 'captured') in rows:
            out[f] = _entry(rows[(f, 'captured')].amount, 'captured', True)
    return out


def _flow_series(grids, code):
    """{(year, month): Decimal|None} of one official-view income-statement line."""
    out = {}
    for y, g in grids.items():
        for ln in g['lines']:
            if ln['code'] == code:
                for m, v in enumerate(ln['values'], start=1):
                    out[(y, m)] = None if v is None else Decimal(str(v))
    return out


def _days(balance, flow, window):
    """balance / sum(flow over the 3 months) x their calendar days; None when anything is missing."""
    if balance is None:
        return None
    vals = [flow.get(k) for k in window]
    if any(v is None for v in vals):
        return None
    total = sum(vals, ZERO)
    if total <= 0:
        return None
    ndays = sum(calendar.monthrange(y, m)[1] for y, m in window)
    return (balance['amount'] / total * ndays).quantize(ONE_DP, rounding=ROUND_HALF_UP)


def year_rows(year: int, grids=None) -> dict:
    """`grids` = {year: grid.year_grid(y, view='official')} for year-1 and year, when the caller already has
    them (ratios.year_rows does): saves rebuilding both grids."""
    if grids is None:
        grids = {y: grid.year_grid(y, view='official') for y in (year - 1, year)}
    cogs = _flow_series(grids, 'cost_of_sales')
    sales = _flow_series(grids, 'net_sales')
    balances = {}
    for y, m in [(year - 1, 12)] + [(year, m) for m in range(1, 13)]:
        balances[(y, m)] = month_end(y, m)
    months = []
    for m in range(1, 13):
        cur = balances[(year, m)]
        window = [(year, m)]
        for _ in range(2):
            window.insert(0, _prev(*window[0]))
        stock = _days(cur['inventory'], cogs, window)
        recv = _days(cur['receivables'], sales, window)
        supp = _days(cur['payables'], cogs, window)
        cycle = stock + recv - supp if None not in (stock, recv, supp) else None
        months.append({'month': m, 'cash_open': balances[_prev(year, m)]['cash'], **cur,
                       'stock_days': stock, 'receivable_days': recv, 'supplier_days': supp,
                       'cash_cycle': cycle})
    return {'months': months}


# ── entered figures ──────────────────────────────────────────────────────────────────────────────

def _check(year, month, field):
    year, month = int(year), int(month)
    if field not in FIELDS:
        raise FigureError('بند غير معروف')
    if not 1 <= month <= 12:
        raise FigureError('الشهر يجب أن يكون من 1 إلى 12')
    if not 1990 <= year <= 2200:
        raise FigureError('السنة غير صالحة')
    return year, month


def _snap(row):
    return None if row is None else {'amount': str(row.amount), 'note': row.note}


def set_entered(year, month, field, amount, *, by, note=''):
    year, month = _check(year, month, field)
    value = money(amount)
    with transaction.atomic():
        old = WorkingCapitalFigure.objects.filter(year=year, month=month, field=field,
                                                  source='entered').first()
        before = _snap(old)
        row, _ = WorkingCapitalFigure.objects.update_or_create(
            year=year, month=month, field=field, source='entered',
            defaults={'amount': value, 'note': (note or '')[:255], 'basis': '',
                      'entered_by': _staff_audit(by)})
        AuditLog.log('bi_wc_changed', user=_staff_audit(by), obj=row, old_data=before,
                     new_data=_snap(row),
                     extra={'year': year, 'month': month, 'field': field}, note=f'{field} {year}-{month:02d}')
    return row


def clear_entered(year, month, field, *, by):
    year, month = _check(year, month, field)
    with transaction.atomic():
        old = WorkingCapitalFigure.objects.filter(year=year, month=month, field=field,
                                                  source='entered').first()
        if old is None:
            return False
        AuditLog.log('bi_wc_changed', user=_staff_audit(by), obj=old, old_data=_snap(old), new_data=None,
                     extra={'year': year, 'month': month, 'field': field, 'cleared': True},
                     note=f'{field} {year}-{month:02d}')
        old.delete()
    return True


# ── month-end capture ────────────────────────────────────────────────────────────────────────────

CAPTURE_FIELDS = ('receivables', 'payables', 'cash')


def _just_ended(today=None):
    return _prev(*(lambda d: (d.year, d.month))(today or timezone.localdate()))


def capture(year: int, month: int) -> dict:
    """Snapshot the month that just ended from P-41 (receivables), P-42 (payables) and the P-40 cash
    entry into 'captured' rows in one transaction; a field already captured for that month is kept, only gaps are filled. P-41/P-42
    have no as-of, so any other month raises ValueError (enter an older month by hand).
    Returns {saved: [newly written], skipped: {field: reason}}. PostgreSQL only; nothing to or from SOFTECH."""
    from apps.finance import receivables, supplier_terms
    from apps.finance.recon_models import CashOpeningBalance
    year, month = _check(year, month, 'cash')
    if (year, month) != _just_ended():
        raise ValueError(f'capture only covers the month that just ended, not {year}-{month:02d}')
    last = _last_day(year, month)
    found: dict[str, tuple[Decimal, str]] = {}
    skipped: dict[str, str] = {}

    found['receivables'] = (Decimal(receivables.summary(last)['totals']['net_receivable']), 'p41')
    found['payables'] = (Decimal(supplier_terms.open_total()), 'p42')
    ny, nm = _next(year, month)
    opening = (CashOpeningBalance.objects.filter(as_of=date(ny, nm, 1)).order_by('-entered_at').first())
    if opening is None:
        skipped['cash'] = f'no P-40 cash entry dated {date(ny, nm, 1)}'
    else:
        found['cash'] = (opening.amount, 'p40')

    with transaction.atomic():
        # a retry only fills the gaps: a field captured on an earlier day keeps its first snapshot
        have = set(WorkingCapitalFigure.objects.filter(year=year, month=month, source='captured')
                   .values_list('field', flat=True))
        fresh = {f: v for f, v in found.items() if f not in have}
        WorkingCapitalFigure.objects.bulk_create([
            WorkingCapitalFigure(year=year, month=month, field=f, amount=money(a), source='captured',
                                 basis=basis)
            for f, (a, basis) in fresh.items()])
        saved = [{'field': f, 'amount': str(money(a)), 'basis': basis} for f, (a, basis) in fresh.items()]
        kept = sorted(have & set(found))
        AuditLog.log('bi_wc_captured', user=None,
                     extra={'year': year, 'month': month, 'saved': saved, 'kept': kept, 'skipped': skipped},
                     note=f'{year}-{month:02d}: {len(saved)} saved, {len(kept)} kept, {len(skipped)} skipped')
    return {'saved': saved, 'skipped': skipped}


def capture_due(today: date) -> list[tuple[int, int]]:
    """[the month that just ended] while it lacks any captured field (so day 2 retries a partial
    day-1 capture), else []. Older missed months are entered by hand, never captured late."""
    y, m = _just_ended(today)
    have = set(WorkingCapitalFigure.objects.filter(year=y, month=m, source='captured')
               .values_list('field', flat=True))
    return [(y, m)] if not set(CAPTURE_FIELDS) <= have else []
