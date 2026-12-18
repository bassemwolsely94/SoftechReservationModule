"""
apps/tests/test_reconciliation_holdlock.py

Full project audit 2026-11-15, finding S-2 / decision D-06: the A/P allocation (سداد) writer
re-reads the invoice INSIDE its SOFTECH transaction with HOLDLOCK (full key, never a bare
docnumber), re-runs the chequestrans duplicate-link guard there, refuses and rolls back when
the remaining balance no longer covers the allocation (recording planned vs live values), and
raises stktransm.docvaluepay RELATIVELY (docvaluepay = docvaluepay + amount) with a row count
of exactly 1. SOFTECH is an in-memory fake with real transaction semantics.
"""
from decimal import Decimal as D
from unittest import mock

from django.test import TestCase, override_settings

from apps.finance import recon_writer as W
from apps.finance.models import Allocation, ReconAuditEvent
from .test_reconciliation_atomic import _TxFake
from .test_reconciliation_writer import _setup


class _LoggedTx(_TxFake):
    """_TxFake that also logs BEGIN / COMMIT / ROLLBACK next to the statements, and can lose
    the reply to COMMIT (the server committed, the client saw an error)."""

    def __init__(self, *a, lose_commit_reply=False, on_holdlock=None, **kw):
        super().__init__(*a, **kw)
        self.lose_commit_reply = lose_commit_reply
        self.on_holdlock = on_holdlock

    def begin(self):
        self.log.append('BEGIN')
        super().begin()

    def commit(self):
        self.log.append('COMMIT')
        super().commit()
        if self.lose_commit_reply:
            self.lose_commit_reply = False
            raise RuntimeError('JZ0C0: Connection is already closed')

    def rollback(self):
        self.log.append('ROLLBACK')
        super().rollback()

    def execute(self, sql):
        out = super().execute(sql)
        if self.on_holdlock and 'stktransm HOLDLOCK' in sql:
            self.on_holdlock(self)
        return out


def _index(log, needle):
    return next(i for i, s in enumerate(log) if needle in s)


