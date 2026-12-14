"""
management command: seed_permissions
=====================================
Seeds the COMPLETE RoleModuleAccess permission matrix for all 9 roles
across all 25 modules and 8 action types.

Each (role, module, action) triplet gets an explicit True/False — no gaps.
Idempotent: uses update_or_create, so existing admin overrides can be preserved
unless --wipe is passed.

Usage:
    python manage.py seed_permissions
    python manage.py seed_permissions --dry-run          # preview only
    python manage.py seed_permissions --role pharmacist  # one role only
    python manage.py seed_permissions --wipe             # reset then seed
"""

from django.core.management.base import BaseCommand
from apps.users.models import RoleModuleAccess

# ─────────────────────────────────────────────────────────────────────────────
# ALL MODULES & ACTIONS (must match models.py MODULE_CHOICES / ACTION_CHOICES)
# ─────────────────────────────────────────────────────────────────────────────

ALL_MODULES = [
    'pos',
    'reservations', 'demand', 'transfers', 'followups', 'delivery',
    'customers', 'chronic', 'campaigns', 'vouchers',
    'catalog', 'stockcount', 'shortage',
    'offers',        # العروض والتخفيضات — under المخزون, not POS (Z-5); checkout evaluation = pos
    'purchasing', 'invoices', 'incentives', 'cheques', 'finance',
    'insurance', 'commerce', 'replacement',
    'callcenter', 'hr', 'approvals', 'analytics', 'dashboard',
    'audit', 'sync', 'settings', 'users', 'admin',
    'help',          # in-app help: 'edit' = trainer may rewrite a screen's explanation
    'gamification',  # points/levels: 'view' = reports, 'export' = Excel, 'edit' = rules + manual awards
    'stock_audit',   # doc 32: 'view' = all branches, 'approve' = review findings, 'export', 'edit' = thresholds
    'pic_analytics', # doc 33: 'view' = all branches + cost/GP + calls tabs, 'export' = Excel (branch managers = named grants)
    'tasks',         # المهام: own module since 2026-11-03 (owner); every role keeps its access by default
    'ledger',        # الحسابات العامة (finance GL): view/create drafts/approve/export = accountant; edit (COA, rules) + finalize (period close) = admin or named grant
    'tax_invoicing', # الفواتير الضريبية (doc 36): view · create drafts · edit item mapping · approve review + documents = accountant; finalize (send to ETA, issuer settings, exclusion bases) = admin or named grant
    'counselling',   # إرشادات الاستخدام (Project 4): 'edit' = write / AI-draft / link items, 'approve' = make customer-facing
    'marketplace',   # المنصات والتطبيقات (doc 38): 'view' orders, 'create' intake + accept/reject + status, 'approve' listings, 'edit' channels/stores/settlement
    'usage_print',   # طباعة طريقة الاستخدام: 'view' open, 'create' confirm + print, 'edit' presets + slip settings
    'hr_attendance', # الحضور والبصمة: no role but admin; everyone else via named grants (apps/hr/attendance/access.py)
    'data_health',   # صحة البيانات: 'view' = Growth + Problems + forced refresh; rules / held files / restore = admin only
    'crews',         # الأطقم: 'view' = list/members/history/unattributed sales, 'edit' = create/change/end rows/archive; admin only by default
    'rpa',           # روبوت الإدخال (SOFTECH screen RPA): view = see jobs, create = upload / run on my PC, approve = approve jobs + recipes, edit = resolve a needs_person document
    'alerts',        # التنبيهات والإعلانات: 'view' = phone-alert log + policies, 'edit' = change policies/channel, 'create' = publish an announcement (admin + supervisor, owner 2026-11-17)
    # Role review 2026-11-20: ten tool modules split out of their parent so the matrix can decide
    # who sees each screen (parents in ROLE_REVIEW_MODULES below).
    'forecast', 'recommendations', 'catalog_tools', 'stock', 'loyalty',
    'dispatch', 'rider', 'reconciliation', 'access_control', 'code_maps',
    'bi',            # ذكاء الأعمال للملاك: role lock = admin + accountant (every action); the second lock is a named BiAccess grant
]

ALL_ACTIONS = ['view', 'create', 'edit', 'delete', 'approve', 'export', 'assign', 'finalize']

