"""
apps/insurance/receipt_guards.py

READ-ONLY checks and key helpers shared by the insurance SOFTECH edits (re-price, line edit, date
edit, backfill_bonusqty).  Audit 2026-12-16 (docs/softech-recovery/2026-12-16-SOFTECH-LOGIC-AUDIT.md):

  INS-9  A SOFTECH document is keyed branchcode+doccode+docnumber+docdate (stktransm PK; every
         trigger joins on all four).  `docdate_param` renders a stored docdate for
         `docdate=CONVERT(datetime,?)` (jConnect cannot bind a datetime), so every write carries it.
  INS-4  branchesales: SOFTECH's credit payment type is not shown by the recovered SQL, so a
         receipt with more than one payment row (or one whose single row does not equal the
         receipt's net) is refused instead of guessed.  The single row is written by its own key
         (branchcode + paymentsno, the table's PK).
  INS-5  refuse when the receipt is (partly) paid (stktransm.docvaluepay > 0) or a line was
         returned (stktrans.retqty > 0).
  INS-7  a DATE edit is refused while rows elsewhere point at the receipt by its date: a return
         line (stktrans.r_doccode/r_docnumber/r_docdate), a payment (chequestrans), an e-invoice
         row (einv_transm).
  INS-8  ANY edit is refused once einv_transm shows the receipt was sent to the tax authority.
  INS-10 a replace keeps the line's dblitemflag; a line that pos_negsales links to (reservation
         delivery, osdblitemflag) is refused.

Nothing here writes.  A read failure refuses (fail closed).
"""
from datetime import date as _date, datetime as _datetime
from decimal import Decimal

from .reprice import _d, r2

DOCDATE_WHERE = 'docdate=CONVERT(datetime,?)'
# what the receipt itself is keyed on, docdate included (INS-9)
RECEIPT_WHERE = 'docnumber=CONVERT(numeric(6),?) AND branchcode=? AND doccode=? AND docdate=CONVERT(datetime,?)'
# SOFTECH contract-client codes its own trigger never moves the balance of (tr_stktransm block 90)
NO_BALANCE_PERSONS = ('1500', '1510')


def docdate_param(v):
    """'YYYYMMDD HH:MM:SS:mmm' for CONVERT(datetime,?) — the exact stored value, never a bound
    datetime.  Raises ValueError when the receipt's date is unknown."""
    if isinstance(v, _datetime):
        return v.strftime('%Y%m%d %H:%M:%S:') + f'{v.microsecond // 1000:03d}'
    if isinstance(v, _date):
        return v.strftime('%Y%m%d') + ' 00:00:00:000'
    if isinstance(v, str) and len(v.strip()) >= 8 and v.strip()[:8].isdigit():
        s = v.strip()
        return s if len(s) > 8 else s + ' 00:00:00:000'
    raise ValueError('docdate unknown')


def _one(cur, sql, params):
    cur.execute(sql, params)
    r = cur.fetchone()
    return r[0] if r else None


def read_receipt_state(cur, docno, branch, doccode, docdate):
    """READ-ONLY state of one receipt on ONE node (HQ).  Returns a dict:
    docvaluepay, returned_lines, einv (list of dicts), return_links, cheque_links,
    negsales_flags (set of linked dblitemflags)."""
    dd = docdate_param(docdate)
    key = [str(docno), str(branch), str(doccode), dd]
    st = {}
    st['docvaluepay'] = _d(_one(cur, "SELECT docvaluepay FROM SOFTECHDB9.dbo.stktransm "  # nosec B608 - only module-constant key clauses (RECEIPT_WHERE / DOCDATE_WHERE) are joined; values are ? parameters
                                     f"WHERE {RECEIPT_WHERE}", key))
    st['returned_lines'] = int(_d(_one(cur, "SELECT COUNT(*) FROM SOFTECHDB9.dbo.stktrans "  # nosec B608 - only module-constant key clauses (RECEIPT_WHERE / DOCDATE_WHERE) are joined; values are ? parameters
                                            f"WHERE {RECEIPT_WHERE} AND isnull(retqty,0) > 0", key)))
    cur.execute("SELECT einv_submitstatus, einv_jsonretstatus, einv_submituuid, einv_uuid "  # nosec B608 - only module-constant key clauses (RECEIPT_WHERE / DOCDATE_WHERE) are joined; values are ? parameters
                "FROM SOFTECHDB9.dbo.einv_transm "
                "WHERE docnumber=CONVERT(numeric(10),?) AND branchcode=? AND doccode=? AND "
                + DOCDATE_WHERE, key)
    st['einv'] = [dict(zip(('submitstatus', 'jsonretstatus', 'submituuid', 'uuid'), r))
                  for r in (cur.fetchall() or [])]
    st['return_links'] = int(_d(_one(
        cur, "SELECT COUNT(*) FROM SOFTECHDB9.dbo.stktrans WHERE branchcode=? AND r_doccode=? "
             "AND r_docnumber=CONVERT(numeric(10),?) AND r_docdate=CONVERT(datetime,?)",
        [str(branch), str(doccode), str(docno), dd])))
    st['cheque_links'] = int(_d(_one(
        cur, "SELECT COUNT(*) FROM SOFTECHDB9.dbo.chequestrans WHERE branchcode=? AND doccode=? "  # nosec B608 - only module-constant key clauses (RECEIPT_WHERE / DOCDATE_WHERE) are joined; values are ? parameters
             "AND docnumber=CONVERT(numeric(10),?) AND " + DOCDATE_WHERE,
        [str(branch), str(doccode), str(docno), dd])))
    cur.execute("SELECT DISTINCT osdblitemflag FROM SOFTECHDB9.dbo.pos_negsales WHERE osbranchcode=? "
                "AND osdoccode=? AND osdocnumber=CONVERT(numeric(10),?) AND osdocdate=CONVERT(datetime,?)",
                [str(branch), str(doccode), str(docno), dd])
    st['negsales_flags'] = {int(_d(r[0])) for r in (cur.fetchall() or [])}
    return st


