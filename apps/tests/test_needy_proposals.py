"""Needy-branch proposals: open-claims helpers (what is already on its way / already promised)."""
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.db import connection
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient
from django.utils import timezone

from apps.purchasing import needy_proposals as np_
from apps.purchasing.models import IsrPush
from apps.tests.factories import make_branch, make_hq, make_item, make_user
from apps.transfers.models import TransferRequest, TransferRequestItem


def _push(src, dest, codes, *, status='proposed', kind='hq_to_branch', qty=3, pushed_at=None, readback=None):
    return IsrPush.objects.create(
        branchcode=src, dest_branchcode=dest, kind=kind, status=status, pushed_at=pushed_at,
        readback=readback or {}, lines_snapshot=[{'itemcode': c, 'itemqty': qty} for c in codes])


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

    def test_open_to_branch_counts_outcome_unknown_failed_push_inside_window(self):
        _push('100', '140', ['CAT'], status='failed', readback={'outcome_unknown': True})
        with mock.patch('apps.purchasing.in_transit.max_age_days', return_value=14):
            self.assertEqual(np_.open_to_branch('140', ['CAT', 'BRU']), {'CAT'})

    def test_open_to_branch_ignores_outcome_unknown_outside_window_and_plain_failed(self):
        old = _push('100', '140', ['CAT'], status='failed', readback={'outcome_unknown': True})
        IsrPush.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=30))
        _push('100', '140', ['BRU'], status='failed', readback={'error': 'x'})
        with mock.patch('apps.purchasing.in_transit.max_age_days', return_value=14):
            self.assertEqual(np_.open_to_branch('140', ['CAT', 'BRU']), set())

    def test_open_outgoing_counts_pushed_return_inside_window_only(self):
        _push('150', '100', ['CAT'], kind='branch_to_hq', qty=5, status='pushed', pushed_at=timezone.now())
        _push('150', '100', ['CAT'], kind='branch_to_hq', qty=9, status='pushed',
              pushed_at=timezone.now() - timedelta(days=30))
        with mock.patch('apps.purchasing.in_transit.max_age_days', return_value=14):
            self.assertEqual(np_.open_outgoing('150', ['CAT']), {'CAT': 5.0})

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
        q = mock.patch.object(np_, 'pending_softech_isrs', return_value={})
        self.pending = q.start()
        self.addCleanup(q.stop)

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
        self._don()
        self.assertFalse(IsrPush.objects.filter(dest_branchcode='170').exists())
        self.assertFalse(TransferRequest.objects.filter(requesting_branch=self.br['170']).exists())

    def test_proposed_needy_draft_never_superseded(self):
        old = IsrPush.objects.create(
            branchcode='100', dest_branchcode='140', kind='hq_to_branch', status='proposed', route_tag='needy',
            params={'planner': 'needy'}, lines_snapshot=[{'itemcode': 'OTHER', 'itemqty': 2}])
        res = self._cat()
        old.refresh_from_db()
        self.assertEqual(old.status, 'proposed')
        self.assertEqual(IsrPush.objects.filter(dest_branchcode='140').count(), 1)
        self.assertEqual([r['branch'] for r in res['isr']], ['130'])
        self.assertEqual([(s['branch'], s['code'], s['reason']) for s in res['skipped']],
                         [('140', 'CAT', 'route_busy')])
        self.assertEqual(res['skipped'][0]['name'], 'CATAFLAM')

    def test_general_approved_draft_blocks_only_its_own_items(self):
        snap = _cataflam_snap()
        snap['names']['DOG'] = 'DOGFLAM'
        snap['isrs'][0]['lines'].append({'code': 'DOG', 'qty': 10.0, 'cost': 55.9, 'price': 86})
        for b in list(snap['stock']):
            snap['stock'][b]['DOG'] = snap['stock'][b]['CAT']
        for key in [k for k in snap['eng'] if k.startswith('CAT|')]:
            snap['eng']['DOG|' + key.split('|')[1]] = snap['eng'][key]
        IsrPush.objects.create(branchcode='100', dest_branchcode='140', kind='hq_to_branch', status='approved',
                               route_tag='', lines_snapshot=[{'itemcode': 'CAT', 'itemqty': 5}])
        res = np_.create_needy_proposals(snap, 1.25, fill=0.8, basis='recommended', **self.KW)
        mine = IsrPush.objects.get(route_tag='needy', dest_branchcode='140')
        self.assertEqual([ln['itemcode'] for ln in mine.lines_snapshot], ['DOG'])
        self.assertIn(('140', 'CAT', 'exists'), [(s['branch'], s['code'], s['reason']) for s in res['skipped']])
        self.assertFalse([s for s in res['skipped'] if s['branch'] == '140' and s['reason'] == 'route_busy'])

    def test_donor_branch_rows_are_locked_with_the_needy_ones(self):
        import re
        with CaptureQueriesContext(connection) as ctx:
            self._don()
        locks = [q['sql'] for q in ctx.captured_queries if 'FOR UPDATE' in q['sql'] and 'branches_branch' in q['sql']]
        self.assertEqual(len(locks), 1)
        pks = {int(x) for x in re.findall(r'\d+', locks[0].split('IN (')[1].split(')')[0])}
        self.assertEqual(pks, {self.br['130'].pk, self.br['160'].pk})

    def test_donor_excess_shared_between_needy_branches_in_one_call(self):
        tr = TransferRequest.objects.create(requesting_branch=self.br['150'], supplying_branch=self.br['160'],
                                            status='draft')
        TransferRequestItem.objects.create(request=tr, item=make_item('x', 'X'), quantity=Decimal('15'))
        plan = {'items': [{'code': 'X', 'needy': ['130', '140'], 'rows': {
            '130': {'from_hq': 0, 'from_donors': {'160': 10}},
            '140': {'from_hq': 0, 'from_donors': {'160': 8}},
            '160': {'excess': 28.0}}}]}
        with mock.patch('apps.purchasing.network_plan.plan_network', return_value=plan):
            res = self._don()
        self.assertEqual([(t['branch'], t['qty']) for t in res['transfers']], [('130', 10), ('140', 3)])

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


