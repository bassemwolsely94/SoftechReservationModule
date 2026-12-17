import datetime as _dt
import os
import pathlib
import re
import threading
import time

import jpype
import jpype.imports
from django.conf import settings
import logging

logger = logging.getLogger('elrezeiky.sync')

# P-54: the single-writer gate lives in config/writers.py (no jpype import there); re-exported
# here so `from config.sybase import writer_allowed` works as the spec names it.
from config.writers import writer_allowed, writer_instance  # noqa: E402,F401

JDBC_DRIVER = 'com.sybase.jdbc3.jdbc.SybDriver'

# ── JAR discovery (VPS-safe) ─────────────────────────────────────────────────
# Resolution order:
#   1. SYBASE_JCONN_JAR env var  (explicit override for any deployment)
#   2. <project_root>/libs/jconn3.jar  (bundled — committed to repo)
#   3. Legacy Windows dev-machine path  (backward compat on workstations)
_HERE      = pathlib.Path(__file__).resolve().parent          # config/
_PROJ_ROOT = _HERE.parent                                      # project root
_BUNDLED   = _PROJ_ROOT / 'libs' / 'jconn3.jar'
_LEGACY    = pathlib.Path(r'C:\sybase\jConnect-6_0\classes\jconn3.jar')


def _resolve_jconn_jar() -> str:
    """
    Return the absolute path to jconn3.jar, checking three locations in order.
    Raises FileNotFoundError with a clear message if none exist so the
    developer knows exactly what to fix on a new deployment.
    """
    # 1. Explicit env var (highest priority — set this on VPS if needed)
    env_path = os.environ.get('SYBASE_JCONN_JAR', '').strip()
    if env_path:
        p = pathlib.Path(env_path)
        if p.exists():
            return str(p)
        logger.warning('SYBASE_JCONN_JAR=%s set but file not found — trying fallbacks', env_path)

    # 2. Bundled JAR inside the project repo (works on any OS after git clone)
    if _BUNDLED.exists():
        return str(_BUNDLED)

    # 3. Legacy workstation install path (Windows dev machines with SOFTECH)
    if _LEGACY.exists():
        return str(_LEGACY)

    raise FileNotFoundError(
        'jconn3.jar not found. Checked:\n'
        f'  1. SYBASE_JCONN_JAR env var: {env_path or "(not set)"}\n'
        f'  2. Bundled: {_BUNDLED}\n'
        f'  3. Legacy:  {_LEGACY}\n\n'
        'Fix: copy jconn3.jar to the project\'s libs/ directory, '
        'or set SYBASE_JCONN_JAR=/absolute/path/to/jconn3.jar in your .env'
    )


JCONN_JAR = _resolve_jconn_jar()


# Serialise JVM startup: jpype.startJVM() raises if the JVM is already running,
# so two threads that both pass the isJVMStarted() check and both call startJVM()
# would race — the loser threw "JVM is already started". This surfaced when the
# personal dashboard fires several live-SOFTECH widget queries concurrently on
# first load. The lock + re-check makes first-connection thread-safe.
_JVM_START_LOCK = threading.Lock()


def _ensure_jvm():
    if jpype.isJVMStarted():
        return
    with _JVM_START_LOCK:
        # Re-check inside the lock: another thread may have started it while we
        # were blocked on the lock.
        if jpype.isJVMStarted():
            return
        try:
            jpype.startJVM(
                jpype.getDefaultJVMPath(),
                '-Djava.class.path=' + JCONN_JAR,
                convertStrings=False,
            )
        except Exception:
            # Lost a race we couldn't see (or a benign double-start) — tolerate
            # it as long as the JVM is actually up; otherwise re-raise.
            if not jpype.isJVMStarted():
                raise


# Seconds to wait for the TCP/login handshake before giving up.
# Without this, an unreachable Sybase host (offline branch, VPN down, firewalled
# port) causes driver.connect() to block at the OS level for minutes — which
# hangs APScheduler jobs (max_instances=1 → every later tick is skipped forever).
# Bounding only the LOGIN handshake (not query reads) lets dead hosts fail fast
# and be caught by the caller's try/except, while long-running queries are
# unaffected.
SYBASE_LOGIN_TIMEOUT_SECONDS = int(getattr(settings, 'SYBASE_LOGIN_TIMEOUT', 15))

# Interactive profile (performance boost, design 2026-11-19-softech-interactive-connect): a read made
# while a person waits on a screen asks for it with `interactive=True`. One attempt with a short login
# timeout, and a node that just failed is skipped for SYBASE_DEAD_NODE_SECONDS (shared cache) so the
# caller falls through to its next node at once. Background syncs and writers keep the default profile
# (SYBASE_LOGIN_TIMEOUT × SYBASE_CONNECT_ATTEMPTS with pauses) and never read or write the memory.
SYBASE_INTERACTIVE_LOGIN_TIMEOUT_SECONDS = int(getattr(settings, 'SYBASE_INTERACTIVE_LOGIN_TIMEOUT', 5))
SYBASE_INTERACTIVE_CONNECT_ATTEMPTS = int(getattr(settings, 'SYBASE_INTERACTIVE_CONNECT_ATTEMPTS', 1))
SYBASE_DEAD_NODE_SECONDS = int(getattr(settings, 'SYBASE_DEAD_NODE_SECONDS', 60))


def _apply_login_timeout(props, seconds=None):
    """Set jConnect LOGIN_TIMEOUT (in seconds) on the connection properties."""
    secs = SYBASE_LOGIN_TIMEOUT_SECONDS if seconds is None else int(seconds)
    props.setProperty('LOGIN_TIMEOUT', str(secs))


# Max seconds any single query may run before the driver aborts it.  Without
# this, a slow/blocked query (unindexed scan, branch-local docnumber not on HQ,
# a lock) hangs the HTTP request forever.  JDBC Statement.setQueryTimeout makes
# the driver cancel the statement and raise instead.
SYBASE_QUERY_TIMEOUT_SECONDS = int(getattr(settings, 'SYBASE_QUERY_TIMEOUT', 30))


def _apply_query_timeout(stmt, timeout=None):
    """
    Bound a single statement's run time.

    NOTE: jConnect implements setQueryTimeout by arming a SOCKET read timeout,
    so when it fires it surfaces as `JZ0T3: Read operation timed out` during
    fetch — NOT as a query-cancelled error. The default (30s) is tuned for
    interactive HTTP requests; heavy background jobs (the full sync's stktrans
    scan) must pass a larger `timeout` or they get killed mid-fetchall().

    `timeout` (seconds) overrides the global default for this statement only.
    """
    secs = SYBASE_QUERY_TIMEOUT_SECONDS if timeout is None else int(timeout)
    try:
        stmt.setQueryTimeout(secs)
    except Exception:
        pass  # not all drivers honor it; LOGIN_TIMEOUT still bounds connect


# The query timeout is ONE deadline over the whole read, rows included, so a big master
# read (items: 52k rows ≈ 46 s through JPype) dies at 30 s. Once the first result is back
# the statement is re-armed with this longer budget for streaming its rows; a branch that
# drops mid-fetch still fails within it instead of hanging. Live-verified 2026-11-01.
SYBASE_FETCH_TIMEOUT_SECONDS = int(getattr(settings, 'SYBASE_FETCH_TIMEOUT', 600))


