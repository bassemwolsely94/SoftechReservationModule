/**
 * ReplicationAuditPanel — audits HQ↔branch item replication over the last N days.
 * Catches changes made via the module AND direct SOFTECH edits that a down
 * branch missed, shows the source of each change, and force-repairs gaps.
 */
import { useState, useMemo, useCallback } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { pricingApprovalsApi } from '../../api/client'
import useSortableRows from '../../hooks/useSortableRows'
import SortTh from '../../components/SortTh'
import ColumnOrderReset from '../../components/ColumnOrderReset'
import useColumnOrder from '../../hooks/useColumnOrder'
import MultiSelectFilter from '../../components/MultiSelectFilter'
import useRowSelection from '../../hooks/useRowSelection'
import useActedRows from '../../hooks/useActedRows'
import SelectionBar from '../../components/SelectionBar'
import SelectAllBox from '../../components/SelectAllBox'
import { settleBulk } from '../../utils/bulkSettle'
import { useConfirm } from '../../components/InlineConfirm'

function fmtDate(s) {
  if (!s) return '—'
  return new Date(s).toLocaleString('ar-EG', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
}

const SRC_STYLE = {
  module: 'bg-blue-100 text-blue-700 border-blue-200',
  direct: 'bg-purple-100 text-purple-700 border-purple-200',
}
const STATUS_STYLE = {
  stale:       'bg-amber-100 text-amber-800',
  unreachable: 'bg-red-100 text-red-700',
  repaired:    'bg-emerald-100 text-emerald-700',
}
const STATUS_LABEL = { stale: 'متأخر', unreachable: 'فرع متوقف', repaired: 'تم الإصلاح' }
// gap filters are multi-select (none ticked = all); sent as ?status=stale,unreachable
const STATUS_OPTIONS = Object.entries(STATUS_LABEL).map(([code, name]) => ({ code, name }))
const SOURCE_OPTIONS = [{ code: 'direct', name: 'تعديل مباشر Softech' }, { code: 'module', name: 'وحدة الموافقات' }]

const getGapKey = g => g.id
const ITEM_ERROR = {
  repaired_recently: 'اتعمل له إصلاح من قريب',
  busy: 'في إصلاح شغّال دلوقتي — جرّب بعد شوية',
  item_not_found: 'الصنف مش موجود في SOFTECH',
  replication_repair_disabled: 'إصلاح النسخ متوقف من الإعدادات',
  push_not_requested: 'الدفع المباشر مش مسموح',
}

// The repair answers per ITEM (`detail` keyed by item_softech_id), not per gap: every ticked gap takes the
// result of its item. An item with no result, or one that neither restamped nor pushed, is failed — never done.
export function settleGaps(gapIds, gapsById, detail) {
  const done = []
  const failed = []
  for (const id of gapIds) {
    const res = detail?.[gapsById.get(id)?.item_softech_id]
    if (!res) { failed.push({ id, detail: 'لم يصل رد من السيرفر' }); continue }
    const ok = !res.error && !res.restamp_error && (res.restamped || Object.keys(res.pushed || {}).length > 0)
    if (ok) done.push(id)
    else failed.push({ id, detail: ITEM_ERROR[res.error] || res.error || res.restamp_error || 'لم تتم إعادة المزامنة' })
  }
  return { done, failed }
}

export default function ReplicationAuditPanel() {
  const qc = useQueryClient()
  const [days, setDays] = useState(30)
  const [activeScan, setActiveScan] = useState(null)
  const [filter, setFilter] = useState({ status: [], source_channel: [] })
  const filterParams = Object.fromEntries(
    Object.entries(filter).filter(([, v]) => v.length).map(([k, v]) => [k, v.join(',')]))
  const [failedBy, setFailedBy] = useState({ key: '', map: {} })
  const { confirm: confirmInline, ui: confirmUi } = useConfirm()
  const [toast, setToast] = useState(null)   // { type, msg }

  function showToast(type, msg) {
    setToast({ type, msg })
    setTimeout(() => setToast(null), 7000)
  }

  const { data: scans } = useQuery({
    queryKey: ['repl-scans'],
    queryFn: () => pricingApprovalsApi.scans().then(r => r.data),
  })

  const { data: detail, isFetching } = useQuery({
    queryKey: ['repl-scan', activeScan, filterParams],
    queryFn: () => pricingApprovalsApi.scanDetail(activeScan, filterParams).then(r => r.data),
    enabled: !!activeScan,
  })

  // the all-gaps button restamps every unrepaired gap of the scan, whatever the filters show: count them
  // from the scan itself (one extra read of the same endpoint, only while a filter hides some gaps)
  const filterActive = Object.keys(filterParams).length > 0
  const { data: fullDetail } = useQuery({
    queryKey: ['repl-scan', activeScan, {}],
    queryFn: () => pricingApprovalsApi.scanDetail(activeScan, {}).then(r => r.data),
    enabled: !!activeScan && filterActive,
  })
  const scanGaps = (filterActive ? fullDetail : detail)?.gaps
  const unrepairedInScan = scanGaps ? scanGaps.filter(g => g.status !== 'repaired').length : null

  const runScan = useMutation({
    mutationFn: () => pricingApprovalsApi.runScan(days),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ['repl-scans'] }); setActiveScan(r.data.id)
      showToast('info', `اكتمل الفحص #${r.data.id}: ${r.data.items_with_gaps} صنف بها فجوات من ${r.data.items_checked} مفحوص`)
    },
  })

  const repair = useMutation({
    mutationFn: (body) => pricingApprovalsApi.repair(body),
    onSuccess: (r, body) => {
      qc.invalidateQueries({ queryKey: ['repl-scan', activeScan] })
      const d = r.data || {}
      if (body.gap_ids) {
        // each ticked gap takes its item's result: done ones fade, failed ones stay ticked with the reason
        const { done, failed } = settleGaps(body.gap_ids, new Map(serverGaps.map(g => [g.id, g])), d.detail)
        const map = settleBulk({ done, failed }, {
          selection: sel, acted, rowOf: id => serverGaps.find(g => g.id === id), doneResult: 'restamped',
        })
        setFailedBy({ key: resetKey, map })
      } else {
        sel.clear()
      }
      const requeued = d.items_repaired_attempted ?? 0
      const confirmed = d.gaps_confirmed_repaired ?? 0
      let msg = `✓ تمت إعادة جدولة ${requeued} ${requeued === 1 ? 'صنف' : 'أصناف'} للدورة التالية (~٣٠ د)`
      if (confirmed > 0) msg += ` — وتأكدت ${confirmed} فجوة فوراً`
      msg += '. أعد الفحص بعد الدورة للتأكيد النهائي.'
      showToast('success', msg)
    },
    onError: () => showToast('error', 'تعذّر تنفيذ إعادة المزامنة — حاول مرة أخرى'),
  })

  const { sorted: sortedScans, headerProps: scanHp } = useSortableRows(scans || [], {
    getValue: (s, k) => (k === 'branches_down' ? (s.branches_down || []).length : s[k]),
  })
  const serverGaps = useMemo(() => detail?.gaps || [], [detail])
  // scan and both gap filters clear the ticks and the faded rows (a hidden gap is never sent)
  const resetKey = `${activeScan}|${filter.status.join(',')}|${filter.source_channel.join(',')}`
  const acted = useActedRows({ rows: serverGaps, getKey: getGapKey, resetKey })
  const { actedOf } = acted
  const { sorted: gaps, headerProps: gapHp } = useSortableRows(acted.rows, {
    getValue: (g, k) => (k === 'diff' ? Object.keys(g.diff_summary || {}).filter(x => x !== '_missing').join('، ') : g[k]),
  })
  const isSelectable = useCallback(g => g.status !== 'repaired' && !actedOf(g.id), [actedOf])
  const sel = useRowSelection({ rows: gaps, getKey: getGapKey, isSelectable, resetKey })
  const failures = failedBy.key === resetKey ? failedBy.map : {}
  const selItems = useMemo(
    () => new Set(gaps.filter(g => sel.selected.has(g.id)).map(g => g.item_softech_id)).size,
    [gaps, sel.selected])
  const repairAll = async () => {
    const n = unrepairedInScan
    if (!await confirmInline(
      `إعادة ختم كل الفجوات غير المُصلَحة في الفحص #${activeScan} (${n} فجوة) في SOFTECH.\n` +
      'الإصلاح بيتعمل للصنف في كل الفروع، وبينتشر في الدورة التالية (~٣٠ د). متابعة؟',
      { confirmLabel: 'إعادة المزامنة' },
    )) return
    repair.mutate({ scan_id: activeScan, mode: 'restamp' })
  }
  const scanCo = useColumnOrder('pricing.replication.scans', [
    { key: 'id', label: 'الفحص', type: 'number', td: 'px-3 py-2', cell: s => <>#{s.id} {s.is_scheduled && <span className="text-xs text-gray-400">(مجدول)</span>}</> },
    { key: 'days_window', label: 'النافذة', type: 'number', td: 'px-3 py-2', cell: s => <>{s.days_window}ي</> },
    { key: 'items_checked', label: 'مفحوصة', type: 'number', td: 'px-3 py-2', cell: s => s.items_checked },
    { key: 'items_ok', label: 'متطابقة', type: 'number', td: 'px-3 py-2 text-emerald-600', cell: s => s.items_ok },
    { key: 'items_with_gaps', label: 'بها فجوات', type: 'number', td: 'px-3 py-2 font-semibold text-amber-700', cell: s => s.items_with_gaps },
    { key: 'branches_down', label: 'فروع متوقفة', type: 'number', td: 'px-3 py-2',
      cell: s => (s.branches_down?.length ? <span className="text-red-600">{s.branches_down.join(', ')}</span> : '—') },
    { key: 'started_at', label: 'الوقت', type: 'date', td: 'px-3 py-2 text-xs text-gray-500', cell: s => fmtDate(s.started_at) },
  ])
  const gapCo = useColumnOrder('pricing.replication.gaps', [
    { key: 'sel', label: <SelectAllBox selection={sel} label="تحديد الكل" />, pinned: true, th: 'px-3 py-2 w-8', td: 'px-3 py-2',
      cell: g => (isSelectable(g) && <input type="checkbox" aria-label="تحديد" {...sel.boxProps(g)} />) },
    { key: 'item_name', label: 'الصنف', type: 'text', td: 'px-3 py-2', cell: g => (<>
      <div className="font-medium text-gray-800 break-words max-w-[160px]">{g.item_name}</div>
      <div className="text-xs text-gray-400 font-mono">{g.item_softech_id}</div>
      {actedOf(g.id) && <div className="text-[11px] text-emerald-700">✓ اتعمل له إعادة ختم — بانتظار الدورة</div>}
      {failures[g.id] !== undefined && <div className="text-[11px] text-amber-700">{failures[g.id]}</div>}
    </>) },
    { key: 'branch_code', label: 'الفرع', type: 'text', td: 'px-3 py-2', cell: g => (<>
      <span className="font-mono text-xs">{g.branch_code}</span>
      <div className="text-xs text-gray-400 truncate max-w-[120px]">{g.branch_name}</div>
    </>) },
    { key: 'source_display', label: 'مصدر التعديل', type: 'text', td: 'px-3 py-2', cell: g => (<>
      <span className={`text-xs px-2 py-0.5 rounded-full border ${SRC_STYLE[g.source_channel]}`}>
        {g.source_display}
      </span>
      <div className="text-xs text-gray-500 mt-0.5">{g.source_user}</div>
    </>) },
    { key: 'diff', label: 'الفروق', type: 'text', td: 'px-3 py-2 text-xs',
      cell: g => Object.keys(g.diff_summary || {}).filter(k => k !== '_missing').join('، ') || (g.diff_summary?._missing ? 'الصنف غير موجود بالفرع' : '—') },
    { key: 'hq_itemlastupdate', label: 'HQ / الفرع', type: 'date', td: 'px-3 py-2 text-xs text-gray-500 whitespace-nowrap', cell: g => (<>
      <div>{fmtDate(g.hq_itemlastupdate)}</div>
      <div className="text-red-500">{fmtDate(g.branch_itemlastupdate)}</div>
    </>) },
    { key: 'status', label: 'الحالة', type: 'text', td: 'px-3 py-2', cell: g => (
      <span className={`text-xs px-2 py-0.5 rounded-full ${STATUS_STYLE[g.status]}`}>
        {STATUS_LABEL[g.status]}
      </span>) },
  ])

  return (
    <div className="space-y-4" dir="rtl">
      {confirmUi}
      {/* Toast */}
      {toast && (
        <div className="fixed top-4 left-1/2 -translate-x-1/2 z-[60] max-w-md w-[92%]">
          <div className={`rounded-xl shadow-lg border px-4 py-3 text-sm flex items-start gap-2 ${
            toast.type === 'success' ? 'bg-emerald-600 text-white border-emerald-700' :
            toast.type === 'error'   ? 'bg-red-600 text-white border-red-700' :
                                       'bg-blue-600 text-white border-blue-700'}`}>
            <span className="flex-1 leading-relaxed">{toast.msg}</span>
            <button onClick={() => setToast(null)} className="text-white/80 hover:text-white text-lg leading-none">✕</button>
          </div>
        </div>
      )}
      {/* Run scan */}
      <div className="bg-white rounded-xl border border-gray-200 p-4 flex items-center gap-3 flex-wrap">
        <span className="text-sm font-semibold text-gray-700">تدقيق النسخ المتماثل لآخر</span>
        <select value={days} onChange={e => setDays(+e.target.value)}
          className="border border-gray-300 rounded-lg px-2 py-1.5 text-sm">
          {[7, 14, 30, 60, 90].map(d => <option key={d} value={d}>{d} يوم</option>)}
        </select>
        <button data-tour="pricing-approvals-replication-scan" onClick={() => runScan.mutate()} disabled={runScan.isPending}
          className="bg-blue-600 hover:bg-blue-700 text-white text-sm font-medium px-4 py-2 rounded-lg disabled:opacity-60">
          {runScan.isPending ? 'جاري الفحص…' : 'تشغيل الفحص الآن'}
        </button>
        <span className="text-xs text-gray-400">
          يكتشف تعديلات الوحدة <b>والتعديلات المباشرة في Softech</b> التي لم تصل لكل الفروع
        </span>
        <ColumnOrderReset isCustom={scanCo.isCustom} reset={scanCo.reset} />
      </div>

      {/* Scan history */}
      <div className="bg-white rounded-xl border border-gray-200 overflow-hidden">
        <table className="w-full text-sm">
          <thead><tr className="bg-gray-50 text-right border-b">
            {scanCo.ordered.map(c => (
              <SortTh key={c.key} {...scanHp(c.key, c.type)} colProps={scanCo.colProps(c.key)} dropTarget={scanCo.dropTarget}
                className="px-3 py-2 text-xs text-gray-500">{c.label}</SortTh>))}
          </tr></thead>
          <tbody>
            {sortedScans.map(s => (
              <tr key={s.id} onClick={() => setActiveScan(s.id)}
                className={`border-b border-gray-100 cursor-pointer hover:bg-blue-50 ${activeScan === s.id ? 'bg-blue-50' : ''}`}>
                {scanCo.ordered.map(c => <td key={c.key} className={c.td}>{c.cell(s)}</td>)}
              </tr>
            ))}
            {!scans?.length && <tr><td colSpan={scanCo.ordered.length} className="text-center py-8 text-gray-400 text-sm">لا توجد فحوصات — شغّل الفحص أعلاه</td></tr>}
          </tbody>
        </table>
      </div>

      {/* Gaps of selected scan */}
      {activeScan && (
        <div className="bg-white rounded-xl border border-gray-200 overflow-hidden">
          <div className="p-3 border-b border-gray-100 flex items-center gap-2 flex-wrap">
            <h3 className="text-sm font-bold text-gray-800">فجوات الفحص #{activeScan}</h3>
            <MultiSelectFilter className="w-[170px]" showCode={false} allLabel="كل المصادر" menuClassName="min-w-[200px]"
              dataTour="pricing-approvals-replication-filters"
              options={SOURCE_OPTIONS} selected={filter.source_channel} onChange={v => setFilter(f => ({ ...f, source_channel: v }))} />
            <MultiSelectFilter className="w-[150px]" showCode={false} allLabel="كل الحالات"
              options={STATUS_OPTIONS} selected={filter.status} onChange={v => setFilter(f => ({ ...f, status: v }))} />
            <ColumnOrderReset isCustom={gapCo.isCustom} reset={gapCo.reset} />
            <div className="flex-1" />
            <button data-tour="pricing-approvals-replication-repair" onClick={repairAll}
              disabled={repair.isPending || !unrepairedInScan}
              className="bg-amber-600 hover:bg-amber-700 text-white text-xs px-3 py-1.5 rounded-lg disabled:opacity-60">
              {`إعادة مزامنة كل فجوات الفحص (${unrepairedInScan ?? '…'})`}
            </button>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr className="bg-gray-50 text-right border-b">
                {gapCo.ordered.map(c => (
                  <SortTh key={c.key} {...(c.type ? gapHp(c.key, c.type) : {})} colProps={gapCo.colProps(c.key)} dropTarget={gapCo.dropTarget}
                    className={c.th || 'px-3 py-2 text-xs text-gray-500'}>{c.label}</SortTh>))}
              </tr></thead>
              <tbody>
                {isFetching && <tr><td colSpan={gapCo.ordered.length} className="text-center py-6 text-gray-400 text-sm">جاري التحميل…</td></tr>}
                {!isFetching && gaps.map(g => (
                  <tr key={g.id} className={`border-b border-gray-100 hover:bg-gray-50 ${actedOf(g.id) ? 'opacity-50' : ''} ${sel.isSelected(g.id) ? 'bg-emerald-50/60' : ''}`}>
                    {gapCo.ordered.map(c => <td key={c.key} className={c.td}>{c.cell(g)}</td>)}
                  </tr>
                ))}
                {!isFetching && !gaps.length &&
                  <tr><td colSpan={gapCo.ordered.length} className="text-center py-8 text-emerald-600 text-sm">✓ لا توجد فجوات — كل الفروع متزامنة</td></tr>}
              </tbody>
            </table>
          </div>
          <SelectionBar selection={sel} testId="replication-bulk-bar">
            <span className="text-xs text-gray-600">
              {sel.count} فجوة · {selItems} صنف (الإصلاح بيتعمل للصنف في كل الفروع)
            </span>
            <button data-tour="pricing-approvals-replication-resync-selected" onClick={() => repair.mutate({ gap_ids: [...sel.selected], mode: 'restamp' })}
              disabled={repair.isPending}
              className="bg-emerald-600 hover:bg-emerald-700 text-white text-xs px-3 py-1.5 rounded-lg disabled:opacity-60">
              إعادة المزامنة المحددة ({sel.count}) — الدورة التالية
            </button>
            <button data-tour="pricing-approvals-replication-fix-now-selected" onClick={() => repair.mutate({ gap_ids: [...sel.selected], mode: 'both' })}
              disabled={repair.isPending}
              className="bg-blue-600 hover:bg-blue-700 text-white text-xs px-3 py-1.5 rounded-lg disabled:opacity-60">
              إصلاح فوري + الدورة
            </button>
          </SelectionBar>
        </div>
      )}
    </div>
  )
}
