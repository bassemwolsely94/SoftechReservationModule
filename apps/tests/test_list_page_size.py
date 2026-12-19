"""
The nine long lists honour the page size their screens ask for (list-cap fix, task 1).

Before: DRF's stock paginator ignored `?page_size=`, so a screen asking for 100–500 rows silently received 50.
Each list below gets 60 rows and must: answer 50 with no parameter (default unchanged), answer all 60 for
`?page_size=500` (count 60), cap an oversized request at `max_page_size` (patched to 55 so 501 rows are not
needed), keep the page-size on the `next` link, and page stably when every row ties on the sort key (no row
repeated or lost between pages; the ORDER BY of the paged query ends in the primary key).
"""
import datetime
from unittest import mock

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.audit.models import AbuseFlag, AuditLog
from apps.branches.models import Branch
from apps.followups.models import FollowUpTask
from apps.purchasing.models import (
    DemandCalculationRun, ItemDemandAggregated, ItemDemandMetrics,
    TransferRecommendation, TransferRecommendationRun,
)
from apps.reservations.models import Reservation
from apps.transfers.models import TransferRequest, TransferRequestItem
from apps.transits.models import InTransitNote, InTransitTransfer
from core.pagination import ListPagination

from .factories import make_admin, make_branch, make_branch2, make_item, make_pharmacist, make_user

ROWS = 60
# the ORDER BY text of the paged query ends with the primary key: ... "<table>"."id" [ASC|DESC] LIMIT n
_ENDS_IN_PK = r'\."id"(?: ASC| DESC)?\s+LIMIT'


def _ids(resp):
    return [r['id'] for r in resp.data['results']]


class PageSizeChecks:
    """Mixin: a subclass sets `url` and `client_`, and builds ROWS rows in `make_rows()` (called in setUp)."""
    url = ''
    model = None            # the list's own model (its table is the one the paged query reads)
    ordering_param = ''     # a real, low-variety sort field of the view, as the screen would send it
    base_params: dict = {}   # always sent (a test client ignores a query string in the path when data is given)

    def _get(self, **params):
        return self.client_.get(self.url, {**self.base_params, **params})

    def test_default_page_is_50(self):
        r = self._get()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['count'], ROWS)
        self.assertEqual(len(r.data['results']), 50)

    def test_page_size_500_returns_every_row(self):
        r = self._get(page_size=500)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['count'], ROWS)
        self.assertEqual(len(r.data['results']), ROWS)
        self.assertIsNone(r.data['next'])
        self.assertEqual(len(set(_ids(r))), ROWS)

    def test_oversized_request_is_capped(self):
        with mock.patch.object(ListPagination, 'max_page_size', 55):
            r = self._get(page_size=9999)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['count'], ROWS)
        self.assertEqual(len(r.data['results']), 55)

    def test_page_size_survives_on_the_next_link(self):
        r = self._get(page_size=25)
        self.assertEqual(len(r.data['results']), 25)
        self.assertIn('page_size=25', r.data['next'])

    def test_tied_rows_page_without_repeats_or_gaps(self):
        self.tie_sort_keys()
        seen = []
        for page in (1, 2, 3):
            r = self._get(page_size=25, page=page)
            self.assertEqual(r.status_code, 200)
            seen += _ids(r)
        self.assertEqual(len(seen), ROWS)
        self.assertEqual(len(set(seen)), ROWS, 'a row repeated between pages')

    def _paged_order_by(self, **params):
        """The ORDER BY text of the one row-fetching, LIMITed query on the list's own table."""
        table = self.model._meta.db_table
        with CaptureQueriesContext(connection) as ctx:
            r = self._get(page_size=25, **params)
        self.assertEqual(r.status_code, 200)
        rows = [q['sql'] for q in ctx.captured_queries
                if q['sql'].startswith('SELECT') and ' LIMIT ' in q['sql'] and not q['sql'].startswith('SELECT COUNT(')
                and f'FROM "{table}"' in q['sql']]
        self.assertEqual(len(rows), 1, f'expected one paged query on {table}, got {len(rows)}')
        self.assertIn('ORDER BY', rows[0])
        return rows[0].rsplit('ORDER BY', 1)[1]

    def test_paged_query_orders_by_primary_key_last(self):
        self.tie_sort_keys()
        order = self._paged_order_by()
        self.assertRegex(order, _ENDS_IN_PK, 'the default order does not end in the primary key: ' + order)

    def test_chosen_order_is_applied_and_ends_in_primary_key(self):
        """A user-chosen ?ordering= must still end in the pk (the OrderingFilter replaces the view's own sort)."""
        order = self._paged_order_by(ordering=self.ordering_param)
        self.assertIn(f'"{self.ordering_param.lstrip("-")}"', order,
                      f'ordering={self.ordering_param} was ignored or rejected: ' + order)
        self.assertRegex(order, _ENDS_IN_PK, 'the chosen order does not end in the primary key: ' + order)

    def test_tied_rows_under_chosen_order_page_without_repeats_or_gaps(self):
        self.tie_sort_keys()
        seen = []
        for page in (1, 2, 3):
            r = self._get(page_size=25, page=page, ordering=self.ordering_param)
            self.assertEqual(r.status_code, 200)
            seen += _ids(r)
        self.assertEqual(len(seen), ROWS)
        self.assertEqual(len(set(seen)), ROWS, 'a row repeated between pages under the chosen order')

    def tie_sort_keys(self):
        """Hook: make every row equal on the list's default sort key (default: already tied)."""


