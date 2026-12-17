"""
D-07 (full audit 2026-11-15, S-3/S-4): the supplier purchase-invoice writer writes an INV<pk> tag into
stktransm.vf2 and looks it up (branch + doccode) before every post or retry. No SOFTECH contact: a fake
cursor answers the read-only lookups from an in-memory SOFTECH, and a fake write batch «commits» into it.
"""
import re
from contextlib import ExitStack
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings

from apps.invoices import writer
from apps.invoices.management.commands import invoice_tag_probe as probe_cmd
from apps.invoices.models import InvoiceLine, SupplierInvoice, VendorProfile
from .factories import make_branch, make_item


class FakeSoftech:
    """In-memory stktransm headers + a DB-API style connection for writer.lookup_tag / _q1."""

    def __init__(self, docs=None):
        self.docs = list(docs or [])
        self.queries = []

    def connection(self):
        return _FakeConn(self)

    def add(self, **doc):
        self.docs.append(doc)


class _FakeConn:
    def __init__(self, sw):
        self.sw = sw

    def cursor(self):
        return _FakeCursor(self.sw)

    def close(self):
        pass


class _FakeCursor:
    def __init__(self, sw):
        self.sw, self.rows, self.description = sw, [], [('docnumber',)]

    def execute(self, sql, params=None):
        p = list(params or [])
        self.sw.queries.append((sql, p))
        low = ' '.join(sql.lower().split())
        if 'vf2 = ?' in low:
            branch, doccode, tag = p
            self.rows = [(d['docnumber'],) for d in self.sw.docs
                         if d['branchcode'] == branch and d['doccode'] == doccode and d.get('vf2') == tag]
        elif 'docnumber2=?' in low:
            supp, doccode, dn2 = p
            self.rows = [(d['docnumber'], d.get('docvalue')) for d in self.sw.docs
                         if d.get('cust_branch_code') == supp and d['doccode'] == doccode
                         and int(d.get('docnumber2') or 0) == int(dn2)]
            self.description = [('docnumber',), ('docvalue',)]
        else:
            raise AssertionError(f'unexpected SOFTECH query in test: {sql}')

    def fetchall(self):
        return list(self.rows)

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def close(self):
        pass


@override_settings(INVOICE_WRITER_ENABLED=True, WRITER_INSTANCE=True)
class _Base(TestCase):
    def setUp(self):
        self.br = make_branch('المركز', '100')
        self.item = make_item(softech_id='90792')
        self.vendor = VendorProfile.objects.create(name='V', softech_personcode='5014', is_main=True)
        self.sw = FakeSoftech()
        self.batches = []

    def _inv(self, number='777', **kw):
        inv = SupplierInvoice.objects.create(branch=self.br, vendor=self.vendor, supplier_name='S',
                                             invoice_number=number, status='confirmed', **kw)
        InvoiceLine.objects.create(invoice=inv, item=self.item, manual_name='X',
                                   quantity=5, public_price=28, unit_price=22)
        return inv

    def _batch(self, *, lose_reply=False, docnumber=900, docvalue=110.0):
        """A fake _run_write_batch: «commits» a header carrying the invoice's tag, optionally losing the reply."""
        def run(conn, invoice, *a, **kw):
            self.batches.append(invoice.pk)
            self.sw.add(branchcode=invoice.softech_branchcode, doccode=invoice.softech_doccode,
                        docnumber=docnumber, vf2=writer.softech_token(invoice),
                        docnumber2=writer._docnumber2(invoice), cust_branch_code='5014', docvalue=docvalue)
            if lose_reply:
                raise RuntimeError('JZ006: Caught IOException: Connection reset')
            return {'ok': True, 'committed': True, 'docnumber': docnumber, 'existing': 0}
        return run

    def _push(self, inv, batch=None, force=False, signature=110.0):
        ok = {'ok': True, 'errors': [], 'warnings': [], 'notices': []}
        with ExitStack() as st:
            for p in (mock.patch.object(writer, 'build_plan', return_value={}),
                      mock.patch('apps.invoices.validations.validate_invoice', return_value=ok),
                      mock.patch.object(writer, 'branch_host', return_value='h'),
                      mock.patch.object(writer, 'compute', return_value=([], {})),
                      mock.patch('config.sybase.get_branch_connection', side_effect=lambda *a, **k: self.sw.connection()),
                      mock.patch('config.sybase.node_identity_error', return_value=''),   # audit PUR-1, own tests
                      mock.patch.object(writer, 'read_stkbal', return_value={}),
                      mock.patch.object(writer, 'read_supplier', return_value={'ptclassifcode': '1'}),
                      mock.patch.object(writer, '_our_invoice_signature', return_value=(signature, set(), 1, None)),
                      mock.patch.object(writer, '_run_write_batch', side_effect=batch or self._batch())):
                st.enter_context(p)
            return writer.push_final(inv, dry_run=False, force=force, usercode='1509')


