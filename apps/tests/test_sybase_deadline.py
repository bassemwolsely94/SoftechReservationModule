"""Column types come from the row-format header (getColumnTypeName ran a hidden statement
that buffered the whole open result and could hang on a dropped branch), and stale
StockExpirySyncRun cleanup — 2026-10-27 the expiry sweep hung for hours mid-metadata-read."""
from datetime import timedelta
from unittest import mock

from django.test import SimpleTestCase, TestCase
from django.utils import timezone

import config.sybase as sy
from apps.batches.models import StockExpirySyncRun
from apps.tests.test_sales_customer_link import FakeConn as _SalesConn, _sale


class CursorColumnTypeTests(SimpleTestCase):

    def _cursor(self, codes):
        cur = sy.CursorWrapper('conn')
        meta = mock.Mock(getColumnCount=mock.Mock(return_value=len(codes)),
                         getColumnType=mock.Mock(side_effect=codes))
        cur._rs = mock.Mock(getMetaData=mock.Mock(return_value=meta))
        return cur, meta

    def test_types_come_from_the_header_codes_never_the_name_lookup(self):
        # varchar, char, text, datetime, decimal, numeric, int, smallint, tinyint, float, image
        cur, meta = self._cursor([12, 1, -1, 93, 3, 2, 4, 5, -6, 8, -4])
        self.assertEqual(cur._ensure_col_types(), [
            'varchar', 'char', 'text', 'datetime', 'decimal', 'numeric',
            'int', 'smallint', 'tinyint', 'double', 'other'])
        cur._ensure_col_types()                                      # cached
        self.assertEqual(meta.getColumnType.call_count, 11)
        meta.getColumnTypeName.assert_not_called()

    def test_rows_convert_by_family(self):
        cur, _ = self._cursor([4, 3, 8])
        cur._rs.getObject = mock.Mock(side_effect=['7', '12.50', '0.25'])
        self.assertEqual(cur._convert_row(cur._ensure_col_types()), [7, 12.5, 0.25])


class FetchTimeoutTests(SimpleTestCase):
    """The query timeout is one deadline over the whole read, so once rows are back the
    statement gets the longer fetch budget (items needs ~46 s; the default is 30)."""

    def _run(self, **kw):
        stmt = mock.Mock(execute=mock.Mock(return_value=True))
        conn = mock.Mock(createStatement=mock.Mock(return_value=stmt))
        cur = sy.CursorWrapper(conn)
        cur._execute('SELECT 1', None, kw.get('timeout'))
        return [c.args[0] for c in stmt.setQueryTimeout.call_args_list]

    def test_rows_get_the_fetch_budget_after_the_query_deadline(self):
        self.assertEqual(self._run(), [sy.SYBASE_QUERY_TIMEOUT_SECONDS, sy.SYBASE_FETCH_TIMEOUT_SECONDS])

    def test_a_longer_caller_timeout_is_kept(self):
        self.assertEqual(self._run(timeout=1800), [1800, 1800])

    def test_no_result_set_no_rearm(self):
        stmt = mock.Mock(execute=mock.Mock(return_value=False))
        cur = sy.CursorWrapper(mock.Mock(createStatement=mock.Mock(return_value=stmt)))
        cur._execute('SET ROWCOUNT 0', None, None)
        stmt.setQueryTimeout.assert_called_once_with(sy.SYBASE_QUERY_TIMEOUT_SECONDS)


