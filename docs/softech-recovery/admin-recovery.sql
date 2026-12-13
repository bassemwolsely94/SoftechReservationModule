/* ============================================================================
   SOFTECH Smart Business — ADMIN RECOVERY SCRIPT  (Sybase ASE 12.5, SOFTECHDB9)
   Prepared 2026-12-13.  Status: PREPARED, NOT RUN.
   ----------------------------------------------------------------------------
   PURPOSE
     Restore administrator login when admin accounts have been DISABLED
     (users.user_nomore = '1').  It re-enables one chosen admin account so the
     owner can log in with that account's EXISTING password.

   WHAT THIS SCRIPT DOES NOT DO (on purpose)
     * It does NOT set, reset, blank, or write any password or password hash.
       SOFTECH stores salted hashes (users.userpassword); the hashing scheme
       lives in the PowerBuilder source, which we do not yet have.  Writing a
       hash by hand would either fail to validate or corrupt the account.
       => If every admin PASSWORD is lost (not just disabled), this script
          cannot help.  Reset the password from inside the app, or wait for
          the recovered source.  Do NOT copy a hash between users: the salt is
          per-user, so a copied hash will not validate.
     * It does NOT create a new admin account (new accounts also need a valid
       password hash).
     * It does NOT touch licensing, branches, or any other table.

   HARD RULES
     1. TEST COPY FIRST.  Run against a restored copy of SOFTECHDB9 on a test
        server.  Prove you can log in there before going near production.
     2. PRODUCTION ONLY AFTER A FRESH FULL BACKUP, and only if the test run
        worked.  Pharmacy must be quiet.
     3. The script refuses to run until you confirm two things by hand below
        (@I_HAVE_A_BACKUP and @I_KNOW_THIS_ACCOUNTS_PASSWORD).  This is to stop
        it being pasted into the wrong window by accident.
     4. It wraps the change in a transaction and PRINTS a before/after.  You
        COMMIT only after you have read the output.  Default is ROLLBACK.
   ============================================================================ */

use SOFTECHDB9
go

/* ----------------------------------------------------------------------------
   STEP 0 — SAFETY GATE.  Edit these three lines, then run the whole script.
   ---------------------------------------------------------------------------- */
declare @I_HAVE_A_BACKUP            varchar(3)   -- set to 'YES' once a fresh backup exists (prod) or it's a test copy
declare @I_KNOW_THIS_ACCOUNTS_PWD   varchar(3)   -- set to 'YES': someone knows the password of @target_usercode
declare @target_usercode            varchar(5)   -- the admin usercode to re-enable (see STEP 1 list)

select @I_HAVE_A_BACKUP          = 'NO'          -- <-- change to 'YES' to proceed
select @I_KNOW_THIS_ACCOUNTS_PWD = 'NO'          -- <-- change to 'YES' to proceed
select @target_usercode          = ''            -- <-- put a usercode here, e.g. '1001'

/* ----------------------------------------------------------------------------
   STEP 1 — DIAGNOSTIC (always safe, read-only).
   Shows every administrator (usergroup = 10) and whether it is enabled.
   user_nomore: '1' = DISABLED ; '0' or '' = ENABLED.
   Pick a @target_usercode above from a row you recognise.
   ---------------------------------------------------------------------------- */
print '--- Administrators (usergroup = 10) ---'
select  usercode,
        userid,
        branchcode,
        user_nomore            as disabled_flag,
        case when user_nomore = '1' then 'DISABLED' else 'enabled' end as status,
        datalength(userpassword) as pwd_len,     -- >0 means a hash is present; never printed
        userdate
from    users
where   usergroup = 10
order by status, usercode
go

print '--- Count of currently-ENABLED administrators ---'
select count(*) as enabled_admins
from   users
where  usergroup = 10 and (user_nomore is null or user_nomore <> '1')
go

/* ----------------------------------------------------------------------------
   STEP 2 — RE-ENABLE the chosen admin, inside a transaction you control.
   Re-declare the gate vars (a new batch starts after each `go`), set them to
   the SAME values you used above, then run this batch.
   ---------------------------------------------------------------------------- */
declare @I_HAVE_A_BACKUP            varchar(3)
declare @I_KNOW_THIS_ACCOUNTS_PWD   varchar(3)
declare @target_usercode            varchar(5)
declare @n                          int
declare @active_value               varchar(1)

select @I_HAVE_A_BACKUP          = 'NO'          -- <-- same as STEP 0
select @I_KNOW_THIS_ACCOUNTS_PWD = 'NO'          -- <-- same as STEP 0
select @target_usercode          = ''            -- <-- same as STEP 0

/* refuse unless both confirmations are YES and a target is given */
if @I_HAVE_A_BACKUP <> 'YES' or @I_KNOW_THIS_ACCOUNTS_PWD <> 'YES'
begin
    print 'REFUSED: set @I_HAVE_A_BACKUP and @I_KNOW_THIS_ACCOUNTS_PWD to ''YES'' first.'
    return
end
if @target_usercode = '' or @target_usercode is null
begin
    print 'REFUSED: set @target_usercode to an admin usercode from the STEP 1 list.'
    return
end

/* the target must exist and be an administrator */
if not exists (select 1 from users where usercode = @target_usercode and usergroup = 10)
begin
    print 'REFUSED: that usercode is not an administrator (usergroup = 10).'
    return
end

/* match the "enabled" value the other working admins use (usually '0') */
select @active_value = '0'
if exists (select 1 from users
           where usergroup = 10 and (user_nomore is null or user_nomore <> '1')
             and user_nomore = '')
    select @active_value = ''

begin tran admin_recover

    print '--- BEFORE ---'
    select usercode, userid, user_nomore from users where usercode = @target_usercode

    update users
       set user_nomore = @active_value
     where usercode = @target_usercode
       and usergroup = 10
    select @n = @@rowcount

    print '--- AFTER ---'
    select usercode, userid, user_nomore from users where usercode = @target_usercode
    select @n as rows_changed   -- must be exactly 1

    /* ----------------------------------------------------------------------
       REVIEW the three results above.
         * rows_changed must be 1.
         * AFTER.user_nomore must no longer be '1'.
       Then run ONE of the next two lines in a new batch:
            commit tran admin_recover      -- keep the change
            rollback tran admin_recover    -- undo (DEFAULT, below)
       ---------------------------------------------------------------------- */
rollback tran admin_recover      -- <-- change to COMMIT only after reviewing output
print 'Rolled back by default. Change the last line to COMMIT to keep the change.'
go

/* ----------------------------------------------------------------------------
   STEP 3 — VERIFY after COMMIT: confirm at least one admin is enabled, then
   log in to the APP as @target_usercode. If login still fails, the issue is
   the PASSWORD, not the enabled flag — see "WHAT THIS SCRIPT DOES NOT DO".
   ---------------------------------------------------------------------------- */
select usercode, userid, user_nomore
from   users
where  usergroup = 10 and (user_nomore is null or user_nomore <> '1')
order by usercode
go
