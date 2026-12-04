"""Needy-branch proposals: open-claims helpers (what is already on its way / already promised)."""
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.db import connection
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.purchasing import needy_proposals as np_
from apps.purchasing.models import IsrPush
from apps.tests.factories import make_branch, make_hq, make_item, make_user
from apps.transfers.models import TransferRequest, TransferRequestItem


def _push(src, dest, codes, *, status='proposed', kind='hq_to_branch', qty=3, pushed_at=None):
    return IsrPush.objects.create(
        branchcode=src, dest_branchcode=dest, kind=kind, status=status, pushed_at=pushed_at,
        lines_snapshot=[{'itemcode': c, 'itemqty': qty} for c in codes])


class OpenClaimsTests(TestCase):
    def setUp(self):
        self.b140 = make_branch('فرع 140', '140')
        self.b150 = make_branch('فرع 150', '150')
        self.cat = make_item('cat', 'CAT')
        self.bru = make_item('bru', 'BRU')
        self.user = make_user('np_u', role='pharmacist', branch=self.b150)[1]

    def _draft(self, src, dest, item, qty, status='draft'):
        tr = TransferRequest.objects.create(
            requesting_branch=dest, supplying_branch=src, created_by=self.user, status=status)
        TransferRequestItem.objects.create(request=tr, item=item, quantity=Decimal(qty))
        return tr

    def test_open_to_branch_counts_proposed_isr(self):
        _push('100', '140', ['CAT'])
        self.assertEqual(np_.open_to_branch('140', ['CAT', 'BRU']), {'CAT'})

    def test_open_to_branch_ignores_cancelled_and_old_pushed(self):
        _push('100', '140', ['CAT'], status='cancelled')
        _push('100', '140', ['CAT'], status='pushed', pushed_at=timezone.now() - timedelta(days=30))
        with mock.patch('apps.purchasing.in_transit.max_age_days', return_value=14):
            self.assertEqual(np_.open_to_branch('140', ['CAT']), set())

    def test_open_to_branch_counts_fresh_pushed(self):
        _push('100', '140', ['CAT'], status='pushed', pushed_at=timezone.now())
        with mock.patch('apps.purchasing.in_transit.max_age_days', return_value=14):
            self.assertEqual(np_.open_to_branch('140', ['CAT']), {'CAT'})

    def test_open_to_branch_counts_draft_transfer(self):
        tr = self._draft(self.b150, self.b140, self.cat, 2)
        self.assertEqual(np_.open_to_branch('140', ['CAT']), {'CAT'})
        tr.status = 'sent_to_erp'
        tr.save()
        self.assertEqual(np_.open_to_branch('140', ['CAT']), set())

    def test_open_to_branch_is_per_item(self):
        self._draft(self.b150, self.b140, self.bru, 2)
        self.assertEqual(np_.open_to_branch('140', ['CAT']), set())

    def test_open_outgoing_counts_drafts_and_returns(self):
        self._draft(self.b150, self.b140, self.cat, 4)
        _push('150', '100', ['CAT'], kind='branch_to_hq', qty=3)
        self.assertEqual(np_.open_outgoing('150', ['CAT']), {'CAT': 7.0})

    def test_open_outgoing_ignores_sent_to_erp(self):
        self._draft(self.b150, self.b140, self.cat, 4, status='sent_to_erp')
        self.assertEqual(np_.open_outgoing('150', ['CAT']), {})

    def test_planner_label(self):
        from apps.purchasing.isr_guards import PLANNER_AR
        self.assertEqual(PLANNER_AR['needy'], 'احتياج الشبكة')

    def test_query_count_is_flat(self):
        """Same query count for 2 codes and 40 (EngineConfig lookup inside max_age_days adds a few fixed ones)."""
        def n(fn, codes):
            with CaptureQueriesContext(connection) as q:
                fn(codes)
            return len(q)
        few, many = ['CAT', 'BRU'], [f'C{i}' for i in range(40)]
        def to(c):
            return np_.open_to_branch('140', c)

        def out(c):
            return np_.open_outgoing('150', c)

        np_.open_to_branch('140', few)                       # warm the EngineConfig row/cache
        self.assertEqual(n(to, few), n(to, many))
        self.assertEqual(n(out, few), n(out, many))
        self.assertLessEqual(n(out, many), 3)

    def test_source_kind_choice(self):
        self.assertEqual(dict(TransferRequest.SOURCE_KIND_CHOICES).get('isr_plan'), 'خطة الشبكة')