class TagWrittenTests(_Base):
    def test_header_and_plan_carry_the_tag(self):
        inv = self._inv()
        self.assertEqual(writer.softech_token(inv), f'INV{inv.pk}')
        row = writer._header_row(inv, {'doc_value': 10}, 1, '1', '1509')
        self.assertEqual(row['vf2'], f'INV{inv.pk}')
        ret = self._inv(doc_kind='return', return_of_docnumber=500)
        self.assertEqual(writer._header_row(ret, {'doc_value': 10}, 1, '1', '1509')['vf2'], f'INV{ret.pk}')

    def test_unsaved_stand_in_has_no_tag(self):
        self.assertEqual(writer.softech_token(SupplierInvoice()), '')
        self.assertEqual(writer.softech_token(mock.Mock(pk=None)), '')

    def test_tag_fits_vf2(self):
        self.assertLessEqual(len(writer.softech_token(mock.Mock(pk=10 ** 11))), 15)
        self.assertEqual(writer.softech_token(mock.Mock(pk=10 ** 13)), '')      # would not fit: no tag

    def test_write_batch_inserts_the_tag_and_guards_on_it(self):
        inv = self._inv()
        tag = f'INV{inv.pk}'
        stmt = _Stmt([['901', '1', '1', '0', '1', '0', '0']])
        conn = mock.Mock()
        conn._conn.createStatement.return_value = stmt
        computed = [{'_line': inv.lines.first(), 'qty': 5.0, 'transprice': 22.0, 'itemsaleprice': 28.0,
                     'itemsalestax': 0.0, 'itemsaleprice_tax': 28.0, 'pharmacydiscp': 21.4286,
                     'additionaldiscp': 0.0, 'transprice_total': 110.0, 'origintaxp': 0.0}]
        with mock.patch.object(writer, '_finish_purchase_line'):
            res = writer._run_write_batch(conn, inv, computed, {'doc_value': 110.0}, '1', '1509', {'90792': 0.0},
                                          do_commit=True)
        sql = stmt.batch
        header_insert = next(l for l in sql.splitlines() if l.startswith('INSERT INTO stktransm '))
        self.assertIn('vf2', header_insert)
        self.assertIn(f"'{tag}'", header_insert)
        guard = f"from stktransm where branchcode = '100' and doccode = '10' and vf2 = '{tag}' and '{tag}' <> ''"
        self.assertIn(guard, sql)
        # the guard runs after the counter holdlock and before any insert
        self.assertLess(sql.index('holdlock'), sql.index(guard))
        self.assertLess(sql.index(guard), sql.index('INSERT INTO stktransm'))
        self.assertIn('if @exn = 0\nbegin\n', sql)
        self.assertIn('and @exn = 0 commit tran', sql)
        self.assertTrue(res['ok'])
        self.assertEqual((res['tag'], res['existing']), (tag, 0))

    @override_settings(WRITER_INSTANCE=True, PURCHASE_STRICT_BATCH_ERROR_ENABLED=True)
    def test_strict_batch_also_guards_on_the_tag(self):
        # audit PUR-3's strict batch (switch ON) carries the same guard, and a tag hit can never commit
        inv = self._inv()
        tag = f'INV{inv.pk}'
        stmt = _Stmt([['901', '1', '1', '0', '1', '0', '0']])
        conn = mock.Mock()
        conn._conn.createStatement.return_value = stmt
        computed = [{'_line': inv.lines.first(), 'qty': 5.0, 'transprice': 22.0, 'itemsaleprice': 28.0,
                     'itemsalestax': 0.0, 'itemsaleprice_tax': 28.0, 'pharmacydiscp': 21.4286,
                     'additionaldiscp': 0.0, 'transprice_total': 110.0, 'origintaxp': 0.0}]
        with mock.patch.object(writer, '_finish_purchase_line'):
            res = writer._run_write_batch(conn, inv, computed, {'doc_value': 110.0}, '1', '1509', {'90792': 0.0},
                                          do_commit=True)
        sql = stmt.batch
        guard = f"from stktransm where branchcode = '100' and doccode = '10' and vf2 = '{tag}' and '{tag}' <> ''"
        self.assertIn(guard, sql)
        self.assertLess(sql.index('holdlock'), sql.index(guard))
        self.assertLess(sql.index(guard), sql.index('if @exn = 0\nbegin\n'))
        self.assertLess(sql.index('if @exn = 0\nbegin\n'), sql.index('INSERT INTO stktransm'))
        self.assertIn('select @ok = case when @err = 0 and @@trancount > 0 and @hdr = 1', sql)
        self.assertIn('and @exn = 0 then 1 else 0 end', sql)
        self.assertIn('isnull(@ex, 0) as existing, isnull(@exn, 0) as existing_count', sql)
        self.assertTrue(res['ok'])
        self.assertEqual(res['tag'], tag)

    def test_in_batch_guard_hit_is_adopted(self):
        inv = self._inv(number='بدون رقم')

        def found(conn, invoice, *a, **kw):
            return {'ok': False, 'committed': False, 'docnumber': 0, 'existing': 4321, 'existing_count': 1}
        res = self._push(inv, batch=found)
        self.assertEqual((res['mode'], res['adopted_by'], res['docnumber']), ('idempotent', 'tag-in-batch', 4321))
        inv.refresh_from_db()
        self.assertEqual((inv.status, int(inv.softech_docnumber)), ('finalized', 4321))

    def test_attempt_is_stamped_before_sending(self):
        inv = self._inv()
        seen = {}

        def run(conn, invoice, *a, **kw):
            seen['attempt'] = SupplierInvoice.objects.get(pk=invoice.pk).erp_readback.get('attempt')
            return {'ok': True, 'committed': True, 'docnumber': 77, 'existing': 0}
        self._push(inv, batch=run)
        self.assertEqual(seen['attempt']['tag'], f'INV{inv.pk}')


