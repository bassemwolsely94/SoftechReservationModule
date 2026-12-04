"""
apps/tests/security/test_rbac_accountant.py

Finance GL owner ruling: the `accountant` is a finance-department role — ledger {view, create,
approve, export}, finance {view, export}, cheques {view}, dashboard {view}, tasks; nothing else.
It is an all-branch role (core.branch_scope, ruling R7), so a view that only checks
IsAuthenticated / all-branch would let it through: RBAC_ENFORCED_ROLES makes the middleware
refuse it even while production runs RBAC_ENFORCEMENT=log.
"""
import importlib

from django.test import TestCase, override_settings

from apps.users.management.commands.seed_permissions import ALL_ACTIONS, ALL_MODULES, PERMISSIONS
from core.middleware import module_access

from .fixtures import bearer_client, seed_code_matrix
from .routes import Tripwire
from apps.tests.factories import make_user

DECIDED = {
    'ledger': {'view', 'create', 'approve', 'export'},
    'finance': {'view', 'export'},
    'cheques': {'view'},
    'dashboard': {'view'},
    'tasks': {'view', 'create', 'edit', 'delete', 'assign', 'finalize'},
}


class AccountantMatrixTests(TestCase):

    def test_code_matrix_is_the_decided_grant_and_nothing_else(self):
        # hr view + create: own leave and permit requests (owner 2026-11-06, users 0053)
        # tax_invoicing: the accountant reviews tax documents, sending stays `finalize` (owner's tax
        # invoicing brief 2026-11-07; the grant itself is on the open list in doc 36)
        self.assertEqual({m: a for m, a in PERMISSIONS['accountant'].items() if a},
                         {**DECIDED, 'hr': {'view', 'create'}, 'tax_invoicing': {'view', 'create', 'edit', 'approve'},
                          # role review 2026-11-20: supplier A/P reconciliation split out of finance with the
                          # accountant's finance grant copied (users 0061)
                          'reconciliation': {'view', 'export'},
                          # owner BI (apps/bi): role lock = admin + accountant, every action (users 0066)
                          'bi': set(ALL_ACTIONS)})

    def test_only_admin_and_accountant_hold_ledger(self):
        holders = {r for r, mods in PERMISSIONS.items() if mods.get('ledger')}
        self.assertEqual(holders, {'admin', 'accountant'})

    def test_migration_seeds_an_explicit_row_for_every_module(self):
        mig = importlib.import_module('apps.users.migrations.0051_accountant_explicit_denials')
        # 0051's list is frozen at 2026-11-04; modules added since get their explicit rows from
        # seed_permissions (hr_attendance: admin only, named grants, 2026-11-07) or their own migration
        # (data_health: users 0055 seeds its accountant row; tax_invoicing: its own migration 0002;
        # crews: users 0057 seeds an explicit denial row for every role but admin;
        # rpa: users 0058 seeds an explicit row for every role and action, accountant denied;
        # marketplace: users 0059 does the same;
        # alerts: users 0060 seeds admin + supervisor grants and a denial row for every other role;
        # the ten role-review modules: users 0062 seeds a row for every role and action;
        # bi: users 0066 does the same, admin + accountant granted).
        later = importlib.import_module('apps.users.migrations.0055_data_health_module')
        self.assertIn('accountant', later.ROLES)
        from apps.users.management.commands.seed_permissions import ROLE_REVIEW_MODULES
        self.assertEqual(set(mig.MODULES) | {'hr_attendance', 'data_health', 'tax_invoicing', 'crews', 'rpa', 'marketplace', 'alerts', 'bi'}
                         | set(ROLE_REVIEW_MODULES), set(ALL_MODULES))
        from apps.users.models import RoleModuleAccess
        self.assertEqual(RoleModuleAccess.objects.filter(role='accountant', module='tax_invoicing').count(), len(ALL_ACTIONS))
        self.assertEqual(mig.ACTIONS, ALL_ACTIONS)
        self.assertEqual(mig.GRANTED, DECIDED)


