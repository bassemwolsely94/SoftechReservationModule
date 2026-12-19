"""
Customers delta sync in ON mode (doc 40 §3, §4.2): only the customers stamped since the watermarks are read and
written, with one full read a day as the safety net. The delta must leave exactly the copy a full read would.

No real SOFTECH: a small in-memory copy of its tables answers the queries the way the server would (filters,
blocked phones, order), so a wrong WHERE shows up here.
"""
import datetime
from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone

from apps.customers.models import Customer
from apps.sync import delta, tasks
from apps.sync.models import DeltaShadowRun, SyncLog, SyncRun, SyncWatermark

from .factories import make_branch

FMT = '%Y%m%d %H:%M:%S'
FULL, SMALL = 'full customers', {'dumped', 'trans', 'phones'}


def _now():
    return timezone.localtime(timezone.now()).replace(tzinfo=None, microsecond=0)


class Softech:
    """localcustomers / personphones / personsdata as dicts, and the connection that reads them."""

    def __init__(self):
        self.t0 = _now() - datetime.timedelta(hours=5)
        self.cust, self.phones, self.pd = {}, [], {}
        self.calls, self.fail = [], set()
        for n in (1, 2, 3):
            self.add(n, f'P{n}', phone=f'0101111111{n}')
        # The newest row sets the watermarks an hour after P1..P3, so those are outside the 10-minute overlap and a
        # delta run reads them only when something about them changed.
        self.newest = self.t0 + datetime.timedelta(hours=1)
        self.add(100, 'P100', phone='01012345678', at=self.newest)

    def add(self, num, pic, name='Ali', phone=None, at=None):
        at = at or self.t0
        self.cust[pic] = {'num': num, 'name': name, 'trans': at, 'dumped': at}
        if phone:
            self.phones.append({'pic': pic, 'no': phone, 'pref': '1', 'block': 0, 'at': at})

    def edit(self, pic, at, *stamps, **values):
        self.cust[pic].update(values, **{s: at for s in (stamps or ('trans', 'dumped'))})

    def row(self, pic):
        c = self.cust[pic]
        pd = self.pd.get(pic, (None, None, None))
        return ('100', c['num'], c['name'], 'addr', '', None, '0100000000', '', 'HD', 0, pic, '100',
                *pd, '1', 0, 0, 0, None, c['trans'], c['dumped'])

    def query(self, sql, params):
        s = ' '.join(sql.split()).lower()

        def note(name, rows):
            self.calls.append(name)
            if name in self.fail:
                raise Exception('JZ0T3: Read operation timed out')
            return rows
        since = None
        if params and 'convert(datetime' in s:
            since = datetime.datetime.strptime(params[0], FMT)
        if '@@total_read' in s:
            return [(0,)]
        if 'table_dumped >=' in s:
            return note('dumped', [self.row(p) for p, c in self.cust.items() if c['dumped'] and c['dumped'] >= since])
        if 'trans_time >=' in s:
            return note('trans', [self.row(p) for p, c in self.cust.items() if c['trans'] and c['trans'] >= since])
        if 'modif_lastupdate >=' in s:
            newest = {}
            for p in self.phones:
                if p['at'] >= since:
                    newest[p['pic']] = max(p['at'], newest.get(p['pic'], p['at']))
            return note('phones', list(newest.items()))
        if 'max(pp.modif_lastupdate)' in s:
            return note('phones max', [(max((p['at'] for p in self.phones if p['at'] <= since), default=None),)])
        if 'from softechdb9.dbo.personphones' in s:
            live = sorted((p for p in self.phones if not p['block']),
                          key=lambda p: (p['pic'], [-ord(x) for x in p['pref']], p['no']))
            if ' in (' in s:
                return note('phones by pic', [(p['pic'], p['no'], p['pref'], p['at']) for p in live if p['pic'] in params])
            return note('full phones', [(p['pic'], p['no'], p['pref'], p['at']) for p in live])
        if 'from softechdb9.dbo.localcustomers' in s:
            if ' in (' in s:
                self.read_pics = list(params)
                return note('by pic', [self.row(p) for p in self.cust if p in params])
            return note(FULL, [self.row(p) for p in self.cust])
        if 'from softechdb9.dbo.personsdata' in s:
            return note('personsdata', [(k, *v) for k, v in self.pd.items()])
        if 'persontypesclassif' in s:
            return note('labels', [('01', '90', 'توصيل'), ('01', '91', 'كاش')])
        return note('labels', [('01', 'عميل', 'Customer')])

    def cursor(self):
        return _Cursor(self)

    def close(self):
        pass


