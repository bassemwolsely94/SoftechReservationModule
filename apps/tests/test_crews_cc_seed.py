"""Crews piece 2b: call-center crew seed (PBX agent extensions included by default — owner
ruling C), crew rollups in KpiActualRollup, the call-center readers use the crew."""
import pathlib
from io import StringIO
from datetime import date
from decimal import Decimal

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.branches.models import Branch
from apps.crews import cc_seed
from apps.crews.models import Crew, CrewManualMember
from apps.crews.cc_legacy import legacy_cc_branch
from apps.forecasting.models import CallCenterConfig, KpiActualRollup
from apps.hr.models import Employee
from apps.pbx.models import AgentExtension


def cc_with_rollup(year=2024, month=8):
    cc = Branch.objects.create(softech_branch_id='CC', code='CC', name='Call Center',
                               is_operational=False, kind=Branch.KIND_CALL_CENTER)
    KpiActualRollup.objects.create(branch=cc, year=year, month=month, metric='call_count', value=5)
    return cc


class CcSeedTests(TestCase):
    def setUp(self):
        cfg = CallCenterConfig.get_solo()
        cfg.sales_agent_usercodes = ['62', '63', '64']
        cfg.call_agent_extensions = ['10', '12', '15']
        cfg.save()

    def test_seed_creates_crew_and_dated_rows(self):
        cc_with_rollup()
        res = cc_seed.seed()
        crew = Crew.objects.get(name=cc_seed.CC_CREW_NAME)
        self.assertEqual(crew.type, 'call_center')
        rows = crew.manual_members.all()
        self.assertEqual(rows.count(), 6)
        self.assertEqual(res['start'], date(2024, 8, 1))
        for r in rows:
            self.assertEqual((r.mode, r.valid_from, r.valid_to, r.reason),
                             ('include', date(2024, 8, 1), None, cc_seed.SEED_REASON))
        self.assertEqual({r.softech_usercode for r in rows} - {''}, {'62', '63', '64'})
        self.assertEqual({r.pbx_extension for r in rows} - {''}, {'10', '12', '15'})
        self.assertIn('مندوب 62', {r.label for r in rows})
        self.assertIn('داخلي 10', {r.label for r in rows})

    def test_seed_starts_this_month_without_rollups(self):
        self.assertEqual(cc_seed.seed_start(), timezone.localdate().replace(day=1))

    def test_seed_links_employee_by_usercode_and_extension(self):
        cc_with_rollup()
        e1 = Employee.objects.create(hr_number='1', name_ar='أ', softech_usercode='62',
                                     start_date=date(2024, 1, 1))
        e2 = Employee.objects.create(hr_number='2', name_ar='ب', pbx_extensions=['12'],
                                     start_date=date(2024, 1, 1))
        cc_seed.seed()
        crew = Crew.objects.get(name=cc_seed.CC_CREW_NAME)
        self.assertEqual(crew.manual_members.get(softech_usercode='62').employee_id, e1.pk)
        self.assertEqual(crew.manual_members.get(pbx_extension='12').employee_id, e2.pk)
        self.assertIsNone(crew.manual_members.get(softech_usercode='63').employee_id)

    def test_seed_idempotent_and_reseed_replaces(self):
        cc_with_rollup()
        cc_seed.seed()
        res = cc_seed.seed()
        self.assertEqual((len(res['created']), len(res['skipped'])), (0, 6))
        self.assertEqual(CrewManualMember.objects.count(), 6)
        crew = Crew.objects.get(name=cc_seed.CC_CREW_NAME)
        KpiActualRollup.objects.create(crew=crew, year=2024, month=8, metric='call_count',
                                       value=Decimal('1'))
        cc_seed.reseed()
        self.assertEqual(CrewManualMember.objects.count(), 6)
        # the crew's rollups are the board's figures now: a reseed keeps them (build_crew_rollups
        # refreshes them)
        self.assertEqual(KpiActualRollup.objects.filter(crew=crew).count(), 1)
        self.assertEqual(Crew.objects.filter(name=cc_seed.CC_CREW_NAME).count(), 1)

    def test_reseed_keeps_start_from_crew_rollups_after_switch(self):
        cc = cc_with_rollup()
        cc_seed.seed()
        crew = Crew.objects.get(name=cc_seed.CC_CREW_NAME)
        KpiActualRollup.objects.filter(branch=cc).update(branch=None, crew=crew)   # the switch
        res = cc_seed.reseed()
        self.assertEqual(res['start'], date(2024, 8, 1))
        self.assertEqual(set(crew.manual_members.values_list('valid_from', flat=True)),
                         {date(2024, 8, 1)})

    def test_reseed_keeps_start_from_existing_seed_rows(self):
        cc = cc_with_rollup()
        cc_seed.seed()
        KpiActualRollup.objects.filter(branch=cc).delete()      # no rollups anywhere
        res = cc_seed.reseed()
        self.assertEqual(res['start'], date(2024, 8, 1))
        crew = Crew.objects.get(name=cc_seed.CC_CREW_NAME)
        self.assertEqual(set(crew.manual_members.values_list('valid_from', flat=True)),
                         {date(2024, 8, 1)})

    def test_dry_run_writes_nothing(self):
        res = cc_seed.seed(dry_run=True)
        self.assertEqual(len(res['created']), 6)
        self.assertFalse(Crew.objects.exists())

    def _agent_extensions(self):
        for ext, t in [('10', 'agent'), ('11', 'agent'), ('13', 'agent'), ('9', 'agent'),
                       ('20', 'branch')]:
            AgentExtension.objects.create(extension=ext, extension_type=t)
        AgentExtension.objects.create(extension='14', extension_type='agent', is_active=False)

    def test_extra_pbx_agent_extensions_included_by_default(self):
        self._agent_extensions()
        self.assertEqual(cc_seed.extra_pbx_agent_extensions(), ['9', '11', '13'])
        self.assertEqual(len(cc_seed.seed_plan()), 9)
        self.assertEqual(len(cc_seed.seed_plan(include_pbx_agent_extensions=False)), 6)

    def test_seed_adds_agent_extensions_dated_with_the_seed(self):
        cc_with_rollup()
        self._agent_extensions()
        res = cc_seed.seed()
        crew = Crew.objects.get(name=cc_seed.CC_CREW_NAME)
        self.assertEqual(len(res['created']), 9)
        for ext in ('9', '11', '13'):
            row = crew.manual_members.get(pbx_extension=ext)
            self.assertEqual((row.valid_from, row.valid_to), (date(2024, 8, 1), None))

    def test_command_without_pbx_agent_extensions_flag(self):
        cc_with_rollup()
        self._agent_extensions()
        call_command('seed_call_center_crew', '--without-pbx-agent-extensions', stdout=StringIO())
        crew = Crew.objects.get(name=cc_seed.CC_CREW_NAME)
        self.assertEqual(crew.manual_members.count(), 6)
        call_command('seed_call_center_crew', stdout=StringIO())
        self.assertEqual(crew.manual_members.count(), 9)

    def test_seed_audited(self):
        cc_with_rollup()
        cc_seed.seed()
        crew = Crew.objects.get(name=cc_seed.CC_CREW_NAME)
        self.assertTrue(AuditLog.objects.filter(action='crew_cc_seeded',
                                                object_id=str(crew.pk)).exists())
        cc_seed.reseed()
        self.assertTrue(AuditLog.objects.filter(action='crew_cc_reseeded').exists())

    def test_has_history_true_with_rollups(self):
        crew = Crew.objects.create(name='ط', type='custom')
        self.assertFalse(crew.has_history())
        KpiActualRollup.objects.create(crew=crew, year=2026, month=11, metric='x', value=1)
        self.assertTrue(crew.has_history())

    def test_legacy_cc_branch_finds_the_fake_branch(self):
        self.assertIsNone(legacy_cc_branch())
        b = cc_with_rollup()
        self.assertEqual(legacy_cc_branch().pk, b.pk)

    def test_reseed_keeps_owner_rows_and_audits_deleted(self):
        cc_with_rollup()
        cc_seed.seed()
        crew = Crew.objects.get(name=cc_seed.CC_CREW_NAME)
        mine = CrewManualMember.objects.create(
            crew=crew, mode='include', softech_usercode='99', label='x', reason='أضافه المالك',
            valid_from=date(2026, 11, 1))
        KpiActualRollup.objects.create(crew=crew, year=2024, month=8, metric='m', value=1)
        cc_seed.reseed()
        self.assertTrue(CrewManualMember.objects.filter(pk=mine.pk).exists())
        self.assertEqual(crew.manual_members.count(), 7)
        log = AuditLog.objects.filter(action='crew_cc_reseeded').latest('id')
        self.assertEqual(len(log.old_data['deleted_rows']), 6)
        self.assertNotIn('deleted_rollups', log.old_data)
        self.assertTrue(KpiActualRollup.objects.filter(crew=crew, metric='m').exists())
        self.assertEqual(log.old_data['deleted_rows'][0]['reason'], cc_seed.SEED_REASON)

    def test_command_refuses_dry_run_with_reseed(self):
        with self.assertRaises(CommandError):
            call_command('seed_call_center_crew', '--dry-run', '--reseed')

    def test_other_type_crew_with_name_is_refused(self):
        Crew.objects.create(name=cc_seed.CC_CREW_NAME, type='custom')
        with self.assertRaises(cc_seed.CcCrewNameTaken):
            cc_seed.seed()
        self.assertFalse(CrewManualMember.objects.exists())
        with self.assertRaises(CommandError):
            call_command('seed_call_center_crew')

    def test_all_skipped_rerun_writes_no_audit(self):
        cc_with_rollup()
        cc_seed.seed()
        cc_seed.seed()
        self.assertEqual(AuditLog.objects.filter(action='crew_cc_seeded').count(), 1)

    def test_call_center_crew_helper_used_everywhere(self):
        root = pathlib.Path(__file__).resolve().parents[1] / 'forecasting'
        # the board's call-center block lives in kpi_board.py (the one snapshot the view and the
        # export share) since PR 327
        for name in ('kpi_board.py', 'references.py', 'kpi_export.py', 'engine.py', 'rollup_refresh.py'):
            src = (root / name).read_text(encoding='utf-8')
            self.assertNotIn('legacy_cc_branch', src, name)
            self.assertIn('call_center_crew', src, name)