class StaleExpiryRunTests(TestCase):

    def test_old_running_runs_are_failed_recent_and_finished_kept(self):
        old = StockExpirySyncRun.objects.create(triggered_by='t')
        recent = StockExpirySyncRun.objects.create(triggered_by='t')
        done = StockExpirySyncRun.objects.create(triggered_by='t', status='success')
        StockExpirySyncRun.objects.filter(pk__in=[old.pk, done.pk]).update(
            started_at=timezone.now() - timedelta(hours=5))

        self.assertEqual(StockExpirySyncRun.fail_stale(), 1)

        old.refresh_from_db(); recent.refresh_from_db(); done.refresh_from_db()
        self.assertEqual(old.status, 'failed')
        self.assertIsNotNone(old.finished_at)
        self.assertIn('fatal', old.detail)
        self.assertEqual(recent.status, 'running')
        self.assertEqual(done.status, 'success')

    def test_command_closes_stale_runs_before_sweeping(self):
        old = StockExpirySyncRun.objects.create(triggered_by='t')
        StockExpirySyncRun.objects.filter(pk=old.pk).update(
            started_at=timezone.now() - timedelta(hours=5))
        from django.core.management import call_command
        with mock.patch('apps.batches.stock_expiry.sync_stock_expiry_all',
                        return_value={'nodes': 0, 'ok': 0, 'failed': 0, 'rows': 0, 'detail': {}}):
            call_command('sync_stock_expiry', stdout=mock.Mock(), stderr=mock.Mock())
        old.refresh_from_db()
        self.assertEqual(old.status, 'failed')


# ── Round 2, R6 step 3: every SOFTECH connection and statement gets its timeouts ──────────
import ast as _ast
import pathlib as _pathlib
import sys as _sys
import types as _types

from django.conf import settings as _settings
from django.test import override_settings as _override


_REPO = _pathlib.Path(__file__).resolve().parents[2]


class _Props(dict):
    def setProperty(self, k, v):
        self[k] = v


def _fake_java():
    """sys.modules entries standing in for jConnect / java.* (no JVM, no network)."""
    dm = mock.Mock()
    mods = {name: _types.ModuleType(name) for name in
            ('com', 'com.sybase', 'com.sybase.jdbc3', 'com.sybase.jdbc3.jdbc', 'java', 'java.util',
             'java.sql')}
    mods['com.sybase.jdbc3.jdbc'].SybDriver = mock.Mock()
    mods['java.util'].Properties = _Props
    mods['java.sql'].DriverManager = dm
    return mods, dm


@_override(SYBASE_HOST='softech.test', SYBASE_USER='u', SYBASE_PASSWORD='test-only',
           SOFTECH_BRANCH_HOST_OVERRIDE='')
class LoginTimeoutAppliedTests(SimpleTestCase):
    """SYBASE_LOGIN_TIMEOUT bounds the handshake on every way a connection is opened."""

    def _open(self, opener):
        mods, dm = _fake_java()
        seen = {}

        def fake_connect(driver, url, props, label='', **kwargs):
            seen['props'] = dict(props)
            seen['kwargs'] = kwargs
            return mock.Mock()
        with mock.patch.dict(_sys.modules, mods), mock.patch.object(sy, '_ensure_jvm'), \
                mock.patch.object(sy, 'jpype'), \
                mock.patch.object(sy, '_connect_with_retry', side_effect=fake_connect):
            opener()
        return seen['props'], dm

    def _check(self, opener):
        props, dm = self._open(opener)
        self.assertEqual(props.get('LOGIN_TIMEOUT'), str(sy.SYBASE_LOGIN_TIMEOUT_SECONDS))
        dm.setLoginTimeout.assert_called_with(sy.SYBASE_LOGIN_TIMEOUT_SECONDS)

    def test_hq_connection(self):
        self._check(sy.get_sybase_connection)

    def test_branch_connection(self):
        self._check(lambda: sy.get_branch_connection('10.0.0.9'))

    def test_profile_connector(self):
        self._check(lambda: sy.SoftechConnector('prod').connect())

    def test_interactive_connections_use_the_short_timeout_and_leave_the_global_alone(self):
        # a person waiting on a screen: 5 s on this connection only; the process-wide DriverManager
        # timeout the syncs rely on is not touched (design 2026-11-19-softech-interactive-connect)
        for opener in (lambda: sy.get_sybase_connection(interactive=True),
                       lambda: sy.get_branch_connection('10.0.0.9', interactive=True)):
            props, dm = self._open(opener)
            self.assertEqual(props.get('LOGIN_TIMEOUT'), str(sy.SYBASE_INTERACTIVE_LOGIN_TIMEOUT_SECONDS))
            dm.setLoginTimeout.assert_not_called()

    def test_values_come_from_settings(self):
        for name, const, default in (('SYBASE_LOGIN_TIMEOUT', sy.SYBASE_LOGIN_TIMEOUT_SECONDS, 15),
                                     ('SYBASE_QUERY_TIMEOUT', sy.SYBASE_QUERY_TIMEOUT_SECONDS, 30),
                                     ('SYBASE_FETCH_TIMEOUT', sy.SYBASE_FETCH_TIMEOUT_SECONDS, 600)):
            self.assertEqual(const, int(getattr(_settings, name, default)), name)
        self.assertGreaterEqual(sy.SYBASE_FETCH_TIMEOUT_SECONDS, sy.SYBASE_QUERY_TIMEOUT_SECONDS)

    def test_every_connect_in_config_sybase_sets_the_login_timeout(self):
        tree = _ast.parse((_REPO / 'config' / 'sybase.py').read_text(encoding='utf-8'))
        bad = []
        for fn in _ast.walk(tree):
            if not isinstance(fn, (_ast.FunctionDef, _ast.AsyncFunctionDef)):
                continue
            src = _ast.unparse(fn)
            connects = '_connect_with_retry(' in src or 'SybDriver().connect(' in src
            if connects and fn.name != '_connect_with_retry' and not (
                    '_apply_login_timeout(' in src or "'LOGIN_TIMEOUT'" in src):
                bad.append(fn.name)
        self.assertEqual(bad, [])


