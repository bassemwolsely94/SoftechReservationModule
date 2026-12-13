"""S3 task 2: save keys on drafts, modifier keys in key cells, the guarded per-screen live switch."""
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.audit.models import AuditLog
from apps.rpa import workflow
from apps.rpa.keyplan import _tokens, build_keyplan, to_send_keys
from apps.rpa.models import RpaDevice, RpaDocument, RpaJob, RpaLine, RpaRecipe, RpaRun, RpaScreen
from apps.tests.factories import make_branch
from apps.users.models import StaffProfile

REF = [{'kind': 'field', 'value': 'reference'}, {'kind': 'keys', 'value': r'\{ENTER}'}]
CONTENT = dict(
    window_title='إذن صرف',
    line_cells=[{'kind': 'field', 'value': 'itemcode'}, {'kind': 'keys', 'value': r'\{TAB}'},
                {'kind': 'field', 'value': 'qty'}, {'kind': 'keys', 'value': r'\{ENTER}'}],
    cancel_keys=[{'kind': 'keys', 'value': r'\{ESC}'}])


def keys(text):
    return [{'kind': 'keys', 'value': text}]


def _staff(name):
    user = get_user_model().objects.create_user(username=name, password='x')
    return StaffProfile.objects.get_or_create(user=user, defaults={'role': 'admin'})[0]


class _Base(TestCase):
    def setUp(self):
        self.importer, self.approver, self.admin = _staff('lu_imp'), _staff('lu_apr'), _staff('lu_adm')
        self.screen = RpaScreen.objects.get(key='issue_125')
        self.screen.enabled = True
        self.screen.save()

    def _recipe(self, version=1, status='approved', **content):
        data = {**CONTENT, **content}
        if status == 'approved':
            data.setdefault('approved_by', self.approver)
            data.setdefault('approved_at', timezone.now())
        return RpaRecipe.objects.create(screen=self.screen, version=version, status=status,
                                        created_by=self.importer, **data)

    def _dry_run(self, recipe, doc_status='dry_run_ok', outcome='dry_run_ok'):
        job = RpaJob.objects.create(screen=self.screen, branch=make_branch('LUA', 'LUA'),
                                    created_by=self.importer, recipe=recipe, status='approved')
        doc = RpaDocument.objects.create(job=job, seq=1, status=doc_status)
        RpaLine.objects.create(document=doc, row_no=2, itemcode='1', qty=1, status='matched')
        device = RpaDevice.objects.create(staff=self.importer, created_by=self.importer, label='d',
                                          token_hash=f'h{RpaDevice.objects.count()}')
        RpaRun.objects.create(document=doc, device=device, recipe=recipe, mode='dry_run',
                              started_at=timezone.now(), outcome=outcome)
        return doc

    def _ready(self):
        recipe = self._recipe(save_keys=keys(r'\{CTRL+S}'), ref_cells=REF)
        self._dry_run(recipe)
        return recipe


class SaveKeysAndModifiers(_Base):
    def test_save_keys_editable_on_draft_only(self):
        draft = self._recipe(status='draft')
        workflow.edit_recipe(draft, self.admin, {'save_keys': keys(r'\{CTRL+S}')})
        draft.refresh_from_db()
        self.assertEqual(draft.save_keys, keys(r'\{CTRL+S}'))
        approved = self._recipe(version=2)
        with self.assertRaises(ValidationError):
            workflow.edit_recipe(approved, self.admin, {'save_keys': keys(r'\{CTRL+S}')})
        self.assertEqual(approved.__class__.objects.get(pk=approved.pk).save_keys, [])

    def test_modifier_keys_convert(self):
        self.assertEqual(to_send_keys(r'\{CTRL+S}'), '^s')
        self.assertEqual(to_send_keys(r'\{ALT+F4}'), '%{F4}')
        self.assertEqual(to_send_keys(r'\{SHIFT+TAB}'), '+{TAB}')
        self.assertEqual(to_send_keys(r'\{CTRL+SHIFT+X}'), '^+x')
        self.assertEqual(to_send_keys(r'\{ctrl+s}'), '^s')
        self.assertEqual(to_send_keys(r'\{ESC}'), '{ESC}')

    def test_modifier_tokens_are_one_canonical_token(self):
        self.assertEqual(_tokens('^+x'), _tokens('+^x'))
        self.assertEqual(_tokens('^+x'), _tokens('^+X'))
        self.assertNotEqual(_tokens('^s'), _tokens('^+s'))
        self.assertEqual(len(_tokens('^+x')), 1)

    def test_unknown_modifier_refused(self):
        draft = self._recipe(status='draft')
        for bad in (r'\{WIN+R}', r'\{CTRL+}', r'\{CTRL+FOO+S}'):
            draft.save_keys = keys(bad)
            self.assertTrue(workflow.recipe_problems(draft), bad)
            with self.assertRaises(ValidationError, msg=bad):
                workflow.edit_recipe(draft, self.admin, {'save_keys': keys(bad)})
        draft.save_keys = keys(r'\{CTRL+S}')
        self.assertEqual(workflow.recipe_problems(draft), [])

    def test_dry_run_guard_sees_modified_save_key(self):
        recipe = self._recipe(save_keys=keys(r'\{CTRL+S}'), cancel_keys=keys(r'\{CTRL+S}'))
        doc = self._dry_run(recipe, doc_status='approved', outcome='')
        with self.assertRaises(ValueError):
            build_keyplan(doc, mode='dry_run')
        RpaRecipe.objects.filter(pk=recipe.pk).update(cancel_keys=keys(r'\{CTRL+SHIFT+S}'))
        doc = RpaDocument.objects.get(pk=doc.pk)
        self.assertTrue(build_keyplan(doc, mode='dry_run')['steps'])
        # the same keys spelled with reordered/other-case modifiers are still caught
        RpaRecipe.objects.filter(pk=recipe.pk).update(cancel_keys=keys(r'\{ctrl+s}'))
        with self.assertRaises(ValueError):
            build_keyplan(RpaDocument.objects.get(pk=doc.pk), mode='dry_run')