# A raw write batch (begin tran … commit, one statement) that stalls on a dropped HQ / branch link
# would otherwise hold the job forever. Round 2 S-2 (owner OK 2026-11-05): the batch gets this
# budget; when it fires the caller's finally closes the connection, which rolls back an open
# transaction. A timeout AFTER the server committed reads as an error — callers treat it as
# "outcome unknown", never as "not written".
SOFTECH_WRITE_BATCH_TIMEOUT_SECONDS = int(getattr(settings, 'SOFTECH_WRITE_BATCH_TIMEOUT', 120))


def apply_write_batch_timeout(stmt):
    _apply_query_timeout(stmt, SOFTECH_WRITE_BATCH_TIMEOUT_SECONDS)


def is_timeout_error(exc) -> bool:
    msg = str(exc).lower()
    return 'jz0t3' in msg or 'timed out' in msg or 'timeout' in msg


# ── SOFTECH load-protection flags (2026-12-05) ───────────────────────────────
# Both reversible via .env (see settings). Read live each call so a flip takes
# effect on the next connection/query without a code change.
def _cancel_on_timeout_enabled() -> bool:
    return bool(getattr(settings, 'SYBASE_CANCEL_ON_TIMEOUT', True))


def _sync_isolation0_enabled() -> bool:
    return bool(getattr(settings, 'SYBASE_SYNC_ISOLATION_0', True))


def _maybe_set_isolation0(conn, requested):
    """Fix 2: put a SYNC/read connection into isolation level 0 (dirty reads) so its
    scans take no shared locks and never block employees editing the same SOFTECH
    tables. Opt-in (sync callers pass isolation0=True) and flag-gated. A read-only
    statement (passes the SOFTECH gate). Never fatal — on failure the connection
    simply keeps the default isolation."""
    if not requested or not _sync_isolation0_enabled():
        return
    try:
        cur = conn.cursor()
        try:
            cur.execute('SET TRANSACTION ISOLATION LEVEL 0')
        finally:
            cur.close()
    except Exception as exc:
        logger.warning('[sybase] could not set isolation level 0 (%s) — using default isolation', exc)


def _apply_fetch_timeout(stmt, timeout=None):
    secs = SYBASE_QUERY_TIMEOUT_SECONDS if timeout is None else int(timeout)
    _apply_query_timeout(stmt, max(secs, SYBASE_FETCH_TIMEOUT_SECONDS))


# Branch Sybase servers reach HQ over an intermittent VPN/link, so driver.connect()
# fails transiently ~half the time and then succeeds on a retry. Bound, short-backoff
# retries smooth that over without masking a genuinely-down host (each attempt is still
# capped by LOGIN_TIMEOUT). Tunable via settings.
SYBASE_CONNECT_ATTEMPTS    = int(getattr(settings, 'SYBASE_CONNECT_ATTEMPTS', 3))
SYBASE_CONNECT_RETRY_DELAY = float(getattr(settings, 'SYBASE_CONNECT_RETRY_DELAY', 1.5))


# ── Global SOFTECH read-only kill-switch ─────────────────────────────────────
# SOFTECH_READ_ONLY=True (staging / UAT / any non-production copy) makes EVERY
# connection this module opens refuse anything that is not a plain read, no matter
# which writer, view, scheduled job or management command asks — including the
# writers that drop down to the raw java.sql.Connection (`conn._conn`). The per-
# feature *_ENABLED flags stay as they are; this sits underneath all of them.
#
# The check is deliberately strict (allow-list on the first keyword, deny-list on
# write keywords anywhere outside string literals/comments). A false "blocked" on
# a read is an inconvenience in staging; a false "allowed" on a write is not.

class SoftechReadOnlyError(RuntimeError):
    """Raised when a write is attempted while SOFTECH_READ_ONLY is on."""


def _gate():
    """The SOFTECH gate (apps/access/softech_gate.py, N4) - imported lazily, like _load()."""
    from apps.access import softech_gate
    return softech_gate


class SoftechAccessDenied(RuntimeError):
    """N4: the gate refuses this request a SOFTECH connection (role x zone). Raised before
    driver.connect(): nothing is opened, retried or recorded."""

    def __init__(self, message=None, reason=None):
        super().__init__(_gate().DENY_MESSAGE if message is None else message)
        self.reason = reason


class SoftechNodeUnavailable(RuntimeError):
    """An interactive connect skipped a node that failed in the last SYBASE_DEAD_NODE_SECONDS.
    Raised before driver.connect(): callers' existing `except Exception` fallbacks try the next node."""


class SoftechZoneWriteDenied(SoftechReadOnlyError):
    """N4: the gate grants this request READ only, and it tried to write."""

    def __init__(self, message=None):
        super().__init__(_gate().WRITE_DENY_MESSAGE if message is None else message)


# Literals and comments in ONE left-to-right pass: whichever starts first wins, so a '--'
# or '/*' inside a quoted string can't swallow the rest of the statement (and a quote inside
# a comment can't open a fake literal).
_SQL_LITERAL_OR_COMMENT_RE = re.compile(r"'(?:[^']|'')*'|\"(?:[^\"]|\"\")*\"|--[^\n]*|/\*.*?\*/", re.S)
_SQL_READ_STARTS = frozenset({
    'SELECT', 'SET', 'DECLARE', 'USE', 'PRINT',
    'BEGIN', 'COMMIT', 'ROLLBACK', 'SAVE', 'IF', 'WHILE',
})
_SQL_WRITE_WORDS_RE = re.compile(
    r'\b(INSERT|UPDATE|DELETE|MERGE|TRUNCATE|DROP|ALTER|CREATE|GRANT|REVOKE|'
    r'EXEC|EXECUTE|WRITETEXT|UPDATETEXT|READTEXT|BULK|DUMP|LOAD|KILL|SHUTDOWN|'
    r'DBCC|RECONFIGURE|SETUSER|DISK|INTO)\b',
    re.I,
)


def softech_read_only() -> bool:
    return bool(getattr(settings, 'SOFTECH_READ_ONLY', False))


def is_read_only_sql(sql) -> bool:
    """True when `sql` is a plain read that is safe under SOFTECH_READ_ONLY."""
    text = _SQL_LITERAL_OR_COMMENT_RE.sub(
        lambda m: "''" if m.group(0)[0] in '\'"' else ' ', str(sql or ''))
    text = text.strip().lstrip('(').strip()
    if not text:
        return False
    first = re.split(r'[\s(;]+', text, maxsplit=1)[0].upper()
    if first not in _SQL_READ_STARTS:
        return False
    return not _SQL_WRITE_WORDS_RE.search(text)


