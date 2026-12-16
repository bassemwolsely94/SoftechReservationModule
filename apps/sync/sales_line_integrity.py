"""
apps/sync/sales_line_integrity.py — do the mirrored sale lines add up to their invoice headers?

Local PostgreSQL only; never reads or writes SOFTECH.

`header_mismatches()` lists invoices whose Σ line_total differs from PurchaseHistory.total_amount (the
header total is built from the same SOFTECH rows as the lines, so any difference is a mirror fault).
`plan_duplicate_repair()` finds the 9 Oct 2026 fault — every line written twice by two overlapping
sync_sales runs (see tasks.SALES_LINES_LOCK_KEY) — and proposes removing the second copy ONLY where it
is provable: Σ lines is exactly twice the header and every identical line appears an even number of times.
Anything else is reported, never touched (re-sync it from SOFTECH instead).
"""
from collections import defaultdict
from decimal import Decimal

from django.db.models import Count, DecimalField, OuterRef, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.customers.models import PurchaseHistory, PurchaseHistoryLine

TOLERANCE = Decimal('0.05')
_LINE_KEY = ('item_id', 'quantity', 'unit_price', 'line_total', 'cost_at_sale', 'list_price',
             'disc_pharmacy_pct', 'disc_additional_pct', 'disc_customer_pct', 'disc_special_pct')


def _with_line_total(qs):
    lines = (PurchaseHistoryLine.objects.filter(purchase_id=OuterRef('pk')).order_by()
             .values('purchase_id').annotate(s=Sum('line_total')).values('s'))
    return qs.annotate(lines_total=Coalesce(Subquery(lines, output_field=DecimalField(max_digits=14, decimal_places=2)),
                                            Value(Decimal('0')), output_field=DecimalField(max_digits=14, decimal_places=2)),
                       n_lines=Count('lines'))


def header_mismatches(start, end):
    """Invoices dated [start, end) whose lines do not add up to the header. Returns a list of dicts."""
    qs = _with_line_total(PurchaseHistory.objects.filter(invoice_date__gte=start, invoice_date__lt=end))
    out = []
    for p in qs.values('id', 'softech_invoice_id', 'branch_id', 'invoice_date', 'total_amount', 'lines_total', 'n_lines'):
        diff = (p['lines_total'] or Decimal('0')) - (p['total_amount'] or Decimal('0'))
        if abs(diff) > TOLERANCE:
            out.append({**p, 'diff': diff})
    return out


def summarise(rows):
    """{(YYYY-MM, branch_id): (documents, Σ difference)} for a report."""
    agg = defaultdict(lambda: [0, Decimal('0')])
    for r in rows:
        d = r['invoice_date']
        k = ((timezone.localtime(d) if timezone.is_aware(d) else d).strftime('%Y-%m'), r['branch_id'])
        agg[k][0] += 1
        agg[k][1] += r['diff']
    return {k: tuple(v) for k, v in sorted(agg.items(), key=lambda kv: (kv[0][0], kv[0][1] or 0))}


def plan_duplicate_repair(start, end):
    """Returns (delete_ids, provable_docs, unprovable_docs). Nothing is deleted here."""
    delete_ids, provable, unprovable = [], [], []
    for m in header_mismatches(start, end):
        header, lines_total = m['total_amount'] or Decimal('0'), m['lines_total'] or Decimal('0')
        if abs(lines_total - 2 * header) > TOLERANCE:
            unprovable.append(m)
            continue
        groups = defaultdict(list)
        for row in PurchaseHistoryLine.objects.filter(purchase_id=m['id']).order_by('id').values('id', *_LINE_KEY):
            groups[tuple(row[k] for k in _LINE_KEY)].append(row['id'])
        if any(len(ids) % 2 for ids in groups.values()):
            unprovable.append(m)
            continue
        for ids in groups.values():
            delete_ids.extend(ids[len(ids) // 2:])      # keep the first-written copy
        provable.append(m)
    return delete_ids, provable, unprovable
