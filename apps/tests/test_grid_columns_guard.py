"""Grid columns guard (wave 1, 2026-12-17): every data grid lets the user move its columns.

A .jsx file with a <table> must use the column-order hook (useColumnOrder, the /supply helpers
OrderedHeads / orderedCells built on it, or a shared table given gridKey=…: DataTable, tax Grid, pic GroupTable) unless it is listed in baselines/grid_columns_pending.txt.
The list only shrinks: waves 2-4 convert the rest. Fixed tables (forms, editors, detail lists) stay
listed with a `# reason:` comment on the line above.

NEW  = a file with a table that is neither converted nor listed -> convert it or list it.
STALE = a listed file that is now converted (or gone) -> delete its line.
"""
import re
from pathlib import Path
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / 'frontend' / 'src'
BASELINE = Path(__file__).resolve().parent / 'baselines' / 'grid_columns_pending.txt'
CONVERTED = re.compile(r'\b(useColumnOrder|OrderedHeads|orderedCells)\b|\bgridKey=["{]')


def _unconverted():
    out = set()
    for p in SRC.rglob('*.jsx'):
        if '.test.' in p.name:
            continue
        text = p.read_text(encoding='utf-8', errors='replace')
        if '<table' in text and not CONVERTED.search(text):
            out.add(p.relative_to(ROOT).as_posix())
    return out


def _listed():
    lines = BASELINE.read_text(encoding='utf-8').splitlines()
    return {ln.strip() for ln in lines if ln.strip() and not ln.lstrip().startswith('#')}


class GridColumnsGuardTests(TestCase):
    def test_no_new_unconverted_grid(self):
        new = sorted(_unconverted() - _listed())
        self.assertEqual(new, [], 'NEW grid without movable columns — use useColumnOrder '
                                  '(frontend/src/hooks/useColumnOrder.js) or list it with a reason')

    def test_no_stale_baseline_line(self):
        stale = sorted(_listed() - _unconverted())
        self.assertEqual(stale, [], 'STALE lines in grid_columns_pending.txt — the file is converted or '
                                    'gone; delete its line')