def _fake_items_plan(node, items):
    """build_items_plan without SOFTECH / catalog: one line per (code, qty)."""
    return [{'itemcode': c, 'item_name': c, 'itemqty': int(qty), 'itemqty_cfarma': float(qty),
             'nowqty': 0.0, 'itemsaleprice': 1.0, 'itemcostprice': 2.0, 'suppcode': '', 'gap': float(qty)}
            for c, qty in items]


def _cataflam_snap():
    """Same as apps.tests.test_isr_fulfillment._cataflam_snap: 170 asks, 130/140/150/160 are needy, HQ holds 20."""
    rates = {'130': 14.5, '140': 19.09, '150': 13.49, '160': 37.72, '170': 14.47}
    stock = {'130': 4.5, '140': 5.0, '150': 8.0, '160': 14.0, '170': 5.0}
    return {
        'isr_numbers': ['1'],
        'isrs': [{'isr': '1', 'branch': '170', 'for_branch': '100', 'date': '2026-11-01', 'approved': 1,
                  'value': 0.0, 'user': '11',
                  'lines': [{'code': 'CAT', 'qty': 10.0, 'cost': 55.9, 'price': 86}]}],
        'branches': sorted(rates), 'branch_names': {},
        'stock': {**{b: {'CAT': v} for b, v in stock.items()}, '100': {'CAT': 20.0}},
        'eng': {f'CAT|{b}': [r, 0.0] for b, r in rates.items()},
        'names': {'CAT': 'CATAFLAM'}, 'down': [], 'run_id': 1, 'taken_at': '2026-11-29T10:00:00',
    }


def _donor_snap():
    """170 asks for 1 X; 130 is needy (sells 10/month, none left); 160 holds 30 (keeps 2); HQ has none."""
    return {
        'isr_numbers': ['1'],
        'isrs': [{'isr': '1', 'branch': '170', 'for_branch': '100', 'date': '2026-11-01', 'approved': 1,
                  'value': 0.0, 'user': '11', 'lines': [{'code': 'X', 'qty': 1.0, 'cost': 10.0, 'price': 20}]}],
        'branches': ['130', '160', '170'], 'branch_names': {},
        'stock': {'130': {'X': 0.0}, '160': {'X': 30.0}, '170': {'X': 5.0}, '100': {}},
        'eng': {'X|130': [10.0, 0.0], 'X|160': [2.0, 0.0], 'X|170': [5.0, 0.0]},
        'names': {'X': 'ITEM X'}, 'down': [], 'run_id': None, 'taken_at': '2026-11-29T10:00:00',
    }


