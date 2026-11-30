"""Owner BI — building ActualMonth: one figure per (month, branch or company level, line, source).

Sources, per month (S1 Task 4):
* GL — a 2026+ month whose FinancialPeriod is closed: gl.statements.branch_pl `after` figures (HQ
  expenses allocated by sales share); the HQ column is stored at company level (branch NULL).
* SOFTECH — every other month, from the back-filled FinancialSnapshot rows per branch; provisional
  from 2026 (the books will replace them when the month closes).
* Top-ups — accountant amounts spread by allocation.spread (source 'topup').
* Drivers — branch_count and sales_per_branch_month at company level, carrying the month's source.

Only component income-statement lines are stored (ruling R4); totals come from with_totals() at read
time. Expenses are stored positive. Read-only on SOFTECH and on the ledger: this writes BI rows only."""
from __future__ import annotations

import calendar
import logging
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.bi import allocation
from apps.bi.allocation import ZERO, q
from apps.bi.models import ActualMonth, BackfillMonth, BiLine, BranchHistory, TopUp

logger = logging.getLogger('bi.actuals')

GL_FROM_YEAR = 2026
SOURCES = ('softech', 'gl', 'topup')
EXCLUDED_KINDS = ('hq', 'call_center')

# Totals and their components (ruling R4). net_profit: + revenue lines, − expense lines.
GROSS_PROFIT = (('net_sales', 1), ('cost_of_sales', -1))
OPERATING_EXPENSES = (('general_expenses', 1), ('selling_expenses', 1), ('depreciation', 1))
NET_PROFIT_OTHER = (('other_revenue', 1), ('interest_income', 1), ('capital_gains', 1),
                    ('financing_expenses', -1), ('income_tax', -1))


def _sum(values: dict, terms) -> Decimal | None:
    present = [(values.get(k), s) for k, s in terms if values.get(k) is not None]
    if not present:
        return None
    return sum((Decimal(v) * s for v, s in present), Decimal(0))


def with_totals(values: dict[str, Decimal | None]) -> dict[str, Decimal | None]:
    """A copy of `values` (line code → amount) with gross_profit, operating_expenses and net_profit
    filled from their components. A missing component counts 0; a total whose components are all
    missing is None. Expenses are positive."""
    out = dict(values)
    out['gross_profit'] = _sum(values, GROSS_PROFIT)
    out['operating_expenses'] = _sum(values, OPERATING_EXPENSES)
    net_terms = list(GROSS_PROFIT) + [(k, -1) for k, _ in OPERATING_EXPENSES] + list(NET_PROFIT_OTHER)
    out['net_profit'] = _sum(values, net_terms)
    return out


def _first(year: int, month: int) -> date:
    return date(year, month, 1)


def live_branches(year: int, month: int) -> list:
    """Branches whose BranchHistory covers the month (opened ≤ month, closed null or ≥ month),
    HQ and call centre excluded; ordered by id."""
    from apps.branches.models import Branch
    day = _first(year, month)
    return list(Branch.objects.filter(bi_history__opened__lte=day)
                .filter(Q(bi_history__closed__isnull=True) | Q(bi_history__closed__gte=day))
                .exclude(kind__in=EXCLUDED_KINDS).order_by('pk'))


def _month_snapshots():
    from apps.finance.models import FinancialSnapshot
    return FinancialSnapshot.objects.filter(branch__isnull=False, period__period_type='month',
                                            period__month__gte=1)


def derive_branch_history() -> int:
    """opened = first month with net_revenue ≠ 0; closed = last such month when it is before the
    latest done back-fill month and the branch kind is closed (else open). Rows with
    source='manual' are left alone. Returns the rows created or changed."""
    from apps.branches.models import Branch
    latest = (BackfillMonth.objects.filter(status='done').order_by('-year', '-month')
              .values_list('year', 'month').first())
    latest_day = _first(*latest) if latest else None
    months: dict[int, list[date]] = {}
    for bid, y, m in (_month_snapshots().exclude(net_revenue=0)
                      .values_list('branch_id', 'period__year', 'period__month')):
        months.setdefault(bid, []).append(_first(y, m))
    kinds = dict(Branch.objects.filter(pk__in=months).values_list('pk', 'kind'))
    existing = {h.branch_id: h for h in BranchHistory.objects.filter(branch_id__in=months)}
    changed = 0
    for bid, days in months.items():
        opened, last = min(days), max(days)
        closed = (last if kinds.get(bid) == Branch.KIND_CLOSED and latest_day and last < latest_day
                  else None)
        h = existing.get(bid)
        if h is None:
            BranchHistory.objects.create(branch_id=bid, opened=opened, closed=closed, source='derived')
            changed += 1
        elif h.source != 'manual' and (h.opened, h.closed) != (opened, closed):
            h.opened, h.closed = opened, closed
            h.save(update_fields=['opened', 'closed'])
            changed += 1
    return changed


