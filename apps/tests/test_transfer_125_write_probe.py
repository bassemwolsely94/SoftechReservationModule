"""
S0 task 4 — the rollback-only doc-125 insert (apps/transfers/writer_125.py::_write_tx) and its command
(manage.py probe_transfer_125_write). No SOFTECH connection: the batch runner is patched and the
generated SQL is checked as text (doc 42 §4–§5: one unchained batch, counter lastdocnumberout holdlock).
"""
import io
from datetime import date
from decimal import Decimal
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, override_settings

from apps.transfers import writer_125 as W


def _plan(n=2):
    lines = [W.Doc125Line(itemcode=c, qty=Decimal('1'), unit='pack', packqty=1, expiry=date(2028, 12, 31),
                          stock_before=Decimal('5'), cost=Decimal('187.5749'), saleprice=Decimal('230'),
                          saletax=Decimal('0'), listcost=Decimal('202.4'))
             for c in ('88792', '130983')[:n]]
    return W.Doc125Plan(branchcode='150', storecode='150', to_branchcode='170', to_storecode='170',
                        usercode='1509', lines=lines)


def _status_sets(n_lines=2, verified=1):
    """What the batch returns: the capture result sets, then the final status row."""
    empty = {'cols': [], 'rows': []}
    status = {'cols': ['docnumber', 'hdr', 'lines', 'err', 'verified'],
              'rows': [['26162', '1', str(n_lines), '0', str(verified)]]}
    return [empty] * len(W.CAPTURE_SETS) + [status]


class BatchSqlTests(SimpleTestCase):
    def test_probe_batch_never_commits(self):
        sql = W.batch_sql(_plan(), commit=False)
        low = sql.lower()
        self.assertNotIn('commit tran', low)
        self.assertIn('rollback tran', low)
        self.assertIn('set chained off', low)

    def test_docnumber_allocated_under_holdlock_in_same_tran(self):
        low = W.batch_sql(_plan(), commit=False).lower()
        begin, lock, first_insert = low.index('begin tran'), low.index('holdlock'), low.index('insert into')
        self.assertLess(begin, lock)
        self.assertLess(lock, first_insert)
        self.assertIn("select @dn = lastdocnumberout + 1 from lastdocnumbers holdlock where branchcode = '150'", low)
        # PROVEN by the rollback probe 2026-11-29: tr_stktransm writes lastdocnumberout itself; updating it
        # ourselves makes the trigger refuse «Error On OUT S/No». So the default batch never touches it.
        self.assertNotIn('update lastdocnumbers', low)
        self.assertEqual(W.DEFAULT_COUNTER_MODE, 'none')

    def test_inserts_use_the_allocated_number_and_native_columns(self):
        low = W.batch_sql(_plan(), commit=False).lower()
        self.assertEqual(low.count('insert into stktransm'), 1)
        self.assertEqual(low.count('insert into stktrans '), 2)
        self.assertIn('@dn', low.split('insert into stktransm')[1].split(')')[1])     # docnumber = @dn
        self.assertIn('convert(datetime, convert(char(8), getdate(), 112))', low)       # docdate today midnight

    @override_settings(WRITER_INSTANCE=True, TRANSFER_125_WRITER_ENABLED=False)
    def test_commit_refused_while_switch_off(self):
        # S2 task 3 built the guards (S2_GUARDS_BUILT = True): the switch is now the only gate left here
        with self.assertRaises(W.WriterDisabled) as cm:
            W.batch_sql(_plan(2), commit=True)
        self.assertIn('TRANSFER_125_WRITER_ENABLED is off', str(cm.exception))
        W.batch_sql(_plan(2), commit=False)          # the probe still builds

    @override_settings(WRITER_INSTANCE=True, TRANSFER_125_WRITER_ENABLED=True)
    def test_commit_only_when_counts_match(self):
        with mock.patch.object(W, 'S2_GUARDS_BUILT', True):      # the SQL shape, as S2 will use it
            low = W.batch_sql(_plan(2), commit=True).lower()
        self.assertIn('if @ok = 1 commit tran', low)
        self.assertIn('else rollback tran', low)
        self.assertIn('select @ok = case when @exn = 0 and @hdr = 1 and @lines = 2 and @err = 0 '
                      'and @@trancount > 0 then 1', low)

    def test_ok_expression_requires_no_error(self):
        # R17: a batch whose insert raised an error (@err <> 0) must never commit, even when the counts match
        for commit in (False, True):
            with self.settings(WRITER_INSTANCE=True, TRANSFER_125_WRITER_ENABLED=True):
                low = W.batch_sql(_plan(2), commit=commit).lower()
            ok_line = [l for l in low.splitlines() if l.startswith('select @ok = ')][0]
            self.assertIn('and @err = 0', ok_line)

    def test_counter_modes(self):
        def order(mode):
            low = W.batch_sql(_plan(), commit=False, counter_mode=mode).lower()
            upd = low.find('update lastdocnumbers set lastdocnumberout')
            return upd, low.index('insert into stktransm')
        upd, ins = order('before')
        self.assertLess(upd, ins)
        upd, ins = order('after')
        self.assertGreater(upd, ins)
        upd, _ = order('none')
        self.assertEqual(upd, -1)                                  # the trigger is left to write the counter
        with self.assertRaises(ValueError):
            W.batch_sql(_plan(), commit=False, counter_mode='sideways')

    def test_table_dumped_now_and_stage_markers(self):
        low = W.batch_sql(_plan(), commit=False, table_dumped_now=True, markers=True).lower()
        header_values = low.split('insert into stktransm')[1].split('\n')[0]
        self.assertIn('getdate()', header_values.split('table_dumped')[0] + header_values)  # table_dumped now
        for s in ("select 'stage allocated'", "select 'stage header inserted'", "select 'stage line 2 inserted'"):
            self.assertIn(s, low)
        self.assertNotIn('commit tran', low)

    def test_probe_variant_reports_stages_and_error(self):
        sets = [{'cols': ['stage'], 'rows': [['stage allocated']]},
                {'cols': ['stage'], 'rows': [['stage counter updated']]}]
        with mock.patch.object(W, '_run_sets_partial', return_value=(sets, 'Error On OUT S/No')), \
                mock.patch.object(W, '_safety_rollback') as safety:
            res = W.probe_variant(object(), _plan(), counter_mode='before', table_dumped_now=False)
        self.assertEqual(res['stages'], ['stage allocated', 'stage counter updated'])
        self.assertEqual(res['error'], 'Error On OUT S/No')
        safety.assert_called_once()

    def test_commit_refused_while_switch_off(self):
        with self.assertRaises(W.WriterDisabled):
            W.batch_sql(_plan(), commit=True)

    def test_itemcodes_must_be_plain(self):
        bad = _plan(1)
        bad.lines[0].itemcode = "88792'; drop table stktrans --"
        with self.assertRaises(ValueError):
            W.batch_sql(bad, commit=False)


