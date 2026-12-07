"""Bank ratios and covenant checks (owner BI S2, rulings R9/R10).

Every ratio runs over the trailing 12 months of the Official view. EBITDA = net profit + financing
expenses + income tax + depreciation. Debt service = the bank's actual interest + principal paid
(FacilityMonth). A month with any missing input makes the ratio None ('missing'); a denominator <= 0
makes it None ('n/m'). Facilities count in a month by debt.in_force, never by their current status.
Covenants are checked per facility. Reads PostgreSQL only; nothing is read from or written to SOFTECH.

Queries stay flat (they never grow with facilities or rows): two Official grids (shared with
working_capital.year_rows), one facility query, one FacilityMonth query, one OfficialFigure query, plus
working_capital.year_rows, whose month-end balances the current ratio reuses."""
from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

from . import debt, grid, working_capital
from .models import Facility, FacilityMonth, OfficialFigure

CENT = Decimal('0.01')
Q4 = Decimal('0.0001')
ZERO = Decimal('0.00')
HUNDRED = Decimal(100)

ASSET_LINES = ('cash', 'inventory', 'receivables', 'other_current_assets')
LIABILITY_LINES = ('payables', 'short_term_debt', 'other_liabilities')
# the lines month_end() cannot supply: only the official half-year / year balance sheet has them
OFFICIAL_ONLY = ('other_current_assets', 'short_term_debt', 'other_liabilities')


class Ratio(NamedTuple):
    value: 'Decimal | None'
    reason: 'str | None'          # None | 'missing' | 'n/m'

    def as_dict(self):
        return {'value': self.value, 'reason': self.reason}


MISSING = Ratio(None, 'missing')


def q2(x):
    return Decimal(x).quantize(CENT, rounding=ROUND_HALF_UP)


def _calc(num, den, *, earnings_num=False):
    """(Ratio, exact): `exact` is the unrounded quotient (None unless a value exists). n/m when den <= 0,
    and (earnings_num) when the numerator is an earnings figure <= 0: a negative DSCR or cover has no meaning."""
    if num is None or den is None:
        return MISSING, None
    if den <= 0 or (earnings_num and num <= 0):
        return Ratio(None, 'n/m'), None
    exact = num / den
    return Ratio(q2(exact), None), exact


def _div(num, den, *, earnings_num=False) -> Ratio:
    return _calc(num, den, earnings_num=earnings_num)[0]


def q4(x):
    """The exact quotient to 4 dp: a breach shows this, so a flagged 1.2499 against 1.25 reads as a breach."""
    return Decimal(x).quantize(Q4, rounding=ROUND_HALF_UP)


def _prev(year, month):
    return (year - 1, 12) if month == 1 else (year, month - 1)


def _series(grids, code):
    """{(year, month): Decimal|None} of one official-view line."""
    out = {}
    for y, g in grids.items():
        for ln in g['lines']:
            if ln['code'] == code:
                for m, v in enumerate(ln['values'], start=1):
                    out[(y, m)] = None if v is None else Decimal(str(v))
    return out


def _ttm(series, window):
    vals = [series.get(k) for k in window]
    return None if any(v is None for v in vals) else sum(vals, ZERO)


def _current_ratio(month, official_other, end) -> Ratio:
    """Needs all seven balance-sheet lines at the month end. Only a half-year / year end has the three
    non-GL lines (official), so any other month is 'missing'; the four others come from `end`, that month's
    working_capital.month_end() (already loaded by working_capital.year_rows)."""
    period = 'FY' if month == 12 else 'H1' if month == 6 else None
    other = official_other.get(period) if period else None
    if other is None or any(c not in other for c in OFFICIAL_ONLY):
        return MISSING
    if any(end.get(c) is None for c in working_capital.FIELDS):
        return MISSING
    amt = {c: end[c]['amount'] for c in working_capital.FIELDS}
    amt.update({c: other[c] for c in OFFICIAL_ONLY})   # month_end() already ranked entered > official > GL > captured
    assets = sum((amt[c] for c in ASSET_LINES), ZERO)
    liabilities = sum((amt[c] for c in LIABILITY_LINES), ZERO)
    return _div(assets, liabilities)


def monthly_service(months, facilities=None) -> dict:
    """{(year, month): {'interest', 'principal', 'drawn', 'limit'}} for each month asked: the facilities in
    force that month (debt.in_force) summed from their FacilityMonth rows. No facility in force = a true zero
    (limit None); an in-force facility without its FacilityMonth row = None (missing, never estimated).
    `facilities` = the non-proposed facilities, when the caller already loaded them."""
    if facilities is None:
        facilities = list(Facility.objects.exclude(status='proposed').order_by('code'))
    fm = {(r.facility_id, r.year, r.month): r
          for r in FacilityMonth.objects.filter(year__in={y for y, _ in months}, facility__in=facilities)}
    out = {}
    for y, m in months:
        inforce = [f for f in facilities if debt.in_force(f, y, m)]
        rows = [fm.get((f.id, y, m)) for f in inforce]
        complete = all(r is not None for r in rows)
        out[(y, m)] = {
            'interest': sum((r.interest for r in rows), ZERO) if complete else None,
            'principal': sum((r.principal_paid for r in rows), ZERO) if complete else None,
            'drawn': sum((r.drawn_balance for r in rows), ZERO) if complete else None,
            'limit': sum((f.limit for f in inforce), ZERO) if inforce else None}
    return out


