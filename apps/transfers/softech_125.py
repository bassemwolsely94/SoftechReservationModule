"""
apps/transfers/softech_125.py — READ-ONLY anatomy helpers for SOFTECH doc 125 «إذن صرف لفرع»
(S0 task 1 of docs/superpowers/plans/2026-11-29-branch-transfer-125.md).

Everything here only reads: every statement goes through `assert_read_only` (SELECT or SET ROWCOUNT,
one statement). No Django models are imported, so the helpers can run on any open SOFTECH
connection from `config/sybase.py`. The findings feed docs/architecture/42_SOFTECH_DOC125_ANATOMY.md
and, later, the doc-125 writer.

ASE notes: no TOP n (SET ROWCOUNT n … SET ROWCOUNT 0); docnumbers are per (branch, doctype), so every
document query carries branchcode AND doccode.
"""
import re
from datetime import date, datetime
from decimal import Decimal

DOC_ISSUE = '125'      # صرف تبادل بين الفروع (إذن صرف لفرع)
DOC_RECEIPT = '25'     # استلام from another branch — links to the issue through docnumber2

_DML = re.compile(r'\b(insert|update|delete|truncate|drop|alter|create|exec|execute|grant|revoke)\b', re.I)
_IDENT = re.compile(r'^[A-Za-z_][A-Za-z0-9_]{0,63}$')


def assert_read_only(sql: str) -> None:
    """Raise ValueError unless `sql` is one SELECT or one SET ROWCOUNT statement."""
    s = str(sql or '').strip()
    head = s.upper()
    if not (head.startswith('SELECT') or head.startswith('SET ROWCOUNT')):
        raise ValueError(f'read-only probe: refused statement: {s[:60]}')
    if ';' in s or _DML.search(s):
        raise ValueError(f'read-only probe: refused statement: {s[:60]}')


def _ident(name: str) -> str:
    if not _IDENT.match(str(name or '')):
        raise ValueError(f'not a plain table name: {name!r}')
    return name


def _rowcount(cur, n: int) -> None:
    sql = 'SET ROWCOUNT ' + str(max(0, int(n)))
    assert_read_only(sql)
    cur.execute(sql)


