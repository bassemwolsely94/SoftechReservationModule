"""Shared writer-contract helpers for SOFTECH writers (spec 5.3 steps 1 and 5).

wrap_batch: one T-SQL batch that commits all or nothing.
classify_write_error: 'definite' (the write did not happen) vs 'unknown' (it may
have committed -- NEVER retry blindly, a retry could double-post).
"""
from typing import Literal

from config.sybase import is_timeout_error

TRIGGER_REFUSAL_RANGES = ((21100, 21240), (22100, 22160))
DUPLICATE_KEY_CODES = (2601, 2627)

# A dropped link after the batch was sent may have committed (audit S-4).
CONNECTION_LOSS_MARKERS = (
    'JZ006', 'JZ0C0', 'IOException', 'ConnectionDead',
    'Connection is already closed', 'socket',
)
_MAX_CHAIN = 8


def wrap_batch(statements: list[str]) -> str:
    """One all-or-nothing batch. Statements arrive already parameter-bound."""
    parts = ["declare @err int select @err = 0", "begin tran"]
    for stmt in statements:
        parts.append(stmt)
        parts.append("select @err = @err + abs(@@error)")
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


def _walk(exc):
    """Yield the exception, its getNextException() chain and __cause__/__context__; capped."""
    seen, queue = [], [exc]
    while queue and len(seen) < _MAX_CHAIN:
        cur = queue.pop(0)
        if cur is None or any(cur is s for s in seen):
            continue
        seen.append(cur)
        queue.append(_safe_call(cur, 'getNextException'))
        queue.append(getattr(cur, '__cause__', None))
        queue.append(getattr(cur, '__context__', None))
    return seen


def _codes(exc):
    codes = []
    for e in _walk(exc):
        for val in (_safe_call(e, 'getErrorCode'),
                    getattr(e, 'errno', None), getattr(e, 'error_code', None)):
            if isinstance(val, int) and not isinstance(val, bool):
                codes.append(val)
    return codes


def _messages(exc):
    msgs = []
    for e in _walk(exc):
        for text in (_safe_call(e, 'getMessage'), str(e)):
            if text:
                msgs.append(str(text))
    return msgs


def classify_write_error(exc) -> Literal['definite', 'unknown']:
    """'definite' = the write did not happen; 'unknown' = it may have committed."""
    if any(in_refusal_range(c) or c in DUPLICATE_KEY_CODES for c in _codes(exc)):
        return 'definite'
    try:
        if is_timeout_error(exc):
            return 'unknown'
    except Exception:
        pass
    low = [m.lower() for m in _messages(exc)]
    if any(mk.lower() in m for mk in CONNECTION_LOSS_MARKERS for m in low):
        return 'unknown'
    return 'definite'
