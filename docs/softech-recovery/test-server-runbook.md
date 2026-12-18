# SOFTECH test server runbook (capture and golden sessions)

Date: 2026-12-17. Audience: the admin who builds and runs the office SOFTECH test server.
Builds on `test-environment-setup.md` (the earlier single-PC notes; this runbook replaces its
"trial engine on this PC" plan with a dedicated, licensed server) and on `HANDOVER-database.md`
(§2 connection, §6 licensing and connection limits). Design: spec
`docs/superpowers/specs/2026-12-16-softech-parallel-operation-design.md` §5.1.

**Privacy.** This file holds no real hosts, IPs, logins, passwords or licence keys, on purpose.
Real values live in `docs/softech-recovery/real-values.private.md` (git-ignored) and the company
password manager. Placeholders below look like `<test-server-host>`. Never paste a real value
into this file, a commit, a chat or a log.

## What this is for

Two kinds of session, both on the test server only:

- **Native capture.** A staff member keys a real case (a sale, a purchase, a transfer, a count...) into
  the real SOFTECH client against a scratch copy. We record every row SOFTECH changed (before and
  after snapshot, then a diff).
- **Golden check.** On a fresh scratch copy we run our own writer for the same case, record the same
  kind of diff, and compare the two. Any difference is a mismatch to explain.

Captures are how rulebook rules move from V (recovered from SQL) or I to **T** (confirmed by native
capture); see `docs/softech-rulebook/README.md` (confidence marks). Record the capture name in the
rule you promote.

## Safety rules (read before every session)

1. The **scratch database is the only place a capture or our writer runs.** Never the reference copy,
   never a live node.
2. **Never point `SOFTECH_TEST_*` (or `SYBASE_HOST`) at a live node.** If you are unsure which
   machine an address is, stop.
3. The test server listens on a port **different from 5000** (live HQ and branches use 5000).
4. The test server's `select @@servername` must **equal** `SOFTECH_TEST_SERVER_NAME` exactly. Our tooling
   refuses to run otherwise (`config/sybase.py` `test_server_error`: it compares the two,
   case-insensitively, and fails closed; an empty setting refuses everything).
5. `SOFTECH_READ_ONLY` stays **True** at all times except inside a scratch session, and is set back to
   True afterwards (step 10 of the session routine). `WRITER_INSTANCE` is False everywhere except
   the writer step of a scratch session; never on a live box.
6. Writer feature flags stay OFF on every live machine. The test `.env` is a separate file.

## Open before first session

These are owner decisions not yet made. Do not start a capture session until both are answered.

| # | Question | Answer | Date | Who |
|---|---|---|---|---|
| 1 | Who keys the capture cases in the SOFTECH client (which staff member, and who watches)? | _open_ | | |
| 2 | Does the SOFTECH client open against the copy (licence is machine/online bound)? Part C produces the evidence. | _open_ | | |

## Part A. Owner purchases and prerequisites

1. **Paid Sybase ASE licence.** Buy a licensed ASE (the 90-day trial in `test-environment-setup.md` is
   not enough for a standing test server). Spec §5.1 accepts ASE 16.
   - Before buying/relying on it, confirm in writing with the seller that it can **load a dump taken
     on ASE 12.5.2** (the production version). Loading upgrades the database one way; the copy is
     newer than production. You should see: written confirmation, filed with the licence.
2. **Dedicated server** on the office LAN: **at least 250 GB SSD and 32 GB RAM**. The database is
   about 18.6 GB; you need room for the reference copy, the scratch copy, the dump files and
   several captures. You should see: free space of at least 150 GB after the OS and ASE install.
3. Static LAN address for it, reachable from the development machine that runs our tooling.
   Not reachable from branches or the internet.
4. Install ASE. Choose a **server name** (`<test-server-name>`) that is clearly not a production name,
   and a listening **port** (`<test-port>`, not 5000). Record both in the private file.
   You should see: ASE starts, and `select @@servername` returns exactly `<test-server-name>`.
5. Set a strong `sa` password (`<sa-password>`) and create the SOFTECH login our tooling uses
   (`<softech-login>` / `<softech-password>`). Store them in the password manager and the private file
   only.

## Part B. Find the real backup, then restore

### B1. Find the real backup job, schedule, file and size

