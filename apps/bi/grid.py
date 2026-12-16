"""Owner BI — the read model behind GET /api/bi/actuals/ and its Excel export.

A year's 12-month grid from the stored ActualMonth rows: component lines are summed per month, the
is_total lines (read from BiLine, never a hard-coded list) come from actuals.with_totals, drivers are
shown as stored. Official view adds the reconciliation slices from recon (shown next to the lines,
never merged into them). A fixed number of queries whatever the row count. Money is Decimal; the API
sends it as strings.

Company-level by design (R7 / B-1): `branch` is a filter inside the BI grant, not a branch scope."""
from __future__ import annotations

import io
from collections import defaultdict
from decimal import Decimal

from django.db.models import Sum

from apps.bi import recon
from apps.bi.actuals import cost_missing_months, with_totals
from apps.bi.allocation import ZERO
from apps.bi.models import ActualMonth, BiLine

MONTHS = list(range(1, 13))
VIEWS = ('system', 'official')


def _s(v):
    return None if v is None else str(Decimal(v).quantize(Decimal('0.01')))


def _month_values(lines, sums: dict, has_rows: bool, branch, cost_missing: bool = False) -> dict:
    """{code: Decimal|None} for one month — the same rule as recon._system: no rows that month → None;
    a month without SOFTECH cost of sales has blank totals (actuals.with_totals)."""
    if not has_rows:
        return {ln.code: None for ln in lines}
    base = {ln.code: sums.get(ln.code, ZERO) for ln in lines if ln.kind == 'is' and not ln.is_total}
    full = with_totals(base, cost_missing=cost_missing)
    out = {}
    for ln in lines:
        if ln.kind == 'driver':     # drivers are company-level only
            out[ln.code] = None if branch is not None else sums.get(ln.code)
        else:
            out[ln.code] = full.get(ln.code) if ln.is_total else base[ln.code]
    return out


def year_grid(year: int, *, view: str = 'system', branch=None) -> dict:
    """{year, view, branch, months, lines: [{code, kind, label, label_en, is_total, values[12], total}],
    provisional_months, official_months (months shown from the official statements — a no-source year in the
    official view), cost_missing_months (SOFTECH months with no SOFTECH cost of sales yet: their totals are
    blank, and so is the year total of a total line), reconciliation (official view only):
    [{code, label, values[12], total}]}."""
    lines = list(BiLine.objects.filter(kind__in=('is', 'driver')).order_by('order'))
    year_rows = ActualMonth.objects.filter(year=year)
    months_with_rows = set(year_rows.values_list('month', flat=True).distinct())
    provisional = sorted(set(year_rows.filter(provisional=True).values_list('month', flat=True).distinct()))
    qs = year_rows if branch is None else year_rows.filter(branch=branch)
    sums: dict[int, dict] = defaultdict(dict)
    for r in qs.values('month', 'line__code').annotate(t=Sum('amount')):
        sums[r['month']][r['line__code']] = Decimal(r['t'])
    missing = cost_missing_months(year)
    per_month = {m: _month_values(lines, sums[m], m in months_with_rows, branch, m in missing) for m in MONTHS}
    official_months: list[int] = []
    if view == 'official' and branch is None and not months_with_rows:
        # a year with no source data at all: the official statements spread over the months (recon.official_spread)
        spread = recon.official_spread(year)
        if spread:
            official_months = spread['months']
            for m in MONTHS:
                for ln in lines:
                    if ln.kind == 'is':
                        per_month[m][ln.code] = spread['values'].get(ln.code, {}).get(m)
    out_lines = []
    for ln in lines:
        values = [per_month[m][ln.code] for m in MONTHS]
        present = [v for v in values if v is not None]
        total = sum(present, ZERO) if (present and ln.kind == 'is') else None
        if ln.is_total and missing and not official_months:
            total = None   # a year total over months with no cost would overstate the profit
        out_lines.append({'code': ln.code, 'kind': ln.kind, 'label': ln.label_ar, 'label_en': ln.label_en,
                          'is_total': ln.is_total, 'values': [_s(v) for v in values], 'total': _s(total)})
    out = {'year': year, 'view': view, 'branch': getattr(branch, 'pk', None), 'months': MONTHS,
           'lines': out_lines, 'provisional_months': provisional, 'official_months': official_months,
           'cost_missing_months': [] if official_months else sorted(missing)}
    if view == 'official':
        slices = recon.official_year_reconciliation(year, branch=branch)
        labels = {ln.code: ln.label_ar for ln in lines}
        order = [ln.code for ln in lines if any(ln.code in slices[m] for m in MONTHS)]
        out['reconciliation'] = [
            {'code': code, 'label': labels[code],
             'values': [_s(slices[m].get(code)) for m in MONTHS],
             'total': _s(sum((slices[m].get(code, ZERO) for m in MONTHS), ZERO))}
            for code in order]
    return out


