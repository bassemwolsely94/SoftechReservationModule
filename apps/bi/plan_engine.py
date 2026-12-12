"""Owner BI S3a — the plan engine: a pure function from the `inputs` dictionary (plan_inputs.build) to the
monthly projection. No database, no clock, no randomness: the same inputs give byte-identical results.
Money is Decimal, quantized to 0.01 (ROUND_HALF_UP) when stored; the previous-year figure the next year grows
from is the stored (rounded) one, so a re-run is identical. Rules P2–P10 of the S3a design, one function each.
The cash flow, balance sheet, ratios and break-even (P11–P15) follow the income statement below. Every balance
line is quantized to 0.01 when computed and the cash flow is the difference of those stored values, so the stored
lines balance exactly; nothing is ever adjusted to make them balance."""
from calendar import monthrange
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from . import actuals
from .plan_assumptions import DEFAULTS, KEY_LABELS, LINE_CODES, PLAN_BALANCE_TOLERANCE, resolve
from .ratios import MISSING, _calc, _div

ENGINE_VERSION = 2
SHIFT_KEYS = ('sales_growth_pct', 'gross_margin_pct', 'inflation_pct', 'expenses_pct', 'stock_days',
              'receivable_days', 'supplier_days', 'rate_pct')       # stress-test shifts (Q5)
CENT = Decimal('0.01')
ZERO = Decimal('0.00')
HUNDRED = Decimal(100)
DEFAULT_LIFE = 60                      # months, a new branch's set-up cost (P6)
DEFAULT_RAMP = 12                      # months, a new branch's ramp to maturity (P9)
YEAR = 12
EXPENSE_LINES = ('general_expenses', 'selling_expenses')    # default: grow with inflation (P4)
TOTAL_LINES = ('gross_profit', 'net_profit')
IS_LINES = ('net_sales', 'cost_of_sales', 'gross_profit', 'other_revenue', 'interest_income', 'capital_gains',
            'general_expenses', 'selling_expenses', 'depreciation', 'operating_expenses', 'financing_expenses',
            'unclassified', 'income_tax', 'net_profit')
DAY_KEYS = ('stock', 'receivable', 'supplier')
TOLERANCE = PLAN_BALANCE_TOLERANCE      # one constant: the opening must balance to what the identity check allows
ONE_DP = Decimal('0.1')
FLAT_LINES = ('other_current_assets', 'other_assets', 'other_liabilities')
CURRENT_ASSETS = ('cash', 'inventory', 'receivables', 'other_current_assets')
CURRENT_LIABILITIES = ('payables', 'short_term_debt', 'other_liabilities')
COMPONENTS = tuple(c for c in IS_LINES if c not in TOTAL_LINES)

TEXT = {
    'sales_growth_pct': 'لا يوجد افتراض نمو: المبيعات كما في الشهر نفسه قبل سنة',
    'gross_margin_pct': 'لا يوجد افتراض هامش: هامش الأساس الفعلي',
    'inflation_pct': 'لا يوجد افتراض تضخم: البند ينمو بنسبة التضخم (صفر)',
    'tax_rate_pct': 'لا يوجد افتراض ضريبة: 22.5٪',
    'line': 'لا يوجد افتراض للبند: كما في الشهر نفسه قبل سنة',
    'line_zero': 'لا يوجد افتراض للبند: صفر',
}
RATE_SHIFT_NOTE = 'صدمة سعر الفائدة تقريبية: الفائدة الإضافية على رصيد أول الشهر ولا تُعاد حسبة الأقساط'
CLAMP_TEXT = 'الإزاحة {key} بلغت الحد الأدنى/الأقصى المسموح فتم تقييدها'


class EngineError(Exception):
    pass


def q2(x):
    return Decimal(x).quantize(CENT, rounding=ROUND_HALF_UP)


def _d(x):
    return ZERO if x is None else Decimal(str(x))


class _Ctx:
    """What every rule group reads: the months, the assumption rows, and what the run reports back."""

    def __init__(self, inputs):
        self.inputs = inputs
        self.months = [tuple(k) for k in inputs['months']]
        self.n = len(self.months)
        self.pos = {k: i for i, k in enumerate(self.months)}
        self.rows = inputs['assumptions']
        self.base_pl = inputs['base_pl']
        self.estimates = inputs.get('base_estimates') or {}      # engine 2: an opened branch's filled months
        self.closed = {str(b) for b in inputs.get('closed_branches') or []}
        self.defaults = {}
        self.notes = []
        self.labels = inputs.get('labels') or {}
        self.index_defaulted = []
        self.shifts = self._parse_shifts(inputs.get('shifts') or {})
        self.clamped = set()

    @staticmethod
    def _parse_shifts(raw):
        out = {}
        for key, value in raw.items():
            if key not in SHIFT_KEYS:
                raise EngineError(f'مفتاح إزاحة غير معروف: {key}')
            try:
                out[key] = Decimal(str(value))
            except InvalidOperation:
                raise EngineError(f'قيمة الإزاحة {key} غير صالحة') from None
        return out

    def shift(self, key):
        return self.shifts.get(key, ZERO)

    def clamp(self, key, value, low=None, high=None):
        """A shifted value kept inside its range; the clamp is reported once per key."""
        bounded = value if low is None else max(low, value)
        bounded = bounded if high is None else min(high, bounded)
        if bounded != value:
            self.clamped.add(key)
        return bounded

    def label(self, code):
        return self.labels.get(code) or code

    def default(self, key, line=''):
        self.defaults.setdefault((key, line), TEXT[key if key != 'line' or line != 'capital_gains' else 'line_zero'])

    def base(self, unit, line):
        est = self.estimates.get(unit, {}).get(line)
        base = [_d(v) for v in self.base_pl.get(unit, {}).get(line, [ZERO] * 12)]
        return base if est is None else [b + _d(e) for b, e in zip(base, est)]