# ── Transfers ──────────────────────────────────────────────────────────────────

class TransfersPageSize(PageSizeChecks, TestCase):
    url = '/api/transfers/'
    model = TransferRequest
    ordering_param = '-status'

    def setUp(self):
        _, self.admin, self.client_ = make_admin('ps_tr_admin')
        a, b = make_branch(), make_branch2()
        item = make_item()
        for _ in range(ROWS):
            tr = TransferRequest.objects.create(requesting_branch=a, supplying_branch=b, created_by=self.admin,
                                                status='draft')
            TransferRequestItem.objects.create(request=tr, item=item, quantity=1)

    def tie_sort_keys(self):
        TransferRequest.objects.update(created_at=timezone.now())


# ── In-transit ─────────────────────────────────────────────────────────────────

class TransitsPageSize(PageSizeChecks, TestCase):
    url = '/api/transits/'
    model = InTransitTransfer
    ordering_param = '-transit_status'

    def setUp(self):
        _, _, self.client_ = make_admin('ps_tx_admin')
        today = timezone.localdate()
        for i in range(ROWS):   # default sort: -days_in_transit, -issue_date — identical on every row
            InTransitTransfer.objects.create(erp_doc_number=str(5000 + i), erp_supplying_branch_code='130',
                                             erp_receiving_branch_code='100', issue_date=today,
                                             transit_status='in_transit', items_snapshot=[])

    def tie_sort_keys(self):
        InTransitTransfer.objects.update(days_in_transit=3, issue_date=timezone.localdate())

    def test_the_list_never_reads_notes_and_the_detail_still_shows_them(self):
        """The list row has no notes, but the view used to load them all: on office data (157,753 notes) that
        made 200 rows take 1.7 s instead of 0.3 s. The query budget alone does not catch it."""
        row = InTransitTransfer.objects.first()
        note = InTransitNote.objects.create(transfer=row, note_type='note', body='ملاحظة اختبار')
        table = InTransitNote._meta.db_table
        with CaptureQueriesContext(connection) as ctx:
            self.assertEqual(self._get(page_size=500).status_code, 200)
        self.assertEqual([q['sql'] for q in ctx.captured_queries if table in q['sql']], [])
        detail = self.client_.get(f'{self.url}{row.pk}/')
        self.assertEqual(detail.status_code, 200)
        self.assertIn(note.pk, [n['id'] for n in detail.data['notes']])


# ── Reservations (branch-scoped) ───────────────────────────────────────────────

class ReservationsPageSize(PageSizeChecks, TestCase):
    url = '/api/reservations/'
    model = Reservation
    ordering_param = '-priority'

    def setUp(self):
        self.branch = make_branch()
        _, self.admin, self.client_ = make_admin('ps_rs_admin')
        self.item = make_item()
        self._make(self.branch, ROWS)

    def _make(self, branch, n, start=0):
        for i in range(start, start + n):
            Reservation.objects.create(item=self.item, branch=branch, quantity_requested=1,
                                       contact_name=f'عميل {i}', contact_phone=f'0100000{i:04d}',
                                       created_by=self.admin)

    def tie_sort_keys(self):
        Reservation.objects.update(created_at=timezone.now())

    def test_branch_user_at_500_still_sees_only_their_branch(self):
        other = make_branch2()
        self._make(other, 15, start=ROWS)
        _, _, pharma = make_pharmacist('ps_rs_pharma', branch=self.branch)
        r = pharma.get(self.url, {'page_size': 500})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['count'], ROWS)
        self.assertEqual(len(r.data['results']), ROWS)
        mine = set(Reservation.objects.filter(branch=self.branch).values_list('id', flat=True))
        self.assertEqual(set(_ids(r)), mine)
        # and the all-branch admin, same size, sees both branches
        self.assertEqual(self.client_.get(self.url, {'page_size': 500}).data['count'], ROWS + 15)