# ─────────────────────────────────────────────────────────────────────────────
# PERMISSION MATRIX
#
# PERMISSIONS[role][module] = set of ALLOWED actions.
# Any (module, action) pair NOT listed for a role → is_allowed=False.
# ─────────────────────────────────────────────────────────────────────────────

RO  = {'view'}                      # Read-only
RE  = {'view', 'export'}            # Read + export
RW  = {'view', 'create', 'edit'}    # Standard read-write (no delete/approve)

# Incentives payroll (owner 2026-11-03): admin, quality_manager and purchasing — view, export,
# create programs / rules / adjustments, run the calculation, approve, finalize settlements.
# The views also require one of those roles with all-branch access (apps/incentives/permissions.py).
INCENTIVES_PAYROLL = {'view', 'create', 'edit', 'approve', 'export', 'finalize', 'delete'}  # delete: owner Q-7e 2026-11-05


PERMISSIONS = {

    # ─────────────────────────────────────────────────────────────────────
    # admin — Full unrestricted access to every module and action.
    # The code bypasses the table for admins; this seed is for UI display.
    # ─────────────────────────────────────────────────────────────────────
    'admin': {m: set(ALL_ACTIONS) for m in ALL_MODULES},

    # ─────────────────────────────────────────────────────────────────────
    # call_center — Works across ALL branches.
    # Primary role: intake calls, create/manage reservations & demand,
    # run OTP redemptions, manage CC cases, send campaigns.
    # ─────────────────────────────────────────────────────────────────────
    'call_center': {
        'marketplace':  {'view', 'create'},
        'dashboard':    RO,
        'pos':          {'view', 'create'},         # indirect-POS: build + push to cashier
        'reservations': {'view', 'create', 'edit', 'export', 'assign'},
        'demand':       {'view', 'create', 'edit', 'export', 'assign'},
        'transfers':    RO,
        'followups':    {'view', 'create', 'edit', 'export', 'assign'},
        'customers':    {'view', 'edit'},           # update notes/contact, no delete
        'chronic':      {'view', 'edit'},    # classify chronic items (owner 2026-10-29, Z-11i)
        'catalog':      RO,
        'vouchers':     {'view', 'approve'},        # initiate + confirm OTP redemption
        'shortage':     {'view', 'create', 'edit'},
        'callcenter':   {'view', 'create', 'edit', 'export', 'assign'},
        'campaigns':    {'view', 'create', 'edit'},
        'analytics':    RO,                         # call-center analytics tab
        'delivery':     {'view', 'create', 'assign'},
        'hr':           {'view', 'create'},         # self-service leave/overtime/advances/expenses
    },

    # ─────────────────────────────────────────────────────────────────────
    # pharmacist — Own branch (can be granted extra branches by admin).
    # Core clinical role: dispenses meds, fulfils reservations,
    # runs stock count, approves transfers, manages shortage.
    # ─────────────────────────────────────────────────────────────────────
    'pharmacist': {
        'marketplace':  {'view', 'create'},
        'dashboard':    RO,
        'pos':          {'view', 'create'},         # indirect-POS operator
        'usage_print':  {'view', 'create'},         # confirm + print usage-instruction slips
        'reservations': {'view', 'create', 'edit', 'approve', 'finalize'},
        # approve = mark stock available;  finalize = mark fulfilled
        'demand':       {'view', 'create', 'edit'},
        'transfers':    {'view', 'create', 'edit', 'approve', 'finalize'},
        # approve = accept incoming transfer; finalize = mark received in ERP
        'followups':    {'view', 'create', 'edit', 'approve'},
        'customers':    {'view', 'edit'},
        'chronic':      {'view', 'edit'},
        'catalog':      {'view', 'edit', 'export'},
        'vouchers':     {'view', 'approve', 'finalize'},
        # approve = trigger OTP flow; finalize = POS mark-used
        'stockcount':   {'view', 'create', 'edit', 'export', 'finalize'},
        'shortage':     {'view', 'create', 'edit', 'approve', 'export'},
        'analytics':    RO,
        'finance':      RO,
        'delivery':     {'view', 'create', 'edit', 'approve', 'finalize'},
        'campaigns':    RO,
        'settings':     RO,
        'cheques':      RO,
        'hr':           {'view', 'create'},                 # self-service
        'approvals':    {'view', 'approve'},                # approves supplier_claim (pharmacist step)
        'replacement':  {'view', 'create'},   # بدل الروشتة: open + calculate + submit cases (doc 25)
    },

    # ─────────────────────────────────────────────────────────────────────
    # salesperson — Own branch only.
    # Creates reservations & demand records, assists with shortages.
    # Cannot approve, export data, or access financial screens.
    # ─────────────────────────────────────────────────────────────────────
    'salesperson': {
        'dashboard':    RO,
        'pos':          {'view', 'create'},         # indirect-POS operator (floor)
        'usage_print':  {'view', 'create'},         # confirm + print usage-instruction slips
        'reservations': {'view', 'create', 'edit'},
        'demand':       {'view', 'create', 'edit'},
        'transfers':    {'view', 'create'},
        'followups':    {'view', 'create', 'edit'},
        'customers':    RO,
        'chronic':      RO,
        'catalog':      RO,
        'vouchers':     {'view', 'approve'},        # run OTP at POS terminal
        'shortage':     {'view', 'create', 'edit'},
        'delivery':     {'view', 'create'},
        'hr':           {'view', 'create'},         # self-service
    },

    # ─────────────────────────────────────────────────────────────────────
    # purchasing — HQ, all branches (read).
    # Full authority over procurement, invoices, incentives, suppliers.
    # Cannot touch reservations or clinical demand operations.
    # ─────────────────────────────────────────────────────────────────────
    'purchasing': {
        'marketplace':  {'view'},
        'dashboard':    RO,
        'catalog':      {'view', 'edit', 'export', 'approve'},
        'transfers':    {'view', 'create', 'edit', 'approve', 'export', 'finalize', 'delete'},   # delete: owner Q-7e 2026-11-05 (transit pick config, Z-7c)
        'shortage':     {'view', 'create', 'edit', 'approve', 'export'},
        'offers':       {'view', 'create', 'edit', 'delete'},   # manage offers (Z-5)
        'stockcount':   RE,
        'purchasing':   {'view', 'create', 'edit', 'approve', 'export', 'finalize', 'delete'},   # delete: owner Q-7e 2026-11-05 (supply availability)
        'invoices':     {'view', 'create', 'edit', 'approve', 'export', 'finalize'},
        'incentives':   INCENTIVES_PAYROLL,  # owner 2026-11-03: admin + QM + purchasing, all-branch
        'cheques':      {'view', 'create', 'edit', 'approve', 'export', 'finalize'},
        'finance':      {'view', 'create', 'edit', 'approve', 'export', 'finalize'},
        'insurance':    {'view', 'create', 'edit', 'delete', 'approve', 'export', 'finalize'},
        'replacement':  RE,                  # بدل الروشتة — virtual-supplier purchases live here (doc 25)
        'commerce':     {'view', 'create', 'edit', 'delete', 'approve', 'export', 'finalize'},
        'campaigns':    {'view', 'create', 'edit', 'approve', 'export'},
        'vouchers':     {'view', 'create', 'edit', 'assign', 'export'},
        'customers':    RE,
        'analytics':    {'view', 'export', 'edit', 'delete'},   # owner Q-7c 2026-11-05: forecasting / targets (Z-7b, Z-9a)
        'chronic':      RO,
        'delivery':     RE,
        # settings removed: owner, role review 2026-11-20 (purchasing no longer sees the settings module)
        'hr':           {'view', 'create'},                              # self-service
        'approvals':    {'view', 'approve'},                             # finance approval steps
    },

    # ─────────────────────────────────────────────────────────────────────
    # delivery — Delivery driver.
    # Can update/confirm their own assigned deliveries.
    # Read-only access to customers (address) and catalog (item names).
    # No access to financial, admin, or operational modules.
    # ─────────────────────────────────────────────────────────────────────
    'delivery': {
        'dashboard':    RO,
        'delivery':     {'view', 'edit'},
        # edit = rider steps on their own orders (pickup, delivered, cash). approve/finalize
        # (cancel, close) are the dispatcher's, not the rider's (N0/H3).
        'customers':    RO,   # address + phone for navigation
        'catalog':      RO,   # item names on delivery slip
        'hr':           {'view', 'create'},   # self-service
    },

    # ─────────────────────────────────────────────────────────────────────
    # viewer — Read-only observer.
    # Can see all operational data, take no action whatsoever.
    # ─────────────────────────────────────────────────────────────────────
    'viewer': {
        'dashboard':    RO,
        'reservations': RO,
        'demand':       RO,
        'transfers':    RO,
        'followups':    RO,
        'customers':    RO,
        'chronic':      RO,
        'catalog':      RO,
        'stockcount':   RO,
        'shortage':     RO,
        'vouchers':     RO,
        'analytics':    RO,
        'purchasing':   RO,
        'delivery':     RO,
        # callcenter and approvals removed (owner 2026-11-06): viewer is refused on customer
        # conversations and on the approval / pricing screens.
        'hr':           RO,
    },

    # ─────────────────────────────────────────────────────────────────────
    # supervisor — Call Center Supervisor.
    # Full authority over all CC operations.
    # Can approve escalations, override agents, export data, audit logs.
    # ─────────────────────────────────────────────────────────────────────
    'supervisor': {
        'marketplace':  {'view', 'create', 'approve', 'edit', 'export'},
        'dashboard':    RO,
        'alerts':       {'view', 'create', 'edit'},   # phone alerts + announcements (owner 2026-11-17)
        'pos':          {'view', 'create', 'edit'},
        'usage_print':  {'view', 'create', 'edit'},   # + presets and slip settings
        'reservations': {'view', 'create', 'edit', 'approve', 'export', 'assign'},
        'demand':       {'view', 'create', 'edit', 'approve', 'export', 'assign'},
        'transfers':    {'view', 'approve', 'export'},
        'followups':    {'view', 'create', 'edit', 'delete', 'approve', 'export', 'assign', 'finalize'},
        'customers':    {'view', 'edit', 'export'},
        'chronic':      {'view', 'edit'},    # classify chronic items (owner 2026-10-29, Z-11i)
        'stockcount':   RW,                  # run counts (owner 2026-10-29, Z-11i)
        'catalog':      RO,
        'vouchers':     {'view', 'create', 'edit', 'approve', 'export', 'assign'},
        'shortage':     {'view', 'create', 'edit', 'approve', 'export'},
        'offers':       {'view', 'create', 'edit', 'delete'},   # manage offers (Z-5)
        'callcenter':   {'view', 'create', 'edit', 'delete', 'approve', 'export', 'assign', 'finalize'},
        'campaigns':    {'view', 'create', 'edit', 'approve', 'export'},
        'analytics':    {'view', 'export', 'edit', 'delete'},   # owner Q-7c 2026-11-05: forecasting / targets (Z-7b, Z-9a)
        'purchasing':   RO,   # opens /supply, already in the menu (owner 2026-11-06)
        'delivery':     {'view', 'create', 'edit', 'approve', 'export', 'assign'},
        'users':        RO,   # can view staff list; cannot create/edit
        'audit':        RE,
        'help':         {'view', 'edit'},   # trainers: edit the in-app help text
        'hr':           {'view', 'create', 'approve', 'export'},   # branch-manager approval step + own requests
        'approvals':    {'view', 'approve'},
        'replacement':  {'view', 'create', 'edit', 'approve', 'finalize', 'export'},   # بدل: approve + post legs (doc 25)
        'gamification': RE,   # executive gamification reports
        'stock_audit':  {'view', 'approve', 'export'},   # review findings, all branches (doc 32)
        'pic_analytics': {'view', 'export'},   # PIC dashboard, all branches, cost/GP (doc 33)
    },

    # ─────────────────────────────────────────────────────────────────────
    # quality_manager — QA & Scoring.
    # Read + export access across all operational and analytics modules.
    # Reviews call quality, scoring, incentive calculations, audit logs.
    # No write access.
    # ─────────────────────────────────────────────────────────────────────
    'quality_manager': {
        'marketplace':  {'view', 'export'},
        'dashboard':    RO,
        'gamification': RE,   # executive gamification reports
        'reservations': RE,
        'demand':       RE,
        'transfers':    RE,
        'followups':    RE,
        'customers':    RE,
        'chronic':      RE,
        'catalog':      RO,
        'stockcount':   RE,
        'shortage':     RE,
        'vouchers':     RE,
        'callcenter':   RE,
        'campaigns':    RO,
        'analytics':    RE,
        'incentives':   INCENTIVES_PAYROLL,  # owner 2026-11-03: programs, calculate, finalize, payroll
        'delivery':     RE,
        'audit':        RE,
        'help':         {'view', 'edit'},   # trainers: edit the in-app help text
        'finance':      RO,
        'hr':           {'view', 'create', 'export'},   # own leave/permit requests (owner 2026-12-14)
        'approvals':    {'view', 'approve'}, # batch_quarantine authorization
        'replacement':  RE,                  # بدل الروشتة — audit/read (doc 25)
        'stock_audit':  {'view', 'approve', 'export', 'edit'},   # review + thresholds (doc 32)
    },

    # ─────────────────────────────────────────────────────────────────────
    # accountant — General Ledger (finance GL). Reads finance + cheques, works the ledger.
    # ledger edit (chart of accounts, rules) and finalize (period close) are NOT granted:
    # admin only until the owner grants them in «الصلاحيات».
    # ─────────────────────────────────────────────────────────────────────
    'accountant': {
        'dashboard':    RO,
        'ledger':       {'view', 'create', 'approve', 'export'},
        'tax_invoicing': {'view', 'create', 'edit', 'approve'},   # doc 36: finalize stays admin
        'finance':      RE,
        'cheques':      RO,
        'hr':           {'view', 'create'},   # own leave and permit requests (owner 2026-11-06)
    },
}

