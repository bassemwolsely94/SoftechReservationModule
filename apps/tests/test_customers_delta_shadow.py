"""
Customers delta sync in SHADOW mode (doc 40 §4.2, §6.1).

The hourly full customer read still writes, exactly as today. In `shadow` three small reads run after it —
localcustomers by table_dumped, by trans_time, and the PICs whose personphones rows changed — and the run records
which real changes none of them returned, which changes only one of them caught (gate G2), and each read's HQ disk
cost. Nothing the small reads return is ever written. Default is `off`.

No real SOFTECH: a fake connection answers the lookups, the full reads and the small reads.
"""
import datetime
from unittest import mock

from django.test import TestCase, override_settings

from apps.customers.models import Customer
from apps.sync import delta, tasks
from apps.sync.models import DeltaShadowRun, SyncRun, SyncWatermark

from .factories import make_admin, make_branch

T0 = datetime.datetime(2026, 12, 14, 10, 0, 0)          # SOFTECH-side stamps are naive Cairo times
T1 = T0 + datetime.timedelta(minutes=50)


class _Cursor:
    def __init__(self, conn):
        self.conn = conn
        self._rows = []

    def execute(self, sql, params=None):
        s = ' '.join(sql.split()).lower()
        c = self.conn
        if '@@total_read' in s:
            c.reads += 1000
            self._rows = [(c.reads,)]
            return
        for key, marker in (('dumped', 'table_dumped >='), ('trans', 'trans_time >='),
                            ('phones', 'modif_lastupdate >=')):
            if marker in s:
                c.delta_calls.append((key, params))
                if key in c.fail:
                    raise Exception('JZ0T3: Read operation timed out')
                self._rows = list(c.delta.get(key, ()))
                return
        if 'personphones' in s:
            self._rows = list(c.phones)
        elif 'localcustomers' in s:
            self._rows = list(c.customers)
        else:
            self._rows = []                         # person types / classif lookups

    def fetchall(self):
        return self._rows

    def close(self):
        pass


class _Conn:
    def __init__(self, customers=(), phones=(), delta=None, fail=()):
        self.customers, self.phones = list(customers), list(phones)
        self.delta, self.fail = dict(delta or {}), set(fail)
        self.delta_calls, self.reads = [], 0

    def cursor(self):
        return _Cursor(self)

    def close(self):
        pass


def cust(num, pic, name='Ali', trans=T0, dumped=T0, classif='10'):
    """The 22 columns of QUERY_CUSTOMERS (see sync_customers' docstring)."""
    return ('100', num, name, 'addr', '', None, '0100000000', '', 'HD', 0, pic, '100',
            '01', classif, '', '1', 0, 0, 0, None, trans, dumped)


def phone(pic, number, stamp=T0):
    return (pic, number, '1', stamp)


def run(conn):
    return tasks.sync_customers(conn, SyncRun.objects.create(status='running'))


def last_shadow():
    return DeltaShadowRun.objects.filter(stream='localcustomers').order_by('-id').first()


class ModeTests(TestCase):

    def test_default_is_off(self):
        from types import SimpleNamespace
        with mock.patch.object(delta, 'settings', SimpleNamespace()):
            self.assertEqual(delta.customers_mode(), 'off')
        from decouple import Config, RepositoryEmpty
        self.assertEqual(Config(RepositoryEmpty())('SYNC_DELTA_CUSTOMERS', default='off'), 'off')

    @override_settings(SYNC_DELTA_CUSTOMERS='shadow')
    def test_shadow(self):
        self.assertEqual(delta.customers_mode(), 'shadow')

    @override_settings(SYNC_DELTA_CUSTOMERS='on')
    def test_on(self):
        self.assertEqual(delta.customers_mode(), 'on')

    @override_settings(SYNC_DELTA_CUSTOMERS='maybe')
    def test_junk_is_off(self):
        self.assertEqual(delta.customers_mode(), 'off')


