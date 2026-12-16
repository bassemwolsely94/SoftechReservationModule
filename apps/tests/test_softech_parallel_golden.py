import json
import os
import tempfile

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase

from apps.softech_parallel.golden import compare


def _d(**tables):
    out = {}
    for t, parts in tables.items():
        out[t] = {"inserted": [], "deleted": [], "updated": [], **parts}
    return out


class GoldenCompareTests(SimpleTestCase):
    def test_identical_diffs_match(self):
        d = _d(stkbal={"inserted": [{"a": "1"}]})
        self.assertEqual(compare(d, d, allowed_columns=set(), renumber={}), [])

    def test_value_difference_reported(self):
        def upd(q):
            return _d(stkbal={"updated": [{"key": {"itemcode": "9"},
                                           "before": {"itemcode": "9", "nowqty": "5"},
                                           "after": {"itemcode": "9", "nowqty": q}}]})
        m = compare(upd("3"), upd("4"), allowed_columns=set(), renumber={})
        self.assertEqual(len(m), 1)
        self.assertEqual((m[0]["table"], m[0]["kind"], m[0]["column"], m[0]["native"], m[0]["ours"]),
                         ("stkbal", "value", "nowqty", "3", "4"))

    def test_missing_and_extra_rows(self):
        n = _d(acctrans={"inserted": [{"x": "1"}]})
        o = _d(acctrans={})
        self.assertEqual(compare(n, o, allowed_columns=set(), renumber={})[0]["kind"], "missing")
        self.assertEqual(compare(o, n, allowed_columns=set(), renumber={})[0]["kind"], "extra")

    def test_allowed_column_ignored(self):
        n = _d(t={"inserted": [{"a": "1", "trans_time": "x"}]})
        o = _d(t={"inserted": [{"a": "1", "trans_time": "y"}]})
        self.assertEqual(compare(n, o, allowed_columns={("t", "trans_time")}, renumber={}), [])
        self.assertEqual(compare(n, o, allowed_columns={("*", "trans_time")}, renumber={}), [])
        self.assertEqual(len(compare(n, o, allowed_columns=set(), renumber={})), 2)

    def test_user_code_never_allowed(self):
        d = _d()
        for pair in [("stktransm", "usercode"), ("*", "userid"), ("t", "user_code")]:
            with self.assertRaises(ValueError):
                compare(d, d, allowed_columns={pair}, renumber={})

    def test_renumber_makes_docnumbers_comparable(self):
        n = _d(h={"inserted": [{"docnumber": "55", "v": "1"}]},
               l={"inserted": [{"docnumber": "55", "q": "2"}]})
        o = _d(h={"inserted": [{"docnumber": "56", "v": "1"}]},
               l={"inserted": [{"docnumber": "56", "q": "2"}]})
        r = {"h": ["docnumber"], "l": ["docnumber"]}
        self.assertEqual(compare(n, o, allowed_columns=set(), renumber=r), [])

    def test_renumber_still_detects_different_ranks(self):
        n = _d(h={"inserted": [{"docnumber": "55"}, {"docnumber": "56"}]})
        o = _d(h={"inserted": [{"docnumber": "56"}]})
        r = {"h": ["docnumber"]}
        m = compare(n, o, allowed_columns=set(), renumber=r)
        self.assertEqual([x["kind"] for x in m], ["missing"])

    def test_unlisted_count_changes(self):
        n = _d()
        n["_unlisted_count_changes"] = {"zz": ["1", "2"]}
        o = _d()
        m = compare(n, o, allowed_columns=set(), renumber={})
        self.assertEqual([(x["table"], x["kind"], x["column"]) for x in m], [("zz", "missing", None)])
        m = compare(o, n, allowed_columns=set(), renumber={})
        self.assertEqual(m[0]["kind"], "extra")

    def test_unlisted_same_table_different_counts(self):
        n, o = _d(), _d()
        n["_unlisted_count_changes"] = {"zz": ["1", "2"]}
        o["_unlisted_count_changes"] = {"zz": ["1", "5"]}
        m = compare(n, o, allowed_columns=set(), renumber={})
        self.assertEqual([(x["table"], x["kind"]) for x in m], [("zz", "value")])

    def test_user_code_never_renumbered(self):
        d = _d()
        with self.assertRaises(ValueError):
            compare(d, d, allowed_columns=set(), renumber={"stktransm": ["usercode"]})

    def test_deleted_rows_share_rank_map(self):
        n = _d(h={"inserted": [{"docnumber": "10"}], "deleted": [{"docnumber": "30"}]})
        o = _d(h={"inserted": [{"docnumber": "10"}], "deleted": [{"docnumber": "2"}]})
        m = compare(n, o, allowed_columns=set(), renumber={"h": ["docnumber"]})
        self.assertTrue(m)
        o2 = _d(h={"inserted": [{"docnumber": "5"}], "deleted": [{"docnumber": "7"}]})
        self.assertEqual(compare(n, o2, allowed_columns=set(), renumber={"h": ["docnumber"]}), [])


class GoldenCommandTests(SimpleTestCase):
    def _write(self, d, name, diff):
        p = os.path.join(d, name)
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"diff": diff}, f)
        return p

    def test_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            a = self._write(d, "a.json", _d(t={"inserted": [{"x": "1", "trans_time": "a"}]}))
            b = self._write(d, "b.json", _d(t={"inserted": [{"x": "1", "trans_time": "b"}]}))
            c = self._write(d, "c.json", _d(t={"inserted": [{"x": "2"}]}))
            call_command("softech_golden_check", a, b)
            with self.assertRaises(CommandError):
                call_command("softech_golden_check", a, c)
            with self.assertRaises(CommandError):
                call_command("softech_golden_check", a, b, "--allowed", "t.usercode")


class GoldenMixedCaseTests(SimpleTestCase):
    def test_mixed_case_table_names_match_lowercase_allowed_and_renumber(self):
        n = _d(StkTransM={"inserted": [{"docnumber": "10", "trans_time": "a", "x": "1"}]})
        o = _d(stktransm={"inserted": [{"docnumber": "55", "trans_time": "b", "x": "1"}]})
        self.assertEqual(
            compare(n, o, allowed_columns={("stktransm", "trans_time")},
                    renumber={"stktransm": ["docnumber"]}), [])

    def test_cli_with_mixed_case_spec_diff(self):
        with tempfile.TemporaryDirectory() as d:
            def w(name, diff):
                p = os.path.join(d, name)
                with open(p, "w", encoding="utf-8") as f:
                    json.dump({"diff": diff}, f)
                return p
            a = w("a.json", _d(StkTransM={"inserted": [{"docnumber": "1", "note": "a"}]}))
            b = w("b.json", _d(StkTransM={"inserted": [{"docnumber": "1", "note": "b"}]}))
            with self.assertRaises(CommandError):
                call_command("softech_golden_check", a, b)
            call_command("softech_golden_check", a, b, "--allowed", "StkTransM.note")