def _txt(v):
    return str(v).strip() if v is not None else ''


def einv_submitted(einv_rows):
    """True when any einv_transm row shows the receipt went to the tax authority: an accepted
    API reply (einv_jsonretstatus 200/202 — the codes SOFTECH's own e-invoice screen filters on),
    a submit status, or a submission / document UUID.  Conservative on purpose (INS-8)."""
    for r in einv_rows or []:
        if _txt(r.get('jsonretstatus')) in ('200', '202'):
            return True
        if _txt(r.get('submitstatus')) or _txt(r.get('submituuid')) or _txt(r.get('uuid')):
            return True
    return False


def _issue(code, msg, itemcode=None):
    return {'level': 'block', 'code': code, 'message': msg, 'itemcode': itemcode}


def edit_issues(state, docno):
    """Blocks for ANY edit (price / line / date)."""
    out = []
    if _d(state.get('docvaluepay')) > 0:
        out.append(_issue('receipt_paid', f'الإيصال #{docno} عليه سداد مسجّل فى سوفتك '
                                          f'({r2(state["docvaluepay"])}) — لا يمكن تعديله.'))
    if int(state.get('returned_lines') or 0) > 0:
        out.append(_issue('receipt_returned', f'الإيصال #{docno} عليه مرتجع ({state["returned_lines"]} بند) '
                                              '— لا يمكن تعديله.'))
    if einv_submitted(state.get('einv')):
        out.append(_issue('einv_submitted', f'الإيصال #{docno} أُرسل للمنظومة الضريبية — لا يمكن تعديله '
                                            '(يلزم إشعار دائن/مدين).'))
    return out


def date_issues(state, docno):
    """Extra blocks for a DATE edit: rows that point at the receipt by its date (INS-7):
    returns, chequestrans, einv_transm and pos_negsales (reservation/delivery, by osdocdate)."""
    out = []
    if int(state.get('return_links') or 0) > 0:
        out.append(_issue('date_linked_return', f'على الإيصال #{docno} مرتجع مرتبط بتاريخه — لا يمكن تغيير التاريخ.'))
    if int(state.get('cheque_links') or 0) > 0:
        out.append(_issue('date_linked_payment', f'على الإيصال #{docno} سداد (chequestrans) مرتبط بتاريخه '
                                                 '— لا يمكن تغيير التاريخ.'))
    if state.get('einv'):
        out.append(_issue('date_linked_einv', f'للإيصال #{docno} سجل فاتورة إلكترونية مرتبط بتاريخه '
                                              '— لا يمكن تغيير التاريخ.'))
    if state.get('negsales_flags'):     # I-5: pos_negsales points at the receipt by osdocdate
        out.append(_issue('date_linked_reservation', f'على الإيصال #{docno} حجز/تسليم (pos_negsales) مرتبط '
                                                     'بتاريخه — لا يمكن تغيير التاريخ.'))
    return out


def negsales_issues(state, flags, docno):
    """A replaced line that pos_negsales (reservation delivery) points at by its dblitemflag."""
    linked = sorted(set(int(f) for f in flags) & set(state.get('negsales_flags') or ()))
    if not linked:
        return []
    return [_issue('line_linked_reservation',
                   f'البند رقم {linked[0]} فى الإيصال #{docno} مرتبط بحجز/تسليم (pos_negsales) — لا يمكن استبداله.')]