def _requester_snap(pi, item_code):
    """A request for `item_code` from branch 130; 150 did not ask but sells it and has none; HQ holds 20."""
    return {'isr_numbers': [pi['isr']], 'isrs': [pi], 'branches': ['130', '150'], 'branch_names': {}, 'down': [],
            'fallback': {}, 'run_id': None, 'taken_at': '2026-12-04T10:00:00', 'names': {},
            'eng': {f'{item_code}|150': [10.0, 0.0], f'{item_code}|130': [1.0, 0.0]},
            'stock': {'100': {item_code: 20.0}, '130': {item_code: 0.0}, '150': {item_code: 0.0}}}


@override_settings(SUPPLY_ERP_GROUPS='10,19,21,27')
class NeedyEndpointTests(TestCase):
    """The three screens' needy-proposal POSTs: same gate, inputs, confirmed-lines rule and fresh read as
    the transfer creators beside them."""

    def setUp(self):
        from apps.tests.test_branch_requests import _branch, _items, _user
        make_hq('100', self)
        cache.clear()
        self.b130, self.b150 = _branch('130'), _branch('150')
        for code in ('140', '160', '170'):
            _branch(code)
        self.a, self.b = _items('ELIQUIS 2.5MG 20TAB (XX)  (2STRIPSX10)', 'CELLCEPT 500MG 50TAB (XX) (5 STRIPSX10)')
        p = mock.patch('apps.purchasing.isr_writer.build_items_plan', side_effect=_fake_items_plan)
        p.start()
        self.addCleanup(p.stop)
        q = mock.patch.object(np_, 'pending_softech_isrs', return_value={})
        self.pending = q.start()
        self.addCleanup(q.stop)
        self.c = APIClient()
        self.c.force_authenticate(_user('18', group=19))
        self.viewer = _user('ph1', role='pharmacist')

    def test_isr_needy_creates(self):
        from apps.purchasing import isr_fulfillment as F
        with mock.patch.object(F, 'collect', return_value=_cataflam_snap()) as col:
            r = self.c.post('/api/purchasing/isr/fulfilment/needy/',
                            {'isrs': '1', 'coverage': 1.25, 'fill_coverage': 0.8, 'basis': 'recommended', 'token': 'old'},
                            format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(col.call_count, 1)                               # fresh read, never the cached token
        self.assertEqual({x['branch'] for x in r.data['isr']}, {'140', '130'})
        self.assertIn('plan', r.data)
        self.assertIn('skipped', r.data)
        self.assertEqual(IsrPush.objects.filter(route_tag='needy').count(), 2)
        self.assertTrue(all(p.params.get('source') == 'ISR 1' for p in IsrPush.objects.all()))

    def test_isr_needy_nothing_created_is_200(self):
        from apps.purchasing import isr_fulfillment as F
        body = {'isrs': '1', 'coverage': 1.25, 'fill_coverage': 0.8, 'basis': 'recommended'}
        with mock.patch.object(F, 'collect', return_value=_cataflam_snap()):
            self.assertEqual(self.c.post('/api/purchasing/isr/fulfilment/needy/', body, format='json').status_code, 201)
            self.assertEqual(self.c.post('/api/purchasing/isr/fulfilment/needy/', body, format='json').status_code, 200)

    def test_view_only_refused(self):
        c = APIClient()
        c.force_authenticate(self.viewer)
        for url in ('/api/purchasing/isr/fulfilment/needy/', '/api/purchasing/isr/branch-requests/1/needy/',
                    '/api/shortage/lists/1/needy-proposals/'):
            r = c.post(url, {'isrs': '1', 'coverage': 1}, format='json')
            self.assertEqual(r.status_code, 403, url)
            self.assertEqual(r.data['detail'], 'غير مصرح لك بإنشاء مقترحات التحويل.')
        self.assertEqual(IsrPush.objects.count(), 0)

    def _request(self, confirmed=True, status='new'):
        from apps.supply.models import BranchRequest, BranchRequestLine as L
        req = BranchRequest.objects.create(branch=self.b130, status=status)
        L.objects.create(request=req, raw_text='Eliquis', item=self.a, qty=5, confirmed=confirmed, score=0.95)
        return req

    def test_wa_needy_requires_confirmed_lines(self):
        from apps.purchasing import isr_fulfillment as F
        req = self._request(confirmed=False)
        with mock.patch.object(F, 'collect_requests') as col:
            r = self.c.post(f'/api/purchasing/isr/branch-requests/{req.pk}/needy/', {'coverage': 1.5}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('أكِّد الأصناف أولاً', r.data['detail'])
        col.assert_not_called()

    def test_wa_needy_cancelled_refused(self):
        req = self._request(status='cancelled')
        r = self.c.post(f'/api/purchasing/isr/branch-requests/{req.pk}/needy/', {'coverage': 1.5}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data['detail'], 'الطلب ملغى.')

    def test_wa_needy_creates(self):
        from apps.purchasing import isr_fulfillment as F
        req = self._request()
        code = self.a.softech_id
        with mock.patch.object(F, 'collect_requests', side_effect=lambda isrs: _requester_snap(isrs[0], code)) as col:
            r = self.c.post(f'/api/purchasing/isr/branch-requests/{req.pk}/needy/',
                            {'coverage': 1.5, 'basis': 'requested'}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual([l['code'] for l in col.call_args[0][0][0]['lines']], [code])
        self.assertEqual([x['branch'] for x in r.data['isr']], ['150'])
        self.assertEqual(IsrPush.objects.get().params['source'], f'WA-{req.pk}')
        self.assertIn(f'WA-{req.pk}', IsrPush.objects.get().notes)

    def _list(self):
        from apps.shortage.models import ShortageItem, ShortageList
        sl = ShortageList.objects.create(branch=self.b130, title='نواقص')
        ShortageItem.objects.create(shortage_list=sl, item=self.a, raw_name='eliquis', quantity_needed=5,
                                    is_confirmed=True)
        return sl

    def test_shortage_needy_creates(self):
        from apps.purchasing import isr_fulfillment as F
        sl = self._list()
        code = self.a.softech_id
        with mock.patch.object(F, 'collect_requests', side_effect=lambda isrs: _requester_snap(isrs[0], code)):
            r = self.c.post(f'/api/shortage/lists/{sl.pk}/needy-proposals/',
                            {'coverage': 1.5, 'basis': 'requested'}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(IsrPush.objects.get().params['source'], f'SL-{sl.pk}')
        self.assertIn('via_request', r.data['plan'])

    def test_shortage_needy_unconfirmed_is_400(self):
        from apps.shortage.models import ShortageList
        sl = ShortageList.objects.create(branch=self.b130, title='فارغ')
        r = self.c.post(f'/api/shortage/lists/{sl.pk}/needy-proposals/', {'coverage': 1.5}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_shortage_list_from_request_uses_request_ref(self):
        from apps.purchasing import isr_fulfillment as F
        sl = self._list()
        req = self._request()
        req.shortage_list = sl
        req.save()
        code = self.a.softech_id
        with mock.patch.object(F, 'collect_requests', side_effect=lambda isrs: _requester_snap(isrs[0], code)):
            r = self.c.post(f'/api/shortage/lists/{sl.pk}/needy-proposals/', {'coverage': 1.5}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(IsrPush.objects.get().params['source'], f'WA-{req.pk}')


def _numeric_cat_snap():
    """The cataflam snapshot with a SOFTECH-style numeric item code (the pending read keeps digit-only codes)."""
    import json
    return json.loads(json.dumps(_cataflam_snap()).replace('CAT', '1001'))


class _Cur:
    def __init__(self, rows, log, fail=False):
        self.rows, self.log, self.fail, self.closed = rows, log, fail, False

    def execute(self, sql, *a):
        if self.fail:
            raise RuntimeError('boom')
        self.log.append(sql)
        self.params = getattr(self, 'params', []) + [list(a[0]) if a else []]

    def fetchall(self):
        return self.rows

    def close(self):
        self.closed = True


class _Conn:
    def __init__(self, rows=(), fail=False):
        self.log, self.closed = [], False
        self.cur = _Cur(list(rows), self.log, fail)

    def cursor(self):
        return self.cur

    def close(self):
        self.closed = True


@override_settings(SUPPLY_ERP_GROUPS='10,19,21,27')
class PendingSoftechIsrTests(TestCase):
    KW = dict(source_ref='ISR-1', source_label='ISR 1')
    DETAIL = 'طلب الفرع مفتوح في SOFTECH #2614099'

    def setUp(self):
        make_hq('100', self)
        cache.clear()
        self.br = {c: make_branch(f'فرع {c}', c) for c in ('130', '140', '150', '160', '170')}
        make_item('x', 'X')
        p = mock.patch('apps.purchasing.isr_writer.build_items_plan', side_effect=_fake_items_plan)
        p.start()
        self.addCleanup(p.stop)

    def test_pending_isr_skips_item(self):
        with mock.patch.object(np_, 'pending_softech_isrs', return_value={('140', 'CAT'): '2614099'}) as m:
            res = np_.create_needy_proposals(_cataflam_snap(), 1.25, fill=0.8, basis='recommended', **self.KW)
        self.assertEqual([r['branch'] for r in res['isr']], ['130'])
        self.assertFalse(IsrPush.objects.filter(dest_branchcode='140').exists())
        row = [s for s in res['skipped'] if s['branch'] == '140'][0]
        self.assertEqual((row['code'], row['reason'], row['detail']), ('CAT', 'pending_isr', self.DETAIL))
        self.assertEqual(m.call_count, 1)
        self.assertEqual(m.call_args.kwargs['exclude_isrs'], ['1'])
        self.assertEqual(sorted(m.call_args.args[0]), ['130', '140'])
        self.assertEqual(m.call_args.args[1], ['CAT'])

    def test_pending_isr_blocks_donor_part_too(self):
        with mock.patch.object(np_, 'pending_softech_isrs', return_value={('130', 'X'): '77'}):
            res = np_.create_needy_proposals(_donor_snap(), 1, fill=1, basis='requested', **self.KW)
        self.assertEqual(res['transfers'], [])
        self.assertFalse(TransferRequest.objects.exists())
        self.assertIn(('130', 'X', 'pending_isr'), [(s['branch'], s['code'], s['reason']) for s in res['skipped']])

    def test_selected_isrs_excluded(self):
        conn = _Conn()
        with mock.patch('config.sybase.get_sybase_connection', return_value=conn):
            np_.pending_softech_isrs(['130'], ['1001'], exclude_isrs=['2614001', 'x1', '2614002'])
        self.assertIn('m.isrdocnumber NOT IN (?,?)', conn.log[0])
        self.assertEqual(conn.cur.params[0][-2:], [2614001, 2614002])

    def test_query_shape(self):
        conn = _Conn(rows=[('130', '1001 ', 2614099), ('130', '1001', 2614100), ('140', '1002', 5)])
        with mock.patch('config.sybase.get_sybase_connection', return_value=conn):
            got = np_.pending_softech_isrs(['130', '140', '100', 'x9'], ['1001', '1002', 'CAT', "1'3"])
        sql, params = conn.log[0], conn.cur.params[0]
        self.assertIn('m.branchcode IN (?,?)', sql)
        self.assertIn('l.itemcode IN (?,?)', sql)
        self.assertIn('m.docdate >= ?', sql)
        self.assertNotIn('NOT IN', sql)                       # nothing excluded here
        self.assertNotIn('dateadd', sql)
        self.assertEqual(params[:4], ['130', '140', '1001', '1002'])   # '100', 'x9', 'CAT', "1'3" dropped
        self.assertEqual(len(params), 5)
        cutoff = params[4]
        self.assertIsNone(cutoff.tzinfo)
        days = (timezone.localtime(timezone.now()).replace(tzinfo=None) - cutoff).total_seconds() / 86400
        self.assertAlmostEqual(days, 14, delta=0.01)
        self.assertEqual(got, {('130', '1001'): '2614100', ('140', '1002'): '5'})
        self.assertTrue(conn.cur.closed and conn.closed)

    def test_chunks_item_codes_at_500(self):
        conn = _Conn()
        with mock.patch('config.sybase.get_sybase_connection', return_value=conn):
            np_.pending_softech_isrs(['130'], [str(i) for i in range(1, 1202)])
        self.assertEqual(len(conn.log), 3)

    def test_nothing_to_ask_no_read(self):
        with mock.patch('config.sybase.get_sybase_connection') as g:
            self.assertEqual(np_.pending_softech_isrs([], ['A']), {})
            self.assertEqual(np_.pending_softech_isrs(['130'], []), {})
        g.assert_not_called()

    def test_read_failure_raises_and_closes(self):
        conn = _Conn(fail=True)
        with mock.patch('config.sybase.get_sybase_connection', return_value=conn):
            with self.assertRaises(np_.PendingIsrUnavailable):
                np_.pending_softech_isrs(['130'], ['1001'])
        self.assertTrue(conn.cur.closed and conn.closed)

    def test_read_failure_creates_nothing(self):
        with mock.patch('config.sybase.get_sybase_connection', side_effect=RuntimeError('down')):
            with self.assertRaises(np_.PendingIsrUnavailable):
                np_.create_needy_proposals(_numeric_cat_snap(), 1.25, fill=0.8, basis='recommended', **self.KW)
        self.assertFalse(IsrPush.objects.exists())
        self.assertFalse(TransferRequest.objects.exists())

    def test_integrity_error_detail_is_fixed_arabic(self):
        from django.db import IntegrityError
        with mock.patch.object(np_, 'pending_softech_isrs', return_value={}), \
                mock.patch('apps.purchasing.isr_writer._persist_proposal',
                           side_effect=IntegrityError('uq_secret_constraint')):
            res = np_.create_needy_proposals(_cataflam_snap(), 1.25, fill=0.8, basis='recommended', **self.KW)
        details = {s['detail'] for s in res['skipped']}
        self.assertEqual(details, {'تعذّر إنشاء المقترح — يوجد مقترح مفتوح لنفس المسار'})

    def test_endpoint_503_on_read_failure(self):
        from apps.purchasing import isr_fulfillment as F
        from apps.tests.test_branch_requests import _user
        c = APIClient()
        c.force_authenticate(_user('18', group=19))
        with mock.patch.object(F, 'collect', return_value=_numeric_cat_snap()), \
                mock.patch('config.sybase.get_sybase_connection', side_effect=RuntimeError('down')):
            r = c.post('/api/purchasing/isr/fulfilment/needy/',
                       {'isrs': '1', 'coverage': 1.25, 'fill_coverage': 0.8, 'basis': 'recommended'}, format='json')
        self.assertEqual(r.status_code, 503, getattr(r, 'data', None))
        self.assertEqual(r.data, {'detail': 'تعذّر قراءة طلبات الفروع المفتوحة من سيرفر الرئيسي — أعد المحاولة.'})
        self.assertFalse(IsrPush.objects.exists())
