"""
KPI board maths — the ONE place the KPI board's numbers come from.

``board_snapshot(year, month)`` builds the whole board (branch rows, chain totals, the call-center
block) and BOTH the screen (``KpiBoardView``) and the Excel export (``kpi_export``) render it, so
the two can never disagree. The branch morning brief reads the same rules through ``branch_mtd``.

The cut-off (owner rule, 2026-12-14): every number runs to the last FULL day of sales data, never a
partial today. ``last_full_day()`` is the day before the day of the last successful sales sync, and
never later than yesterday (Cairo dates). On 14 Dec, with a sync that ran today, everything —
actuals, the month-to-date target, % and pace — is through 13 Dec.

Actuals come from ``KpiActualRollup``; each row carries ``data_through``, the last day its value
covers (build_kpi_rollups / build_crew_rollups stop there). The board paces the targets to that
same day, so an actual and its target are always for the same days. Targets are the APPROVED
``SalesTarget`` rows (committed from /forecast-scenarios, or edited on the board) — never a
forecast model recomputed on the fly.
"""
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal

from django.utils import timezone

from .models import KpiActualRollup

BOARD_METRICS = [
    KpiActualRollup.M_CASH_DELIVERY, KpiActualRollup.M_CREDIT,
    KpiActualRollup.M_GROSS_PROFIT, KpiActualRollup.M_CUSTOMERS,
    KpiActualRollup.M_BEAUTY,
]
# The metric the brief reports as «المبيعات»: the board's first column (the cash+delivery target).
SALES_METRIC = KpiActualRollup.M_CASH_DELIVERY
# Call-center KPI set (sales / profit / beauty / orders / customers / calls).
CC_METRICS = [
    KpiActualRollup.M_CASH_DELIVERY, KpiActualRollup.M_GROSS_PROFIT,
    KpiActualRollup.M_BEAUTY, KpiActualRollup.M_CUSTOMERS,
    KpiActualRollup.M_PIC_COUNT, KpiActualRollup.M_CALL_COUNT,
]
CC_COUNT_METRICS = (KpiActualRollup.M_CUSTOMERS, KpiActualRollup.M_PIC_COUNT,
                    KpiActualRollup.M_CALL_COUNT)
# the cash+delivery split the legacy workbook shows (E/F/G)
SPLIT_METRICS = (KpiActualRollup.M_CASH, KpiActualRollup.M_DELIVERY, KpiActualRollup.M_REGULAR)


# ── the cut-off ──────────────────────────────────────────────────────────────
def last_full_day(now=None):
    """The last calendar day (Cairo) whose sales are complete: the day before the day of the last
    successful sales sync, never later than yesterday. Today is always partial."""
    from apps.sync.freshness import last_sales_sync_at
    cutoff = timezone.localdate(now) - timedelta(days=1)
    synced = last_sales_sync_at()
    if synced is not None:
        cutoff = min(cutoff, timezone.localdate(synced) - timedelta(days=1))
    return cutoff


def month_bounds(year, month):
    return date(year, month, 1), date(year, month, monthrange(year, month)[1])


def latest_complete_date(year, month, cutoff=None):
    """The last full day of data inside the month: its last day once the cut-off has passed it,
    the cut-off while it runs, None when the month has no full day yet (future / day 1).
    cutoff = a last_full_day() already read (saves its queries); None = read it now."""
    m_start, m_end = month_bounds(year, month)
    if cutoff is None:
        cutoff = last_full_day()
    if cutoff < m_start:
        return None
    return min(m_end, cutoff)


def pacing_for(year, month, data_through):
    """(m_start, m_end, data_through, total_days, elapsed_days, fraction) for a through-date."""
    m_start, m_end = month_bounds(year, month)
    total = (m_end - m_start).days + 1
    elapsed = ((data_through - m_start).days + 1) if data_through else 0
    frac = (elapsed / total) if total else 0
    return m_start, m_end, data_through, total, elapsed, frac


def month_pacing(year, month):
    """(m_start, m_end, data_through, total_days, elapsed_days, fraction) at the cut-off — for
    figures resolved live (the salesperson board), which stop at the same day."""
    return pacing_for(year, month, latest_complete_date(year, month))


def rollup_through(rows, year, month, cutoff=None):
    """(through, rebuild_pending) for a set of rollup rows (dicts with 'data_through').

    through = the earliest day the rows cover; a row built before the cut-off existed (NULL) reads
    as today's cut-off. rebuild_pending = the rows stop before today's cut-off, or a NULL row in a
    running month (it may hold part of a day) — the scheduler rebuilds within 30 minutes."""
    expected = latest_complete_date(year, month, cutoff)
    _start, m_end = month_bounds(year, month)
    stamps = [r.get('data_through') for r in rows]
    known = [d for d in stamps if d is not None]
    has_null = len(known) < len(stamps)
    candidates = known + ([expected] if has_null and expected else [])
    through = min(candidates) if candidates else expected
    if through is not None:
        through = min(through, m_end)
    pending = bool(through and expected and through < expected) or bool(
        has_null and expected and expected < m_end)
    return through, pending