class LiveSwitch(_Base):
    def _refused(self, text_part=None):
        with self.assertRaises(ValidationError) as cm:
            workflow.set_screen_live(self.screen, self.admin, True)
        self.screen.refresh_from_db()
        self.assertFalse(self.screen.live)
        return str(cm.exception.detail)

    def test_live_switch_preconditions(self):
        self.screen.enabled = False
        self.screen.save()
        self.assertIn('غير مفعّلة', self._refused())
        self.screen.enabled = True
        self.screen.save()
        self.assertIn('لا توجد وصفة معتمدة', self._refused())
        self._recipe(status='draft', save_keys=keys(r'\{CTRL+S}'), ref_cells=REF)
        self.assertIn('لا توجد وصفة معتمدة', self._refused())
        no_save = self._recipe(version=2, ref_cells=REF)
        self.assertIn('بلا مفاتيح حفظ', self._refused())
        no_save.status = 'retired'
        no_save.save()
        no_ref = self._recipe(version=3, save_keys=keys(r'\{CTRL+S}'))
        self.assertIn('بلا خلايا مرجع', self._refused())
        no_ref.status = 'retired'
        no_ref.save()
        good = self._recipe(version=4, save_keys=keys(r'\{CTRL+S}'), ref_cells=REF)
        self.assertIn('تجربة', self._refused())
        self._dry_run(good, doc_status='dry_run_ok', outcome='error')       # wrong outcome
        self.assertIn('تجربة', self._refused())
        self._dry_run(good, doc_status='cancelled', outcome='dry_run_ok')   # document no longer ok
        self.assertIn('تجربة', self._refused())
        self._dry_run(good)
        with self.assertRaises(ValidationError):                              # approver cannot switch it on
            workflow.set_screen_live(self.screen, self.approver, True)
        self.assertIn('اعتمدتها', self._refused_as(self.approver))
        with self.assertRaises(PermissionDenied):
            workflow.set_screen_live(self.screen, _staff_nonadmin(), True)
        screen = workflow.set_screen_live(self.screen, self.admin, True)
        self.assertTrue(screen.live)
        log = AuditLog.objects.filter(action='rpa_screen_changed').latest('pk')
        self.assertEqual(log.new_data, {'live': True})
        self.assertEqual(log.user, self.admin)

    def _refused_as(self, profile):
        with self.assertRaises(ValidationError) as cm:
            workflow.set_screen_live(self.screen, profile, True)
        return str(cm.exception.detail)

    def test_dry_run_ok_on_older_version_does_not_count(self):
        old = self._recipe(save_keys=keys(r'\{CTRL+S}'), ref_cells=REF)
        self._dry_run(old)
        old.status = 'retired'
        old.save()
        self._recipe(version=2, save_keys=keys(r'\{CTRL+S}'), ref_cells=REF)
        self.assertIn('تجربة', self._refused())

    def test_turning_off_is_always_allowed(self):
        RpaScreen.objects.filter(pk=self.screen.pk).update(live=True, enabled=False)
        screen = workflow.set_screen_live(self.screen, self.admin, False)
        self.assertFalse(screen.live)

    def test_new_recipe_version_turns_live_off(self):
        self._ready()
        workflow.set_screen_live(self.screen, self.admin, True)
        draft = self._recipe(version=2, status='draft', save_keys=keys(r'\{CTRL+S}'), ref_cells=REF)
        workflow.approve_recipe(draft, self.admin)
        self.screen.refresh_from_db()
        self.assertFalse(self.screen.live)
        log = AuditLog.objects.filter(action='rpa_recipe_approved').latest('pk')
        self.assertTrue(log.old_data['screen_live'])
        self.assertIn('الإدخال الفعلي', log.note)

    def test_disable_turns_live_off(self):
        self._ready()
        workflow.set_screen_live(self.screen, self.admin, True)
        workflow.set_screen_enabled(self.screen, self.admin, False)
        self.screen.refresh_from_db()
        self.assertEqual((self.screen.enabled, self.screen.live), (False, False))

    def test_live_plan_needs_master_switch(self):
        recipe = self._recipe(save_keys=keys(r'\{CTRL+S}'), ref_cells=REF)
        doc = self._dry_run(recipe)
        RpaScreen.objects.filter(pk=self.screen.pk).update(live=True)
        doc = RpaDocument.objects.get(pk=doc.pk)
        with mock.patch('apps.rpa.keyplan.writer_allowed', return_value=False):
            with self.assertRaises(PermissionError):
                build_keyplan(doc, mode='live')
        with mock.patch('apps.rpa.keyplan.writer_allowed', return_value=True):
            plan = build_keyplan(doc, mode='live')
        self.assertEqual(plan['steps'][-1]['send'], '^s')


def _staff_nonadmin():
    user = get_user_model().objects.create_user(username='lu_plain', password='x')
    return StaffProfile.objects.get_or_create(user=user, defaults={'role': 'pharmacist'})[0]