@override_settings(RBAC_ENFORCEMENT='log')
class AccountantEnforcedInLogModeTests(TestCase):

    def setUp(self):
        seed_code_matrix()
        self.client = bearer_client(make_user('acc_rbac', role='accountant')[0])

    def tearDown(self):
        module_access.clear_cache()

    def _get(self, path):
        with Tripwire():
            return self.client.get(path)

    def test_modules_without_a_grant_are_refused(self):
        for path in ('/api/qa/inspections/', '/api/customers/', '/api/qa/templates/', '/api/enrichment/', '/api/products/',
                     '/api/referral/', '/api/loyalty/customers/'):
            with self.subTest(path=path):
                self.assertEqual(self._get(path).status_code, 403)

    def test_ledger_write_needs_the_ledger_grant_not_finance(self):
        self.assertEqual(module_access.required('/api/finance/gl/entries/', 'POST')[0], 'ledger')
        # reconciliation is its own module since the role review 2026-11-20 (accountant: view + export)
        self.assertEqual(module_access.required('/api/finance/reconciliation/unpaid/', 'GET')[0], 'reconciliation')
        # each write needs exactly the view's grant: accountant holds create/approve, not edit
        req = module_access.required
        self.assertEqual(req('/api/finance/gl/entries/', 'POST'), ('ledger', ('create',)))
        self.assertEqual(req('/api/finance/gl/entries/5/', 'PUT'), ('ledger', ('create',)))
        self.assertEqual(req('/api/finance/gl/entries/5/', 'DELETE'), ('ledger', ('create',)))
        self.assertEqual(req('/api/finance/gl/entries/5/approve/', 'POST'), ('ledger', ('approve',)))
        self.assertEqual(req('/api/finance/gl/entries/approve/', 'POST'), ('ledger', ('approve',)))
        self.assertEqual(req('/api/finance/gl/entries/5/reverse/', 'POST'), ('ledger', ('approve',)))
        self.assertEqual(req('/api/finance/gl/accounts/1101/', 'PATCH'), ('ledger', ('edit',)))
        self.assertEqual(req('/api/finance/gl/accounts/import/', 'POST'), ('ledger', ('edit',)))
        # drafting engine (Plan 2): each write needs exactly what its view checks
        gl = '/api/finance/gl/'
        self.assertEqual(req(gl + 'rules/', 'POST'), ('ledger', ('edit',)))
        self.assertEqual(req(gl + 'rules/preview/', 'POST'), ('ledger', ('view',)))
        self.assertEqual(req(gl + 'maps/bank/40/', 'PUT'), ('ledger', ('edit',)))
        self.assertEqual(req(gl + 'parties/import/', 'POST'), ('ledger', ('edit',)))
        self.assertEqual(req(gl + 'parties/propose/', 'POST'), ('ledger', ('edit',)))
        self.assertEqual(req(gl + 'parties/', 'POST'), ('ledger', ('approve',)))
        self.assertEqual(req(gl + 'parties/5/confirm/', 'POST'), ('ledger', ('approve',)))
        self.assertEqual(req(gl + 'parties/5/reject/', 'POST'), ('ledger', ('approve',)))
        self.assertEqual(req(gl + 'exceptions/5/ignore/', 'POST'), ('ledger', ('create',)))
        self.assertEqual(req(gl + 'exceptions/redraft/', 'POST'), ('ledger', ('create',)))
        self.assertEqual(req(gl + 'exceptions/5/accept-softech/', 'POST'), ('ledger', ('approve',)))
        self.assertEqual(req(gl + 'exceptions/5/keep-edit/', 'POST'), ('ledger', ('approve',)))
        self.assertEqual(req(gl + 'drafting/run/', 'POST'), ('ledger', ('create',)))
        # close and reconcile (Plan 3)
        self.assertEqual(req(gl + 'periods/', 'GET'), ('ledger', ('view',)))
        self.assertEqual(req(gl + 'periods/5/checklist/', 'GET'), ('ledger', ('view',)))
        self.assertEqual(req(gl + 'periods/5/close/', 'POST'), ('ledger', ('finalize',)))
        self.assertEqual(req(gl + 'periods/5/reopen/', 'POST'), ('ledger', ('finalize',)))
        self.assertEqual(req(gl + 'compare/refresh/', 'POST'), ('ledger', ('view',)))
        self.assertEqual(req(gl + 'compare/lines/5/explain/', 'POST'), ('ledger', ('approve',)))
        self.assertEqual(req(gl + 'compare/checks/', 'PATCH'), ('ledger', ('edit',)))
        self.assertEqual(req(gl + 'closing-stock-stores/', 'PATCH'), ('ledger', ('edit',)))
        self.assertEqual(req(gl + 'validation/', 'POST'), ('ledger', ('export',)))
        self.assertEqual(req(gl + 'manual-import/', 'POST'), ('ledger', ('create',)))
        self.assertEqual(req(gl + 'manual-import/preview/', 'POST'), ('ledger', ('create',)))
        self.assertEqual(req(gl + 'corrections/', 'POST'), ('ledger', ('create',)))
        self.assertEqual(req(gl + 'corrections/from-exception/', 'POST'), ('ledger', ('create',)))

    def test_accountant_may_reconcile_but_not_close_or_edit_the_close_setup(self):
        gl = '/api/finance/gl/'
        for path, method in ((gl + 'compare/refresh/', 'post'), (gl + 'compare/lines/987654321/explain/', 'post'),
                             (gl + 'manual-import/preview/', 'post'), (gl + 'manual-import/', 'post'),
                             (gl + 'corrections/', 'post'), (gl + 'corrections/from-exception/', 'post'),
                             (gl + 'validation/', 'post')):
            with self.subTest(path=path):
                self.assertNotEqual(getattr(self.client, method)(path, {}, format='json').status_code, 403)
        for path, method in ((gl + 'periods/987654321/close/', 'post'), (gl + 'periods/987654321/reopen/', 'post'),
                             (gl + 'compare/checks/', 'patch'), (gl + 'closing-stock-stores/', 'patch')):
            with self.subTest(path=path):
                self.assertEqual(getattr(self.client, method)(path, {}, format='json').status_code, 403)

    def test_other_roles_keep_log_mode(self):
        self.assertEqual(module_access._mode_for('pharmacist'), 'log')
        self.assertEqual(module_access._mode_for('accountant'), 'enforce')

    @override_settings(RBAC_ENFORCEMENT='off')
    def test_off_stays_off(self):
        self.assertEqual(module_access._mode_for('accountant'), 'off')


