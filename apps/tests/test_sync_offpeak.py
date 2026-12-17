"""Fix 4 off-peak throttle (2026-12-05): during business hours the slow lane runs at a
longer cadence. OFF by default (SYNC_PEAK_HOURS=''), so these assert both the window math
and the throttle gate. Pure logic — no DB (SimpleTestCase)."""
from datetime import timedelta
from unittest import mock

from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from apps.sync import tasks


class PeakHoursTests(SimpleTestCase):
    def _at(self, hour):
        return timezone.localtime().replace(hour=hour, minute=0, second=0, microsecond=0)

    @override_settings(SYNC_PEAK_HOURS='')
    def test_unset_is_never_peak(self):
        self.assertFalse(tasks._in_peak_hours(self._at(12)))

    @override_settings(SYNC_PEAK_HOURS='9-18')
    def test_business_hours_window(self):
        self.assertFalse(tasks._in_peak_hours(self._at(8)))
        self.assertTrue(tasks._in_peak_hours(self._at(9)))
        self.assertTrue(tasks._in_peak_hours(self._at(17)))
        self.assertFalse(tasks._in_peak_hours(self._at(18)))   # end is exclusive
        self.assertFalse(tasks._in_peak_hours(self._at(23)))

    @override_settings(SYNC_PEAK_HOURS='22-6')
    def test_window_wraps_midnight(self):
        self.assertTrue(tasks._in_peak_hours(self._at(23)))
        self.assertTrue(tasks._in_peak_hours(self._at(3)))
        self.assertFalse(tasks._in_peak_hours(self._at(12)))


class SlowThrottleTests(SimpleTestCase):
    @override_settings(SYNC_PEAK_HOURS='')
    def test_default_off_never_throttles(self):
        with mock.patch.object(tasks, '_last_slow_run_start', return_value=timezone.now()):
            self.assertFalse(tasks._slow_tick_throttled())

    @override_settings(SYNC_SLOW_MINUTES_PEAK=180)
    def test_recent_run_during_peak_is_skipped(self):
        now = timezone.now()
        with mock.patch.object(tasks, '_in_peak_hours', return_value=True), \
                mock.patch.object(tasks, '_last_slow_run_start', return_value=now - timedelta(minutes=30)):
            self.assertTrue(tasks._slow_tick_throttled(now=now))

    @override_settings(SYNC_SLOW_MINUTES_PEAK=180)
    def test_peak_gap_elapsed_runs(self):
        now = timezone.now()
        with mock.patch.object(tasks, '_in_peak_hours', return_value=True), \
                mock.patch.object(tasks, '_last_slow_run_start', return_value=now - timedelta(minutes=200)):
            self.assertFalse(tasks._slow_tick_throttled(now=now))

    def test_off_peak_runs_at_normal_cadence(self):
        now = timezone.now()
        with mock.patch.object(tasks, '_in_peak_hours', return_value=False), \
                mock.patch.object(tasks, '_last_slow_run_start', return_value=now):
            self.assertFalse(tasks._slow_tick_throttled(now=now))

    @override_settings(SYNC_SLOW_MINUTES_PEAK=180)
    def test_no_prior_run_is_not_throttled(self):
        now = timezone.now()
        with mock.patch.object(tasks, '_in_peak_hours', return_value=True), \
                mock.patch.object(tasks, '_last_slow_run_start', return_value=None):
            self.assertFalse(tasks._slow_tick_throttled(now=now))


class FailedRunDoesNotThrottleTests(TestCase):
    """2026-12-16: the 16:16 slow run failed (JZ0C0) and the throttle still counted it, so
    the 18:16 tick waited and customers went 3 h without a refresh. Failed runs are skipped."""

    def _run(self, status, minutes_ago):
        from apps.sync.models import SyncRun
        r = SyncRun.objects.create(lane='slow', status=status)
        SyncRun.objects.filter(pk=r.pk).update(
            started_at=timezone.now() - timedelta(minutes=minutes_ago))

    @override_settings(SYNC_SLOW_MINUTES_PEAK=180)
    def test_recent_failed_run_does_not_throttle(self):
        self._run('success', 240)
        self._run('failed', 120)
        with mock.patch.object(tasks, '_in_peak_hours', return_value=True):
            self.assertFalse(tasks._slow_tick_throttled())

    @override_settings(SYNC_SLOW_MINUTES_PEAK=180)
    def test_recent_successful_run_still_throttles(self):
        self._run('failed', 30)
        self._run('success', 120)
        with mock.patch.object(tasks, '_in_peak_hours', return_value=True):
            self.assertTrue(tasks._slow_tick_throttled())

    @override_settings(SYNC_SLOW_MINUTES_PEAK=180)
    def test_running_run_still_counts(self):
        self._run('running', 20)
        with mock.patch.object(tasks, '_in_peak_hours', return_value=True):
            self.assertTrue(tasks._slow_tick_throttled())

    def test_first_run_after_restart_unchanged(self):
        # the start-up path still sees every run (failed included)
        self._run('failed', 10)
        self.assertIsNotNone(tasks._last_slow_run_start())