def write_signature(sql):
    """(first keyword, matched write word) of a statement is_read_only_sql() calls a write - never
    the SQL itself. Lets the log week tell a real write (UPDATE / UPDATE) from a read that only
    contains a write word as an identifier (SELECT / LOAD)."""
    text = _SQL_LITERAL_OR_COMMENT_RE.sub(
        lambda m: "''" if m.group(0)[0] in '\'"' else ' ', str(sql or ''))
    text = text.strip().lstrip('(').strip()
    first = re.split(r'[\s(;]+', text, maxsplit=1)[0].upper()[:20] if text else ''
    m = _SQL_WRITE_WORDS_RE.search(text)
    return first, (m.group(1).upper() if m else '')


def _refuse_if_write(sql):
    if not is_read_only_sql(sql):
        snippet = ' '.join(str(sql or '').split())[:120]
        logger.warning('[sybase] SOFTECH_READ_ONLY blocked statement: %s', snippet)
        raise SoftechReadOnlyError(
            'SOFTECH is in read-only mode (SOFTECH_READ_ONLY=True); '
            f'refused: {snippet}'
        )


_RAW_REFUSED = 'SOFTECH is in read-only mode; the raw connection is not available.'


def _refuse_raw(conn):
    """unwrap() on anything a guarded connection handed out: refused while it enforces."""
    if conn is None:
        raise SoftechReadOnlyError(_RAW_REFUSED)
    raise conn._refusal(_RAW_REFUSED)


def _guard_result(obj, conn):
    """Wrap a ResultSet / DatabaseMetaData that can lead back to the raw connection
    (getStatement() / getConnection()); anything else is returned as it is."""
    if obj is None or conn is None or isinstance(
            obj, (_GuardedResult, _ReadOnlyStatement, bool, int, float, str, bytes)):
        return obj
    if hasattr(obj, 'getStatement') or hasattr(obj, 'getConnection'):
        return _GuardedResult(obj, conn)
    return obj


class _ReadOnlyStatement:
    """java.sql.Statement / PreparedStatement / CallableStatement proxy: checks every SQL string
    it is handed (a prepared statement's SQL was checked at prepare time, so its no-argument
    execute() passes) and never hands out the raw connection - not through getConnection(),
    unwrap(), or a ResultSet's getStatement()."""

    def __init__(self, stmt, conn=None, check=_refuse_if_write):
        self._stmt = stmt
        self._conn = conn            # the guarded connection proxy this statement came from
        self._check = check

    def _call(self, method, args):
        if args and isinstance(args[0], str):
            self._check(args[0])
        return getattr(self._stmt, method)(*args)

    def execute(self, *args):
        return self._call('execute', args)

    def executeQuery(self, *args):
        return _guard_result(self._call('executeQuery', args), self._conn)

    def executeUpdate(self, *args):
        return self._call('executeUpdate', args)

    def executeLargeUpdate(self, *args):
        return self._call('executeLargeUpdate', args)

    def addBatch(self, *args):
        return self._call('addBatch', args)

    def getResultSet(self):
        return _guard_result(self._stmt.getResultSet(), self._conn)

    def getGeneratedKeys(self):
        return _guard_result(self._stmt.getGeneratedKeys(), self._conn)

    def getConnection(self):
        if self._conn is None:
            raise SoftechReadOnlyError(_RAW_REFUSED)
        return self._conn

    def unwrap(self, *args):
        if self._conn is not None and not self._conn._enforce:
            return self._stmt.unwrap(*args)
        _refuse_raw(self._conn)

    def __getattr__(self, name):
        return getattr(self._stmt, name)


# ResultSet getters on the fetch path: their values never lead back to the connection, so they
# skip the return-value check (the fetch loop calls them once per column per row).
_PLAIN_GETTERS = frozenset({
    'getObject', 'getString', 'getNString', 'getInt', 'getLong', 'getShort', 'getByte', 'getDouble', 'getFloat',
    'getBigDecimal', 'getBoolean', 'getBytes', 'getDate', 'getTime', 'getTimestamp',
    'getMetaData', 'getRow', 'getFetchSize', 'getType', 'getConcurrency', 'getWarnings',
})


class _GuardedResult:
    """ResultSet / DatabaseMetaData handed out by a guarded connection (N4 hardening: before
    this, getMetaData().getConnection() and ResultSet.getStatement().getConnection() reached
    the raw connection through __getattr__). getConnection() returns the guarded connection,
    getStatement() a guarded statement, unwrap() is refused while enforcing, and any other
    get*() that returns something able to lead back (a metadata ResultSet) is guarded too.
    Bound methods are cached on first use, so a fetch loop pays the proxy once per method
    name, not once per row."""

    def __init__(self, obj, conn):
        self._obj = obj
        self._conn = conn

    def getConnection(self):
        return self._conn

    def getStatement(self):
        stmt = self._obj.getStatement()
        if stmt is None:
            return None
        return _ReadOnlyStatement(stmt, self._conn, self._conn._check)

    def unwrap(self, *args):
        if not self._conn._enforce:
            return self._obj.unwrap(*args)
        _refuse_raw(self._conn)

    def __getattr__(self, name):
        attr = getattr(self._obj, name)
        if not callable(attr):
            return attr
        if name.startswith('get') and name not in _PLAIN_GETTERS:
            def call(*args, _method=attr):
                return _guard_result(_method(*args), self._conn)
            attr = call
        self.__dict__[name] = attr
        return attr


class _ReadOnlyJavaConnection:
    """java.sql.Connection proxy used when SOFTECH_READ_ONLY is on, and (N4) when the gate
    grants a request READ only.

    `check(sql)` vets every SQL string (default: the global SOFTECH_READ_ONLY refusal).
    `enforce=False` is the gate's observe-only mode: `check` only records would-be writes, so
    the proxy sets no read-only hint and does not block setReadOnly / unwrap. `refusal` builds
    the exception for setReadOnly(False) / unwrap() when enforcing. Nothing it hands out
    (statements, result sets, metadata) leads back to the raw connection."""

    def __init__(self, java_conn, check=_refuse_if_write, enforce=True, refusal=None):
        self._jc = java_conn
        self._check = check
        self._enforce = enforce
        self._refusal = refusal or SoftechReadOnlyError
        if enforce:
            try:
                java_conn.setReadOnly(True)   # driver hint only — the proxy is the real guard
            except Exception:
                pass

    def createStatement(self, *args):
        return _ReadOnlyStatement(self._jc.createStatement(*args), self, self._check)

    def prepareStatement(self, sql, *args):
        self._check(sql)
        return _ReadOnlyStatement(self._jc.prepareStatement(sql, *args), self, self._check)

    def setReadOnly(self, flag):
        if not self._enforce:
            return self._jc.setReadOnly(flag)
        if not flag:
            raise self._refusal('SOFTECH is in read-only mode; it cannot be switched off per connection.')
        self._jc.setReadOnly(True)

    def unwrap(self, *args):
        if not self._enforce:
            return self._jc.unwrap(*args)
        _refuse_raw(self)

    def prepareCall(self, sql, *args):
        self._check(f'EXEC {sql}')   # callable statements are procedures — never reads
        return _ReadOnlyStatement(self._jc.prepareCall(sql, *args), self, self._check)

    def getMetaData(self):
        return _GuardedResult(self._jc.getMetaData(), self)

    def __getattr__(self, name):
        return getattr(self._jc, name)