class StatementTimeoutAppliedTests(SimpleTestCase):

    def test_prepared_statements_get_query_then_fetch_budget(self):
        stmt = mock.Mock(execute=mock.Mock(return_value=True))
        conn = mock.Mock(prepareStatement=mock.Mock(return_value=stmt))
        sy.CursorWrapper(conn)._execute('SELECT 1 WHERE a = ?', ['x'], None)
        self.assertEqual([c.args[0] for c in stmt.setQueryTimeout.call_args_list],
                         [sy.SYBASE_QUERY_TIMEOUT_SECONDS, sy.SYBASE_FETCH_TIMEOUT_SECONDS])

    def test_probe_statement_is_bounded(self):
        src = _ast.unparse(next(n for n in _ast.walk(_ast.parse(
            (_REPO / 'config' / 'sybase.py').read_text(encoding='utf-8')))
            if isinstance(n, _ast.FunctionDef) and n.name == 'probe_connection'))
        self.assertIn('_apply_query_timeout(stmt', src)


# Statements opened on the raw jConnect connection outside config/sybase.py skip CursorWrapper,
# so nothing arms their query timeout. Each is listed with its reason.
_RAW_STATEMENT_SITES = {
    # owner-run diagnostics (manual commands, never scheduled)
    'apps/invoices/management/commands/diag_chained.py': 'manual diagnostic',
    'apps/invoices/management/commands/diag_purchase3.py': 'manual diagnostic',
    'apps/sync/management/commands/capture_dbcc_sqltext.py': 'manual diagnostic',
}
# SOFTECH write batches (one T-SQL batch in its own transaction). A timeout there was a
# owner-approved 2026-11-05 (S-2): each arms config.sybase.apply_write_batch_timeout.
_RAW_STATEMENT_WRITERS = {'apps/invoices/writer.py', 'apps/invoices/supplier_items.py',
                          'apps/transfers/writer_125.py'}      # doc-125 batch (S0 rollback probe; commit path off until S2)


def _raw_statement_files():
    out = set()
    for base in ('apps', 'core', 'config'):
        for p in (_REPO / base).rglob('*.py'):
            rel = p.relative_to(_REPO).as_posix()
            if rel.startswith('apps/tests/') or rel == 'config/sybase.py' or '/migrations/' in rel:
                continue
            text = p.read_text(encoding='utf-8', errors='ignore')
            if '.createStatement(' in text or '.prepareStatement(' in text:
                out.add(rel)
    return out