class LostCommitRetryTests(_Base):
    def test_retry_after_lost_commit_adopts_and_does_not_repost(self):
        inv = self._inv()
        with self.assertRaises(RuntimeError):
            self._push(inv, batch=self._batch(lose_reply=True, docnumber=950))
        inv.refresh_from_db()
        self.assertEqual(inv.status, 'push_failed')
        self.assertTrue(inv.erp_error.startswith(writer.TIMEOUT_UNKNOWN))
        res = self._push(inv)
        self.assertEqual((res['mode'], res['docnumber'], res['adopted_by']), ('idempotent', 950, 'tag'))
        self.assertEqual(self.batches, [inv.pk])                     # posted once, never twice
        inv.refresh_from_db()
        self.assertEqual((inv.status, int(inv.softech_docnumber), inv.erp_error), ('finalized', 950, ''))
        self.assertEqual(inv.erp_readback['adopted']['by'], 'tag')

    def test_tag_lookup_is_scoped_to_branch_and_doccode(self):
        inv = self._inv()
        tag = f'INV{inv.pk}'
        self.sw.add(branchcode='130', doccode='10', docnumber=1, vf2=tag)    # another branch's sequence
        self.sw.add(branchcode='100', doccode='120', docnumber=2, vf2=tag)   # a return at this branch
        self.assertEqual(writer.lookup_tag(self.sw.connection(), inv), [])
        sql, params = self.sw.queries[-1]
        self.assertIn('branchcode = ?', sql)
        self.assertEqual(params, ['100', '10', tag])

    def test_find_posted_document_uses_the_tag(self):
        inv = self._inv(number='')
        self.sw.add(branchcode='100', doccode='10', docnumber=61, vf2=f'INV{inv.pk}')
        with mock.patch.object(writer, 'branch_host', return_value='h'), \
                mock.patch('config.sybase.get_branch_connection', return_value=self.sw.connection()):
            self.assertEqual(writer.find_posted_document(inv), 61)


class NumberlessSupplierTests(_Base):
    def test_numberless_retry_is_not_blocked_and_adopts(self):
        inv = self._inv(number='بدون رقم')
        self.assertEqual(writer._docnumber2(inv), 0)
        with self.assertRaises(RuntimeError):
            self._push(inv, batch=self._batch(lose_reply=True, docnumber=951))
        res = self._push(inv)                                         # no force needed: the tag decides
        self.assertEqual((res['mode'], res['docnumber']), ('idempotent', 951))
        self.assertEqual(self.batches, [inv.pk])

    def test_numberless_retry_posts_once_when_nothing_landed(self):
        inv = self._inv(number='ABC')

        def lost_before_commit(conn, invoice, *a, **kw):
            self.batches.append(invoice.pk)
            raise RuntimeError('socket closed')                       # nothing committed
        with self.assertRaises(RuntimeError):
            self._push(inv, batch=lost_before_commit)
        res = self._push(inv, batch=self._batch(docnumber=952))
        self.assertEqual((res['mode'], res['docnumber'], res['ok']), ('commit', 952, True))
        self.assertEqual(self.batches, [inv.pk, inv.pk])
        self.assertEqual(len([d for d in self.sw.docs if d.get('vf2') == f'INV{inv.pk}']), 1)

    def test_legacy_numberless_unknown_still_waits_for_a_person(self):
        inv = self._inv(number='ABC')
        inv.status, inv.erp_error = 'push_failed', writer.TIMEOUT_UNKNOWN + 'socket closed'   # pre-tag attempt
        inv.save(update_fields=['status', 'erp_error'])
        res = self._push(inv)
        self.assertEqual(res['mode'], 'timeout_unknown')
        self.assertEqual(self.batches, [])


