"""
Six older lists paged with no fixed order, so a row could repeat or go missing between pages (Django's
UnorderedObjectListWarning, seen in the security sweep). Each now has an order that ends in the primary key.
"""
import re
import warnings
from datetime import time
from unittest.mock import patch

from django.core.paginator import UnorderedObjectListWarning
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.pagination import PageNumberPagination

from apps.chronic.models import ActiveIngredient, ItemIngredientMap
from apps.hr.models import LeaveBalance, LeaveType, ShiftTemplate
from apps.pbx.models import PBXQueue
from apps.replacement.models import ReplacementGrant
from apps.tasks.models import TaskSchedule

from .factories import make_admin, make_item, make_user


class _PageOrder:
    """`expected` = the ids in the order the whole list must come back in, read three rows at a time."""
    url = None
    model = None
    params = {}

    def setUp(self):
        _, self.admin, self.client_ = make_admin('page_order_admin')
        self.expected = self.build()
        patcher = patch.object(PageNumberPagination, 'page_size', 3)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _page(self, n):
        r = self.client_.get(self.url, {**self.params, 'page': n})
        self.assertEqual(r.status_code, 200, r.data)
        return r.data

    def test_pages_give_every_row_once_in_the_expected_order(self):
        seen, n = [], 1
        while True:
            data = self._page(n)
            seen += [row['id'] for row in data['results']]
            if not data['next']:
                break
            n += 1
        self.assertGreater(n, 1, 'the list must span more than one page')
        self.assertEqual(seen, self.expected)

    def test_the_paged_query_ends_in_the_primary_key(self):
        with CaptureQueriesContext(connection) as ctx:
            self._page(1)
        table = f'FROM "{self.model._meta.db_table}"'
        paged = [q['sql'] for q in ctx.captured_queries
                 if table in q['sql'] and 'LIMIT 3' in q['sql'] and not q['sql'].startswith('SELECT COUNT(')]
        self.assertEqual(len(paged), 1, paged)
        self.assertRegex(paged[0], re.compile(r'ORDER BY .*"id" ASC LIMIT 3', re.S))

    def test_no_unordered_list_warning(self):
        with warnings.catch_warnings():
            warnings.simplefilter('error', UnorderedObjectListWarning)
            self._page(1)


class ItemIngredientMapOrder(_PageOrder, TestCase):
    url, model = '/api/chronic/item-maps/', ItemIngredientMap

    def build(self):
        items = [make_item(name=f'صنف {i}', softech_id=f'PO{i:03d}') for i in range(2)]
        rows = []
        for item in reversed(items):          # created last item first, main ingredient last
            for i in range(4):
                ing = ActiveIngredient.objects.create(name=f'ing {item.pk}-{i}')
                rows.append(ItemIngredientMap.objects.create(item=item, active_ingredient=ing, is_primary=i == 3))
        return [r.id for r in sorted(rows, key=lambda r: (r.item_id, not r.is_primary, r.id))]


class LeaveBalanceOrder(_PageOrder, TestCase):
    url, model = '/api/hr/leave-balances/', LeaveBalance

    def build(self):
        LeaveBalance.objects.filter(staff=self.admin).delete()
        types = [LeaveType.objects.create(code=f'po_{i}', name=f't{i}', name_ar=f't{i}') for i in range(2)]
        rows = [LeaveBalance.objects.create(staff=self.admin, leave_type=t, year=y)
                for y in (2023, 2024, 2025, 2026) for t in types]
        return [r.id for r in sorted(rows, key=lambda r: (-r.year, r.leave_type_id))]


class ShiftTemplateOrder(_PageOrder, TestCase):
    url, model = '/api/hr/shifts/', ShiftTemplate

    def build(self):
        ShiftTemplate.objects.all().delete()
        rows = [ShiftTemplate.objects.create(name='same', name_ar='نفس الاسم', start_time=time(h), end_time=time(h + 2),
                                             days_of_week='0,1')
                for h in (16, 8, 16, 8, 8, 16, 8)]
        return [r.id for r in sorted(rows, key=lambda r: (r.start_time, r.id))]


class PbxQueueOrder(_PageOrder, TestCase):
    url, model = '/api/pbx/queues/', PBXQueue

    def build(self):
        PBXQueue.objects.all().delete()
        rows = [PBXQueue.objects.create(name=f'{n}00') for n in (7, 3, 5, 1, 6, 2, 4)]
        return [r.id for r in sorted(rows, key=lambda r: r.name)]


class ReplacementGrantOrder(_PageOrder, TestCase):
    url, model = '/api/replacement/grants/', ReplacementGrant

    def build(self):
        rows = []
        for i, name in enumerate(['b', 'a', 'a', 'b', 'a', 'b', 'a']):      # shared names: only pk separates them
            user, staff, _ = make_user(f'po_grant_{i}')
            user.first_name = name
            user.save()
            rows.append((name, ReplacementGrant.objects.create(staff=staff).id))
        return [pk for _, pk in sorted(rows)]


class TaskScheduleOrder(_PageOrder, TestCase):
    url, model = '/api/tasks/schedules/', TaskSchedule

    def build(self):
        rows = [TaskSchedule.objects.create(name=n, title_template='x') for n in ('b', 'a', 'b', 'a', 'a', 'b', 'a')]
        return [r.id for r in sorted(rows, key=lambda r: (r.name, r.id))]

    def test_a_chosen_order_still_applies(self):
        TaskSchedule.objects.filter(pk=self.expected[0]).update(is_active=False)
        first = self.client_.get(self.url, {'ordering': 'is_active'}).data['results'][0]
        self.assertEqual(first['id'], self.expected[0])
