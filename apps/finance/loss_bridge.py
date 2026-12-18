"""
apps/finance/loss_bridge.py — profit-study fix F4: from gross profit to what the business really kept.

    gross profit (SOFTECH cost of sales)
      − expense issues        170 − 70   (mostly points coupons given to customers)
      + count surplus − deficit  50 − 150
      − write-offs            160
      + supplier-return credit over cost   120: line value − cost
      = gross profit after losses

Movements are valued at SOFTECH's own moving-average cost (transqty × newcostprice) from the stock-ledger
mirror (apps/stock_audit). The mirror holds a rolling year, so whole months are stored in StockLossMonth; a
month whose first days were already pruned is never recomputed. Stock already expired but still on the books
is a balance, shown for information and never deducted.

Report only, our own tables only: no SOFTECH read or write, no price, total or posting depends on it.
"""
from __future__ import annotations

import datetime as _dt
from decimal import Decimal

from django.db import connection, transaction
from django.db.models import Case, DecimalField, F, Max, Min, Sum, Value, When
from django.db.models.functions import TruncMonth
from django.utils import timezone

ZERO = Decimal('0')
CENT = Decimal('0.01')
AMOUNTS = ('expense_issues', 'count_deficit', 'count_surplus', 'write_offs', 'return_cost', 'return_credit')

# Lines of the bridge in display order; each amount is its EFFECT on profit (a loss is negative).
LINES = (
    ('expense_issues', 'صرف أصناف مصروفات وكوبونات نقاط (170)'),
    ('count_net', 'فرق الجرد: فائض − عجز (50 − 150)'),
    ('write_offs', 'هالك (160)'),
    ('supplier_returns', 'مرتجع الموردين: القيمة − التكلفة (120)'),
)
TOTAL_LABEL = 'إجمالي الربح بعد الخسائر'

# Expired stock still on the books. A floor: each store-item is capped at its last book quantity and valued at
# its last cost, and one with no movement inside the mirror's window is not counted. Closed stores and closed
# branches (incl. rows a retired branch left behind) are out.
_EXPIRED_SQL = """
WITH ex AS (
    SELECT e.branch_code, e.store_code, e.item_code, SUM(e.qty) AS qty
    FROM batches_stockexpirybalance e
    JOIN branches_branch b ON b.softech_branch_id = e.branch_code AND b.kind NOT IN ('closed', 'pending')
    WHERE e.qty > 0 AND NOT e.is_untracked AND e.store_role <> 'closed'
      AND e.expiry_date > DATE '2000-01-01' AND e.expiry_date < %s
    GROUP BY 1, 2, 3
), lastrow AS (
    SELECT DISTINCT ON (l.branchcode, l.storecode, l.itemcode)
           l.branchcode, l.storecode, l.itemcode, l.newcostprice, l.newqty
    FROM stock_audit_stockledgerline l
    JOIN ex ON ex.branch_code = l.branchcode AND ex.store_code = l.storecode AND ex.item_code = l.itemcode
    ORDER BY l.branchcode, l.storecode, l.itemcode, l.docdate DESC, l.trans_time DESC NULLS LAST, l.dblitemflag DESC
)
SELECT ex.branch_code, SUM(LEAST(ex.qty, GREATEST(r.newqty, 0)) * r.newcostprice)
FROM ex JOIN lastrow r
  ON r.branchcode = ex.branch_code AND r.storecode = ex.store_code AND r.itemcode = ex.item_code
GROUP BY 1
"""


def _q(v) -> Decimal:
    return Decimal(v or 0).quantize(CENT)


def expired_on_books(today) -> dict[str, Decimal]:
    """{branch code: value at cost of stock past its expiry date that is still on the books}."""
    with connection.cursor() as cur:
        cur.execute(_EXPIRED_SQL, [today])
        return {code: _q(v) for code, v in cur.fetchall()}


def _sum_of(doccodes: dict[str, int], value):
    """Σ value over the given doccodes, each with its sign."""
    dec = DecimalField(max_digits=24, decimal_places=9)
    return Sum(Case(*[When(doccode=code, then=value * Value(sign)) for code, sign in doccodes.items()],
                    default=Value(ZERO), output_field=dec))


