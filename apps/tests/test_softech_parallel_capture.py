import tempfile
from datetime import date, datetime
from decimal import Decimal
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings

from apps.softech_parallel.capture import (
    diff_snapshots, normalise_value, translate_where,
)


class CaptureDiffTests(SimpleTestCase):
    def test_insert_update_delete_by_key(self):
        spec = {"tables": [{"name": "stkbal", "key": ["storecode", "itemcode"]}]}
        before = {"tables": {"stkbal": [
            {"storecode": "1", "itemcode": "9", "nowqty": Decimal("5")},
            {"storecode": "1", "itemcode": "8", "nowqty": Decimal("1")}]}, "counts": {}}
        after = {"tables": {"stkbal": [
            {"storecode": "1", "itemcode": "9", "nowqty": Decimal("3.00000")},
            {"storecode": "1", "itemcode": "7", "nowqty": Decimal("2")}]}, "counts": {}}
        d = diff_snapshots(before, after, spec)
        self.assertEqual(d["stkbal"]["updated"][0]["after"]["nowqty"], "3")
        self.assertEqual(d["stkbal"]["updated"][0]["key"], {"storecode": "1", "itemcode": "9"})
        self.assertEqual(len(d["stkbal"]["inserted"]), 1)
        self.assertEqual(len(d["stkbal"]["deleted"]), 1)

    def test_keyless_multiset_counts_duplicates_and_nulls(self):
        spec = {"tables": [{"name": "t", "key": None}]}
        a = {"x": "1", "y": "a"}
        b = {"x": "2", "y": None}
        before = {"tables": {"t": [a]}, "counts": {}}
        after = {"tables": {"t": [a, a, b]}, "counts": {}}
        d = diff_snapshots(before, after, spec)
        self.assertEqual(d["t"]["inserted"], [a, b])
        self.assertEqual(d["t"]["deleted"], [])
        self.assertEqual(d["t"]["updated"], [])

    def test_decimal_scale_is_equal(self):
        self.assertEqual(normalise_value(Decimal("1.10")), normalise_value(Decimal("1.1")))
        self.assertEqual(normalise_value(Decimal("1.10")), "1.1")
        self.assertEqual(normalise_value(Decimal("5.000")), "5")
        self.assertEqual(normalise_value("abc  "), "abc")
        self.assertIsNone(normalise_value(None))
        self.assertEqual(normalise_value(date(2026, 1, 2)), "2026-01-02")
        self.assertEqual(normalise_value(datetime(2026, 1, 2, 3, 4, 5)), "2026-01-02T03:04:05")

    def test_unlisted_count_change_reported(self):
        spec = {"tables": [{"name": "stkbal", "key": None}]}
        before = {"tables": {"stkbal": []}, "counts": {"acctrans": 10, "stkbal": 1}}
        after = {"tables": {"stkbal": []}, "counts": {"acctrans": 12, "stkbal": 1}}
        d = diff_snapshots(before, after, spec)
        self.assertEqual(d["_unlisted_count_changes"], {"acctrans": [10, 12]})

    def test_where_translated_to_placeholders(self):
        sql, args = translate_where("a = :x and b = :y", {"x": "1", "y": "2"})
        self.assertEqual(sql, "a = ? and b = ?")
        self.assertEqual(args, ["1", "2"])
        with self.assertRaises(CommandError):
            translate_where("a = :missing", {})


class CaptureCliTests(SimpleTestCase):
    def test_cli_refuses_off_test_server(self):
        with tempfile.TemporaryDirectory() as d, override_settings(SOFTECH_CAPTURE_DIR=d), \
                mock.patch("apps.softech_parallel.management.commands.softech_capture._open",
                           return_value=mock.MagicMock()) as op, \
                mock.patch("config.sybase.test_server_error", return_value="refused"):
            with self.assertRaises(CommandError) as cm:
                call_command("softech_capture", "begin", "x")
            self.assertIn("refused", str(cm.exception))
            op.return_value.close.assert_called()
            import os
            self.assertEqual(os.listdir(d), [])

    def test_cli_refuses_without_capture_dir(self):
        with override_settings(SOFTECH_CAPTURE_DIR=""):
            with self.assertRaises(CommandError):
                call_command("softech_capture", "begin", "x")