def _zone_write_check(decision, label, observe_only):
    """The SQL check for a gate READ grant: enforce refuses a write (SoftechZoneWriteDenied);
    observe-only (gate mode log) records it once and lets it through."""
    def check(sql):
        if is_read_only_sql(sql):
            return
        first, word = write_signature(sql)
        try:
            # note() is the one log line + audit row for this refusal: no second line here
            _gate().note(decision, label, enforced=not observe_only,
                         mode='log' if observe_only else 'enforce',
                         extra={'sql_first': first, 'write_word': word})
        except Exception:
            logger.error('[sybase] SOFTECH gate: a refused write was not recorded%s',
                         f' [{label}]' if label else '', exc_info=True)
        if observe_only:
            return
        raise SoftechZoneWriteDenied()
    return check


def _zone_refusal(_text):
    return SoftechZoneWriteDenied()


def _guard(java_conn, zone_grant: str = 'full', observe_only: bool = False,
           decision=None, label=''):
    """Wrap a fresh java connection. Order: the global SOFTECH_READ_ONLY proxy (stricter; its
    message wins; wrapped once); then a gate READ grant (enforcing, or observe-only); FULL
    returns the raw connection unchanged."""
    if softech_read_only():
        return _ReadOnlyJavaConnection(java_conn)
    if zone_grant == 'read':
        if decision is None:
            decision = _gate().GateDecision('read', 'zone_no_write', '?', None)
        return _ReadOnlyJavaConnection(
            java_conn, check=_zone_write_check(decision, label, observe_only),
            enforce=not observe_only, refusal=_zone_refusal)
    return java_conn


def _branch_host(db_host, db_port):
    """
    SOFTECH_BRANCH_HOST_OVERRIDE (staging) sends every branch-server connection to
    one host — e.g. a cloned/test ASE — instead of the production branch address
    stored in Branch.db_host. Format: 'host' or 'host:port'.
    """
    override = (getattr(settings, 'SOFTECH_BRANCH_HOST_OVERRIDE', '') or '').strip()
    if not override:
        return db_host, db_port
    host, _, port = override.partition(':')
    return host, (int(port) if port else db_port)


def _load():
    """Telemetry hooks (apps/sync/softech_load.py) — imported lazily, never fatal."""
    from apps.sync import softech_load
    return softech_load


def sql_reason_chain(exc, limit=4):
    """The server's own reason behind a jConnect error. JZ00L ("Login failed. Examine the
    SQLWarnings chained to this exception") carries it only in getNextException() — e.g.
    "not enough user connections" vs a bad password. '' when there is no chain. Never raises."""
    parts = []
    try:
        cur = exc.getNextException()
    except Exception:
        return ''
    while cur is not None and len(parts) < limit:
        try:
            msg = str(cur.getMessage() or '').strip()
        except Exception:
            msg = str(cur).strip()
        if msg and msg not in parts:
            parts.append(msg)
        try:
            cur = cur.getNextException()
        except Exception:
            break
    return ' | '.join(parts)


def _connect_error_text(exc):
    """≤200 chars (the watchdog's last_error cap), the server reason kept whole when present."""
    reason = sql_reason_chain(exc)
    if not reason:
        return str(exc)[:200]
    return f'{str(exc)[:60]} — server: {reason[:125]}'


_DEAD_NODE_PREFIX = 'softech:dead_node:'


def _dead_node_until(node_key):
    """When the interactive skip for this node ends (epoch seconds), or 0. A cache error = not dead."""
    from django.core.cache import cache
    try:
        return float(cache.get(_DEAD_NODE_PREFIX + node_key) or 0)
    except Exception:
        return 0


def _set_dead_node(node_key, dead):
    from django.core.cache import cache
    try:
        if dead:
            cache.set(_DEAD_NODE_PREFIX + node_key, time.time() + SYBASE_DEAD_NODE_SECONDS,
                      SYBASE_DEAD_NODE_SECONDS + 5)
        else:
            cache.delete(_DEAD_NODE_PREFIX + node_key)
    except Exception:
        pass   # the memory is an optimisation; a cache outage only means no skipping


def _connect_with_retry(driver, jdbc_url, props, label='', interactive=False, node_key=None):
    """driver.connect() with bounded retries for the flaky branch link.

    N4: the SOFTECH gate is consulted ONCE, before the loop. A refusal raises
    SoftechAccessDenied at once (no connect, no retry, no telemetry); READ wraps the
    connection read-only (observe-only unless the gate mode is enforce); FULL is unchanged.

    interactive=True (a person is waiting): SYBASE_INTERACTIVE_CONNECT_ATTEMPTS attempts, no pause, and
    a node (node_key, default label) that failed in the last SYBASE_DEAD_NODE_SECONDS is skipped with
    SoftechNodeUnavailable before driver.connect(). Only interactive connects read or write that memory."""
    gate = _gate()
    decision = gate.check(label)
    if decision.grant == gate.NONE:
        raise SoftechAccessDenied(reason=decision.reason)
    observe_only = decision.grant == gate.READ and gate.mode_of(decision) != 'enforce'
    node_key = node_key or label
    if interactive and _dead_node_until(node_key) > time.time():
        raise SoftechNodeUnavailable(f'{label or node_key}: unreachable a moment ago, skipped')
    attempts = SYBASE_INTERACTIVE_CONNECT_ATTEMPTS if interactive else SYBASE_CONNECT_ATTEMPTS
    last_exc = None
    for attempt in range(1, attempts + 1):
        t0, failed = time.monotonic(), False
        try:
            if interactive:
                # cleared before the attempt (the node was not skipped, so its window is over); a
                # failure below sets it again. Keeps the `return _guard(` line the guard test reads.
                _set_dead_node(node_key, False)
            return _guard(driver.connect(jdbc_url, props), zone_grant=decision.grant,
                          observe_only=observe_only, decision=decision, label=label)
        except Exception as exc:
            failed = True
            _load().record_connect(label, (time.monotonic() - t0) * 1000, False)
            last_exc = exc
            logger.warning(
                '[sybase] connect attempt %d/%d failed%s: %s',
                attempt, attempts,
                f' [{label}]' if label else '', _connect_error_text(exc),
            )
            if attempt < attempts:
                time.sleep(SYBASE_CONNECT_RETRY_DELAY)
        finally:
            if not failed:
                _load().record_connect(label, (time.monotonic() - t0) * 1000, True)
    if interactive:
        _set_dead_node(node_key, True)
    raise last_exc