# ── units ────────────────────────────────────────────────────────────────────────────────────────

def _units(ctx):
    """[{'key', 'bid', 'open', 'close', 'event'}]: company first, then branches by id, then new branches."""
    ev = ctx.inputs['events']
    closes = {}
    for e in ev:
        if e['kind'] == 'branch_close' and e['branch'] is not None:
            closes[str(e['branch'])] = ctx.pos.get((e['year'], e['month']))
    for key in ctx.closed:                 # closed inside the base year: zero from the first plan month
        if key in ctx.base_pl:
            closes[key] = 0
    out = [{'key': 'company', 'bid': None, 'open': None, 'close': None, 'event': None}]
    for key in sorted((k for k in ctx.base_pl if k != 'company'), key=int):
        out.append({'key': key, 'bid': int(key), 'open': None, 'close': closes.get(key), 'event': None})
    for i, e in enumerate(ev):
        if e['kind'] == 'branch_open':
            out.append({'key': f'new:{i}', 'bid': None, 'open': ctx.pos.get((e['year'], e['month'])),
                        'close': None, 'event': e})
    return out


# ── P3 / P5: the inflation index ─────────────────────────────────────────────────────────────────

def _inflation(ctx, y, m):
    """(entered value or None, row). Use `_inflation_pct` for the figure a rule applies."""
    row = resolve(ctx.rows, 'inflation_pct', y, m)
    return None if row is None else _d(row['value']), row


def _inflation_pct(ctx, v):
    """The inflation a rule applies: the entered value, else the default, plus the stress-test shift."""
    return (DEFAULTS['inflation_pct'] if v is None else v) + ctx.shift('inflation_pct')


def _inflation_index(ctx):
    """1 in the first plan calendar year, × (1 + inflation/100) at each later January."""
    idx, cur, first_year, defaulted = [], Decimal(1), ctx.months[0][0], False
    ctx.index_defaulted = []
    for y, m in ctx.months:
        if m == 1 and y > first_year:
            v, _ = _inflation(ctx, y, 1)
            defaulted = defaulted or v is None
            cur = cur * (1 + _inflation_pct(ctx, v) / HUNDRED)
        idx.append(cur)
        ctx.index_defaulted.append(defaulted)
    return idx


# ── P2 / P9: sales ───────────────────────────────────────────────────────────────────────────────

def _grown(ctx, unit, series, t, y, m):
    """prev × (1 + g/100), prev = the same unit 12 months earlier (series = 12 base months + plan months)."""
    prev = series[t]
    row = resolve(ctx.rows, 'sales_growth_pct', y, m, branch=unit['bid'])
    if row is None:
        if prev != 0:
            ctx.default('sales_growth_pct')
        g = DEFAULTS['sales_growth_pct']
    else:
        g = _d(row['value'])
    if ctx.shift('sales_growth_pct') != 0:
        g = ctx.clamp('sales_growth_pct', g + ctx.shift('sales_growth_pct'), low=-HUNDRED)
    return q2(prev * (1 + g / HUNDRED))


def _ramp(ctx, unit):
    """The ramp length of a new branch: its own, else 12 months (P9), and the default is reported."""
    e = unit['event']
    if e['ramp_months']:
        return e['ramp_months']
    label = e['label'] or unit['key']
    ctx.defaults.setdefault(('ramp_months', label),
                            f'مدة النمو غير محددة للفرع الجديد «{label}»: الافتراضي {DEFAULT_RAMP} شهرًا')
    return DEFAULT_RAMP


def _new_branch_month(ctx, unit, series, t, y, m, ramp):
    """Month k of a new branch's life (k = 1 in its opening month): the ramp to the mature level, then flat while the
    month a year earlier was still before the mature level, then that month's own stored value grown (P9)."""
    k = t - unit['open'] + 1
    mature = _d(unit['event']['mature_sales'])
    if k <= ramp:
        return q2(mature * k / ramp)
    if k - YEAR < ramp:
        return q2(mature)
    return _grown(ctx, unit, series, t, y, m)


