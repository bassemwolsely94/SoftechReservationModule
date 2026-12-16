"""
apps/transfers/writer_125.py — SOFTECH doc 125 «إذن صرف لفرع» rows, built exactly like a native one
(docs/architecture/42_SOFTECH_DOC125_ANATOMY.md; plan docs/superpowers/plans/2026-11-29-branch-transfer-125.md).

S0 task 3: the pure builder. `build_rows(plan, docnumber=...)` returns the header (`stktransm`) and the
line rows (`stktrans`, one per item AND lot) a native 125 would have. It is proven column by column
against native 125 #26122 @150 (apps/tests/test_transfer_125_builder.py). No connection, no database.

The insert itself (S0 task 4, rollback probe only) and the live writer (S2, switch
TRANSFER_125_WRITER_ENABLED default OFF) come later and use these rows.
"""
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import ROUND_HALF_UP, Decimal

DOC_ISSUE = '125'
WRITER_FLAG = 'TRANSFER_125_WRITER_ENABLED'     # config/writers.py — default OFF, writer instance only
NEVER_STORES = {'110'}            # closed branch — never issue from or to it (project rule)
Q5 = Decimal('0.00001')           # SOFTECH keeps qty to 5 decimals (strips = pack fractions)
Q4 = Decimal('0.0001')
Q2 = Decimal('0.01')


class _Marker:
    """A value SOFTECH fills at write time (rendered as SQL by the writer, never compared)."""

    def __init__(self, name):
        self.name = name

    def __repr__(self):
        return f'<{self.name}>'


NOW = _Marker('getdate()')                 # trans_time
TODAY = _Marker('today midnight')          # docdate
# columns a rebuilt document legitimately differs from the native one in (doc 42 §1–§2)
ALLOCATED_OR_TIME = frozenset({'docdate', 'trans_time', 'table_dumped'})


@dataclass
class Doc125Line:
    itemcode: str
    qty: Decimal                  # in `unit`
    unit: str                     # 'pack' | 'strip'
    packqty: int                  # strips per pack (items.packqty)
    expiry: date                  # the lot issued (stkbalexpiry.itemexpirydate)
    stock_before: Decimal         # stkbal.nowqty of the issuing store, read now
    cost: Decimal                 # stkbal.nowcostprice, read now
    saleprice: Decimal            # items.itemsaleprice
    saletax: Decimal              # items.itemsalestax
    listcost: Decimal             # items.itemcostprice
    batch: str = ''               # stkbalexpiry.batchno when the lot has one (→ item_partno)


@dataclass
class Doc125Plan:
    branchcode: str
    storecode: str
    to_branchcode: str
    to_storecode: str
    usercode: str
    lines: list = field(default_factory=list)
    reference: str = ''           # write attempt key «TR<n>» → header vf2 (doc 42 §8.6); '' = none


def _q(v, step):
    return Decimal(str(v)).quantize(step, rounding=ROUND_HALF_UP)


def transqty(line: Doc125Line) -> Decimal:
    """Packs as written; strips → strips / packqty to 5 decimals, half-up (doc 42 §7, as the POS writer)."""
    if line.unit == 'strip':
        return _q(Decimal(str(line.qty)) / Decimal(int(line.packqty)), Q5)
    return _q(line.qty, Q5)


_REFERENCE = re.compile(r'^TR\d{1,13}$')
LOCK_WAIT_SECONDS = 30      # `set lock wait` at the top of the batch: a blocked counter holdlock fails, not hangs


def _check(plan: Doc125Plan):
    if plan.reference and not _REFERENCE.match(str(plan.reference)):
        raise ValueError(f'مرجع الكتابة غير صالح: {plan.reference!r}')
    if not plan.lines:
        raise ValueError('إذن الصرف بلا أصناف.')
    if str(plan.branchcode) == str(plan.to_branchcode):
        raise ValueError('الفرع المستلم هو نفس الفرع المصدر.')
    for s in (plan.storecode, plan.to_storecode):
        if str(s) in NEVER_STORES:
            raise ValueError(f'المخزن {s} مغلق — لا يُصرف منه ولا إليه.')
    for ln in plan.lines:
        if Decimal(str(ln.qty)) <= 0:
            raise ValueError(f'كمية غير صالحة للصنف {ln.itemcode}.')
        if ln.unit not in ('pack', 'strip'):
            raise ValueError(f'وحدة غير معروفة للصنف {ln.itemcode}: {ln.unit}')
        if ln.unit == 'strip' and int(ln.packqty or 0) <= 1:
            raise ValueError(f'الصنف {ln.itemcode} لا يُباع بالشريط.')


