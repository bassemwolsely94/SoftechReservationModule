"""
apps/offers/channel_a.py — flat-rate offer → item posdiscp (Channel A).

For a FLAT-RATE percent offer (a plain "these items are X% off"), resolve its
target items via the flexible selector and compute the posdiscp change each item
needs. This is the only offer shape that maps to posdiscp, because posdiscp is
UNCONDITIONAL (it discounts every unit of that item on every cashier sale) —
buy-X-get-Y conditions stay on the indirect POS (Channel C).

This module is a PLANNER (dry-run, PG-only): it reads the synced `Item.pos_discp`
mirror and returns the diff. The LIVE write (reuse `discount_approvals` items-UPDATE
→ SSB9 replication) is a SEPARATE gated step (A2), guarded by
POS_OFFERS_POSDISCP_WRITE_ENABLED + owner sign-off + a readback. Nothing here
writes to SOFTECH.

OFF-4 (SOFTECH logic audit 2026-12-16): posdiscp has no end date, so the offer's own revert matters.
  • the write reads the LIVE posdiscp first and updates only while SOFTECH still holds it
    (compare-and-set); that live value is stored as PosdiscpChange.previous_posdiscp;
  • an item with an active native type-2 special offer (Channel B percent, specialoffers) is
    skipped — the cashier would give both discounts;
  • revert_posdiscp() puts the stored previous value back, only where SOFTECH still holds the value
    we wrote, behind POS_OFFERS_POSDISCP_WRITE_ENABLED + OFFERS_POSDISCP_REVERT_ENABLED.
"""
from decimal import Decimal

from django.conf import settings
from config.writers import writer_allowed

from .targeting import resolve_offer_items


def write_enabled():
    return writer_allowed('POS_OFFERS_POSDISCP_WRITE_ENABLED')


def is_channel_a_eligible(offer):
    """
    Only a FLAT-RATE percent offer maps to posdiscp. Fixed-amount can't (posdiscp
    is a %); conditional types (bxgy/gift/bundle/mix_match/spend) need the POS.
    """
    if offer.offer_type != 'percent':
        return False, 'نوع العرض لا يُطبَّق عبر posdiscp (فقط النسبة المئوية الثابتة)'
    v = Decimal(str(offer.value or 0))
    if v <= 0 or v > 100:
        return False, 'نسبة غير صالحة (0 < value ≤ 100)'
    return True, ''


def plan_posdiscp(offer, *, branch_id=None):
    """
    Dry-run: the exact posdiscp changes this flat-rate offer implies. Reads the PG
    mirror only; writes nothing. Returns {eligible, target, changes[], summary}.
    """
    ok, why = is_channel_a_eligible(offer)
    if not ok:
        return {'eligible': False, 'reason': why, 'changes': [], 'summary': {}}

    new_pct = Decimal(str(offer.value)).quantize(Decimal('0.01'))
    items = (resolve_offer_items(offer, branch_id=branch_id)
             .only('id', 'softech_id', 'name', 'pos_discp'))

    changes, unchanged = [], 0
    for it in items.iterator(chunk_size=2000):
        current = Decimal(str(it.pos_discp or 0)).quantize(Decimal('0.01'))
        if current == new_pct:
            unchanged += 1
            continue
        changes.append({
            'item_id': it.id, 'softech_id': it.softech_id, 'name': it.name,
            'current_posdiscp': float(current), 'new_posdiscp': float(new_pct),
            'delta': float(new_pct - current),
        })

    return {
        'eligible': True,
        'offer_id': offer.id, 'offer_name': offer.name_ar or offer.name,
        'target_percent': float(new_pct),
        'require_stock': offer.require_stock,
        'changes': changes,
        'summary': {'to_change': len(changes), 'unchanged': unchanged,
                    'total_targeted': len(changes) + unchanged},
    }


def revert_enabled():
    return write_enabled() and writer_allowed('OFFERS_POSDISCP_REVERT_ENABLED')