def _sales(ctx, unit):
    series = ctx.base(unit['key'], 'net_sales')
    ramp = _ramp(ctx, unit) if unit['event'] is not None else None
    for t, (y, m) in enumerate(ctx.months):
        closed = unit['close'] is not None and t >= unit['close']
        if unit['event'] is not None:
            if unit['open'] is None or t < unit['open']:
                v = ZERO
            else:
                v = _new_branch_month(ctx, unit, series, t, y, m, ramp)
        else:
            v = ZERO if closed else _grown(ctx, unit, series, t, y, m)
        series.append(v)
    return series


# ── P4: cost of sales ────────────────────────────────────────────────────────────────────────────

def _company_base_factor(ctx):
    """Cost ÷ sales over the whole base window, all units; None when there were no sales."""
    sales = sum((sum(ctx.base(u, 'net_sales'), ZERO) for u in ctx.base_pl), ZERO)
    cost = sum((sum(ctx.base(u, 'cost_of_sales'), ZERO) for u in ctx.base_pl), ZERO)
    return None if sales == 0 else cost / sales


def _own_factor(ctx, unit, company_factor):
    if unit['event'] is not None:
        return None
    sales = sum(ctx.base(unit['key'], 'net_sales'), ZERO)
    if sales == 0:
        return company_factor
    return sum(ctx.base(unit['key'], 'cost_of_sales'), ZERO) / sales


def _cost(ctx, unit, sales):
    company_factor = _company_base_factor(ctx)
    own = _own_factor(ctx, unit, company_factor)
    out = []
    for t, (y, m) in enumerate(ctx.months):
        s = sales[12 + t]
        if unit['event'] is not None and unit['event']['margin_pct'] is not None:
            out.append(q2(s * (1 - _d(unit['event']['margin_pct']) / HUNDRED)))
            continue
        row = resolve(ctx.rows, 'gross_margin_pct', y, m, branch=unit['bid'])
        if row is not None:
            factor = 1 - _d(row['value']) / HUNDRED
        else:
            factor = own if own is not None else company_factor
            if factor is None:
                factor = Decimal(1)
                if s != 0:
                    ctx.notes.append('لا توجد مبيعات في فترة الأساس ولا افتراض هامش: التكلفة = المبيعات')
            if s != 0:
                ctx.default('gross_margin_pct')
        if ctx.shift('gross_margin_pct') != 0:       # margin = 1 − factor: shift the margin, clamp, convert back
            margin = ctx.clamp('gross_margin_pct', (1 - factor) * HUNDRED + ctx.shift('gross_margin_pct'),
                               low=ZERO, high=HUNDRED)
            factor = 1 - margin / HUNDRED
        out.append(q2(s * factor))
    return out


# ── P5 / P9: planned lines ───────────────────────────────────────────────────────────────────────

def _default_line(ctx, code, prev, y, m):
    if code in EXPENSE_LINES:
        v, _ = _inflation(ctx, y, m)
        if v is None:
            if prev != 0:
                ctx.default('inflation_pct', code)
        return prev * (1 + _inflation_pct(ctx, v) / HUNDRED)
    if code == 'capital_gains':
        if prev != 0:
            ctx.default('line', code)
        return ZERO
    if prev != 0:
        ctx.default('line', code)
    return prev


def _used_index(ctx, t):
    """A figure was multiplied by the inflation index: when that index used the default, say so."""
    if ctx.index_defaulted and ctx.index_defaulted[t]:
        ctx.default('inflation_pct')


def _line_value(ctx, unit, code, series, sales_t, t, y, m, index):
    prev = series[t]
    row = resolve(ctx.rows, 'line', y, m, line=code, branch=unit['bid'])
    if row is None:
        return _default_line(ctx, code, prev, y, m)
    value = _d(row['value'])
    if row['mode'] == 'growth':
        return prev * (1 + value / HUNDRED)
    if row['mode'] == 'pct_sales':
        return sales_t * value / HUNDRED
    if row['mode'] == 'fixed_branch':
        if unit['key'] == 'company':
            left = sum(ctx.base('company', code), ZERO)
            if left != 0:
                ctx.notes.append(f'البند {ctx.label(code)}: «ثابت لكل فرع» لا يُطبَّق على مستوى الشركة — '
                                 f'مبلغ {q2(left)} سنويًا من أساس الشركة غير مُدرَج في الخطة')
            return ZERO
        if sales_t <= 0:                       # per LIVE branch (P5): a closed branch or one without sales gets 0
            return ZERO
        _used_index(ctx, t)
        return value * index[t]
    raise EngineError(f'طريقة بند غير معروفة: {row["mode"]}')


def _expense_shift(ctx, code, value):
    """expenses_pct scales the final general / selling expense figure of a month; `prev` is never shifted."""
    pct = ctx.shift('expenses_pct')
    if code not in EXPENSE_LINES or pct == 0:
        return value
    return q2(value * (1 + pct / HUNDRED))