# Tasks (owner decision 2026-11-03): its own module. Every role keeps what it had while the task
# board was open to all staff — the views still limit changes to the creator, the assignees and
# admin / supervisor. Switch a role off here or in «الصلاحيات» to close the task screens for it.
TASKS = {'view', 'create', 'edit', 'delete', 'assign', 'finalize'}
for _role, _modules in PERMISSIONS.items():
    _modules.setdefault('tasks', set(TASKS))

# Counselling sheets (owner 2026-11-03): pharmacists write and approve the customer-facing usage text;
# counter roles read it. supervisor = the call-center supervisor (not a clinician): read only.
COUNSELLING_EDITORS = {'view', 'create', 'edit', 'approve'}
COUNSELLING_READERS = ('pharmacist', 'salesperson', 'call_center', 'supervisor', 'quality_manager')
for _role, _modules in PERMISSIONS.items():
    if _role == 'pharmacist':
        _modules.setdefault('counselling', set(COUNSELLING_EDITORS))
    elif _role in COUNSELLING_READERS:
        _modules.setdefault('counselling', {'view'})

# Data health (design 2026-11-07 §7): admin everything; supervisor and quality manager see Growth and
# Problems (view); nobody else. Rule changes, held files and restore are admin only in the views.
DATA_HEALTH_VIEWERS = ('supervisor', 'quality_manager')
for _role in DATA_HEALTH_VIEWERS:
    PERMISSIONS[_role].setdefault('data_health', {'view'})

