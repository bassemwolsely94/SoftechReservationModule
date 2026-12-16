"""
apps/personal/writeback.py — the ONLY SOFTECH writes in apps/personal.

Updates a single remarks field on BOTH the HQ server and the record's branch
server, mirroring the audited dual-write pattern in
apps/discount_approvals/replication.py:

  • write_document_comment → stktransm.comments   (varchar 100), key
    (branchcode, doccode, docnumber); ownership = cust_branch_code.
  • write_cheque_note      → cheques.chequenote    (varchar 250), key
    (branchcode, financialdoccode, cheqsno); ownership = personcode.

For both:
  • ownership is re-verified against SOFTECH before any write (the record's
    counterparty must equal the caller's approved personcode);
  • Arabic is sent as raw cp1256 bytes through a default connection (see
    _to_wire) — the same byte pass-through the read path relies on;
  • each write is read-back-verified — a branch trigger can silently revert a
    direct write, and we report that honestly rather than lying "ok".

They write ONLY those two remarks columns, ONLY for a record the caller already
owns. Everything else in apps/personal stays read-only.

SOFTECH logic audit 2026-12-16:
  PER-1  stktransm's key is (branchcode, doccode, docnumber, docdate). The ownership read now must
         find EXACTLY ONE document for (branchcode, doccode, docnumber) — several (numbers reused
         across years) are refused, never resolved by fetchone() — and the UPDATE / read-back are
         keyed by that document's own docdate too. The cheque read likewise needs exactly one row.
  PER-2  the branch server is Branch.effective_db_host / effective_db_port; a branch whose
         effective host is the HQ server (no own db_host) is skipped — HQ is already written.
"""
from __future__ import annotations

from django.conf import settings
from config.writers import writer_allowed

from config.sybase import get_sybase_connection, get_branch_connection

DB = 'SOFTECHDB9'
MAX_LEN = 100


def _to_wire(text: str) -> str:
    """
    Encode Arabic for a Sybase write the way the native SOFTECH client does:
    raw cp1256 bytes, sent through a DEFAULT (non-cp1256) jConnect connection as
    a latin-1 string so the bytes pass through unconverted. Setting CHARSET=cp1256
    instead makes jConnect try to convert into the HQ server's charset and fail
    ("Error converting characters into server's character set"). This mirrors the
    read path, which reverses the same mojibake (encode latin-1 → decode cp1256).
    """
    return (text or '').encode('cp1256', 'replace').decode('latin-1')


CHEQ_MAX_LEN = 250   # cheques.chequenote is varchar(250)


class CommentWriteError(Exception):
    def __init__(self, detail, status=400):
        self.detail = detail
        self.status = status


def _validate_text(text: str, max_len: int) -> str:
    """Trim, enforce the column length, and reject characters SOFTECH's cp1256
    charset can't hold (Arabic-Indic digits ٠–٩, emoji). Returns the clean text."""
    text = (text or '').strip()
    if len(text) > max_len:
        raise CommentWriteError(f'الحد الأقصى {max_len} حرفاً', 400)
    try:
        text.encode('cp1256')
    except UnicodeEncodeError:
        raise CommentWriteError(
            'النص يحتوي أحرفاً لا يدعمها SOFTECH (مثل الأرقام العربية ٠–٩ أو الرموز). '
            'استخدم الأحرف العربية والأرقام الإنجليزية 0–9.', 400)
    return text


def _docnum_param(docnumber):
    """docnumber arrives as '10791' / '10791.0'; bind it as the numeric it is."""
    s = str(docnumber or '').strip()
    try:
        f = float(s)
        return int(f) if f.is_integer() else f
    except ValueError:
        return s


def _dt_param(v) -> str:
    """A datetime read from SOFTECH as the 'YYYY-MM-DD HH:MM:SS' string jConnect can bind."""
    return v.strftime('%Y-%m-%d %H:%M:%S') if hasattr(v, 'strftime') else str(v)


