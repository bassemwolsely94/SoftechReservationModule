"""SOFTECH logic audit 2026-12-16, task 2 — purchase / return writer (apps/invoices/writer.py).

PUR-2 fixed-point literals · PUR-3 error accumulation + open-tran guard · PUR-4 trigger refusals are a
definite failure, returns pre-checked against stock · PUR-6 the return's UPDATEs filtered on the
original's day and store · PUR-8 NULL link prices filled behind a switch (default OFF).
No SOFTECH connection: the batch text is captured, every read is mocked.
"""
from contextlib import ExitStack
from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace as NS
from unittest import mock

from django.test import SimpleTestCase, TestCase, override_settings

from apps.invoices import writer as IW
from apps.invoices.models import InvoiceLine, SupplierInvoice, VendorProfile
from .factories import make_branch, make_item


# PUR-2 / PUR-3 are behind their own switches (final review I-3): the tests of the new behaviour run with both ON.
BOTH_ON = override_settings(WRITER_INSTANCE=True, PURCHASE_FIXED_LITERALS_ENABLED=True,
                            PURCHASE_STRICT_BATCH_ERROR_ENABLED=True)


@BOTH_ON
class FixedPointLiteralTests(SimpleTestCase):
    """PUR-2: no float noise, no exponent, the column's own scale."""

    def test_float_noise_is_rounded_to_the_column_scale(self):
        self.assertEqual(IW._sql_literal(0.1 + 0.2, 5), '0.30000')
        self.assertEqual(IW._sql_literal(1e-05, 5), '0.00001')
        self.assertEqual(IW._sql_literal(2.00005, 4), '2.0001')          # half-up, as writer_125

    def test_without_a_scale_it_is_still_fixed_point(self):
        self.assertEqual(IW._sql_literal(1e-05), '0.00001')
        self.assertEqual(IW._sql_literal(Decimal('12.50000')), '12.50000')
        self.assertEqual(IW._sql_literal(7), '7')

    def test_insert_uses_the_ddl_scales(self):
        sql = IW._insert_sql('stktrans', {'transqty': 0.1 + 0.2, 'newqty': 1e-05, 'transprice': 104.00224,
                                          'itemsaleprice': 12.3456, 'additionaldiscp': 10, 'dblitemflag': 3,
                                          'itemcode': '1356'})
        self.assertIn('0.30000, 0.00001, 104.0022, 12.346, 10.00, 3, ', sql)
        self.assertNotIn('e-', sql.lower())
        hdr = IW._insert_sql('stktransm', {'docvalue': 4234.675, 'docnumber2': 8823747203})
        self.assertIn('4234.6750, 8823747203)', hdr)


def _purchase_invoice(kind='purchase', orig=0):
    return NS(softech_branchcode='130', store_code='130', softech_doccode='10' if kind == 'purchase' else '120',
              softech_counter_column='lastdocnumber_supp', doc_kind=kind, return_of_docnumber=orig,
              vendor=NS(softech_personcode='565'), invoice_date='2026-10-29', invoice_number='8823747321')


def _entry(qty=2):
    line = NS(expiry_date='2028-06-06', quantity=qty, batch_number='', item=NS(softech_id='1356'))
    return {'_line': line, 'qty': qty, 'itemsalestax': 0.0, 'itemsaleprice_tax': 338.0, 'vat_pct': 0,
            'pharmacydiscp': 18.947, 'additionaldiscp': 0.0, 'specialdiscp': 0.0,
            'transprice': 273.96, 'transprice_total': 547.92, 'origintaxp': 0.0, 'itemsaleprice': 338.0}


def _run(invoice, computed, status_row, **patches):
    """_run_write_batch with the batch captured instead of sent."""
    seen = {}

    def lastrow(jst, batch):
        seen['batch'] = batch
        return status_row
    with ExitStack() as stack:
        stack.enter_context(mock.patch.object(IW, '_run_batch_lastrow', side_effect=lastrow))
        stack.enter_context(mock.patch('config.sybase.apply_write_batch_timeout'))
        for name, value in patches.items():
            stack.enter_context(mock.patch.object(IW, name, **value))
        res = IW._run_write_batch(mock.MagicMock(), invoice, computed, {'doc_value': 547.92}, '60', '1509',
                                  {'1356': 10.0}, do_commit=True)
    return res, seen['batch']