def _gl_closed(year: int, month: int) -> bool:
    from apps.finance.models import FinancialPeriod
    return year >= GL_FROM_YEAR and FinancialPeriod.objects.filter(
        year=year, month=month, period_type='month', status='closed').exists()


def _gl_values(year: int, month: int, codes: set[str]) -> dict[int | None, dict[str, Decimal]]:
    from apps.finance.gl import statements
    last = date(year, month, calendar.monthrange(year, month)[1])
    out: dict[int | None, dict[str, Decimal]] = {}
    for col in statements.branch_pl(_first(year, month), last):
        if col.get('is_total'):
            continue
        key = None if col.get('is_hq') else col['branch_id']
        after = col.get('after') or {}
        for dropped in ('operating_expenses', 'unclassified'):
            if after.get(dropped):
                logger.warning('bi actuals %s-%02d: GL %s %s on column %s is not stored', year, month,
                               dropped, after[dropped], key)
        slot = out.setdefault(key, {})
        for code in codes:
            if code in after and after[code] is not None:
                slot[code] = slot.get(code, ZERO) + Decimal(after[code])
    return out


def _softech_values(year: int, month: int) -> dict[int | None, dict[str, Decimal]]:
    out: dict[int | None, dict[str, Decimal]] = {}
    for s in _month_snapshots().filter(period__year=year, period__month=month):
        out[s.branch_id] = {'net_sales': s.net_revenue, 'cost_of_sales': s.cogs,
                            'general_expenses': s.total_expenses}   # engine stores expenses positive
    return out


def _company_monthly_sales(year: int) -> dict[int, Decimal]:
    from apps.finance.models import FinancialSnapshot
    return {m: v for m, v in FinancialSnapshot.objects.filter(
        branch__isnull=True, period__period_type='month', period__year=year, period__month__gte=1)
        .values_list('period__month', 'net_revenue')}


def _fixed_split(top: TopUp) -> dict[int, Decimal]:
    try:
        return {int(k): Decimal(str(v)) for k, v in (top.fixed_split or {}).items()}
    except (TypeError, ValueError, ArithmeticError):
        raise ValueError(f'top-up {top.pk}: fixed_split must map branch ids to amounts')


def _topup_split(top: TopUp, year: int, month: int, sales: dict[int, Decimal],
                 year_sales: dict[int, Decimal] | None) -> dict[int | None, Decimal]:
    fixed = _fixed_split(top) if top.rule == 'fixed' else None
    if top.month is not None:
        return allocation.spread(top.amount, top.rule, year, month, sales=sales, fixed=fixed)
    if fixed is not None:   # each branch's year amount over the months, so branch year totals stay exact
        if sum((q(v) for v in fixed.values()), ZERO) != q(top.amount):
            raise ValueError(f'top-up {top.pk}: fixed split does not sum to {q(top.amount)}')
        fixed = {k: allocation.split_year(v, year_sales)[month] for k, v in fixed.items()}
        return allocation.spread(sum(fixed.values(), ZERO), 'fixed', year, month, sales=sales, fixed=fixed)
    share = allocation.split_year(top.amount, year_sales)[month]
    return allocation.spread(share, top.rule, year, month, sales=sales, fixed=None)


