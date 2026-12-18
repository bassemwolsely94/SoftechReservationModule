/**
 * MissedSalesPage — «مبيعات فائتة» (Project 3).
 *
 * Items a KNOWN customer had on our POS cart — or asked for on a call-centre call (C28, own
 * switch) — but did not buy. Suggestions only: «تأكيد كحجز»
 * opens the normal new-reservation form prefilled (the server confirms the suggestion when the
 * reservation is saved); «رفض» needs a reason. Branch staff see their branch; call center and
 * management see all. Server decides everything — this page only shows and sends.
 */
import { Fragment, useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery, useQueryClient, keepPreviousData } from '@tanstack/react-query'
import { format, parseISO } from 'date-fns'
import { missedSalesApi } from '../api/client'
import DataFreshnessBar from '../components/DataFreshnessBar'
import StockLookupDrawer from '../components/StockLookupDrawer'
import SortTh from '../components/SortTh'
import useColumnOrder from '../hooks/useColumnOrder'
import ColumnOrderReset from '../components/ColumnOrderReset'
import useServerSort from '../hooks/useServerSort'
import useHelpTab from '../help/useHelpTab'
import useGridKeyboard, { GRID_KEYS_HINT } from '../hooks/useGridKeyboard'
import BulkResultNote from '../components/BulkResultNote'
import { runEach } from '../utils/bulkRun'
import useRowSelection from '../hooks/useRowSelection'
import useActedRows from '../hooks/useActedRows'
import SelectAllBox from '../components/SelectAllBox'
import SelectionBar from '../components/SelectionBar'
import { settleBulk } from '../utils/bulkSettle'

const STATUS_TABS = [
  { key: 'new',       label: 'جديدة' },
  { key: 'confirmed', label: 'تم تأكيدها' },
  { key: 'rejected',  label: 'مرفوضة' },
  { key: 'expired',   label: 'انتهت' },
]
const REASONS = [
  { value: 'not_wanted',       label: 'العميل لا يريده' },
  { value: 'price_check',      label: 'سؤال عن السعر فقط' },
  { value: 'wrong_item',       label: 'صنف خطأ / تصحيح كاشير' },
  { value: 'bought_elsewhere', label: 'اشتراه من مكان آخر' },
  { value: 'other',            label: 'سبب آخر' },
]
const SOURCES = [
  { key: '',            label: 'كل المصادر' },
  { key: 'pos',         label: '🧾 الكاشير' },
  { key: 'call_center', label: '📞 الكول سنتر' },
]
const getKey = r => r.id
const SORTABLE = ['seen_at', 'value', 'qty', 'item_name', 'customer__name', 'branch__name', 'decided_at']

const money = v => Number(v || 0).toLocaleString('ar-EG', { maximumFractionDigits: 2 })
const when = v => (v ? format(parseISO(v), 'dd/MM HH:mm') : '—')

function RejectRow({ row, onDone }) {
  const [reason, setReason] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  async function submit() {
    setBusy(true); setErr('')
    try {
      await missedSalesApi.reject(row.id, reason, note)
      onDone()
    } catch (e) {
      const d = e?.response?.data || {}
      setErr(d.detail || d.reason || d.note || 'تعذر الرفض')
      setBusy(false)
    }
  }
  return (
    <div className="flex flex-wrap items-center gap-2 pt-2">
      <select data-tour="missed-sales-reject-reason" value={reason} onChange={e => setReason(e.target.value)}
              className="input-field text-sm py-1 w-auto">
        <option value="">— سبب الرفض —</option>
        {REASONS.map(r => <option key={r.value} value={r.value}>{r.label}</option>)}
      </select>
      <input value={note} onChange={e => setNote(e.target.value)} maxLength={255}
             placeholder={reason === 'other' ? 'اكتب السبب (مطلوب)' : 'ملاحظة (اختياري)'}
             className="input-field text-sm py-1 flex-1 min-w-[10rem]" />
      <button type="button" onClick={submit} disabled={busy || !reason || (reason === 'other' && !note.trim())}
              className="btn-secondary text-sm py-1 disabled:opacity-50">تأكيد الرفض</button>
      {err && <span className="text-xs text-red-600">{err}</span>}
    </div>
  )
}

// C24: reject several «new» rows with one reason. Each row still goes through POST …/<id>/reject/
// (permission, branch scope and "already decided" are checked per row and audited per row).
export const canBulkReject = (count, reason, note) =>
  count > 0 && !!reason && (reason !== 'other' || !!(note || '').trim())