@BOTH_ON
class ErrorAccumulationTests(SimpleTestCase):
    """PUR-3: every statement's @@error is summed; nothing runs after an error or outside the tran;
    commit only when @err = 0 and the transaction is still open — decided before the commit."""

    def test_every_statement_is_guarded_and_counted(self):
        res, batch = _run(_purchase_invoice(), [_entry(), _entry(1)], ['66180', '1', '2', '0', '1'])
        self.assertTrue(res['ok'] and res['committed'])
        inserts = [ln for ln in batch.splitlines() if 'INSERT INTO' in ln]
        self.assertEqual(len(inserts), 3)
        for ln in inserts:
            self.assertTrue(ln.startswith('if @err = 0 and @@trancount > 0 INSERT INTO'), ln)
        self.assertIn('if @err = 0 and @@trancount > 0 update lastdocnumbers', batch)
        self.assertIn('if @err = 0 and @@trancount > 0 update personsdata', batch)
        # header + 2 lines + counter read + counter update + itemssuppliers link (+ the balance update with @after)
        self.assertGreaterEqual(batch.count('@err = @err + abs(@@error)'), 6)
        self.assertNotIn('select @err = @@error', batch)              # the old «last statement only»
        self.assertIn('select @ok = case when @err = 0 and @@trancount > 0 and @hdr = 1 and @lines = 2', batch)
        self.assertLess(batch.index('select @ok = case'), batch.index('if @ok = 1 commit tran'))
        self.assertIn('else if @@trancount > 0 rollback tran', batch)
        self.assertIn('@ok as verified', batch)

    def test_a_failed_statement_is_never_reported_as_committed(self):
        res, _ = _run(_purchase_invoice(), [_entry()], ['66180', '1', '1', '2601', '0'])
        self.assertFalse(res['ok'])
        self.assertFalse(res['committed'])
        self.assertEqual(res['err'], 2601)


@BOTH_ON
class ReturnFilterTests(SimpleTestCase):
    """PUR-6: the original purchase's header and line UPDATEs carry its day and store."""

    def test_after_save_filters(self):
        sql, expected = IW._native_after_save(
            _purchase_invoice('return', 66179), {'docvalue': 264.0},
            [{'transprice_total': 231.578}], [(4, '129591', 2.0, '100')], '100',
            orig_docdate=datetime(2026, 10, 31), orig_store='100')
        hdr = next(s for s in sql.splitlines() if 'docvaluereturn' in s)
        self.assertIn("convert(char(8), docdate, 112) = '20261031'", hdr)
        self.assertIn("and storecode = '100'", hdr)
        line = next(s for s in sql.splitlines() if 'retqty' in s)
        self.assertIn("dblitemflag = 4 and convert(char(8), docdate, 112) = '20261031' and storecode = '100'", line)
        self.assertEqual(expected, 3)

    def test_unknown_original_keeps_the_old_filters(self):
        sql, _ = IW._native_after_save(_purchase_invoice('return', 66179), {'docvalue': 264.0}, [],
                                       [(4, '129591', 2.0)], '100')
        self.assertNotIn('convert(char(8), docdate', sql)

    def test_return_batch_reads_the_original_day_and_store(self):
        orig_line = {'dblitemflag': 3, 'storecode': '130 ', 'transprice': 273.96, 'itemexpirydate': None,
                     'pharmacydiscp': 18.947, 'additionaldiscp': 0, 'specialdiscp': 0, 'itemsalestax': 0,
                     'itemsaleprice': 338.0, 'itemsaleprice_tax': 338.0, 'origintaxp': 0, 'newcostprice': 270.1}
        res, batch = _run(
            _purchase_invoice('return', 66178), [_entry()], ['11330', '1', '1', '0', '1'],
            _read_original_purchase={'return_value': ({'1356': 270.1}, IW._Raw("convert(datetime, '2026-10-29')"), True)},
            _read_original_lines={'return_value': {'1356': [orig_line]}},
            _q1={'return_value': (0.0, datetime(2026, 10, 29, 0, 0), '130')})
        self.assertTrue(res['ok'])
        self.assertIn("docnumber = 66178 and cust_branch_code = '565' and convert(char(8), docdate, 112) = "
                      "'20261029' and storecode = '130'", batch)
        self.assertIn("dblitemflag = 3 and convert(char(8), docdate, 112) = '20261029' and storecode = '130'", batch)


