"""
apps/batches/queries.py

SOFTECH Sybase SQL for the Purchase-Expiry Physical Audit engine.

ABSOLUTE RULES:
  - SELECT ONLY. Never INSERT / UPDATE / DELETE on SOFTECHDB9.
  - doccode '10' = purchase from supplier (the ONLY doccode this engine cares
    about — it wants the ORIGINAL data-entry of an expiry, not returns/transfers).

Why we read stktrans.itemexpirydate
-----------------------------------
`stktrans.itemexpirydate` is the batch expiry date the operator KEYS at
data-entry time on every stktrans line, including purchase-invoice lines
(confirmed live; also used by apps/incentives/engine.py). That keyed value —
scoped to purchases from trusted "main" suppliers inside a chosen window — is
the signal this engine mirrors.

Supplier code on purchase docs
------------------------------
On purchase documents the supplier's personcode is stored in
`stktransm.cust_branch_code` (SOFTECH quirk). The shipped procurement engine
already treats `cust_branch_code` as the supplier key and joins it to
`personsdata.personcode`-keyed SupplierProfile/SupplierSegmentation, so the
two are the same code space in this instance.

ASE-safety
----------
Sybase ASE 12.5 has no DATE type and flaky CONVERT styles. We use direct
DATETIME range comparison (`docdate >= 'YYYY-MM-DD 00:00:00' AND docdate <
'YYYY-MM-DD 00:00:00'`), the same proven pattern as apps/stockcount/engine.py.
The window end is EXCLUSIVE (pass the first day of the month AFTER the range).
"""

from apps.batches.store_roles import check_quarantine_sql_in

# ── Purchase lines carrying an entered expiry, for a supplier set + window ────
#
# Placeholders are formatted in Python (not bound params) because the supplier
# IN-list and the optional branch filter are dynamic. All interpolated values
# are server-controlled (dates we build, supplier codes from our own mirror),
# never raw user text.
#
# Column indices:
#   [0] supplier_code   stktransm.cust_branch_code
#   [1] branch_code     stktransm.branchcode
#   [2] doc_number      stktransm.docnumber
#   [3] doc_date        stktransm.docdate      (data-entry / invoice date)
#   [4] item_code       stktrans.itemcode
#   [5] entered_expiry  stktrans.itemexpirydate
#   [6] qty             stktrans.transqty
#   [7] dblitemflag     stktrans.dblitemflag   (expiry-batch split discriminator)
#   [8] store_code      stktrans.storecode
#
QUERY_PURCHASE_EXPIRY_WINDOW = """
    SELECT
        sm.cust_branch_code   AS supplier_code,
        sm.branchcode         AS branch_code,
        sm.docnumber          AS doc_number,
        sm.docdate            AS doc_date,
        st.itemcode           AS item_code,
        st.itemexpirydate     AS entered_expiry,
        st.transqty           AS qty,
        st.dblitemflag        AS dblitemflag,
        st.storecode          AS store_code
    FROM SOFTECHDB9.dbo.stktransm sm
    JOIN SOFTECHDB9.dbo.stktrans  st
        ON  st.branchcode = sm.branchcode
        AND st.doccode    = sm.doccode
        AND st.docnumber  = sm.docnumber
        AND st.docdate    = sm.docdate
    WHERE sm.doccode = '10'
      AND sm.docdate >= '{start} 00:00:00'
      AND sm.docdate <  '{end} 00:00:00'
      AND st.itemexpirydate IS NOT NULL
      AND st.itemcode   IS NOT NULL
      AND st.itemcode   != ''
      AND st.transqty   >  0
      AND sm.cust_branch_code IN ({suppliers})
      {branch_filter}
"""


# ── Stock-IN movements per item × branch (for "age in branch" / stock-age) ────
#
# Every way stock ARRIVES at a branch, so we can tell how long the oldest unit
# still on the shelf has been sitting (FIFO: newest sells last → what remains is
# the oldest arrivals). Quarantine/expired stores (102/103/105) are excluded to
# match the on-hand balance the report intersects with.
#
# Arrival doccodes (see apps/stockcount/engine.py header):
#   10 = purchase from supplier   25 = transfer received (HQ/branch)
#   30 = customer sales return    50 = stock-count surplus
#   15 = receipt from HQ          40 = priced arrival (audit RD-1)
#
# Grouped by (item, branch, docdate) → one row per receipt date; the caller
# walks these newest→oldest, accumulating qty until it covers current on-hand.
#
# Column indices: [0] itemcode  [1] branchcode  [2] docdate  [3] qty
#
QUERY_STOCK_IN_MOVEMENTS = """
    SELECT
        st.itemcode,
        st.branchcode,
        st.docdate,
        SUM(CONVERT(DECIMAL(14,3), ISNULL(st.transqty, 0))) AS qty
    FROM SOFTECHDB9.dbo.stktrans st
    WHERE st.doccode IN ({doccodes})
      AND st.branchcode IN ({branches})
      AND st.itemcode   IN ({items})
      AND st.transqty   >  0
      AND st.storecode  NOT IN ('102', '103', '105')
    GROUP BY st.itemcode, st.branchcode, st.docdate
"""
# Quarantine list kept literal (string-built SQL is a bandit B608 finding); fails at import
# if it drifts from store_roles.QUARANTINE_STORE_CODES.
check_quarantine_sql_in(QUERY_STOCK_IN_MOVEMENTS, ', ')