# SOFTECH screen RPA (design 2026-11-16): create = upload / run on my PC; approve = approve jobs and
# recipes; edit = resolve a needs_person document. Everyone else none.
RPA_GRANTS = {
    'supervisor':      {'view', 'create', 'approve', 'edit'},
    'purchasing':      {'view', 'create'},
    'quality_manager': {'view', 'create', 'approve'},
}
for _role, _actions in RPA_GRANTS.items():
    PERMISSIONS[_role].setdefault('rpa', set(_actions))

# Role review 2026-11-20 (spec "New modules"): module -> (parent module, roles that get 'view').
# Each listed role gets 'view' plus whatever it already holds on the parent (other actions copy the
# parent); a role outside the set gets nothing. admin is covered by the all-actions line above.
ROLE_REVIEW_MODULES = {
    'forecast':        ('analytics', frozenset({'admin', 'purchasing', 'supervisor', 'quality_manager'})),
    'recommendations': ('analytics', frozenset({'admin', 'call_center', 'pharmacist', 'purchasing',
                                                'supervisor', 'quality_manager'})),
    'catalog_tools':   ('catalog', frozenset({'admin', 'purchasing', 'supervisor', 'call_center'})),
    'stock':           ('catalog', frozenset({'admin', 'pharmacist', 'purchasing', 'quality_manager',
                                              'supervisor', 'call_center', 'salesperson'})),
    'loyalty':         ('customers', frozenset({'admin', 'call_center', 'pharmacist', 'salesperson',
                                                'supervisor', 'quality_manager'})),
    'dispatch':        ('delivery', frozenset({'admin', 'call_center', 'quality_manager', 'supervisor',
                                               'pharmacist', 'salesperson'})),
    'rider':           ('delivery', frozenset({'admin', 'delivery', 'supervisor', 'call_center'})),
    'reconciliation':  ('finance', frozenset({'admin', 'accountant', 'purchasing', 'quality_manager',
                                              'supervisor'})),
    'access_control':  ('settings', frozenset({'admin'})),
    'code_maps':       ('settings', frozenset({'admin', 'purchasing', 'supervisor'})),
}
for _module, (_parent, _roles) in ROLE_REVIEW_MODULES.items():
    for _role in _roles:
        if _role == 'admin':
            continue
        PERMISSIONS[_role][_module] = {'view'} | (PERMISSIONS[_role].get(_parent, set()) - {'view'})