class LinkFillTests(SimpleTestCase):
    """PUR-8: a later purchase fills an existing link's NULL prices — only behind its switch."""
    ROWS = [{'itemcode': '113523', 'transprice': 231.5789, 'pharmacydiscp': 20.0, 'additionaldiscp': 0,
             'specialdiscp': 0, 'itemsaleprice': 330.0, 'itemsalestax': 32.4211, 'saleprice_extrap': 14.0,
             'storecode2': '0'}]

    def test_switch_off_never_updates_a_link(self):
        sql, _ = IW._native_after_save(_purchase_invoice(), {'docvalue': 100}, self.ROWS, [], '100')
        self.assertNotIn('update itemssuppliers', sql)

    @override_settings(PURCHASE_ITEMSSUPPLIERS_FILL_ENABLED=True, WRITER_INSTANCE=True,
                       PURCHASE_FIXED_LITERALS_ENABLED=True, PURCHASE_STRICT_BATCH_ERROR_ENABLED=True)
    def test_switch_on_fills_only_null_columns(self):
        sql, expected = IW._native_after_save(_purchase_invoice(), {'docvalue': 100}, self.ROWS, [], '100')
        self.assertIn('else if @err = 0 and @@trancount > 0\n  update itemssuppliers set pharmacydiscp = '
                      'isnull(pharmacydiscp, 20.0000)', sql)
        self.assertIn('itemcostprice = isnull(itemcostprice, 231.5789)', sql)
        self.assertIn('itemsalestaxp = isnull(itemsalestaxp, 14.00), modif_lastupdate = getdate()', sql)
        self.assertIn("where itemcode = '113523' and suppcode = '565' and (pharmacydiscp is null or", sql)
        self.assertEqual(expected, 1)                 # fill rows are not row-counted (0 or 1 is fine)

    @override_settings(PURCHASE_ITEMSSUPPLIERS_FILL_ENABLED=True, WRITER_INSTANCE=False)
    def test_not_the_writer_instance_never_fills(self):
        sql, _ = IW._native_after_save(_purchase_invoice(), {'docvalue': 100}, self.ROWS, [], '100')
        self.assertNotIn('update itemssuppliers', sql)


class _SybErr(Exception):
    def __init__(self, code, text='SybSQLException'):
        super().__init__(text)
        self._code = code

    def getErrorCode(self):
        return self._code

    def getNextException(self):
        return None


class RefusalCodeTests(SimpleTestCase):
    def test_trigger_and_expiry_ranges(self):
        self.assertEqual(IW.softech_refusal_code(_SybErr(21225)), 21225)
        self.assertEqual(IW.softech_refusal_code(_SybErr(22160)), 22160)
        self.assertIsNone(IW.softech_refusal_code(_SybErr(2601)))
        self.assertIsNone(IW.softech_refusal_code(_SybErr(21300)))

    def test_text_fallback_needs_an_error_number(self):
        self.assertEqual(IW.softech_refusal_code(RuntimeError('Msg 21220, Level 16')), 21220)
        self.assertIsNone(IW.softech_refusal_code(RuntimeError('document 21225 not found')))
        self.assertIsNone(IW.softech_refusal_code(RuntimeError('JZ0T3: Read timed out (error 21225)')))

    def test_return_shortfall_follows_the_trigger_tolerance(self):
        c = [_entry(qty=5)]
        self.assertEqual(IW.return_stock_shortfall(c, {'1356': 1.0}), [('1356', 1.0, 5.0)])
        self.assertEqual(IW.return_stock_shortfall(c, {'1356': 4.99995}), [])     # |x| < 0.0001 → zero
        self.assertEqual(IW.return_stock_shortfall(c, {'1356': 5.0}), [])