class RawStatementSitesTests(SimpleTestCase):

    def test_no_new_unbounded_statement_sites(self):
        self.assertEqual(_raw_statement_files() - set(_RAW_STATEMENT_SITES) - _RAW_STATEMENT_WRITERS,
                         set())

    def test_softech_write_batches_have_a_query_timeout(self):
        for rel in sorted(_RAW_STATEMENT_WRITERS):
            text = (_REPO / rel).read_text(encoding='utf-8')
            self.assertEqual(text.count('.createStatement('), text.count('apply_write_batch_timeout(jst)'), rel)

    def test_write_batch_timeout_is_armed_on_the_statement(self):
        stmt = mock.Mock()
        sy.apply_write_batch_timeout(stmt)
        stmt.setQueryTimeout.assert_called_once_with(sy.SOFTECH_WRITE_BATCH_TIMEOUT_SECONDS)
        self.assertTrue(sy.is_timeout_error(RuntimeError('JZ0T3: Read operation timed out')))
        self.assertFalse(sy.is_timeout_error(RuntimeError('Arithmetic overflow')))


# ── Round 2, R6 step 3: the sales syncs pick up again after a mid-run failure ──────────────
# The fast lane re-reads today + yesterday every tick and the 03:45 catch-up re-reads 7 days;
# both upsert by softech_invoice_id and replace an invoice's lines, so the next run after a
# failure IS the resume point: nothing is lost inside the window and nothing is doubled.


class _DroppedConn(_SalesConn):
    """Connects, then the stktrans read dies the way a dropped VPN does (JZ0T3)."""

    def cursor(self):
        class Cur:
            def execute(self, *a, **kw):
                raise RuntimeError('JZ0T3: Read operation timed out')
        return Cur()


class SalesSyncResumeTests(TestCase):

    def setUp(self):
        from apps.branches.models import Branch
        Branch.objects.create(softech_branch_id='130', name='B130', name_ar='فرع ١٣٠')
        self.rows = [_sale('1510', 500000 + i, '') for i in range(1005)]     # > one 1000-invoice batch

    def _fast(self, *conns):
        from apps.sync import tasks
        with mock.patch.object(tasks, 'get_sybase_connection', side_effect=list(conns)), \
                mock.patch.object(tasks, 'sync_branches', return_value=0), \
                mock.patch.object(tasks, 'sync_stock', return_value=0), \
                mock.patch.object(tasks, '_run_reactive_hooks'):
            return tasks.run_fast_sync()

    def _counts(self):
        from apps.customers.models import PurchaseHistory, PurchaseHistoryLine
        return PurchaseHistory.objects.count(), PurchaseHistoryLine.objects.count()

    def test_a_dropped_read_reconnects_once_and_finishes(self):
        run = self._fast(_DroppedConn([]), _SalesConn(self.rows))
        self.assertEqual(run.status, 'success')
        self.assertEqual(self._counts(), (1005, 1005))

    def test_a_failed_tick_is_made_good_by_the_next_with_nothing_doubled(self):
        run = self._fast(_DroppedConn([]), _DroppedConn([]))
        self.assertEqual(run.status, 'failed')
        self.assertEqual(self._counts(), (0, 0))
        self.assertEqual(self._fast(_SalesConn(self.rows)).status, 'success')
        self.assertEqual(self._counts(), (1005, 1005))
        self.assertEqual(self._fast(_SalesConn(self.rows)).status, 'success')       # re-run: same rows
        self.assertEqual(self._counts(), (1005, 1005))

    def test_a_crash_between_batches_is_completed_by_the_next_run(self):
        from apps.customers.models import PurchaseHistoryLine
        real = PurchaseHistoryLine.objects.bulk_create
        calls = {'n': 0}

        def second_batch_dies(objs, *a, **kw):
            calls['n'] += 1
            if calls['n'] == 2:
                raise RuntimeError('could not extend file: disk full')
            return real(objs, *a, **kw)
        with mock.patch.object(PurchaseHistoryLine.objects, 'bulk_create', side_effect=second_batch_dies):
            self.assertEqual(self._fast(_SalesConn(self.rows)).status, 'failed')
        headers, lines = self._counts()
        self.assertLess(lines, 1005)                       # the second batch's lines never landed
        self.assertEqual(self._fast(_SalesConn(self.rows)).status, 'success')
        self.assertEqual(self._counts(), (1005, 1005))

    def test_the_catch_up_resumes_after_a_failed_night(self):
        from apps.sync import tasks
        from apps.sync.models import SyncRun
        with mock.patch.object(tasks, 'get_sybase_connection',
                               side_effect=[RuntimeError('JZ006: connection refused'),
                                            _SalesConn(self.rows)]):
            tasks._run_sales_history_catchup()
            tasks._run_sales_history_catchup()
        self.assertEqual(list(SyncRun.objects.order_by('pk').values_list('status', flat=True)),
                         ['failed', 'success'])
        self.assertEqual(self._counts(), (1005, 1005))

    def test_the_windows_overlap_the_gap(self):
        # fast: today + yesterday, re-read every tick; catch-up: the last 7 days, nightly
        import inspect
        from apps.sync import tasks
        from apps.sync.sybase_queries import QUERY_CUSTOMER_SALES_LINES_RECENT
        self.assertIn('days=7', str(inspect.signature(tasks._run_sales_history_catchup)))
        self.assertRegex(QUERY_CUSTOMER_SALES_LINES_RECENT.lower(), r'dateadd|getdate')


