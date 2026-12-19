import tempfile
from datetime import date, datetime
from decimal import Decimal
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings

from apps.softech_parallel.capture import (
    DuplicateKeyError, diff_snapshots, normalise_value, snapshot, translate_where,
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


class KeyedDiffSafetyTests(SimpleTestCase):
    def test_mixed_case_spec_key_and_table_still_diff_by_key(self):
        spec = {"tables": [{"name": "StkBal", "key": ["StoreCode", "ItemCode"]}]}
        before = {"tables": {"stkbal": [{"storecode": "1", "itemcode": "9", "q": "5"},
                                        {"storecode": "1", "itemcode": "8", "q": "1"}]}, "counts": {}}
        after = {"tables": {"stkbal": [{"storecode": "1", "itemcode": "9", "q": "3"},
                                       {"storecode": "1", "itemcode": "8", "q": "1"}]}, "counts": {}}
        d = diff_snapshots(before, after, spec)
        self.assertEqual(list(d), ["stkbal", "_unlisted_count_changes"])
        self.assertEqual(len(d["stkbal"]["updated"]), 1)
        self.assertEqual(d["stkbal"]["updated"][0]["key"], {"storecode": "1", "itemcode": "9"})
        self.assertEqual(d["stkbal"]["inserted"], [])

    def test_listed_table_is_not_reported_as_unlisted_count_change(self):
        spec = {"tables": [{"name": "StkBal", "key": None}]}
        d = diff_snapshots({"tables": {}, "counts": {"stkbal": 1}},
                           {"tables": {}, "counts": {"stkbal": 2}}, spec)
        self.assertEqual(d["_unlisted_count_changes"], {})

    def test_duplicate_key_raises_without_row_values(self):
        spec = {"tables": [{"name": "t", "key": ["k"]}]}
        rows = [{"k": "SECRET1", "v": "a"}, {"k": "SECRET1", "v": "b"}]
        with self.assertRaises(DuplicateKeyError) as cm:
            diff_snapshots({"tables": {"t": rows}, "counts": {}},
                           {"tables": {"t": []}, "counts": {}}, spec)
        msg = str(cm.exception)
        self.assertIn("t", msg)
        self.assertIn("1", msg)
        self.assertNotIn("SECRET1", msg)
        with self.assertRaises(DuplicateKeyError):
            diff_snapshots({"tables": {"t": []}, "counts": {}},
                           {"tables": {"t": rows}, "counts": {}}, spec)

    def test_missing_key_column_raises(self):
        spec = {"tables": [{"name": "t", "key": ["docnumber"]}]}
        rows = [{"other": "1"}]
        with self.assertRaises(DuplicateKeyError) as cm:
            diff_snapshots({"tables": {"t": rows}, "counts": {}},
                           {"tables": {"t": rows}, "counts": {}}, spec)
        self.assertIn("docnumber", str(cm.exception))

    def test_snapshot_lowercases_table_names(self):
        cur = mock.MagicMock()
        cur.description = [("K",)]
        cur.fetchall.return_value = [("1",)]
        conn = mock.MagicMock()
        conn.cursor.return_value = cur
        snap = snapshot(conn, {"tables": [{"name": "StkBal", "key": ["K"]}]}, {})
        self.assertEqual(list(snap["tables"]), ["stkbal"])


class NormaliseFloatTests(SimpleTestCase):
    def test_float_equals_decimal(self):
        self.assertEqual(normalise_value(100.0), "100")
        self.assertEqual(normalise_value(100.0), normalise_value(Decimal("100")))
        self.assertEqual(normalise_value(100.0), normalise_value(Decimal("100.00")))
        self.assertEqual(normalise_value(2.5), normalise_value(Decimal("2.50")))

    def test_no_exponent_form(self):
        self.assertEqual(normalise_value(1e-05), "0.00001")
        self.assertEqual(normalise_value(1e20), "100000000000000000000")
        self.assertEqual(normalise_value(Decimal("1E+3")), "1000")

    def test_negative_and_zero(self):
        self.assertEqual(normalise_value(-2.50), "-2.5")
        self.assertEqual(normalise_value(-0.0), "0")
        self.assertEqual(normalise_value(0.0), "0")

    def test_bool_is_not_a_number(self):
        self.assertEqual(normalise_value(True), "True")
        self.assertEqual(normalise_value(1), "1")

    def test_nan_inf_do_not_crash(self):
        self.assertEqual(normalise_value(float("nan")), "nan")
        self.assertEqual(normalise_value(float("inf")), "inf")


class CaptureCliSuccessTests(SimpleTestCase):
    def _conn(self, rows):
        cur = mock.MagicMock()
        state = {"rows": rows}

        def execute(sql, args=None):
            s = sql.lower()
            if "sysobjects" in s:
                cur.description = [("name",)]
                cur.fetchall.return_value = [("acctrans",)]
            elif s.startswith("select count"):
                cur.fetchone.return_value = (state["count"],)
            else:
                cur.description = [("DocNumber",), ("Val",)]
                cur.fetchall.return_value = state["rows"]
        cur.execute.side_effect = execute
        conn = mock.MagicMock()
        conn.cursor.return_value = cur
        return conn, state

    def test_begin_end_writes_files_and_diff(self):
        import json
        import os
        conn, state = self._conn([("1", Decimal("5"))])
        state["count"] = 10
        spec = {"tables": [{"name": "StkTransM", "key": ["DocNumber"]}], "count_all_tables": True}
        cmd = "apps.softech_parallel.management.commands.softech_capture._open"
        with tempfile.TemporaryDirectory() as d, override_settings(SOFTECH_CAPTURE_DIR=d), \
                mock.patch(cmd, return_value=conn), \
                mock.patch("config.sybase.test_server_error", return_value=None):
            sp = os.path.join(d, "spec.json")
            with open(sp, "w", encoding="utf-8") as f:
                json.dump(spec, f)
            call_command("softech_capture", "begin", "cap1", "--spec", sp)
            self.assertTrue(os.path.exists(os.path.join(d, "cap1.before.json")))
            state["rows"] = [("1", Decimal("6")), ("2", Decimal("1"))]
            state["count"] = 12
            call_command("softech_capture", "end", "cap1")
            with open(os.path.join(d, "cap1.json"), encoding="utf-8") as f:
                out = json.load(f)
        diff = out["diff"]
        self.assertEqual(len(diff["stktransm"]["inserted"]), 1)
        self.assertEqual(diff["stktransm"]["updated"][0]["key"], {"docnumber": "1"})
        self.assertEqual(diff["_unlisted_count_changes"], {"acctrans": [10, 12]})

    def test_end_turns_duplicate_key_into_command_error(self):
        conn, state = self._conn([("1", Decimal("5"))])
        state["count"] = 1
        spec = {"tables": [{"name": "t", "key": ["DocNumber"]}]}
        cmd = "apps.softech_parallel.management.commands.softech_capture._open"
        import json
        import os
        with tempfile.TemporaryDirectory() as d, override_settings(SOFTECH_CAPTURE_DIR=d), \
                mock.patch(cmd, return_value=conn), \
                mock.patch("config.sybase.test_server_error", return_value=None):
            sp = os.path.join(d, "spec.json")
            with open(sp, "w", encoding="utf-8") as f:
                json.dump(spec, f)
            call_command("softech_capture", "begin", "c", "--spec", sp)
            state["rows"] = [("1", Decimal("5")), ("1", Decimal("6"))]
            with self.assertRaises(CommandError):
                call_command("softech_capture", "end", "c")

    def test_repeated_param_becomes_a_list(self):
        import json
        import os
        conn, state = self._conn([("1", Decimal("5"))])
        state["count"] = 1
        with tempfile.TemporaryDirectory() as d, override_settings(SOFTECH_CAPTURE_DIR=d), \
                mock.patch("apps.softech_parallel.management.commands.softech_capture._open", return_value=conn), \
                mock.patch("config.sybase.test_server_error", return_value=None):
            call_command("softech_capture", "begin", "p", "--param", "item=1", "--param", "item=2",
                         "--param", "item=3", "--param", "store=9")
            with open(os.path.join(d, "p.before.json"), encoding="utf-8") as f:
                self.assertEqual(json.load(f)["params"], {"item": ["1", "2", "3"], "store": "9"})