def get_sybase_connection(charset=None, interactive=False, isolation0=False):
    """HQ connection. interactive=True: a person is waiting — one short attempt, skip if HQ failed a
    moment ago (see _connect_with_retry). Writers and syncs keep the default.
    isolation0=True (background SYNC reads): read at isolation level 0 so scans take no shared
    locks and never block employees editing SOFTECH — flag-gated (SYBASE_SYNC_ISOLATION_0)."""
    host = settings.SYBASE_HOST
    port = getattr(settings, 'SYBASE_PORT', '5000')
    user = settings.SYBASE_USER
    password = settings.SYBASE_PASSWORD
    _ensure_jvm()
    jpype.imports.registerDomain('com')
    from com.sybase.jdbc3.jdbc import SybDriver
    from java.util import Properties
    from java.sql import DriverManager
    props = Properties()
    props.setProperty('user', user)
    props.setProperty('password', password)
    # Opt-in connection charset (e.g. 'cp1256') so Arabic writes encode correctly.
    # Default (None) is unchanged — used only by the writeback path.
    if charset:
        props.setProperty('CHARSET', charset)
    if interactive:
        # per-connection only: DriverManager's login timeout is process-global, leave it alone
        _apply_login_timeout(props, SYBASE_INTERACTIVE_LOGIN_TIMEOUT_SECONDS)
    else:
        _apply_login_timeout(props)
        # Belt-and-suspenders: also bound the timeout at the DriverManager level.
        try:
            DriverManager.setLoginTimeout(SYBASE_LOGIN_TIMEOUT_SECONDS)
        except Exception:
            pass
    jdbc_url = 'jdbc:sybase:Tds:' + host + ':' + str(port) + '/SOFTECHDB9'
    driver = SybDriver()
    conn = ConnectionWrapper(_connect_with_retry(driver, jdbc_url, props, label='HQ', interactive=interactive,
                                                 node_key=f'HQ {host}:{port}'), node='HQ')
    _maybe_set_isolation0(conn, isolation0)
    return conn


def get_branch_connection(db_host, db_port=5000, db_name='SOFTECHDB9', charset=None, interactive=False, isolation0=False):
    """
    Open a jConnect connection to a branch-specific Sybase server.

    Each pharmacy branch runs its own Sybase ASE instance.
    Same credentials as HQ (SYBASE_USER / SYBASE_PASSWORD).

    Usage:
        conn = get_branch_connection('192.168.1.5')          # branch 160
        conn = get_branch_connection('192.168.30.12')        # branch 130

    Returns a ConnectionWrapper (same interface as get_sybase_connection).
    Raises on connection failure.
    """
    db_host, db_port = _branch_host(db_host, db_port)
    _ensure_jvm()
    jpype.imports.registerDomain('com')
    from com.sybase.jdbc3.jdbc import SybDriver
    from java.util import Properties

    user     = settings.SYBASE_USER
    password = settings.SYBASE_PASSWORD
    props    = Properties()
    props.setProperty('user', user)
    props.setProperty('password', password)
    # Opt-in connection charset (e.g. 'cp1256') so Arabic writes encode correctly.
    # Default behaviour (charset=None) is unchanged — used only by the writeback path.
    if charset:
        props.setProperty('CHARSET', charset)
    if interactive:
        # a person is waiting: short per-connection timeout; DriverManager's global value is untouched
        _apply_login_timeout(props, SYBASE_INTERACTIVE_LOGIN_TIMEOUT_SECONDS)
    else:
        _apply_login_timeout(props)
        # Branch servers are the ones most likely to be offline — bound the login
        # handshake so an unreachable branch raises quickly instead of hanging the
        # whole CRM sync job.
        try:
            from java.sql import DriverManager
            DriverManager.setLoginTimeout(SYBASE_LOGIN_TIMEOUT_SECONDS)
        except Exception:
            pass
    jdbc_url = f'jdbc:sybase:Tds:{db_host}:{db_port}/{db_name}'
    driver   = SybDriver()
    label = f'branch {db_host}'
    conn = ConnectionWrapper(_connect_with_retry(driver, jdbc_url, props, label=label, interactive=interactive,
                                                 node_key=f'branch {db_host}:{db_port}'), node=label)
    _maybe_set_isolation0(conn, isolation0)
    return conn


def node_own_branch(conn):
    """The branch code a SOFTECH database belongs to: its single `lastdocnumbers` row with
    ver_branch='1' (HQ → '100', a branch node → its own code).  None when there is not exactly
    one such row.  Read-only."""
    cur = conn.cursor()
    try:
        cur.execute("SELECT branchcode FROM lastdocnumbers WHERE ver_branch = '1'")
        rows = cur.fetchall()
    finally:
        cur.close()
    if len(rows) != 1 or rows[0][0] is None:
        return None
    return str(rows[0][0]).strip()


def node_identity_error(conn, expected_branch) -> str:
    """'' when `conn` is the SOFTECH database of `expected_branch`, else an Arabic refusal.

    Audit PUR-1/T125-2 (docs/softech-recovery/2026-12-16-SOFTECH-LOGIC-AUDIT.md): SOFTECH's
    tr_stktrans / tr_stktransm post a document differently when its branchcode is not the
    database's own (ver_branch) — e.g. HQ credits the supplier balance itself and skips the
    expiry lots.  A stock document must only ever be written on its own branch's database."""
    expected = str(expected_branch or '').strip()
    own = node_own_branch(conn)
    if own is None:
        return 'تعذّر التحقق من هوية قاعدة بيانات سوفتك (لا يوجد صف ver_branch واحد) — أُلغى الترحيل.'
    if own != expected:
        return (f'قاعدة بيانات سوفتك المتصلة تخص الفرع {own} وليس الفرع {expected} — '
                'راجع إعداد خادم الفرع (db_host). أُلغى الترحيل.')
    return ''


# ── Test-server guard (SOFTECH parallel operation, Stage 0) ──────────────────
# Capture / golden-comparison tooling may only run against the named TEST server. Only the
# exact name in SOFTECH_TEST_SERVER_NAME (empty = nothing allowed) passes; every other outcome,
# including a failed query, returns the Arabic refusal below. Never raises.
TEST_SERVER_REFUSAL = (
    'الاتصال الحالي ليس خادم الاختبار المعتمد (SOFTECH_TEST_SERVER_NAME)، '
    'لذلك أدوات الالتقاط والمقارنة معطلة.'
)


def test_server_error(conn) -> str:
    """'' when the connection's @@servername is the configured test server, else the refusal."""
    expected = (getattr(settings, 'SOFTECH_TEST_SERVER_NAME', '') or '').strip().lower()
    if not expected:
        return TEST_SERVER_REFUSAL
    cur = None
    try:
        cur = conn.cursor()
        cur.execute('select @@servername')
        row = cur.fetchone()
        actual = str(row[0] if row else '').strip().lower()
    except Exception:
        return TEST_SERVER_REFUSAL
    finally:
        if cur is not None:
            try:
                cur.close()
            except Exception:
                pass
    return '' if actual == expected else TEST_SERVER_REFUSAL


