"""Owner BI — reconciliation of system actuals to the official statements, and the official monthly view.

Per yearly income-statement line: system (Σ ActualMonth, totals via actuals.with_totals), official (FY,
H1 kept as a reference only), difference = official − system, and the accountant's explanation note.
The difference is spread over the months in proportion to company net sales and shown NEXT TO the line,
never merged into it. Read-only apart from ReconNote. Money is Decimal, 0.01 ROUND_HALF_UP."""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum

from apps.audit.models import AuditLog
from apps.bi.actuals import cost_missing_months, with_totals
from apps.bi.allocation import ZERO, _allocate, q
from apps.bi.models import ActualMonth, BiLine, OfficialFigure, ReconNote

STALE_TOLERANCE = Decimal('1.00')
SALES = 'net_sales'


def _is_lines() -> list:
    return list(BiLine.objects.filter(kind='is').order_by('order'))


def _system(lines, sums: dict, has_rows: bool, cost_missing: bool = False) -> dict:
    """{code: Decimal|None}. None for every line when the period has no rows at all; otherwise component
    lines are their sum (0 when absent) and totals come from with_totals (blank when a month lacks
    SOFTECH cost of sales — no difference is computed against a cost-less profit)."""
    if not has_rows:
        return {ln.code: None for ln in lines}
    base = {ln.code: sums.get(ln.code, ZERO) for ln in lines if not ln.is_total}
    full = with_totals(base, cost_missing=cost_missing)
    # a component line always keeps its own summed figure; only is_total lines take the computed total
    return {ln.code: (full.get(ln.code) if ln.is_total else base[ln.code]) for ln in lines}


def _year_sums(year: int, branch=None) -> dict:
    qs = ActualMonth.objects.filter(year=year)
    if branch is not None:
        qs = qs.filter(branch=branch)
    return {r['line__code']: r['t'] for r in qs.values('line__code').annotate(t=Sum('amount'))}


def _year_system(year: int) -> dict:
    lines = _is_lines()
    has_rows = ActualMonth.objects.filter(year=year).exists()
    return _system(lines, _year_sums(year), has_rows, bool(cost_missing_months(year)))


def _year_differences(year: int, system: dict | None = None) -> dict:
    """{code: Decimal} for lines that have both an FY official figure and a system figure."""
    system = system if system is not None else _year_system(year)
    out = {}
    for f in OfficialFigure.objects.filter(year=year, period='FY', line__kind='is').select_related('line'):
        sys_v = system.get(f.line.code)
        if sys_v is not None:
            out[f.line.code] = Decimal(f.amount) - Decimal(sys_v)
    return out


def year_rows(year: int) -> list[dict]:
    lines = _is_lines()
    system = _year_system(year)
    figs = {(f.line_id, f.period): Decimal(f.amount)
            for f in OfficialFigure.objects.filter(year=year, line__kind='is')}
    notes = {n.line_id: n for n in ReconNote.objects.filter(year=year)}
    rows = []
    for ln in lines:
        sys_v = system.get(ln.code)
        off = figs.get((ln.id, 'FY'))
        diff = off - sys_v if (off is not None and sys_v is not None) else None
        note = notes.get(ln.id)
        stale = bool(note and diff is not None and note.difference_at_note is not None
                     and abs(diff - Decimal(note.difference_at_note)) > STALE_TOLERANCE)
        rows.append({'line': ln.code, 'label_ar': ln.label_ar, 'label_en': ln.label_en,
                     'is_total': ln.is_total, 'system': sys_v, 'official': off,
                     'official_h1': figs.get((ln.id, 'H1')), 'difference': diff,
                     'note': note.explanation if note else '', 'note_stale': stale})
    return rows


def _month_sales(year: int) -> dict:
    """{month: Σ net_sales of every row (company-level and branch rows alike)}."""
    out = defaultdict(lambda: ZERO)
    for r in (ActualMonth.objects.filter(year=year, line__code=SALES)
              .values('month').annotate(t=Sum('amount'))):
        out[r['month']] = Decimal(r['t'])
    return out


def _spread(year: int, month: int, diff: Decimal, month_sales: dict, year_sales: Decimal) -> Decimal:
    """The month's slice of a yearly difference; December carries the cent remainder so 12 months add up."""
    def slice_(m):
        if year_sales > 0:
            return q(diff * month_sales[m] / year_sales)
        return q(diff / 12)
    if month == 12:
        return q(diff) - sum((slice_(m) for m in range(1, 12)), ZERO)
    return slice_(month)


