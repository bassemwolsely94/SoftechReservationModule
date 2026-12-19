"""
Transfers list: «total_items» comes from the queryset's `items_count` annotation, not from prefetching every item row.

The response is unchanged (same field, same number). The list no longer issues a separate query on the items table.
"""
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.transfers.models import TransferRequest, TransferRequestItem
from apps.transfers.serializers import TransferRequestListSerializer

from .factories import make_admin, make_branch, make_branch2, make_item


class TransferListTotalItems(TestCase):
    def setUp(self):
        _, self.admin, self.client_ = make_admin('tli_admin')
        self.a, self.b = make_branch(), make_branch2()
        self.items = [make_item(name=f'صنف {i}', softech_id=f'TI{i:03d}') for i in range(3)]
        self.empty = self._tr(0)
        self.one = self._tr(1)
        self.three = self._tr(3)

    def _tr(self, n):
        tr = TransferRequest.objects.create(requesting_branch=self.a, supplying_branch=self.b,
                                            created_by=self.admin, status='draft')
        for it in self.items[:n]:
            TransferRequestItem.objects.create(request=tr, item=it, quantity=1)
        return tr

    def _totals(self, **params):
        r = self.client_.get('/api/transfers/', {'page_size': 500, **params})
        self.assertEqual(r.status_code, 200)
        return {row['id']: row['total_items'] for row in r.data['results']}

    def test_each_row_counts_its_own_lines(self):
        self.assertEqual(self._totals(), {self.empty.id: 0, self.one.id: 1, self.three.id: 3})

    def test_a_search_that_joins_items_still_counts_every_line(self):
        # the search filter joins items; the count must not shrink to the matching lines
        totals = self._totals(search=self.items[0].name)
        self.assertEqual(totals.get(self.three.id), 3)
        self.assertEqual(totals.get(self.one.id), 1)

    def test_sorting_by_items_count_does_not_change_the_numbers(self):
        r = self.client_.get('/api/transfers/', {'page_size': 500, 'ordering': '-items_count'})
        self.assertEqual([row['total_items'] for row in r.data['results']], [3, 1, 0])

    def test_the_list_does_not_query_the_items_table_on_its_own(self):
        with CaptureQueriesContext(connection) as ctx:
            self.client_.get('/api/transfers/', {'page_size': 500})
        standalone = [q['sql'] for q in ctx.captured_queries if 'FROM "transfers_transferrequestitem"' in q['sql']]
        self.assertEqual(standalone, [])

    def test_the_serializer_still_counts_without_the_annotation(self):
        # a caller that hands it a plain instance (no annotation, no prefetch) gets the same number
        self.assertEqual(TransferRequestListSerializer(self.three).data['total_items'], 3)
        self.assertEqual(TransferRequestListSerializer(self.empty).data['total_items'], 0)
