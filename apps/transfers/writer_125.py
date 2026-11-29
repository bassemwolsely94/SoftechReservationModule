"""
apps/transfers/writer_125.py — SOFTECH doc 125 «إذن صرف لفرع» rows, built exactly like a native one
(docs/architecture/42_SOFTECH_DOC125_ANATOMY.md; plan docs/superpowers/plans/2026-11-29-branch-transfer-125.md).

S0 task 3: the pure builder. `build_rows(plan, docnumber=...)` returns the header (`stktransm`) and the
line rows (`stktrans`, one per item AND lot) a native 125 would have. It is proven column by column
against native 125 #26122 @150 (apps/tests/test_transfer_125_builder.py). No connection, no database.

The insert itself (S0 task 4, rollback probe only) and the live writer (S2, switch
TRANSFER_125_WRITER_ENABLED default OFF) come later and use these rows.
"""
from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import ROUND_HALF_UP, Decimal

DOC_ISSUE = '125'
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
    reference: str = ''           # write attempt key — its column is decided by the probe (doc 42 §8.6)


def _q(v, step):
    return Decimal(str(v)).quantize(step, rounding=ROUND_HALF_UP)


def transqty(line: Doc125Line) -> Decimal:
    """Packs as written; strips → strips / packqty to 5 decimals, half-up (doc 42 §7, as the POS writer)."""
    if line.unit == 'strip':
        return _q(Decimal(str(line.qty)) / Decimal(int(line.packqty)), Q5)
    return _q(line.qty, Q5)


def _check(plan: Doc125Plan):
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
        'origdoc': None, 'refdoctorcode': None, 'docpaydue': None, 'vf1': None, 'vf2': None,
    }
    return {'stktransm': [header], 'stktrans': lines}