def state_or_block(cur, docno, branch, doccode, docdate):
    """(state, issues): a read failure becomes ONE block issue (fail closed)."""
    try:
        return read_receipt_state(cur, docno, branch, doccode, docdate), []
    except Exception as e:  # any driver / missing-table error refuses the edit
        from core.errors import redact
        return None, [_issue('state_unreadable', f'تعذّر التحقق من حالة الإيصال #{docno} فى سوفتك: '
                                                 f'{redact(str(e))[:120]}')]


# ── branchesales (INS-4) ─────────────────────────────────────────────────────

def read_tender_rows(cur, docno, branch, doccode, docdate):
    """[(paymentsno, paymenttype, paymentvalue)] of one receipt on one node."""
    cur.execute("SELECT paymentsno, paymenttype, paymentvalue FROM SOFTECHDB9.dbo.branchesales "  # nosec B608 - only module-constant key clauses (RECEIPT_WHERE / DOCDATE_WHERE) are joined; values are ? parameters
                f"WHERE {RECEIPT_WHERE}", [str(docno), str(branch), str(doccode), docdate_param(docdate)])
    return [(int(_d(r[0])), _txt(r[1]), _d(r[2])) for r in (cur.fetchall() or [])]


def tender_plan(rows, old_docvalue, new_docvalue, node, docno):
    """[(paymentsno, before, after)] — the single payment row moves to the new net.  Raises
    ValueError (message in Arabic) for >1 row or a row that is not the receipt's net."""
    if not rows:
        return []
    if len(rows) > 1:
        # I-3 / INS-4: a co-pay receipt (patient cash '30' + company credit '10').  The credit row is
        # known ('10'), but whether the patient share stays fixed when the net moves is an OWNER
        # DECISION — until then such receipts are refused (fail closed), never half-written.
        types = '، '.join(sorted({str(r[1]).strip() for r in rows}))
        raise ValueError(f'الإيصال #{docno} إيصال بتحمّل مريض (نقدى + آجل؛ أنواع السداد {types}) فى العقدة {node} '
                         '— إعادة تسعير أو تعديل بنود إيصالات التحمّل غير متاح بعد؛ عدّله فى سوفتك مباشرة.')
    sno, _ptype, val = rows[0]
    if r2(val) != r2(old_docvalue):
        raise ValueError(f'صف السداد للإيصال #{docno} فى العقدة {node} ({r2(val)}) لا يساوى صافى الإيصال '
                         f'({r2(old_docvalue)}) — التعديل محظور.')
    return [(sno, val, r2(new_docvalue))]


TENDER_WRITE_SQL = ("UPDATE SOFTECHDB9.dbo.branchesales SET paymentvalue=? WHERE branchcode=? AND paymentsno=? "  # nosec B608 - only module-constant key clauses (RECEIPT_WHERE / DOCDATE_WHERE) are joined; values are ? parameters
                    "AND docnumber=CONVERT(numeric(6),?) AND doccode=? AND " + DOCDATE_WHERE)


def tender_write_params(value, branch, paymentsno, docno, doccode, docdate):
    return [float(_d(value)), str(branch), int(paymentsno), str(docno), str(doccode), docdate_param(docdate)]


# ── personsdata.persondebit (INS-2) ──────────────────────────────────────────

def party_balance_applies(branch, personcode, hq_branch=None):
    """tr_stktransm block 90: on HQ, a branch's 115 receipt adds docvalue to the contract client's
    personsdata.persondebit (cust_branch_code), except clients 1500/1510 and HQ's own receipts."""
    if hq_branch is None:
        from django.conf import settings
        hq_branch = getattr(settings, 'SOFTECH_HQ_BRANCH_CODE', '100')
    code = _txt(personcode)
    return bool(code) and code not in NO_BALANCE_PERSONS and _txt(branch) != _txt(hq_branch)


PARTY_READ_SQL = "SELECT persondebit FROM SOFTECHDB9.dbo.personsdata WHERE personcode=?"
PARTY_SHIFT_SQL = "UPDATE SOFTECHDB9.dbo.personsdata SET persondebit=persondebit+? WHERE personcode=?"


def cost_delta(old_line, new_line):
    """docvalue2 (receipt cost) change of one edited line — the NATIVE rule only (tr_pos_negsales):
    a line whose newcostprice changed moves stktransm.docvalue2 by
    round(old transqty * (new cost - old cost), 4).  A quantity change has no recovered native rule
    (NEEDS NATIVE CAPTURE), so it raises ValueError and the caller refuses the edit (I-4)."""
    q4 = Decimal('0.0001')
    oq, nq = _d(old_line.get('transqty')), _d(new_line.get('transqty'))
    if oq != nq:
        raise ValueError('qty')
    return (oq * (_d(new_line.get('newcostprice')) - _d(old_line.get('newcostprice')))).quantize(q4)