# ── cells ────────────────────────────────────────────────────────────────────
def pace(a, t, data_through, m_end, frac):
    if not t:
        return None
    if data_through is None:
        return 'pending'
    if data_through >= m_end:
        return 'met' if a >= t else 'missed'
    return 'ahead' if a >= (t * frac) else 'behind'


def make_cell(a, t, tid, data_through, m_end, frac):
    exp = (t * frac) if t else 0                       # target pro-rated to data_through
    return {
        'actual': round(a, 2),
        'target': (round(t, 2) if t else None),        # full-month target
        'target_todate': (round(exp, 2) if t else None),
        'pct': (round(a / exp * 100, 1) if exp else None),      # vs to-date (legacy %)
        'pct_full': (round(a / t * 100, 1) if t else None),     # progress vs full month
        'pace': pace(a, t, data_through, m_end, frac), 'target_id': tid,
    }


def month_targets(m_start, m_end, metrics, scope_types, branch_ids=None):
    """Approved targets overlapping the month, as dict rows in pick order.

    Callers build their lookup by iterating in this order (last row wins). A target whose period is
    exactly the month (what /forecast-scenarios commits and the board's inline edit saves) wins
    over any other overlapping range; among equals the newest id wins."""
    from apps.incentives.models import SalesTarget
    qs = SalesTarget.objects.filter(metric__in=metrics, period_start__lte=m_end,
                                    period_end__gte=m_start, scope_type__in=scope_types)
    if branch_ids is not None:
        qs = qs.filter(branch_id__in=list(branch_ids))
    rows = list(qs.order_by('id').values('id', 'scope_type', 'branch_id', 'crew_id', 'metric',
                                         'target_value', 'period_start', 'period_end'))
    rows.sort(key=lambda t: (t['period_start'] == m_start and t['period_end'] == m_end, t['id']))
    return rows


# ── the board ────────────────────────────────────────────────────────────────
def _iso(d):
    return d.isoformat() if d else None


def board_snapshot(year, month):
    """The whole KPI board for a month — what the screen shows and every export writes.

    Branch rows (the analytics branches with a rollup, in the owner's display order), chain totals
    (a chain-scope target when one exists, else the branches' sum), the call-center block, and the
    cut-off: ``data_through`` (the day every figure runs to), ``days_elapsed`` / ``days_total``,
    ``expected_through`` (today's cut-off) and ``rebuild_pending``."""
    from apps.branches.models import order_codes
    from apps.incentives.models import SalesTarget
    from .kpi import analytics_branches

    m_start, m_end = month_bounds(year, month)
    wanted = list(BOARD_METRICS) + list(SPLIT_METRICS)
    rollups = list(KpiActualRollup.objects.filter(
        year=year, month=month, metric__in=wanted, branch__isnull=False,
    ).values('branch_id', 'metric', 'value', 'data_through'))
    live = {b.id: b for b in analytics_branches()}
    rollups = [r for r in rollups if r['branch_id'] in live]
    actual = {(r['branch_id'], r['metric']): float(r['value']) for r in rollups}
    with_data = {r['branch_id'] for r in rollups}

    cutoff = last_full_day()                 # read once for the whole board
    data_through, pending = rollup_through(rollups, year, month, cutoff)
    _s, _e, _d, total, elapsed, frac = pacing_for(year, month, data_through)

    branch_target, chain_target = {}, {}
    for t in month_targets(m_start, m_end, BOARD_METRICS,
                           [SalesTarget.SCOPE_BRANCH, SalesTarget.SCOPE_CHAIN]):
        tv = float(t['target_value'] or 0)
        if t['scope_type'] == SalesTarget.SCOPE_BRANCH and t['branch_id']:
            branch_target[(t['branch_id'], t['metric'])] = (tv, t['id'])
        elif t['scope_type'] == SalesTarget.SCOPE_CHAIN:
            chain_target[t['metric']] = (tv, t['id'])

    def cell(a, t, tid=None):
        return make_cell(a, t, tid, data_through, m_end, frac)

    shown = [live[i] for i in with_data]
    rank = {c: i for i, c in enumerate(order_codes(b.softech_branch_id for b in shown))}
    shown.sort(key=lambda b: rank[str(b.softech_branch_id)])

    rows = []
    totals_actual = {m: 0.0 for m in BOARD_METRICS}
    totals_target = {m: 0.0 for m in BOARD_METRICS}
    for b in shown:
        cells = {}
        for m in BOARD_METRICS:
            a = actual.get((b.id, m), 0.0)
            t, tid = branch_target.get((b.id, m), (0.0, None))
            cells[m] = cell(a, t, tid)
            totals_actual[m] += a
            totals_target[m] += t
        rows.append({
            'branch_id': b.id, 'code': b.code or b.softech_branch_id,
            'name': getattr(b, 'name_ar', '') or b.name, 'cells': cells,
            'split': {m: round(actual.get((b.id, m), 0.0), 2) for m in SPLIT_METRICS},
        })

    totals = {}
    for m in BOARD_METRICS:
        ct = chain_target.get(m)
        totals[m] = cell(totals_actual[m], ct[0] if ct else totals_target[m], ct[1] if ct else None)

    return {
        'year': year, 'month': month,
        'has_data': bool(rows),
        'data_through': _iso(data_through),
        'expected_through': _iso(latest_complete_date(year, month, cutoff)),
        'rebuild_pending': pending,
        'days_elapsed': elapsed, 'days_total': total,
        'targets_source': 'approved',
        'metrics': [{'key': m, 'label': KpiActualRollup.METRIC_LABELS.get(m, m),
                     'is_count': m == KpiActualRollup.M_CUSTOMERS} for m in BOARD_METRICS],
        'branches': rows,
        'totals': totals,
        'chain_target_metrics': sorted(chain_target),
        'call_center': _call_center_block(year, month, cutoff),
    }