class CollidingDigitsTests(_Base):
    def test_same_digits_without_our_tag_is_never_adopted(self):
        # another invoice of this supplier, «123/2», already in SOFTECH — same digits, even a near total
        self.sw.add(branchcode='100', doccode='10', docnumber=555, vf2=None, docnumber2=1232,
                    cust_branch_code='5014', docvalue=110.5)
        inv = self._inv(number='A-123-2')
        res = self._push(inv, signature=110.0)
        self.assertEqual(res['mode'], 'duplicate_mismatch')
        self.assertEqual(self.batches, [])                            # not posted over it either
        inv.refresh_from_db()
        self.assertEqual(inv.status, 'push_failed')
        self.assertIsNone(inv.softech_docnumber)
        self.assertTrue(inv.erp_error.startswith(writer.DUPLICATE_MISMATCH))

    def test_other_invoice_tag_is_not_ours(self):
        other = self._inv(number='123')
        self.sw.add(branchcode='100', doccode='10', docnumber=556, vf2=f'INV{other.pk}', docnumber2=0,
                    cust_branch_code='5014', docvalue=110.0)
        inv = self._inv(number='بدون رقم')
        res = self._push(inv, batch=self._batch(docnumber=557))
        self.assertEqual((res['mode'], res['docnumber']), ('commit', 557))

    def test_tag_on_two_documents_stops(self):
        inv = self._inv()
        for n in (1, 2):
            self.sw.add(branchcode='100', doccode='10', docnumber=n, vf2=f'INV{inv.pk}')
        res = self._push(inv)
        self.assertEqual(res['mode'], 'duplicate_mismatch')
        self.assertEqual(self.batches, [])


class LegacyUntaggedTests(_Base):
    """An attempt sent before the tag existed left an UNTAGGED document: only the old supplier-number +
    2 % check can find it, and it still does."""

    def _legacy(self, number='777'):
        inv = self._inv(number=number)
        inv.status, inv.erp_error = 'push_failed', writer.TIMEOUT_UNKNOWN + 'JZ0T3: Read operation timed out'
        inv.save(update_fields=['status', 'erp_error'])
        return inv

    def test_legacy_same_number_same_total_is_adopted(self):
        self.sw.add(branchcode='100', doccode='10', docnumber=600, vf2=None, docnumber2=777,
                    cust_branch_code='5014', docvalue=111.0)
        inv = self._legacy()
        res = self._push(inv, signature=110.0)
        self.assertEqual((res['mode'], res['docnumber'], res['adopted_by']),
                         ('idempotent', 600, 'legacy-supplier-number'))
        self.assertEqual(self.batches, [])

    def test_legacy_same_number_other_total_is_not_adopted(self):
        self.sw.add(branchcode='100', doccode='10', docnumber=601, vf2=None, docnumber2=777,
                    cust_branch_code='5014', docvalue=5000.0)
        inv = self._legacy()
        res = self._push(inv, signature=110.0)
        self.assertEqual(res['mode'], 'duplicate_mismatch')
        self.assertEqual(self.batches, [])

    def test_legacy_nothing_found_posts_with_the_tag(self):
        inv = self._legacy()
        res = self._push(inv, batch=self._batch(docnumber=602))
        self.assertEqual((res['mode'], res['docnumber']), ('commit', 602))
        self.assertEqual(self.sw.docs[-1]['vf2'], f'INV{inv.pk}')

    def test_tagged_attempt_is_not_legacy(self):
        inv = self._legacy()
        inv.erp_readback = {'attempt': {'tag': f'INV{inv.pk}'}}
        self.assertFalse(writer._legacy_unknown(inv))
        inv.erp_readback = {}
        self.assertTrue(writer._legacy_unknown(inv))


