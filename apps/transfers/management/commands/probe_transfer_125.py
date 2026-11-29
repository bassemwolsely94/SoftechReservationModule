"""
python manage.py probe_transfer_125 --branch 150                 # newest 3 native 125s of branch 150
python manage.py probe_transfer_125 --branch 150 --doc 36013     # one document
python manage.py probe_transfer_125 --branch 150 --doc 36013 --receiver-branch 100

READ-ONLY anatomy of SOFTECH doc 125 «إذن صرف لفرع» (S0 task 1,
docs/superpowers/plans/2026-11-29-branch-transfer-125.md). For each document it saves one JSON
snapshot — header (stktransm), lines (stktrans), lot / expiry rows from every %expir% table keyed by
the document, the triggers and columns of every table involved, the matching receipt (doc 25,
docnumber2) and the branch's current max docnumber for 125 — to
media/reports/softech_125/<branch>_<doc>.json. Never writes to SOFTECH (softech_125.assert_read_only).
"""
import json
import sys
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.transfers import softech_125 as S


def _connect(branchcode: str):
    """An open connection to the branch's OWN SOFTECH server (never server 100 for a branch)."""
    from apps.branches.models import Branch
    from config.sybase import get_branch_connection
    b = Branch.objects.get(softech_branch_id=str(branchcode))
    return get_branch_connection(b.effective_db_host, b.effective_db_port, b.db_name or 'SOFTECHDB9')


def snapshot(conn, branchcode: str, docnumber, receiver_conn=None) -> dict:
    """Everything the anatomy needs about one native 125 (read-only)."""
    lot_tables = S.find_tables(conn, '%expir%')
    header = S.doc_header(conn, branchcode, S.DOC_ISSUE, docnumber)
    lines = S.doc_lines(conn, branchcode, S.DOC_ISSUE, docnumber)
    store = str((header[0] if header else {}).get('storecode') or branchcode).strip()
    tables = ['stktransm', 'stktrans', 'stkbalexpiry']
    return {
        'branchcode': str(branchcode), 'docnumber': docnumber,
        'header': header,
        'lines': lines,
        'lot_rows': S.lot_balances(conn, store, [l.get('itemcode') for l in lines]),
        'lot_tables_seen': lot_tables,
        'triggers': {t: S.table_triggers(conn, t) for t in tables},
        'columns': {t: S.table_columns(conn, t) for t in tables},
        'receipt': S.receipt_for(receiver_conn or conn, branchcode, docnumber),
        'max_docnumber': S.max_docnumber(conn, branchcode),
    }


class Command(BaseCommand):
    help = 'READ-ONLY: anatomy of native SOFTECH doc 125 (إذن صرف لفرع) for the doc-125 writer (S0)'

    def add_arguments(self, parser):
        parser.add_argument('--branch', required=True, help='issuing branch code, e.g. 150')
        parser.add_argument('--doc', type=int, default=None, help='one 125 docnumber at that branch')
        parser.add_argument('--receiver-branch', default=None, dest='receiver_branch',
                            help='also read the receiving branch for the doc-25 link')
        parser.add_argument('--limit', type=int, default=3, help='newest N documents when --doc is omitted')
        parser.add_argument('--out', default=None, help='output folder (default media/reports/softech_125)')

    def handle(self, *args, **o):
        branch = str(o['branch'])
        out = Path(o['out'] or Path(settings.MEDIA_ROOT) / 'reports' / 'softech_125')
        try:
            conn = _connect(branch)
        except Exception as exc:
            self.stderr.write(f'فرع {branch} غير متاح: {type(exc).__name__}')
            sys.exit(2)
        receiver = None
        try:
            if o.get('receiver_branch'):
                try:
                    receiver = _connect(str(o['receiver_branch']))
                except Exception as exc:
                    self.stderr.write(f'الفرع المستلم {o["receiver_branch"]} غير متاح: {type(exc).__name__}')
            docs = ([o['doc']] if o.get('doc') else
                    [int(r['docnumber']) for r in S.recent_docs(conn, branch, limit=o['limit'])])
            out.mkdir(parents=True, exist_ok=True)
            for dn in docs:
                snap = snapshot(conn, branch, dn, receiver)
                path = out / f'{branch}_{dn}.json'
                path.write_text(json.dumps(S.to_jsonable(snap), ensure_ascii=False, indent=1), encoding='utf-8')
                self.stdout.write(
                    f'125 #{dn} @ {branch}: {len(snap["header"])} header · {len(snap["lines"])} lines · '
                    f'lots {sum(len(v) for v in snap["lot_rows"].values())} rows · triggers '
                    f'{ {t: [x["name"] for x in v] for t, v in snap["triggers"].items()} } · '
                    f'receipt rows {len(snap["receipt"])} · max 125 docnumber {snap["max_docnumber"]} → {path}')
        finally:
            for c in (conn, receiver):
                if c is not None:
                    try:
                        c.close()
                    except Exception:
                        pass