def _expiry(d: date):
    return datetime.combine(d, time.min) if d else None


def build_rows(plan: Doc125Plan, *, docnumber: int) -> dict:
    """{'stktransm': [header], 'stktrans': [line, …]} for a native-identical doc 125.
    Lines keep the plan's order (dblitemflag 1..n); `newqty` is the running balance per item.
    Refuses: no lines, same branch, store 110, qty ≤ 0, strips on a non-strip item, more than stock."""
    _check(plan)
    running, lines = {}, []
    total_cost = total_sale = Decimal('0')
    for i, ln in enumerate(plan.lines, start=1):
        q = transqty(ln)
        bal = running.get(ln.itemcode, _q(ln.stock_before, Q5)) - q
        if bal < 0:
            raise ValueError(f'الكمية أكبر من رصيد الصنف {ln.itemcode} بالفرع.')
        running[ln.itemcode] = bal
        cost = _q(ln.cost, Q4)
        line_total = _q(cost * q, Q4)
        total_cost += line_total
        total_sale += Decimal(str(ln.saleprice)) * q
        lines.append({
            'branchcode': str(plan.branchcode), 'doccode': DOC_ISSUE, 'docnumber': int(docnumber), 'docdate': TODAY,
            'storecode': str(plan.storecode), 'itemcode': str(ln.itemcode), 'transqty': q, 'transprice': cost,
            'newqty': _q(bal, Q5), 'newcostprice': cost, 'itemexpirydate': _expiry(ln.expiry),
            'itemsaleprice': _q(ln.saleprice, Q4), 'itemsalestax': _q(ln.saletax, Q4),
            'itemsaleprice_tax': _q(ln.listcost, Q4), 'pharmacydiscp': Decimal('0'), 'additionaldiscp': Decimal('0'),
            'transprice_total': line_total, 'origintaxp': Decimal('1'), 'custdiscp': Decimal('0'),
            'specialdiscp': Decimal('0'), 'bonusqty': Decimal('0'), 'dblitemflag': i, 'r_docnumber': Decimal('0'),
            'r_docdate': datetime(1900, 1, 1), 'saleprice_extrap': Decimal('0'), 'suppliercode': '0',
            'r_doccode': None, 's_doccode': None, 's_docnumber': Decimal('0'), 's_docdate': None,
            'usercode': str(plan.usercode), 'trans_time': NOW, 'personcode': str(plan.to_branchcode),
            'table_dumped': None, 'storecode2': str(plan.to_storecode), 'retqty': Decimal('0'),
            'item_partno': (ln.batch or None), 'costcentercode': None, 'rcostprice': cost,
            'vf1': None, 'vf2': None, 'vf3': None, 'vf4': None, 'promsno': None, 'promtype': None,
        })
    docvalue = _q(total_cost, Q2)
    header = {
        'branchcode': str(plan.branchcode), 'doccode': DOC_ISSUE, 'docnumber': int(docnumber), 'docdate': TODAY,
        'supp_main_code': '', 'docnumber2': None, 'comments': None, 'docvalue': docvalue,
        'cust_branch_code': str(plan.to_branchcode), 'origintaxp': Decimal('0'), 'custdiscp': Decimal('0'),
        'specialdiscp': Decimal('0'), 'storecode': str(plan.storecode), 'docvaluepay': Decimal('0'),
        'fatstatuscode': '10', 'ptcode': '00', 'ptclassifcode': None, 'cust_branch_store': str(plan.to_storecode),
        'docvaluereturn': Decimal('0'), 'fatcurrentstatus': '15', 'docwritedate': None, 'cust_professional': '',
        'saleprice_extrap': Decimal('0'), 'usercode': str(plan.usercode), 'trans_time': NOW,
        'patientpayment': Decimal('0'), 'table_dumped': None, 'docvalue1': _q(total_sale, Q2), 'docvalue2': docvalue,
        'docvalue3': Decimal('0'), 'phcode': None, 'personnewbal': None, 'bcurrency': 1, 'docvaluebc': docvalue,
        'docvaluepaybc': Decimal('0'), 'bcrate': Decimal('1'), 'mitemsys': None, 'cashiercode': None,
        'origdoc': None, 'refdoctorcode': None, 'docpaydue': None, 'vf1': None,
        'vf2': plan.reference or None,       # the attempt key, header only (lines keep vf2 NULL)
    }
    return {'stktransm': [header], 'stktrans': lines}