# ── Audit log + abuse flags ────────────────────────────────────────────────────

class AuditLogPageSize(PageSizeChecks, TestCase):
    # the model_name filter isolates this test's rows from any audit row the setUp itself writes
    url = '/api/audit/logs/'
    model = AuditLog
    ordering_param = '-action'
    base_params = {'model_name': 'PageSizeProbe'}

    def setUp(self):
        _, self.admin, self.client_ = make_admin('ps_al_admin')
        for i in range(ROWS):
            AuditLog.objects.create(action='user_login', user=self.admin, user_name='probe',
                                    model_name='PageSizeProbe', object_id=str(i))

    def tie_sort_keys(self):
        AuditLog.objects.filter(model_name='PageSizeProbe').update(created_at=timezone.now())


class AbuseFlagPageSize(PageSizeChecks, TestCase):
    url = '/api/audit/flags/'
    model = AbuseFlag
    ordering_param = '-severity'

    def setUp(self):
        _, self.admin, self.client_ = make_admin('ps_af_admin')
        for i in range(ROWS):
            AbuseFlag.objects.create(staff=self.admin, flag_type='frequent_edits', description=f'probe {i}')

    def tie_sort_keys(self):
        AbuseFlag.objects.update(detected_at=timezone.now())


# ── Follow-ups ─────────────────────────────────────────────────────────────────

class FollowUpsPageSize(PageSizeChecks, TestCase):
    url = '/api/followups/tasks/'
    model = FollowUpTask
    ordering_param = '-priority_score'   # what the follow-ups screen sends

    def setUp(self):
        _, _, self.client_ = make_admin('ps_fu_admin')
        branch, item = make_branch(), make_item()
        for _ in range(ROWS):
            FollowUpTask.objects.create(item=item, branch=branch, task_type='refill', status='pending',
                                        due_date=timezone.localdate())

    def tie_sort_keys(self):
        FollowUpTask.objects.update(due_date=timezone.localdate(), created_at=timezone.now())


# ── /purchasing: network, per-branch, transfer recommendations ─────────────────

class _PurchasingBase(PageSizeChecks):
    def _base(self):
        self.run = DemandCalculationRun.objects.create(status='success')
        self.b1 = Branch.objects.create(softech_branch_id='101', name='B1', name_ar='ب', is_active=True)
        self.b2 = Branch.objects.create(softech_branch_id='102', name='B2', name_ar='ج', is_active=True)
        _, _, self.client_ = make_user('ps_pu_buyer', role='purchasing', branch=self.b1, access_all=True)
        self.today = datetime.date(2026, 11, 3)

    def _item(self, i):
        return make_item(f'دواء {i}', f'M{i:05d}')


class AggregatedPageSize(_PurchasingBase, TestCase):
    url = '/api/purchasing/aggregated/'
    model = ItemDemandAggregated
    ordering_param = '-abc_class'

    def setUp(self):
        self._base()
        for i in range(1, ROWS + 1):   # default sort -total_monthly_value: all 0 → every row ties
            ItemDemandAggregated.objects.create(run=self.run, item=self._item(i), calc_date=self.today,
                                                total_monthly_avg=1, total_current_stock=i % 9)


class MetricsPageSize(_PurchasingBase, TestCase):
    url = '/api/purchasing/metrics/'
    model = ItemDemandMetrics
    ordering_param = '-abc_class'

    def setUp(self):
        self._base()
        for i in range(1, ROWS + 1):   # default sort -priority: all 0 → every row ties
            ItemDemandMetrics.objects.create(run=self.run, item=self._item(i), branch=self.b1,
                                             calc_date=self.today, monthly_avg=1)


class TransferRecsPageSize(_PurchasingBase, TestCase):
    url = '/api/purchasing/transfer-recs/'
    model = TransferRecommendation
    ordering_param = '-abc_class'

    def setUp(self):
        self._base()
        rec_run = TransferRecommendationRun.objects.create(demand_run=self.run, status='success')
        for i in range(1, ROWS + 1):   # default sort -priority_score: all 0 → every row ties
            TransferRecommendation.objects.create(run=rec_run, item=self._item(i), from_branch=self.b1,
                                                  to_branch=self.b2, quantity=1)
