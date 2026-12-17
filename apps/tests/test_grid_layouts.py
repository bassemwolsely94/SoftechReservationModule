"""Grid columns wave 1 — per-user column order on data grids (/api/personal/grid-layouts/<grid>/).

A layout is the caller's own row only: another user never reads or overwrites it. Bad grid keys and
bad order bodies are refused; duplicates collapse; DELETE resets to the default (empty) order.
"""
from django.test import TestCase
from rest_framework.test import APIClient

from apps.personal.models import GridLayout
from apps.tests.factories import make_anon_client, make_branch, make_user

from .perf.budget import assert_budget

GRID = 'purchasing.network'
URL = f'/api/personal/grid-layouts/{GRID}/'


def _client(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


class GridLayoutApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.branch = make_branch()
        cls.u1, cls.p1, _ = make_user('gl_owner', branch=cls.branch)
        cls.u2, cls.p2, _ = make_user('gl_other', branch=cls.branch)

    def setUp(self):
        self.c1, self.c2 = _client(self.u1), _client(self.u2)

    def _put(self, order, client=None, url=URL):
        return (client or self.c1).put(url, {'order': order}, format='json')

    def test_get_without_row_is_empty(self):
        r = self.c1.get(URL)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data, {'grid': GRID, 'order': []})

    def test_put_then_get(self):
        r = self._put(['code', 'name', 'gap'])
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data, {'grid': GRID, 'order': ['code', 'name', 'gap']})
        self.assertEqual(self.c1.get(URL).data['order'], ['code', 'name', 'gap'])
        self._put(['name', 'code'])
        self.assertEqual(self.c1.get(URL).data['order'], ['name', 'code'])
        self.assertEqual(GridLayout.objects.filter(staff=self.p1).count(), 1)

    def test_other_user_cannot_see_or_overwrite(self):
        self._put(['code', 'name'])
        self.assertEqual(self.c2.get(URL).data['order'], [])
        self._put(['gap'], client=self.c2)
        self.assertEqual(self.c1.get(URL).data['order'], ['code', 'name'])
        self.assertEqual(self.c2.get(URL).data['order'], ['gap'])
        self.assertEqual(self.c2.delete(URL).status_code, 204)
        self.assertEqual(self.c1.get(URL).data['order'], ['code', 'name'])

    def test_invalid_grid_key_refused(self):
        bad = '/api/personal/grid-layouts/A%20B/'
        self.assertEqual(self.c1.get(bad).status_code, 400)
        self.assertEqual(self._put(['code'], url=bad).status_code, 400)
        self.assertEqual(self.c1.get(f'/api/personal/grid-layouts/{"a" * 61}/').status_code, 400)
        self.assertFalse(GridLayout.objects.exists())

    def test_invalid_order_refused(self):
        for order in ([f'c{i}' for i in range(81)], ['code', 5], ['x' * 41], [''], 'code', None):
            r = self._put(order)
            self.assertEqual(r.status_code, 400, order)
            self.assertTrue(r.data['detail'])
        self.assertEqual(self.c1.put(URL, {}, format='json').status_code, 400)
        self.assertEqual(self._put([f'c{i}' for i in range(80)]).status_code, 200)
        self.assertEqual(self._put(['x' * 40]).status_code, 200)

    def test_duplicates_collapse_in_order(self):
        r = self._put(['name', 'code', 'name', 'gap', 'code'])
        self.assertEqual(r.data['order'], ['name', 'code', 'gap'])
        self.assertEqual(GridLayout.objects.get(staff=self.p1).order, ['name', 'code', 'gap'])

    def test_delete_resets(self):
        self._put(['code', 'name'])
        self.assertEqual(self.c1.delete(URL).status_code, 204)
        self.assertEqual(self.c1.get(URL).data['order'], [])
        self.assertEqual(self.c1.delete(URL).status_code, 204)     # nothing left: still fine

    def test_anonymous_refused(self):
        anon = make_anon_client()
        self.assertEqual(anon.get(URL).status_code, 401)
        self.assertEqual(anon.put(URL, {'order': ['a']}, format='json').status_code, 401)
        self.assertEqual(anon.delete(URL).status_code, 401)


class GridLayoutBudget(TestCase):
    """The read is one own row, whatever the order length or how many other layouts exist."""

    def setUp(self):
        branch = make_branch()
        self.user, self.me, _ = make_user('perf_gl_me', branch=branch)
        _, self.other, _ = make_user('perf_gl_other', branch=branch)
        self.client_ = _client(self.user)

    def _grow(self):
        GridLayout.objects.create(staff=self.me, grid=GRID, order=[f'c{i}' for i in range(60)])
        for i in range(20):
            GridLayout.objects.create(staff=self.other, grid=f'g{i}', order=['a', 'b'])
            GridLayout.objects.create(staff=self.me, grid=f'g{i}', order=['a', 'b'])

    def test_grid_layout_get(self):
        assert_budget(self, 'personal/grid-layouts', self.client_, URL,
                      grow=self._grow, min_rows=60, rows_of=lambda r: len(r.data['order']))