def refresh(since=None, today=None) -> list[str]:
    """Rebuild the stored months from the one holding `since` (None, or an empty table: every whole month in the
    mirror) up to the current month. Returns the months written, 'YYYY-MM'. Idempotent."""
    from apps.stock_audit.models import StockLedgerLine

    from .models import StockLossMonth

    today = today or timezone.localdate()
    oldest = StockLedgerLine.objects.aggregate(d=Min('docdate'))['d']
    if oldest is None:
        return []
    # the first month that starts after the mirror's oldest day — an earlier one may have lost its first days
    first = (oldest.replace(day=1) + _dt.timedelta(days=32)).replace(day=1)
    if since is not None and StockLossMonth.objects.exists():
        first = max(first, since.replace(day=1))

    cost = F('transqty') * F('newcostprice')
    rows = list(
        StockLedgerLine.objects.filter(docdate__gte=first, docdate__lte=today)
        .annotate(m=TruncMonth('docdate')).order_by().values('m', 'branchcode')
        .annotate(through=Max('docdate'),
                  expense_issues=_sum_of({'170': 1, '70': -1}, cost),
                  count_deficit=_sum_of({'150': 1}, cost),
                  count_surplus=_sum_of({'50': 1}, cost),
                  write_offs=_sum_of({'160': 1}, cost),
                  return_cost=_sum_of({'120': 1}, cost),
                  return_credit=_sum_of({'120': 1}, F('transprice_total'))))
    months: dict[_dt.date, list[dict]] = {}
    for r in rows:
        months.setdefault(r['m'], []).append(r)
    current = today.replace(day=1)
    expired = expired_on_books(today) if current in months else {}
    now = timezone.now()
    for m, branch_rows in months.items():
        through = max(r['through'] for r in branch_rows)
        with transaction.atomic():
            for r in branch_rows:
                values = {k: _q(r[k]) for k in AMOUNTS}
                if m == current:
                    values['expired_on_books'] = expired.get(r['branchcode'], ZERO)
                StockLossMonth.objects.update_or_create(
                    year=m.year, month=m.month, branch_code=r['branchcode'],
                    defaults=dict(values, through=through, computed_at=now))
            (StockLossMonth.objects.filter(year=m.year, month=m.month)
             .exclude(branch_code__in=[r['branchcode'] for r in branch_rows]).delete())
    return [f'{m:%Y-%m}' for m in sorted(months)]


def year_losses(year: int, branch_code: str | None = None, month: int | None = None) -> dict[int, dict]:
    """{month: {line code: effect on profit, 'expired_on_books', 'through'}} for the stored months — the whole
    company, or one SOFTECH branch (zeros when it had no such movement). One query."""
    from .models import StockLossMonth
    qs = StockLossMonth.objects.filter(year=year)
    if month is not None:
        qs = qs.filter(month=month)
    out: dict[int, dict] = {}
    for r in qs:
        slot = out.setdefault(r.month, dict({code: ZERO for code, _ in LINES},
                                            expired_on_books=None, through=r.through))
        if branch_code is not None and r.branch_code != branch_code:
            continue
        slot['expense_issues'] -= r.expense_issues
        slot['count_net'] += r.count_surplus - r.count_deficit
        slot['write_offs'] -= r.write_offs
        slot['supplier_returns'] += r.return_credit - r.return_cost
        if r.expired_on_books is not None:
            slot['expired_on_books'] = (slot['expired_on_books'] or ZERO) + r.expired_on_books
    return out


def losses_total(slot: dict) -> Decimal:
    return sum((slot[code] for code, _ in LINES), ZERO)


def month_bridge(year: int, month: int, branch_code: str | None, gross_profit, net_revenue) -> dict | None:
    """The bridge under one month's gross profit (finance P&L). None when the month is not stored. A blank gross
    profit (SOFTECH cost not synced) keeps the result blank: never a figure built on a missing cost."""
    slot = year_losses(year, branch_code, month).get(month)
    if slot is None:
        return None
    after = pct = None
    if gross_profit is not None:
        after = Decimal(gross_profit) + losses_total(slot)
        if net_revenue:
            pct = float((after * 100 / Decimal(net_revenue)).quantize(CENT))
    return {'lines': [{'code': code, 'label': label, 'amount': slot[code]} for code, label in LINES],
            'total': losses_total(slot), 'label': TOTAL_LABEL, 'gross_profit_after_losses': after,
            'margin_pct': pct, 'expired_on_books': slot['expired_on_books'], 'through': slot['through']}