class _Cursor:
    def __init__(self, db):
        self.db, self.rows = db, []

    def execute(self, sql, params=None):
        self.rows = self.db.query(sql, params)

    def fetchall(self):
        return self.rows


def copy_of_customers():
    """Every field the sync writes, per PIC: what must be equal between a delta run and a full read."""
    fields = ['softech_pic'] + tasks._customer_update_fields()
    return {v[0]: v for v in Customer.objects.exclude(softech_pic=None).values_list(*fields)}


@override_settings(SYNC_DELTA_CUSTOMERS='on')
class OnTests(TestCase):

    def setUp(self):
        make_branch('HQ', '100')
        self.db = Softech()
        self.run_sync()                                     # the first run in `on`: full
        self.t1 = _now() - datetime.timedelta(minutes=30)

    def run_sync(self, **kw):
        self.db.calls = []
        self.run = SyncRun.objects.create(status='running')
        return tasks.sync_customers(self.db, self.run, **kw)

    def name(self, pic):
        return Customer.objects.get(softech_pic=pic).name

    def assertDelta(self):
        self.assertNotIn(FULL, self.db.calls)
        self.assertNotIn('full phones', self.db.calls)

    def assertSameAsFullRead(self):
        after_delta = copy_of_customers()
        with override_settings(SYNC_DELTA_CUSTOMERS='off'):
            self.run_sync()
        self.assertEqual(after_delta, copy_of_customers())

    def mark(self, stream):
        return delta._naive(SyncWatermark.objects.get(stream=stream).value_ts)

    # ── when a full read is made ──────────────────────────────────────────────

    def test_the_first_run_is_full_and_the_next_reads_only_changes(self):
        self.assertIn(FULL, self.db.calls)
        self.run_sync()
        self.assertDelta()
        self.assertTrue(SMALL <= set(self.db.calls))
        self.assertEqual(self.db.read_pics, ['P100'])          # only the row inside the overlap, nobody else

    def test_switching_from_shadow_starts_with_a_full_read(self):
        SyncWatermark.objects.update(mode='shadow')
        self.run_sync()
        self.assertIn(FULL, self.db.calls)

    def test_one_full_read_a_day_after_four(self):
        day_ago = timezone.now() - datetime.timedelta(hours=25)
        SyncWatermark.objects.update(last_full_at=day_ago)
        self.assertEqual(delta.customers_full_due(), 'nightly')
        self.run_sync()
        self.assertIn(FULL, self.db.calls)
        self.assertIsNone(delta.customers_full_due())

    def test_the_full_lane_always_reads_in_full(self):
        self.run_sync(full=True)
        self.assertIn(FULL, self.db.calls)
        self.assertNotIn('by pic', self.db.calls)

    def test_run_full_sync_asks_for_a_full_customer_read(self):
        steps = ['sync_branches', 'sync_categories', 'sync_items', 'sync_item_barcodes', 'sync_stock', 'sync_sales',
                 'sync_users', '_maybe_sync_permissions', '_run_master_hooks', '_run_reactive_hooks']
        with mock.patch.multiple(tasks, **{n: mock.Mock(return_value=0, __name__=n) for n in steps}), \
                mock.patch.object(tasks, 'sync_customers', return_value=0) as customers, \
                mock.patch.object(tasks, 'get_sybase_connection', return_value=self.db):
            tasks.run_full_sync()
        self.assertEqual(customers.call_args.kwargs, {'full': True})

    # ── the delta leaves the same copy as a full read ─────────────────────────

    def test_an_edit_seen_by_either_stamp_is_written(self):
        self.db.edit('P1', self.t1, 'trans', name='Only trans')
        self.db.edit('P2', self.t1, 'dumped', name='Only dumped')
        self.run_sync()
        self.assertDelta()
        self.assertEqual((self.name('P1'), self.name('P2')), ('Only trans', 'Only dumped'))
        self.assertSameAsFullRead()

    def test_a_new_customer_is_added_with_its_phone(self):
        self.db.add(4, 'P4', name='Mona', phone='01044444444', at=self.t1)
        self.run_sync()
        self.assertDelta()
        self.assertEqual(Customer.objects.get(softech_pic='P4').phone, '01044444444')
        self.assertSameAsFullRead()

    def test_an_edited_customer_keeps_its_unchanged_phones(self):
        """The phones table is the source; localcustomers.mobileno is only a fallback and must not win."""
        self.db.edit('P1', self.t1, name='Ali Hassan')
        self.run_sync()
        self.assertEqual(Customer.objects.get(softech_pic='P1').phone, '01011111111')

    def test_phone_changes_alone_are_written_in_the_same_order(self):
        self.db.phones.append({'pic': 'P1', 'no': '01000000001', 'pref': '0', 'block': 0, 'at': self.t1})
        self.db.phones.append({'pic': 'P2', 'no': '01099999999', 'pref': '9', 'block': 0, 'at': self.t1})
        self.run_sync()
        self.assertDelta()
        p1, p2 = Customer.objects.get(softech_pic='P1'), Customer.objects.get(softech_pic='P2')
        self.assertEqual((p1.phone, p1.phone_alt), ('01011111111', '01000000001'))
        self.assertEqual(p2.phone, '01099999999')
        self.assertSameAsFullRead()

    def test_a_blocked_phone_is_removed(self):
        self.db.phones.append({'pic': 'P1', 'no': '01099999999', 'pref': '1', 'block': 0, 'at': self.db.t0})
        self.db.phones[0].update(block=1, at=self.t1)
        self.run_sync()
        self.assertDelta()
        self.assertEqual(Customer.objects.get(softech_pic='P1').phone, '01099999999')
        self.assertSameAsFullRead()

    def test_personsdata_changes_carry_no_stamp_and_are_still_written(self):
        self.db.pd['P1'] = ('01', '90', 'G1')
        self.run_sync()
        self.assertDelta()
        c = Customer.objects.get(softech_pic='P1')
        self.assertEqual((c.softech_ptclassifcode, c.person_classif_label), ('90', 'توصيل'))
        del self.db.pd['P1']                                # removed from personsdata
        self.run_sync()
        self.assertDelta()
        self.assertEqual(Customer.objects.get(softech_pic='P1').softech_ptclassifcode, '')
        self.assertSameAsFullRead()

    def test_only_the_customers_that_differ_are_written_and_counted(self):
        self.db.edit('P1', self.t1, name='Ali Hassan')
        self.db.edit('P2', self.t1)                         # stamped, nothing different
        self.run_sync()
        self.assertEqual(SyncLog.objects.get(sync_run=self.run).records_processed, 1)

    def test_a_guest_is_merged_even_when_the_real_customer_did_not_change(self):
        guest = Customer.objects.create(name='Guest', phone='01011111112', is_guest=True)
        self.run_sync()
        self.assertDelta()
        self.assertFalse(Customer.objects.filter(pk=guest.pk).exists())

    # ── watermarks ────────────────────────────────────────────────────────────

    def test_watermarks_move_with_the_rows_and_only_forward(self):
        self.db.edit('P1', self.t1, name='Ali Hassan')
        self.run_sync()
        self.assertEqual(self.mark('localcustomers.trans_time'), self.t1)
        self.assertEqual(self.mark('personphones'), self.db.newest)
        self.run_sync()
        self.assertEqual(self.mark('localcustomers.trans_time'), self.t1)

    def test_a_failed_write_keeps_the_old_watermark_so_the_next_run_reads_it_again(self):
        self.db.edit('P1', self.t1, name='Ali Hassan')
        with mock.patch.object(tasks, '_write_customers', side_effect=RuntimeError('db')), \
                self.assertRaises(RuntimeError):
            self.run_sync()
        self.assertEqual(self.mark('localcustomers.trans_time'), self.db.newest)
        self.run_sync()
        self.assertEqual(self.name('P1'), 'Ali Hassan')

    def test_a_future_date_does_not_hide_later_edits(self):
        future = _now() + datetime.timedelta(days=400)
        self.db.edit('P1', future, name='Wrong clock')
        self.db.phones[0]['at'] = future
        self.run_sync()
        self.assertEqual(self.name('P1'), 'Wrong clock')
        self.db.edit('P2', self.t1, name='Real edit')
        self.run_sync()
        self.assertDelta()
        self.assertEqual(self.name('P2'), 'Real edit')
        self.run_sync(full=True)                            # nor does it after a full read
        self.assertLess(self.mark('localcustomers.trans_time'), _now())
        self.assertLess(self.mark('personphones'), _now())

    def test_a_blocked_newest_phone_is_not_taken_for_a_clock_reset(self):
        self.db.phones[0].update(block=1, at=self.t1)       # newer than every unblocked row by hours
        self.run_sync()
        self.run_sync(full=True)
        self.assertNotIn('S6', DeltaShadowRun.objects.order_by('-id').first().note)

    # ── falling back to a full read ───────────────────────────────────────────

    def test_a_failed_small_read_falls_back_to_a_full_read(self):
        for name in ('dumped', 'trans', 'phones', 'personsdata', 'by pic', 'phones by pic'):
            with self.subTest(name):
                self.db.edit('P1', self.t1, name=f'After {name}')
                self.db.fail = {name}
                self.run_sync()
                self.assertIn(FULL, self.db.calls)
                self.assertEqual(self.name('P1'), f'After {name}')
                self.db.fail = set()

    def test_a_mass_update_falls_back_to_a_full_read(self):
        for pic in self.db.cust:
            self.db.edit(pic, self.t1, name='Mass')
        with mock.patch.object(delta, 'CUSTOMER_DELTA_MAX', 2):
            self.run_sync()
        self.assertIn(FULL, self.db.calls)
        self.assertEqual(self.name('P3'), 'Mass')

    def test_many_customers_are_read_in_chunks(self):
        for pic in self.db.cust:
            self.db.edit(pic, self.t1, name='Chunked')
        with mock.patch.object(delta, 'PIC_CHUNK', 2):
            self.run_sync()
        self.assertEqual(self.db.calls.count('by pic'), 2)
        self.assertSameAsFullRead()

    def test_a_full_read_without_phones_or_labels_fails_instead_of_writing_weaker_data(self):
        for name in ('full phones', 'labels'):
            with self.subTest(name):
                self.db.edit('P1', self.t1, name='Must not be written')
                self.db.fail = {name}
                with self.assertRaises(Exception):
                    self.run_sync(full=True)
                c = Customer.objects.get(softech_pic='P1')
                self.assertEqual((c.name, c.phone), ('Ali', '01011111111'))

    # ── the daily check ───────────────────────────────────────────────────────

    def test_the_full_read_reports_what_the_delta_runs_left_different(self):
        self.db.cust['P2']['name'] = 'Unstamped edit'       # no stamp moved: no small read can see it
        self.run_sync()
        self.assertDelta()
        self.assertEqual(self.name('P2'), 'Ali')
        self.run_sync(full=True)
        self.assertEqual(self.name('P2'), 'Unstamped edit')
        check = DeltaShadowRun.objects.filter(stream='localcustomers').order_by('-id').first()
        self.assertEqual((check.missed, check.missed_sample), (1, ['P2']))
        self.assertTrue(check.note.startswith('full read: full_lane'))

    def test_a_change_since_the_last_delta_run_is_not_reported_as_missed(self):
        self.db.edit('P1', self.t1, name='Ali Hassan')
        self.run_sync(full=True)
        check = DeltaShadowRun.objects.filter(stream='localcustomers').order_by('-id').first()
        self.assertEqual((check.rows_changed, check.missed), (1, 0))

    def test_a_delta_run_writes_nothing_to_softech(self):
        from config.sybase import is_read_only_sql
        sent = []
        query = self.db.query
        self.db.query = lambda sql, params: (sent.append(sql), query(sql, params))[1]
        self.db.edit('P1', self.t1, name='Ali Hassan')
        self.run_sync()
        self.assertTrue(sent)
        self.assertTrue(all(is_read_only_sql(s) for s in sent))