def _lines(ctx, unit, sales, index):
    """{code: [plan values]} for the five planned lines, plus a new branch's running cost (rule 4)."""
    out = {}
    for code in LINE_CODES:
        series = ctx.base(unit['key'], code)      # what `prev` reads: never includes the running cost
        stored = []
        for t, (y, m) in enumerate(ctx.months):
            running = ZERO
            if unit['event'] is not None and (unit['open'] is None or t < unit['open']):
                v = ZERO
            elif unit['close'] is not None and t >= unit['close']:
                v = ZERO
            else:
                v = _line_value(ctx, unit, code, series, sales[12 + t], t, y, m, index)
                if unit['event'] is not None and code == 'general_expenses':
                    running = _d(unit['event']['monthly_cost']) * index[t]
                    _used_index(ctx, t)
            series.append(q2(v))
            stored.append(_expense_shift(ctx, code, q2(v + running)))
        out[code] = stored
    return out


# ── P6: depreciation (company level) ─────────────────────────────────────────────────────────────

def _spread(amount, life, start, n):
    """amount ÷ life from month index `start` for `life` months; the last month takes the rounding."""
    out = [ZERO] * n
    each = q2(amount / life)
    for k in range(life):
        t = start + k
        if 0 <= t < n:
            out[t] = amount - each * (life - 1) if k == life - 1 else each
    return out


def _depreciation(ctx):
    existing = sum((sum(ctx.base(u, 'depreciation'), ZERO) for u in ctx.base_pl), ZERO) / 12
    opening = ctx.inputs['opening']
    remaining = None
    if opening is None:
        ctx.notes.append('الميزانية الافتتاحية غير متوفرة: إهلاك الأصول القائمة بلا سقف')
    else:
        remaining = _d(opening['fixed_assets_net'])
    dep = []
    for _ in range(ctx.n):
        v = q2(existing)
        if remaining is not None:
            v = max(ZERO, min(v, remaining))
            remaining -= v
        dep.append(v)
    for e in ctx.inputs['events']:
        amount = _d(e['amount'])
        if e['kind'] not in ('capex', 'branch_open') or amount <= 0:
            continue
        t0 = ctx.pos.get((e['year'], e['month']))
        if t0 is None:
            continue
        life = e['life_months'] or DEFAULT_LIFE
        for t, v in enumerate(_spread(amount, life, t0 + 1, ctx.n)):
            dep[t] += v
    return [q2(v) for v in dep]


# ── P7: financing (company level) ────────────────────────────────────────────────────────────────

def _financing(ctx):
    out = [ZERO] * ctx.n
    for f in ctx.inputs['facilities']:
        if ctx.shift('rate_pct') != 0:          # the same shifted path the debt block reads
            for t, step in enumerate(_facility_path(f, ctx.months, ctx.shift('rate_pct'))):
                out[t] += step['extra']
        for y, m, _principal, interest, fees in f['rows']:
            t = ctx.pos.get((y, m))
            if t is None:
                continue
            if interest is None:
                raise EngineError(f'فائدة التسهيل {f["code"]} غير متوفرة')
            out[t] += _d(interest) + _d(fees)
    return [q2(v) for v in out]


# ── rule 7: lines the plan does not project ──────────────────────────────────────────────────────

def _left_out(ctx):
    for code, name in (('operating_expenses', 'operating_expenses'), ('unclassified', 'unclassified')):
        total = sum((sum(ctx.base(u, code), ZERO) for u in ctx.base_pl), ZERO)
        if total != 0:
            ctx.notes.append(f'البند {ctx.label(name)} لا يُسقَط في الخطة: مبلغ {q2(total)} في فترة الأساس غير مُدرَج')


# ── P10 and totals ───────────────────────────────────────────────────────────────────────────────

def _unit_lines(sales, cost, lines, extra=None):
    """Component lines of one unit as {code: [N Decimal]}; `extra` fills depreciation etc. (company only)."""
    n = len(sales) - 12
    out = {c: [ZERO] * n for c in COMPONENTS}
    out['net_sales'], out['cost_of_sales'] = sales[12:], cost
    out.update(lines)
    if extra:
        out.update(extra)
    return out


def _with_totals(comp):
    n = len(comp['net_sales'])
    rows = [actuals.with_totals({c: comp[c][t] for c in COMPONENTS}) for t in range(n)]
    out = dict(comp)
    for c in TOTAL_LINES:
        out[c] = [q2(r[c]) for r in rows]
    return out


def _sum_units(units):
    n = len(units[0]['net_sales'])
    return {c: [sum((u[c][t] for u in units), ZERO) for t in range(n)] for c in COMPONENTS}