def official_month(year: int, month: int, *, branch=None) -> dict:
    """{line_code: system figure for the month (None if the year has no data), ...,
    'reconciliation': {line_code: the month's slice of the yearly difference}}. With `branch`, figures are
    that branch's and its reconciliation is its share of the month's branch-row sales."""
    lines = _is_lines()
    has_rows = ActualMonth.objects.filter(year=year).exists()
    mq = ActualMonth.objects.filter(year=year, month=month)
    if branch is not None:
        mq = mq.filter(branch=branch)
    sums = {r['line__code']: r['t'] for r in mq.values('line__code').annotate(t=Sum('amount'))}
    out: dict = _system(lines, sums, has_rows, month in cost_missing_months(year))

    year_system = _year_system(year)
    diffs = _year_differences(year, year_system)
    month_sales = _month_sales(year)
    year_sales = Decimal(year_system.get(SALES) or 0)

    share = Decimal(1)
    if branch is not None:
        branch_rows = ActualMonth.objects.filter(year=year, month=month, line__code=SALES,
                                                 branch__isnull=False)
        total = branch_rows.aggregate(t=Sum('amount'))['t'] or ZERO
        mine = branch_rows.filter(branch=branch).aggregate(t=Sum('amount'))['t'] or ZERO
        share = (Decimal(mine) / Decimal(total)) if total else ZERO

    out['reconciliation'] = {
        code: q(_spread(year, month, diff, month_sales, year_sales) * share)
        for code, diff in diffs.items()}
    out['from_official'] = False
    if not has_rows and branch is None:
        spread = official_spread(year)
        if spread and month in spread['months']:
            for code, by_month in spread['values'].items():
                if month in by_month:
                    out[code] = by_month[month]
            out['from_official'] = True
    return out


def official_spread(year: int) -> dict | None:
    """Ruling (spec 11a / plan edge case 1): a year with NO ActualMonth row in any month (SOFTECH no longer
    holds it) shows the official statements in the Official view. Each income-statement line's FY figure is
    spread in twelfths over months 1–12 — or, with no FY, its H1 figure in sixths over months 1–6 — with exact
    cents (allocation._allocate: the remainder cent goes to one month, the parts always add up to the figure).
    Total lines are official figures here too (typed / uploaded, never computed). Company level only.
    Returns {'months': [months that carry an official figure], 'values': {code: {month: Decimal}}}, or None
    when the year has any ActualMonth row (then the system figures and the reconciliation apply)."""
    if ActualMonth.objects.filter(year=year).exists():
        return None
    per_line: dict[str, dict] = {}
    for f in OfficialFigure.objects.filter(year=year, line__kind='is').select_related('line'):
        per_line.setdefault(f.line.code, {})[f.period] = Decimal(f.amount)
    values, months = {}, set()
    for code, periods in per_line.items():
        if 'FY' in periods:
            amount, span = periods['FY'], range(1, 13)
        else:
            amount, span = periods['H1'], range(1, 7)
        values[code] = _allocate(q(amount), {m: Decimal(1) for m in span})
        months |= set(span)
    return {'months': sorted(months), 'values': values}


def official_year_reconciliation(year: int, *, branch=None) -> dict[int, dict]:
    """{month: {line_code: slice}} for all 12 months — the same figures as official_month(...)
    ['reconciliation'] month by month, computed with a fixed number of queries (the API grid)."""
    year_system = _year_system(year)
    diffs = _year_differences(year, year_system)
    if not diffs:
        return {m: {} for m in range(1, 13)}
    month_sales = _month_sales(year)
    year_sales = Decimal(year_system.get(SALES) or 0)
    shares = {m: Decimal(1) for m in range(1, 13)}
    if branch is not None:
        total, mine = defaultdict(lambda: ZERO), defaultdict(lambda: ZERO)
        for r in (ActualMonth.objects.filter(year=year, line__code=SALES, branch__isnull=False)
                  .values('month', 'branch_id').annotate(t=Sum('amount'))):
            total[r['month']] += Decimal(r['t'])
            if r['branch_id'] == getattr(branch, 'pk', branch):
                mine[r['month']] += Decimal(r['t'])
        shares = {m: (mine[m] / total[m]) if total[m] else ZERO for m in range(1, 13)}
    return {m: {code: q(_spread(year, m, diff, month_sales, year_sales) * shares[m])
                for code, diff in diffs.items()} for m in range(1, 13)}


def set_note(year: int, line_code: str, text: str, *, by) -> ReconNote:
    line = BiLine.objects.filter(code=line_code, kind='is').first()
    if line is None:
        raise ValueError(f'unknown income-statement line: {line_code}')
    diff = next((r['difference'] for r in year_rows(year) if r['line'] == line_code), None)
    diff = q(diff) if diff is not None else None
    if by is None or not hasattr(by, 'full_name'):
        raise ValueError('set_note needs a staff profile (who) - never an anonymous note')
    with transaction.atomic():
        existing = ReconNote.objects.filter(year=year, line=line).first()
        before = ({'explanation': existing.explanation, 'difference': None}
                  if existing else None)
        if before:
            before['difference'] = None if existing.difference_at_note is None else str(existing.difference_at_note)
        note, _ = ReconNote.objects.update_or_create(
            year=year, line=line,
            defaults={'explanation': text, 'difference_at_note': diff, 'entered_by': by})
        AuditLog.log('bi_recon_note', user=by, obj=note,
                     old_data=before, new_data={'explanation': text, 'difference': None if diff is None else str(diff)},
                     extra={'year': year, 'line': line_code}, note=f'{line_code} {year}')
    return note