class WriteTimeoutOutcomeTests(SimpleTestCase):
    """S-2: a write batch that timed out may have committed. A return (no SOFTECH duplicate check
    on retry) is refused until someone checks SOFTECH and pushes with force."""

    def _inv(self, kind):
        from apps.invoices import writer as W
        return mock.Mock(pk=7, softech_docnumber=None, status='push_failed', doc_kind=kind,
                         erp_error=W.TIMEOUT_UNKNOWN + 'JZ0T3: Read operation timed out')

    def test_timed_out_return_is_held(self):
        from apps.invoices import writer as W
        res = W.push_final(self._inv('return'), dry_run=False)
        self.assertEqual(res['mode'], 'timeout_unknown')
        self.assertFalse(res['wrote_to_softech'])

    def test_timed_out_purchase_and_forced_return_are_not_held_by_this_check(self):
        from apps.invoices import writer as W
        for inv, force in ((self._inv('purchase'), False), (self._inv('return'), True)):
            try:
                res = W.push_final(inv, dry_run=False, force=force)
            except Exception:
                continue                                   # stopped further on (stand-in object)
            self.assertNotEqual(res.get('mode'), 'timeout_unknown')


# ── 2026-12-05 SOFTECH load protection: cancel on timeout, dirty-read sync, cursor close ──
# Consultant report: a read whose connection is cut keeps running on the server, holding locks.
# Fix 1 cancels the command server-side on timeout/abandon; Fix 2 makes sync reads take no
# shared locks; Fix 3 always closes the statement/result. All three are flag-reversible.


class CancelOnTimeoutTests(SimpleTestCase):
    def _cursor(self, next_side):
        stmt = mock.Mock(execute=mock.Mock(return_value=True))
        rs = mock.Mock(next=mock.Mock(side_effect=next_side),
                       getMetaData=mock.Mock(return_value=mock.Mock(
                           getColumnCount=mock.Mock(return_value=1),
                           getColumnType=mock.Mock(return_value=4))))
        stmt.getResultSet = mock.Mock(return_value=rs)
        conn = mock.Mock(createStatement=mock.Mock(return_value=stmt))
        cur = sy.CursorWrapper(conn)
        cur.execute('SELECT 1')
        return cur, stmt

    @_override(SYBASE_CANCEL_ON_TIMEOUT=True)
    def test_fetch_timeout_cancels_the_command(self):
        cur, stmt = self._cursor(RuntimeError('JZ0T3: Read operation timed out'))
        with self.assertRaises(Exception):
            cur.fetchall()
        stmt.cancel.assert_called()                 # TDS attention → server aborts + frees locks

    @_override(SYBASE_CANCEL_ON_TIMEOUT=False)
    def test_flag_off_never_cancels(self):
        cur, stmt = self._cursor(RuntimeError('JZ0T3: Read operation timed out'))
        with self.assertRaises(Exception):
            cur.fetchall()
        stmt.cancel.assert_not_called()

    @_override(SYBASE_CANCEL_ON_TIMEOUT=True)
    def test_close_cancels_an_abandoned_cursor_but_not_a_finished_one(self):
        # read to the end → close() must NOT pay a cancel round-trip
        cur, stmt = self._cursor([False])
        cur.fetchall()
        cur.close()
        stmt.cancel.assert_not_called()
        # opened, never fetched (abandoned) → close() cancels
        cur2, stmt2 = self._cursor([True])
        cur2.close()
        stmt2.cancel.assert_called()


