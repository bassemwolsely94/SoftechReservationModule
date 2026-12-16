"""revert_line_edit / revert_overlay: restore a line-edited SOFTECH receipt to its before-image.

Every SOFTECH connection here is an in-memory STATEFUL fake that records each statement and
executes the writer's SQL shapes against in-memory rows — nothing can reach a real SOFTECH node.
"""
import copy
import re
from datetime import date, datetime
from decimal import Decimal
from unittest import mock

from django.test import override_settings

from apps.insurance import models as m
from apps.insurance import line_edit_service as les
from apps.insurance.reprice_service import RepriceError
from apps.tests import test_insurance_line_edit_apply as base

ON = base.ON
DOCNO, BRANCH = base.DOCNO, base.BRANCH


def _split_top(s):
    """Split on commas outside parentheses."""
    out, depth, cur = [], 0, ''
    for ch in s:
        if ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
        if ch == ',' and depth == 0:
            out.append(cur.strip())
            cur = ''
        else:
            cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


def _eval(expr, params):
    """Evaluate one value expression the writer emits; consumes params as needed."""
    if expr == '?':
        return params.pop(0)
    if expr == 'NULL':
        return None
    if expr.startswith('CONVERT(datetime,?)'):
        s = params.pop(0)
        if len(s) == 8:
            return date(int(s[:4]), int(s[4:6]), int(s[6:8]))
        return datetime.strptime(s[:17], '%Y%m%d %H:%M:%S').replace(microsecond=int(s[18:21]) * 1000)
    if expr.startswith('0x'):
        return bytes.fromhex(expr[2:])
    if re.fullmatch(r'-?\d+(\.\d+)?', expr):
        return Decimal(expr)
    raise AssertionError(f'unexpected SQL value expression: {expr}')


class StatefulCursor(base.FakeCursor):
    def execute(self, sql, params=None):
        s = ' '.join(sql.split())
        if not re.match(r'(UPDATE|DELETE|INSERT)', s, re.I):
            return super().execute(sql, params)
        self.node.statements.append((sql, list(params or [])))
        if self.node.fail_on and re.search(self.node.fail_on, sql):
            raise RuntimeError('fake SOFTECH failure')
        assert re.search(r'stkbal', s, re.I) is None
        p = list(params or [])
        self.description, self._rows = None, []
        self.rowcount = self._write(s, p)

    def _write(self, s, p):
        n = self.node
        rec = 'docnumber=CONVERT(numeric(6),?) AND branchcode=? AND doccode=?'

        def keymatch(rows, code, flag):
            # isnull(dblitemflag,0)=? like the real WHERE: a NULL flag matches 0
            return [r for r in rows if str(r['itemcode']).strip() == code
                    and int(r['dblitemflag'] or 0) == int(flag)]

        if s.startswith('INSERT INTO SOFTECHDB9.dbo.stktrans') and ' SELECT ' in s:
            cols = _split_top(s[s.index('(') + 1:s.index(')')])
            sel = _split_top(s[s.index(' SELECT ') + 8:s.index(' FROM SOFTECHDB9')])
            code, flag = p[-2], p[-1]
            src = keymatch(n.lines, code, flag)
            for r in src:
                new = {c: (int(e) if c == 'dblitemflag' else r[c]) for c, e in zip(cols, sel)}
                n.lines.append(new)
            return len(src)
        if s.startswith('INSERT INTO SOFTECHDB9.dbo.stktrans'):
            cols = _split_top(s[s.index('(') + 1:s.index(')')])
            vals = _split_top(s[s.index('VALUES (') + 8:-1])
            n.lines.append({c: _eval(e, p) for c, e in zip(cols, vals)})
            return 1
        if s.startswith('DELETE FROM SOFTECHDB9.dbo.stktrans'):
            hit = keymatch(n.lines, p[-2], p[-1])
            n.lines = [r for r in n.lines if r not in hit]
            return len(hit)
        pd = re.match(r'UPDATE SOFTECHDB9\.dbo\.personsdata SET persondebit=persondebit([+-])\? '
                      r'WHERE personcode=\?$', s)
        if pd:                                   # INS-2 in-place shift (HQ)
            n.persondebit += Decimal(str(p[0])) * (1 if pd.group(1) == '+' else -1)
            return 1
        m_ = re.match(r'UPDATE SOFTECHDB9\.dbo\.(\w+) SET (.*) WHERE (.*)$', s)
        assert m_, s
        table, sets, where = m_.groups()
        assigns = []
        for a in _split_top(sets):
            col, expr = a.split('=', 1)
            assigns.append((col.strip(), _eval(expr.strip(), p)))
        if table == 'branchesales' and where.startswith('branchcode=? AND paymentsno=?'):
            rows = [r for r in n.branchesales if r['paymentsno'] == p[1]]       # INS-4: by its PK
            for r in rows:
                for c, v in assigns:
                    r[c] = Decimal(str(v)) if isinstance(v, float) else v
            return len(rows)
        assert where.startswith(rec), where
        dated = where.startswith(rec + ' AND docdate=CONVERT(datetime,?)')   # INS-9 full key
        rest = p[4:] if dated else p[3:]
        if table == 'stktrans':
            rows = keymatch(n.lines, rest[0], rest[1])
        elif table == 'stktransm':
            rows = [n.header]
        elif table == 'branchesales':
            rows = n.branchesales
        elif table == 'motalba':
            rows = [r for r in n.motalba if not rest or r['motalbano'] == rest[0]]
        else:
            raise AssertionError(table)
        for r in rows:
            for c, v in assigns:
                r[c] = Decimal(str(v)) if isinstance(v, float) else v
        return len(rows)