class _Stmt:
    """Fake java.sql.Statement: records the batch, returns one status row."""

    def __init__(self, rows):
        self.rows, self.batch, self.i = rows, None, -1

    def setQueryTimeout(self, s):
        pass

    def execute(self, batch):
        self.batch = batch
        return True

    def getResultSet(self):
        stmt = self

        class RS:
            def getMetaData(self):
                return mock.Mock(getColumnCount=mock.Mock(return_value=len(stmt.rows[0])))

            def next(self):
                stmt.i += 1
                return stmt.i < len(stmt.rows)

            def getObject(self, i):
                return stmt.rows[stmt.i][i - 1]

            def close(self):
                pass
        return RS()

    def getMoreResults(self):
        return False

    def getUpdateCount(self):
        return -1

    def close(self):
        pass


class ProbeCommandTests(_Base):
    def test_plan_only_without_run_connects_nothing(self):
        with mock.patch('config.sybase.get_branch_connection') as connect:
            call_command('invoice_tag_probe', '--branch', '100', '--supplier', '5014', '--item', '90792',
                         stdout=mock.Mock())
        connect.assert_not_called()

    @override_settings(INVOICE_WRITER_ENABLED=False)
    def test_run_needs_the_writer_flag(self):
        with mock.patch('config.sybase.get_branch_connection') as connect, self.assertRaises(CommandError):
            call_command('invoice_tag_probe', '--supplier', '5014', '--item', '90792', '--run', stdout=mock.Mock())
        connect.assert_not_called()

    @override_settings(SOFTECH_PROBES_ENABLED=False)
    def test_run_needs_the_probe_switch(self):
        with mock.patch('config.sybase.get_branch_connection') as connect, self.assertRaises(CommandError):
            call_command('invoice_tag_probe', '--supplier', '5014', '--item', '90792', '--run', stdout=mock.Mock())
        connect.assert_not_called()


    @override_settings(INVOICE_WRITER_ENABLED=True, WRITER_INSTANCE=True, SOFTECH_PROBES_ENABLED=True,
                       SYBASE_HOST='h')
    def test_run_refuses_another_branchs_database(self):
        # audit PUR-1: the probe runs only on the branch's own database, and stops before any read or batch
        conn = mock.MagicMock()
        with mock.patch('config.sybase.get_branch_connection', return_value=conn), \
                mock.patch('config.sybase.node_identity_error', return_value='wrong node') as ident, \
                mock.patch.object(writer, 'probe_invoice') as probe, \
                self.assertRaisesRegex(CommandError, 'wrong node'):
            call_command('invoice_tag_probe', '--branch', '100', '--supplier', '5014', '--item', '90792', '--run',
                         stdout=mock.Mock())
        ident.assert_called_once_with(conn, '100')
        probe.assert_not_called()
        conn.cursor.assert_not_called()
        self.assertFalse(SupplierInvoice.objects.filter(invoice_number=probe_cmd.PROBE_INVOICE_NUMBER).exists())

class ProbeHelpersTests(SimpleTestCase):
    def test_archived_or_blocked_items_are_refused(self):
        good = {'itemarchive': '0', 'itemnomoreuse': '0', 'itemtrans3': '0', 'itempartno': '0',
                'itemcostprice': '20', 'itemsaleprice': '28'}
        self.assertEqual(probe_cmd.check_item(good), [])
        self.assertTrue(probe_cmd.check_item(None))
        for k, v in (('itemarchive', '1'), ('itemnomoreuse', '1'), ('itemtrans3', '2'), ('itempartno', '1'),
                     ('itemcostprice', '0')):
            self.assertTrue(probe_cmd.check_item({**good, k: v}), k)

    def test_diff_sent_vs_read_back(self):
        sent = {'branchcode': "'100'", 'docnumber': '@dn', 'docdate': 'convert(datetime, getdate())',
                'docvalue': '110.0', 'vf2': "'INV7'", 'docnumber2': '0'}
        got = {'BRANCHCODE': '100', 'docnumber': '901', 'docvalue': '110.0000', 'vf2': 'INV7',
               'docnumber2': '0', 'personnewbal': '55.5'}
        d = probe_cmd.diff_sent(sent, got)
        self.assertEqual(d['differs'], {})
        self.assertEqual(d['set_by_softech'], {'personnewbal': '55.5'})   # docnumber was sent (@dn)
        d = probe_cmd.diff_sent({**sent, 'vf2': "'INV8'"}, got)
        self.assertEqual(d['differs'], {'vf2': ['INV8', 'INV7']})

    def test_probe_number_has_no_digits(self):
        self.assertFalse(re.search(r'\d', probe_cmd.PROBE_INVOICE_NUMBER))
