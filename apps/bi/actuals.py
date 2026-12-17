"""Owner BI — building ActualMonth: one figure per (month, branch or company level, line, source).

Sources, per month (S1 Task 4):
* GL — a 2026+ month whose FinancialPeriod is closed: gl.statements.branch_pl `after` figures (HQ
  expenses allocated by sales share); the HQ column is stored at company level (branch NULL).
* SOFTECH — every other month, from the back-filled FinancialSnapshot rows per (non-HQ) branch; the
  company level (branch NULL) = consolidated snapshot − Σ non-HQ branches, which holds HQ's own figures
  and money on no branch, as the GL path does. Provisional from 2026 (the books replace them on close).
  Cost of sales (FRD-1) is SOFTECH's own (GLBranchCost: Σ transqty × newcostprice, 115 − 30), never
  net purchases; a month without it stores no cost_of_sales row.
* Top-ups — accountant amounts spread by allocation.spread (source 'topup').
* Drivers — branch_count and sales_per_branch_month at company level, carrying the month's source.

A branch of kind hq, and the legacy call-centre branch (a crew since PR 176, found only through
apps.crews.cc_legacy.legacy_cc_branch), are never stored as branches: their figures go to company level. Only component income-statement lines are stored;
the totals (gross_profit, net_profit — rulings R4/R4b) come from with_totals() at read time. Expenses are stored positive. Read-only on SOFTECH and on the ledger: this writes BI rows only."""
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
from apps.finance.engine.sync_engine import COGS_SOURCE

logger = logging.getLogger('bi.actuals')

GL_FROM_YEAR = 2026
SOURCES = ('softech', 'gl', 'topup')
EXCLUDED_KINDS = ('hq', 'call_center')

# Totals and their components (rulings R4/R4b). net_profit: + revenue lines, − expense lines;
# unclassified is the GL's signed balance (debit positive), so it reduces profit.
GROSS_PROFIT = (('net_sales', 1), ('cost_of_sales', -1))
NET_PROFIT = GROSS_PROFIT + (
    ('other_revenue', 1), ('interest_income', 1), ('capital_gains', 1),
    ('general_expenses', -1), ('selling_expenses', -1), ('depreciation', -1), ('operating_expenses', -1),
    ('financing_expenses', -1), ('unclassified', -1), ('income_tax', -1))


def _sum(values: dict, terms) -> Decimal | None:
    present = [(values.get(k), s) for k, s in terms if values.get(k) is not None]
    if not present:
        return None
    return sum((Decimal(v) * s for v, s in present), Decimal(0))


def with_totals(values: dict[str, Decimal | None], *, cost_missing: bool = False) -> dict[str, Decimal | None]:
    """A copy of `values` (line code → amount) with gross_profit and net_profit filled from their
    components. A missing component counts 0; a total whose components are all missing is None.
    Expenses are positive. `cost_missing` (a SOFTECH month with no SOFTECH cost of sales yet,
    ``cost_missing_months``): both totals are None — never gross profit = net sales."""
    out = dict(values)
    if cost_missing:
        out['gross_profit'] = out['net_profit'] = None
        return out
    out['gross_profit'] = _sum(values, GROSS_PROFIT)
    out['net_profit'] = _sum(values, NET_PROFIT)
    return out


def cost_missing_months(year: int) -> set[int]:
    """FRD-1: months of `year` built from SOFTECH snapshots that stored no SOFTECH cost of sales (no
    GLBranchCost row for the month when it was built — ``_softech_values``). Their gross / net profit
    are shown blank with «التكلفة لم تُزامن بعد» until gl_sync_branch_cost fills the month and the
    month is rebuilt. A cost_of_sales top-up is not SOFTECH's cost and does not clear the flag."""
    from django.db.models import Case, Max, Value, When
    has_cost = Max(Case(When(line__code='cost_of_sales', then=Value(1)), default=Value(0)))
    rows = (ActualMonth.objects.filter(year=year, source='softech').order_by()
            .values('month').annotate(has_cost=has_cost))              # one query per year
    return {r['month'] for r in rows if not r['has_cost']}


def _first(year: int, month: int) -> date:
    return date(year, month, 1)