class StatefulConn(base.FakeConn):
    def cursor(self):
        return StatefulCursor(self.node)


def _state(node):
    key = lambda r: (str(r['itemcode']), int(r['dblitemflag'] or 0))   # noqa: E731 (local sort key)
    return {'lines': sorted((copy.deepcopy(r) for r in node.lines), key=key),
            'header': dict(node.header), 'branchesales': copy.deepcopy(node.branchesales),
            'motalba': copy.deepcopy(node.motalba), 'persondebit': node.persondebit}


class LineRevertTests(base.LineApplyTests):
    def setUp(self):
        super().setUp()
        for p in self._patches[:2]:
            p.stop()
        self._patches = self._patches[2:] + [
            mock.patch.object(les, '_hq_conn', side_effect=lambda **k: StatefulConn(self.hq)),
            mock.patch.object(les, '_open_branch', side_effect=lambda *a, **k: StatefulConn(self.br)),
        ]
        for p in self._patches[-2:]:
            p.start()

    def _applied(self, ops=None):
        res = self._apply(self._plan(ops or self.REPLACE))
        run = m.SoftechLineEditRun.objects.get(pk=res['run_id'])
        self.assertEqual(run.status, 'applied')
        self.hq.statements.clear()
        self.br.statements.clear()
        return run

    # ── brief tests ──────────────────────────────────────────────────────────

    # ── final review: older overlays retire when a newer run is applied ──────

    REPLACE_B = [{'op': 'replace', 'from': 'X', 'dblitemflag': 1, 'to': 'B', 'qty': '1', 'price': '70'}]

    @override_settings(**ON)
    def test_reapply_hides_older_overlay_immediately(self):
        from apps.insurance.line_overlay import active_rx_value_overlays
        a = self._applied()
        les.revert_line_edit(a, target='softech', user=self.user)
        b = self._applied(self.REPLACE_B)
        a.refresh_from_db()
        self.assertFalse(a.overlay_active)
        self.assertIsNotNone(a.overlay_reverted_at)
        self.assertEqual(a.overlay_reverted_by, getattr(self.user, 'staff_profile', None))
        ov = active_rx_value_overlays(self.claim)
        self.assertEqual(ov[(DOCNO, BRANCH)], {k: Decimal(str(v)) for k, v in
                                              b.overlay_rx_values[f'{DOCNO}|{BRANCH}'].items()})
        self.assertEqual(ov[(DOCNO, BRANCH)]['imported_before'], Decimal('70'))

    @override_settings(**ON)
    def test_no_stale_overlay_after_newer_run_reverted_both(self):
        from apps.insurance.line_overlay import active_rx_value_overlays
        a = self._applied()
        les.revert_line_edit(a, target='softech', user=self.user)
        b = self._applied(self.REPLACE_B)
        les.revert_line_edit(b, target='both', user=self.user)
        self.assertEqual(active_rx_value_overlays(self.claim), {})
        self.assertFalse(m.SoftechLineEditRun.objects.filter(overlay_active=True).exists())
        self.claim.refresh_from_db()
        self.assertEqual(self.claim.final_imported_before, Decimal('50'))

    @override_settings(**ON)
    def test_revert_softech_only_keeps_overlay(self):
        before = (_state(self.hq), _state(self.br))
        run = self._applied()
        les.revert_line_edit(run, target='softech', user=self.user)
        run.refresh_from_db()
        self.assertEqual(run.status, 'reverted')
        self.assertIsNotNone(run.softech_reverted_at)
        self.assertTrue(run.overlay_active)
        self.assertIsNone(run.overlay_reverted_at)
        self.assertEqual((_state(self.hq), _state(self.br)), before)
        self.claim.refresh_from_db()
        self.assertEqual(self.claim.final_imported_before, Decimal('60'))     # overlay still on

    @override_settings(**ON)
    def test_revert_both_deactivates_overlay(self):
        run = self._applied()
        les.revert_line_edit(run, target='both', user=self.user)
        run.refresh_from_db()
        self.assertEqual(run.status, 'reverted')
        self.assertFalse(run.overlay_active)
        self.assertIsNotNone(run.overlay_reverted_at)
        self.claim.refresh_from_db()
        self.assertEqual(self.claim.final_imported_before, Decimal('50'))
        self.assertEqual(self.claim.final_net_after, Decimal('220.00'))

    @override_settings(**ON)
    def test_revert_overlay_standalone(self):
        run = self._applied()
        les.revert_overlay(run, user=self.user)
        run.refresh_from_db()
        self.assertEqual(run.status, 'applied')          # SOFTECH untouched
        self.assertFalse(run.overlay_active)
        self.assertFalse(self.hq.statements or self.br.statements)
        self.claim.refresh_from_db()
        self.assertEqual(self.claim.final_imported_before, Decimal('50'))
        with self.assertRaises(RepriceError):            # already off
            les.revert_overlay(run, user=self.user)

    @override_settings(**ON)
    def test_revert_overlay_after_softech_revert(self):
        run = self._applied()
        les.revert_line_edit(run, target='softech')
        les.revert_overlay(run)
        run.refresh_from_db()
        self.assertEqual(run.status, 'reverted')
        self.assertFalse(run.overlay_active)

    @override_settings(**ON)
    def test_revert_refuses_non_applied(self):
        run = self._applied()
        for st in ('applying', 'failed', 'reverted'):
            m.SoftechLineEditRun.objects.filter(pk=run.pk).update(status=st)
            with self.assertRaises(RepriceError):
                les.revert_line_edit(run, target='both')
        self.assertFalse(self.hq.statements or self.br.statements)

    @override_settings(**ON)
    def test_revert_records_actors(self):
        from apps.users.models import StaffProfile
        sp = StaffProfile.objects.create(user=self.user, role='admin')
        run = self._applied()
        les.revert_line_edit(run, target='both', user=self.user)
        run.refresh_from_db()
        self.assertEqual(run.softech_reverted_by, sp)
        self.assertEqual(run.overlay_reverted_by, sp)

    @override_settings(**ON)
    def test_revert_overlay_records_actor(self):
        from apps.users.models import StaffProfile
        sp = StaffProfile.objects.create(user=self.user, role='admin')
        run = self._applied()
        les.revert_overlay(run, user=self.user)
        run.refresh_from_db()
        self.assertEqual(run.overlay_reverted_by, sp)
        self.assertIsNone(run.softech_reverted_by)

    @override_settings(**ON)
    def test_revert_refuses_legacy_omit(self):
        # audit INS-1: undoing an omit re-INSERTs the line, which SOFTECH posts as a sale
        run = self._applied()
        img = dict(run.before_image)
        img['deleted'] = [['Q', 1]]
        run.before_image = img
        run.save(update_fields=['before_image'])
        with self.assertRaises(RepriceError):
            les.revert_line_edit(run, target='both')
        self.assertFalse([s for s, p in self.hq.writes() + self.br.writes() if s.startswith('INSERT')])
        run.refresh_from_db()
        self.assertEqual(run.status, 'applied')

    # ── extra ────────────────────────────────────────────────────────────────

    @override_settings(**ON)
    def test_revert_roundtrip_restores_exact_receipt(self):
        base.MASTER['Z'] = {'name': 'Z', 'packing': Decimal('1'), 'vat_rate': Decimal('0'),
                            'cost': Decimal('3')}
        self.hq.lines.append(base._row('Z', 1, '20'))
        self.br.lines.append(base._row('Z', 1, '20'))
        for n in (self.hq, self.br):
            n.header['docvalue'] = sum(l['transprice_total'] for l in n.lines)
            n.branchesales[0]['paymentvalue'] = n.header['docvalue']
        before = (_state(self.hq), _state(self.br))
        ops = [{'op': 'replace', 'from': 'X', 'dblitemflag': 1, 'to': 'B', 'qty': '2', 'price': '60'},
               {'op': 'replace', 'from': 'Z', 'dblitemflag': 1, 'to': 'Z', 'qty': '3', 'price': '25'}]
        try:
            run = self._applied(ops)
            self.assertNotEqual(_state(self.hq), before[0])
            les.revert_line_edit(run, target='both')
        finally:
            base.MASTER.pop('Z')
        self.assertEqual(_state(self.hq), before[0])
        self.assertEqual(_state(self.br), before[1])
        self.assertTrue(self.hq.committed and self.br.committed)
        # personnewbal never written (owner 2026-12-02); motalba restored on HQ only, motalbano cast to int
        self.assertFalse([s for s, p in self.hq.writes() if 'personnewbal' in s])
        mot = [s for s, p in self.hq.writes() if 'motalba' in s]
        self.assertTrue(mot and all('motalbano=CONVERT(int,?)' in s for s in mot))
        self.assertFalse([s for s, p in self.br.writes() if 'personnewbal' in s or 'motalba' in s])
        # dates never bound as datetime objects
        for node in (self.hq, self.br):
            for s, p in node.writes():
                self.assertFalse([v for v in p if isinstance(v, (date, datetime))])

    @override_settings(**ON)
    def test_revert_null_flag_line_uses_isnull_key(self):
        # SOFTECH stored NULL on the replaced line; the revert's re-key must match it via isnull(...,0)
        for node in (self.hq, self.br):
            node.lines[1]['dblitemflag'] = None
        before = (_state(self.hq), _state(self.br))
        ops = [{'op': 'replace', 'from': 'X', 'dblitemflag': 0, 'to': 'B', 'qty': '1', 'price': '60'}]
        run = self._applied(ops)
        les.revert_line_edit(run, target='both')
        for node in (self.hq, self.br):
            ups = [(s, p) for s, p in node.writes() if 'UPDATE SOFTECHDB9.dbo.stktrans ' in s]
            self.assertEqual(len(ups), 1)
            self.assertIn('isnull(dblitemflag,0)=?', ups[0][0])
            self.assertEqual(ups[0][1][-2:], ['B', 0])
        self.assertEqual((_state(self.hq), _state(self.br)), before)

    @override_settings(**ON)
    def test_revert_refuses_on_drift(self):
        run = self._applied()
        self.hq.header['docvalue'] += Decimal('1')
        with self.assertRaises(RepriceError):
            les.revert_line_edit(run)
        self.hq.header['docvalue'] -= Decimal('1')
        self.br.lines = [l for l in self.br.lines if l['itemcode'] != 'B']    # updated key gone
        with self.assertRaises(RepriceError):
            les.revert_line_edit(run)
        self.assertFalse(self.hq.writes() or self.br.writes())
        run.refresh_from_db()
        self.assertEqual(run.status, 'applied')

    @override_settings(**ON)
    def test_revert_rolls_back_on_branch_failure(self):
        run = self._applied()
        self.hq.committed = self.br.committed = False
        self.br.fail_on = r'^UPDATE SOFTECHDB9\.dbo\.stktransm'
        with self.assertRaises(RuntimeError):
            les.revert_line_edit(run)
        self.assertTrue(self.hq.rolled_back and self.br.rolled_back)
        self.assertFalse(self.hq.committed or self.br.committed)
        run.refresh_from_db()
        self.assertEqual(run.status, 'applied')
        self.assertTrue(run.overlay_active)
        self.assertIn('fake SOFTECH failure', run.error)

    @override_settings(**ON)
    def test_revert_strict_rowcount(self):
        run = self._applied()
        self.hq.committed = self.br.committed = False
        self.br.lines = [l for l in self.br.lines if l['itemcode'] != 'B'] + \
            [l for l in self.br.lines if l['itemcode'] == 'B'] * 1
        with mock.patch.object(StatefulCursor, '_write', return_value=-1):
            with self.assertRaises(RepriceError):
                les.revert_line_edit(run)
        self.assertFalse(self.hq.committed or self.br.committed)

    @override_settings(**ON)
    def test_revert_rejects_bad_target(self):
        run = self._applied()
        for t in ('overlay', '', None, 'SOFTECH'):
            with self.assertRaises(RepriceError):
                les.revert_line_edit(run, target=t)
        self.assertFalse(self.hq.statements or self.br.statements)

    @override_settings(INSURANCE_SOFTECH_LINE_EDIT_ENABLED=False, WRITER_INSTANCE=True)
    def test_revert_blocked_when_writer_off(self):
        run = m.SoftechLineEditRun.objects.create(claim=self.claim, docnumber=DOCNO, branchcode=BRANCH,
                                                  status='applied', before_image={'nodes': {}})
        with self.assertRaises(RepriceError):
            les.revert_line_edit(run)
        self.assertFalse(self.hq.statements)

    @override_settings(**ON)
    def test_revert_never_touches_stkbal(self):
        ops = [{'op': 'replace', 'from': 'X', 'dblitemflag': 1, 'to': 'B', 'qty': '2', 'price': '30'},
               {'op': 'replace', 'from': 'A', 'to': 'A', 'qty': '3', 'price': '100'}]
        run = self._applied(ops)
        les.revert_line_edit(run)
        for node in (self.hq, self.br):
            self.assertTrue(node.writes())
            self.assertFalse([s for s, p in node.statements if re.search(r'stkbal', s, re.I)])
            for s, p in node.writes():
                self.assertRegex(s, r'dbo\.(stktrans|stktransm|branchesales|motalba)\b')

    @override_settings(**ON)
    def test_revert_post_commit_failure_is_warning(self):
        run = self._applied()
        with mock.patch('apps.insurance.importer.recalculate_claim_final_totals',
                        side_effect=RuntimeError('totals boom')):
            res = les.revert_line_edit(run, target='both')
        self.assertIn('totals boom', res['warning'])
        run.refresh_from_db()
        self.assertEqual(run.status, 'reverted')
        self.assertIn('totals boom', run.error)


# the inherited apply tests run in their own module; don't re-run them here
for _n in [n for n in dir(base.LineApplyTests) if n.startswith('test_')]:
    setattr(LineRevertTests, _n, None)
