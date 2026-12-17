/**
 * «📦 الطلبات» — platform orders for the user's branches (server-scoped, phones masked by the API),
 * with a side panel (not a modal) for the selected order: lines + problems + status history and the
 * accept / reject / status buttons. Accepting makes a POS draft on the platform's SOFTECH account;
 * the server decides everything (eligibility, legal moves) and answers with the refreshed order.
 */
import { useCallback, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { marketplaceApi } from '../../api/client'
import SortTh from '../../components/SortTh'
import ColumnOrderReset from '../../components/ColumnOrderReset'
import useColumnOrder from '../../hooks/useColumnOrder'
import useServerSort from '../../hooks/useServerSort'
import useSortableRows from '../../hooks/useSortableRows'
import useGridKeyboard from '../../hooks/useGridKeyboard'
import {
  Pager, PAY_LABEL, STATUS_LABEL, STATUS_STYLE, btnPrimary, btnQuiet, dateTime, errText, inputCls, money,
  qtyText, rowsOf, useChannels, useNotice,
} from './shared'

// The status buttons shown after acceptance. Display only: the server (apps/marketplace/intake.ALLOWED)
// refuses any move that is not allowed. Accept / reject have their own buttons; cancel needs a reason
// (typed inline, no popup) and the server also cancels a POS draft that never reached the cashier.
const NEXT = {
  accepted: ['preparing'],
  preparing: ['ready'],
  ready: ['handed_over'],
  handed_over: ['delivered'],
}
const CANCELLABLE = new Set(['accepted', 'preparing', 'ready'])
const ORDERING = ['created_at', 'status', 'channel', 'branch', 'external_id', 'platform_total', 'customer_name']

const LINE_COLUMNS = [
  { key: 'name', label: 'الصنف', sort: ['name'], td: () => 'px-2 py-1', ltr: true,
    cell: l => <>{l.name || l.external_sku}{l.item_code ? <span className="text-gray-400 text-xs"> · {l.item_code}</span> : null}</> },
  { key: 'qty', label: 'الكمية', sort: ['qty', 'number'], td: () => 'px-2 py-1', cell: l => qtyText(l.qty) },
  { key: 'platform_unit_price', label: 'سعر المنصة', sort: ['platform_unit_price', 'number'], td: () => 'px-2 py-1',
    cell: l => money(l.platform_unit_price) },
  { key: 'problem_label', label: 'المشكلة', sort: ['problem_label'], td: l => `px-2 py-1 ${l.problem ? 'text-red-600' : 'text-gray-400'}`,
    cell: l => (l.problem ? l.problem_label : '—') },
]

const ORDER_COLUMNS = [
  { key: 'created_at', label: 'الوقت', sort: ['created_at', 'date'], td: () => 'px-3 py-2 whitespace-nowrap text-gray-500', cell: r => dateTime(r.created_at) },
  { key: 'external_id', label: 'رقم الطلب', sort: ['external_id'], td: () => 'px-3 py-2 font-medium', ltr: true,
    cell: r => <>{r.external_id}{r.source === 'manual' && <span className="text-[10px] text-gray-400"> · يدوي</span>}</> },
  { key: 'channel', label: 'المنصة', sort: ['channel'], td: () => 'px-3 py-2', cell: r => r.channel_name },
  { key: 'branch', label: 'الفرع', sort: ['branch'], td: () => 'px-3 py-2', cell: r => r.branch_name },
  { key: 'customer_name', label: 'العميل', sort: ['customer_name'], td: () => 'px-3 py-2',
    cell: r => <>{r.customer_name || '—'}<div className="text-xs text-gray-400" dir="ltr">{r.customer_phone}</div></> },
  { key: 'platform_total', label: 'الإجمالي', sort: ['platform_total', 'number'], td: () => 'px-3 py-2',
    cell: r => <>{money(r.platform_total)}<div className="text-xs text-gray-400">{r.line_count} صنف</div></> },
  { key: 'status', label: 'الحالة', sort: ['status'], td: () => 'px-3 py-2',
    cell: r => <><StatusChip status={r.status} label={r.status_label} />{r.needs_review && <span className="ms-1 text-amber-600" title="يحتاج مراجعة">⚠</span>}</> },
]

function StatusChip({ status, label }) {
  return (
    <span className={`text-xs px-2 py-0.5 rounded-full border whitespace-nowrap ${STATUS_STYLE[status] || STATUS_STYLE.cancelled}`}>
      {label || STATUS_LABEL[status] || status}
    </span>
  )
}

function OrderPanel({ id, canCreate, onClose }) {
  const qc = useQueryClient()
  const [noticeBar, toast] = useNotice()
  const [reason, setReason] = useState('')
  const [cancelReason, setCancelReason] = useState('')
  const q = useQuery({ queryKey: ['marketplace', 'order', id], queryFn: () => marketplaceApi.order(id).then(r => r.data) })
  const done = (msg) => (d) => {
    qc.setQueryData(['marketplace', 'order', id], d)
    qc.invalidateQueries({ queryKey: ['marketplace', 'orders'] })
    toast.ok(msg)
  }
  const fail = (e) => {
    toast.error(errText(e))
    qc.invalidateQueries({ queryKey: ['marketplace', 'order', id] })   // accept refreshes line problems
  }
  const accept = useMutation({ mutationFn: () => marketplaceApi.accept(id).then(r => r.data), onSuccess: done('تم القبول — المسودة جاهزة في نقطة البيع'), onError: fail })
  const reject = useMutation({
    mutationFn: () => marketplaceApi.reject(id, reason).then(r => r.data),
    onSuccess: (d) => { setReason(''); done('تم الرفض')(d) }, onError: fail,
  })
  const move = useMutation({ mutationFn: (to) => marketplaceApi.setStatus(id, to).then(r => r.data), onSuccess: done('تم تحديث الحالة'), onError: fail })
  const cancel = useMutation({
    mutationFn: () => marketplaceApi.setStatus(id, 'cancelled', cancelReason.trim()).then(r => r.data),
    onSuccess: (d) => {
      setCancelReason('')
      done(d.needs_review ? 'أُلغي الطلب — المسودة كانت عند الكاشير، راجعها في نقطة البيع' : 'أُلغي الطلب')(d)
    },
    onError: fail,
  })
  const busy = accept.isPending || reject.isPending || move.isPending || cancel.isPending
  const o = q.data
  const lines = useSortableRows(o?.lines || [], { persistKey: 'mp-order-lines' })
  const lco = useColumnOrder('marketplace.orders.lines', LINE_COLUMNS)

  return (
    <aside className="bg-white rounded-xl border p-3 space-y-3 lg:sticky lg:top-4" data-tour="marketplace-order-panel">
      <div className="flex items-center gap-2">
        <h3 className="font-bold text-gray-900">طلب {o?.external_id || '…'}</h3>
        {o && <StatusChip status={o.status} label={o.status_label} />}
        <button onClick={onClose} className="ms-auto text-gray-400 hover:text-gray-700 text-sm" aria-label="إغلاق">✕</button>
      </div>
      {q.isLoading && <div className="text-sm text-gray-400">جاري التحميل…</div>}
      {q.isError && <div className="text-sm text-red-600">{errText(q.error)}</div>}
      {o && <>
        <dl className="grid grid-cols-2 gap-x-3 gap-y-1 text-sm">
          <dt className="text-gray-500">المنصة</dt><dd>{o.channel_name}</dd>
          <dt className="text-gray-500">الفرع</dt><dd>{o.branch_name}</dd>
          <dt className="text-gray-500">العميل</dt><dd>{o.customer_name || '—'}</dd>
          <dt className="text-gray-500">الهاتف</dt><dd dir="ltr" className="text-end">{o.customer_phone || '—'}</dd>
          <dt className="text-gray-500">الدفع</dt><dd>{PAY_LABEL[o.payment_mode] || o.payment_mode}</dd>
          <dt className="text-gray-500">إجمالي المنصة</dt><dd>{money(o.platform_total)}</dd>
          {o.delivery_address && <><dt className="text-gray-500">العنوان</dt><dd>{o.delivery_address}</dd></>}
          {o.reject_reason && <><dt className="text-gray-500">سبب الرفض</dt><dd>{o.reject_reason}</dd></>}
        </dl>

        {o.pos_order && (
          <div className="rounded-lg bg-blue-50 text-blue-800 text-sm px-3 py-2">
            مسودة نقطة البيع رقم {o.pos_order.id} ({o.pos_order.status_label || o.pos_order.status}) على حساب المنصة —{' '}
            <Link to="/pos" className="underline font-medium">افتح نقطة البيع</Link> وأرسلها للكاشير من زر 🛵 «طلبات المنصات».
          </div>
        )}

        {o.needs_review && (
          <div className="rounded-lg bg-amber-50 text-amber-800 text-sm px-3 py-2">⚠ يحتاج مراجعة — راجع سجل الحالات.</div>
        )}

        {o.problems?.length > 0 && (
          <ul className="rounded-lg bg-red-50 text-red-700 text-sm px-3 py-2 space-y-0.5">
            {o.problems.map(p => <li key={p.line}>⚠ {p.name}: {p.label}</li>)}
          </ul>
        )}

        <ColumnOrderReset isCustom={lco.isCustom} reset={lco.reset} />
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-gray-500 text-xs">
              <tr>
                {lco.ordered.map(c => (
                  <SortTh key={c.key} {...lines.headerProps(...c.sort)} className="text-start px-2 py-1"
                          colProps={lco.colProps(c.key)} dropTarget={lco.dropTarget}>{c.label}</SortTh>
                ))}
              </tr>
            </thead>
            <tbody>
              {lines.sorted.map(l => (
                <tr key={l.id} className="border-t">
                  {lco.ordered.map(c => <td key={c.key} className={c.td(l)} dir={c.ltr ? 'ltr' : undefined}>{c.cell(l)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {noticeBar}
        {canCreate && (
          <div className="space-y-2" data-tour="marketplace-order-actions">
            {o.status === 'received' && <>
              <button disabled={busy} onClick={() => accept.mutate()} className={`${btnPrimary} w-full`}>✓ قبول (مسودة في نقطة البيع)</button>
              <div className="flex gap-2">
                <input value={reason} onChange={e => setReason(e.target.value)} placeholder="سبب الرفض"
                  onKeyDown={e => { if (e.key === 'Enter' && reason.trim()) reject.mutate() }}
                  className={`${inputCls} flex-1`} />
                <button disabled={busy || !reason.trim()} onClick={() => reject.mutate()} className={btnQuiet}>رفض</button>
              </div>
            </>}
            {(NEXT[o.status] || []).length > 0 && (
              <div className="flex flex-wrap gap-2">
                {NEXT[o.status].map(to => (
                  <button key={to} disabled={busy} onClick={() => move.mutate(to)} className={btnQuiet}>
                    ← {STATUS_LABEL[to]}
                  </button>
                ))}
              </div>
            )}
            {CANCELLABLE.has(o.status) && (
              <div className="flex gap-2">
                <input value={cancelReason} onChange={e => setCancelReason(e.target.value)} placeholder="سبب الإلغاء"
                  onKeyDown={e => { if (e.key === 'Enter' && cancelReason.trim() && !busy) cancel.mutate() }}
                  className={`${inputCls} flex-1`} />
                <button disabled={busy || !cancelReason.trim()} onClick={() => cancel.mutate()}
                  className={`${btnQuiet} text-red-600`}>إلغاء الطلب</button>
              </div>
            )}
          </div>
        )}

        <div>
          <div className="text-xs text-gray-500 mb-1">سجل الحالات</div>
          <ol className="text-xs space-y-1">
            {(o.events || []).map(ev => (
              <li key={ev.id} className="flex gap-2">
                <span className="text-gray-400 whitespace-nowrap">{dateTime(ev.at)}</span>
                <span>{ev.from_status ? `${STATUS_LABEL[ev.from_status] || ev.from_status} ← ` : ''}{STATUS_LABEL[ev.to_status] || ev.to_status}</span>
                {ev.by_name && <span className="text-gray-500">· {ev.by_name}</span>}
                {ev.note && <span className="text-gray-500">· {ev.note}</span>}
              </li>
            ))}
          </ol>
        </div>
      </>}
    </aside>
  )
}

export default function OrdersTab({ canCreate }) {
  const channels = useChannels()
  const [status, setStatus] = useState('')
  const [channel, setChannel] = useState('')
  const [page, setPage] = useState(1)
  const [ordering, setOrdering] = useState('-created_at')
  const [openId, setOpenId] = useState(null)
  const sort = useServerSort(ordering, o => { setOrdering(o); setPage(1) }, { allowed: ORDERING, defaultOrdering: '-created_at' })
  const params = { page, ordering: ordering || undefined, status: status || undefined, channel: channel || undefined }
  const q = useQuery({
    queryKey: ['marketplace', 'orders', params],
    queryFn: () => marketplaceApi.orders(params).then(r => r.data),
    refetchInterval: 30 * 1000,
  })
  const rows = rowsOf(q.data)
  const getKey = useCallback(r => r.id, [])
  const kb = useGridKeyboard({ rows, getKey, onConfirm: r => setOpenId(r.id), onClose: () => setOpenId(null) })
  const co = useColumnOrder('marketplace.orders', ORDER_COLUMNS)

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2 items-center">
        <select value={status} onChange={e => { setStatus(e.target.value); setPage(1) }} className={inputCls} aria-label="الحالة">
          <option value="">كل الحالات</option>
          {Object.entries(STATUS_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <select value={channel} onChange={e => { setChannel(e.target.value); setPage(1) }} className={inputCls} aria-label="المنصة">
          <option value="">كل المنصات</option>
          {(channels.data || []).map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
        <button onClick={() => q.refetch()} className={btnQuiet} disabled={q.isFetching}>⟳ تحديث</button>
        <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
      </div>
      <div className={`grid gap-3 ${openId ? 'lg:grid-cols-[1fr_26rem]' : ''}`}>
        <div className="bg-white rounded-xl border overflow-x-auto" {...kb.containerProps} data-tour="marketplace-orders-grid">
          <table className="w-full text-sm">
            <thead className="bg-gray-50 text-gray-600 text-xs">
              <tr>
                {co.ordered.map(c => (
                  <SortTh key={c.key} {...sort.headerProps(...c.sort)} className="text-start px-3 py-2"
                          colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
                ))}
              </tr>
            </thead>
            <tbody>
              {q.isLoading && <tr><td colSpan={co.ordered.length} className="py-10 text-center text-gray-400">جاري التحميل…</td></tr>}
              {q.isError && <tr><td colSpan={co.ordered.length} className="py-10 text-center text-red-600">{errText(q.error)}</td></tr>}
              {!q.isLoading && !q.isError && rows.length === 0 && (
                <tr><td colSpan={co.ordered.length} className="py-10 text-center text-gray-400">لا توجد طلبات.</td></tr>
              )}
              {rows.map(r => {
                const rp = kb.rowProps(r)
                return (
                  <tr key={r.id} {...rp} onClick={() => setOpenId(r.id)}
                    className={`border-t cursor-pointer hover:bg-gray-50 ${openId === r.id ? 'bg-brand-50' : ''} ${rp.className}`}>
                    {co.ordered.map(c => <td key={c.key} className={c.td(r)} dir={c.ltr ? 'ltr' : undefined}>{c.cell(r)}</td>)}
                  </tr>
                )
              })}
            </tbody>
          </table>
          <Pager page={page} setPage={setPage} data={q.data} />
          <div className="px-3 py-1 text-[11px] text-gray-400">⌨ ↑↓ تنقل · Enter فتح الطلب · Esc إغلاق</div>
        </div>
        {openId && <OrderPanel key={openId} id={openId} canCreate={canCreate} onClose={() => setOpenId(null)} />}
      </div>
    </div>
  )
}
