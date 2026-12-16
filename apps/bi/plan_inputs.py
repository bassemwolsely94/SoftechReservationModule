"""Owner BI S3a — the plan engine's inputs builder.

Reads PostgreSQL once (the S1 / S2 tables and the plan's own rows) and returns ONE plain dictionary, so the
engine that consumes it (plan_engine) is pure: no database, no clock. Amounts are strings (2 dp), unknown is
None, every list is sorted, so `inputs_hash` is stable. What the engine needs and cannot get is a *problem*
(never a guess): `blocks_all` stops the run, `blocks_balance` leaves only the income statement.
Company-level (R7 / B-1); nothing here reads or writes SOFTECH."""
import calendar
import hashlib
import json
from collections import defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Q, Sum

from . import debt, grid, plan_assumptions, plans, ratios, working_capital
from .plan_engine import ENGINE_VERSION          # one constant (the engine owns it)
from apps.branches.models import Branch

from .models import ActualMonth, BiLine, Facility, FacilityMonth, PlanAssumption, PlanEvent, PlanOpening

CENT = Decimal('0.01')
ZERO = Decimal('0.00')
MIN_CLOSED_ZERO_MONTHS = 2            # trailing zero-sales months that count as a closure without a branch record
MIN_TRADED_MONTHS = 3                 # an opened branch is annualised only after this many traded months
DEFAULT_COVENANTS = {'dscr_min': '1.25', 'debt_ebitda_max': '3.00', 'utilisation_max_pct': '85.00'}   # S2 / §11a
TOLERANCE = Decimal('1.00')           # a term loan's actual balance vs its schedule balance
EVENT_KINDS = ('branch_open', 'branch_close', 'capex')
DAYS_KEYS = ('stock_days', 'receivable_days', 'supplier_days')     # assumption keys; inputs['days'] uses the short names

plan_months = plans.plan_months       # one implementation (Task 2)


def q2(x):
    return Decimal(x).quantize(CENT, rounding=ROUND_HALF_UP)


def _s(x):
    return None if x is None else str(q2(x))


def _problem(level, code, text):
    return {'level': level, 'code': code, 'text': text}


def _shift(y, m, k):
    idx = y * 12 + (m - 1) + k
    yy, mm = divmod(idx, 12)
    return yy, mm + 1


def _window(plan):
    """The 12 months ending at the base month, oldest first."""
    return [_shift(plan.base_year, plan.base_month, k) for k in range(-11, 1)]


def _last_day(y, m):
    return date(y, m, calendar.monthrange(y, m)[1])


# ── base P&L (ruling P1) ─────────────────────────────────────────────────────────────────────────

def _base_pl(plan, window, grids, problems):
    """{'company': {line: [12]}, '<branch id>': {line: [12]}} over the component IS lines. The company row
    is the Official-view figure (grid line + its reconciliation slice) less the sum of the branch rows."""
    lines = [ln['code'] for ln in grids[plan.base_year]['lines'] if ln['kind'] == 'is' and not ln['is_total']]
    years = sorted({y for y, _ in window})
    idx = {k: i for i, k in enumerate(window)}
    branch_sums = defaultdict(lambda: defaultdict(lambda: [ZERO] * 12))
    for r in (ActualMonth.objects.filter(year__in=years, branch__isnull=False, line__kind='is',
                                         line__is_total=False)
              .values('branch_id', 'year', 'month', 'line__code').annotate(t=Sum('amount'))):
        i = idx.get((r['year'], r['month']))
        if i is not None:
            branch_sums[r['branch_id']][r['line__code']][i] += Decimal(r['t'])

    def grid_value(y, code, m):
        ln = next((x for x in grids[y]['lines'] if x['code'] == code), None)
        v = None if ln is None else ln['values'][m - 1]
        rec = next((x for x in grids[y].get('reconciliation', []) if x['code'] == code), None)
        r = None if rec is None else rec['values'][m - 1]
        return None if v is None else Decimal(v) + (Decimal(r) if r is not None else ZERO), v

    company, missing = {}, []
    for code in lines:
        vals = []
        for i, (y, m) in enumerate(window):
            full, raw = grid_value(y, code, m)
            if code == 'net_sales' and raw is None:
                missing.append(f'{y}-{m:02d}')
            others = sum((b[code][i] for b in branch_sums.values() if code in b), ZERO)
            vals.append(_s((full if full is not None else ZERO) - others))
        company[code] = vals
    if missing:
        problems.append(_problem('blocks_all', 'base_month_missing',
                                 'لا توجد أرقام فعلية لأشهر الأساس: ' + '، '.join(missing)))
    nocost = [(y, m) for (y, m) in window if m in set(grids.get(y, {}).get('cost_missing_months') or [])]
    if nocost:   # FRD-1: the base cost of sales is 0 there, so the base margin is overstated
        problems.append(_problem('warn', 'base_cost_missing',
                                 'تكلفة المبيعات من سوفتيك لم تُزامن بعد لأشهر الأساس: ' + _fmt_months(nocost)))
    out = {'company': company}
    for bid in sorted(branch_sums):
        out[str(bid)] = {code: [_s(v) for v in branch_sums[bid].get(code, [ZERO] * 12)] for code in lines}
    return out