class SyncIsolationTests(SimpleTestCase):
    @_override(SYBASE_HOST='softech.test', SYBASE_USER='u', SYBASE_PASSWORD='test-only',
              SOFTECH_BRANCH_HOST_OVERRIDE='')
    def _opened_sql(self, flag, **kw):
        mods, _dm = _fake_java()
        executed = []
        stmt = mock.Mock(execute=mock.Mock(side_effect=lambda s=None: executed.append(s) or False))
        jconn = mock.Mock(createStatement=mock.Mock(return_value=stmt))
        with mock.patch.dict(_sys.modules, mods), mock.patch.object(sy, '_ensure_jvm'), \
                mock.patch.object(sy, 'jpype'), \
                mock.patch.object(sy, '_connect_with_retry', return_value=jconn), \
                _override(SYBASE_SYNC_ISOLATION_0=flag):
            sy.get_sybase_connection(**kw)
        return executed

    def test_sync_connection_reads_dirty(self):
        self.assertIn('SET TRANSACTION ISOLATION LEVEL 0', self._opened_sql(True, isolation0=True))

    def test_default_connection_keeps_locking_reads(self):
        self.assertEqual(self._opened_sql(True), [])          # no isolation0 requested → untouched

    def test_flag_off_restores_old_behaviour(self):
        self.assertEqual(self._opened_sql(False, isolation0=True), [])

    def test_lane_connection_requests_dirty_reads(self):
        import ast
        src = (_REPO / 'apps' / 'sync' / 'tasks.py').read_text(encoding='utf-8')
        tree = ast.parse(src)
        lane = next(n for n in ast.walk(tree)
                    if isinstance(n, ast.ClassDef) and n.name == '_LaneConnection')
        self.assertIn('isolation0=True', ast.unparse(lane))


class SpidDiagTests(SimpleTestCase):
    """The read-only sp_who-style diagnostic (apps/sync/spid_diag.py)."""

    def _sess(self, **kw):
        base = dict(spid=1, login='SofTech9', status='running', cmd='SELECT', blocked_by=0,
                    time_blocked=0, db='SOFTECHDB9', host='h', program='p', cpu=0, io=0,
                    login_time=None)
        base.update(kw)
        return base

    def test_classify_flags(self):
        from apps.sync.spid_diag import classify
        import datetime as dt
        self.assertEqual(classify(self._sess(blocked_by=42)), 'blocked')
        self.assertEqual(classify(self._sess(status='recv sleep', cmd='AWAITING COMMAND')), 'idle')
        self.assertEqual(classify(self._sess(login_time=dt.datetime.now() - dt.timedelta(minutes=10)),
                                  long_running_seconds=120), 'long-run')
        self.assertEqual(classify(self._sess(login_time=dt.datetime.now())), 'active')

    def test_collect_maps_rows_and_closes_cursor(self):
        from apps.sync.spid_diag import collect_spids
        rows = [[7, 'SofTech9', 'running', 'SELECT', 0, 0, 'SOFTECHDB9', 'h', 'prog', 5, 9, None]]
        cur = mock.Mock(fetchall=mock.Mock(return_value=rows))
        conn = mock.Mock(cursor=mock.Mock(return_value=cur))
        out = collect_spids(conn, 'SofTech9')
        self.assertEqual((out[0]['spid'], out[0]['login'], out[0]['cmd']), (7, 'SofTech9', 'SELECT'))
        cur.close.assert_called_once()

    def test_query_is_a_plain_read(self):
        from apps.sync.spid_diag import SPID_SQL
        self.assertTrue(sy.is_read_only_sql(SPID_SQL))     # passes the SOFTECH gate; EXEC sp_who would not