@override_settings(INVOICE_WRITER_ENABLED=True, WRITER_INSTANCE=True)
class RefusalPushTests(TestCase):
    """PUR-4 through push_final: a trigger refusal is push_failed with a clear reason (retry allowed), not
    timeout-unknown; a return short of stock is refused before any batch."""

    def setUp(self):
        self.br = make_branch()
        self.item = make_item(softech_id='1356')
        self.vendor = VendorProfile.objects.create(name='V', softech_personcode='5014', is_main=True)

    def _inv(self, kind='purchase'):
        inv = SupplierInvoice.objects.create(branch=self.br, vendor=self.vendor, supplier_name='S',
                                             invoice_number='777', status='confirmed', doc_kind=kind,
                                             return_of_docnumber=(66178 if kind == 'return' else None))
        InvoiceLine.objects.create(invoice=inv, item=self.item, manual_name='X',
                                   quantity=5, public_price=28, unit_price=22)
        return inv

    def _push(self, inv, *, batch=None, stock=None, q1=None):
        ok = {'ok': True, 'errors': [], 'warnings': [], 'notices': []}
        computed = [{'_line': NS(item=NS(softech_id='1356'), quantity=5), 'qty': 5}]
        with ExitStack() as stack:
            for p in (mock.patch.object(IW, 'build_plan', return_value={}),
                      mock.patch('apps.invoices.validations.validate_invoice', return_value=ok),
                      mock.patch.object(IW, 'branch_host', return_value='h'),
                      mock.patch.object(IW, 'compute', return_value=(computed, {})),
                      mock.patch('config.sybase.get_branch_connection', return_value=mock.MagicMock()),
                      mock.patch('config.sybase.node_identity_error', return_value=''),
                      mock.patch.object(IW, '_q1', return_value=q1),
                      mock.patch.object(IW, 'read_stkbal', return_value=stock or {}),
                      mock.patch.object(IW, 'read_supplier', return_value={'ptclassifcode': '1'})):
                stack.enter_context(p)
            run = stack.enter_context(mock.patch.object(IW, '_run_write_batch', side_effect=batch))
            return IW.push_final(inv, dry_run=False, usercode='1509'), run

    def test_trigger_refusal_is_a_definite_failure(self):
        inv = self._inv('return')
        res, _ = self._push(inv, batch=_SybErr(21225), stock={'1356': 50.0})
        self.assertEqual(res['mode'], 'softech_refused')
        self.assertEqual(res['refusal_code'], 21225)
        self.assertIn('21225', res['detail'])
        inv.refresh_from_db()
        self.assertEqual(inv.status, 'push_failed')
        self.assertTrue(inv.erp_error.startswith(IW.SOFTECH_REFUSED), inv.erp_error)
        self.assertFalse(inv.erp_error.startswith(IW.TIMEOUT_UNKNOWN))

    def test_a_dropped_link_is_still_outcome_unknown(self):
        inv = self._inv('return')
        with self.assertRaises(RuntimeError):
            self._push(inv, batch=RuntimeError('JZ006: Caught IOException: Connection reset'), stock={'1356': 50.0})
        inv.refresh_from_db()
        self.assertTrue(inv.erp_error.startswith(IW.TIMEOUT_UNKNOWN))

    def test_return_short_of_stock_is_refused_before_the_batch(self):
        inv = self._inv('return')
        res, run = self._push(inv, stock={'1356': 2.0}, q1=(0,))          # branches.negbal = 0
        self.assertEqual(res['mode'], 'stock_short')
        self.assertFalse(res['wrote_to_softech'])
        run.assert_not_called()
        inv.refresh_from_db()
        self.assertEqual(inv.status, 'push_failed')

    def test_branch_allowing_negative_stock_goes_on(self):
        inv = self._inv('return')
        res, run = self._push(inv, stock={'1356': 2.0}, q1=(1,),
                              batch=[{'ok': True, 'committed': True, 'docnumber': 11331}])
        run.assert_called_once()
        self.assertEqual(res['mode'], 'commit')


