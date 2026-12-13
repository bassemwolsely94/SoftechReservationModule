"""
apps/sync/spid_diag.py — read-only visibility into our own SOFTECH sessions.

The DB consultant's report (2026-12-05): a data retrieval whose client connection is
cut can keep running on the Sybase server, holding locks. Fixes 1–3 (config/sybase.py)
stop US from leaving those behind; this module lets us SEE them.

It reads master..sysprocesses with a plain SELECT (so it passes the SOFTECH read-only
gate — `EXEC sp_who` would be refused as a write). It NEVER kills a session: KILL is a
write and stays blocked by the gate. The fix for a hung session is to prevent it
(Fixes 1–3) and, if one is already stuck, for a DBA to clear it deliberately.
"""
from django.conf import settings

# Our login's sessions, plus anything currently blocked (so we see contention we cause
# or suffer), from the master process table. `?` is our SOFTECH login name.
# ASE 12.5 sysprocesses has no last_batch (ASE 15+); login_time is a better orphan signal
# anyway — a connection logged in long ago but still non-idle is likely stuck.
SPID_SQL = """
    SELECT p.spid, suser_name(p.suid), p.status, p.cmd, p.blocked, p.time_blocked,
           db_name(p.dbid), p.hostname, p.program_name, p.cpu, p.physical_io, p.loggedindatetime
    FROM master..sysprocesses p
    WHERE suser_name(p.suid) = ? OR p.blocked <> 0
"""

# sysprocesses.status for a session that is just idle waiting for its next command.
_IDLE_STATUSES = {'recv sleep', 'sleeping', 'awaiting command'}
_IDLE_CMDS = {'AWAITING COMMAND', ''}


def collect_spids(conn, login):
    """Return a list of session dicts for `login` (+ any blocked session) on `conn`."""
    cur = conn.cursor()
    try:
        cur.execute(SPID_SQL, [login])
        rows = cur.fetchall()
    finally:
        cur.close()
    out = []
    for r in rows:
        out.append({
            'spid': r[0], 'login': (r[1] or '').strip(), 'status': (r[2] or '').strip(),
            'cmd': (r[3] or '').strip(), 'blocked_by': int(r[4] or 0),
            'time_blocked': int(r[5] or 0), 'db': (r[6] or '').strip(),
            'host': (r[7] or '').strip(), 'program': (r[8] or '').strip(),
            'cpu': int(r[9] or 0), 'io': int(r[10] or 0), 'login_time': r[11],
        })
    return out


def classify(sess, long_running_seconds=120):
    """A short flag for one session: 'blocked', 'long-run', 'active', or 'idle'.
    `login_time` is a naive Cairo datetime (our cursor converts it); None → unknown age.
    A non-idle session whose connection is old is the orphan/stuck signal we care about."""
    import datetime as _dt
    if sess['blocked_by']:
        return 'blocked'
    is_idle = (sess['status'].lower() in _IDLE_STATUSES) or (sess['cmd'].upper() in _IDLE_CMDS)
    if is_idle:
        return 'idle'
    lt = sess.get('login_time')
    if isinstance(lt, _dt.datetime):
        age = (_dt.datetime.now() - lt).total_seconds()
        if age >= long_running_seconds:
            return 'long-run'
    return 'active'


def our_login():
    return settings.SYBASE_USER