def _fmt_months(months):
    return '، '.join(f'{y}-{m:02d}' for y, m in months)


def _part_year(base_pl, window, problems):
    """(base_estimates, closed_branches) for the branches that opened or closed inside the 12 base months.

    Opened = zero sales in the first month(s) of the window and sales in every month after: with at least
    MIN_TRADED_MONTHS traded months each empty month is filled, for every line, with the branch's average over the
    months it traded (the projection's "same month last year" only; `base_pl` stays actual). Closed = zero sales
    in every month from some month to the last: no estimate, the plan is zero. A zero month in the middle is
    neither (its own notice). Each case is one `info` problem.

    Ruling L: a closure needs confirmation — the branch record says closed (BranchHistory.closed on or before the
    base month, or the branch kind is closed) or there are at least MIN_CLOSED_ZERO_MONTHS trailing zero months. A
    single trailing zero month (a late sync, a temporary closure) is a `warn` problem and the branch is projected
    as it is."""
    estimates, closed, found = {}, [], []
    ids = [int(k) for k in base_pl if k != 'company']
    base_end = date(window[-1][0], window[-1][1], calendar.monthrange(*window[-1])[1])
    confirmed = set(Branch.objects.filter(pk__in=ids).filter(
        Q(kind=Branch.KIND_CLOSED) | Q(bi_history__closed__lte=base_end)).values_list('pk', flat=True))   # one query
    for key, lines in base_pl.items():
        if key == 'company':
            continue
        zero = [Decimal(v) == 0 for v in lines['net_sales']]
        if all(zero) or not any(zero):
            continue
        lead = next(i for i, z in enumerate(zero) if not z)
        tail = next(i for i, z in enumerate(reversed(zero)) if not z)
        gaps = [i for i in range(lead, 12 - tail) if zero[i]]
        if tail and (tail >= MIN_CLOSED_ZERO_MONTHS or int(key) in confirmed):
            closed.append(int(key))
            found.append((int(key), 'closed', [window[i] for i in range(12 - tail, 12)]))
        elif tail:
            found.append((int(key), 'last_zero', [window[11]]))
        elif gaps:
            found.append((int(key), 'gap', [window[i] for i in gaps]))
        elif lead and 12 - lead >= MIN_TRADED_MONTHS:
            traded = 12 - lead
            estimates[key] = {
                code: [_s(sum((Decimal(v) for v in vals[lead:]), ZERO) / traded) if i < lead else _s(ZERO)
                       for i in range(12)]
                for code, vals in lines.items()}
            found.append((int(key), 'annualised', [window[i] for i in range(lead)], traded))
        elif lead:
            found.append((int(key), 'partial', [window[i] for i in range(lead)]))
    if found:
        names = dict(Branch.objects.filter(pk__in=[f[0] for f in found]).values_list('pk', 'name'))
        for bid, kind, months, *rest in sorted(found, key=lambda f: f[0]):
            name = names.get(bid, bid)
            if kind == 'annualised':
                problems.append(_problem(
                    'info', 'branch_annualised',
                    f'الفرع {name} بدأ البيع داخل فترة الأساس: لا مبيعات في الأشهر {_fmt_months(months)}، فحُسبت من '
                    f'متوسط {rest[0]} أشهر عمل فيها (أرقام تقديرية؛ الأرقام الفعلية لم تتغير)'))
            elif kind == 'partial':
                problems.append(_problem(
                    'info', 'branch_partial_year',
                    f'الفرع {name} بلا مبيعات في الأشهر {_fmt_months(months)} من فترة الأساس (فتح داخلها) وعمل أقل من '
                    f'{MIN_TRADED_MONTHS} أشهر: لا تقدير، وخطته تكرر هذه الأشهر الصفرية ما لم تضف افتراضًا'))
            elif kind == 'last_zero':
                problems.append(_problem(
                    'warn', 'branch_last_month_zero',
                    f'الفرع {name} بلا مبيعات في آخر شهر من فترة الأساس ({_fmt_months(months)}) ولم يُسجَّل كمغلق: '
                    'يُحسب كفرع يعمل. إن كان قد أُغلق فعلًا سجّل إغلاقه في «الفروع»، وإن كان الشهر ناقصًا فأعد بناء الأرقام'))
            elif kind == 'closed':
                problems.append(_problem(
                    'info', 'branch_closed_in_base',
                    f'الفرع {name} بلا مبيعات في الأشهر {_fmt_months(months)} حتى نهاية فترة الأساس (أُغلق داخلها): '
                    'خطته صفر في كل الأشهر'))
            else:
                problems.append(_problem(
                    'info', 'branch_gap_month',
                    f'الفرع {name} بلا مبيعات في الشهر {_fmt_months(months)} وسط فترة الأساس: يُسقَط كما هو بلا تقدير'))
    return estimates, [str(b) for b in sorted(closed)]