# ── Final review I-3: PUR-2 / PUR-3 switches OFF = the pre-audit batch, byte for byte ──────────────────────
# The two goldens were generated by main 570190d0's apps/invoices/writer.py (_run_write_batch) from the
# same inputs as below; with both switches off this branch must send exactly these bytes plus the D-07 tag
# guard (_plus_d07, PR 325).
MAIN_PURCHASE_BATCH = """
set chained off
declare @dn numeric(9,0), @lines int, @hdr int, @err int, @after int
begin tran
select @dn = lastdocnumber_supp + 1 from lastdocnumbers holdlock where branchcode = '130'
INSERT INTO stktransm (branchcode, doccode, docnumber, docdate, specialdiscp, origintaxp, storecode, fatstatuscode, ptcode, ptclassifcode, fatcurrentstatus, docwritedate, custdiscp, cashiercode, usercode, cust_branch_store, cust_professional, saleprice_extrap, docvalue, docvaluepay, docvaluereturn, patientpayment, docvalue1, docvalue2, docvalue3, bcurrency, docvaluebc, docvaluepaybc, bcrate, supp_main_code, cust_branch_code, origdoc, docnumber2) VALUES ('130', '10', @dn, convert(datetime, convert(char(8), getdate(), 112)), 0.0, 0.0, '130', '10', '20', '60', '15', convert(datetime, '2026-10-29 00:00:00'), 0.0, '1509', '1509', '130', '0', 0.0, 274.86, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1, 274.86, 0.0, 1.0, '00', '565', 0, 8823747321)
INSERT INTO stktrans (branchcode, doccode, docnumber, docdate, storecode, itemcode, itemsalestax, itemsaleprice_tax, pharmacydiscp, additionaldiscp, itemexpirydate, transprice, transprice_total, origintaxp, custdiscp, specialdiscp, saleprice_extrap, usercode, bonusqty, dblitemflag, storecode2, transqty, newqty, retqty, suppliercode, personcode, itemsaleprice, promtype) VALUES ('130', '10', @dn, convert(datetime, convert(char(8), getdate(), 112)), '130', '1356', 0.0, 338.0, 99.9112, 0.0, convert(datetime, '2028-06-06 00:00:00'), 0.3001, 0.9003, 0.0, 1.0, 0.0, 0.0, '1509', 0.0, 1, '0', 3.0, 13.0, 0.0, '565', '565', 12.3456, 1)
INSERT INTO stktrans (branchcode, doccode, docnumber, docdate, storecode, itemcode, itemsalestax, itemsaleprice_tax, pharmacydiscp, additionaldiscp, itemexpirydate, transprice, transprice_total, origintaxp, custdiscp, specialdiscp, saleprice_extrap, usercode, bonusqty, dblitemflag, storecode2, transqty, newqty, retqty, suppliercode, personcode, itemsaleprice, promtype) VALUES ('130', '10', @dn, convert(datetime, convert(char(8), getdate(), 112)), '130', '1356', 0.0, 338.0, 18.9467, 0.0, convert(datetime, '2028-06-06 00:00:00'), 273.9602, 273.9602, 0.0, 1.0, 0.0, 0.0, '1509', 0.0, 2, '0', 1.0, 14.0, 0.0, '565', '565', 338.0, 1)
select @err = @@error
select @after = 0
update personsdata set personcredit = personcredit + 274.86 where personcode = '565'
select @after = @after + @@rowcount
if not exists (select 1 from itemssuppliers where itemcode = '1356' and suppcode = '565')
  insert into itemssuppliers (itemcode, suppcode, suppitemcode, itemsort, main_supp, modif_lastupdate, pharmacydiscp, additionaldiscp, specialdiscp, itemsaleprice, itemcostprice, itemsalestax, itemsalestaxp) values ('1356', '565', '', 0, '0', getdate(), 99.9112, 0.0, 0.0, 12.3456, 0.3001, 0.0, 0.0)
update lastdocnumbers set lastdocnumber_supp = @dn where branchcode = '130'
select @hdr = count(*) from stktransm where branchcode='130' and doccode='10' and docnumber=@dn
select @lines = count(*) from stktrans where branchcode='130' and doccode='10' and docnumber=@dn
if @hdr = 1 and @lines = 2 and @after = 1 commit tran
else rollback tran
select @dn as docnumber, @hdr as hdr, @lines as lines, isnull(@err,0) as err,
       case when @hdr=1 and @lines=2 and @after=1 then 1 else 0 end as verified
"""

