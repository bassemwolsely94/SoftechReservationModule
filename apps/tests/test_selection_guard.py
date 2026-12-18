"""Selection guard (table UX wave 2, 2026-12-18): every row-selection screen uses useRowSelection.

A selection screen is a .jsx file (not a test, not under pages/mobile/) that has a
type="checkbox" and selection state (toggleAll / selectedIds / setSelected ...). It must use the
shared hook useRowSelection unless it is listed in baselines/selection_pending.txt. The list only
shrinks: wave 2 converts the everyday screens; wave 2b screens (money / SOFTECH / GL / ETA writes)
and files whose checkboxes are not row selection stay listed with a `# reason:` comment on the
line above.

NEW  = an unconverted selection screen that is not listed -> convert it or list it.
STALE = a listed file that is now converted (or gone, or no longer a selection screen) -> delete
its line.
"""
import re
from pathlib import Path
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / 'frontend' / 'src'
BASELINE = Path(__file__).resolve().parent / 'baselines' / 'selection_pending.txt'
SELECTION_STATE = re.compile(
    r'\b(toggleAll|allTicked|selectAll|onSelectAll|selectedIds|setSelected|checkedIds'
    r'|setTicked|setPicked|setSel)\b')


def _unconverted():
    out = set()
    for p in SRC.rglob('*.jsx'):
        if '.test.' in p.name or 'mobile' in p.relative_to(SRC).parts:
            continue
        text = p.read_text(encoding='utf-8', errors='replace')
        if ('type="checkbox"' in text and SELECTION_STATE.search(text)
                and 'useRowSelection' not in text):
            out.add(p.relative_to(ROOT).as_posix())
    return out


def _listed():
    lines = BASELINE.read_text(encoding='utf-8').splitlines()
    return {ln.strip() for ln in lines if ln.strip() and not ln.lstrip().startswith('#')}


class SelectionGuardTests(TestCase):
    def test_no_new_unconverted_selection_screen(self):
        new = sorted(_unconverted() - _listed())
        self.assertEqual(new, [], 'NEW selection screen — use useRowSelection '
                                  '(frontend/src/hooks/useRowSelection.js) or list it with a # reason:')

    def test_no_stale_baseline_line(self):
        stale = sorted(_listed() - _unconverted())
        self.assertEqual(stale, [], 'STALE lines in selection_pending.txt — the file is converted or '
                                    'gone; delete its line')