# ── S0 task 4: the insert, as ONE unchained batch (doc 42 §4–§5) ─────────────────────────────────
# The native client runs unchained with explicit begin/commit tran; jConnect setAutoCommit(False)
# (chained) makes sp_expirytrans (called by the hidden tr_stktrans) fail with err 2732. So, like the
# invoice writer, the whole document is ONE batch: set chained off · begin tran · counter holdlock ·
# inserts · verify · commit/rollback tran. The rollback probe captures stock / lots / the counter
# before and after the inserts INSIDE the transaction, so the hidden triggers' effects can be seen.

class WriterDisabled(RuntimeError):
    """A real (committing) doc-125 write while TRANSFER_125_WRITER_ENABLED is off."""


_CODE = re.compile(r'^[A-Za-z0-9]{1,12}$')
CAPTURE_SETS = ('stkbal_before', 'expiry_before', 'counter_before', 'counter_after_insert',
                'header', 'lines', 'stkbal_after', 'expiry_after', 'counter_after')


def _code(v) -> str:
    s = str(v or '').strip()
    if not _CODE.match(s):
        raise ValueError(f'not a plain SOFTECH code: {v!r}')
    return s


def _sql_rows(plan: Doc125Plan):
    """build_rows with the write-time values as SQL: docnumber = @dn, docdate = today, trans_time = now."""
    from apps.invoices.writer import _NOW, _Raw, _TODAY_MIDNIGHT
    swap = {id(TODAY): _TODAY_MIDNIGHT, id(NOW): _NOW}
    rows = build_rows(plan, docnumber=0)
    for table_rows in rows.values():
        for r in table_rows:
            r['docnumber'] = _Raw('@dn')
            for k, v in r.items():
                if isinstance(v, _Marker):
                    r[k] = swap[id(v)]
    return rows


COUNTER_MODES = ('before', 'after', 'none')   # update lastdocnumberout before / after the inserts, or leave it
# PROVEN 2026-11-29 (rollback probe, doc 42 §9): the hidden tr_stktransm writes lastdocnumberout itself on the
# header insert (26161 → 26162 in the transaction); updating it ourselves makes it refuse «Error On OUT S/No».
DEFAULT_COUNTER_MODE = 'none'

# S2 task 3: the guards around batch_sql(commit=True) now exist (apps/transfers/writer.py::write_transfer —
# pg advisory lock per transfer, status claim → writing, stamp lookup first, in-batch vf2 guard, settle +
# audit). A real write still needs TRANSFER_125_WRITER_ENABLED on the writer instance.
S2_GUARDS_BUILT = True