def select_rows(conn, sql: str, params: list | None = None) -> list[dict]:
    """Run one read-only statement; rows as dicts with lower-case column names."""
    assert_read_only(sql)
    cur = conn.cursor()
    try:
        cur.execute(sql, list(params or []))
        if not cur.description:
            return []
        cols = [str(d[0]).strip().lower() for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        cur.close()


def select_raw(conn, sql: str, params: list | None = None) -> list[tuple]:
    """Like select_rows, but rows as tuples — for queries whose columns share a name (jConnect ignores
    AS aliases, so c.name and t.name would collapse into one dict key)."""
    assert_read_only(sql)
    cur = conn.cursor()
    try:
        cur.execute(sql, list(params or []))
        return [tuple(r) for r in cur.fetchall()] if cur.description else []
    finally:
        cur.close()


def table_columns(conn, table: str) -> list[tuple]:
    """[(name, type, length)] of a user table, in column order."""
    rows = select_raw(conn,
                      "SELECT c.name, t.name, c.length FROM syscolumns c, sysobjects o, systypes t "
                      "WHERE c.id = o.id AND c.usertype = t.usertype AND o.type = 'U' AND o.name = ? "
                      "ORDER BY c.colid", [_ident(table)])
    return [(str(n).strip(), str(tp).strip(), ln) for n, tp, ln in rows]


def find_tables(conn, like: str) -> list[str]:
    """User tables whose name matches a LIKE pattern (e.g. '%expir%')."""
    rows = select_rows(conn, "SELECT o.name FROM sysobjects o WHERE o.type='U' AND o.name LIKE ? ORDER BY o.name",
                       [like])
    return [str(r['name']).strip() for r in rows]


def table_triggers(conn, table: str) -> list[dict]:
    """[{name, text}] — the delete / insert / update triggers of a table, with their source text."""
    rows = select_rows(conn,
                       "SELECT t.name, c.text FROM sysobjects o, sysobjects t, syscomments c "
                       "WHERE o.name = ? AND o.type = 'U' AND t.type = 'TR' "
                       "AND t.id IN (o.deltrig, o.instrig, o.updtrig) AND c.id = t.id "
                       "ORDER BY t.name, c.colid", [_ident(table)])
    out = {}
    for r in rows:
        name = str(r['name']).strip()
        out[name] = out.get(name, '') + str(r.get('text') or '')
    return [{'name': n, 'text': t} for n, t in out.items()]


def _doc_header_sql():
    return "SELECT * FROM stktransm WHERE branchcode = ? AND doccode = ?"


def recent_docs(conn, branchcode: str, doccode: str = DOC_ISSUE, limit: int = 5) -> list[dict]:
    """The newest native documents of a kind at a branch (full stktransm rows)."""
    cur = conn.cursor()
    try:
        _rowcount(cur, limit)
    finally:
        cur.close()
    try:
        return select_rows(conn, _doc_header_sql() + " ORDER BY docdate DESC, docnumber DESC",
                           [str(branchcode), str(doccode)])
    finally:
        cur = conn.cursor()
        try:
            _rowcount(cur, 0)
        finally:
            cur.close()


def doc_header(conn, branchcode: str, doccode: str, docnumber) -> list[dict]:
    return select_rows(conn, _doc_header_sql() + " AND docnumber = ?",
                       [str(branchcode), str(doccode), Decimal(str(docnumber))])


def doc_lines(conn, branchcode: str, doccode: str, docnumber) -> list[dict]:
    """Full stktrans rows of one document."""
    return select_rows(conn, "SELECT * FROM stktrans WHERE branchcode = ? AND doccode = ? AND docnumber = ?",
                       [str(branchcode), str(doccode), Decimal(str(docnumber))])


def rows_by_doc(conn, table: str, branchcode: str, doccode: str, docnumber) -> list[dict]:
    """Rows of any table keyed by (branchcode, doccode, docnumber); [] when it has no such columns."""
    names = {c[0].lower() for c in table_columns(conn, table)}
    if not {'branchcode', 'doccode', 'docnumber'} <= names:
        return []
    # the table name comes from sysobjects and passes _ident (letters, digits, underscore only);
    # values are bound parameters
    sql = 'SELECT * FROM ' + _ident(table) + ' WHERE branchcode = ? AND doccode = ? AND docnumber = ?'  # nosec B608 — table name from sysobjects, validated by _ident (letters/digits/_ only); values are bound; read-only guard
    return select_rows(conn, sql, [str(branchcode), str(doccode), Decimal(str(docnumber))])


def receipt_for(conn, issuing_branch: str, docnumber) -> list[dict]:
    """The receiving branch's doc-25 headers for one issue: docnumber2 = the issue's docnumber AND
    cust_branch_code = the issuing branch (native receipt 33842 @170 ← issue 26122 @150, 2026-11-28).
    Both are needed: docnumbers are per-branch sequences, so another branch's 125 can share the number."""
    return select_rows(conn, "SELECT * FROM stktransm WHERE doccode = ? AND docnumber2 = ? AND cust_branch_code = ?",
                       [DOC_RECEIPT, Decimal(str(docnumber)), str(issuing_branch)])


def max_docnumber(conn, branchcode: str, doccode: str = DOC_ISSUE):
    rows = select_rows(conn, "SELECT max(docnumber) AS mx FROM stktransm WHERE branchcode = ? AND doccode = ?",
                       [str(branchcode), str(doccode)])
    return rows[0]['mx'] if rows else None


def to_jsonable(obj):
    """Decimal → str, date/datetime → ISO, bytes → hex; recursive."""
    if isinstance(obj, dict):
        return {k: to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_jsonable(v) for v in obj]
    if isinstance(obj, Decimal):
        return str(obj)
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, date):
        return obj.isoformat()
    if isinstance(obj, (bytes, bytearray)):
        return obj.hex()
    if hasattr(obj, 'isoformat'):                  # java timestamps through jpype
        return obj.isoformat()
    return obj