def probe_connection(host, port=5000, db_name='SOFTECHDB9', login_timeout=None):
    """
    Fast, SINGLE-attempt reachability probe for one Sybase node (HQ or a branch).

    Unlike get_branch_connection (which retries 3× for the flaky VPN and is meant
    for real work), this makes ONE connect attempt with a short login timeout and
    runs `SELECT 1`, so a health sweep of all nodes fails fast on a down host
    instead of spending ~45s on retries. Never raises — returns a result dict:

        {'ok': bool, 'elapsed_ms': float, 'error': str | None}

    N4: a request the SOFTECH gate refuses is not probed at all - it gets
        {'ok': False, 'elapsed_ms': 0.0, 'error': <refusal copy>, 'denied': True}
    and the health sweep must not record it (the node is not offline; we did not look).
    """
    gate = _gate()
    if gate.check(f'probe {host}').grant == gate.NONE:
        return {'ok': False, 'elapsed_ms': 0.0, 'error': gate.DENY_MESSAGE, 'denied': True}
    host, port = _branch_host(host, port) if host != settings.SYBASE_HOST else (host, port)
    _ensure_jvm()
    jpype.imports.registerDomain('com')
    from com.sybase.jdbc3.jdbc import SybDriver
    from java.util import Properties

    lt = int(login_timeout if login_timeout is not None else SYBASE_LOGIN_TIMEOUT_SECONDS)
    props = Properties()
    props.setProperty('user', settings.SYBASE_USER)
    props.setProperty('password', settings.SYBASE_PASSWORD)
    props.setProperty('LOGIN_TIMEOUT', str(lt))

    jdbc_url = f'jdbc:sybase:Tds:{host}:{port}/{db_name}'
    t0 = time.time()
    conn = None
    try:
        try:
            from java.sql import DriverManager
            DriverManager.setLoginTimeout(lt)
        except Exception:
            pass
        try:
            conn = SybDriver().connect(jdbc_url, props)   # single attempt (no retry)
        finally:
            _load().record_connect(f'probe {host}', (time.time() - t0) * 1000, conn is not None)
        stmt = conn.createStatement()
        _apply_query_timeout(stmt, lt)
        rs = stmt.execute('SELECT 1')
        try:
            stmt.close()
        except Exception:
            pass
        return {'ok': True, 'elapsed_ms': round((time.time() - t0) * 1000, 1), 'error': None}
    except Exception as exc:
        return {'ok': False, 'elapsed_ms': round((time.time() - t0) * 1000, 1),
                'error': _connect_error_text(exc)}
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def test_connection():
    try:
        conn = get_sybase_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT GETDATE()')
        result = cursor.fetchone()
        conn.close()
        return True, 'Connected. Server time: ' + str(result[0])
    except Exception as e:
        return False, str(e)


def _decode_value(val):
    """
    Sybase ASE 12.5 returns Arabic text as Windows-1256 (cp1256) byte arrays
    via jConnect. This function decodes them to proper Python Unicode strings.
    """
    if val is None:
        return val
    # JPype byte array from Java
    if hasattr(val, '__class__') and 'byte' in str(type(val)).lower():
        try:
            return bytes(val).decode('cp1256')
        except Exception:
            return str(val)
    # Java String object from JPype
    if hasattr(val, 'toString'):
        raw = str(val)
        # If it looks like garbled latin (mojibake), re-encode as latin-1 then decode as cp1256
        try:
            return raw.encode('latin-1').decode('cp1256')
        except Exception:
            return raw
    # Plain Python string that might be mojibake
    if isinstance(val, str):
        try:
            return val.encode('latin-1').decode('cp1256')
        except Exception:
            return val
    return val


def _safe_str(val):
    """Convert a Sybase value to a clean Python string, fixing Arabic encoding."""
    if val is None:
        return val
    decoded = _decode_value(val)
    if isinstance(decoded, str):
        # Strip null bytes and extra whitespace
        return decoded.replace('\x00', '').strip()
    return decoded


def _convert_date(val):
    """
    Convert a Java Timestamp / Date object (from jConnect) to a Python datetime.

    Use the WALL-CLOCK components (getYear/getMonth/getDate/…) exactly as stored
    in Sybase — NOT getTime()/epoch.  getTime() interprets the value in the JVM's
    local timezone (Africa/Cairo, UTC+2) and we then rendered it as UTC, which
    shifted every midnight date back one day (e.g. 2026-06-01 → 2026-05-31) and
    every datetime back two hours.  Reading the components avoids that double
    timezone shift and matches the value's own toString().

    Returns None if the value is null or conversion fails.
    """
    if val is None:
        return None
    # Preferred: wall-clock components (java.util.Date API, present on
    # java.sql.Date and java.sql.Timestamp).  These are the stored local values.
    try:
        y  = int(val.getYear()) + 1900
        mo = int(val.getMonth()) + 1
        d  = int(val.getDate())
        try:
            h  = int(val.getHours())
            mi = int(val.getMinutes())
            s  = int(val.getSeconds())
        except Exception:
            h = mi = s = 0
        return _dt.datetime(y, mo, d, h, mi, s)
    except Exception:
        pass
    # Fallback 1: ISO-ish string representation ("2026-06-01 00:00:00.0").
    try:
        return _dt.datetime.fromisoformat(str(val)[:19].replace(' ', 'T'))
    except Exception:
        pass
    # Fallback 2: epoch millis rendered in LOCAL time (no UTC shift).
    try:
        millis = int(val.getTime())
        return _dt.datetime.fromtimestamp(millis / 1000.0)
    except Exception:
        return None


# java.sql.Types code → the type-family name _convert_row switches on. Verified against every
# column type in SOFTECHDB9 (2026-11-01): varchar/char/text, datetime, decimal/numeric,
# int/smallint/tinyint, float ("double precision"); image/binary stay unconverted.
_JDBC_TYPE_CLASS = {
    12: 'varchar', 1: 'char', -1: 'text', -9: 'nvarchar', -15: 'nchar', -16: 'text',
    93: 'datetime', 91: 'date', 92: 'time',
    2: 'numeric', 3: 'decimal',
    4: 'int', 5: 'smallint', -6: 'tinyint', -5: 'bigint',
    6: 'float', 7: 'real', 8: 'double',
}