def revert_plan(offer, *, restore_to=Decimal('0'), branch_id=None):
    """Dry-run of restoring posdiscp (e.g. offer ended). When this offer has stored changes
    (OFF-4) the plan restores each item's stored PREVIOUS value; otherwise (legacy, nothing stored)
    it shows `restore_to` for every targeted item."""
    from .models import PosdiscpChange
    stored = list(PosdiscpChange.objects.filter(offer=offer, reverted_at__isnull=True)
                  .order_by('applied_at'))
    if stored:
        changes = [{'change_id': c.id, 'item_id': c.item_id, 'softech_id': c.softech_id,
                    'current_posdiscp': float(c.applied_posdiscp),
                    'new_posdiscp': float(c.previous_posdiscp), 'source': 'stored_previous'}
                   for c in stored]
        return {'changes': changes, 'summary': {'to_change': len(changes)}, 'source': 'stored_previous'}
    items = resolve_offer_items(offer, branch_id=branch_id).only('id', 'softech_id', 'name', 'pos_discp')
    target = Decimal(str(restore_to)).quantize(Decimal('0.01'))
    changes = []
    for it in items.iterator(chunk_size=2000):
        cur = Decimal(str(it.pos_discp or 0)).quantize(Decimal('0.01'))
        if cur != target:
            changes.append({'item_id': it.id, 'softech_id': it.softech_id, 'name': it.name,
                            'current_posdiscp': float(cur), 'new_posdiscp': float(target)})
    return {'changes': changes, 'summary': {'to_change': len(changes)}, 'source': 'restore_to'}


def _actor_usercode(actor):
    """The author's SOFTECH usercode (stamped on items.usercode). None if unlinked."""
    uc = (getattr(actor, 'softech_user_id', '') or '').strip()
    return uc or None


def apply_posdiscp(offer, *, actor=None, commit=False, confirm=False):
    """
    A2 — the LIVE Channel-A write, GATED four ways so it can never fire by accident:
      1. settings.POS_OFFERS_POSDISCP_WRITE_ENABLED (default False)
      2. commit=True (caller intent)
      3. confirm=True (anti-fat-finger token from the UI)
      4. the actor has a linked SOFTECH usercode (author stamp)
    Without all four it returns the dry-run plan and writes NOTHING. The write itself
    mirrors discount_approvals.alignment: UPDATE items.posdiscp + usercode +
    itemlastupdate=GETDATE() → SSB9 replicates HQ→branches, read-back verified per
    item, PG mirror updated only on a verified write.
    """
    plan = plan_posdiscp(offer)
    if not plan['eligible']:
        return {'applied': False, 'plan': plan}
    if not (commit and write_enabled()):
        return {'applied': False, 'enabled': write_enabled(), 'plan': plan,
                'detail': 'تخطيط فقط — كتابة posdiscp إلى سوفتك مُقيَّدة بمفتاح.'}
    if not confirm:
        return {'applied': False, 'requires_confirm': True, 'plan': plan}
    usercode = _actor_usercode(actor)
    if not usercode:
        return {'applied': False, 'error': 'no_softech_user', 'plan': plan,
                'detail': 'يجب ربط رقم المستخدم في سوفتك بحسابك أولاً.'}

    results = _write_posdiscp(plan['changes'], usercode)
    written = sum(1 for r in results if r.get('ok'))
    landed = {r['softech_id'] for r in results if r.get('ok')}
    _record_changes(offer, plan['changes'], results, usercode, actor)
    if landed:                                             # who / old → new posdiscp (Batch 2, P-16)
        from core.softech_audit import audit_softech_write
        audit_softech_write('softech_posdiscp_written', actor=actor, obj=offer,
                            before={c['softech_id']: c['current_posdiscp'] for c in plan['changes']
                                    if c['softech_id'] in landed},
                            after={c['softech_id']: c['new_posdiscp'] for c in plan['changes']
                                   if c['softech_id'] in landed},
                            usercode=usercode, failed=len(results) - written)
    return {'applied': True, 'written': written, 'total': len(results),
            'results': results[:500], 'offer_id': offer.id}


def _record_changes(offer, changes, results, usercode, actor):
    """OFF-4: keep SOFTECH's value from just before our write, per landed item (PG only). An item
    this offer already holds (unreverted) keeps its FIRST previous value."""
    from .models import PosdiscpChange
    by_code = {c['softech_id']: c for c in changes}
    for r in results:
        if not r.get('ok') or r.get('previous') is None:
            continue
        c = by_code.get(r['softech_id'], {})
        held = PosdiscpChange.objects.filter(offer=offer, softech_id=r['softech_id'],
                                             reverted_at__isnull=True).first()
        if held:
            held.applied_posdiscp = Decimal(str(r['posdiscp'])).quantize(Decimal('0.01'))
            held.save(update_fields=['applied_posdiscp'])
            continue
        PosdiscpChange.objects.create(
            offer=offer, item_id=c.get('item_id'), softech_id=r['softech_id'],
            previous_posdiscp=Decimal(str(r['previous'])).quantize(Decimal('0.01')),
            applied_posdiscp=Decimal(str(r['posdiscp'])).quantize(Decimal('0.01')),
            usercode=str(usercode), applied_by=actor if getattr(actor, 'pk', None) else None)