def year_rows(year: int) -> dict:
    year = int(year)
    grids = {y: grid.year_grid(y, view='official') for y in (year - 1, year)}
    net = _series(grids, 'net_profit')
    fin = _series(grids, 'financing_expenses')
    tax = _series(grids, 'income_tax')
    dep = _series(grids, 'depreciation')
    ebitda = {}
    for k in net:
        parts = (net.get(k), fin.get(k), tax.get(k), dep.get(k))
        ebitda[k] = None if any(p is None for p in parts) else sum(parts, ZERO)

    facilities = list(Facility.objects.exclude(status='proposed').order_by('code'))
    window24 = [(year - 1, mm) for mm in range(1, 13)] + [(year, mm) for mm in range(1, 13)]
    svc = monthly_service(window24, facilities=facilities)
    official_other = {}
    for f in OfficialFigure.objects.filter(year=year, period__in=('FY', 'H1'),
                                           line__code__in=ASSET_LINES + LIABILITY_LINES
                                           ).select_related('line'):
        official_other.setdefault(f.period, {})[f.line.code] = f.amount

    force = {k: [f for f in facilities if debt.in_force(f, *k)] for k in window24}
    interest = {k: v['interest'] for k, v in svc.items()}
    principal = {k: v['principal'] for k, v in svc.items()}
    drawn = {k: v['drawn'] for k, v in svc.items()}
    limit = {k: v['limit'] for k, v in svc.items()}
    service = {k: (None if interest[k] is None else interest[k] + principal[k]) for k in interest}

    cycles = working_capital.year_rows(year, grids=grids)['months']
    out = []
    for m in range(1, 13):
        end = (year, m)
        window = [end]
        for _ in range(11):
            window.insert(0, _prev(*window[0]))
        e_ttm, d_ttm = _ttm(ebitda, window), _ttm(dep, window)
        s_ttm, i_ttm = _ttm(service, window), _ttm(interest, window)
        has_facilities = any(force[k] for k in window)
        dscr = cover = lev = MISSING
        x_dscr = x_lev = x_util = None
        if has_facilities:
            dscr, x_dscr = _calc(e_ttm, s_ttm, earnings_num=True)
            cover = _div(None if None in (e_ttm, d_ttm) else e_ttm - d_ttm, i_ttm, earnings_num=True)
            lev, x_lev = _calc(drawn[end], e_ttm)
        if not force[end]:
            util = MISSING
        elif limit[end] is not None and limit[end] <= 0:
            util = Ratio(None, 'n/m')
        elif drawn[end] is None:
            util = MISSING
        else:
            x_util = drawn[end] / limit[end] * HUNDRED
            util = Ratio(q2(x_util), None)
        # covenants compare the exact quotient; the rounded value is for display only
        breaches = []
        for f in force[end]:
            if x_dscr is not None and x_dscr < f.dscr_min:
                breaches.append({'facility': f.code, 'ratio': 'dscr', 'value': dscr.value,
                                 'value_exact': q4(x_dscr), 'limit': f.dscr_min})
            if x_lev is not None and x_lev > f.debt_ebitda_max:
                breaches.append({'facility': f.code, 'ratio': 'debt_ebitda', 'value': lev.value,
                                 'value_exact': q4(x_lev), 'limit': f.debt_ebitda_max})
            if x_util is not None and x_util > f.utilisation_max_pct:
                breaches.append({'facility': f.code, 'ratio': 'utilisation', 'value': util.value,
                                 'value_exact': q4(x_util), 'limit': f.utilisation_max_pct})
        out.append({'month': m,
                    'ebitda_ttm': None if e_ttm is None else q2(e_ttm),
                    'debt_service_ttm': None if s_ttm is None else q2(s_ttm),
                    'interest_ttm': None if i_ttm is None else q2(i_ttm),
                    'drawn': drawn[end], 'limit': limit[end],
                    'dscr': dscr, 'interest_cover': cover, 'debt_ebitda': lev, 'utilisation_pct': util,
                    'cash_cycle': cycles[m - 1]['cash_cycle'],
                    'current_ratio': _current_ratio(m, official_other, cycles[m - 1]),
                    'breaches': breaches})
    return {'months': out}