class CursorWrapper:
    def __init__(self, java_conn, node=''):
        self._conn      = java_conn
        self._node      = node
        self._rs        = None
        self._stmt      = None
        # True once the result set is read to the end — then close() need not cancel.
        self._exhausted = False
        # Cached column-type list — populated lazily after execute(); persists
        # across fetchmany() calls so the metadata is read only once per query.
        self._col_types = None
        # DB-API rowcount: rows changed by the last non-SELECT statement (JDBC getUpdateCount),
        # -1 for a SELECT / unknown. Writers rely on it for their exactly-one-row guards.
        self.rowcount   = -1

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False

    # ── Query execution ───────────────────────────────────────────────────────

    def execute(self, sql, params=None, timeout=None):
        """
        Execute `sql`.  Handles both SELECT queries (returns ResultSet) and
        non-SELECT statements like SET ROWCOUNT (no ResultSet).

        Uses stmt.execute() (returns bool) instead of executeQuery() so that
        Sybase ASE 12.5 SET statements work without raising JZ0R2.

        When `params` is provided, use a PreparedStatement so that JDBC
        substitutes `?` placeholders before sending the SQL to Sybase.

        `timeout` (seconds) overrides the global query timeout for THIS statement
        only — heavy background scans (the full sync's stktrans query) pass a
        larger value so jConnect's socket read-timeout doesn't abort fetchall()
        with JZ0T3. Omit for the default 30s (interactive HTTP requests).
        """
        self._col_types = None   # reset cached metadata for the new result set
        self._rs        = None   # default: no result set until confirmed
        self._exhausted = False
        self.rowcount   = -1
        t0 = time.monotonic()
        try:
            self._execute(sql, params, timeout)
        except Exception:
            # Fix 1: a timeout here left the command running on the server. Send a TDS
            # attention so Sybase aborts it and frees its locks now, not at disconnect.
            self._cancel_stmt()
            _load().record_query(self._node, (time.monotonic() - t0) * 1000, False)
            raise
        _load().record_query(self._node, (time.monotonic() - t0) * 1000, True)

    def _cancel_stmt(self):
        """Send a TDS attention (Statement.cancel()) so Sybase aborts the command this
        cursor is running and releases its locks immediately. Used on timeout/error and
        on close. Flag-gated and never raises (cancel on a finished statement is a no-op)."""
        if not _cancel_on_timeout_enabled():
            return
        stmt = self._stmt
        if stmt is None:
            return
        try:
            stmt.cancel()
        except Exception:
            pass

    def _execute(self, sql, params, timeout):
        if params:
            # PreparedStatement: driver substitutes ? at the JDBC level
            self._stmt = self._conn.prepareStatement(sql)
            _apply_query_timeout(self._stmt, timeout)
            for i, param in enumerate(params, start=1):
                if isinstance(param, bool) or (isinstance(param, int) and -2**31 <= param < 2**31):
                    self._stmt.setInt(i, param)
                elif isinstance(param, int):
                    # Above the 32-bit range JPype refuses setInt (e.g. coupon ranges ddmmyyyy*100 from the
                    # 22nd of a month) — bind as a long (full audit 2026-11-15, S-10).
                    self._stmt.setLong(i, param)
                elif isinstance(param, float):
                    self._stmt.setDouble(i, param)
                elif isinstance(param, str):
                    self._stmt.setString(i, param)
                else:
                    # Fallback: let JDBC infer the type
                    self._stmt.setObject(i, param)
            has_rs = bool(self._stmt.execute())
        else:
            # Plain Statement — no parameters
            self._stmt = self._conn.createStatement()
            _apply_query_timeout(self._stmt, timeout)
            has_rs = bool(self._stmt.execute(sql))

        if has_rs:
            self._rs = self._stmt.getResultSet()
            _apply_fetch_timeout(self._stmt, timeout)
        else:
            try:
                self.rowcount = int(self._stmt.getUpdateCount())
            except Exception:
                self.rowcount = -1

    # ── Metadata helpers ──────────────────────────────────────────────────────

    @property
    def description(self):
        """
        DB-API 2.0 cursor.description — list of 7-item tuples per column.
        Returns [] when there is no current result set (e.g. after SET ROWCOUNT).
        """
        if self._rs is None:
            return []
        meta  = self._rs.getMetaData()
        count = meta.getColumnCount()
        return [
            (str(meta.getColumnName(i)), None, None, None, None, None, None)
            for i in range(1, count + 1)
        ]

    @staticmethod
    def _build_type_sets(meta, col_count):
        # getColumnType() comes from the row-format header — no round trip. Never use
        # getColumnTypeName(): it runs a hidden statement, which first makes jConnect buffer
        # every remaining row of the open result (47 s for the items table, 2026-11-01).
        return [_JDBC_TYPE_CLASS.get(int(meta.getColumnType(i)), 'other')
                for i in range(1, col_count + 1)]

    def _ensure_col_types(self):
        """Lazily build and cache column-type list from the current ResultSet."""
        if self._col_types is None:
            meta = self._rs.getMetaData()
            self._col_types = self._build_type_sets(meta, meta.getColumnCount())
        return self._col_types

    # ── Row conversion ────────────────────────────────────────────────────────

    def _convert_row(self, col_types):
        """Read one ResultSet row, converting all Java types to Python types."""
        str_types     = {'varchar', 'char', 'nvarchar', 'nchar', 'text', 'sysname'}
        date_types    = {'datetime', 'smalldatetime', 'timestamp', 'date', 'time'}
        # Sybase numeric/decimal returns java.math.BigDecimal via jConnect
        decimal_types = {'numeric', 'decimal', 'money', 'smallmoney'}
        int_types     = {'int', 'smallint', 'tinyint', 'bigint'}
        float_types   = {'float', 'real', 'double'}
        row = []
        for i, col_type in enumerate(col_types, start=1):
            val = self._rs.getObject(i)
            if val is None:
                row.append(None)
                continue
            if col_type in str_types:
                val = _safe_str(val)
            elif col_type in date_types:
                val = _convert_date(val)
            elif col_type in decimal_types:
                try:
                    val = float(str(val))
                except Exception:
                    pass
            elif col_type in int_types:
                try:
                    val = int(str(val))
                except Exception:
                    pass
            elif col_type in float_types:
                try:
                    val = float(str(val))
                except Exception:
                    pass
            row.append(val)
        return row

    # ── Fetch methods ─────────────────────────────────────────────────────────

    def fetchmany(self, size=1):
        """
        Fetch up to `size` rows from the current result set.
        Returns an empty list when the result set is exhausted or absent.
        Metadata is cached from the first call so subsequent calls
        do not re-read ResultSet.getMetaData().
        """
        if self._rs is None:
            return []
        t0 = time.monotonic()
        col_types = self._ensure_col_types()
        rows = []
        try:
            for _ in range(size):
                if not self._rs.next():
                    self._exhausted = True
                    break
                rows.append(self._convert_row(col_types))
        except Exception:
            self._cancel_stmt()   # Fix 1: abort a timed-out fetch server-side
            raise
        _load().record_fetch(self._node, len(rows), (time.monotonic() - t0) * 1000)
        return rows

    def fetchall(self):
        """Fetch all remaining rows from the current result set."""
        if self._rs is None:
            return []
        t0 = time.monotonic()
        col_types = self._ensure_col_types()
        rows = []
        try:
            while self._rs.next():
                rows.append(self._convert_row(col_types))
            self._exhausted = True   # read to the end — close() need not cancel
        except Exception:
            self._cancel_stmt()   # Fix 1: abort a timed-out fetch server-side
            raise
        _load().record_fetch(self._node, len(rows), (time.monotonic() - t0) * 1000)
        return rows

    def fetchone(self):
        """Fetch the next single row, or None if exhausted or absent."""
        if self._rs is None:
            return None
        t0 = time.monotonic()
        col_types = self._ensure_col_types()
        try:
            has = self._rs.next()
            row = self._convert_row(col_types) if has else None
            if not has:
                self._exhausted = True
        except Exception:
            self._cancel_stmt()   # Fix 1: abort a timed-out fetch server-side
            raise
        _load().record_fetch(self._node, 1 if row is not None else 0, (time.monotonic() - t0) * 1000)
        return row

    # ── Cleanup ───────────────────────────────────────────────────────────────

    def close(self):
        # If the result was not read to the end, the command may still be running
        # server-side (abandoned mid-fetch) — cancel so it aborts now, not at
        # disconnect. A fully-read cursor skips this, so the hot path pays nothing.
        if self._stmt is not None and not self._exhausted:
            self._cancel_stmt()
        if self._rs:
            try:
                self._rs.close()
            except Exception:
                pass
        if self._stmt:
            try:
                self._stmt.close()
            except Exception:
                pass