class EnforcedRolesDoNotSeedTests(TestCase):
    """R17: an enforced role's rows (users.0051 writes accountant deny rows for every module) never
    end another role's fail-open on a module nobody else has rows for; the enforced role itself
    never fails open."""

    def setUp(self):
        from apps.users.models import RoleModuleAccess
        RoleModuleAccess.objects.all().delete()
        RoleModuleAccess.objects.create(role='accountant', module='replacement', action='view',
                                        is_allowed=False)
        module_access.clear_cache()
        self.ph = make_user('r17_ph', role='pharmacist')[1]
        self.acc = make_user('r17_acc', role='accountant')[1]

    def tearDown(self):
        module_access.clear_cache()

    def test_accountant_rows_do_not_seed_a_module(self):
        self.assertNotIn('replacement', module_access.seeded_modules())

    def test_other_roles_keep_the_unseeded_fallback(self):
        from core.permissions import matrix_allows
        from apps.replacement import authz
        self.assertTrue(matrix_allows(self.ph, 'replacement', 'view'))
        self.assertEqual(authz.role_allows(self.ph, 'create'),
                         self.ph.role in authz.FALLBACK_ROLES['create'])

    def test_enforced_role_never_fails_open(self):
        from core.permissions import matrix_allows
        self.assertFalse(matrix_allows(self.acc, 'replacement', 'view'))
        self.assertFalse(matrix_allows(self.acc, 'customers', 'view'))      # no rows at all


RECON = '/api/finance/reconciliation/'
RECON_READ_ROUTES = ('unpaid/', 'unpaid/export/', 'partial/', 'partial/export/',
                     'returns-chains/export/', 'review/export/')
RECON_WRITE_ROUTES = ('candidates/987654321/approve/', 'allocations/manual/',
                      'allocations/987654321/write-softech/', 'allocations/bulk-write-softech/')


class AccountantReconReportsReadOnlyTests(TestCase):
    """Owner decision 2026-11-05: the accountant may open the A/P reconciliation reports and
    their exports (read-only) but holds no matching / approval / SOFTECH-write action."""

    def setUp(self):
        seed_code_matrix()
        self.acc = bearer_client(make_user('acc_recon', role='accountant')[0])

    def tearDown(self):
        module_access.clear_cache()

    def test_reports_and_exports_open(self):
        for route in RECON_READ_ROUTES:
            with self.subTest(route=route):
                self.assertNotEqual(self.acc.get(RECON + route).status_code, 403)

    def test_write_routes_stay_refused(self):
        for route in RECON_WRITE_ROUTES:
            with self.subTest(route=route):
                self.assertEqual(self.acc.post(RECON + route, {}, format='json').status_code, 403)

    def test_other_roles_follow_the_reconciliation_matrix(self):
        # role review 2026-11-20 (fix round 1, I3): the reports and exports follow the matrix, no
        # admin / pharmacist / accountant reader list — view opens a report, an export needs export
        cases = (('purchasing', True, True), ('quality_manager', True, False), ('viewer', False, False))
        for role, reads, exports in cases:
            c = bearer_client(make_user(f'{role}_recon', role=role, access_all=True)[0])
            for route in RECON_READ_ROUTES:
                with self.subTest(role=role, route=route):
                    allowed = exports if route.endswith('export/') else reads
                    self.assertEqual(c.get(RECON + route).status_code != 403, allowed)
