"""
apps/crews/softech_returns.py

A call-center crew's returns from SOFTECH (piece 2b Part B, owner ruling B + the date match,
2026-11-18). The rule is apps/forecasting/cc_softech.cc_returns_from_softech's, plus one condition:

  a doc-30 return line in the month is the crew's when an original doc-115 sale exists at the same
  branch with docnumber = r.r_docnumber, made by one of the crew's seller codes active in the
  month, AND — when r.r_docdate is set — on that date (o.docdate = r.r_docdate; SOFTECH docdate is
  date-only). A return without r_docdate falls back to the number-only match.

The date match keeps a reused (old) document number from crediting a return to the crew; there is
no look-back limit and no membership date on the original sale (a member's 2-year-old sale still
counts). cc_softech keeps the number-only rule: the comparison's "old rule" column needs it.

Basis (FRD-3): amount and profit are VAT-INCLUSIVE (transprice_total, profit = transprice_total −
transqty × newcostprice) — the same basis as the crew's sales profit they are subtracted from
(apps.forecasting.kpi._PROFIT_EXPR, the legacy call-centre workbook's «الربحية»). They are NOT SOFTECH's
own VAT-exclusive gross profit (sar641: transprice_total − transqty × itemsalestax when
additionaldiscp ≠ 0); switching one side alone would mix bases, so both stay as they are.

Read-only. Usercodes and month bounds are `?` parameters; dates are 'YYYYMMDD' strings (jConnect
rejects Python datetimes).
"""
from datetime import date, timedelta
from decimal import Decimal

from config.sybase import get_sybase_connection

_SQL = """
    SELECT
        SUM(r.transprice_total) AS amt,
        SUM(r.transprice_total - r.transqty * r.newcostprice) AS profit,
        COUNT(DISTINCT r.docnumber) AS docs
    FROM stktrans r
    WHERE r.doccode = '30'
      AND r.docdate >= ? AND r.docdate < ?
      AND EXISTS (
          SELECT 1 FROM stktrans o
          WHERE o.branchcode = r.branchcode AND o.doccode = '115'
            AND o.docnumber = r.r_docnumber AND o.usercode IN ({codes})
            AND (r.r_docdate IS NULL OR o.docdate = r.r_docdate)
      )
"""

ZERO = {'amount': Decimal('0'), 'profit': Decimal('0'), 'docs': 0}


def _month_bounds(year: int, month: int, through: date | None = None) -> tuple:
    """['YYYYMMDD' first day, 'YYYYMMDD' day after the last counted) — the month, or up to and
    including `through` (the KPI cut-off) when it falls inside the month."""
    ny, nm = (year + 1, 1) if month == 12 else (year, month + 1)
    end = date(ny, nm, 1)
    if through is not None:
        end = min(end, through + timedelta(days=1))
    return date(year, month, 1).strftime('%Y%m%d'), end.strftime('%Y%m%d')


def returns_sql(year: int, month: int, usercodes, through: date | None = None) -> tuple:
    """(sql, params). Codes: quotes stripped (as cc_softech does), de-duplicated, sorted."""
    codes = sorted({str(c).replace("'", '') for c in usercodes} - {''})
    return (_SQL.format(codes=','.join('?' * len(codes))),
            [*_month_bounds(year, month, through), *codes])


def returns_for_codes(year: int, month: int, usercodes, through: date | None = None) -> dict:
    """{'amount', 'profit', 'docs'} of the month's returns linked (number + date) to a sale by one
    of these seller codes. No codes → zero, SOFTECH not asked. Raises when SOFTECH is
    unreachable — the caller marks it, never zeroes."""
    sql, params = returns_sql(year, month, usercodes, through)
    if len(params) == 2:
        return dict(ZERO)
    conn = get_sybase_connection()
    try:
        cur = conn.cursor()
        cur.execute(sql, params)
        row = cur.fetchone()
    finally:
        conn.close()
    return {'amount': Decimal(str(row[0] or 0)), 'profit': Decimal(str(row[1] or 0)),
            'docs': int(row[2] or 0)}
