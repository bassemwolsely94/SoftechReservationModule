"""Owner BI — spreading an accountant top-up over branches (and a whole-year top-up over months).

Deterministic money: Decimal, round half-up to the cent, and the remainder cents go to the largest
share (the approach of apps/finance/gl/statements._allocate), so every split sums exactly to its amount.
Keys are branch ids; None is the company level (HQ)."""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

ZERO = Decimal('0.00')
CENT = Decimal('0.01')
RULES = ('sales_share', 'hq_only', 'equal_live', 'fixed')


def q(v) -> Decimal:
    return Decimal(v).quantize(CENT, rounding=ROUND_HALF_UP)


def _allocate(amount: Decimal, shares: dict) -> dict:
    """round(share / total × amount, 2) half-up; the remainder goes to the largest share (ties: the
    largest str(key)). The caller makes sure Σ shares > 0."""
    total = sum(shares.values(), Decimal(0))
    out = {k: q(s / total * amount) for k, s in shares.items()}
    largest = max(shares, key=lambda k: (shares[k], str(k)))
    out[largest] += amount - sum(out.values(), ZERO)
    return out


def _equal_live(amount: Decimal, year: int, month: int) -> dict[int | None, Decimal]:
    from apps.bi.actuals import live_branches   # actuals imports this module (R3)
    live = live_branches(year, month)
    if not live:
        return {None: amount}
    return _allocate(amount, {b.pk: Decimal(1) for b in live})


def spread(amount: Decimal, rule: str, year: int, month: int, *,
           sales: dict[int, Decimal], fixed: dict[int, Decimal] | None) -> dict[int | None, Decimal]:
    """Split `amount` for one month by `rule`:
    hq_only → {None: amount}; sales_share → by `sales` (equal_live when Σ sales ≤ 0);
    equal_live → equally over the month's live branches (company level when none is live);
    fixed → `fixed` as given, which must sum to `amount` (ValueError otherwise)."""
    amount = q(amount)
    if rule == 'hq_only':
        return {None: amount}
    if rule == 'fixed':
        split = {k: q(v) for k, v in (fixed or {}).items()}
        if sum(split.values(), ZERO) != amount:
            raise ValueError(f'fixed split sums to {sum(split.values(), ZERO)}, not {amount}')
        return split
    if rule == 'sales_share':
        if sum(sales.values(), Decimal(0)) > 0:
            return _allocate(amount, {k: Decimal(v) for k, v in sales.items()})
        return _equal_live(amount, year, month)
    if rule == 'equal_live':
        return _equal_live(amount, year, month)
    raise ValueError(f'unknown top-up rule {rule!r}')


def split_year(amount: Decimal, monthly_sales: dict[int, Decimal]) -> dict[int, Decimal]:
    """A whole-year amount over months 1..12 by monthly company sales (months not given, and negative
    months, count 0); 1/12 each when no month has sales. Always sums exactly to `amount`."""
    amount = q(amount)
    shares = {m: max(Decimal(monthly_sales.get(m) or 0), Decimal(0)) for m in range(1, 13)}
    if sum(shares.values(), Decimal(0)) <= 0:
        shares = {m: Decimal(1) for m in range(1, 13)}
    return _allocate(amount, shares)