def build_month(year: int, month: int) -> dict:
    """Rebuild one month's ActualMonth rows in one transaction (delete, then write). Returns the
    rows written per source; drivers count under the month's source. A month with no source data
    is left with no rows. Raises ValueError for a top-up on a total / non-IS line or a bad split."""
    lines = {b.code: b for b in BiLine.objects.filter(Q(kind='is', is_total=False) | Q(kind='driver'))}
    is_codes = {c for c, b in lines.items() if b.kind == 'is'}
    counts = dict.fromkeys(SOURCES, 0)
    with transaction.atomic():
        ActualMonth.objects.filter(year=year, month=month).delete()
        if _gl_closed(year, month):
            source, provisional, values = 'gl', False, _gl_values(year, month, is_codes)
        else:
            source, provisional = 'softech', year >= GL_FROM_YEAR
            values = _softech_values(year, month)
        if not values:
            return counts

        rows: list[ActualMonth] = []

        def add(branch_id, code, amount, src, prov):
            rows.append(ActualMonth(year=year, month=month, branch_id=branch_id, line=lines[code],
                                    amount=amount, source=src, provisional=prov))
            counts[src] += 1

        for bid, vals in values.items():
            for code, amount in vals.items():
                amount = q(amount) + 0   # + 0: no -0.00
                if amount:
                    add(bid, code, amount, source, provisional)

        sales = {bid: q(v.get('net_sales', ZERO)) for bid, v in values.items() if bid is not None}
        company_sales = sum((q(v.get('net_sales', ZERO)) for v in values.values()), ZERO)
        tops = list(TopUp.objects.filter(year=year).filter(Q(month=month) | Q(month__isnull=True))
                    .select_related('line').order_by('pk'))
        year_sales = _company_monthly_sales(year) if any(t.month is None for t in tops) else None
        topped: dict[tuple[int | None, str], Decimal] = {}
        for top in tops:
            if top.line.is_total or top.line.kind != 'is':
                raise ValueError(f'top-up {top.pk} is on {top.line.code}, not a component '
                                 f'income-statement line')
            for bid, amount in _topup_split(top, year, month, sales, year_sales).items():
                topped[(bid, top.line.code)] = topped.get((bid, top.line.code), ZERO) + amount
        for (bid, code), amount in sorted(topped.items(), key=lambda kv: (kv[0][0] or 0, kv[0][1])):
            if code == 'net_sales':
                company_sales += amount
            if amount:
                add(bid, code, amount, 'topup', provisional)

        live = len(live_branches(year, month))
        add(None, 'branch_count', Decimal(live), source, provisional)
        if live:
            add(None, 'sales_per_branch_month', q(company_sales / live), source, provisional)
        ActualMonth.objects.bulk_create(rows)
    return counts


# ── rebuilding many months (command + nightly job) ──────────────────────────────────────────────

def months_with_source() -> list[tuple[int, int]]:
    """Every month that has SOFTECH snapshots per branch, a closed 2026+ GL period, or BI rows."""
    from apps.finance.models import FinancialPeriod
    out = set(_month_snapshots().values_list('period__year', 'period__month').distinct())
    out |= set(FinancialPeriod.objects.filter(period_type='month', status='closed', year__gte=GL_FROM_YEAR,
                                              month__gte=1).values_list('year', 'month'))
    out |= set(ActualMonth.objects.values_list('year', 'month').distinct())
    return sorted(out)


def month_range(start: tuple[int, int], end: tuple[int, int]) -> list[tuple[int, int]]:
    y, m = start
    out = []
    while (y, m) <= end:
        out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def rebuild(months: list[tuple[int, int]], *, by=None, trigger: str = 'command') -> dict:
    """derive_branch_history, then build_month for each month (a failing month is recorded and
    skipped). Writes one AuditLog row (user = `by`, else system) for the whole run."""
    from apps.audit.models import AuditLog
    from core.errors import public_error
    history_changed = derive_branch_history()
    totals = dict.fromkeys(SOURCES, 0)
    done, failed = [], {}
    for y, m in months:
        label = f'{y}-{m:02d}'
        try:
            counts = build_month(y, m)
        except Exception as exc:
            logger.exception('bi rebuild %s failed', label)
            failed[label] = public_error(None, exc)
            continue
        done.append(label)
        for k in SOURCES:
            totals[k] += counts[k]
    first = f'{months[0][0]}-{months[0][1]:02d}' if months else None
    last = f'{months[-1][0]}-{months[-1][1]:02d}' if months else None
    result = {'from': first, 'to': last, 'months': done, 'failed': failed, 'counts': totals,
              'history_changed': history_changed, 'trigger': trigger}
    AuditLog.log('bi_rebuild', user=by, note=f'{first}..{last}: {len(done)} months, {len(failed)} failed',
                 extra=result)
    return result


def rebuild_recent(today: date | None = None, months: int = 3) -> dict:
    """The nightly job: rebuild the current month and the `months − 1` before it."""
    today = today or timezone.localdate()
    y, m = today.year, today.month
    todo = []
    for _ in range(months):
        todo.append((y, m))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return rebuild(sorted(todo), trigger='nightly')