def _branch_target(branchcode):
    """(host, port, dbname) of the record's own branch server, or None when it has none
    distinct from HQ (PER-2: effective_db_host, and never HQ twice)."""
    from apps.branches.models import Branch
    from django.conf import settings
    b = Branch.objects.filter(softech_branch_id=branchcode).first()
    if b is None or str(branchcode).strip() == '100':
        return None
    host = (b.effective_db_host or '').strip()
    if not host or host == str(getattr(settings, 'SYBASE_HOST', '') or '').strip():
        return None
    return host, b.effective_db_port, b.db_name or DB


def _write_and_verify(conn, table, col, value, where_pairs) -> str:
    """
    UPDATE {table}.{col} (bytes passed through via _to_wire) then read it back and
    compare to the ORIGINAL value (the read is auto-decoded to Arabic by the
    cursor). `where_pairs` = [(colname, param), …]. Only the caller builds these —
    never client-supplied column names. Returns 'ok' | 'reverted' | 'not_found'.
    """
    where_sql = ' AND '.join(f'{k} = ?' for k, _ in where_pairs)
    wp = [p for _, p in where_pairs]
    cur = conn.cursor()
    cur.execute(f"UPDATE {table} SET {col} = ? WHERE {where_sql}", [_to_wire(value)] + wp)
    cur.execute(f"SELECT {col} FROM {table} WHERE {where_sql}", wp)
    row = cur.fetchone()
    cur.close()
    if row is None:
        return 'not_found'
    got = row[0] or ''
    return 'ok' if str(got).strip() == str(value).strip() else 'reverted'


def write_document_comment(*, branchcode, doccode, docnumber, comment=None,
                           transform=None, expected_person_code) -> dict:
    """
    Verify ownership, then write the comment to HQ + the branch server.

    Pass either a literal `comment`, or a `transform(old_comment) -> new_comment`
    callback that is applied to the freshly-read remark (used by the revision
    stamp so the marker is appended atomically without a stale read).

    Returns {'old', 'new', 'hq_result', 'branch_host', 'branch_result'}.
    """
    branchcode = str(branchcode or '').strip()
    doccode = str(doccode or '').strip()
    epc = str(expected_person_code or '').strip()
    if not (branchcode and doccode and str(docnumber or '').strip() and epc):
        raise CommentWriteError('بيانات المستند غير مكتملة', 400)
    docnum = _docnum_param(docnumber)
    old_comment, final = '', ''
    if not writer_allowed('PERSONAL_COMMENT_WRITE_ENABLED'):
        raise CommentWriteError('معطّل حالياً من إعدادات النظام', 503)
    if transform is None:
        _validate_text(comment, MAX_LEN)   # reject bad input before touching SOFTECH

    # 1) HQ read — the ownership + existence gate. No write happens unless the
    #    document's counterparty is exactly the caller's approved personcode.
    hq = get_sybase_connection()
    try:
        cur = hq.cursor()
        cur.execute(
            "SELECT cust_branch_code, comments, docdate FROM stktransm "
            "WHERE branchcode = ? AND doccode = ? AND docnumber = ?",
            [branchcode, doccode, docnum],
        )
        rows = cur.fetchall()
        cur.close()
        if not rows:
            raise CommentWriteError('المستند غير موجود', 404)
        if len(rows) != 1:                                   # PER-1: never pick one of several
            raise CommentWriteError(
                f'يوجد {len(rows)} مستندات بنفس الرقم في SOFTECH (بتواريخ مختلفة) — لم يُكتب شيء.', 409)
        row = rows[0]
        if str(row[0] or '').strip() != epc:
            raise CommentWriteError('هذا المستند ليس ضمن هويتك المعتمدة', 403)
        old_comment = row[1] or ''
        final = _validate_text(transform(old_comment) if transform else comment, MAX_LEN)
        _key = [('branchcode', branchcode), ('doccode', doccode), ('docnumber', docnum),
                ('docdate', _dt_param(row[2]))]

        # 2) HQ write + verify
        hq_result = _write_and_verify(hq, 'stktransm', 'comments', final, _key)
    finally:
        try:
            hq.close()
        except Exception:
            pass

    # 3) Branch write + verify (only if the branch has its own server configured)
    branch_host, branch_result = '', 'skipped: no branch server'
    try:
        target = _branch_target(branchcode)
        if target:
            branch_host = target[0]
            bc = get_branch_connection(*target)
            try:
                branch_result = _write_and_verify(bc, 'stktransm', 'comments', final, _key)
            finally:
                try:
                    bc.close()
                except Exception:
                    pass
    except Exception as e:
        branch_result = f'error: {str(e)[:60]}'

    return {
        'old': old_comment,
        'new': final,
        'hq_result': hq_result,
        'branch_host': branch_host,
        'branch_result': branch_result,
    }


