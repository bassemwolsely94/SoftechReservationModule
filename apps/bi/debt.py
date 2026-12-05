"""Facility repayment schedules (owner BI S2). Deterministic and read-only: Decimal 2dp ROUND_HALF_UP,
rates are percent per year (monthly interest = balance x rate / 1200). Nothing here touches SOFTECH.

Fees (upfront_fee, annual_fee_pct) are recorded terms only; they are not part of the schedule."""
import calendar
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from django.utils import timezone

from .models import Facility, FacilityMonth, FacilityRate

CENT = Decimal('0.01')
ZERO = Decimal('0.00')


def q2(x):
    return Decimal(x).quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Instalment:
    n: int
    date: date
    phase: str                       # 'grace' | 'repay' | 'interest'
    opening: Decimal
    principal: Decimal
    interest: 'Decimal | None'
    payment: 'Decimal | None'
    closing: Decimal
    rate_pct: 'Decimal | None'


def rate_on(facility, day):
    """Annual rate (percent) in force on `day`; None when a floating facility has no rate row yet."""
    if facility.rate_type == 'fixed':
        return facility.fixed_rate
    row = (FacilityRate.objects.filter(facility=facility, effective_from__lte=day)
           .order_by('-effective_from').first())
    if row is None or facility.margin is None:
        return None
    return row.reference_rate + facility.margin


def _add_months(base, k, day):
    """The month k months after `base`'s month, on `day` clamped to the month length."""
    idx = base.year * 12 + (base.month - 1) + k
    y, m = divmod(idx, 12)
    m += 1
    return date(y, m, min(day, calendar.monthrange(y, m)[1]))


def _interest(opening, rate):
    return None if rate is None else q2(opening * rate / Decimal(1200))


def _annuity_payment(balance, rate, n):
    r = rate / Decimal(1200)
    return q2(balance * r / (1 - (1 + r) ** -n))


def _term_loan(f):
    if not f.tenor_months or f.principal is None:
        return []
    tenor, grace = f.tenor_months, f.grace_months
    repay_n = tenor - grace
    balance = q2(f.principal)
    out, pmt, prev_rate, step = [], None, object(), q2(balance / repay_n) if repay_n > 0 else ZERO
    for k in range(1, tenor + 1):
        day = _add_months(f.start, k, f.payment_day)
        rate = rate_on(f, day)
        interest = _interest(balance, rate)
        if k <= grace:
            principal, phase = ZERO, 'grace'
        else:
            phase, i = 'repay', k - grace            # i = 1-based repay index
            left = repay_n - i + 1
            if i == repay_n:
                principal = balance                  # the last instalment clears the remainder
            elif f.repayment == 'bullet':
                principal = ZERO
            elif f.repayment == 'annuity' and rate:
                if rate != prev_rate or pmt is None:
                    pmt = _annuity_payment(balance, rate, left)
                principal = min(max(pmt - interest, ZERO), balance)
            elif f.repayment == 'annuity':
                principal = q2(balance / left)       # zero / unknown rate: equal principal
            else:
                principal = min(step, balance)
        prev_rate = rate
        payment = principal if interest is None else q2(principal + interest)
        closing = balance - principal
        out.append(Instalment(k, day, phase, balance, principal, interest, payment, closing, rate))
        balance = closing
    return out


def _interest_only(f):
    last = (FacilityMonth.objects.filter(facility=f).order_by('-year', '-month').first())
    balance = q2(last.drawn_balance if last is not None else f.limit)
    today = timezone.localdate()
    base = max(today, f.start)
    out = []
    for k in range(1, (f.tenor_months or 12) + 1):
        day = _add_months(base, k, f.payment_day)
        rate = rate_on(f, day)
        interest = _interest(balance, rate)
        out.append(Instalment(k, day, 'interest', balance, ZERO, interest, interest, balance, rate))
    return out


def schedule(facility, *, until=None):
    rows = _term_loan(facility) if facility.kind == 'term_loan' else _interest_only(facility)
    return [r for r in rows if until is None or r.date <= until]


def due_between(start, end):
    """Instalments of ACTIVE facilities dated within [start, end]. `amount` is the payment (the
    interest when there is no payment); None when neither is known (floating, no rate row yet)."""
    out = []
    for f in Facility.objects.filter(status='active').order_by('code'):
        for r in schedule(f, until=end):
            if r.date < start:
                continue
            amount = r.payment if r.payment is not None else r.interest
            out.append({'facility_id': f.id, 'code': f.code, 'lender': f.lender, 'n': r.n, 'date': r.date,
                        'amount': amount, 'phase': r.phase})
    return out