@override_settings(AP_RECONCILE_WRITER_ENABLED=True)
class InTransactionReadTests(TestCase):

    def push(self, fake, alloc, **kw):
        with mock.patch('config.sybase.get_sybase_connection', return_value=fake):
            return W.push_allocation(alloc, dry_run=False, **kw)

    def test_normal_write_reads_locked_inside_the_transaction_and_updates_relatively(self):
        _, inv, pay, alloc = _setup(amount='840', doc_value='840')
        fake = _LoggedTx()
        res = self.push(fake, alloc)

        self.assertTrue(res['written'])
        self.assertEqual(res['rowcount'], 1)
        self.assertEqual(fake.paid, D('840'))
        self.assertEqual(len(fake.rows), 1)
        log = fake.log
        begin, commit = log.index('BEGIN'), log.index('COMMIT')
        read = _index(log, 'FROM SOFTECHDB9.dbo.stktransm HOLDLOCK')
        guard = _index(log, 'FROM SOFTECHDB9.dbo.chequestrans HOLDLOCK')
        insert = _index(log, 'INSERT INTO SOFTECHDB9.dbo.chequestrans')
        update = _index(log, 'UPDATE SOFTECHDB9.dbo.stktransm')
        self.assertTrue(begin < read < guard < insert < update < commit, log)
        # the full key, never a bare docnumber
        for i in (read, guard, update):
            for part in ("branchcode='130'", "doccode='10'", 'docnumber=12362', "docdate='9-17-2026 0:0:0.000'"):
                self.assertIn(part, log[i])
        # relative, compare-and-set on the value the locked read saw
        self.assertIn('docvaluepay=ISNULL(docvaluepay,0)+840', log[update])
        self.assertIn('ABS(ISNULL(docvaluepay,0)-0)', log[update])
        alloc.refresh_from_db()
        self.assertEqual(alloc.origin, Allocation.ORIGIN_WRITTEN)

    def test_balance_that_changed_but_still_covers_is_written_on_top_of_the_live_value(self):
        # the plan (mirror) saw 0 paid; SOFTECH now holds 200 of 1,040 — 840 still fits
        _, inv, pay, alloc = _setup(amount='840', doc_value='1040', doc_value_pay='0')
        fake = _LoggedTx(docvalue='1040', docvaluepay='200')
        res = self.push(fake, alloc)
        self.assertTrue(res['written'])
        self.assertEqual(fake.paid, D('1040'))                    # 200 + 840, not 0 + 840
        self.assertEqual(fake.rows[-1]['paid'], D('840'))         # owed before = 1040 − 200
        self.assertEqual(res['fatcurrentstatus'], '90')

    def test_balance_that_no_longer_covers_is_a_rolled_back_conflict(self):
        # planned: 0 of 840 paid; between plan and write someone paid 300 natively
        _, inv, pay, alloc = _setup(amount='840', doc_value='840', doc_value_pay='0')
        fake = _LoggedTx(docvaluepay='300')
        with self.assertRaises(W.ReconWriteConflict) as cm:
            self.push(fake, alloc)

        self.assertEqual(fake.rows, [])                           # nothing written
        self.assertEqual(fake.paid, D('300'))
        self.assertIn('ROLLBACK', fake.log)
        self.assertNotIn('COMMIT', fake.log)
        self.assertFalse(any(s.startswith(('INSERT', 'UPDATE')) for s in fake.log), fake.log)
        detail = cm.exception.detail
        self.assertEqual(detail['reason'], 'balance_changed')
        self.assertEqual(detail['planned'], {'docvalue': '840', 'docvaluepay': '0', 'remaining': '840'})
        self.assertEqual(detail['live'], {'docvalue': '840', 'docvaluepay': '300', 'remaining': '540'})
        ev = ReconAuditEvent.objects.get(action='allocation_write_conflict', allocation=alloc)
        self.assertEqual(ev.after_state['conflict'], detail)
        self.assertIn('rolled_back_before_write', ev.after_state['steps'])
        alloc.refresh_from_db()
        self.assertEqual(alloc.origin, Allocation.ORIGIN_APPROVED)
        # a conflict is not a failed attempt: the half-write repair must never claim it
        self.assertFalse(ReconAuditEvent.objects.filter(action='allocation_write_failed', allocation=alloc).exists())

    def test_rowcount_zero_rolls_the_link_back(self):
        _, inv, pay, alloc = _setup()
        fake = _LoggedTx(zero_rowcount=True)
        with self.assertRaises(W.ReconWriteError) as cm:
            self.push(fake, alloc)
        self.assertNotIsInstance(cm.exception, W.ReconWriteIntegrityError)   # rollback proven
        self.assertIn('expected exactly 1', str(cm.exception))
        self.assertEqual(fake.rows, [])                                        # the INSERT undone
        self.assertEqual(fake.paid, D('0'))
        ev = ReconAuditEvent.objects.get(action='allocation_write_failed', allocation=alloc)
        self.assertEqual(ev.after_state['rowcount'], 0)
        alloc.refresh_from_db()
        self.assertEqual(alloc.origin, Allocation.ORIGIN_APPROVED)

    def test_header_moved_after_the_read_matches_no_row(self):
        # belt and braces under HOLDLOCK: if the header ever moved after the locked read, the
        # compare-and-set WHERE matches nothing (row count 0) and the whole write rolls back
        _, inv, pay, alloc = _setup()
        fake = _LoggedTx(on_holdlock=lambda f: setattr(f, 'paid', D('100')))
        with self.assertRaises(W.ReconWriteError):
            self.push(fake, alloc)
        self.assertEqual(fake.rows, [])

    def test_retry_after_an_unknown_outcome_never_links_twice(self):
        _, inv, pay, alloc = _setup()
        fake = _LoggedTx(lose_commit_reply=True)
        # 1st attempt: SOFTECH committed, the reply was lost → the writer cannot prove a
        # rollback and stops (the row and the raised header are really there)
        with self.assertRaises(W.ReconWriteIntegrityError):
            self.push(fake, alloc)
        self.assertEqual(len(fake.rows), 1)
        self.assertEqual(fake.paid, D('840'))
        alloc.refresh_from_db()
        self.assertEqual(alloc.origin, Allocation.ORIGIN_APPROVED)

        # 2nd attempt: the link is found and recorded — no second INSERT, no second raise
        fake.log.clear()
        res = self.push(fake, alloc)
        self.assertTrue(res['already_present'])
        self.assertEqual(len(fake.rows), 1)
        self.assertEqual(fake.paid, D('840'))
        self.assertFalse(any(s.startswith(('INSERT', 'UPDATE')) for s in fake.log), fake.log)
        alloc.refresh_from_db()
        self.assertEqual(alloc.origin, Allocation.ORIGIN_WRITTEN)

    def test_guard_inside_the_transaction_holds_even_when_the_routing_read_is_skipped(self):
        # force=True skips the routing read; the in-transaction guard still refuses a second link
        _, inv, pay, alloc = _setup()
        fake = _LoggedTx(docvaluepay='840', existing=[
            {'cheqsno': 51684, 'now': D('840'), 'paid': D('840'), 'inv': True}])
        with self.assertRaises(W.ReconWriteConflict) as cm:
            self.push(fake, alloc, force=True)
        self.assertEqual(cm.exception.detail['reason'], 'link_present')
        self.assertEqual(len(fake.rows), 1)
        self.assertEqual(fake.paid, D('840'))
        self.assertIn('ROLLBACK', fake.log)

    def test_top_up_reads_locked_and_raises_relatively(self):
        _, inv, pay, alloc = _setup()
        fake = _LoggedTx(docvaluepay='300', existing=[
            {'cheqsno': 51684, 'now': D('300'), 'paid': D('840'), 'inv': True}])
        ReconAuditEvent.objects.create(action='allocation_written', allocation=alloc)
        res = self.push(fake, alloc)
        self.assertEqual(res['topped_up'], '540')
        self.assertEqual(fake.paid, D('840'))
        log = fake.log
        self.assertTrue(log.index('BEGIN') < _index(log, 'stktransm HOLDLOCK')
                        < _index(log, 'UPDATE SOFTECHDB9.dbo.stktransm') < log.index('COMMIT'), log)
        self.assertIn('docvaluepay=ISNULL(docvaluepay,0)+540', log[_index(log, 'UPDATE SOFTECHDB9.dbo.stktransm')])