def _call_center_block(year, month, cutoff=None):
    """The call-center crew's figures (its KpiActualRollup crew rows) and its approved crew-scope
    targets, paced to the crew rows' own through-day."""
    from apps.incentives.models import SalesTarget
    from .call_center import call_center_crew
    crew = call_center_crew()
    if not crew:
        return None
    rows = list(KpiActualRollup.objects.filter(crew=crew, year=year, month=month,
                                               metric__in=CC_METRICS)
                .values('metric', 'value', 'data_through'))
    if not rows:
        return None
    actual = {r['metric']: float(r['value']) for r in rows}
    # the sales row decides the day (a call count kept from an earlier run must not drag it back)
    sales_rows = [r for r in rows if r['metric'] == KpiActualRollup.M_CASH_DELIVERY] or rows
    through, pending = rollup_through(sales_rows, year, month, cutoff)
    m_start, m_end, _d, total, elapsed, frac = pacing_for(year, month, through)
    tgt = {}
    for t in (SalesTarget.objects.filter(
            scope_type=SalesTarget.SCOPE_CREW, crew=crew, metric__in=CC_METRICS,
            period_start__lte=m_end, period_end__gte=m_start)
            .order_by('id').values('id', 'metric', 'target_value', 'period_start', 'period_end')):
        exact = t['period_start'] == m_start and t['period_end'] == m_end
        if exact or t['metric'] not in tgt or not tgt[t['metric']][2]:
            tgt[t['metric']] = (float(t['target_value'] or 0), t['id'], exact)
    labels = dict(KpiActualRollup.METRIC_LABELS)
    labels[KpiActualRollup.M_CUSTOMERS] = 'عدد الطلبات'
    labels[KpiActualRollup.M_PIC_COUNT] = 'عدد العملاء'
    return {
        'crew_id': crew.id, 'crew_name': crew.name,
        'scope_key': f'crew:{crew.id}',          # the forecast member key (commit-cell)
        'data_through': _iso(through), 'rebuild_pending': pending,
        'days_elapsed': elapsed, 'days_total': total,
        'metrics': [{'key': m, 'label': labels.get(m, m), 'is_count': m in CC_COUNT_METRICS}
                    for m in CC_METRICS],
        'cells': {m: make_cell(actual.get(m, 0.0), tgt.get(m, (0.0, None))[0],
                               tgt.get(m, (0.0, None))[1], through, m_end, frac)
                  for m in CC_METRICS},
    }


def _dec(value):
    return None if value is None else Decimal(str(value))


def branch_mtd(branch_ids, year, month):
    """Month-to-date sales vs target per branch, exactly as the KPI board shows them.

    ``{branch_id: {'actual', 'target', 'pct', 'daily_needed', 'as_of'}}`` for the board's sales
    column (``SALES_METRIC``). ``target``/``pct`` are None without a target; ``pct`` is vs the
    target pro-rated to ``as_of`` (the day the rollups run to); ``daily_needed`` is what each
    remaining day must sell to reach the full-month target (None when no target / month done).
    """
    from apps.incentives.models import SalesTarget
    ids = list(branch_ids)
    rows = list(KpiActualRollup.objects.filter(
        year=year, month=month, metric=SALES_METRIC, branch_id__in=ids)
        .values('branch_id', 'value', 'data_through'))
    m_start, m_end = month_bounds(year, month)
    data_through, _pending = rollup_through(rows, year, month)
    _s, _e, _d, _total, _elapsed, frac = pacing_for(year, month, data_through)
    actual = {r['branch_id']: float(r['value']) for r in rows}
    target = {}
    for t in month_targets(m_start, m_end, [SALES_METRIC], [SalesTarget.SCOPE_BRANCH], ids):
        if t['branch_id']:
            target[t['branch_id']] = float(t['target_value'] or 0)
    out = {}
    for bid in ids:
        a, t = actual.get(bid, 0.0), target.get(bid, 0.0)
        c = make_cell(a, t, None, data_through, m_end, frac)
        daily = None
        if t and data_through is not None and data_through < m_end:
            remaining = (m_end - data_through).days
            daily = _dec(round(max(t - a, 0) / remaining, 2)) if remaining else None
        out[bid] = {'actual': _dec(c['actual']), 'target': _dec(c['target']),
                    'pct': _dec(c['pct']), 'daily_needed': daily, 'as_of': data_through}
    return out