def _tax(ctx, company, others):
    """rate × max(0, profit before tax), company-wide; stored on the company unit."""
    pre = _with_totals(_sum_units([company] + others))['net_profit']
    out = []
    for t, (y, m) in enumerate(ctx.months):
        row = resolve(ctx.rows, 'tax_rate_pct', y, m)
        if row is None:
            ctx.default('tax_rate_pct')
        rate = DEFAULTS['tax_rate_pct'] if row is None else _d(row['value'])
        out.append(q2(max(ZERO, pre[t]) * rate / HUNDRED))
    return out


def _strings(lines):
    return {c: [str(q2(v)) for v in lines[c]] for c in IS_LINES}


def _years(ctx, total):
    sums, counts = {}, {}
    for t, (y, _m) in enumerate(ctx.months):
        counts[y] = counts.get(y, 0) + 1
        acc = sums.setdefault(y, {c: ZERO for c in IS_LINES})
        for c in IS_LINES:
            acc[c] += total[c][t]
    years = {str(y): {c: str(q2(v)) for c, v in acc.items()} for y, acc in sorted(sums.items())}
    return years, [str(y) for y in sorted(counts) if counts[y] < 12]


def _income_statement(ctx):
    index = _inflation_index(ctx)
    units, built = _units(ctx), {}
    for u in units:
        sales = _sales(ctx, u)
        built[u['key']] = _unit_lines(sales, _cost(ctx, u, sales), _lines(ctx, u, sales, index))
    others = [built[u['key']] for u in units if u['key'] != 'company']
    company = built['company']
    company.update({'depreciation': _depreciation(ctx), 'financing_expenses': _financing(ctx)})
    company['income_tax'] = _tax(ctx, company, others)
    _left_out(ctx)
    full = {k: _with_totals(v) for k, v in built.items()}
    total = _with_totals(_sum_units(list(built.values())))
    return units, full, total


# ── §6.2a: what locks the balance block ─────────────────────────────────────────────────────────

def _days_series(ctx, key):
    """The days figure for each plan month (company assumption, else the base-month actual), or None."""
    out = []
    for y, m in ctx.months:
        row = resolve(ctx.rows, f'{key}_days', y, m)
        v = row['value'] if row is not None else ctx.inputs['days'].get(key)
        if v is None:
            return None                        # missing stays missing: a shift never unlocks the balance sheet
        v = Decimal(str(v))
        if ctx.shift(f'{key}_days') != 0:
            v = ctx.clamp(f'{key}_days', v + ctx.shift(f'{key}_days'), low=ZERO)
        out.append(v)
    return out


def _note_base_days(ctx):
    """P4: a day figure that came from the base month (no assumption for some plan month) is listed."""
    for k in DAY_KEYS:
        v = ctx.inputs['days'].get(k)
        if v is not None and any(resolve(ctx.rows, f'{k}_days', y, m) is None for y, m in ctx.months):
            ctx.defaults.setdefault((f'{k}_days', ''),
                                    f'لا يوجد افتراض {KEY_LABELS[f"{k}_days"]}: يُستخدم رقم شهر الأساس '
                                    f'{Decimal(str(v)).quantize(ONE_DP, rounding=ROUND_HALF_UP)}')


def _locks(ctx):
    locked, days = [], {}
    if ctx.inputs['opening'] is None:
        locked.append('opening_incomplete')
    for k in DAY_KEYS:
        days[k] = _days_series(ctx, k)
    if any(v is None for v in days.values()):
        locked.append('days_missing')
    return locked, days


# ── P11: balances from days ──────────────────────────────────────────────────────────────────────

def _stored(total, line):
    return [q2(v) for v in total[line]]


def _with_base(ctx, total, line):
    """The company series of a line: the 12 base months (all units) then the plan months."""
    base = [sum((ctx.base(u, line)[i] for u in ctx.base_pl), ZERO) for i in range(12)]
    return base + _stored(total, line)


def _working_capital(ctx, total, days):
    months = [tuple(k) for k in ctx.inputs['window']] + ctx.months
    span = [monthrange(y, m)[1] for y, m in months]
    cost, sales = _with_base(ctx, total, 'cost_of_sales'), _with_base(ctx, total, 'net_sales')

    def one(series, key):
        out = []
        for t in range(ctx.n):
            i = 12 + t
            out.append(q2(days[key][t] * sum(series[i - 2:i + 1], ZERO) / sum(span[i - 2:i + 1])))
        return out
    return {'inventory': one(cost, 'stock'), 'receivables': one(sales, 'receivable'),
            'payables': one(cost, 'supplier')}


# ── P11: debt ────────────────────────────────────────────────────────────────────────────────────

def _next_months(last, count):
    out, (y, m) = [], last
    for _ in range(count):
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        out.append((y, m))
    return out