def branch_year_totals(year: int, branch=None) -> list[dict]:
    """One row per branch with BI rows in the year (+ the company level, branch NULL): yearly totals of the
    income-statement lines, totals via with_totals. For the export's «الفروع» sheet."""
    from apps.branches.models import Branch
    lines = list(BiLine.objects.filter(kind='is').order_by('order'))
    sums: dict[int | None, dict] = defaultdict(dict)
    qs = ActualMonth.objects.filter(year=year, line__kind='is')
    if branch is not None:     # the export's branch filter: that branch's row only
        qs = qs.filter(branch=branch)
    for r in qs.values('branch_id', 'line__code').annotate(t=Sum('amount')):
        sums[r['branch_id']][r['line__code']] = Decimal(r['t'])
    names = {b.pk: b for b in Branch.objects.filter(pk__in=[k for k in sums if k is not None])}
    missing = bool(cost_missing_months(year))   # a year with a month lacking SOFTECH cost: totals blank
    rows = []
    for bid in sorted(sums, key=lambda k: (k is None, names[k].softech_branch_id if k in names else '')):
        base = {ln.code: sums[bid].get(ln.code, ZERO) for ln in lines if not ln.is_total}
        full = with_totals(base, cost_missing=missing)
        b = names.get(bid)
        rows.append({'branch_code': b.softech_branch_id if b else '',
                     'branch_name': (b.name_ar or b.name) if b else 'على مستوى الشركة (بدون فرع)',
                     'values': {ln.code: (full.get(ln.code) if ln.is_total else base[ln.code]) for ln in lines}})
    return rows


def export_xlsx(year: int, view: str, branch=None) -> bytes:
    import openpyxl
    from openpyxl.styles import Font

    from core.export_safety import neutralise_formulas

    grid = year_grid(year, view=view, branch=branch)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = f'الفعلي {year}'
    ws.sheet_view.rightToLeft = True
    month_names = ['يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو', 'يوليو', 'أغسطس', 'سبتمبر',
                   'أكتوبر', 'نوفمبر', 'ديسمبر']
    ws.append(['البند'] + month_names + ['الإجمالي'])
    if branch is not None:
        ws.append([f'الفرع: {branch.softech_branch_id} {branch.name_ar or branch.name}'])
    prov = set(grid['provisional_months'])
    if prov:
        ws.append(['(مبدئي)'] + ['مبدئي' if m in prov else '' for m in MONTHS] + [''])
    nocost = set(grid['cost_missing_months'])
    if nocost:
        ws.append(['(التكلفة لم تُزامن بعد)'] + ['بلا تكلفة' if m in nocost else '' for m in MONTHS] + [''])
    off = set(grid['official_months'])
    if off:
        ws.append(['(من القوائم الرسمية)'] + ['رسمي' if m in off else '' for m in MONTHS] + [''])

    def num(v):
        return None if v is None else Decimal(v)

    for ln in grid['lines']:
        ws.append([ln['label']] + [num(v) for v in ln['values']] + [num(ln['total'])])
        if ln['is_total']:
            for c in ws[ws.max_row]:
                c.font = Font(bold=True)
    if grid.get('reconciliation'):
        ws.append([])
        ws.append(['التسوية مع القوائم الرسمية (الرسمي − النظام، موزعة على الأشهر)'])
        for r in grid['reconciliation']:
            ws.append([r['label']] + [num(v) for v in r['values']] + [num(r['total'])])
    ws.column_dimensions['A'].width = 32

    bs = wb.create_sheet('الفروع')
    bs.sheet_view.rightToLeft = True
    is_lines = list(BiLine.objects.filter(kind='is').order_by('order'))
    bs.append(['كود الفرع', 'الفرع'] + [ln.label_ar for ln in is_lines])
    for row in branch_year_totals(year, branch=branch):
        bs.append([row['branch_code'], row['branch_name']] + [row['values'][ln.code] for ln in is_lines])
    bs.column_dimensions['B'].width = 28
    buf = io.BytesIO()
    neutralise_formulas(wb).save(buf)
    return buf.getvalue()