def batch_sql(plan: Doc125Plan, *, commit: bool, counter_mode: str = DEFAULT_COUNTER_MODE,
              table_dumped_now: bool = False, markers: bool = False, guard_echo: bool = False) -> str:
    """The one unchained batch for this document. commit=False → it can only roll back (the probe).
    commit=True needs TRANSFER_125_WRITER_ENABLED on the writer instance (and S2's guards around it).

    The serial rule of the hidden tr_stktransm is not known yet (doc 42 §9), so the rollback probe can
    vary ONE thing per run: counter_mode ('before' | 'after' | 'none' = let the trigger write it, as the
    visible sibling tr_stktransm5 does), table_dumped_now (header table_dumped = getdate(), as native rows
    carry), markers (a «select 'stage …'» row after each step, so a refusal shows which statement it hit)."""
    from apps.invoices.writer import _NOW, _insert_sql
    from config.writers import writer_allowed
    if guard_echo and commit:
        raise ValueError('guard_echo is a probe-only option — it needs commit=False.')
    if commit and not writer_allowed(WRITER_FLAG):
        raise WriterDisabled(f'{WRITER_FLAG} is off — refusing a real doc-125 write.')
    if commit and not S2_GUARDS_BUILT:
        # even with the switch ON: no lock / status claim / write_key guard exists around this batch yet
        raise WriterDisabled('S2 guards not built yet — refusing a real doc-125 write.')
    if counter_mode not in COUNTER_MODES:
        raise ValueError(f'counter_mode must be one of {COUNTER_MODES}')
    bc, st = "'" + _code(plan.branchcode) + "'", "'" + _code(plan.storecode) + "'"
    _code(plan.to_branchcode), _code(plan.to_storecode)
    codes = sorted({_code(l.itemcode) for l in plan.lines})
    rows = _sql_rows(plan)
    if table_dumped_now:
        rows['stktransm'][0]['table_dumped'] = _NOW
    n = len(rows['stktrans'])
    inn = ', '.join("'" + c + "'" for c in codes)
    doc = "branchcode = " + bc + " and doccode = '" + DOC_ISSUE + "' and docnumber = @dn"
    stkbal = ("select itemcode, nowqty, nowcostprice, modif_lastupdate from stkbal where branchcode = " + bc +
              " and storecode = " + st + " and itemcode in (" + inn + ") order by itemcode")
    lots = ("select storecode, itemcode, itemexpirydate, itemqty, batchno from stkbalexpiry where storecode = " + st +
            " and itemcode in (" + inn + ") order by itemcode, itemexpirydate")
    counter = "select lastdocnumberout from lastdocnumbers where branchcode = " + bc
    final = 'commit tran' if commit else 'rollback tran'
    # R17: commit only when no insert raised an error (@err) AND the counts prove the whole document is there
    ok = "@exn = 0 and @hdr = 1 and @lines = " + str(n) + " and @err = 0"
    live = "@exn = 0 and @drift = 0 and @@trancount > 0"   # an insert may only run inside the still-open tran
    # (a lock-wait timeout, error 12205, can roll the tran back mid-batch; the batch keeps going unchained)
    # Audit T125-4: the lines carry the cost read when the plan was built; tr_stktrans stamps
    # stkbal.nowcostprice at insert time. If that cost moved since, nothing is inserted (@drift > 0 → no
    # header → @ok = 0 → rollback) and the retry builds a new plan with the current cost. Reads only.
    plan_cost = {}
    for ln in plan.lines:
        plan_cost.setdefault(_code(ln.itemcode), format(_q(ln.cost, Q4), 'f'))
    drift = ("select @drift = count(*) from stkbal where branchcode = " + bc + " and storecode = " + st +
             " and (" + ' or '.join("(itemcode = '" + c + "' and nowcostprice <> " + v + ")"
                                    for c, v in sorted(plan_cost.items())) + ")")
    ref = str(plan.reference or '')       # already validated by _check (via _sql_rows → build_rows): TR<digits>
    guard = ("select @exn = count(*), @ex = max(docnumber) from stktransm where branchcode = " + bc +
             " and doccode = '" + DOC_ISSUE + "' and vf2 = '" + ref + "'") if ref else "select @exn = 0"
    bump = "update lastdocnumbers set lastdocnumberout = @dn where branchcode = " + bc

    def stage(name):
        return ["select 'stage " + name + "' as stage"] if markers else []
    # values are rendered by the invoice writer's _sql_literal (quotes escaped); every code above passed _code
    stmts = [
        'set lock wait ' + str(LOCK_WAIT_SECONDS),
        'set chained off',
        'declare @dn numeric(9,0), @lines int, @hdr int, @err int, @ex numeric(9,0), @exn int, @again int, @ok int, '
        '@drift int',
        'select @drift = 0',
        'begin tran',
        "select @dn = lastdocnumberout + 1 from lastdocnumbers holdlock where branchcode = " + bc,
        # D3: two batches for the same key are kept apart by THIS in-batch vf2 guard plus the counter update
        # (holdlock here, and the hidden trigger's lastdocnumberout write on the header insert): if both run at
        # once, they deadlock on lastdocnumbers and SOFTECH rolls one back as the deadlock victim (error 1205 →
        # unclear, its retry looks the stamp up first). It is not «the second one waits, then sees this one».
        guard,
        drift,
        *([] if markers else [stkbal, lots, counter]),
        *stage('allocated'),
        *(['if ' + live + ' ' + bump] + stage('counter updated') if counter_mode == 'before' else []),
        'if ' + live + ' ' + _insert_sql('stktransm', rows['stktransm'][0]),
        'select @err = @@error',
        *stage('header inserted'),
    ]
    for i, r in enumerate(rows['stktrans'], start=1):
        stmts += ['if ' + live + ' and @err = 0 ' + _insert_sql('stktrans', r),
                  'select @err = @err + abs(@@error)', *stage(f'line {i} inserted')]
    stmts += [
        *([] if markers else [counter]),
        *(['if ' + live + ' ' + bump] + stage('counter updated') if counter_mode == 'after' else []),
        "select @hdr = count(*) from stktransm where " + doc,
        "select @lines = count(*) from stktrans where " + doc,
        *(["select lastdocnumberout as counter_now from lastdocnumbers where branchcode = " + bc] if markers else
          ["select * from stktransm where " + doc,
           "select * from stktrans where " + doc + " order by dblitemflag",
           stkbal, lots, counter]),
        *(["select @again = count(*) from stktransm where branchcode = " + bc + " and doccode = '" + DOC_ISSUE +
           "' and vf2 = '" + ref + "'"] if guard_echo and ref else []),
        # verified = «this batch can still commit»: a lock timeout that rolled the tran back after the counts were read
        # must not report success
        "select @ok = case when " + ok + " and @@trancount > 0 then 1 else 0 end",
        "if @ok = 1 " + final,
        'else rollback tran',
        "select @dn as docnumber, @hdr as hdr, @lines as lines, isnull(@err, 0) as err, "
        "@ok as verified, isnull(@ex, 0) as existing, "
        "isnull(@exn, 0) as existing_count, isnull(@again, -1) as guard_again, isnull(@drift, 0) as cost_drift",
    ]
    return '\n'.join(stmts)


