"""Owner BI — profit-study fix F4: stock losses under the gross profit of the actuals grid (system view).

The amounts come from apps/finance/loss_bridge.py; the gross profit is the grid's own figure, never recomputed
here. A month is shown only when all of it can be trusted, else the whole column is blank:
  * its stock movements are stored (StockLossMonth) and its gross profit is not blank;
  * it is not built from the closed books (source 'gl'): that cost of sales is opening stock + purchases −
    closing stock, so it already contains these losses and deducting them again would count them twice.
HQ and the legacy call centre are kept at company level in BI, so as a branch filter they have no figures."""
from __future__ import annotations

from apps.bi.actuals import company_level_ids
from apps.bi.allocation import ZERO
from apps.bi.grid import MONTHS, _s, year_grid
from apps.bi.models import ActualMonth
from apps.finance import loss_bridge


def year_losses_grid(year: int, branch=None) -> dict:
    from decimal import Decimal

    gp = next(ln['values'] for ln in year_grid(year, branch=branch)['lines'] if ln['code'] == 'gross_profit')
    company_level = branch is not None and branch.pk in company_level_ids()
    stored = {} if company_level else loss_bridge.year_losses(
        year, None if branch is None else (branch.softech_branch_id or ''))
    books = sorted(set(ActualMonth.objects.filter(year=year, source='gl').order_by()
                       .values_list('month', flat=True)))
    shown = {m: stored[m] for m in MONTHS if m in stored and gp[m - 1] is not None and m not in books}

    def row(code, label, values, is_total=False):
        present = [v for v in values if v is not None]
        return {'code': code, 'label': label, 'is_total': is_total, 'values': [_s(v) for v in values],
                'total': _s(sum(present, ZERO)) if present else None}

    gross = [Decimal(gp[m - 1]) if m in shown else None for m in MONTHS]
    rows = [row('gross_profit', 'مجمل الربح', gross)]
    rows += [row(code, label, [shown[m][code] if m in shown else None for m in MONTHS])
             for code, label in loss_bridge.LINES]
    rows.append(row('gross_profit_after_losses', loss_bridge.TOTAL_LABEL,
                    [gross[m - 1] + loss_bridge.losses_total(shown[m]) if m in shown else None for m in MONTHS],
                    is_total=True))
    latest = max((m for m in shown if shown[m]['expired_on_books'] is not None), default=None)
    return {'year': year, 'branch': getattr(branch, 'pk', None), 'months': MONTHS, 'rows': rows,
            'shown_months': sorted(shown), 'book_months': books, 'company_level_branch': company_level,
            'expired_on_books': _s(shown[latest]['expired_on_books']) if latest else None,
            'expired_month': latest, 'through': shown[max(shown)]['through'] if shown else None}