function BulkRejectActions({ rows, onDone }) {
  const [reason, setReason] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  async function submit() {
    if (!canBulkReject(rows.length, reason, note) || busy) return
    setBusy(true)
    try {
      const res = await runEach(rows, r => missedSalesApi.reject(r.id, reason, note))
      if (!res.failed.length) { setReason(''); setNote('') }
      onDone(res)
    } finally { setBusy(false) }
  }
  return (
    <div data-tour="missed-sales-bulk" className="flex flex-1 flex-wrap items-center gap-2">
      <select value={reason} onChange={e => setReason(e.target.value)} disabled={busy} aria-label="سبب الرفض"
              className="input-field text-sm py-1 w-auto">
        <option value="">— سبب الرفض —</option>
        {REASONS.map(r => <option key={r.value} value={r.value}>{r.label}</option>)}
      </select>
      <input value={note} onChange={e => setNote(e.target.value)} maxLength={255} disabled={busy}
             placeholder={reason === 'other' ? 'اكتب السبب (مطلوب)' : 'ملاحظة (اختياري)'}
             className="input-field text-sm py-1 flex-1 min-w-[10rem]" />
      <button type="button" onClick={submit} disabled={busy || !canBulkReject(rows.length, reason, note)}
              className="btn-secondary text-sm py-1 disabled:opacity-50">
        {busy ? 'جاري…' : `رفض المحدد (${rows.length})`}
      </button>
    </div>
  )
}