def _run_sets(conn, sql: str, *, timeout: int | None = None) -> list:
    """Run the batch on the raw java Statement; every result set as {'cols', 'rows'} (invoice writer engine).
    `timeout` (seconds) overrides the batch budget for this statement only."""
    from apps.invoices.writer import _run_batch_sets
    from config.sybase import _apply_query_timeout, apply_write_batch_timeout
    jst = conn._conn.createStatement()
    if timeout is None:
        apply_write_batch_timeout(jst)
    else:
        _apply_query_timeout(jst, timeout)
    try:
        return _run_batch_sets(jst, sql)
    finally:
        try:
            jst.close()
        except Exception:
            pass


def _run_sets_partial(conn, sql: str):
    """Probe diagnostics: like _run_sets, but a SOFTECH error keeps the result sets that came BEFORE it
    (the stage markers) and is returned as text instead of raised. Returns (sets, error_text)."""
    from config.sybase import apply_write_batch_timeout
    jst = conn._conn.createStatement()
    apply_write_batch_timeout(jst)
    sets, error = [], ''
    try:
        has_rs = jst.execute(sql)
        while True:
            if has_rs:
                rs = jst.getResultSet()
                if rs is not None:
                    meta = rs.getMetaData()
                    cnt = meta.getColumnCount()
                    cols = [str(meta.getColumnName(i)) for i in range(1, cnt + 1)]
                    rows = []
                    while rs.next():
                        rows.append([None if rs.getString(i) is None else str(rs.getString(i)).strip()
                                     for i in range(1, cnt + 1)])
                    rs.close()
                    sets.append({'cols': cols, 'rows': rows})
            elif jst.getUpdateCount() == -1:
                break
            has_rs = jst.getMoreResults()
    except Exception as exc:
        error = str(exc).split('SybSQLException:')[-1].strip()[:300]
    finally:
        try:
            jst.close()
        except Exception:
            pass
    return sets, error