_TOL = 0.005
_CHUNK = 200


def _channel_b_items(cur, codes):
    """Item codes holding a native type-2 (special-discount %) offer that has not finished yet
    (read-only). Such an item gets that discount at the cashier already (OFF-4)."""
    found = set()
    for i in range(0, len(codes), _CHUNK):
        chunk = codes[i:i + _CHUNK]
        marks = ','.join('?' for _ in chunk)
        cur.execute('SELECT specialoffer_itemcode FROM SOFTECHDB9.dbo.specialoffers '  # nosec B608 - only ? placeholders are interpolated; item codes are parameters
                    'WHERE specialoffertype = 2 AND specialoffer_finishdate >= GETDATE() '
                    f'AND specialoffer_itemcode IN ({marks})', chunk)
        found.update(str(r[0] or '').strip() for r in cur.fetchall())
    return found


def _write_posdiscp(changes, usercode):
    """
    Live SOFTECH write of items.posdiscp (HQ → SSB9 replicates). Read-back verified;
    PG Item.pos_discp updated only when SOFTECH confirms. Called ONLY from
    apply_posdiscp after all four gates pass — never at import/eval time.

    OFF-4: per item, the live posdiscp is read first and returned as 'previous'; the UPDATE only
    lands while SOFTECH still holds that value (compare-and-set). Items with an active native
    type-2 special offer are skipped ('in_channel_b').
    """
    from config.sybase import get_sybase_connection
    from apps.catalog.models import Item

    results = []
    conn = get_sybase_connection()
    cur = conn.cursor()
    try:
        in_b = _channel_b_items(cur, [c['softech_id'] for c in changes])
        for c in changes:
            code = c['softech_id']
            new = float(c['new_posdiscp'])
            if code in in_b:
                results.append({'softech_id': code, 'ok': False, 'error': 'in_channel_b'})
                continue
            try:
                cur.execute('SELECT posdiscp FROM SOFTECHDB9.dbo.items WHERE itemcode = ?', [code])
                live = cur.fetchone()
                if not live:
                    results.append({'softech_id': code, 'ok': False, 'error': 'not_found'})
                    continue
                previous = float(live[0] or 0)
                cur.execute(
                    'UPDATE SOFTECHDB9.dbo.items SET posdiscp = ?, usercode = ?, '
                    'itemlastupdate = GETDATE() WHERE itemcode = ? AND ABS(ISNULL(posdiscp, 0) - ?) < 0.005',
                    [new, str(usercode), code, previous])
                cur.execute('SELECT posdiscp FROM SOFTECHDB9.dbo.items WHERE itemcode = ?', [code])
                row = cur.fetchone()
                ok = bool(row) and abs(float(row[0] or 0) - new) < _TOL
                if ok:
                    Item.objects.filter(id=c['item_id']).update(pos_discp=new)
                results.append({'softech_id': code, 'ok': ok, 'previous': previous,
                                'posdiscp': new, **({} if ok else {'error': 'readback mismatch'})})
            except Exception as e:   # per-item isolation — one failure doesn't abort the batch
                results.append({'softech_id': code, 'ok': False, 'error': str(e)[:200]})
        conn.commit()
    finally:
        try:
            conn.close()
        except Exception:
            pass
    return results