export default function MissedSalesPage() {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const [status, setStatus] = useState('new')
  const [ordering, setOrdering] = useState('-seen_at')
  const [page, setPage] = useState(1)
  const [rejecting, setRejecting] = useState(null)
  const [source, setSource] = useState('')
  const [stockFor, setStockFor] = useState(null)   // C28: «📍» network stock for a row
  useHelpTab(status)
  const { headerProps } = useServerSort(ordering, o => { setOrdering(o); setPage(1) },
                                        { allowed: SORTABLE, defaultOrdering: '-seen_at' })

  const { data, isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ['missed-sales', status, ordering, page, source],
    queryFn: () => missedSalesApi.list({ status, ordering, page, ...(source ? { source } : {}) }).then(r => r.data),
    placeholderData: keepPreviousData,
  })
  const disabled = error?.response?.status === 503
  const isNew = status === 'new'
  const [bulkResult, setBulkResult] = useState(null)
  const [failedBy, setFailedBy] = useState({})
  const resetKey = `${status}|${page}|${ordering}|${source}`
  useEffect(() => { setBulkResult(null); setFailedBy({}) }, [resetKey])
  // a row we just rejected stays listed, faded, until the filter changes
  const acted = useActedRows({ rows: data?.results, getKey, resetKey })
  const rows = acted.rows
  const { actedOf } = acted
  const isSelectable = useCallback(r => r.status === 'new' && !actedOf(r.id), [actedOf])
  const sel = useRowSelection({ rows, getKey, isSelectable, resetKey })
  const tickedRows = rows.filter(r => sel.selected.has(r.id))
  const kb = useGridKeyboard({ rows: isNew ? rows : [], getKey, ...sel.kbProps, enabled: isNew && rejecting == null })
  const labelOf = id => rows.find(r => r.id === id)?.item_name || `#${id}`
  function afterBulk(res) {
    setBulkResult(res)
    setFailedBy(settleBulk(res, {
      selection: sel, acted, rowOf: id => rows.find(r => r.id === id),
      doneResult: 'rejected', doneRow: r => ({ ...r, status: 'rejected', status_label: 'مرفوضة' }),
    }))
    qc.invalidateQueries({ queryKey: ['missed-sales'] })
  }

  function afterReject() {
    setRejecting(null)
    qc.invalidateQueries({ queryKey: ['missed-sales'] })
  }

  // movable columns (grid wave 2): the tick box and the decision column stay put
  const columns = [
    ...(isNew ? [{ key: 'tick', pinned: true, th: 'px-2 py-2 w-8',
      label: <SelectAllBox selection={sel} />,
      cell: r => (
        <td className="px-2 py-2">
          <input type="checkbox" aria-label="تحديد" {...sel.boxProps(r)} />
        </td>) }] : []),
    { key: 'seen_at', label: 'الوقت', sort: 'date', cell: r => (
      <td className="px-3 py-2 whitespace-nowrap">{when(r.seen_at)}
        {r.source === 'call_center' && (
          <div className="text-xs text-indigo-700 dark:text-indigo-300">📞 مكالمة #{r.call_log}</div>
        )}
        {r.selected_by_name && <div className="text-xs text-gray-400">{r.selected_by_name}</div>}</td>) },
    { key: 'customer__name', label: 'العميل', sort: 'text', cell: r => (
      <td className="px-3 py-2">
        <div className="font-medium text-gray-900 dark:text-gray-100">{r.customer_name}</div>
        <div className="text-xs text-gray-400 ltr text-right">{r.customer_phone} · {r.customer_pic}</div>
      </td>) },
    { key: 'item_name', label: 'الصنف', sort: 'text', cell: r => (
      <td className="px-3 py-2">{r.item_name}
        <div className="text-xs text-gray-400 flex items-center gap-2">{r.item_code}
          {r.status === 'new' && r.item && (
            <button data-tour="missed-sales-stock" type="button" title="رصيد الصنف في كل الفروع"
                    onClick={() => setStockFor(r)} className="text-brand-700 hover:underline">📍 الفروع</button>
          )}
        </div></td>) },
    { key: 'qty', label: 'الكمية', sort: 'number', cell: r => <td className="px-3 py-2">{Number(r.qty)}</td> },
    { key: 'value', label: 'القيمة', sort: 'number', cell: r => <td className="px-3 py-2 whitespace-nowrap">{money(r.value)}</td> },
    { key: 'branch__name', label: 'الفرع', sort: 'text', cell: r => <td className="px-3 py-2">{r.branch_name}</td> },
    { key: 'cart', label: 'اشترى في نفس السلة', cell: r => (
      <td className="px-3 py-2 text-xs text-gray-500 max-w-[14rem]">
        {r.source === 'call_center' ? 'طلب في مكالمة' : (r.bought_in_cart?.length ? r.bought_in_cart.join('، ') : '—')}
      </td>) },
    { key: 'action', pinned: true, label: status === 'new' ? 'الإجراء' : 'القرار', cell: r => (
      <td className="px-3 py-2 min-w-[12rem]">
        {acted.actedOf(r.id) ? (
          <span className="text-xs font-semibold text-gray-700 dark:text-gray-200">✕ تم الرفض</span>
        ) : r.status === 'new' ? (
          <>
            <div className="flex gap-2">
              <button data-tour="missed-sales-confirm" type="button"
                      onClick={() => navigate(`/reservations/new?missed_sale=${r.id}`)}
                      className="btn-primary text-sm py-1">تأكيد كحجز</button>
              <button data-tour="missed-sales-reject" type="button"
                      onClick={() => setRejecting(rejecting === r.id ? null : r.id)}
                      className="btn-secondary text-sm py-1">رفض</button>
            </div>
            {rejecting === r.id && <RejectRow row={r} onDone={afterReject} />}
            {failedBy[r.id] && <div className="pt-1 text-[11px] text-amber-700">{failedBy[r.id]}</div>}
          </>
        ) : (
          <div className="text-xs text-gray-500 space-y-0.5">
            <div>{r.status_label}{r.reject_reason_label ? ` — ${r.reject_reason_label}` : ''}</div>
            {r.reject_note && <div>{r.reject_note}</div>}
            {r.decided_by_name && <div>{r.decided_by_name} · {when(r.decided_at)}</div>}
            {r.reservation && (
              <button type="button" onClick={() => navigate(`/reservations/${r.reservation}`)}
                      className="underline text-brand-700">الحجز #{r.reservation}</button>
            )}
          </div>
        )}
      </td>) },
  ]
  const co = useColumnOrder('sales.missed', columns)

  return (
    <div className="p-4 max-w-6xl mx-auto space-y-4" dir="rtl">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-gray-900 dark:text-gray-100">مبيعات فائتة</h1>
          <p className="text-sm text-gray-500 dark:text-gray-400">
            أصناف اختارها عميل معروف على الكاشير أو طلبها في مكالمة ولم يشترها. أكّد الطلب الحقيقي كحجز، أو ارفضه مع السبب.
          </p>
        </div>
        <button data-tour="missed-sales-refresh" type="button" onClick={() => refetch()} disabled={isFetching}
                className="btn-secondary text-sm">{isFetching ? '⏳' : '↻'} تحديث</button>
      </div>

      {/* pos_cancel log is a nightly SOFTECH mirror — show its freshness */}
      <DataFreshnessBar domains={['pos_cancel']} />

      <div data-tour="missed-sales-status" className="flex flex-wrap gap-2">
        {STATUS_TABS.map(t => (
          <button key={t.key} type="button" onClick={() => { setStatus(t.key); setPage(1); setRejecting(null) }}
                  className={`px-3 py-1.5 rounded-lg text-sm border transition-colors ${
                    status === t.key
                      ? 'bg-navy-600 text-white border-navy-600'
                      : 'border-gray-200 dark:border-gray-700 text-gray-600 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-800'}`}>
            {t.label}
          </button>
        ))}
        <select data-tour="missed-sales-source" aria-label="المصدر" value={source}
                onChange={e => { setSource(e.target.value); setPage(1); setRejecting(null) }}
                className="input-field text-sm py-1.5 w-auto mr-auto">
          {SOURCES.map(s => <option key={s.key} value={s.key}>{s.label}</option>)}
        </select>
        <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} className="self-center" />
      </div>

      {disabled && (
        <div className="rounded-xl border border-gray-200 dark:border-gray-700 p-6 text-center text-gray-500">
          الميزة غير مفعّلة بعد.
        </div>
      )}
      {isError && !disabled && (
        <div className="text-center py-8 text-red-600">
          تعذر التحميل — <button type="button" onClick={() => refetch()} className="underline">إعادة المحاولة</button>
        </div>
      )}
      {isLoading && <div className="text-center py-8 text-gray-400">جاري التحميل…</div>}

      <BulkResultNote result={bulkResult} verb="تم رفض" labelOf={labelOf} listFailures={false} onClose={() => setBulkResult(null)}
                      testId="missed-sales-bulk-result" />

      {!isLoading && !isError && (
        <div data-tour="missed-sales-table" {...(isNew ? kb.containerProps : {})}
             className={`overflow-x-auto rounded-xl border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900 ${isNew ? kb.containerProps.className : ''}`}>
          <table className="w-full text-sm">
            <thead className="bg-gray-50 dark:bg-gray-800 text-gray-600 dark:text-gray-300 text-right">
              <tr>
                {co.ordered.map(c => (
                  <SortTh key={c.key} className={c.th || 'px-3 py-2'} {...(c.sort ? headerProps(c.key, c.sort) : {})}
                          colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>))}
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 && (
                <tr><td colSpan={co.ordered.length} className="px-3 py-10 text-center text-gray-400">لا توجد اقتراحات هنا</td></tr>
              )}
              {rows.map(r => {
                const rp = isNew ? kb.rowProps(r) : {}
                return (
                <tr key={r.id} {...rp} className={`border-t border-gray-100 dark:border-gray-800 align-top ${sel.selected.has(r.id) ? 'bg-amber-50/60 dark:bg-amber-900/10' : ''} ${acted.actedOf(r.id) ? 'opacity-50' : ''} ${rp.className || ''}`}>
                  {co.ordered.map(c => <Fragment key={c.key}>{c.cell(r)}</Fragment>)}
                </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}

      <SelectionBar selection={sel} testId="missed-sales-bulk-bar">
        {isNew && tickedRows.length > 0 && <BulkRejectActions rows={tickedRows} onDone={afterBulk} />}
      </SelectionBar>

      {isNew && rows.length > 0 && <p className="text-xs text-gray-400">{GRID_KEYS_HINT.replace(' · Enter تأكيد', '').replace(' · M مطابقة', '')}</p>}

      {stockFor && (
        // C01's network-stock drawer: «حجز هنا» opens the same confirm form at the branch that has it,
        // so the suggestion is confirmed with the reservation (one server path, every check applies)
        <StockLookupDrawer
          item={{ id: stockFor.item, name: stockFor.item_name, softech_id: stockFor.item_code }}
          branchId={stockFor.branch} customer={{ id: stockFor.customer, name: stockFor.customer_name }}
          channel={stockFor.source === 'call_center' ? 'call_center' : 'pos'} fixedQty={Number(stockFor.qty)}
          onReserveAt={(branch) => {
            navigate(`/reservations/new?missed_sale=${stockFor.id}&branch=${branch}`)
            return Promise.resolve()
          }}
          onClose={() => setStockFor(null)} />
      )}

      {(data?.next || data?.previous) && (
        <div className="flex justify-center gap-3 text-sm">
          <button type="button" disabled={!data?.previous} onClick={() => setPage(p => p - 1)} className="btn-secondary disabled:opacity-40">السابق</button>
          <span className="py-1.5 text-gray-500">صفحة {page}</span>
          <button type="button" disabled={!data?.next} onClick={() => setPage(p => p + 1)} className="btn-secondary disabled:opacity-40">التالي</button>
        </div>
      )}
    </div>
  )
}