@override_settings(SYNC_DELTA_CUSTOMERS='shadow')
class ShadowTests(TestCase):

    def setUp(self):
        make_branch('HQ', '100')
        self.base = [cust(1, 'P1'), cust(2, 'P2'), cust(3, 'P3')]
        self.phones = [phone('P1', '01011111111'), phone('P2', '01022222222')]
        run(_Conn(self.base, self.phones))              # seeds

    def test_off_sends_no_small_read_and_records_nothing(self):
        DeltaShadowRun.objects.all().delete()
        SyncWatermark.objects.all().delete()
        conn = _Conn(self.base, self.phones)
        with override_settings(SYNC_DELTA_CUSTOMERS='off'):
            run(conn)
        self.assertEqual(conn.delta_calls, [])
        self.assertFalse(SyncWatermark.objects.exists())
        self.assertFalse(DeltaShadowRun.objects.exists())

    def test_first_run_only_seeds_the_three_watermarks(self):
        self.assertEqual(last_shadow().note, 'seed')
        marks = dict(SyncWatermark.objects.values_list('stream', 'value_ts'))
        for stream in ('localcustomers.table_dumped', 'localcustomers.trans_time', 'personphones'):
            self.assertIsNotNone(marks.get(stream), stream)

    def test_the_full_read_still_writes(self):
        changed = [cust(1, 'P1', name='Ali Hassan', trans=T1), cust(2, 'P2'), cust(3, 'P3')]
        run(_Conn(changed, self.phones))
        self.assertEqual(Customer.objects.get(softech_pic='P1').name, 'Ali Hassan')

    def test_a_change_the_trans_time_read_returns_is_not_missed(self):
        edited = cust(1, 'P1', name='Ali Hassan', trans=T1)
        conn = _Conn([edited, cust(2, 'P2'), cust(3, 'P3')], self.phones, delta={'trans': [edited]})
        run(conn)
        r = last_shadow()
        self.assertEqual((r.rows_changed, r.missed, r.missed_new), (1, 0, 0))
        self.assertIn('only d/t/p 0/1/0', r.note)              # caught by trans_time only: evidence for G2

    def test_reads_start_ten_minutes_before_each_watermark(self):
        conn = _Conn(self.base, self.phones)
        run(conn)
        since = {k: p[0] for k, p in conn.delta_calls}
        self.assertEqual(since['trans'], (T0 - datetime.timedelta(minutes=10)).strftime('%Y%m%d %H:%M:%S'))
        self.assertEqual(set(since), {'dumped', 'trans', 'phones'})

    def test_a_change_no_read_returns_is_a_miss_with_its_pic(self):
        edited = cust(2, 'P2', name='Mona')
        run(_Conn([cust(1, 'P1'), edited, cust(3, 'P3')], self.phones))
        r = last_shadow()
        self.assertEqual(r.missed, 1)
        self.assertEqual(r.missed_sample, ['P2'])

    def test_a_new_customer_no_read_returns_is_a_missed_new(self):
        run(_Conn(self.base + [cust(4, 'P4')], self.phones))
        r = last_shadow()
        self.assertEqual((r.missed, r.missed_new), (0, 1))

    def test_a_phone_change_is_caught_by_the_phones_read(self):
        phones = [phone('P1', '01099999999', T1), phone('P2', '01022222222')]
        run(_Conn(self.base, phones, delta={'phones': [('P1',)]}))
        r = last_shadow()
        self.assertEqual((r.rows_changed, r.missed), (1, 0))
        self.assertIn('only d/t/p 0/0/1', r.note)

    def test_a_personsdata_only_change_is_counted_apart_not_missed(self):
        moved = cust(3, 'P3', classif='15')                   # channel comes from personsdata, not localcustomers
        run(_Conn([cust(1, 'P1'), cust(2, 'P2'), moved], self.phones))
        r = last_shadow()
        self.assertEqual(r.missed, 0)
        self.assertIn('pd 1', r.note)

    def test_each_read_reports_its_disk_cost(self):
        run(_Conn(self.base, self.phones))
        self.assertRegex(last_shadow().note, r'dumped 0r/\d+ms/1000io; trans 0r/\d+ms/1000io; phones 0r/\d+ms/1000io')

    def test_a_failing_small_read_never_breaks_the_sync(self):
        edited = cust(1, 'P1', name='Ali Hassan', trans=T1)
        run(_Conn([edited, cust(2, 'P2'), cust(3, 'P3')], self.phones, delta={'trans': [edited]},
                  fail={'dumped'}))
        self.assertEqual(Customer.objects.get(softech_pic='P1').name, 'Ali Hassan')
        r = last_shadow()
        self.assertIn('dumped 0r', r.note)
        self.assertIn('ERR', r.note)
        self.assertEqual(r.missed, 0)

    def test_watermarks_only_move_forward(self):
        later = [cust(1, 'P1', trans=T1, dumped=T1), cust(2, 'P2'), cust(3, 'P3')]
        run(_Conn(later, self.phones, delta={'trans': [later[0]], 'dumped': [later[0]]}))
        tw = SyncWatermark.objects.get(stream='localcustomers.trans_time')
        self.assertEqual(delta._naive(tw.value_ts), T1)
        back5 = T1 - datetime.timedelta(minutes=5)              # an older maximum, within the 10-min overlap
        run(_Conn([cust(1, 'P1', trans=back5, dumped=back5), cust(2, 'P2'), cust(3, 'P3')], self.phones))
        tw.refresh_from_db()
        self.assertEqual(delta._naive(tw.value_ts), T1)

    def test_a_customer_only_the_later_small_read_saw_does_not_move_the_watermark(self):
        late = cust(9, 'P9', trans=T1, dumped=T1)              # added after the full read, before the small reads
        run(_Conn(self.base, self.phones, delta={'trans': [late], 'dumped': [late]}))
        for stream in ('localcustomers.trans_time', 'localcustomers.table_dumped'):
            self.assertEqual(delta._naive(SyncWatermark.objects.get(stream=stream).value_ts), T0)

    def test_a_maximum_further_back_than_the_overlap_re_seeds_s6(self):
        later = [cust(1, 'P1', trans=T1, dumped=T1), cust(2, 'P2'), cust(3, 'P3')]
        run(_Conn(later, self.phones, delta={'trans': [later[0]], 'dumped': [later[0]]}))
        run(_Conn(self.base, self.phones))                     # 50 min back: a SOFTECH clock reset (S6)
        self.assertTrue(last_shadow().note.startswith('S6:'))
        tw = SyncWatermark.objects.get(stream='localcustomers.trans_time')
        self.assertEqual(delta._naive(tw.value_ts), T0)

    def test_a_stamp_softech_never_fills_is_skipped_not_seeded_for_ever(self):
        DeltaShadowRun.objects.all().delete()
        SyncWatermark.objects.all().delete()
        no_stamp = [(p, n, s, None) for p, n, s, _ in self.phones]
        run(_Conn(self.base, no_stamp))                         # seed (trans, dumped)
        conn = _Conn(self.base, no_stamp)
        run(conn)
        self.assertNotEqual(last_shadow().note, 'seed')
        self.assertEqual({k for k, _ in conn.delta_calls}, {'dumped', 'trans'})
        self.assertIn('phones 0r/0ms/0io ERR n/a', last_shadow().note)


class ReportTests(TestCase):

    @override_settings(SYNC_DELTA_CUSTOMERS='shadow', SYNC_DELTA_STOCK='off')
    def test_the_report_shows_the_customers_switch(self):
        _, _, client = make_admin('cust_shadow_admin')
        res = client.get('/api/sync/delta-shadow/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['mode'], {'stkbal': 'off', 'localcustomers': 'shadow'})