@override_settings(SUPPLY_ERP_GROUPS='10,19,21,27')
class CreateNeedyTests(TestCase):
    KW = dict(source_ref='ISR-1', source_label='ISR 1')

    def setUp(self):
        make_hq('100', self)
        cache.clear()
        self.br = {c: make_branch(f'فرع {c}', c) for c in ('130', '140', '150', '160', '170')}
        make_item('x', 'X')
        self.user = make_user('np_c', role='pharmacist', branch=self.br['150'])[0]
        p = mock.patch('apps.purchasing.isr_writer.build_items_plan', side_effect=_fake_items_plan)
        p.start()
        self.addCleanup(p.stop)

    def _cat(self, **kw):
        return np_.create_needy_proposals(_cataflam_snap(), 1.25, fill=0.8, basis='recommended',
                                          **{**self.KW, **kw})

    def _don(self, **kw):
        return np_.create_needy_proposals(_donor_snap(), 1, fill=1, basis='requested', **{**self.KW, **kw})

    def test_cataflam_hq_to_needy(self):
        res = self._cat(created_by=self.user)
        got = {r['branch']: r['qty'] for r in res['isr']}
        self.assertEqual(got, {'140': 11, '130': 2})
        self.assertEqual(res['transfers'], [])
        for p in IsrPush.objects.all():
            self.assertEqual((p.status, p.kind, p.route_tag, p.branchcode),
                             ('proposed', 'hq_to_branch', 'needy', '100'))
            self.assertEqual(p.params.get('planner'), 'needy')
            self.assertEqual(p.params.get('source'), 'ISR-1')
            self.assertIn('ISR 1', p.notes)
        self.assertEqual(IsrPush.objects.count(), 2)

    def test_requester_untouched(self):
        self._cat()
        self.assertFalse(IsrPush.objects.filter(dest_branchcode='170').exists())

    def test_donor_to_needy_draft_transfer(self):
        from apps.purchasing.network_plan import plan_network
        plan = plan_network(_donor_snap(), 1, 1, 'requested')
        want = plan['items'][0]['rows']['130']['from_donors']['160']
        self.assertGreater(want, 0)
        res = self._don(created_by=self.user)
        self.assertEqual(res['isr'], [])
        self.assertEqual(len(res['transfers']), 1)
        tr = TransferRequest.objects.get(pk=res['transfers'][0]['id'])
        self.assertEqual((tr.supplying_branch, tr.requesting_branch), (self.br['160'], self.br['130']))
        self.assertEqual((tr.status, tr.source_kind, tr.source_ref, tr.vehicle), ('draft', 'isr_plan', 'ISR-1', ''))
        self.assertEqual(tr.created_by, self.user.staff_profile)
        self.assertEqual([float(i.quantity) for i in tr.items.all()], [float(want)])
        msgs = list(tr.messages.all())
        self.assertEqual([m.message_type for m in msgs], ['system'])
        self.assertIn('خطة الشبكة', msgs[0].message)

    def test_rerun_creates_nothing(self):
        self._cat()
        self._don()
        n_push, n_tr = IsrPush.objects.count(), TransferRequest.objects.count()
        for res in (self._cat(), self._don()):
            self.assertEqual((res['isr'], res['transfers']), ([], []))
            self.assertTrue(res['skipped'])
            self.assertEqual({s['reason'] for s in res['skipped']}, {'exists'})
        self.assertEqual((IsrPush.objects.count(), TransferRequest.objects.count()), (n_push, n_tr))

    def test_route_busy_skips_only_that_branch(self):
        IsrPush.objects.create(branchcode='100', dest_branchcode='140', kind='hq_to_branch', status='approved',
                               route_tag='needy', lines_snapshot=[])
        res = self._cat()
        self.assertEqual([r['branch'] for r in res['isr']], ['130'])
        busy = [s for s in res['skipped'] if s['reason'] == 'route_busy']
        self.assertTrue(busy)
        self.assertTrue(all(s['branch'] == '140' and 'مقترح احتياج مفتوح' in s['detail'] for s in busy))

    def test_donor_give_capped_by_open_outgoing(self):
        tr = TransferRequest.objects.create(requesting_branch=self.br['150'], supplying_branch=self.br['160'],
                                            status='draft')
        TransferRequestItem.objects.create(request=tr, item=make_item('x', 'X'), quantity=Decimal('28'))
        res = self._don()
        self.assertEqual(res['transfers'], [])
        self.assertEqual([s['reason'] for s in res['skipped']], ['excess_changed'])
        self.assertEqual(TransferRequest.objects.count(), 1)

    def test_unknown_branch_skipped(self):
        self.br['130'].delete()
        res = self._don()
        self.assertEqual((res['isr'], res['transfers']), ([], []))
        self.assertEqual([(s['branch'], s['reason']) for s in res['skipped']], [('130', 'no_lines')])

    def test_audit_rows(self):
        from apps.audit.models import AuditLog
        res = self._cat(created_by=self.user)
        res2 = self._don(created_by=self.user)
        rows = AuditLog.objects.filter(action='needy_proposal_created')
        self.assertEqual(rows.count(), len(res['isr']) + len(res2['transfers']))
        row = rows.filter(model_name='TransferRequest').get()
        self.assertEqual(row.note, 'ISR-1')
        self.assertEqual((row.extra['branch'], row.extra['donor']), ('130', '160'))
        self.assertEqual(row.extra['lines'][0][0], 'X')