class GuardSqlTests(SimpleTestCase):
    def _ref_plan(self):
        p = _plan()
        p.reference = 'TR42'
        return p

    def test_batch_guard_after_holdlock_before_insert(self):
        low = W.batch_sql(self._ref_plan(), commit=False).lower()
        self.assertLess(low.index('holdlock'), low.index("vf2 = 'tr42'"))
        self.assertLess(low.index("vf2 = 'tr42'"), low.index('insert into stktransm'))
        self.assertLess(low.index('set lock wait 30'), low.index('begin tran'))
        self.assertIn('if @exn = 0', low)
        commit_line = [l for l in low.splitlines() if l.startswith('select @ok = ')][0]
        self.assertIn('@exn = 0 and @hdr = 1', commit_line)
        self.assertEqual(W.LOCK_WAIT_SECONDS, 30)

    def test_every_insert_guarded_by_trancount(self):
        sql = W.batch_sql(self._ref_plan(), commit=False)
        inserts = [l for l in sql.splitlines() if 'insert into' in l.lower()]
        self.assertEqual(len(inserts), 3)
        for l in inserts:
            head = l.lower().split('insert into')[0]
            self.assertIn('@@trancount > 0', head)
            self.assertIn('@exn = 0', head)
            if 'insert into stktrans ' in l.lower():
                self.assertIn('@err = 0', head)
        low = sql.lower()
        self.assertLess(low.index('insert into stktransm'), low.index('select @err = @@error'))
        self.assertLess(low.index('select @err = @@error'), low.index('insert into stktrans '))

    def test_counter_bumps_guarded(self):
        for mode in ('before', 'after'):
            sql = W.batch_sql(self._ref_plan(), commit=False, counter_mode=mode)
            bumps = [l for l in sql.splitlines() if l.lower().startswith('if') and 'update lastdocnumbers' in l.lower()]
            self.assertEqual(len(bumps), 1, mode)
            self.assertIn('@@trancount > 0', bumps[0])
            self.assertEqual([l for l in sql.splitlines() if l.startswith('update lastdocnumbers')], [], mode)

    def test_verified_is_ok_flag(self):
        low = W.batch_sql(self._ref_plan(), commit=False).lower()
        self.assertRegex(low, r'select @ok = case when .*@@trancount > 0 then 1 else 0 end')
        self.assertIn('if @ok = 1 rollback tran', low)
        self.assertIn('@ok as verified', low)
        self.assertNotIn('case when @exn = 0 and @hdr = 1 and @lines = 2 then 1 else 0 end as verified', low)
        self.assertRegex(low, r'select @ok = case when @exn = 0 and @hdr = 1 and @lines = \d+ and @err = 0 ')

    def test_batch_no_reference_no_guard_query(self):
        low = W.batch_sql(_plan(), commit=False).lower()
        self.assertNotIn('vf2 =', low)
        self.assertIn('select @exn = 0', low)

    def test_guard_echo_requires_rollback(self):
        with self.assertRaises(ValueError):
            W.batch_sql(self._ref_plan(), commit=True, guard_echo=True)
        low = W.batch_sql(self._ref_plan(), commit=False, guard_echo=True).lower()
        self.assertIn('select @again = count(*) from stktransm', low)
        self.assertLess(low.index('select * from stktrans where'), low.index('select @again'))
        self.assertNotIn('select @again', W.batch_sql(self._ref_plan(), commit=False).lower())