def write_cheque_note(*, branchcode, financialdoccode, cheqsno, note=None,
                      transform=None, expected_person_code) -> dict:
    """
    Write a cheque's remarks (cheques.chequenote, varchar(250)) to HQ + the
    cheque's branch server. Same audited dual-write as write_document_comment;
    key = (branchcode, financialdoccode, cheqsno). Pass a literal `note` or a
    `transform(old_note) -> new_note` (used by the revision stamp).
    """
    branchcode = str(branchcode or '').strip()
    fdc = str(financialdoccode or '').strip()
    epc = str(expected_person_code or '').strip()
    if not (branchcode and str(cheqsno or '').strip() and epc):
        raise CommentWriteError('بيانات الشيك غير مكتملة', 400)
    sno = _docnum_param(cheqsno)
    key = [('branchcode', branchcode), ('financialdoccode', fdc), ('cheqsno', sno)]
    old_note, final = '', ''
    if not writer_allowed('PERSONAL_COMMENT_WRITE_ENABLED'):
        raise CommentWriteError('معطّل حالياً من إعدادات النظام', 503)
    if transform is None:
        _validate_text(note, CHEQ_MAX_LEN)   # reject bad input before touching SOFTECH

    hq = get_sybase_connection()
    try:
        cur = hq.cursor()
        cur.execute(
            "SELECT personcode, chequenote FROM cheques "
            "WHERE branchcode = ? AND financialdoccode = ? AND cheqsno = ?",
            [branchcode, fdc, sno],
        )
        rows = cur.fetchall()
        cur.close()
        if not rows:
            raise CommentWriteError('الشيك غير موجود', 404)
        if len(rows) != 1:                                   # PER-1: exactly one cheque
            raise CommentWriteError(f'يوجد {len(rows)} شيكات بنفس الرقم — لم يُكتب شيء.', 409)
        row = rows[0]
        if str(row[0] or '').strip() != epc:
            raise CommentWriteError('هذا الشيك ليس ضمن هويتك المعتمدة', 403)
        old_note = row[1] or ''
        final = _validate_text(transform(old_note) if transform else note, CHEQ_MAX_LEN)
        hq_result = _write_and_verify(hq, 'cheques', 'chequenote', final, key)
    finally:
        try:
            hq.close()
        except Exception:
            pass

    branch_host, branch_result = '', 'skipped: no branch server'
    try:
        target = _branch_target(branchcode)
        if target:
            branch_host = target[0]
            bc = get_branch_connection(*target)
            try:
                branch_result = _write_and_verify(bc, 'cheques', 'chequenote', final, key)
            finally:
                try:
                    bc.close()
                except Exception:
                    pass
    except Exception as e:
        branch_result = f'error: {str(e)[:60]}'

    return {'old': old_note, 'new': final, 'hq_result': hq_result,
            'branch_host': branch_host, 'branch_result': branch_result}
