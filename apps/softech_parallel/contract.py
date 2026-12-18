"""Shared writer-contract helpers for SOFTECH writers (spec 5.3 steps 1 and 5).

wrap_batch: one T-SQL batch that commits all or nothing.
classify_write_error: 'definite' (the write did not happen) vs 'unknown' (it may
have committed -- NEVER retry blindly, a retry could double-post).
"""
import re
from typing import Literal

from config.sybase import is_timeout_error

TRIGGER_REFUSAL_RANGES = ((21100, 21240), (22100, 22160))
DUPLICATE_KEY_CODES = (2601, 2627)

# A dropped link after the batch was sent may have committed (audit S-4).
CONNECTION_LOSS_MARKERS = (
    'JZ006', 'JZ0C0', 'JZ0C1', 'IOException', 'ConnectionDead',
    'Connection is already closed', 'socket', 'connection reset', 'broken pipe',
    'eofexception', 'connection refused', 'forcibly closed',
)
_MAX_CHAIN = 32
_TXN_CONTROL = re.compile(r'\b(begin|commit|rollback|save)\s+tran(saction)?\b', re.I)
_GO_LINE = re.compile(r'^\s*go\s*$', re.I | re.M)


def wrap_batch(statements: list[str]) -> str:
    """One all-or-nothing batch. Statements arrive already parameter-bound."""
    if not statements:
        raise ValueError("wrap_batch needs at least one statement")
    for stmt in statements:
        if _TXN_CONTROL.search(stmt):
            raise ValueError("statements must not control the transaction")
        if _GO_LINE.search(stmt):
            raise ValueError("statements must not contain a go batch separator")
    parts = ["declare @err int select @err = 0", "begin tran"]
    for stmt in statements:
        parts.append(stmt)
        parts.append("select @err = @err + abs(@@error)")
    # A trigger may have rolled the transaction back: never report that as success.
    parts.append("if @@trancount = 0 and @err = 0 select @err = -1")
    parts.append("if @err = 0 and @@trancount > 0 commit tran else rollback tran")
    parts.append("select @err")
    return "\n".join(parts)


def in_refusal_range(code: int) -> bool:
    return any(lo <= code <= hi for lo, hi in TRIGGER_REFUSAL_RANGES)


def _safe_call(obj, name):
    try:
        fn = getattr(obj, name, None)
        return fn() if callable(fn) else None
    except Exception:
        return None


def _walk(exc, with_context):
    """Return (nodes, truncated). Follows getNextException, __cause__, getCause
    (and __context__ when with_context). Cycle-safe, capped at _MAX_CHAIN."""
    seen, queue = [], [exc]
    while queue:
        cur = queue.pop(0)
        if cur is None or any(cur is s for s in seen):
            continue
        if len(seen) >= _MAX_CHAIN:
            return seen, True
        seen.append(cur)
        queue.append(_safe_call(cur, 'getNextException'))
        queue.append(_safe_call(cur, 'getCause'))
        queue.append(getattr(cur, '__cause__', None))
        if with_context:
            queue.append(getattr(cur, '__context__', None))
    return seen, False


def _codes(nodes):
    codes = []
    for e in nodes:
        vals = [_safe_call(e, 'getErrorCode'), getattr(e, 'error_code', None)]
        if not isinstance(e, OSError):  # OS errno values are not SQL codes
            vals.append(getattr(e, 'errno', None))
        codes.extend(v for v in vals if isinstance(v, int) and not isinstance(v, bool))
    return codes


def _java_class_name(e):
    try:
        return str(e.getClass().getName())
    except Exception:
        return ''


def _marker_text(nodes):
    parts = []
    for e in nodes:
        parts.append(type(e).__name__)
        parts.append(_java_class_name(e))
        for text in (_safe_call(e, 'getMessage'), str(e), _safe_call(e, 'getSQLState')):
            if text:
                parts.append(str(text))
    return '\n'.join(parts).lower()


def is_connection_loss(exc) -> bool:
    """True when the exception (or anything in its chain) is a lost/refused/timed-out link, judged by
    the same OSError / timeout / CONNECTION_LOSS_MARKERS rules the write classifier uses. A plain SQL
    error (bad column, syntax) is False."""
    nodes, truncated = _walk(exc, with_context=True)
    if truncated or any(isinstance(e, OSError) for e in nodes):
        return True
    try:
        if is_timeout_error(exc):
            return True
    except Exception:
        pass
    text = _marker_text(nodes)
    return any(mk.lower() in text for mk in CONNECTION_LOSS_MARKERS)


def classify_write_error(exc) -> Literal['definite', 'unknown']:
    """'definite' = THIS attempt did not write; 'unknown' = it may have committed.

    Caution: for the duplicate-key codes 2601/2627, 'definite' means only that this attempt did not
    write. An EARLIER attempt may have committed (that is often why the key already exists), so
    callers must do the stamp lookup (spec 5.3 step 3) before treating it as a failure.
    """
    # Step 1: codes only from the exception, its SQL/Java chain and causes
    # (never __context__, which may hold a stale unrelated refusal).
    code_nodes, code_trunc = _walk(exc, with_context=False)
    if any(in_refusal_range(c) or c in DUPLICATE_KEY_CODES for c in _codes(code_nodes)):
        return 'definite'
    all_nodes, all_trunc = _walk(exc, with_context=True)
    if code_trunc or all_trunc:
        return 'unknown'  # unseen part of the chain might hold the truth
    # Step 2: connection problems.
    if is_connection_loss(exc):
        return 'unknown'
    return 'definite'
