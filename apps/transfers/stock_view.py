"""Read model for the «تجهيز التحويل» screen: live stock at the sending branch, nearest-expiry
lot suggestions and the per-line payload. Read-only — SOFTECH is reached only through
isr_fulfillment._live_stock (config/sybase.py)."""
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Prefetch, Sum
from django.utils import timezone

from apps.transfers.models import TransferLot
from apps.transfers.routes import route_info

CLOSED_STORE = '110'
_Q5 = Decimal('0.00001')
_NOT_ENOUGH = 'الكمية أكبر من رصيد التشغيلات'


def pack_units(item) -> int:
    """Strips per pack (SOFTECH items.packqty); 1 = packs only."""
    return int(item.pack_qty or 1)


def to_packs(qty, unit, packs_per) -> Decimal:
    """Quantity in packs: strips are divided by strips-per-pack, round half-up to 5 places."""
    qty = Decimal(str(qty))
    if unit != 'strip':
        return qty
    return (qty / Decimal(int(packs_per or 1))).quantize(_Q5, rounding=ROUND_HALF_UP)


def _lot_rows(branch_code, codes, storecode='', allow_quarantine=False):
    """{itemcode: [StockExpiryBalance, ...]} nearest expiry first, ONE query for all codes."""
    from apps.batches.models import StockExpiryBalance
    rows = (StockExpiryBalance.objects
            .filter(branch_code=str(branch_code), qty__gt=0,
                    item_code__in=[str(c).strip() for c in codes])
            .exclude(store_code=CLOSED_STORE).exclude(store_role='closed'))
    if storecode:
        rows = rows.filter(store_code=str(storecode))
    if not allow_quarantine:
        rows = rows.exclude(is_quarantine=True)
    out = {}
    for r in rows.order_by('expiry_date', 'id'):
        out.setdefault(r.item_code, []).append(r)
    return out


def _split(rows, qty_packs):
    """Take qty_packs from `rows` (already nearest-expiry first), splitting across lots."""
    out, left = [], Decimal(str(qty_packs))
    for r in rows:
        if left <= 0:
            break
        take = min(left, r.qty)
        out.append({'expiry': r.expiry_date, 'storecode': r.store_code, 'batch': r.batch_no,
                    'qty': take, 'available': r.qty})
        left -= take
    if left > 0:
        raise ValueError(_NOT_ENOUGH)
    return out


def suggest_lots(branch_code, storecode, itemcode, qty_packs, *, allow_quarantine=False):
    """Nearest-expiry lots covering qty_packs, split across lots. `storecode` '' = every store of
    the branch. Store 110 (closed) is never used; quarantine stores only with allow_quarantine."""
    code = str(itemcode).strip()
    rows = _lot_rows(branch_code, [code], storecode, allow_quarantine)
    return _split(rows.get(code, []), qty_packs)


def _receive_rates(branch, codes):
    """Receiving branch's own monthly_avg from the latest successful engine run (0 if none)."""
    from apps.purchasing.models import ItemDemandMetrics
    from apps.purchasing.rate_writer import _latest_run
    run = _latest_run()
    if run is None:
        return {}
    rows = ItemDemandMetrics.objects.filter(run=run, branch=branch, item__softech_id__in=codes)
    return {str(m.item.softech_id).strip(): float(m.monthly_avg or 0)
            for m in rows.select_related('item').only('monthly_avg', 'item__softech_id')}


def _lot_json(lt):
    """One lot in a single JSON-safe shape (saved lots carry a unit; suggestions are packs)."""
    avail = lt.get('available')
    return {'expiry': lt['expiry'].isoformat(), 'storecode': lt['storecode'], 'batch': lt['batch'],
            'qty': str(lt['qty']), 'unit': lt.get('unit') or 'pack',
            'available': None if avail is None else str(avail)}


def _dec(v):
    return None if v is None else str(v)


def transfer_view(tr) -> dict:
    from apps.catalog.models import ItemStock
    from apps.purchasing import isr_fulfillment
    from apps.purchasing.in_transit import by_branch_code

    lines = list(tr.items.select_related('item').order_by('id').prefetch_related(
        Prefetch('lots', queryset=TransferLot.objects.order_by('expiry', 'id'))))
    codes = sorted({str(ln.item.softech_id).strip() for ln in lines})
    send, recv = tr.supplying_branch, tr.requesting_branch
    notes, as_of = [], timezone.localtime().strftime('%Y-%m-%d %H:%M')
    stock = {}
    if send is not None and codes:
        stock, down, fallback = isr_fulfillment._live_stock([send], codes)
        notes += list(down) + isr_fulfillment.fallback_notes(fallback)
        if fallback.get(send.softech_branch_id):
            as_of = fallback[send.softech_branch_id]
    send_stock = stock.get(send.softech_branch_id) if send is not None else None
    recv_stock = {str(r['item__softech_id']).strip(): r['q'] for r in
                  ItemStock.objects.filter(branch=recv, item__softech_id__in=codes)
                  .values('item__softech_id').annotate(q=Sum('quantity_on_hand'))}
    rates = _receive_rates(recv, codes)
    transit = by_branch_code(codes)[0].get(recv.softech_branch_id, {})

    suggestions = _lot_rows(send.softech_branch_id, codes) if send is not None and codes else {}
    out = []
    for ln in lines:
        code = str(ln.item.softech_id).strip()
        want = ln.approved_quantity if ln.approved_quantity is not None else ln.quantity
        saved = list(ln.lots.all())   # prefetched, ordered (expiry, id)
        if saved:
            lots = [{'expiry': lt.expiry, 'storecode': lt.storecode, 'batch': lt.batch,
                     'qty': lt.qty, 'unit': lt.unit} for lt in saved]
        else:
            try:
                lots = _split(suggestions.get(code, []), want) if send else []
            except ValueError:
                lots = []
        out.append({
            'item_id': ln.item_id, 'itemcode': code,
            'name': ln.item.name,
            'quantity': _dec(ln.quantity), 'approved_quantity': _dec(ln.approved_quantity),
            'send_stock': None if send_stock is None else send_stock.get(code, 0),
            'lots': [_lot_json(lt) for lt in lots],
            'receive_stock': float(recv_stock.get(code, 0) or 0),
            'receive_rate': rates.get(code, 0),
            'in_transit': transit.get(code, 0),
            'unit_options': ['pack', 'strip'] if pack_units(ln.item) > 1 else ['pack'],
        })
    route = (route_info(send.softech_branch_id, recv.softech_branch_id) if send is not None
             else {'mode': 'via_hq', 'is_set': False})
    return {'as_of': as_of, 'notes': notes, 'lines': out, 'route': route}