def revert_posdiscp(offer, *, actor=None, commit=False, confirm=False):
    """
    OFF-4 real revert: put back each item's stored previous posdiscp. Gated like the apply —
    POS_OFFERS_POSDISCP_WRITE_ENABLED and OFFERS_POSDISCP_REVERT_ENABLED, commit, confirm, a linked
    SOFTECH usercode — otherwise only the dry-run plan is returned.
    """
    plan = revert_plan(offer)
    if plan.get('source') != 'stored_previous':
        return {'applied': False, 'plan': plan, 'error': 'nothing_stored',
                'detail': 'لا توجد قيم posdiscp سابقة محفوظة لهذا العرض — لا شيء يُرجَع.'}
    if not (commit and revert_enabled()):
        return {'applied': False, 'enabled': revert_enabled(), 'plan': plan,
                'detail': 'تخطيط فقط — إرجاع posdiscp إلى سوفتك مُقيَّد بمفتاح.'}
    if not confirm:
        return {'applied': False, 'requires_confirm': True, 'plan': plan}
    usercode = _actor_usercode(actor)
    if not usercode:
        return {'applied': False, 'error': 'no_softech_user', 'plan': plan,
                'detail': 'يجب ربط رقم المستخدم في سوفتك بحسابك أولاً.'}

    from django.utils import timezone
    from .models import PosdiscpChange
    rows = list(PosdiscpChange.objects.filter(offer=offer, reverted_at__isnull=True))
    results = _write_posdiscp_revert(rows, usercode)
    done = {r['change_id']: r for r in results}
    now = timezone.now()
    for row in rows:
        r = done.get(row.id, {})
        row.revert_result = (('ok' if r.get('ok') else r.get('error') or 'failed'))[:60]
        fields = ['revert_result']
        if r.get('ok'):
            row.reverted_at, row.reverted_by = now, actor if getattr(actor, 'pk', None) else None
            fields += ['reverted_at', 'reverted_by']
        row.save(update_fields=fields)
    ok_rows = [row for row in rows if done.get(row.id, {}).get('ok')]
    if ok_rows:
        from core.softech_audit import audit_softech_write
        audit_softech_write('softech_posdiscp_reverted', actor=actor, obj=offer,
                            before={r.softech_id: float(r.applied_posdiscp) for r in ok_rows},
                            after={r.softech_id: float(r.previous_posdiscp) for r in ok_rows},
                            usercode=usercode, failed=len(rows) - len(ok_rows))
    return {'applied': True, 'written': len(ok_rows), 'total': len(rows),
            'results': results[:500], 'offer_id': offer.id}


def _write_posdiscp_revert(rows, usercode):
    """
    Live SOFTECH write: items.posdiscp back to the stored previous value, ONLY where SOFTECH still
    holds the value we wrote (compare-and-set) — a value changed since (native edit, another offer)
    is left alone and reported 'changed_since'. Read-back verified; PG mirror updated on success.
    Called ONLY from revert_posdiscp after every gate passed.
    """
    from config.sybase import get_sybase_connection
    from apps.catalog.models import Item

    results = []
    conn = get_sybase_connection()
    cur = conn.cursor()
    try:
        for row in rows:
            code, prev, ours = row.softech_id, float(row.previous_posdiscp), float(row.applied_posdiscp)
            try:
                cur.execute('SELECT posdiscp FROM SOFTECHDB9.dbo.items WHERE itemcode = ?', [code])
                live = cur.fetchone()
                if not live:
                    results.append({'change_id': row.id, 'softech_id': code, 'ok': False, 'error': 'not_found'})
                    continue
                now = float(live[0] or 0)
                if abs(now - prev) < _TOL:                 # already back (a retry after a lost reply)
                    results.append({'change_id': row.id, 'softech_id': code, 'ok': True,
                                    'posdiscp': prev, 'already': True})
                    continue
                if abs(now - ours) >= _TOL:
                    results.append({'change_id': row.id, 'softech_id': code, 'ok': False,
                                    'error': 'changed_since', 'softech_now': now})
                    continue
                cur.execute(
                    'UPDATE SOFTECHDB9.dbo.items SET posdiscp = ?, usercode = ?, '
                    'itemlastupdate = GETDATE() WHERE itemcode = ? AND ABS(ISNULL(posdiscp, 0) - ?) < 0.005',
                    [prev, str(usercode), code, ours])
                cur.execute('SELECT posdiscp FROM SOFTECHDB9.dbo.items WHERE itemcode = ?', [code])
                back = cur.fetchone()
                ok = bool(back) and abs(float(back[0] or 0) - prev) < _TOL
                if ok and row.item_id:
                    Item.objects.filter(id=row.item_id).update(pos_discp=prev)
                results.append({'change_id': row.id, 'softech_id': code, 'ok': ok, 'posdiscp': prev,
                                **({} if ok else {'error': 'readback mismatch'})})
            except Exception as e:   # per-item isolation
                results.append({'change_id': row.id, 'softech_id': code, 'ok': False, 'error': str(e)[:200]})
        conn.commit()
    finally:
        try:
            conn.close()
        except Exception:
            pass
    return results