def _legacy_cc_id() -> int | None:
    """The legacy call-centre branch's id, or None when none is configured (the one lookup)."""
    from apps.crews.cc_legacy import legacy_cc_branch
    cc = legacy_cc_branch()
    return cc.pk if cc is not None else None


def company_level_ids() -> set[int]:
    """Branch ids whose figures BI keeps at company level (branch NULL): every HQ-kind branch and the
    legacy call-centre branch (a crew, not a branch)."""
    from apps.branches.models import Branch
    ids = set(Branch.objects.filter(kind=Branch.KIND_HQ).values_list('pk', flat=True))
    cc = _legacy_cc_id()
    if cc is not None:
        ids.add(cc)
    return ids


def live_branches(year: int, month: int) -> list:
    """Branches whose BranchHistory covers the month (opened ≤ month, closed null or ≥ month),
    HQ, call-centre kinds and the legacy call-centre branch excluded; ordered by id."""
    from apps.branches.models import Branch
    day = _first(year, month)
    qs = (Branch.objects.filter(bi_history__opened__lte=day)
          .filter(Q(bi_history__closed__isnull=True) | Q(bi_history__closed__gte=day))
          .exclude(kind__in=EXCLUDED_KINDS))
    cc = _legacy_cc_id()
    if cc is not None:
        qs = qs.exclude(pk=cc)
    return list(qs.order_by('pk'))


def _all_month_snapshots():
    """Month snapshots, the company (consolidated, branch NULL) row included."""
    from apps.finance.models import FinancialSnapshot
    return FinancialSnapshot.objects.filter(period__period_type='month', period__month__gte=1)


def _month_snapshots():
    return _all_month_snapshots().filter(branch__isnull=False)


def _span(opened, closed) -> dict:
    return {'opened': opened.isoformat(), 'closed': closed.isoformat() if closed else None}


def derive_branch_history() -> dict[int, dict]:
    """opened = first month with net_revenue ≠ 0; closed = last such month when it is before the
    latest done back-fill month and the branch kind is closed (else open). Rows with
    source='manual' are left alone. HQ and the legacy call-centre branch are not BI branches: no row is
    created or updated for them. Returns {branch_id: {'before': {opened, closed} | None,
    'after': {opened, closed}}} for every row created or changed (ISO dates; for the audit row)."""
    from apps.branches.models import Branch
    latest = (BackfillMonth.objects.filter(status='done').order_by('-year', '-month')
              .values_list('year', 'month').first())
    latest_day = _first(*latest) if latest else None
    months: dict[int, list[date]] = {}
    for bid, y, m in (_month_snapshots().exclude(net_revenue=0)
                      .exclude(branch_id__in=company_level_ids())
                      .values_list('branch_id', 'period__year', 'period__month')):
        months.setdefault(bid, []).append(_first(y, m))
    kinds = dict(Branch.objects.filter(pk__in=months).values_list('pk', 'kind'))
    existing = {h.branch_id: h for h in BranchHistory.objects.filter(branch_id__in=months)}
    changed: dict[int, dict] = {}
    for bid, days in sorted(months.items()):
        opened, last = min(days), max(days)
        closed = (last if kinds.get(bid) == Branch.KIND_CLOSED and latest_day and last < latest_day
                  else None)
        h = existing.get(bid)
        if h is None:
            BranchHistory.objects.create(branch_id=bid, opened=opened, closed=closed, source='derived')
            changed[bid] = {'before': None, 'after': _span(opened, closed)}
        elif h.source != 'manual' and (h.opened, h.closed) != (opened, closed):
            before = _span(h.opened, h.closed)
            h.opened, h.closed = opened, closed
            h.save(update_fields=['opened', 'closed'])
            changed[bid] = {'before': before, 'after': _span(opened, closed)}
    return changed


def _gl_closed(year: int, month: int) -> bool:
    from apps.finance.models import FinancialPeriod
    return year >= GL_FROM_YEAR and FinancialPeriod.objects.filter(
        year=year, month=month, period_type='month', status='closed').exists()