def _facility_path(f, keys, rate_shift=ZERO):
    """Month by month: balance after the draw and the (capped) principal paid. The balance never goes below 0.
    A rate shock adds rate ÷ 100 ÷ 12 × the balance BEFORE the month's draw and repayment to the month's interest
    (never taking it below 0); 'extra' is what it added. The principal path is unchanged (Q6, approximate)."""
    rows = {(r[0], r[1]): r for r in f['rows']}
    draws = {}
    for y, m, amount in f['draws']:
        draws[(y, m)] = draws.get((y, m), ZERO) + q2(_d(amount))
    bal, path = q2(_d(f['opening'])), []
    for k in keys:
        before = bal
        drawn = draws.get(k, ZERO)
        bal += drawn
        due = q2(_d(rows[k][2])) if k in rows else ZERO
        paid = max(ZERO, min(due, bal))
        bal -= paid
        interest = _d(rows[k][3]) if k in rows else ZERO
        extra = ZERO
        if rate_shift != 0:
            extra = max(q2(rate_shift / HUNDRED / YEAR * before), -interest)
            interest += extra
        path.append({'bal': bal, 'drawn': drawn, 'paid': paid, 'interest': interest, 'extra': extra})
    return path


def _other_debt(ctx, op):
    """Opening debt the register does not explain, held flat (P11)."""
    reg = ctx.inputs['register_debt']
    other = {'short': op['short_term_debt'] - q2(_d(reg['short'])), 'long': op['long_term_debt'] - q2(_d(reg['long']))}
    for part, label in (('short', 'القصير'), ('long', 'الطويل')):
        v = other[part]
        if v > 0:
            ctx.notes.append(f'دين {label} الأجل في الميزانية الافتتاحية لا يفسّره دفتر التسهيلات بمبلغ {v}: يبقى ثابتًا')
        elif v < 0:
            ctx.notes.append(f'دفتر التسهيلات يحمل دينًا {label} الأجل أكثر من الميزانية الافتتاحية بمبلغ {v}: يبقى الفرق ثابتًا')
    return other


def _started(f, key):
    """A planned draw exists (counts its limit, has its covenants checked) from its first draw month; a register
    facility always."""
    if f['draws']:
        return key >= min((y, m) for y, m, _a in f['draws'])
    return not f['planned']


def _debt(ctx, op):
    other = _other_debt(ctx, op)
    keys = ctx.months + _next_months(ctx.months[-1], 12)
    paths = [(f, _facility_path(f, keys, ctx.shift('rate_pct'))) for f in ctx.inputs['facilities']]
    out = {c: [ZERO] * ctx.n for c in ('short', 'long', 'draws', 'repay', 'interest', 'fac_balance', 'fac_limit')}
    out['started'] = [[] for _ in range(ctx.n)]
    for t in range(ctx.n):
        out['short'][t], out['long'][t] = other['short'], other['long']
        for f, path in paths:
            if _started(f, keys[t]):
                out['started'][t].append(f)
                limit = _d(f.get('limit'))
                if limit > 0:                      # no usable limit: left out of both utilisation totals
                    out['fac_limit'][t] += limit
                    out['fac_balance'][t] += path[t]['bal']
            bal = path[t]['bal']
            due = sum((x['paid'] for x in path[t + 1:t + 13]), ZERO)
            short = bal if f['revolving'] else min(bal, due)       # never more than the balance itself
            out['short'][t] += short
            out['long'][t] += bal - short
            out['draws'][t] += path[t]['drawn']
            out['repay'][t] += path[t]['paid']
            out['interest'][t] += path[t]['interest']
    return out


# ── fixed assets, equity, cash flow ──────────────────────────────────────────────────────────────

def _capex(ctx):
    """Capex events and a new branch's set-up cost, in the month they are spent."""
    out = [ZERO] * ctx.n
    for e in ctx.inputs['events']:
        amount = _d(e['amount'])
        t = ctx.pos.get((e['year'], e['month']))
        if e['kind'] in ('capex', 'branch_open') and amount > 0 and t is not None:
            out[t] += q2(amount)
    return out


def _fixed_assets(opening, capex, depreciation):
    out, cur = [], opening
    for c, d in zip(capex, depreciation):
        cur = q2(cur + c - d)
        out.append(cur)
    return out


def _drawings(ctx):
    """Owner drawings per plan month (company level, EGP a month); no row = 0 and no default note."""
    out = []
    for y, m in ctx.months:
        row = resolve(ctx.rows, 'owner_drawings', y, m)
        out.append(ZERO if row is None else q2(_d(row['value'])))
    return out


def _equity(opening, net_profit, drawings):
    out, cur = [], opening
    for p, w in zip(net_profit, drawings):
        cur = q2(cur + p - w)
        out.append(cur)
    return out


def _changes(series, first):
    return [v - prev for v, prev in zip(series, [first] + series[:-1])]