def _safety_rollback(conn) -> None:
    """Whatever happened in the batch, leave no open transaction on this connection."""
    try:
        from config.sybase import apply_write_batch_timeout
        jst = conn._conn.createStatement()
        apply_write_batch_timeout(jst)
        try:
            jst.execute('if @@trancount > 0 rollback tran')
        finally:
            jst.close()
    except Exception:
        pass


def probe_variant(conn, plan: Doc125Plan, *, counter_mode: str, table_dumped_now: bool) -> dict:
    """ROLLBACK-ONLY diagnostic run with stage markers: which statement does tr_stktransm refuse, under
    which variant? Returns {'stages': [...], 'error': text, 'status': [...], 'counter_now': ...}."""
    sql = batch_sql(plan, commit=False, counter_mode=counter_mode, table_dumped_now=table_dumped_now, markers=True)
    try:
        sets, error = _run_sets_partial(conn, sql)
    finally:
        _safety_rollback(conn)
    stages = [s['rows'][0][0] for s in sets if s['cols'] and str(s['cols'][0]).lower() == 'stage' and s['rows']]
    counter_now = next((s['rows'][0][0] for s in sets if s['cols'] and str(s['cols'][0]).lower() == 'counter_now'
                        and s['rows']), None)
    status = sets[-1]['rows'][0] if sets and sets[-1]['cols'] and str(sets[-1]['cols'][0]).lower() == 'docnumber' \
        and sets[-1]['rows'] else []
    return {'counter_mode': counter_mode, 'table_dumped_now': table_dumped_now, 'stages': stages,
            'error': error, 'counter_now_in_tran': counter_now, 'status': status}


def _write_tx(conn, plan: Doc125Plan, *, commit: bool, counter_mode: str = DEFAULT_COUNTER_MODE,
              timeout: int | None = None, guard_echo: bool = False) -> dict:
    """Run the document batch. The S0 rollback probe calls it with commit=False (always rolls back);
    S2's live writer calls it with commit=True behind its lock, status claim and reference check.
    Returns {docnumber, hdr, lines, err, verified, existing, existing_count, guard_again, committed,
    capture: {set name: [row dicts]}}."""
    sql = batch_sql(plan, commit=commit, counter_mode=counter_mode, guard_echo=guard_echo)
    try:
        sets = _run_sets(conn, sql, timeout=timeout)
    finally:
        _safety_rollback(conn)

    def _i(v, d=0):
        try:
            return int(float(str(v)))
        except Exception:
            return d
    # M5: the status row is the LAST result set whose columns carry docnumber AND verified (the header capture
    # set has docnumber but no verified). None → status_found False, no capture, never committed (→ unclear).
    at = next((i for i in range(len(sets) - 1, -1, -1)
               if {'docnumber', 'verified'} <= {str(c).lower() for c in sets[i].get('cols') or []}
               and sets[i].get('rows')), None)
    status = {}
    if at is not None:
        status = dict(zip([str(c).lower() for c in sets[at]['cols']], sets[at]['rows'][0]))
    docnumber, hdr, lines, err, verified, existing, existing_count = (
        _i(status.get(k)) for k in ('docnumber', 'hdr', 'lines', 'err', 'verified', 'existing', 'existing_count'))
    guard_again = _i(status.get('guard_again'), -1) if 'guard_again' in status else -1
    cost_drift = _i(status.get('cost_drift')) if 'cost_drift' in status else 0
    capture = {}
    if at is not None and at == len(CAPTURE_SETS):
        for name, s in zip(CAPTURE_SETS, sets[:at]):
            capture[name] = [dict(zip([str(c).lower() for c in s['cols']], r)) for r in s['rows']]
    return {'docnumber': docnumber, 'hdr': hdr, 'lines': lines, 'err': err, 'verified': verified == 1,
            'existing': existing, 'existing_count': existing_count, 'guard_again': guard_again,
            'cost_drift': cost_drift,
            'committed': bool(commit and at is not None and verified == 1), 'status_found': at is not None,
            'capture': capture, 'sql_statements': len(sql.splitlines())}