def _gl_values(year: int, month: int, codes: set[str]) -> dict[int | None, dict[str, Decimal]]:
    from apps.finance.gl import statements
    last = date(year, month, calendar.monthrange(year, month)[1])
    cols = [c for c in statements.branch_pl(_first(year, month), last) if not c.get('is_total')]
    company_ids = company_level_ids()   # HQ-kind columns and a call-centre column → company level
    out: dict[int | None, dict[str, Decimal]] = {}
    for col in cols:
        key = None if col.get('is_hq') or col['branch_id'] in company_ids else col['branch_id']
        after = col.get('after') or {}
        slot = out.setdefault(key, {})
        for code in codes:
            if code in after and after[code] is not None:
                slot[code] = slot.get(code, ZERO) + Decimal(after[code])
    return out


def _snap_values(s) -> dict[str, Decimal]:
    out = {'net_sales': s.net_revenue,
           'general_expenses': s.total_expenses}   # the engine stores expenses positive
    if COGS_SOURCE in (s.data_sources or []):   # FRD-1: only a snapshot whose cogs is SOFTECH's cost of sales
        out['cost_of_sales'] = s.cogs
    return out


def _branch_cost(year: int, month: int) -> dict[int | None, Decimal] | None:
    """FRD-1: SOFTECH cost of sales (GLBranchCost.net_cost = Σ transqty × newcostprice, 115 − 30) per
    BI key — a BI branch's id, else None (HQ / call-centre kinds and codes no Branch knows go to
    company level). None when the month has no GLBranchCost row."""
    from apps.branches.models import Branch
    from apps.finance.models import GLBranchCost
    rows = list(GLBranchCost.objects.filter(year=year, month=month).values_list('branch_code', 'net_cost'))
    if not rows:
        return None
    company_ids = company_level_ids()
    by_code = {str(c).strip(): pk for pk, c in Branch.objects.exclude(softech_branch_id__isnull=True)
               .exclude(softech_branch_id='').values_list('pk', 'softech_branch_id')}
    out: dict[int | None, Decimal] = {}
    for code, cost in rows:
        bid = by_code.get(str(code).strip())
        key = None if bid is None or bid in company_ids else bid
        out[key] = out.get(key, ZERO) + cost
    return out


def _sum_keys(items) -> dict[str, Decimal]:
    out: dict[str, Decimal] = {}
    for d in items:
        for k, v in d.items():
            out[k] = out.get(k, ZERO) + v
    return out


def _softech_values(year: int, month: int) -> dict[int | None, dict[str, Decimal]]:
    """Branch snapshots per branch (not HQ / call centre); company level = consolidated − Σ those
    branches (or, with no consolidated row, Σ the HQ and call-centre snapshots). {} when the month has
    no snapshot at all.

    cost_of_sales (FRD-1) = SOFTECH's cost of sales from GLBranchCost when the month has it, else the
    snapshot cogs only when the engine marked it as that cost (COGS_SOURCE); a month with neither has
    no cost_of_sales row (never the old net-purchases figure) and is logged."""
    company_ids = company_level_ids()
    out: dict[int | None, dict[str, Decimal]] = {}
    company, hq = None, []
    for s in (_all_month_snapshots().filter(period__year=year, period__month=month).order_by('pk')):
        if s.branch_id is None:
            company = _snap_values(s)
        elif s.branch_id in company_ids:
            hq.append(_snap_values(s))
        else:
            out[s.branch_id] = _snap_values(s)
    if company is not None:
        branches = _sum_keys(out.values())
        out[None] = {k: v - branches.get(k, ZERO) for k, v in company.items()}
    elif hq:
        out[None] = _sum_keys(hq)
    if not out:
        return out
    cost = _branch_cost(year, month)
    if cost is not None:
        for slot in out.values():
            slot.pop('cost_of_sales', None)
        for key, amount in cost.items():
            out.setdefault(key, {})['cost_of_sales'] = amount
    elif not any('cost_of_sales' in v for v in out.values()):
        logger.warning('bi %s-%02d: no SOFTECH cost of sales (GLBranchCost) — cost_of_sales not stored; '
                       'run gl_sync_branch_cost for the month, then rebuild', year, month)
    return out


def has_source(year: int, month: int) -> bool:
    return (_gl_closed(year, month)
            or _all_month_snapshots().filter(period__year=year, period__month=month).exists())


