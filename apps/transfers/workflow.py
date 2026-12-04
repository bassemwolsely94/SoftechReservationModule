"""
apps/transfers/workflow.py — the rules behind prepare / approve / pack of a branch transfer.

Kept out of views.py (already large). No SOFTECH writes; live stock is read only through
isr_fulfillment._live_stock (config/sybase.py). Every function raises ``WorkflowError`` with an
Arabic message that is safe to show to the user.
"""
from decimal import Decimal

from . import stock_view
from .models import TransferLot

CLOSED_STORE = stock_view.CLOSED_STORE
_TOLERANCE = Decimal('0.001')      # strips -> packs rounds to 5 places


class WorkflowError(Exception):
    """A refused step; ``str(exc)`` is the Arabic reason."""


def _code(line):
    return str(line.item.softech_id).strip()


def lot_snapshot(line):
    """Saved lots of one line as plain JSON-safe dicts (for the audit before/after)."""
    return [{'expiry': lt.expiry.isoformat(), 'storecode': lt.storecode, 'batch': lt.batch,
             'qty': str(lt.qty), 'unit': lt.unit,
             'packed_qty': None if lt.packed_qty is None else str(lt.packed_qty)}
            for lt in line.lots.all().order_by('expiry', 'id')]


def _check_balance(send, line, per_key):
    """Every (store, expiry, batch) -> packs must be covered by the current lot balance of the sending
    branch. A quarantine store counts when the lot names it explicitly; closed stores never."""
    from apps.batches.models import StockExpiryBalance
    for (store, expiry, batch), packs in per_key.items():
        have = (StockExpiryBalance.objects
                .filter(branch_code=str(send.softech_branch_id), item_code=_code(line), store_code=store,
                        expiry_date=expiry, batch_no=batch, qty__gt=0)
                .exclude(store_role='closed')
                .values_list('qty', flat=True))
        if sum(have, Decimal('0')) < packs:
            raise WorkflowError(f'رصيد التشغيلة ({batch or "—"}) في المخزن {store} لا يكفي للصنف «{line.item.name}»')


def _saved_lots_hold(send, line):
    """True when the lots already saved on `line` still add up to its quantity and are still in stock."""
    packs_per = stock_view.pack_units(line.item)
    total, per_key = Decimal('0'), {}
    for lt in line.lots.all():
        packs = stock_view.to_packs(lt.qty, lt.unit, packs_per)
        total += packs
        key = (lt.storecode, lt.expiry, lt.batch or '')
        per_key[key] = per_key.get(key, Decimal('0')) + packs
    if abs(total - line.quantity) > _TOLERANCE:
        return False
    try:
        _check_balance(send, line, per_key)
    except WorkflowError:
        return False
    return True


def fill_missing_lots(tr):
    """Nearest-expiry lots for every line that has none. Raises WorkflowError naming the item that
    the sending branch's lots cannot cover. Caller runs this inside a transaction.

    Returns the lines whose saved lots were STALE and got replaced, as
    ``[{'item_id', 'name', 'before', 'after'}]`` (lot snapshots) so the caller can audit the change."""
    send = tr.supplying_branch
    if send is None:
        raise WorkflowError('لا يوجد فرع مصدر للطلب')
    replaced = []
    for line in tr.items.select_related('item').order_by('id'):
        stale_before = None
        if line.lots.exists():
            if _saved_lots_hold(send, line):
                continue
            stale_before = lot_snapshot(line)
            line.lots.all().delete()          # stale (quantity edited / stock gone): re-suggest below
        try:
            lots = stock_view.suggest_lots(send.softech_branch_id, '', _code(line), line.quantity)
        except ValueError:
            raise WorkflowError(f'رصيد التشغيلات في الفرع المصدر لا يغطي كمية الصنف «{line.item.name}»')
        TransferLot.objects.bulk_create([
            TransferLot(line=line, expiry=lt['expiry'], storecode=lt['storecode'], batch=lt['batch'],
                        qty=lt['qty'], unit='pack') for lt in lots])
        if stale_before is not None:
            replaced.append({'item_id': line.item_id, 'name': line.item.name,
                             'before': stale_before, 'after': lot_snapshot(line)})
    return replaced


def save_lots(tr, lines_data):
    """Validate and replace the lots of the given lines. Returns (before, after) per item id.
    Each line's lots must add up to its requested quantity in packs, store 110 is refused, and every
    lot is re-checked against the current lot balance of the sending branch."""
    send = tr.supplying_branch
    if send is None:
        raise WorkflowError('لا يوجد فرع مصدر للطلب')
    lines = {ln.item_id: ln for ln in tr.items.select_related('item')}
    plan = []
    for entry in lines_data:
        line = lines.get(entry['item_id'])
        if line is None:
            raise WorkflowError('صنف غير موجود في الطلب')
        packs_per = stock_view.pack_units(line.item)
        total, per_key, rows = Decimal('0'), {}, []
        for lot in entry['lots']:
            if str(lot['storecode']).strip() == CLOSED_STORE:
                raise WorkflowError(f'المخزن {CLOSED_STORE} مغلق — لا تُؤخذ منه تشغيلات («{line.item.name}»)')
            packs = stock_view.to_packs(lot['qty'], lot['unit'], packs_per)
            total += packs
            key = (str(lot['storecode']).strip(), lot['expiry'], lot.get('batch') or '')
            per_key[key] = per_key.get(key, Decimal('0')) + packs
            rows.append(TransferLot(line=line, expiry=lot['expiry'], storecode=key[0], batch=key[2],
                                    qty=lot['qty'], unit=lot['unit']))
        if abs(total - line.quantity) > _TOLERANCE:
            raise WorkflowError(f'مجموع تشغيلات «{line.item.name}» ({total}) لا يساوي الكمية المطلوبة ({line.quantity})')
        _check_balance(send, line, per_key)
        plan.append((line, rows))
    before, after = {}, {}
    for line, rows in plan:
        before[str(line.item_id)] = lot_snapshot(line)
        line.lots.all().delete()
        TransferLot.objects.bulk_create(rows)
        after[str(line.item_id)] = lot_snapshot(line)
    return before, after


def check_live_stock(tr, wanted):
    """Re-check the sending branch's live stock for every line. `wanted` = {item_id: packs}.
    Raises WorkflowError naming the first short item (or when the balance cannot be read)."""
    from apps.purchasing import isr_fulfillment
    send = tr.supplying_branch
    lines = [ln for ln in tr.items.select_related('item').order_by('id') if wanted.get(ln.item_id, 0) > 0]
    if not lines:
        return
    codes = sorted({_code(ln) for ln in lines})
    stock, _down, _fallback = isr_fulfillment._live_stock([send], codes)
    branch_stock = stock.get(send.softech_branch_id)
    if branch_stock is None:
        raise WorkflowError('تعذّر التحقق من رصيد الفرع المصدر الآن — أعد المحاولة')
    for ln in lines:
        if Decimal(str(branch_stock.get(_code(ln), 0))) < Decimal(str(wanted[ln.item_id])):
            raise WorkflowError(f'رصيد «{ln.item.name}» في الفرع المصدر أقل من الكمية المعتمدة')


def scale_lots(line, packed):
    """Lower the lots' packed_qty to `packed` packs, keeping the oldest lots (nearest expiry first)."""
    left = Decimal(str(packed))
    packs_per = stock_view.pack_units(line.item)
    for lt in line.lots.order_by('expiry', 'id'):
        have = stock_view.to_packs(lt.qty, lt.unit, packs_per)
        take = min(have, left)
        lt.packed_qty = take
        lt.save(update_fields=['packed_qty'])
        left -= take