MAIN_RETURN_BATCH = """
set chained off
declare @dn numeric(9,0), @lines int, @hdr int, @err int, @after int
begin tran
select @dn = lastdocnumber_supp + 1 from lastdocnumbers holdlock where branchcode = '130'
INSERT INTO stktransm (branchcode, doccode, docnumber, docdate, specialdiscp, origintaxp, storecode, fatstatuscode, ptcode, ptclassifcode, fatcurrentstatus, custdiscp, usercode, cust_branch_store, cust_professional, saleprice_extrap, docvalue, docvaluepay, docvaluereturn, patientpayment, docvalue1, docvalue2, docvalue3, bcurrency, docvaluebc, docvaluepaybc, bcrate, supp_main_code, cust_branch_code, origdoc, docnumber2) VALUES ('130', '120', @dn, convert(datetime, convert(char(8), getdate(), 112)), 0.0, 0.0, '130', '10', '20', '60', '15', 0.0, '1509', '130', '0', 0.0, 547.92, 0.0, 0.0, 66178.0, 0.0, 0.0, 0.0, 1, 547.92, 0.0, 1.0, '00', '565', 0, 4)
INSERT INTO stktrans (branchcode, doccode, docnumber, docdate, storecode, itemsalestax, itemsaleprice_tax, pharmacydiscp, additionaldiscp, itemexpirydate, transprice, newcostprice, transprice_total, origintaxp, custdiscp, specialdiscp, saleprice_extrap, usercode, bonusqty, dblitemflag, storecode2, r_docnumber, r_docdate, transqty, newqty, retqty, itemcode, suppliercode, personcode, itemsaleprice, r_doccode, promtype) VALUES ('130', '120', @dn, convert(datetime, convert(char(8), getdate(), 112)), '130', 0.0, 338.0, 18.947, 0.0, NULL, 273.96, 270.1, 547.92, 0.0, 0.0, 0.0, 0.0, '1509', 0.0, 1, '0', 66178, convert(datetime, '2026-10-29'), 2.0, 8.0, 0.0, '1356', '565', '565', 338.0, '10', 1)
select @err = @@error
select @after = 0
update personsdata set personcredit = personcredit - 547.92 where personcode = '565'
select @after = @after + @@rowcount
update stktransm set docvaluereturn = docvaluereturn + 547.92 where branchcode = '130' and doccode = '10' and docnumber = 66178 and cust_branch_code = '565'
select @after = @after + @@rowcount
update stktrans set retqty = retqty + 2.0 where branchcode = '130' and doccode = '10' and docnumber = 66178 and itemcode = '1356' and dblitemflag = 3
select @after = @after + @@rowcount
update lastdocnumbers set lastdocnumber_supp = @dn where branchcode = '130'
select @hdr = count(*) from stktransm where branchcode='130' and doccode='120' and docnumber=@dn
select @lines = count(*) from stktrans where branchcode='130' and doccode='120' and docnumber=@dn
if @hdr = 1 and @lines = 1 and @after = 3 commit tran
else rollback tran
select @dn as docnumber, @hdr as hdr, @lines as lines, isnull(@err,0) as err,
       case when @hdr=1 and @lines=1 and @after=3 then 1 else 0 end as verified
"""


def _plus_d07(main_batch, bc="'130'", doccode='10', tag="''"):
    """D-07 (PR 325) on top of main 570190d0's batch: the INV<pk> tag guard right after the counter holdlock,
    the inserts only when no document carries the tag, and the tag hit reported in the status row.
    Everything else is main's bytes. (These stand-in invoices have no pk, so no tag: the guard never matches.)"""
    out = main_batch.replace(
        'declare @dn numeric(9,0), @lines int, @hdr int, @err int, @after int\n',
        'declare @dn numeric(9,0), @lines int, @hdr int, @err int, @after int, @exn int, @ex numeric(9,0)\n')
    hold = f'from lastdocnumbers holdlock where branchcode = {bc}\n'
    out = out.replace(hold, hold + (
        f"select @exn = count(*), @ex = max(docnumber) from stktransm where branchcode = {bc} and doccode = "
        f"'{doccode}' and vf2 = {tag} and {tag} <> ''\n"
        "select @hdr = 0, @lines = 0, @after = 0, @err = 0\nif @exn = 0\nbegin\n"), 1)
    lines_q = f"select @lines = count(*) from stktrans where branchcode={bc} and doccode='{doccode}' and docnumber=@dn\n"
    out = out.replace(lines_q, lines_q + 'end\n')
    out = out.replace(' commit tran\nelse rollback tran', ' and @exn = 0 commit tran\nelse rollback tran')
    out = out.replace(' then 1 else 0 end as verified\n',
                      ' and @exn=0 then 1 else 0 end as verified,\n'
                      '       isnull(@ex, 0) as existing, isnull(@exn, 0) as existing_count\n')
    return out


def _odd_entry():
    e = _entry(3)
    e.update({'transprice': 0.1 + 0.2, 'itemsaleprice': 12.3456, 'pharmacydiscp': 1e-05,
              'transprice_total': 104.00224, 'qty': 3})
    return e