class ConnectionWrapper:
    def __init__(self, java_conn, node=''):
        self._conn = java_conn
        self.node  = node

    def cursor(self):
        return CursorWrapper(self._conn, self.node)

    # ── Real transaction control (opt-in; used only by audited writeback paths) ──
    # Reads remain autocommit. A caller that needs atomicity wraps its statements:
    #   conn.begin(); try: ...; conn.commit(); except: conn.rollback()
    def begin(self):
        """Turn OFF autocommit so subsequent DML is one transaction."""
        self._conn.setAutoCommit(False)

    def commit(self):
        """Commit the open transaction and restore autocommit."""
        try:
            self._conn.commit()
        finally:
            self._conn.setAutoCommit(True)

    def rollback(self):
        """Roll back the open transaction and restore autocommit."""
        try:
            self._conn.rollback()
        finally:
            self._conn.setAutoCommit(True)

    def close(self):
        self._conn.close()


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# SoftechConnector — profile-aware service abstraction
#
# Wraps get_sybase_connection() / get_branch_connection() behind a clean
# interface that supports dev / test / prod profiles and can execute stored
# procedures.  All callers should prefer this class over calling
# get_sybase_connection() directly so VPS migration only requires changing the
# profile env vars, not touching every call site.
#
# Usage:
#   with SoftechConnector() as conn:
#       rows = conn.execute_query("SELECT TOP 1 GETDATE()")
#
# Profile selection (checked in order):
#   1. profile argument passed to connect()
#   2. SOFTECH_PROFILE env var  ('dev' | 'test' | 'prod')
#   3. Falls back to settings.SYBASE_HOST / SYBASE_PORT (existing behaviour)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

class SoftechConnector:
    """
    Profile-aware SOFTECH connection service.

    Profiles are configured via environment variables:
        SOFTECH_DEV_HOST  / SOFTECH_DEV_PORT
        SOFTECH_TEST_HOST / SOFTECH_TEST_PORT
        SOFTECH_PROD_HOST / SOFTECH_PROD_PORT

    When no profile-specific vars are set the connector falls back to the
    legacy SYBASE_HOST / SYBASE_PORT pair (zero migration effort).
    """

    _LOG_TABLE = 'SoftechConnector'

    def __init__(self, profile: str | None = None):
        import os
        self._profile = (
            profile
            or os.environ.get('SOFTECH_PROFILE', 'prod')
        ).lower()
        self._conn: ConnectionWrapper | None = None

    # ── Connection lifecycle ──────────────────────────────────────────────────

    def connect(self) -> 'SoftechConnector':
        import os
        prefix = {
            'dev':  'SOFTECH_DEV_',
            'test': 'SOFTECH_TEST_',
            'prod': 'SOFTECH_PROD_',
        }.get(self._profile, 'SOFTECH_PROD_')

        host = os.environ.get(f'{prefix}HOST') or settings.SYBASE_HOST
        port = os.environ.get(f'{prefix}PORT') or getattr(settings, 'SYBASE_PORT', '5000')
        if getattr(settings, 'SOFTECH_BRANCH_HOST_OVERRIDE', ''):
            # Staging: HQ is the box's own SYBASE_HOST — never a real SOFTECH_<PROFILE>_HOST
            # that may have been copied from .env.example.
            host = settings.SYBASE_HOST
            port = getattr(settings, 'SYBASE_PORT', '5000')

        _ensure_jvm()
        jpype.imports.registerDomain('com')
        from com.sybase.jdbc3.jdbc import SybDriver
        from java.util import Properties
        from java.sql import DriverManager

        props = Properties()
        props.setProperty('user', settings.SYBASE_USER)
        props.setProperty('password', settings.SYBASE_PASSWORD)
        _apply_login_timeout(props)
        try:
            DriverManager.setLoginTimeout(SYBASE_LOGIN_TIMEOUT_SECONDS)
        except Exception:
            pass

        jdbc_url = f'jdbc:sybase:Tds:{host}:{port}/SOFTECHDB9'
        driver = SybDriver()
        label = 'HQ' if host == settings.SYBASE_HOST else f'profile {self._profile}'
        java_conn = _connect_with_retry(driver, jdbc_url, props, label=label)
        self._conn = ConnectionWrapper(java_conn, node=label)
        logger.debug('[SoftechConnector] connected profile=%s host=%s', self._profile, host)
        return self

    def close(self):
        if self._conn:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None

    # ── Context manager ───────────────────────────────────────────────────────

    def __enter__(self) -> 'SoftechConnector':
        self.connect()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
        return False

    # ── Query helpers ─────────────────────────────────────────────────────────

    def _cursor(self):
        if self._conn is None:
            raise RuntimeError('SoftechConnector: not connected — call connect() first')
        return self._conn.cursor()

    def execute_query(self, sql: str, params: list | None = None) -> list:
        """Execute a SELECT and return all rows as a list of lists."""
        with self._cursor() as cur:          # Fix 3: always close the statement/result
            cur.execute(sql, params)
            return cur.fetchall()

    def execute_one(self, sql: str, params: list | None = None):
        """Execute a SELECT and return the first row, or None."""
        with self._cursor() as cur:          # Fix 3: always close the statement/result
            cur.execute(sql, params)
            return cur.fetchone()

    def execute_stored_procedure(self, name: str, params: list | None = None) -> list:
        """
        Execute a SOFTECH stored procedure and return all result rows.

        ABSOLUTE RULE: Only call read-only stored procedures.
        Never call a procedure that performs INSERT/UPDATE/DELETE on Sybase.

        Usage:
            rows = conn.execute_stored_procedure('sp_GetItemStock', ['001234'])
        """
        placeholders = ', '.join(['?' for _ in (params or [])])
        sql = f'EXEC {name} {placeholders}' if placeholders else f'EXEC {name}'
        with self._cursor() as cur:          # Fix 3: always close the statement/result
            cur.execute(sql, params or [])
            return cur.fetchall()

    # ── Transaction helpers — REAL, on the Sybase connection ───────────────────
    # These used to be no-ops ("SOFTECH is read-only"), but DML does run through this
    # connector (rehearsals, diagnostics): code that called begin_transaction() …
    # rollback() believed it was rolling back while every statement autocommitted —
    # probe_ap_writeback --rehearse committed real cheques rows (Batch 2, P-12).
    # They now delegate to ConnectionWrapper: autocommit off → one transaction.

    def begin_transaction(self):
        """Start ONE transaction on the Sybase connection (autocommit off)."""
        self._require_conn().begin()

    def commit(self):
        """Commit the open transaction and restore autocommit."""
        self._require_conn().commit()

    def rollback(self):
        """Roll back the open transaction and restore autocommit."""
        self._require_conn().rollback()

    def _require_conn(self):
        if self._conn is None:
            raise RuntimeError('SoftechConnector: not connected — call connect() first')
        return self._conn

    # ── Health check ──────────────────────────────────────────────────────────

    def ping(self) -> bool:
        """Return True if the connection is alive."""
        try:
            row = self.execute_one('SELECT 1')
            return row is not None
        except Exception:
            return False
