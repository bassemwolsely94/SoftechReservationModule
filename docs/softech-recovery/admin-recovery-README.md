# Admin recovery — how to use `admin-recovery.sql`

Prepared 2026-12-13. The script is **prepared, not run.** Keep it with the handover docs.

## When this helps
Use it when **administrator accounts have been disabled** and you need to get back in. In SOFTECH,
a disabled user has `users.user_nomore = '1'`. The script re-enables one admin account you choose,
so you can log in with **that account's existing password**.

## When this does NOT help
- **If the admin passwords are forgotten** (the accounts are enabled, you just can't sign in):
  this script cannot reset a password. SOFTECH stores salted password hashes, and the hashing
  method is in the PowerBuilder source we don't have yet. Reset the password from inside the app,
  or wait until the source is recovered. **Never** write a password hash by hand or copy one
  between users — the salt is per-user, so it won't validate.
- It also does not create new admins, and does not touch licensing or branches.

## How to run it (safely)
1. **Restore a test copy** of `SOFTECHDB9` onto a test Sybase server. Do steps 2–5 there first.
2. Open the script in a Sybase query tool (e.g. SQL Advantage / Interactive SQL) connected to the
   **test** database.
3. **STEP 1** — run it; it lists every admin and whether each is `DISABLED` or `enabled`. Pick a
   `usercode` whose password someone actually knows.
4. **STEP 0 and STEP 2** — set the three values the same way in both places:
   - `@I_HAVE_A_BACKUP = 'YES'` (on a test copy this is always fine; on production only after a
     fresh full backup),
   - `@I_KNOW_THIS_ACCOUNTS_PWD = 'YES'`,
   - `@target_usercode = '…'` the account you picked.
   Run STEP 2. It shows **before / after / rows_changed** and then **rolls back by default**.
5. Read the output. If `rows_changed = 1` and the `after` flag is no longer `'1'`, change the last
   line of STEP 2 from `rollback tran admin_recover` to `commit tran admin_recover` and run it
   again to keep the change.
6. **STEP 3** — confirm an admin is enabled, then **log in to the app** as that user.
7. Only once the test login works, repeat on **production** — after a fresh full backup, with the
   pharmacy quiet.

## Safeguards built in
- Refuses to change anything until both confirmation flags are `'YES'` and a target is given.
- Refuses a `usercode` that is not an administrator.
- Wraps the update in a transaction that **rolls back by default**; you commit only after reading
  the before/after.
- Changes exactly one row, and only the `user_nomore` flag — never a password.