# ── assumptions and events ───────────────────────────────────────────────────────────────────────

def _assumptions(plan):
    rows = [{'key': a.key, 'line': a.line or '', 'mode': a.mode or '', 'year': a.year, 'month': a.month,
             'branch': a.branch_id, 'value': str(a.value)}
            for a in PlanAssumption.objects.filter(plan=plan)]
    return sorted(rows, key=lambda r: (r['key'], r['line'], r['year'], r['month'],
                                       -1 if r['branch'] is None else r['branch']))


def _event_row(e):
    return {'kind': e.kind, 'year': e.year, 'month': e.month, 'label': e.label, 'branch': e.branch_id,
            'amount': _s(e.amount), 'life_months': e.life_months, 'mature_sales': _s(e.mature_sales),
            'ramp_months': e.ramp_months, 'monthly_cost': _s(e.monthly_cost),
            'margin_pct': None if e.margin_pct is None else str(e.margin_pct)}


# ── facilities (rulings P7 / P8) ─────────────────────────────────────────────────────────────────

class _Bucket:
    """One facility's per-month principal / interest / fees; interest None once any month is unknown."""

    def __init__(self):
        self.m = {}

    def add(self, y, mo, principal=ZERO, interest=ZERO, fees=ZERO):
        p, i, f = self.m.get((y, mo), (ZERO, ZERO, ZERO))
        i = None if (i is None or interest is None) else i + interest
        self.m[(y, mo)] = (p + principal, i, f + fees)

    def rows(self):
        return [[y, mo, _s(p), _s(i), _s(f)] for (y, mo), (p, i, f) in sorted(self.m.items())]

    def principal_between(self, first, last):
        return sum((p for k, (p, _, _) in self.m.items() if first <= k <= last), ZERO)


def _rate_missing(code):
    return _problem('blocks_all', 'facility_rate_missing', f'سعر الفائدة غير متوفر للتسهيل {code}')


def _revolving(f, opening, months_after, rates, annual_fee):
    """Interest-only on a held balance (ruling P8): opening × rate ÷ 1200 every month."""
    b, rate_missing = _Bucket(), False
    for y, mo in months_after:
        day = date(y, mo, min(f.payment_day, calendar.monthrange(y, mo)[1]))
        rate = debt.rate_on(f, day, rates)
        if rate is None:
            rate_missing = True
        b.add(y, mo, ZERO, None if rate is None else q2(opening * rate / Decimal(1200)), annual_fee)
    return b, rate_missing