1. On the live HQ server (read-only look; change nothing) find the scheduled backup job. Expected
   names: `softech_backup` and `cpharma_backup`, writing to `e:\backup\`. Also see the
   `ssbsb9_backup.exe` note in `test-environment-setup.md`.
2. Record, in the private file: job name, schedule, target file name pattern, latest file size and
   timestamp, and whether it is a Sybase `dump database` file (ask the DBA or inspect the file).
   You should see: a recent full dump, newest first, no older than one day.
3. Copy the newest full HQ dump to the test server's local dump folder (`<dump-folder>`) over the
   office LAN. Leave the original untouched. You should see: same size on both sides.

### B2. Restore HQ twice: reference and scratch

Two copies of the same HQ dump, by default on **two ASE instances** (see below):

| Database | Purpose | Lifetime |
|---|---|---|
| `<reference-db>` | Read-only reference, refreshed per new dump | Kept |
| `<scratch-db>` | Where captures and our writer run | Restored before each session, thrown away after |

Our tooling always opens the database named `SOFTECHDB9` (built into the connection URL in
`config/sybase.py`), so two copies cannot both be `SOFTECHDB9` on one ASE instance. Therefore:

- **Default: two ASE instances.** The **scratch** copy is `SOFTECHDB9` on the main test instance
  (`<test-server-name>` on `<test-port>`). The **reference** copy is `SOFTECHDB9` on a second ASE
  instance on `<reference-port>` (its own server name, for example `<reference-server-name>`).
- **Alternative: reference as a dump file only.** Keep the reference as a dump file
  (`<reference-dump>`) and load it into a second instance only when someone needs to look.
- **Which `.env` points where:** every capture/golden `.env` (Part D) points only at the scratch
  instance (`<test-port>`). Nothing in any `.env` ever points at `<reference-port>`; the reference
  is read by the admin with `isql` only. Write the choice and both ports in the private file.

1. Create the data and log devices for the database (sizes from the dump; see §6 of HANDOVER).
2. In `isql` as `sa`: `load database <db> from "<dump-folder>/<dump-file>"`, then `online database <db>`.
   You should see: the load reports completion without errors, and `online database` succeeds.
3. Check the server identity and port: `select @@servername`. You should see exactly
   `<test-server-name>`, and the listener is on `<test-port>`, not 5000.
4. Sanity check row counts of a few big tables against the live HQ numbers (read-only on live).
   You should see counts equal to the dump time (live will have moved on).
5. Repeat steps 1 to 4 on the second instance for the reference copy. Take an ASE `dump database` of the freshly restored scratch copy
   to `<scratch-baseline-dump>`. This is what makes "restore scratch" fast and repeatable.

### B3. Restore one branch node dump

Writers run on branch nodes and the trigger path differs by `ver_branch` (spec §5.1).

1. Choose one branch with real purchase, transfer and count activity (the builder's choice; record
   which in the private file).
2. Find that branch's own backup file the same way as B1, copy it to the test server.
3. Restore it as `SOFTECHDB9` on a **separate instance or port** (`<test-branch-port>`, not 5000) with
   its own server name `<test-branch-server-name>`.
4. You should see: `select @@servername` returns the branch test name and the node answers
   `select 1`.
5. **One session = one node.** The guard compares the connected server's name with the single
   `SOFTECH_TEST_SERVER_NAME`. So for a branch session the `.env` sets `SOFTECH_TEST_SERVER_NAME` to
   `<test-branch-server-name>` (the branch node's exact `@@servername`) and
   `SOFTECH_BRANCH_HOST_OVERRIDE` to the branch test node; for an HQ session set
   `SOFTECH_TEST_SERVER_NAME` back to `<test-server-name>`. A `--branch` capture with the HQ name
   in place is refused every time, by design.

Note: for captures with `--branch <id>` our command resolves the branch's address from the `Branch`
record's `db_host` / `db_port`. On the test `.env` set `SOFTECH_BRANCH_HOST_OVERRIDE` to the branch
test server (`host` or `host:port`), so every branch connection is sent to the test server, never to the real
branch address stored in the record. Without this, a branch capture would dial the live branch; the
name guard would refuse it, but do not rely on the guard to catch a wiring mistake.

## Part C. Point the client at the copy and record the result

1. Copy the SOFTECH client folder to a throwaway location (not the live client). Copy
   `SOFTECH9.INI` and change only the database server name and port to `<test-server-name>` /
   `<test-port>` (see `test-environment-setup.md`, last section, for the `[MyDB]` keys).
2. Make sure the copied client cannot reach any live address. Run it only on the test network or a
   machine you have checked.
3. Start the client from the copy and try to log in with a test user. Record the outcome below
   (this is the evidence for open question 2). Include the exact error text if it fails. Do not try
   to get around a licence or activation message; stop and report it to the owner.

| Attempt | Works / fails | Error text (exact) | Date | Who |
|---|---|---|---|---|
| Client copy against HQ scratch | | | | |
| Client copy against branch copy | | | | |

You should see (if it works): the login screen accepts the test user and opens the main screen.

## Part D. Settings for the test `.env`

Use a **separate `.env`** for test sessions, on the machine that runs the commands. Keys (all exist
in `config/settings.py`):

```
SOFTECH_PROFILE=test
SOFTECH_TEST_HOST=<test-server-host>
SOFTECH_TEST_PORT=<test-port>
SOFTECH_TEST_SERVER_NAME=<test-server-name>   # HQ session; branch session: <test-branch-server-name>
SOFTECH_CAPTURE_DIR=<capture-dir-outside-the-repo>
SOFTECH_READ_ONLY=True        # change to False only for the writer step of a scratch session
SYBASE_HOST=<test-server-host>   # see the note below
SYBASE_PORT=<test-port>
SOFTECH_BRANCH_HOST_OVERRIDE=<test-branch-host>:<test-branch-port>   # only for --branch captures
```

Notes, checked against the code:

- `SOFTECH_PROFILE` allowed values are `dev`, `test`, `prod` (default `prod`); `test` makes
  `SoftechConnector` read `SOFTECH_TEST_HOST` / `SOFTECH_TEST_PORT`.
- **`softech_capture` does not use the profile.** Without `--branch` it opens the HQ connection with
  `get_sybase_connection()`, which reads `SYBASE_HOST` / `SYBASE_PORT`. So in the test `.env` those two
  must also point at the test server, or the command dials whatever they say. The name guard then
  checks `@@servername` and refuses a mismatch, but treat that as the last safety net, not the plan.
- `WRITER_INSTANCE` (default False) is **not** in the base block above. It is added only for the
  writer step (Part E step 8): a writer runs only when `WRITER_INSTANCE=True` and its own flag is on
  (`config/writers.py` `writer_allowed`). The app refuses to start with `WRITER_INSTANCE=True` and
  `SOFTECH_READ_ONLY=True` together, so the two change together. **Never set `WRITER_INSTANCE=True`
  on a live box.** Edit the existing line rather than appending a second one: a duplicated key in
  `.env` also makes the app refuse to start. Both refusals hold for the **web server and the
  scheduler only, not for `manage.py` commands**: before any `manage.py` session, check the `.env`
  by eye for duplicated keys and for `WRITER_INSTANCE=True` together with `SOFTECH_READ_ONLY=True`.
- Use one node per session: `SOFTECH_TEST_SERVER_NAME` must be the `@@servername` of the node the
  session talks to (HQ test or branch test; see B3 step 5).
- `SOFTECH_TEST_SERVER_NAME` empty means every capture refuses. `SOFTECH_CAPTURE_DIR` empty means
  capture refuses (the directory is created if missing; keep it outside the repo).
- `SOFTECH_READ_ONLY` defaults to True unless the machine is the writer instance
  (`WRITER_INSTANCE`). It is also forced True when tests run.
- Keep `SOFTECH_TEST_HOST` unset (empty) in any `.env` that is not the test one.
- Capture files contain row data from the test copy (including Arabic names). Keep
  `SOFTECH_CAPTURE_DIR` off OneDrive and off the repo, and do not paste them into chat.

You should see after editing: `python manage.py check` passes, and `softech_capture begin` (step 3
below) connects to the test server and not elsewhere.

## Part E. Session routine (one case)

Do this for each case. Use a short, filesystem-safe case name `<case>` (letters, digits, `_ . -`;
must not start with `.`).

1. **Restore scratch.** In `isql` as `sa`, load `<scratch-baseline-dump>` into the scratch database and
   bring it online. You should see: load completes, `online database` succeeds, and
   `select @@servername` is `<test-server-name>`.
2. Confirm the `.env` of Part D is the one in use and `SOFTECH_READ_ONLY=True`.
3. **Begin the native capture.**
   ```
   python manage.py softech_capture begin <case>-native --spec <spec.json> --param <k>=<v>
   ```
   Flags (from the command's parser): positional `action` (`begin` or `end`) and `name`; `--spec`
   (path to a capture spec JSON; default is the bundled `capture_specs/generic.json`); `--branch`
   (a SOFTECH branch id, to capture on a branch node instead of HQ); `--param k=v` (repeatable, fills
   spec parameters). You should see: `before snapshot saved: <capture-dir>/<case>-native.before.json`.
   If you see the refusal about the test server, stop: the name or the address in Part D is wrong.
4. **Key the case in SOFTECH.** The agreed staff member keys the case in the SOFTECH client from
   Part C, against the scratch copy, nothing else at the same time. Write down the document numbers
   they produce. You should see: the document saved in SOFTECH as normal.
5. **End the capture.**
   ```
   python manage.py softech_capture end <case>-native
   ```
   (`end` reuses the spec, params and branch saved by `begin`.) You should see:
   `capture written: <capture-dir>/<case>-native.json`.
6. **Restore scratch again** (same as step 1). This gives our writer the same starting point the
   native case had.
7. Run `softech_capture begin <case>-ours` with the same `--spec` / `--param` / `--branch`.
8. **Run our writer** for the same case, in the test `.env` only.
   - **Dry run first, with `SOFTECH_READ_ONLY=True`** and the writer flag still OFF. Writers default
     to a dry-run plan when their flag is off (for example the POS `/push` returns a plan only).
     There is no single dry-run command for all writers; use the writer's own documented one.
   - **Real run:** set all three, by editing the existing lines: `WRITER_INSTANCE=True`, the
     writer's own flag (for example `POS_WRITER_ENABLED=True`) and `SOFTECH_READ_ONLY=False`. Restart
     the process that runs the writer. You should see the writer startup log list that flag as ON.
   - **Never set `WRITER_INSTANCE=True` on a live box**, and never run this step against anything
     but the scratch instance.
9. `python manage.py softech_capture end <case>-ours` (You should see `capture written: ...<case>-ours.json`).
   `end` only reads (it takes a snapshot and writes a file), so running it while
   `SOFTECH_READ_ONLY=False` is harmless.
10. **Switch back together:** set `SOFTECH_READ_ONLY=True`, `WRITER_INSTANCE=False` (or remove the
    line) and the writer flag OFF, and confirm in the `.env`. Then discard the scratch database (the
    next session restores it fresh).
11. **Golden check.**
    ```
    python manage.py softech_golden_check <capture-dir>/<case>-native.json <capture-dir>/<case>-ours.json \
        --allowed <table>.<column> --renumber <table>.<column>
    ```
    Flags: two positional files (native first, ours second); `--allowed table.column` (repeatable)
    adds a column whose difference is expected; `--renumber table.column` (repeatable) names a
    column holding a document number or identity that is allocated fresh each run, so the two runs
    are compared by pattern, not by the literal number. `trans_time` and `table_dumped` are always
    allowed. `table.column` is case-insensitive.
    You should see: `golden check passed: no mismatches`. A mismatch prints one line per difference
    (table, kind, column, key, native value, our value) and the command exits with an error. A
    `WARNING: both captures contain no changes (vacuous pass)` line means nothing was recorded, so the
    check proved nothing: re-check the spec and the case.
12. File the outcome (pass, or each mismatch and its explanation) in the rule's entry in
    `docs/softech-rulebook/`, and promote the rule's confidence to **T** only when the golden check
    passes. Keep `<case>-native.json` as the evidence.

Worked example (a purchase, using placeholders):
```
python manage.py softech_capture begin buy01-native --spec <capture-specs>/purchase.json --param docno=<doc-no>
# ... staff keys the purchase in SOFTECH on the scratch copy ...
python manage.py softech_capture end buy01-native
# restore scratch, then:
python manage.py softech_capture begin buy01-ours --spec <capture-specs>/purchase.json --param docno=<doc-no>
# ... run our writer (test .env, SOFTECH_READ_ONLY=False) ...
python manage.py softech_capture end buy01-ours
python manage.py softech_golden_check <capture-dir>/buy01-native.json <capture-dir>/buy01-ours.json \
    --renumber stktransm.docno --renumber stktrans.docno
```
(The `--param` names and the `--renumber` columns depend on the spec for that case; the table and
column names above are illustrative.)

## Part F. Routine upkeep

- When a newer HQ dump is wanted: repeat B1 and B2 to refresh the reference copy and the scratch
  baseline dump; delete the old baseline.
- Windows/SQL patches and ASE restarts are done by the admin; the box stays off the internet.
- Record every session (date, who keyed, case name, result) in a simple log kept next to the capture
  folder.
- If anything in this runbook cannot be done as written (for example the dump will not load),
  stop and tell the owner; do not improvise on a live server.