class WriteTxTests(SimpleTestCase):
    def test_write_tx_parses_existing(self):
        sets = _status_sets()
        sets[-1] = {'cols': ['docnumber', 'hdr', 'lines', 'err', 'verified', 'existing', 'existing_count',
                             'guard_again'],
                    'rows': [['26200', '0', '0', '0', '0', '26188', '1', '-1']]}
        with mock.patch.object(W, '_run_sets', return_value=sets), mock.patch.object(W, '_safety_rollback'):
            res = W._write_tx(object(), _plan(), commit=False)
        self.assertEqual((res['existing'], res['existing_count'], res['guard_again']), (26188, 1, -1))
        self.assertIs(res['verified'], False)
        self.assertIs(res['committed'], False)

    def test_timeout_is_passed_to_run_sets(self):
        with mock.patch.object(W, '_run_sets', return_value=_status_sets()) as run,                 mock.patch.object(W, '_safety_rollback'):
            W._write_tx(object(), _plan(), commit=False, timeout=90)
        self.assertEqual(run.call_args.kwargs.get('timeout'), 90)

    def test_probe_never_commits_and_reports(self):
        with mock.patch.object(W, '_run_sets', return_value=_status_sets()) as run, \
                mock.patch.object(W, '_safety_rollback') as safety:
            res = W._write_tx(object(), _plan(), commit=False)
        self.assertFalse(res['committed'])
        self.assertEqual((res['docnumber'], res['hdr'], res['lines'], res['verified']), (26162, 1, 2, True))
        self.assertNotIn('commit tran', run.call_args[0][1].lower())
        safety.assert_called_once()                      # always clears any open transaction afterwards

    def test_rollback_on_exception(self):
        with mock.patch.object(W, '_run_sets', side_effect=RuntimeError('trigger error 2732')), \
                mock.patch.object(W, '_safety_rollback') as safety, self.assertRaises(RuntimeError):
            W._write_tx(object(), _plan(), commit=False)
        safety.assert_called_once()

    @override_settings(WRITER_INSTANCE=True, TRANSFER_125_WRITER_ENABLED=True)
    def test_commit_true_with_count_mismatch_is_not_committed(self):
        with mock.patch.object(W, '_run_sets', return_value=_status_sets(n_lines=1, verified=0)), \
                mock.patch.object(W, 'S2_GUARDS_BUILT', True), \
                mock.patch.object(W, '_safety_rollback'):
            res = W._write_tx(object(), _plan(2), commit=True)
        self.assertFalse(res['committed'])


    # ── M5: the status row is found by its columns, never just «the last set» ──
    def test_status_row_found_by_columns_not_position(self):
        sets = _status_sets()
        sets.append({'cols': ['stray'], 'rows': [['1']]})        # a set after the status row
        with mock.patch.object(W, '_run_sets', return_value=sets), mock.patch.object(W, '_safety_rollback'):
            res = W._write_tx(object(), _plan(), commit=False)
        self.assertTrue(res['status_found'])
        self.assertEqual((res['docnumber'], res['hdr'], res['lines'], res['verified']), (26162, 1, 2, True))
        self.assertEqual(set(res['capture']), set(W.CAPTURE_SETS))  # the nine sets BEFORE the status row

    @override_settings(WRITER_INSTANCE=True, TRANSFER_125_WRITER_ENABLED=True)
    def test_no_status_row_is_never_committed(self):
        sets = _status_sets()
        # the last set looks like a success row by position, but has no docnumber/verified columns
        sets[-1] = {'cols': ['a', 'b', 'c', 'd', 'e'], 'rows': [['26162', '1', '2', '0', '1']]}
        with mock.patch.object(W, '_run_sets', return_value=sets), mock.patch.object(W, '_safety_rollback'):
            res = W._write_tx(object(), _plan(2), commit=True)
        self.assertFalse(res['status_found'])
        self.assertFalse(res['committed'])
        self.assertIs(res['verified'], False)
        self.assertEqual(res['capture'], {})

    def test_header_capture_set_is_not_the_status_row(self):
        # the header capture (select * from stktransm) has docnumber but no verified column
        sets = _status_sets()
        sets.pop()                                                 # status row lost
        with mock.patch.object(W, '_run_sets', return_value=sets), mock.patch.object(W, '_safety_rollback'):
            res = W._write_tx(object(), _plan(), commit=False)
        self.assertFalse(res['status_found'])