_ORIG_LINE = {'dblitemflag': 3, 'storecode': None, 'transprice': 273.96, 'itemexpirydate': None,
              'pharmacydiscp': 18.947, 'additionaldiscp': 0, 'specialdiscp': 0, 'itemsalestax': 0,
              'itemsaleprice': 338.0, 'itemsaleprice_tax': 338.0, 'origintaxp': 0, 'newcostprice': 270.1}


@override_settings(WRITER_INSTANCE=True, PURCHASE_FIXED_LITERALS_ENABLED=False,
                   PURCHASE_STRICT_BATCH_ERROR_ENABLED=False)
class SwitchesOffMatchMainTests(SimpleTestCase):

    def test_purchase_batch_is_byte_identical_to_main(self):
        _, batch = _run(_purchase_invoice(), [_odd_entry(), _entry(1)], ['66180', '1', '2', '0', '1'])
        self.assertEqual(batch, _plus_d07(MAIN_PURCHASE_BATCH))

    def test_return_batch_is_byte_identical_to_main(self):
        # original header/line without day or store, so PUR-6 (its own ruled guard) adds no filter
        _, batch = _run(
            _purchase_invoice('return', 66178), [_entry()], ['11330', '1', '1', '0', '1'],
            _read_original_purchase={'return_value': ({'1356': 270.1}, IW._Raw("convert(datetime, '2026-10-29')"), True)},
            _read_original_lines={'side_effect': lambda *a: {'1356': [dict(_ORIG_LINE)]}},
            _q1={'return_value': (0.0,)})
        self.assertEqual(batch, _plus_d07(MAIN_RETURN_BATCH, doccode='120'))

    def test_old_literal_format(self):
        for v in (0.1 + 0.2, 1e-05, 104.00224, Decimal('12.50000'), 12.3456):
            self.assertEqual(IW._sql_literal(v, 5), str(float(v)))      # main: str(float(val)), scale ignored
            self.assertEqual(IW._sql_literal(v), str(float(v)))
        self.assertEqual(IW._sql_literal(7), '7')
        self.assertEqual(IW._sql_literal(7, 4), '7')
        self.assertEqual(IW._insert_sql('stktrans', {'transqty': 0.1 + 0.2, 'newqty': 1e-05}),
                         'INSERT INTO stktrans (transqty, newqty) VALUES (0.30000000000000004, 1e-05)')

    def test_old_commit_rule(self):
        res, batch = _run(_purchase_invoice(), [_entry()], ['66180', '1', '1', '0', '1'])
        self.assertTrue(res['ok'])
        self.assertIn('select @err = @@error\nselect @after = 0\n', batch)
        self.assertIn('if @hdr = 1 and @lines = 1 and @after = 1 and @exn = 0 commit tran\nelse rollback tran\n', batch)
        self.assertNotIn('@@trancount', batch)
        self.assertNotIn('abs(@@error)', batch)

    @override_settings(WRITER_INSTANCE=False, PURCHASE_FIXED_LITERALS_ENABLED=True,
                       PURCHASE_STRICT_BATCH_ERROR_ENABLED=True)
    def test_switches_count_only_on_the_writer_instance(self):
        _, batch = _run(_purchase_invoice(), [_odd_entry(), _entry(1)], ['66180', '1', '2', '0', '1'])
        self.assertEqual(batch, _plus_d07(MAIN_PURCHASE_BATCH))

    @override_settings(PURCHASE_FIXED_LITERALS_ENABLED=True)
    def test_each_switch_alone(self):
        _, batch = _run(_purchase_invoice(), [_odd_entry(), _entry(1)], ['66180', '1', '2', '0', '1'])
        self.assertIn("'565', '565', 12.346, 1)", batch)                # itemsaleprice at 3 dp
        self.assertNotIn('@@trancount', batch)                         # PUR-3 still off
        with self.settings(PURCHASE_FIXED_LITERALS_ENABLED=False, PURCHASE_STRICT_BATCH_ERROR_ENABLED=True):
            _, batch = _run(_purchase_invoice(), [_odd_entry(), _entry(1)], ['66180', '1', '2', '0', '1'])
            self.assertIn('if @ok = 1 commit tran', batch)
            self.assertIn("'565', '565', 12.3456, 1)", batch)           # PUR-2 still off