# Owner Business Intelligence (apps/bi): the role lock is admin + accountant with every action; every
# other role stays denied. Access also needs a named BiAccess grant (apps/bi/access.py).
BI_ROLES = ('accountant',)
for _role in BI_ROLES:
    PERMISSIONS[_role].setdefault('bi', set(ALL_ACTIONS))


class Command(BaseCommand):
    help = 'Seed the complete RoleModuleAccess permission matrix for all 9 roles'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run', action='store_true',
            help='Print what would change without touching the DB',
        )
        parser.add_argument(
            '--role', type=str, default=None,
            help='Seed only a specific role (e.g. --role pharmacist)',
        )
        parser.add_argument(
            '--wipe', action='store_true',
            help='Delete ALL existing RoleModuleAccess rows before seeding',
        )

    def handle(self, *args, **options):
        dry_run   = options['dry_run']
        only_role = options.get('role')
        wipe      = options['wipe']

        if only_role and only_role not in PERMISSIONS:
            self.stderr.write(self.style.ERROR(f'Unknown role: "{only_role}"'))
            self.stderr.write('Known roles: ' + ', '.join(PERMISSIONS.keys()))
            return

        if wipe and not dry_run:
            count, _ = RoleModuleAccess.objects.all().delete()
            self.stdout.write(self.style.WARNING(f'  [WIPE] Deleted {count} existing permission rows'))

        created = updated = unchanged = 0

        roles_to_seed = (
            {only_role: PERMISSIONS[only_role]} if only_role else PERMISSIONS
        )

        for role, module_map in roles_to_seed.items():
            self.stdout.write(f'\nROLE: {role}')

            for module in ALL_MODULES:
                allowed_actions = module_map.get(module, set())
                for action in ALL_ACTIONS:
                    is_allowed = action in allowed_actions

                    if dry_run:
                        icon = '[Y]' if is_allowed else '[ ]'
                        self.stdout.write(f'   {icon} {module:14s} {action:10s}')
                        continue

                    obj, was_created = RoleModuleAccess.objects.get_or_create(
                        role=role, module=module, action=action,
                        defaults={'is_allowed': is_allowed},
                    )
                    if was_created:
                        created += 1
                    elif obj.is_allowed != is_allowed:
                        obj.is_allowed = is_allowed
                        obj.save(update_fields=['is_allowed', 'updated_at'])
                        updated += 1
                    else:
                        unchanged += 1

        if dry_run:
            self.stdout.write(self.style.SUCCESS(
                '\nDry-run complete — no changes written to DB.'
            ))
        else:
            total = created + updated + unchanged
            self.stdout.write(self.style.SUCCESS(
                f'\nDone — {total} rows processed: '
                f'{created} created, {updated} updated, {unchanged} unchanged'
            ))
            self.stdout.write(
                '   Re-run with --dry-run to preview the full matrix.'
            )