def _cash_flow(ctx, op, st, wc, capex, debt, drawings):
    d_inv = _changes(wc['inventory'], op['inventory'])
    d_rec = _changes(wc['receivables'], op['receivables'])
    d_pay = _changes(wc['payables'], op['payables'])
    cf = {'net_profit': st['net_profit'], 'depreciation': st['depreciation'], 'change_inventory': d_inv,
          'change_receivables': d_rec, 'change_payables': d_pay, 'capex': capex, 'draws': debt['draws'],
          'repayments': debt['repay'], 'drawings': drawings, 'net_cash_flow': [], 'cash_open': [], 'cash_close': []}
    cash = op['cash']
    for t in range(ctx.n):
        net = (st['net_profit'][t] + st['depreciation'][t] - d_inv[t] - d_rec[t] + d_pay[t] - capex[t]
               + debt['draws'][t] - debt['repay'][t] - drawings[t])
        cf['cash_open'].append(cash)
        cash = q2(cash + net)
        cf['net_cash_flow'].append(net)
        cf['cash_close'].append(cash)
    return cf


def _check_identity(ctx, balance):
    for t, (y, m) in enumerate(ctx.months):
        assets = sum((balance[c][t] for c in ('cash', 'inventory', 'receivables', 'other_current_assets',
                                              'fixed_assets_net', 'other_assets')), ZERO)
        other = sum((balance[c][t] for c in ('payables', 'short_term_debt', 'long_term_debt', 'other_liabilities',
                                             'equity')), ZERO)
        if abs(assets - other) > TOLERANCE:
            raise EngineError(f'الميزانية لا تتوازن في {y}-{m:02d}: الفرق {q2(assets - other)}')


def _balance_block(ctx, total, days):
    """(balance, cash_flow, debt) as Decimal lists; raises EngineError when a month does not balance."""
    op = {k: q2(_d(v)) for k, v in ctx.inputs['opening'].items()}
    st = {c: _stored(total, c) for c in ('net_profit', 'depreciation')}
    wc, debt, capex = _working_capital(ctx, total, days), _debt(ctx, op), _capex(ctx)
    drawings = _drawings(ctx)
    cf = _cash_flow(ctx, op, st, wc, capex, debt, drawings)
    balance = {'cash': cf['cash_close'], 'inventory': wc['inventory'], 'receivables': wc['receivables'],
               'payables': wc['payables'], 'short_term_debt': debt['short'], 'long_term_debt': debt['long'],
               'fixed_assets_net': _fixed_assets(op['fixed_assets_net'], capex, st['depreciation']),
               'equity': _equity(op['equity'], st['net_profit'], drawings)}
    for c in FLAT_LINES:
        balance[c] = [op[c]] * ctx.n
    _check_identity(ctx, balance)
    return balance, cf, debt


# ── P15: ratios ──────────────────────────────────────────────────────────────────────────────────

def _ttm(history, plan, i):
    """Plan month i (0-based): the last 11 − i history entries then plan months; None if any is unknown."""
    window = list(history[i + 1:]) + plan[max(0, i - 11):i + 1]
    if any(v is None for v in window):
        return None
    return sum((_d(v) for v in window), ZERO)


def _ratio_json(r):
    return {'value': None if r.value is None else str(r.value), 'reason': r.reason}


def _s(v):
    return None if v is None else str(q2(v))


def _covenants_checked(ctx):
    """False when a facility has no covenants (a stored engine-1 run): nothing is checked then."""
    return all(isinstance(f.get('covenants'), dict) for f in ctx.inputs['facilities'])


def _breaches(started, dscr, lev, util):
    """Covenant breaches of one month, by facility code then ratio. Each argument is (Ratio, exact quotient); the
    EXACT quotient is compared (as ratios.py does), the rounded value is shown. DSCR and debt/EBITDA are company
    figures checked against every started facility's own limit; utilisation too (total balances ÷ total limits)."""
    out = []
    for f in sorted(started, key=lambda f: f['code']):
        for name, (ratio, exact), key, worse in (('debt_ebitda', lev, 'debt_ebitda_max', lambda x, c: x > c),
                                                  ('dscr', dscr, 'dscr_min', lambda x, c: x < c),
                                                  ('utilisation', util, 'utilisation_max_pct', lambda x, c: x > c)):
            limit = f['covenants'].get(key)
            if exact is not None and limit is not None and worse(exact, _d(limit)):
                out.append({'facility': f['code'], 'ratio': name, 'value': str(ratio.value), 'limit': str(q2(_d(limit)))})
    return sorted(out, key=lambda b: (b['facility'], b['ratio']))