@override_settings(AP_RECONCILE_WRITER_ENABLED=True)
class RollbackProbeCoreTests(TestCase):
    """_write_in_tran(commit=False) is what ap_allocation_probe runs: the real statements,
    inspected inside the transaction, then always rolled back."""

    def test_probe_core_writes_inspects_and_rolls_back(self):
        _, inv, pay, alloc = _setup()
        fake = _LoggedTx()
        plan = W.build_plan(alloc)
        result = {'steps': []}
        cur = fake.cursor()
        W._write_in_tran(fake, cur, alloc, plan, result, commit=False,
                         inspect=lambda: {'paid': str(fake.paid), 'rows': len(fake.rows)})
        self.assertEqual(result['inspect'], {'paid': '840', 'rows': 1})   # the write landed in-tran
        self.assertEqual(result['rowcount'], 1)
        self.assertIn('probe_rolled_back', result['steps'])
        self.assertNotIn('COMMIT', fake.log)
        self.assertEqual((fake.paid, fake.rows), (D('0'), []))            # and was rolled back
        alloc.refresh_from_db()
        self.assertEqual(alloc.origin, Allocation.ORIGIN_APPROVED)


class ProbeCommandTests(TestCase):
    """manage.py ap_allocation_probe: plan only without --run; refuses unless the writer is
    allowed; with --run it writes inside the transaction and always rolls back."""

    def _call(self, *args):
        from io import StringIO
        from django.core.management import call_command
        out = StringIO()
        call_command('ap_allocation_probe', *args, stdout=out)
        return out.getvalue()

    def test_plan_only_without_run_never_connects(self):
        _, inv, pay, alloc = _setup()
        with mock.patch('config.sybase.get_sybase_connection') as connect:
            out = self._call('--allocation', str(alloc.pk))
        connect.assert_not_called()
        self.assertIn('Plan only', out)

    @override_settings(AP_RECONCILE_WRITER_ENABLED=False)
    def test_run_refused_when_the_writer_is_not_allowed(self):
        from django.core.management.base import CommandError
        _, inv, pay, alloc = _setup()
        with mock.patch('config.sybase.get_sybase_connection') as connect:
            with self.assertRaises(CommandError):
                self._call('--allocation', str(alloc.pk), '--run')
        connect.assert_not_called()

    def test_refuses_an_allocation_that_is_not_approved(self):
        from django.core.management.base import CommandError
        _, inv, pay, alloc = _setup()
        Allocation.objects.filter(pk=alloc.pk).update(origin=Allocation.ORIGIN_WRITTEN)
        with self.assertRaises(CommandError):
            self._call('--allocation', str(alloc.pk))

    @override_settings(AP_RECONCILE_WRITER_ENABLED=True)
    def test_run_writes_in_tran_and_rolls_back(self):
        import json
        from apps.finance.management.commands import ap_allocation_probe as P
        _, inv, pay, alloc = _setup(amount='840')
        fake = _LoggedTx()

        def rows(cur, table, key):            # whole-row reads, from the fake's state
            if table == 'stktransm':
                return {'docvalue': str(fake.docvalue), 'docvaluepay': str(fake.paid)}
            hit = [r for r in fake.rows if r['inv']]
            return {'docvaluepaynow': str(hit[-1]['now'])} if hit else None

        with mock.patch('config.sybase.get_sybase_connection', return_value=fake), \
                mock.patch.object(P, '_row_dict', side_effect=rows):
            out = self._call('--allocation', str(alloc.pk), '--amount', '0.01', '--run')
        report = json.loads(out[out.index('{\n  "probe"'):out.rindex('}') + 1])['probe']
        self.assertEqual(report['outcome'], 'written_in_tran')
        self.assertEqual(report['rowcount_reported'], 1)
        self.assertEqual(report['stktransm_columns_changed_in_tran'],
                         {'docvaluepay': {'before': '0', 'after': '0.01'}})
        self.assertTrue(report['rows_restored_after_rollback'])
        self.assertEqual(report['stktransm_diff_after_rollback'], {})
        self.assertNotIn('COMMIT', fake.log)
        self.assertEqual((fake.paid, fake.rows), (D('0'), []))
        alloc.refresh_from_db()
        self.assertEqual((alloc.origin, alloc.amount), (Allocation.ORIGIN_APPROVED, D('840')))
