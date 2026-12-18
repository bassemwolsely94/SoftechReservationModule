/**
 * ExceptionCenterPage — POS 3.0 Wave 8.
 * A read-only manager review surface that aggregates the indirect-POS orders that need a human:
 *   • فشل الإرسال (push_failed)         — the writeback errored; retry or cancel.
 *   • متوقف أثناء الإرسال (stuck_pushing) — orphaned mid-push (writer crash); review.
 *   • عالق في الطابور (stuck_queued)     — waiting on branch connectivity; flush when back online.
 *   • بانتظار الكاشير متأخر (awaiting_cashier) — pushed long ago, still unsettled → leakage risk.
 * Reuses the existing order model/statuses + the gated /flush and /cancel endpoints. It never
 * writes to SOFTECH and never mutates a status on its own — every action goes through the
 * server-authoritative endpoints (CLAUDE.md §1/§7/§9).
 */
import { useCallback, useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import api, { branchesApi } from '../api/client'
import { Badge, MetricChip, ErrorState, Icon } from '../pos/design'
import WhatsAppShareButton from '../components/WhatsAppShareButton'
import SortTh from '../components/SortTh'
import ColumnOrderReset from '../components/ColumnOrderReset'
import useColumnOrder from '../hooks/useColumnOrder'
import useSortableRows from '../hooks/useSortableRows'
import useGridKeyboard from '../hooks/useGridKeyboard'
import BulkResultNote from '../components/BulkResultNote'
import { runEach } from '../utils/bulkRun'
import useRowSelection from '../hooks/useRowSelection'
import useActedRows from '../hooks/useActedRows'
import SelectAllBox from '../components/SelectAllBox'
import SelectionBar from '../components/SelectionBar'
import { settleBulk } from '../utils/bulkSettle'
import BranchMultiSelect from '../components/BranchMultiSelect'
import { confirmBar, notify } from '../components/ui'

const gapKey = g => g.id
const money = (v) => `${Number(v || 0).toLocaleString('en-EG', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ج.م`
const fmtAge = (min) => {
  if (min == null) return '—'
  if (min < 60) return `${min} د`
  const h = Math.floor(min / 60), m = min % 60
  return h < 24 ? `${h} س${m ? ` ${m} د` : ''}` : `${Math.floor(h / 24)} ي ${h % 24} س`
}
const BUCKET_TONE = { leakage: 'blocked', push_failed: 'blocked', stuck_pushing: 'blocked', stuck_queued: 'warn', awaiting_cashier: 'warn' }
const BUCKET_ICON = { leakage: 'alert', push_failed: 'alert', stuck_pushing: 'clock', stuck_queued: 'clock', awaiting_cashier: 'store' }
const REVIEW_REASON = { pending_gone_no_final: 'اختفت الصفوف المعلّقة دون فاتورة نهائية — قد يكون حذفًا من الكاشير أو خطأ قراءة.' }

const orderValue = (o, k) => (
  k === 'branch' ? (o.branch_name || o.branch) : k === 'customer' ? o.customer
  : k === 'detail' ? (o.error || (o.review_reason ? REVIEW_REASON[o.review_reason] || o.review_reason : o.status_display)) : o[k])

/** One bucket's orders (the server sends at most 200 per bucket → headers sort those rows). */
function BucketOrdersTable({ orders, onDetail, cancel }) {
  const sorter = useSortableRows(orders, { getValue: orderValue })
  // every bucket shares one column order (same columns)
  const co = useColumnOrder('pos.exceptions.orders', [
    { key: 'id', label: 'أمر', type: 'number', td: 'px-3 py-1.5 font-mono', cell: o => (<>
      POS-{o.id}
      {o.doc_kind === 'return' && <Badge tone="info" label="مرتجع" size="xs" className="mr-1" />}
      {o.softech_docnumber && <div className="text-xs text-gray-400">#{o.softech_docnumber}</div>}
    </>) },
    { key: 'branch', label: 'الفرع', type: 'text', cell: o => o.branch_name || o.branch },
    { key: 'customer', label: 'العميل', type: 'text', cell: o => o.customer || '—' },
    { key: 'doc_value', label: 'القيمة', type: 'number', td: 'px-3 py-1.5 tabular-nums', cell: o => money(o.doc_value) },
    { key: 'age_min', label: 'العمر', type: 'number', td: 'px-3 py-1.5 tabular-nums', cell: o => fmtAge(o.age_min) },
    { key: 'detail', label: 'التفاصيل', type: 'text', td: 'px-3 py-1.5 max-w-[22rem]', cell: o => (o.error
      ? <span className="text-xs text-red-600" title={o.error}>{o.error}</span>
      : o.review_reason
        ? <span className="text-xs text-red-600" title={REVIEW_REASON[o.review_reason] || o.review_reason}>{REVIEW_REASON[o.review_reason] || o.review_reason}</span>
        : <span className="text-xs text-gray-500">{o.status_display}</span>) },
    { key: 'action', label: 'إجراء', pinned: true, td: 'px-3 py-1.5 whitespace-nowrap', cell: o => (<>
      <button onClick={() => onDetail(o.id)} data-tour="pos-exceptions-details"
              className="text-xs px-2 py-1 rounded border hover:bg-gray-100 ml-1">تفاصيل</button>
      <button onClick={async () => { if (await confirmBar(`إلغاء الأمر POS-${o.id}؟`, { tone: 'danger', confirmLabel: 'تأكيد' })) cancel.mutate(o.id) }} data-tour="pos-exceptions-cancel"
              disabled={cancel.isPending}
              className="text-xs px-2 py-1 rounded border text-red-600 hover:bg-red-50 disabled:opacity-50">
        إلغاء
      </button>
    </>) },
  ])
  return (
    <>
    <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} className="mx-3 mt-1" />
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="text-gray-500 text-xs border-b">
          <tr>
            {co.ordered.map(c => (
              <SortTh key={c.key} {...(c.type ? sorter.headerProps(c.key, c.type) : {})} colProps={co.colProps(c.key)} dropTarget={co.dropTarget}
                className="text-right px-3 py-1.5">{c.label}</SortTh>))}
          </tr>
        </thead>
        <tbody>
          {sorter.sorted.map(o => (
            <tr key={o.id} className="border-b last:border-0 hover:bg-gray-50">
              {co.ordered.map(c => <td key={c.key} className={c.td || 'px-3 py-1.5'}>{c.cell(o)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
    </>
  )
}

/** Small ranking table (top-N lists the server already cut) — the headers re-order the rows shown. */
function RankTable({ rows, cols, rowKey, empty, gridKey }) {
  const sorter = useSortableRows(rows, { getValue: (r, k) => (k === 'name' ? (r.item_name || r.name || r.itemcode) : r[k]) })
  const co = useColumnOrder(gridKey, cols)
  return (
    <>
    <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} className="px-2" />
    <table className="w-full text-xs">
      <thead className="bg-gray-50 text-gray-500 sticky top-0"><tr>
        {co.ordered.map(c => (
          <SortTh key={c.key} {...sorter.headerProps(c.key, c.type)} colProps={co.colProps(c.key)} dropTarget={co.dropTarget}
            className="text-right px-2 py-1">{c.label}</SortTh>
        ))}
      </tr></thead>
      <tbody>
        {sorter.sorted.map(r => (
          <tr key={rowKey(r)} className="border-t">
            {co.ordered.map(c => (
              <td key={c.key} className={`px-2 py-1 ${c.type === 'number' ? 'tabular-nums' : ''} ${c.tdCls || ''}`}>
                {c.cell ? c.cell(r) : r[c.key]}
              </td>
            ))}
          </tr>
        ))}
        {!rows.length && <tr>{empty}</tr>}
      </tbody>
    </table>
    </>
  )
}

export default function ExceptionCenterPage() {
  const qc = useQueryClient()
  // branch filter: several branches (pk); none ticked = all the user may see
  const [branchIds, setBranchIds] = useState([])
  const [busy, setBusy] = useState('')
  const [detailId, setDetailId] = useState(null)

  const { data: branchList } = useQuery({
    queryKey: ['branches-all'],
    queryFn: async () => (await branchesApi.listAll()).data,
    staleTime: 600000,
  })
  const branches = branchList?.results || branchList || []
  // the trends mirror is keyed by SOFTECH branch code, not pk
  const branchCodes = branchIds
    .map(id => branches.find(b => b.id === id))
    .map(b => String(b?.softech_branch_id ?? b?.code ?? '').trim())
    .filter(Boolean)
  // the live «المبيعات غير المخزنة» read is per branch: it shows only when exactly one is ticked
  const singleBranch = branchIds.length === 1 ? branchIds[0] : ''

  const { data, isLoading, error, refetch, isFetching } = useQuery({
    queryKey: ['pos-exceptions', branchIds],
    queryFn: async () => (await api.get('/pos-orders/exceptions/',
                          { params: branchIds.length ? { branch: branchIds.join(',') } : {} })).data,
    refetchInterval: 30000,   // manager board — refresh every 30s
  })

  const flush = useMutation({
    mutationFn: (includeFailed) => api.post('/pos-orders/flush/', { include_failed: !!includeFailed }),
    onSettled: () => { setBusy(''); qc.invalidateQueries({ queryKey: ['pos-exceptions'] }) },
  })
  const cancel = useMutation({
    mutationFn: (id) => api.post(`/pos-orders/${id}/cancel/`),
    onError: (e) => notify.error(e?.response?.data?.detail || 'تعذّر الإلغاء'),
    onSettled: () => qc.invalidateQueries({ queryKey: ['pos-exceptions'] }),
  })

  const writerOff = data && data.writer_enabled === false
  const buckets = data?.buckets || []
  const hasAny = (data?.total_count || 0) > 0

  return (
    <div dir="rtl" className="p-4 max-w-6xl mx-auto space-y-4">
      <div className="flex items-center justify-between flex-wrap gap-3">
        <div>
          <h1 className="text-xl font-bold flex items-center gap-2" data-tour="pos-exceptions-header">
            <Icon name="alert" size={22} /> مركز الاستثناءات — أوامر البيع
          </h1>
          <p className="text-sm text-gray-500">الأوامر التى تحتاج مراجعة: فشل الإرسال، العالقة، والمتأخرة عن التحصيل.</p>
        </div>
        <div className="flex items-center gap-2">
          <div className="flex items-center gap-2" data-tour="pos-exceptions-metrics">
            <MetricChip icon="repeat" label="إجمالى الاستثناءات" value={data?.total_count ?? '—'} />
            <MetricChip icon="trending" label="قيمة معرّضة للخطر" value={money(data?.total_value_at_risk)}
                        tone={data?.total_value_at_risk > 0 ? 'warn' : 'ok'} />
          </div>
          <BranchMultiSelect branches={branches} selected={branchIds} onChange={setBranchIds}
                             dataTour="pos-exceptions-branch" />
          <button data-tour="pos-exceptions-refresh" onClick={() => refetch()} disabled={isFetching}
                  className="px-3 py-1.5 rounded border text-sm flex items-center gap-1 disabled:opacity-50">
            <Icon name="repeat" size={14} /> {isFetching ? 'تحديث…' : 'تحديث'}
          </button>
        </div>
      </div>

      <div className="flex items-center gap-2 flex-wrap" data-tour="pos-exceptions-flush">
        <button onClick={() => { setBusy('queued'); flush.mutate(false) }}
                disabled={writerOff || busy === 'queued'}
                className="px-3 py-1.5 rounded bg-blue-600 text-white text-sm flex items-center gap-1 disabled:opacity-50">
          <Icon name="truck" size={14} /> إعادة إرسال الطابور
        </button>
        <button onClick={() => { setBusy('failed'); flush.mutate(true) }}
                disabled={writerOff || busy === 'failed'}
                className="px-3 py-1.5 rounded bg-amber-600 text-white text-sm flex items-center gap-1 disabled:opacity-50">
          <Icon name="repeat" size={14} /> إعادة محاولة الطابور + الفاشل
        </button>
        {writerOff && <span className="text-xs text-red-600">الكتابة الفعلية مُعطّلة — الإجراءات معطّلة.</span>}
        {flush.data && (
          <span className="text-xs text-gray-600">
            أُرسل {flush.data.data.pushed} · لا يزال بالطابور {flush.data.data.still_queued} · فشل {flush.data.data.failed}
          </span>
        )}
      </div>

      {isLoading && <div className="text-sm text-gray-500 py-8 text-center">جارٍ التحميل…</div>}
      {error && <ErrorState title="تعذّر تحميل الاستثناءات" detail={String(error?.response?.data?.detail || error.message)}
                            actionLabel="إعادة المحاولة" onAction={() => refetch()} />}

      {data && !hasAny && (
        <div className="border rounded-lg p-8 text-center bg-green-50 border-green-200">
          <Icon name="check" size={28} className="mx-auto text-green-600" />
          <div className="mt-2 font-semibold text-green-800">لا توجد استثناءات — كل الأوامر سليمة.</div>
        </div>
      )}

      {buckets.filter(b => b.count > 0).map(b => (
        <section key={b.key} className="border rounded-lg overflow-hidden" data-tour="pos-exceptions-bucket">
          <header className="flex items-center justify-between px-3 py-2 bg-gray-50 border-b">
            <div className="flex items-center gap-2">
              <Badge tone={BUCKET_TONE[b.key]} icon={BUCKET_ICON[b.key]} label={b.label} />
              <span className="text-sm font-bold">{b.count}</span>
            </div>
            <span className="text-xs text-gray-600">قيمة معرّضة: {money(b.value_at_risk)}</span>
          </header>
          <BucketOrdersTable orders={b.orders} onDetail={setDetailId} cancel={cancel} />
        </section>
      ))}

      {data?.thresholds && (
        <p className="text-xs text-gray-400">
          العتبات: الطابور {data.thresholds.queued_stale_min}د · الإرسال {data.thresholds.pushing_stale_min}د ·
          بانتظار الكاشير {data.thresholds.pushed_stale_min}د · تحديث تلقائى كل 30 ثانية.
        </p>
      )}

      <LiveCheckGapsPanel branchIds={branchIds} />

      <LostSalesTrendsPanel branchCodes={branchCodes} filtered={branchIds.length > 0} />
      <LostSalesPanel branch={singleBranch} several={branchIds.length > 1} />

      {detailId && <OrderDetailDrawer id={detailId} onClose={() => setDetailId(null)} />}
    </div>
  )
}

/** D-11 (owner 2026-11-19, «Allow + flag»): sales that went through while a live branch check could not
 *  run — the discount authority at «جاهز», or the points schedule at the send (sold with 0 points).
 *  Supervisors only (the server answers 403 to everyone else, and the panel then stays hidden). The
 *  server decides everything: closing needs a note; «إضافة النقاط» first shows the server's dry run,
 *  then a second press confirms (credited once — the server guards retries). */
export function LiveCheckGapsPanel({ branchIds }) {
  const qc = useQueryClient()
  const [notes, setNotes] = useState({})
  const [preview, setPreview] = useState({})       // gap id → points from the server's dry run
  const [msg, setMsg] = useState('')
  const { data, error } = useQuery({
    queryKey: ['pos-live-check-gaps', branchIds],
    queryFn: async () => (await api.get('/pos-orders/live-check-gaps/',
                          { params: branchIds.length ? { branch: branchIds.join(',') } : {} })).data,
    refetchInterval: 30000,
    retry: false,
  })
  const serverRows = data?.results || []
  const sorter = useSortableRows(serverRows, { getValue: (g, k) => (k === 'branch' ? (g.branch_name || g.branch) : g[k]) })
  const done = () => qc.invalidateQueries({ queryKey: ['pos-live-check-gaps'] })
  // C24: close several open gaps with one review note — one POST …/<id>/review/ per row, so the
  // server checks each gap's state (409 if already closed) and records each review on its own.
  const [bulkNote, setBulkNote] = useState('')
  const [bulkBusy, setBulkBusy] = useState(false)
  const [bulkResult, setBulkResult] = useState(null)
  const [failedBy, setFailedBy] = useState({})
  const resetKey = branchIds.join(',')
  // a gap we just closed stays listed, faded, with its result, until the branch filter changes
  const acted = useActedRows({ rows: sorter.sorted, getKey: gapKey, resetKey })
  const rows = acted.rows
  const { actedOf } = acted
  const isSelectable = useCallback(g => g.status === 'open' && !actedOf(g.id), [actedOf])
  const sel = useRowSelection({ rows, getKey: gapKey, isSelectable, resetKey })
  const tickedRows = rows.filter(g => sel.selected.has(g.id))
  const kb = useGridKeyboard({ rows, getKey: gapKey, ...sel.kbProps })
  const reviewMany = async () => {
    if (!tickedRows.length || !bulkNote.trim() || bulkBusy) return
    setBulkBusy(true); setBulkResult(null)
    try {
      const res = await runEach(tickedRows, g => api.post(`/pos-orders/live-check-gaps/${g.id}/review/`, { note: bulkNote.trim() }))
      setBulkResult(res)
      setFailedBy(settleBulk(res, {
        selection: sel, acted, rowOf: id => rows.find(g => g.id === id),
        doneResult: 'reviewed', doneRow: g => ({ ...g, status: 'reviewed' }),
      }))
      if (!res.failed.length) setBulkNote('')
      done()
    } finally { setBulkBusy(false) }
  }
  const review = useMutation({
    mutationFn: ({ id, note }) => api.post(`/pos-orders/live-check-gaps/${id}/review/`, { note }),
    onSuccess: (_, v) => { setNotes(n => ({ ...n, [v.id]: '' })); setMsg('') },
    onError: (e) => setMsg(e?.response?.data?.detail || 'تعذّر الحفظ'),
    onSettled: done,
  })
  const credit = useMutation({
    mutationFn: ({ id, confirm }) => api.post(`/pos-orders/live-check-gaps/${id}/credit-points/`, { confirm }),
    onSuccess: (r, v) => {
      if (!v.confirm) { setPreview(p => ({ ...p, [v.id]: r.data.points })); setMsg('') }
      else { setPreview(p => ({ ...p, [v.id]: undefined })); setMsg(`أُضيفت ${r.data.points ?? 0} نقطة.`) }
    },
    onError: (e) => setMsg(e?.response?.data?.detail || 'تعذّر إضافة النقاط'),
    onSettled: (_, __, v) => { if (v.confirm) done() },
  })
  const gapCo = useColumnOrder('pos.exceptions.live_gaps', [
    { key: 'sel', label: '', pinned: true, th: 'px-2 py-1.5 w-8', td: 'px-2 py-1.5',
      cell: g => (<><input type="checkbox" aria-label="تحديد" {...sel.boxProps(g)} /></>) },
    { key: 'order_id', label: 'أمر', type: 'number', td: 'px-3 py-1.5 font-mono',
      cell: g => (<>POS-{g.order_id}
      <div className="text-xs text-gray-400">{g.status_display}</div></>) },
    { key: 'kind_display', label: 'ما لم يُفحص', type: 'text', td: 'px-3 py-1.5',
      cell: g => (<>{g.kind_display}
      {g.detail && <div className="text-xs text-gray-400">{g.detail}</div>}</>) },
    { key: 'branch', label: 'الفرع', type: 'text', td: 'px-3 py-1.5',
      cell: g => (<>{g.branch_name || g.branch || '—'}</>) },
    { key: 'cashier', label: 'البائع', type: 'text', td: 'px-3 py-1.5',
      cell: g => (<>{g.cashier || g.seller_usercode || '—'}</>) },
    { key: 'discount_given', label: 'الخصم', type: 'number', td: 'px-3 py-1.5 tabular-nums',
      cell: g => (<>{money(g.discount_given)}</>) },
    { key: 'doc_value', label: 'الصافي', type: 'number', td: 'px-3 py-1.5 tabular-nums',
      cell: g => (<>{money(g.doc_value)}</>) },
    { key: 'created_at', label: 'الوقت', type: 'date', td: 'px-3 py-1.5 text-xs',
      cell: g => (<>{g.created_at ? new Date(g.created_at).toLocaleString('ar-EG') : '—'}</>) },
    { key: 'action', label: 'إجراء', pinned: true, td: 'px-3 py-1.5 space-y-1 min-w-[14rem]',
      cell: g => (<>
      {acted.actedOf(g.id) && <span className="text-xs font-semibold text-gray-700">✓ تمت المراجعة</span>}
      {failedBy[g.id] && <div className="text-[11px] text-amber-700">{failedBy[g.id]}</div>}
      {g.status === 'open' && !acted.actedOf(g.id) && (
        <div className="flex items-center gap-1">
          <input value={notes[g.id] || ''} placeholder="ملاحظة المراجعة"
                 onChange={e => setNotes(n => ({ ...n, [g.id]: e.target.value }))}
                 className="border rounded px-2 py-0.5 text-xs w-36" />
          <button disabled={!(notes[g.id] || '').trim() || review.isPending}
                  onClick={() => review.mutate({ id: g.id, note: notes[g.id] })}
                  className="px-2 py-0.5 rounded border text-xs disabled:opacity-50">تمت المراجعة</button>
        </div>
      )}
      {g.can_credit && (preview[g.id] === undefined
        ? <button disabled={credit.isPending} onClick={() => credit.mutate({ id: g.id, confirm: false })}
                  className="px-2 py-0.5 rounded border text-xs disabled:opacity-50">إضافة النقاط…</button>
        : <button disabled={credit.isPending || !data.recovery_enabled}
                  title={data.recovery_enabled ? '' : 'إضافة النقاط المؤجلة غير مفعّلة'}
                  onClick={() => credit.mutate({ id: g.id, confirm: true })}
                  className="px-2 py-0.5 rounded bg-blue-600 text-white text-xs disabled:opacity-50">
            تأكيد إضافة {preview[g.id]} نقطة</button>)}
      {g.kind === 'points_rate' && g.status === 'open' && !g.can_credit && (
        <div className="text-xs text-gray-400">النقاط تُضاف بعد تحصيل الكاشير.</div>)}
    </>) },
  ])
  if (error || !data) return null                   // 403 for non-supervisors → nothing to show
  return (
    <section className="border rounded-lg overflow-hidden" data-tour="pos-exceptions-unchecked">
      <header className="flex items-center justify-between px-3 py-2 bg-gray-50 border-b">
        <div className="flex items-center gap-2">
          <Badge tone="warn" icon="alert" label="مبيعات بدون فحص مباشر" />
          <span className="text-sm font-bold">{data.count}</span>
        </div>
        <span className="text-xs text-gray-600">
          البيع تمّ كالمعتاد — راجِع الخصم، وأضف النقاط الناقصة بعد التحصيل.
          <ColumnOrderReset isCustom={gapCo.isCustom} reset={gapCo.reset} className="ms-2" />
        </span>
      </header>
      {msg && <div className="px-3 py-1.5 text-xs text-amber-700 bg-amber-50 border-b">{msg}</div>}
      {bulkResult && <div className="px-3 pt-2"><BulkResultNote result={bulkResult} verb="تمت مراجعة"
        labelOf={id => `POS-${rows.find(g => g.id === id)?.order_id ?? id}`} listFailures={false} onClose={() => setBulkResult(null)}
        testId="live-gaps-bulk-result" /></div>}
      {rows.length === 0
        ? <div className="px-3 py-3 text-sm text-gray-500">لا توجد مبيعات مفتوحة بدون فحص.</div>
        : (
        <div {...kb.containerProps} className={`overflow-x-auto ${kb.containerProps.className}`}>
          <table className="w-full text-sm">
            <thead className="text-gray-500 text-xs border-b">
              <tr>
                {gapCo.ordered.map(c => (c.key === 'sel'
                  ? <th key={c.key} {...gapCo.colProps(c.key)} className={c.th}><SelectAllBox selection={sel} /></th>
                  : <SortTh key={c.key} {...(c.type ? sorter.headerProps(c.key, c.type) : {})} colProps={gapCo.colProps(c.key)} dropTarget={gapCo.dropTarget}
                      className="text-right px-3 py-1.5">{c.label}</SortTh>))}
              </tr>
            </thead>
            <tbody>
              {rows.map(g => {
                const rp = kb.rowProps(g)
                return (
                <tr key={g.id} {...rp} className={`border-b last:border-0 hover:bg-gray-50 align-top ${sel.selected.has(g.id) ? 'bg-blue-50/40' : ''} ${acted.actedOf(g.id) ? 'opacity-50' : ''} ${rp.className}`}>
                  {gapCo.ordered.map(c => <td key={c.key} className={c.td}>{c.cell(g)}</td>)}
                </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
      <SelectionBar selection={sel} testId="live-gaps-bulk-bar">
        {tickedRows.length > 0 && (
          <div data-tour="pos-exceptions-unchecked-bulk" className="flex flex-1 flex-wrap items-center gap-2 text-xs">
            <input value={bulkNote} onChange={e => setBulkNote(e.target.value)} disabled={bulkBusy}
                   placeholder="ملاحظة المراجعة (مطلوبة)" className="border rounded px-2 py-0.5 flex-1 min-w-[12rem]" />
            <button disabled={!bulkNote.trim() || bulkBusy} onClick={reviewMany}
                    className="px-2 py-0.5 rounded border bg-white disabled:opacity-50">
              {bulkBusy ? 'جاري…' : `تمت مراجعة المحدد (${tickedRows.length})`}</button>
          </div>
        )}
      </SelectionBar>
    </section>
  )
}

/** Historical lost-sale TRENDS from the PosCancelDaily mirror — cross-branch by default (or the
 *  ticked branches), over a longer window with a daily chart. Fast PG read; no branch required. */
function LostSalesTrendsPanel({ branchCodes, filtered }) {
  const [days, setDays] = useState(30)
  const { data, isLoading, error } = useQuery({
    queryKey: ['pos-lost-trends', branchCodes, filtered, days],
    // ticked branches whose codes are not loaded yet send a no-match code instead of "all"
    queryFn: async () => (await api.get('/pos-orders/lost-sales-trends/',
                          { params: { days, ...(filtered ? { branch: branchCodes.join(',') || '-' } : {}) } })).data,
  })
  const s = data?.summary
  const daily = data?.daily || []
  const maxLost = Math.max(1, ...daily.map(d => d.lost_value))
  return (
    <section className="border rounded-lg overflow-hidden" data-tour="pos-exceptions-trends">
      <header className="flex items-center justify-between px-3 py-2 bg-sky-50 border-b border-sky-200">
        <div className="flex items-center gap-2">
          <Badge tone="info" icon="trending" label={`اتجاه الفرص الضائعة (تاريخى${filtered ? '' : ' — كل الفروع'})`} />
          <span className="text-xs text-gray-500">من المرآة اليومية pos_cancel — يُحدَّث ليلاً</span>
        </div>
        <select value={days} onChange={e => setDays(Number(e.target.value))}
                className="px-2 py-1 rounded border text-xs bg-white">
          <option value={30}>آخر 30 يوم</option>
          <option value={60}>آخر 60 يوم</option>
          <option value={90}>آخر 90 يوم</option>
        </select>
      </header>

      {isLoading && <div className="text-sm text-gray-500 py-6 text-center">جارٍ التحميل…</div>}
      {error && <div className="text-sm text-red-600 p-3">تعذّر تحميل الاتجاه: {String(error?.response?.data?.detail || error.message)}</div>}

      {s && (
        <div className="p-3 space-y-3">
          <div className="flex flex-wrap gap-2">
            <MetricChip icon="trending" label="إجمالى القيمة الضائعة" value={money(s.lost_value)}
                        tone={s.lost_value > 0 ? 'warn' : 'ok'} />
            <MetricChip icon="x" label="أسطر مُسعّرة أُلغيت" value={s.priced_events} />
            <MetricChip icon="repeat" label="إجمالى الأحداث" value={s.events} />
          </div>

          {/* daily lost-value bars (inline SVG, theme-aware via currentColor) */}
          {daily.length > 0 && (
            <div className="border rounded p-2">
              <div className="text-xs font-semibold text-gray-600 mb-2">القيمة الضائعة يوميًا</div>
              <div className="flex items-end gap-0.5 h-24" dir="ltr">
                {daily.map(d => (
                  <div key={d.day} className="flex-1 flex flex-col justify-end group relative"
                       title={`${d.day}: ${money(d.lost_value)} · ${d.priced_events} سطر`}>
                    <div className="bg-sky-500/70 hover:bg-sky-600 rounded-t"
                         style={{ height: `${Math.max(2, (d.lost_value / maxLost) * 100)}%` }} />
                  </div>
                ))}
              </div>
              <div className="flex justify-between text-[10px] text-gray-400 mt-1" dir="ltr">
                <span>{daily[0]?.day}</span><span>{daily[daily.length - 1]?.day}</span>
              </div>
            </div>
          )}

          <div className="grid md:grid-cols-2 gap-3">
            <div>
              <div className="text-xs font-semibold text-gray-600 mb-1">أكثر الأصناف ضياعًا (المدة كاملة)</div>
              <div className="overflow-x-auto border rounded max-h-72 overflow-y-auto">
                <RankTable gridKey="pos.exceptions.trends.items" rows={data.top_items || []} rowKey={it => it.item_code}
                  cols={[
                    { key: 'name', label: 'الصنف', type: 'text', cell: it => it.item_name || it.item_code },
                    { key: 'events', label: 'مرات', type: 'number' },
                    { key: 'priced_events', label: 'مُسعّر', type: 'number' },
                    { key: 'lost_value', label: 'قيمة ضائعة', type: 'number', cell: it => money(it.lost_value), tdCls: 'font-medium' },
                  ]}
                  empty={<td colSpan={4} className="px-2 py-3 text-center text-gray-400">لا توجد بيانات — شغِّل sync_pos_cancel أولاً.</td>} />
              </div>
            </div>
            <div>
              <div className="text-xs font-semibold text-gray-600 mb-1">حسب الفرع</div>
              <div className="overflow-x-auto border rounded max-h-72 overflow-y-auto">
                <RankTable gridKey="pos.exceptions.trends.branches" rows={data.by_branch || []} rowKey={b => b.branch_code}
                  cols={[
                    { key: 'branch_code', label: 'الفرع', type: 'text' },
                    { key: 'priced_events', label: 'أسطر مُسعّرة', type: 'number' },
                    { key: 'lost_value', label: 'قيمة ضائعة', type: 'number', cell: b => money(b.lost_value), tdCls: 'font-medium' },
                  ]}
                  empty={<td colSpan={3} className="px-2 py-3 text-center text-gray-400">—</td>} />
              </div>
            </div>
          </div>
        </div>
      )}
    </section>
  )
}

/** Lost-sales / «المبيعات غير المخزنة» — read-only aggregates from SOFTECH pos_cancel for one branch:
 *  items customers asked about but weren't sold, and cancellations by cashier. Needs a branch selected. */
function LostSalesPanel({ branch, several }) {
  const [days, setDays] = useState(14)
  const { data, isLoading, error } = useQuery({
    queryKey: ['pos-lost-sales', branch, days],
    queryFn: async () => (await api.get('/pos-orders/lost-sales/', { params: { branch, days } })).data,
    enabled: !!branch,
  })
  if (!branch) {
    return (
      <section className="border rounded-lg p-4 bg-gray-50 text-sm text-gray-500 flex items-center gap-2" data-tour="pos-exceptions-lost">
        <Icon name="search" size={16} /> {several
          ? 'علّم فرعًا واحدًا فقط بالأعلى لعرض «المبيعات غير المخزنة» — هذا السجل يُقرأ من سيرفر الفرع مباشرة.'
          : 'اختر فرعًا بالأعلى لعرض «المبيعات غير المخزنة» (الأصناف المطلوبة ولم تُبَع + الإلغاءات).'}
      </section>
    )
  }
  const s = data?.summary
  return (
    <section className="border rounded-lg overflow-hidden" data-tour="pos-exceptions-lost">
      <header className="flex items-center justify-between px-3 py-2 bg-amber-50 border-b border-amber-200">
        <div className="flex items-center gap-2">
          <Badge tone="warn" icon="alert" label="المبيعات غير المخزنة — فرص ضائعة" />
          <span className="text-xs text-gray-500">أصناف دخلت الشاشة ولم تُرحَّل (سجل الإلغاء pos_cancel)</span>
        </div>
        <select value={days} onChange={e => setDays(Number(e.target.value))}
                className="px-2 py-1 rounded border text-xs bg-white">
          <option value={7}>آخر 7 أيام</option>
          <option value={14}>آخر 14 يوم</option>
          <option value={30}>آخر 30 يوم</option>
        </select>
      </header>

      {isLoading && <div className="text-sm text-gray-500 py-6 text-center">جارٍ التحميل…</div>}
      {error && <div className="text-sm text-red-600 p-3">تعذّر تحميل السجل: {String(error?.response?.data?.detail || error.message)}</div>}

      {s && (
        <div className="p-3 space-y-3">
          <div className="flex flex-wrap gap-2">
            <MetricChip icon="trending" label="قيمة معرّضة (أصناف مُسعّرة أُلغيت)" value={money(s.lost_value)}
                        tone={s.lost_value > 0 ? 'warn' : 'ok'} />
            <MetricChip icon="x" label="أسطر مُسعّرة أُلغيت" value={s.priced_events} />
            <MetricChip icon="repeat" label="إجمالى الأحداث" value={s.events} />
            <MetricChip icon="usercheck" label="كاشير" value={s.distinct_cashiers} />
          </div>

          <div className="grid md:grid-cols-2 gap-3">
            <div>
              <div className="text-xs font-semibold text-gray-600 mb-1">أكثر الأصناف ضياعًا</div>
              <div className="overflow-x-auto border rounded max-h-72 overflow-y-auto">
                <RankTable gridKey="pos.exceptions.lost.items" rows={data.top_items || []} rowKey={it => it.itemcode}
                  cols={[
                    { key: 'name', label: 'الصنف', type: 'text', cell: it => <>{it.name} <span className="text-gray-400">#{it.itemcode}</span></> },
                    { key: 'events', label: 'مرات', type: 'number' },
                    { key: 'priced_events', label: 'مُسعّر', type: 'number' },
                    { key: 'lost_value', label: 'قيمة ضائعة', type: 'number', cell: it => money(it.lost_value) },
                  ]}
                  empty={<td colSpan={4} className="text-center text-gray-400 py-3">لا يوجد</td>} />
              </div>
            </div>
            <div>
              <div className="text-xs font-semibold text-gray-600 mb-1">الإلغاءات حسب الكاشير</div>
              <div className="overflow-x-auto border rounded max-h-72 overflow-y-auto">
                <RankTable gridKey="pos.exceptions.lost.cashiers" rows={data.by_cashier || []} rowKey={c => c.usercode}
                  cols={[
                    { key: 'name', label: 'الكاشير', type: 'text' },
                    { key: 'events', label: 'أحداث', type: 'number' },
                    { key: 'priced_events', label: 'مُسعّر', type: 'number' },
                    { key: 'lost_value', label: 'قيمة', type: 'number', cell: c => money(c.lost_value) },
                  ]}
                  empty={<td colSpan={4} className="text-center text-gray-400 py-3">لا يوجد</td>} />
              </div>
            </div>
          </div>
          <p className="text-xs text-gray-400">
            «مُسعّر» = صنف دخل بسعر ثم أُلغِى قبل الحفظ (فرصة بيع حقيقية ضائعة). القيمة = مجموع أسعار الأسطر المُلغاة.
          </p>
        </div>
      )}
    </section>
  )
}

/** Read-only drill-down: the full order (lines, payments, error, readback) from the existing detail API. */
function OrderDetailDrawer({ id, onClose }) {
  const { data: o, isLoading } = useQuery({
    queryKey: ['pos-order', id],
    queryFn: async () => (await api.get(`/pos-orders/${id}/`)).data,
  })
  return (
    <div className="fixed inset-0 bg-black/40 flex justify-start z-50" onClick={onClose}>
      <div dir="rtl" className="bg-white w-[34rem] max-w-[92vw] h-full overflow-auto p-4 shadow-xl"
           onClick={e => e.stopPropagation()}>
        <div className="flex items-center justify-between mb-3">
          <h2 className="font-bold flex items-center gap-2"><Icon name="search" size={18} /> تفاصيل الأمر POS-{id}</h2>
          <div className="flex items-center gap-2">
            <WhatsAppShareButton type="pos_order" docId={id} size="sm" label="إيصال واتساب" />
            <button onClick={onClose} className="text-gray-400 hover:text-gray-700"><Icon name="x" size={18} /></button>
          </div>
        </div>
        {isLoading && <div className="text-sm text-gray-500 py-6 text-center">جارٍ التحميل…</div>}
        {o && (
          <div className="space-y-3 text-sm">
            <div className="grid grid-cols-2 gap-2">
              <Field label="الحالة" value={o.status} />
              <Field label="النوع" value={o.doc_kind} />
              <Field label="القناة" value={o.channel} />
              <Field label="العميل" value={o.softech_pic || o.customer_name || '—'} />
              <Field label="رقم SOFTECH" value={o.softech_docnumber || '—'} />
              <Field label="القيمة" value={money(o.doc_value)} />
            </div>
            {o.erp_error && (
              <div className="bg-red-50 border border-red-200 rounded p-2">
                <div className="text-xs font-semibold text-red-700 mb-1">خطأ الإرسال</div>
                <pre className="text-xs whitespace-pre-wrap text-red-800">{o.erp_error}</pre>
              </div>
            )}
            <div>
              <div className="text-xs font-semibold text-gray-600 mb-1">الأصناف ({o.lines?.length || 0})</div>
              <div className="overflow-x-auto border rounded">
                <table className="w-full text-xs">
                  <thead className="bg-gray-50 text-gray-500"><tr>
                    <th className="text-right px-2 py-1">الصنف</th><th className="text-right px-2 py-1">كمية</th>
                    <th className="text-right px-2 py-1">سعر</th><th className="text-right px-2 py-1">خصم%</th>
                  </tr></thead>
                  <tbody>
                    {(o.lines || []).map((l, i) => (
                      <tr key={i} className="border-t">
                        <td className="px-2 py-1">{l.item_name || l.softech_itemcode}</td>
                        <td className="px-2 py-1 tabular-nums">{l.qty}</td>
                        <td className="px-2 py-1 tabular-nums">{Number(l.item_sale_price || 0).toFixed(2)}</td>
                        <td className="px-2 py-1 tabular-nums">{l.cust_discp || 0}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
            {(o.payments?.length > 0) && (
              <div>
                <div className="text-xs font-semibold text-gray-600 mb-1">السداد</div>
                <ul className="text-xs space-y-0.5">
                  {o.payments.map((p, i) => (
                    <li key={i} className="flex justify-between border-b py-0.5">
                      <span>{p.pay_type}</span><span className="tabular-nums">{money(p.amount)}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}

function Field({ label, value }) {
  return (
    <div className="border rounded px-2 py-1">
      <div className="text-[10px] text-gray-400">{label}</div>
      <div className="font-medium">{String(value ?? '—')}</div>
    </div>
  )
}