def _ratios(ctx, total, days, balance, cf, debt):
    hist = ctx.inputs['history']
    fin, tax = _stored(total, 'financing_expenses'), _stored(total, 'income_tax')
    ebitda = [cf['net_profit'][t] + fin[t] + tax[t] + cf['depreciation'][t] for t in range(ctx.n)]
    has_facility = bool(ctx.inputs['facilities'])
    checked = _covenants_checked(ctx)
    none = (MISSING, None)
    out = []
    for t in range(ctx.n):
        eb = _ttm(hist['ebitda'], ebitda, t)
        dep = _ttm(hist['depreciation'], cf['depreciation'], t)
        interest = _ttm(hist['interest'], debt['interest'], t)
        principal = _ttm(hist['principal'], debt['repay'], t)
        service = None if interest is None or principal is None else interest + principal
        total_debt = balance['short_term_debt'][t] + balance['long_term_debt'][t]
        if has_facility:
            dscr = _calc(eb, service, earnings_num=True)
            cover = _div(None if eb is None or dep is None else eb - dep, interest, earnings_num=True)
            lev = _calc(total_debt, eb)
        else:
            dscr, lev, cover = none, none, MISSING
        limit_total = debt['fac_limit'][t]
        util = _calc(debt['fac_balance'][t] * HUNDRED, limit_total) if limit_total > 0 else none
        breaches = _breaches(debt['started'][t], dscr, lev, util) if checked else []
        assets = sum((balance[c][t] for c in CURRENT_ASSETS), ZERO)
        liabilities = sum((balance[c][t] for c in CURRENT_LIABILITIES), ZERO)
        used = {k: days[k][t].quantize(ONE_DP, rounding=ROUND_HALF_UP) for k in DAY_KEYS}
        out.append({'ebitda_ttm': _s(eb), 'debt_service_ttm': _s(service), 'interest_ttm': _s(interest),
                    'debt': str(total_debt), 'dscr': _ratio_json(dscr[0]), 'interest_cover': _ratio_json(cover),
                    'debt_ebitda': _ratio_json(lev[0]), 'utilisation_pct': _ratio_json(util[0]), 'breaches': breaches, 'current_ratio': _ratio_json(_div(assets, liabilities)),
                    'stock_days': str(used['stock']), 'receivable_days': str(used['receivable']),
                    'supplier_days': str(used['supplier']),
                    'cash_cycle': str(used['stock'] + used['receivable'] - used['supplier'])})
    return out


# ── break-even ───────────────────────────────────────────────────────────────────────────────────

def _break_even(ctx, total):
    fixed_lines = ('general_expenses', 'selling_expenses', 'depreciation', 'financing_expenses')
    acc = {}
    for t, (y, _m) in enumerate(ctx.months):
        a = acc.setdefault(y, {'fixed': ZERO, 'gp': ZERO, 'sales': ZERO})
        a['fixed'] += sum((q2(total[c][t]) for c in fixed_lines), ZERO)
        a['gp'] += q2(total['gross_profit'][t])
        a['sales'] += q2(total['net_sales'][t])
    return {str(y): None if a['sales'] <= 0 or a['gp'] <= 0 else str(q2(a['fixed'] * a['sales'] / a['gp']))
            for y, a in sorted(acc.items())}


def _strings_block(block):
    return {k: [str(q2(v)) for v in vals] for k, vals in block.items()}


def _projection(ctx, total, days):
    balance, cf, debt = _balance_block(ctx, total, days)
    return _strings_block(balance), _strings_block(cf), _ratios(ctx, total, days, balance, cf, debt)


def _note_part_year(ctx):
    for key in sorted(ctx.estimates, key=int):
        ctx.notes.append(f'الفرع {key} بدأ البيع داخل فترة الأساس: أشهر أساسه الفارغة مُقدَّرة من متوسط أشهر عمله — أرقام تقديرية')
    for key in sorted(ctx.closed & set(ctx.base_pl), key=int):
        ctx.notes.append(f'الفرع {key} أُغلق داخل فترة الأساس: كل بنوده صفر في الخطة كلها')


def _shift_notes(ctx):
    notes = {CLAMP_TEXT.format(key=k) for k in ctx.clamped}
    if ctx.shift('rate_pct') != 0 and ctx.inputs['facilities']:
        notes.add(RATE_SHIFT_NOTE)
    return sorted(notes)


def run(inputs: dict) -> dict:
    ctx = _Ctx(inputs)
    _note_part_year(ctx)
    units, full, total = _income_statement(ctx)
    years, partial = _years(ctx, total)
    locked, days = _locks(ctx)
    if not locked:
        _note_base_days(ctx)
    balance, cash_flow, ratios = _projection(ctx, total, days) if not locked else (None, None, None)
    return {
        'engine': ENGINE_VERSION,
        'shift_notes': _shift_notes(ctx),
        'months': [list(k) for k in ctx.months],
        'pl': {'total': _strings(total), 'company': _strings(full['company']),
               'branches': {u['key']: _strings(full[u['key']]) for u in units if u['key'] != 'company'}},
        'years': years,
        'unit_labels': {u['key']: u['event']['label'] for u in units if u['event'] is not None},
        'partial_years': partial,
        'defaults_used': [{'key': k, 'line': ln, 'line_label': ctx.label(ln) if ln else '', 'text': t} for (k, ln), t in sorted(ctx.defaults.items())],
        'notes': sorted(set(ctx.notes)),
        'locked': locked, 'balance': balance, 'cash_flow': cash_flow, 'ratios': ratios,
        'covenants_checked': _covenants_checked(ctx),
        'break_even': _break_even(ctx, total),
    }