def _facilities(plan, plan_ms, draw_events, problems):
    by, bm = plan.base_year, plan.base_month
    base_end = _last_day(by, bm)
    span = plan_ms + [_shift(*plan_ms[-1], k) for k in range(1, 13)]
    span_end = _last_day(*span[-1])
    out, register_short, register_long = [], ZERO, ZERO

    register = list(Facility.objects.filter(status='active').order_by('code'))
    active = [f for f in register if debt.in_force(f, by, bm)]
    for f in register:
        if f.start > base_end and (f.closed_on is None or f.closed_on >= f.start):
            problems.append(_problem(
                'info', 'facility_starts_later',
                f'التسهيل {f.code} يبدأ في {f.start:%Y-%m} بعد شهر الأساس: غير مُدرَج في الخطة — '
                'أضفه كحدث «سحب تسهيل» إن أردت إدراجه'))
    latest, latest_at = {}, {}
    for r in (FacilityMonth.objects.filter(facility__in=active, year__lte=by).order_by('year', 'month')):
        if (r.year, r.month) <= (by, bm):
            latest[r.facility_id] = r.drawn_balance            # ascending: the last one wins
            latest_at[r.facility_id] = (r.year, r.month)

    for f in active:
        fee = q2(f.annual_fee_pct * f.limit / Decimal(1200))
        rates = debt._rates(f) if f.rate_type == 'floating' else []
        if f.kind == 'term_loan':
            sched = [r for r in debt.schedule(f, until=span_end) if r.date > base_end]
            b = _Bucket()
            for r in sched:
                b.add(r.date.year, r.date.month, r.principal, r.interest, fee)
            opening = sched[0].opening if sched else ZERO
            rate_missing = any(r.interest is None for r in sched)
            revolving = False
            actual = latest.get(f.id)
            if actual is not None and abs(q2(actual) - q2(opening)) > TOLERANCE:
                problems.append(_problem(
                    'info', 'term_loan_balance_differs',
                    f'رصيد القرض {f.code} الفعلي {q2(actual)} يختلف عن رصيد الجدول {q2(opening)}'))
            short = b.principal_between(_shift(by, bm, 1), _shift(by, bm, 12))
            register_short += short
            register_long += opening - short
        else:
            opening = q2(latest[f.id] if f.id in latest else f.limit)
            if f.id not in latest:
                problems.append(_problem(
                    'info', 'facility_balance_assumed',
                    f'لا يوجد رصيد مسجّل للتسهيل {f.code}: استُخدم حدّه {opening} كرصيد افتتاحي'))
            elif latest_at[f.id] != (by, bm):
                problems.append(_problem(
                    'info', 'facility_balance_assumed',
                    f'رصيد التسهيل {f.code} المستخدم {opening} هو رصيد شهر {latest_at[f.id][0]}-{latest_at[f.id][1]:02d} '
                    'وليس شهر الأساس'))
            b, rate_missing = _revolving(f, opening, span, rates, fee)
            revolving = True
            register_short += opening
        if rate_missing:
            problems.append(_rate_missing(f.code))
        out.append({'code': f.code, 'planned': False, 'revolving': revolving, 'opening': _s(opening),
                    'draws': [], 'rows': b.rows(), 'limit': _s(f.limit),
                    'covenants': {'dscr_min': _s(f.dscr_min), 'debt_ebitda_max': _s(f.debt_ebitda_max),
                                  'utilisation_max_pct': _s(f.utilisation_max_pct)}})

    for n, e in enumerate(draw_events, start=1):
        code = f'planned-{e.year}{e.month:02d}-{n}'
        amount = q2(e.amount)
        b, rate_missing, revolving = _Bucket(), False, e.fac_kind != 'term_loan'
        if not revolving:
            fac = Facility(code=code, kind=e.fac_kind, principal=amount, limit=amount, rate_type='fixed',
                           fixed_rate=e.rate_pct, start=date(e.year, e.month, 1), tenor_months=e.tenor_months,
                           grace_months=e.grace_months, repayment=e.repayment, payment_day=1)
            for r in debt.schedule(fac, until=span_end):
                b.add(r.date.year, r.date.month, r.principal, r.interest)
                rate_missing = rate_missing or r.interest is None
        else:
            fac = Facility(code=code, kind=e.fac_kind, principal=amount, limit=amount, rate_type='fixed',
                           fixed_rate=e.rate_pct, start=date(e.year, e.month, 1), payment_day=1)
            b, rate_missing = _revolving(fac, amount, [k for k in span if k > (e.year, e.month)], [], ZERO)
        if e.upfront_fee:
            b.add(e.year, e.month, ZERO, ZERO, q2(e.upfront_fee))
        if rate_missing:
            problems.append(_rate_missing(code))
        out.append({'code': code, 'planned': True, 'revolving': revolving, 'opening': _s(ZERO),
                    'draws': [[e.year, e.month, _s(amount)]], 'rows': b.rows(), 'limit': _s(amount),
                    'covenants': dict(DEFAULT_COVENANTS)})
    return out, {'short': _s(register_short), 'long': _s(register_long)}