def _year_weights(year: int) -> dict[int, Decimal]:
    """Monthly company sales for splitting a whole-year top-up — only when all 12 months of the year
    have source data (else {} -> 1/12 each), so the 12 months' shares always sum to the amount.
    Company sales = the consolidated snapshot, else the sum of branch snapshots."""
    if not all(has_source(year, m) for m in range(1, 13)):
        return {}
    company, branches = {}, {}
    for bid, m, v in (_all_month_snapshots().filter(period__year=year)
                      .values_list('branch_id', 'period__month', 'net_revenue')):
        if bid is None:
            company[m] = v
        else:
            branches[m] = branches.get(m, ZERO) + v
    return {m: company.get(m, branches.get(m, ZERO)) for m in range(1, 13)}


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
    gets its top-ups only (no source or driver rows), so a whole-year top-up's 12 shares are all
    stored. Raises ValueError for a top-up on a total / non-IS line or a bad split."""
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

        # branch sales basis: BI branches only (HQ, call centre and company level are never in it)
        sales = {bid: q(v.get('net_sales', ZERO)) for bid, v in values.items() if bid is not None}
        tops = list(TopUp.objects.filter(year=year).filter(Q(month=month) | Q(month__isnull=True))
                    .select_related('line').order_by('pk'))
        year_sales = _year_weights(year) if any(t.month is None for t in tops) else None
        topped: dict[tuple[int | None, str], Decimal] = {}
        company_ids = company_level_ids() if tops else set()
        for top in tops:
            if top.line.is_total or top.line.kind != 'is':
                raise ValueError(f'top-up {top.pk} is on {top.line.code}, not a component '
                                 f'income-statement line')
            for bid, amount in _topup_split(top, year, month, sales, year_sales).items():
                bid = None if bid in company_ids else bid   # HQ / call-centre id in a fixed split → company
                topped[(bid, top.line.code)] = topped.get((bid, top.line.code), ZERO) + amount
        for (bid, code), amount in sorted(topped.items(), key=lambda kv: (kv[0][0] or 0, kv[0][1])):
            if amount:
                add(bid, code, amount, 'topup', provisional)

        if values:   # drivers only for a month with source data (R2)
            live_ids = [b.pk for b in live_branches(year, month)]
            add(None, 'branch_count', Decimal(len(live_ids)), source, provisional)
            if live_ids:   # live branches' source net_sales (no HQ / call centre / closed / company level,
                # no top-ups) ÷ live branches, so numerator and denominator cover the same branches
                live_sales = sum((sales.get(bid, ZERO) for bid in live_ids), ZERO)
                add(None, 'sales_per_branch_month', q(live_sales / len(live_ids)), source, provisional)
        ActualMonth.objects.bulk_create(rows)
    return counts


# ── rebuilding many months (command + nightly job) ──────────────────────────────────────────────

def months_with_source() -> list[tuple[int, int]]:
    """Every month that has SOFTECH snapshots, a closed 2026+ GL period, or BI rows."""
    from apps.finance.models import FinancialPeriod
    out = set(_all_month_snapshots().order_by().values_list('period__year', 'period__month').distinct())
    out |= set(FinancialPeriod.objects.filter(period_type='month', status='closed', year__gte=GL_FROM_YEAR,
                                              month__gte=1).values_list('year', 'month'))
    out |= set(ActualMonth.objects.order_by().values_list('year', 'month').distinct())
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
    history_changes = derive_branch_history()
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
              'history_changed': len(history_changes), 'history_changes': history_changes,
              'trigger': trigger}
    AuditLog.log('bi_rebuild', user=by, note=f'{first}..{last}: {len(done)} months, {len(failed)} failed',
                 extra=result)
    return result


def rebuild_recent(today: date | None = None, months: int = 3) -> dict:
    """The nightly job: rebuild the current month and the `months - 1` before it, plus every month of
    the current and previous year when that year has a whole-year top-up (its monthly shares move)."""
    today = today or timezone.localdate()
    y, m = today.year, today.month
    todo = set()
    for _ in range(months):
        todo.add((y, m))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    for year in set(TopUp.objects.filter(month__isnull=True, year__in=[today.year - 1, today.year])
                    .values_list('year', flat=True)):
        todo |= {(year, mm) for mm in range(1, 13)}
    return rebuild(sorted(todo), trigger='nightly')