class CommandTests(SimpleTestCase):
    @override_settings(SOFTECH_PROBES_ENABLED=False)
    def test_command_refuses_without_probe_switch(self):
        with mock.patch('apps.transfers.management.commands.probe_transfer_125._connect') as connect, \
                self.assertRaises(CommandError):
            call_command('probe_transfer_125_write', branch='150', like_doc=26122, confirm=True, stdout=io.StringIO())
        connect.assert_not_called()

    @override_settings(SOFTECH_PROBES_ENABLED=True, WRITER_INSTANCE=True)
    def test_command_needs_confirm(self):
        with mock.patch('apps.transfers.management.commands.probe_transfer_125._connect') as connect, \
                self.assertRaises(CommandError):
            call_command('probe_transfer_125_write', branch='150', like_doc=26122, stdout=io.StringIO())
        connect.assert_not_called()


class StampCommandTests(SimpleTestCase):
    @override_settings(SOFTECH_PROBES_ENABLED=True, WRITER_INSTANCE=True)
    def test_stamp_must_match_pattern(self):
        for bad in ('X;drop', 'TR', 'TR' + '1' * 14, 'tr5'):
            with mock.patch('apps.transfers.management.commands.probe_transfer_125._connect') as connect,                     self.assertRaises(CommandError):
                call_command('probe_transfer_125_write', branch='150', like_doc=26122, confirm=True, stamp=bad,
                             stdout=io.StringIO())
            connect.assert_not_called()


class ManifestTests(SimpleTestCase):
    def test_manifest_registers_the_write_site(self):
        from apps.tests.security.softech_write_manifest import WRITE_SITES
        site = WRITE_SITES['apps/transfers/writer_125.py::batch_sql']       # the scanner finds the SQL here
        self.assertEqual(site.flag, 'TRANSFER_125_WRITER_ENABLED')
        # The pack click writes live once the switch is on; the read-only rehearsal is
        # preview-125 plus the rollback probe, and the switch (default OFF) is the gate.
        self.assertFalse(site.dry_run_default)
        self.assertIn('stktrans', site.tables)

    def test_switch_registered_off_by_default(self):
        from django.conf import settings
        from config.writers import WRITER_FLAGS
        self.assertIn('TRANSFER_125_WRITER_ENABLED', WRITER_FLAGS)
        self.assertFalse(getattr(settings, 'TRANSFER_125_WRITER_ENABLED'))