# ── opening balance sheet, days, history ─────────────────────────────────────────────────────────

def _labels():
    """{line code: Arabic name} for every BiLine, so user-facing texts never show a raw code."""
    return dict(BiLine.objects.values_list('code', 'label_ar'))


def _opening(plan, problems, labels):
    st = plan_assumptions.opening_status(plan)
    if st['balanced']:
        return {o.line.code: _s(o.amount) for o in PlanOpening.objects.filter(plan=plan).select_related('line')}
    if st['missing']:
        text = 'الميزانية الافتتاحية غير مكتملة — بنود ناقصة: ' + '، '.join(labels.get(c, c) for c in st['missing'])
    else:
        text = f'الميزانية الافتتاحية غير متوازنة — الفرق {q2(st["difference"])}'
    problems.append(_problem('blocks_balance', 'opening_incomplete', text))
    return None


def _days(plan, plan_ms, assumptions, grids, problems):
    key_labels = dict(PlanAssumption.KEY_CHOICES)
    row = working_capital.year_rows(plan.base_year, grids=grids)['months'][plan.base_month - 1]
    out = {}
    for key in DAYS_KEYS:
        v, short = row[key], key[:-5]                 # the engine's contract: stock / receivable / supplier
        out[short] = None if v is None else str(v)
        if v is None and any(plan_assumptions.resolve(assumptions, key, y, m) is None for y, m in plan_ms):
            problems.append(_problem('blocks_balance', 'days_missing',
                                     f'أيام الأساس غير متوفرة ولا يوجد افتراض بديل: {key_labels.get(key, key)}'))
    return out


def _history(window, grids):
    def series(code):
        return ratios._series(grids, code)

    net, fin, tax, dep = (series(c) for c in ('net_profit', 'financing_expenses', 'income_tax', 'depreciation'))
    ebitda = []
    for k in window:
        parts = (net.get(k), fin.get(k), tax.get(k), dep.get(k))
        ebitda.append(None if any(p is None for p in parts) else _s(sum(parts, ZERO)))
    svc = ratios.monthly_service(window)
    return {'ebitda': ebitda, 'depreciation': [_s(dep.get(k)) for k in window],
            'interest': [_s(svc[k]['interest']) for k in window],
            'principal': [_s(svc[k]['principal']) for k in window]}


# ── build ────────────────────────────────────────────────────────────────────────────────────────

def build(plan):
    """(inputs, problems). Never raises on missing data: a gap becomes a problem."""
    problems = []
    plan_ms = plan_months(plan)
    window = _window(plan)
    grids = {y: grid.year_grid(y, view='official') for y in (plan.base_year - 1, plan.base_year)}
    assumptions = _assumptions(plan)
    events_qs = list(PlanEvent.objects.filter(plan=plan).order_by('year', 'month', 'id'))
    draws = [e for e in events_qs if e.kind == 'facility_draw']
    events = sorted((_event_row(e) for e in events_qs if e.kind in EVENT_KINDS),
                    key=lambda r: (r['year'], r['month'], r['kind'], r['label'],
                                   -1 if r['branch'] is None else r['branch']))
    facilities, register_debt = _facilities(plan, plan_ms, draws, problems)
    labels = _labels()
    base_pl = _base_pl(plan, window, grids, problems)
    base_estimates, closed_branches = _part_year(base_pl, window, problems)
    inputs = {
        'engine': ENGINE_VERSION,
        'base': [plan.base_year, plan.base_month],
        'months': [list(k) for k in plan_ms],
        'window': [list(k) for k in window],
        'base_pl': base_pl,
        'base_estimates': base_estimates,
        'closed_branches': closed_branches,
        'assumptions': assumptions,
        'events': events,
        'facilities': facilities,
        'opening': _opening(plan, problems, labels),
        'days': _days(plan, plan_ms, assumptions, grids, problems),
        'history': _history(window, grids),
        'register_debt': register_debt,
        'labels': labels,
    }
    return inputs, problems


def inputs_hash(inputs) -> str:
    blob = json.dumps(inputs, sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    return hashlib.sha256(blob.encode('utf-8')).hexdigest()