class SalesQueriesHaveNoServerSortTests(SimpleTestCase):
    def test_sales_scans_dropped_order_by(self):
        from apps.sync import sybase_queries as q
        for name in ('QUERY_CUSTOMER_SALES_LINES_RECENT', 'QUERY_CUSTOMER_SALES_LINES_FULL',
                     'QUERY_CUSTOMER_SALES_LINES_WINDOW'):
            self.assertNotIn('ORDER BY', getattr(q, name).upper(),
                             f'{name} must not sort stktrans on the server (grouped in Python)')


class BranchReaderLoadTests(SimpleTestCase):
    """Fix 4 batch: branch/HQ read syncs take dirty reads + always close; the probe is capped."""

    def _src(self, rel):
        return (_REPO / rel).read_text(encoding='utf-8')

    def test_crm_sync_reads_dirty_on_hq_and_branch(self):
        src = self._src('apps/delivery/management/commands/sync_crm_orders.py')
        self.assertIn('get_sybase_connection(isolation0=True)', src)
        self.assertIn('isolation0=True', src.split('get_branch_connection(')[1][:120])

    def test_crm_sync_closes_connections_in_finally(self):
        import ast
        tree = ast.parse(self._src('apps/delivery/management/commands/sync_crm_orders.py'))
        finals = ' '.join(ast.unparse(t) for n in ast.walk(tree)
                          if isinstance(n, ast.Try) for t in n.finalbody)
        self.assertIn('hq_conn.close()', finals)
        self.assertIn('br_conn.close()', finals)

    def test_procurement_reads_dirty(self):
        src = self._src('apps/procurement/engine.py')
        self.assertNotIn('conn = get_sybase_connection()\n', src)   # no bare (locking) reader left
        self.assertIn('get_sybase_connection(isolation0=True)', src)

    def test_procurement_closes_connection_in_finally(self):
        import ast
        tree = ast.parse(self._src('apps/procurement/engine.py'))
        finals = ' '.join(ast.unparse(t) for n in ast.walk(tree)
                          if isinstance(n, ast.Try) for t in n.finalbody)
        self.assertIn('conn.close()', finals)
        # all three SOFTECH reads close in finally, not just on the success path
        self.assertGreaterEqual(finals.count('conn.close()'), 3)

    def test_probe_concurrency_is_capped_by_setting(self):
        src = self._src('apps/sync/network_health.py')
        self.assertIn('SYBASE_PROBE_CONCURRENCY', src)
        self.assertNotIn('max_workers=min(8', src)                  # the old 6-at-once burst is gone


class CursorContextManagerTests(SimpleTestCase):
    def test_cursor_closes_on_context_exit(self):
        cur = sy.CursorWrapper(mock.Mock())
        with mock.patch.object(cur, 'close') as closed:
            with cur as c:
                self.assertIs(c, cur)
        closed.assert_called_once()

    def test_sync_lanes_close_the_connection_in_finally(self):
        import ast
        tree = ast.parse((_REPO / 'apps' / 'sync' / 'tasks.py').read_text(encoding='utf-8'))
        for name in ('run_full_sync', 'run_fast_sync', 'run_slow_sync'):
            fn = next(n for n in ast.walk(tree)
                      if isinstance(n, ast.FunctionDef) and n.name == name)
            finals = [t for n in ast.walk(fn) if isinstance(n, ast.Try) for t in [n.finalbody] if t]
            self.assertTrue(any('lc.close()' in ast.unparse(ast.Module(body=f, type_ignores=[]))
                                for f in finals), f'{name} must close the lane connection in finally')
