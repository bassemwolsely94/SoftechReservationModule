/**
 * pages/PurchasingDashboard.jsx
 *
 * Purchasing Optimization Engine — main dashboard.
 *
 * Tabs:
 *   📦 الشبكة (ABC)  — Cross-branch aggregated view with ABC Pareto table
 *   🏭 بالفرع        — Per-branch breakdown with needs-purchase filter
 *
 * Features:
 *   • Summary cards (A/B/C item counts, total gap value, coverage health)
 *   • ABC tab strips (A / B / C / X / كل الأصناف)
 *   • Sortable, searchable table
 *   • Live "needs purchase" toggle
 *   • Admin trigger button to kick off a fresh engine run
 *   • Last-run status badge
 */
import { Fragment, useState, useCallback, useRef, useEffect, useMemo } from 'react'
import { useQuery, useMutation, useQueryClient, keepPreviousData } from '@tanstack/react-query'
import { purchasingApi, branchesApi, syncApi, exportJobsApi } from '../api/client'
import useAuthStore from '../store/authStore'
import useHelpTab from '../help/useHelpTab'
import { fa } from '../utils/flowArrow'
import { useToast } from '../components/ui'
import { useConfirm } from '../components/InlineConfirm'
import { SortIcon } from '../components/DataTable'
import useSortableRows from '../hooks/useSortableRows'
import useClosedBranches from '../hooks/useClosedBranches'
import useExportJob from '../hooks/useExportJob'
import ExportJobStatus from '../components/ExportJobStatus'
import SharedSortTh from '../components/SortTh'
import MultiSelectFilter from '../components/MultiSelectFilter'
import BranchMultiSelect from '../components/BranchMultiSelect'
import SavedViewsMenu from '../components/SavedViewsMenu'
import Popover from '../components/Popover'
import ColumnOrderReset from '../components/ColumnOrderReset'
import useColumnOrder from '../hooks/useColumnOrder'
import useActedRows from '../hooks/useActedRows'
import useKeepPlace from '../hooks/useKeepPlace'
import usePagedList from '../hooks/usePagedList'
import ListCount from '../components/ListCount'
import useFillHeight from '../hooks/useFillHeight'
import useGridKeyboard from '../hooks/useGridKeyboard'
import useSavedViews, { pickKnown } from '../hooks/useSavedViews'
import { wildcardMatch } from '../utils/wildcard'

// ── Column-resize hook ────────────────────────────────────────────────────────
// useColWidths(columns: [{key, width}]) → [widths {key: px}, onResizeStart(e, key)]
// Widths are keyed by column, so a width follows its column when the user moves it.
function useColWidths(columns) {
  const [resized, setResized] = useState({})   // only the widths the user dragged
  const dragRef = useRef(null)
  const widths = {}
  for (const c of columns) widths[c.key] = resized[c.key] ?? c.width
  const widthsRef = useRef(widths)
  widthsRef.current = widths

  const onResizeStart = useCallback((e, key) => {
    e.preventDefault()
    e.stopPropagation()
    dragRef.current = { key, startX: e.clientX, startW: widthsRef.current[key] || 60 }

    const onMove = ev => {
      if (!dragRef.current) return
      const { key: k, startX, startW } = dragRef.current
      const newW = Math.max(60, startW + ev.clientX - startX)
      setResized(prev => ({ ...prev, [k]: newW }))
    }
    const onUp = () => {
      dragRef.current = null
      document.removeEventListener('mousemove', onMove)
      document.removeEventListener('mouseup', onUp)
    }
    document.addEventListener('mousemove', onMove)
    document.addEventListener('mouseup', onUp)
  }, [])

  return [widths, onResizeStart]
}

// ── Helpers ───────────────────────────────────────────────────────────────────

// The export-progress panel stays up until the job ends; a click elsewhere must not hide it.
const NOOP = () => {}

const fmt  = (n, d = 1) => Number(n || 0).toLocaleString('en-US', { maximumFractionDigits: d })
const fmtP = (n)        => Number(n || 0).toFixed(1) + '%'

const ABC_LABELS = { A: 'أ', B: 'ب', C: 'ج', X: 'بلا مبيعات' }
const ABC_COLORS = {
  A: 'bg-emerald-100 text-emerald-800 ring-emerald-300',
  B: 'bg-blue-100   text-blue-800    ring-blue-300',
  C: 'bg-amber-100  text-amber-700   ring-amber-300',
  X: 'bg-gray-100   text-gray-500    ring-gray-200',
}

const STOCK_COLORS = {
  نفد:    'bg-red-100    text-red-700    ring-red-200',
  حرج:   'bg-orange-100 text-orange-700 ring-orange-200',
  منخفض: 'bg-yellow-100 text-yellow-700 ring-yellow-200',
  مقبول: 'bg-blue-100   text-blue-700   ring-blue-200',
  جيد:   'bg-green-100  text-green-700  ring-green-200',
}

function AbcBadge({ cls }) {
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded text-xs font-bold ring-1 ${ABC_COLORS[cls] || ABC_COLORS.X}`}>
      {cls}
    </span>
  )
}

/**
 * MarginCell — color-coded margin badge.
 * Thresholds (standard pharmacy gross margins):
 *   ≥ 40%  → green   (healthy margin)
 *   20-39% → amber   (moderate — typical branded drugs)
 *   < 20%  → red     (tight margin)
 *   null   → gray "—"
 */
function MarginCell({ pct, title }) {
  if (pct == null) {
    return <span className="text-gray-300 text-xs">—</span>
  }
  const color = pct >= 40
    ? 'text-green-700 bg-green-50'
    : pct >= 20
      ? 'text-amber-700 bg-amber-50'
      : 'text-red-700 bg-red-50'
  return (
    <span
      className={`inline-block px-1.5 py-0.5 rounded text-xs font-semibold ${color}`}
      title={title}
    >
      {pct.toFixed(1)}%
    </span>
  )
}

function StockBadge({ status }) {
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded text-xs font-medium ring-1 ${STOCK_COLORS[status] || 'bg-gray-100 text-gray-500'}`}>
      {status}
    </span>
  )
}

function SummaryCard({ label, value, sub, color = 'brand' }) {
  const colors = {
    brand:  'bg-brand-50   border-brand-100  text-brand-700',
    green:  'bg-green-50   border-green-100  text-green-700',
    amber:  'bg-amber-50   border-amber-100  text-amber-700',
    red:    'bg-red-50     border-red-100    text-red-700',
  }
  return (
    <div className={`rounded-xl border p-4 ${colors[color]}`}>
      <div className="text-xs font-medium opacity-70">{label}</div>
      <div className="text-2xl font-black mt-1">{value}</div>
      {sub && <div className="text-xs opacity-60 mt-0.5">{sub}</div>}
    </div>
  )
}

// ── Run status header ─────────────────────────────────────────────────────────
//
//   run         = latest SUCCESSFUL run — drives the table data shown on screen.
//   lastAttempt = most recent run of ANY status — lets us warn when a newer run
//                 failed/was partial while the displayed data is still the older
//                 successful one.
//
// Three distinct signals, kept visually separate:
//   • RUN outcome + real run timestamp (date AND time it executed).
//   • DATA source (SOFTECH live vs PG cached) — a data-source note, NOT a failure.
//   • A red warning chip when a later attempt failed / did not finish cleanly.

const _fmtDateTime = (dt) =>
  dt
    ? new Date(dt).toLocaleString('en-GB', {
        day: '2-digit', month: 'short', year: 'numeric',
        hour: '2-digit', minute: '2-digit', hour12: false,
      })
    : '—'

const _fmtDate = (dt) =>
  dt ? new Date(dt).toLocaleDateString('en-GB', { day: '2-digit', month: 'short' }) : '—'

function RunStatusBadge({ run, lastAttempt }) {
  if (!run) return null

  // When did the displayed (successful) run actually execute?
  const ranAt = _fmtDateTime(run.finished_at || run.started_at)
  const secs  = run.duration_seconds != null ? ` · ${Math.round(run.duration_seconds)}ث` : ''

  // Data source is separate from run success.
  const src = run.softech_available
    ? { icon: '🟢', label: 'SOFTECH مباشر', cls: 'bg-green-50 text-green-700 ring-green-200' }
    : { icon: '💾', label: 'بيانات مخزّنة (PG)', cls: 'bg-amber-50 text-amber-700 ring-amber-200' }

  // Did a NEWER attempt fail / not finish cleanly while we still show the old data?
  const failedLater =
    lastAttempt &&
    lastAttempt.id !== run.id &&
    ['failed', 'partial', 'running'].includes(lastAttempt.status) &&
    new Date(lastAttempt.started_at) > new Date(run.started_at)

  const failInfo = failedLater
    ? {
        running: { icon: '⏳', text: 'تشغيل جارٍ الآن' },
        partial: { icon: '⚠',  text: `تشغيل ${_fmtDateTime(lastAttempt.finished_at || lastAttempt.started_at)} اكتمل جزئياً` },
        failed:  { icon: '⛔', text: `فشل تشغيل ${_fmtDateTime(lastAttempt.finished_at || lastAttempt.started_at)}` },
      }[lastAttempt.status]
    : null

  // Sales-data horizon: the latest sale the engine actually saw. Warn when it
  // lags the run — recommendations computed on stale sales are unreliable.
  let saleInfo = null
  if (run.data_through_date) {
    const dt   = new Date(run.data_through_date)
    const ref  = new Date(run.finished_at || run.started_at || Date.now())
    const days = Math.max(0, Math.floor((ref - dt) / 86_400_000))
    const cls  = days <= 2 ? 'bg-gray-50 text-gray-500 ring-gray-200'
               : days <= 7 ? 'bg-amber-100 text-amber-800 ring-amber-300'
               :             'bg-red-100 text-red-700 ring-red-300'
    saleInfo = { days, cls, warn: days > 2, date: _fmtDate(run.data_through_date) }
  }

  return (
    <div className="flex items-center gap-2 flex-wrap justify-end">
      {/* Run outcome + real timestamp */}
      <div
        className="text-xs px-3 py-1 rounded-full font-medium bg-green-100 text-green-700 ring-1 ring-green-200"
        title={`آخر تشغيل ناجح · بيانات حتى ${_fmtDate(run.calc_date)}`}
      >
        ✅ آخر تشغيل ناجح: {ranAt}{secs}
      </div>

      {/* Data source (SOFTECH vs cached) */}
      <div className={`text-xs px-2.5 py-1 rounded-full font-medium ring-1 ${src.cls}`}>
        {src.icon} المصدر: {src.label}
      </div>

      {/* Sales-data horizon + staleness warning */}
      {saleInfo ? (
        <div
          className={`text-xs px-2.5 py-1 rounded-full font-semibold ring-1 ${saleInfo.cls}`}
          title={`أحدث تاريخ مبيعات في البيانات المُستخدمة. المبيعات يجب أن تُزامَن ثم يُعاد تشغيل المحرك.`}
        >
          {saleInfo.warn ? '⚠' : '📅'} المبيعات حتى {saleInfo.date}
          {saleInfo.warn && ` — متأخرة ${saleInfo.days} يوم`}
        </div>
      ) : (
        <div className="text-xs px-2.5 py-1 rounded-full font-medium bg-gray-50 text-gray-500 ring-1 ring-gray-200">
          📅 بيانات حتى {_fmtDate(run.calc_date)}
        </div>
      )}

      {/* Warning: a newer run failed / is still running */}
      {failInfo && (
        <div
          className={`text-xs px-3 py-1 rounded-full font-semibold ring-1 ${
            lastAttempt.status === 'running'
              ? 'bg-blue-100 text-blue-700 ring-blue-200 animate-pulse'
              : lastAttempt.status === 'partial'
                ? 'bg-amber-100 text-amber-800 ring-amber-300'
                : 'bg-red-100 text-red-700 ring-red-300'
          }`}
          title={lastAttempt.error_message || ''}
        >
          {failInfo.icon} {failInfo.text}
        </div>
      )}
    </div>
  )
}

// ── Engine Run Progress Banner ────────────────────────────────────────────────
//
// Shown whenever there is an active (running) DemandCalculationRun.
// Polls the /runs/active/ endpoint and derives phase from mid-run fields:
//   Phase 1  rows_synced == 0              → SOFTECH sync in progress
//   Phase 2  rows_synced > 0, rows_written == 0 → calculation in progress
//   Phase 3  rows_written > 0              → persist + transfer recs
//
// Progress %  is time-based with an estimated ceiling per lookback window:
//   full (365d) ≈ 8 min  |  mid (~30–60d) ≈ 90 s  |  quick (<30d) ≈ 40 s
// Caps at 95 % until the run actually completes.

function EngineRunProgress({ run }) {
  const [elapsed, setElapsed] = useState(0)

  // Tick elapsed seconds from started_at
  useEffect(() => {
    if (!run?.started_at) return
    const start = new Date(run.started_at).getTime()
    const tick = () => setElapsed(Math.floor((Date.now() - start) / 1000))
    tick()
    const id = setInterval(tick, 1000)
    return () => clearInterval(id)
  }, [run?.started_at])

  if (!run) return null

  const lookback    = run.sync_lookback_days || 3
  const isFullSync  = lookback >= 300
  const estimatedS  = isFullSync ? 480 : lookback >= 30 ? 90 : 40

  const rowsSynced  = run.rows_synced  || 0
  const rowsWritten = run.rows_written || 0

  // Catch-up backfill phase: server reports real chunk-based % on run.progress,
  // shown as a determinate bar BEFORE the engine's own sync/calc phases begin.
  const bf         = run.progress || {}
  const isBackfill = bf.phase === 'backfill'

  const pct = isBackfill
    ? Math.min(Math.max(bf.pct || 0, 1), 99)
    : Math.min(Math.round(elapsed / estimatedS * 100), 95)

  // Phase indicator (backfill = phase 0, precedes sync)
  const phase = isBackfill ? 0 : rowsWritten > 0 ? 3 : rowsSynced > 0 ? 2 : 1
  const phaseLabel = isBackfill
    ? (bf.message || 'تعويض المبيعات المتأخرة على دفعات...')
    : phase === 1
      ? (isFullSync ? 'مزامنة SOFTECH (365 يوم) — قد تستغرق 5 – 8 دقائق...' : 'مزامنة البيانات من SOFTECH...')
      : phase === 2
        ? `حساب المعدلات والتصنيف لـ ${rowsSynced.toLocaleString('en-US')} صف...`
        : `حفظ ${rowsWritten.toLocaleString('en-US')} صف وتوليد توصيات التحويل...`

  const mins = Math.floor(elapsed / 60)
  const secs = String(elapsed % 60).padStart(2, '0')
  const elapsedStr = elapsed >= 60 ? `${mins}:${secs} دقيقة` : `${elapsed} ثانية`

  // Step dots: filled=done, pulsing=current, empty=future
  const steps = [
    { label: 'تعويض',  done: phase > 0, active: isBackfill },
    { label: 'مزامنة',  done: phase > 1, active: phase === 1 },
    { label: 'حساب',    done: phase > 2, active: phase === 2 },
    { label: 'حفظ',     done: false,     active: phase === 3 },
  ]

  return (
    <div className="bg-slate-900 text-white px-5 py-3 border-b border-slate-700" dir="rtl">
      <div className="flex items-center justify-between gap-4 mb-2 flex-wrap">

        {/* Left: pulse dot + title + full-sync badge */}
        <div className="flex items-center gap-2.5">
          <span className="relative flex h-2.5 w-2.5">
            <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-blue-400 opacity-75" />
            <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-blue-500" />
          </span>
          <span className="text-sm font-bold text-white">
            {isBackfill ? '⟳ مزامنة التعويض' : '⚡ المحرك يعمل'}
          </span>
          {isBackfill && (
            <span className="text-[11px] bg-cyan-700 text-cyan-100 px-2 py-0.5 rounded-full font-semibold">
              تعويض المبيعات المتأخرة
            </span>
          )}
          {!isBackfill && isFullSync && (
            <span className="text-[11px] bg-blue-700 text-blue-200 px-2 py-0.5 rounded-full font-semibold">
              مزامنة كاملة 365 يوم
            </span>
          )}
        </div>

        {/* Right: step trail + elapsed */}
        <div className="flex items-center gap-4 text-xs">
          <div className="flex items-center gap-2">
            {steps.map((s, i) => (
              <span key={i} className="flex items-center gap-1">
                <span className={`w-2 h-2 rounded-full ${
                  s.done   ? 'bg-green-400' :
                  s.active ? 'bg-blue-400 animate-pulse' :
                             'bg-slate-600'
                }`} />
                <span className={s.done ? 'text-green-400' : s.active ? 'text-blue-300' : 'text-slate-500'}>
                  {s.label}
                </span>
                {i < steps.length - 1 && <span className="text-slate-600 mx-0.5">›</span>}
              </span>
            ))}
          </div>
          <span className="text-slate-400 tabular-nums">منذ {elapsedStr}</span>
        </div>
      </div>

      {/* Progress bar */}
      <div className="h-1.5 bg-slate-700 rounded-full overflow-hidden my-1.5">
        <div
          className="h-full rounded-full bg-gradient-to-l from-cyan-400 to-blue-500 transition-all duration-1000 ease-out"
          style={{ width: `${pct}%` }}
        />
      </div>

      {/* Phase description + live counters */}
      <div className="flex items-center justify-between gap-2 mt-1">
        <p className="text-xs text-slate-400">{phaseLabel}</p>
        <div className="flex gap-3 text-[11px] text-slate-500 tabular-nums">
          {rowsSynced > 0 && (
            <span className="text-slate-400">
              <span className="text-slate-300 font-semibold">{rowsSynced.toLocaleString('en-US')}</span> صف مُزامَن
            </span>
          )}
          {rowsWritten > 0 && (
            <span className="text-slate-400">
              <span className="text-slate-300 font-semibold">{rowsWritten.toLocaleString('en-US')}</span> صف مُحسوب
            </span>
          )}
          <span>{pct}%</span>
        </div>
      </div>
    </div>
  )
}


// ── Seasonality (owner 2026-10-25) — the item's index for the month we are in ─────────────
// Computed on the server (apps/purchasing/seasonality.py) from 48 months of SOFTECH sales,
// bulk invoices excluded; display only — the rates do not use it.
function SeasonCell({ row }) {
  const v = row.season_index == null ? null : Number(row.season_index)
  if (v == null) return <span className="text-gray-300 text-xs" title={row.season_note || ''}>—</span>
  const up = v >= 1.15, down = v <= 0.85
  return (
    <span title={row.season_note || ''}
      className={`text-xs font-bold ${up ? 'text-emerald-700' : down ? 'text-sky-700' : 'text-gray-500'}`}>
      {up ? '▲' : down ? '▼' : ''}×{v.toFixed(2)}{row.season_stable === false ? <span className="text-amber-600"> ⚠</span> : ''}
    </span>
  )
}

function SeasonNote({ row }) {
  return <span className="text-[11px] text-gray-500 block truncate" title={row.season_note || ''}>{row.season_note || '—'}</span>
}

function SeasonalityBar({ onDone }) {
  const qc = useQueryClient()
  const q = useQuery({
    queryKey: ['purchasing-seasonality'],
    queryFn: () => purchasingApi.seasonality().then(r => r.data),
    refetchInterval: (query) => (query?.state?.data?.running ? 5000 : 120000),
  })
  const wasRunning = useRef(false)
  useEffect(() => {
    if (wasRunning.current && q.data && !q.data.running) onDone?.()
    wasRunning.current = !!q.data?.running
  }, [q.data, onDone])
  const m = useMutation({ mutationFn: () => purchasingApi.seasonalityRefresh(),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['purchasing-seasonality'] }) })
  const d = q.data
  if (!d) return null
  return (
    <div className="flex flex-wrap items-center gap-2 px-4 py-1.5 text-[11px] text-gray-500 border-b border-gray-100">
      <span title="مؤشر الموسمية = مبيعات الشهر مقارنة باتجاه 12 شهراً حوله، متوسط 3 سنوات، بعد استبعاد فواتير البيع الكبيرة">
        الموسمية: {d.at ? `محسوبة من ${d.months_back} شهراً حتى ${String(d.through || '').slice(0, 7)} · ${d.items} صنف` : 'لم تُحسب بعد'}
      </span>
      {d.can_refresh && (
        <button data-tour="purchasing-engine-seasonality" type="button" className="underline hover:text-brand-600 disabled:opacity-40"
          disabled={d.running || m.isPending} onClick={() => m.mutate()}
          title="سحب الشهور الناقصة من SOFTECH (قراءة فقط) وإعادة الحساب">⟳ تحديث الموسمية</button>)}
      {d.running && <span className="text-brand-600">{d.progress?.message || 'جارٍ الحساب…'} {d.pct != null ? `${d.pct}%` : ''}</span>}
    </div>
  )
}

// ── Aggregated (ABC) Tab ──────────────────────────────────────────────────────

// One header cell from a `columns` entry: sortable (has `field`) or plain, with its key-based
// width, resize grip and column-move props (useColumnOrder).
function ColHead({ c, ordering, onSort, widths, onResizeStart, co, stickyTop = 0 }) {
  const common = {
    align: c.align, title: c.title, stickyTop,
    width: widths ? widths[c.key] : undefined,
    onResizeStart: widths ? (e => onResizeStart(e, c.key)) : undefined,
    colProps: co.colProps(c.key), dropTarget: co.dropTarget,
  }
  return c.field
    ? <SortTh label={c.label} field={c.field} current={ordering} onSort={onSort} {...common} />
    : <PlainTh {...common}>{c.label}</PlainTh>
}

// Network columns — default order «كود» then «الصنف» (RTL: code rightmost). Widths by key.
function aggColumns(monthName) {
  return [
    { key: 'code', label: 'كود', field: 'item__softech_id', align: 'right', width: 90,
      cell: row => <td className="px-3 py-2 text-gray-400 font-mono text-xs whitespace-nowrap">{row.item_code}</td> },
    { key: 'name', label: 'الصنف', field: 'item__name', align: 'right', width: 260,
      cell: row => <td className="px-3 py-2 font-medium text-gray-900 whitespace-nowrap" title={row.item_name}>{row.item_name}</td> },
    { key: 'abc', label: 'ABC', field: 'abc_class', align: 'center', width: 70,
      cell: row => <td className="px-3 py-2 text-center"><AbcBadge cls={row.abc_class} /></td> },
    { key: 'avg', label: 'معدل/شهر', field: '-total_monthly_avg', align: 'center', width: 100,
      cell: row => <td className="px-3 py-2 text-center font-semibold">{fmt(row.total_monthly_avg)}</td> },
    { key: 'stock', label: 'مخزون', field: '-total_current_stock', align: 'center', width: 100,
      cell: row => (
        <td className={`px-3 py-2 text-center font-bold ${Number(row.total_gap) > 0 ? 'text-red-600' : 'text-green-600'}`}>
          {fmt(row.total_current_stock)}
          {row.network_cover?.warn && (
            <div data-tour="purchasing-cover-warning"
              className="mt-0.5 inline-block rounded bg-orange-100 px-1.5 text-[11px] font-semibold text-orange-800"
              title={row.network_cover.label}>
              ⚠ {row.network_cover.months != null ? `${fmt(row.network_cover.months, 1)} شهر` : 'بلا مبيعات'}
            </div>
          )}
        </td>
      ) },
    { key: 'gap', label: 'فجوة', field: '-total_gap', align: 'center', width: 100,
      cell: row => (
        <td className={`px-3 py-2 text-center font-bold ${Number(row.total_gap) > 0 ? 'text-red-600' : 'text-gray-400'}`}>
          {Number(row.total_gap) > 0 ? `+${fmt(row.total_gap)}` : '—'}
        </td>
      ) },
    { key: 'value', label: 'قيمة/شهر (ج.م)', field: '-total_monthly_value', align: 'center', width: 140,
      cell: row => <td className="px-3 py-2 text-center text-emerald-700 font-semibold">{fmt(row.total_monthly_value, 0)}</td> },
    { key: 'gross_margin', label: 'هامش م%', align: 'center', width: 90,
      title: 'هامش الربح الإجمالي = (سعر البيع − سعر الشراء) / سعر البيع',
      cell: row => (
        <td className="px-3 py-2 text-center">
          <MarginCell pct={row.std_gross_margin_pct}
            title={`هامش إجمالي قياسي | سعر الشراء: ${Number(row.cost_price||0).toFixed(3)} ج.م`} />
        </td>
      ) },
    { key: 'net_margin', label: 'هامش ص%', align: 'center', width: 90,
      title: 'هامش الربح الصافي = (متوسط سعر البيع الفعلي − سعر الشراء) / سعر البيع القياسي',
      cell: row => (
        <td className="px-3 py-2 text-center">
          <MarginCell pct={row.net_margin_pct}
            title={`هامش صافي بعد الخصم | إيرادات فعلية: ${fmt(row.total_net_sales_revenue,0)} ج.م`} />
        </td>
      ) },
    { key: 'cum', label: 'تراكمي%', field: 'cumulative_pct', align: 'center', width: 90,
      cell: row => <td className="px-3 py-2 text-center text-gray-500 text-xs">{fmtP(row.cumulative_pct)}</td> },
    { key: 'branches', label: 'فروع', align: 'center', width: 100,
      cell: row => (
        <td className="px-3 py-2 text-center text-gray-400 text-xs">
          {row.branches_with_sales}
          {row.branches_with_gap > 0 && (
            <span className="text-red-400 font-medium"> ({row.branches_with_gap} ناقص)</span>
          )}
        </td>
      ) },
    { key: 'season', label: `موسمية ${monthName}`, field: '-season_sort', align: 'center', width: 110,
      title: 'مؤشر الموسمية للشهر الحالي: ×1.00 = شهر عادي، ×1.25 = أعلى من المتوسط 25% (⚠ = السنوات غير متسقة)',
      cell: row => <td className="px-3 py-2 text-center"><SeasonCell row={row} /></td> },
    { key: 'season_note', label: 'ملاحظات الموسمية', align: 'center', width: 280,
      title: 'ملاحظات وتحفظات: عدد السنوات، اتساقها، المبيعات الكبيرة المستبعدة، والشهر التالي',
      cell: row => <td className="px-3 py-2"><SeasonNote row={row} /></td> },
  ]
}

const rowKey = r => String(r.id)
// vertical room (px) under a scroll box for the ListCount line, passed to useFillHeight as its `gap`
const LIST_COUNT_GAP = 56

export function AggregatedTab({ abcFilter, search, ordering, onSort, runId, itemFilters = {} }) {
  const advParams = buildAdvParams(itemFilters)

  const { rows, total, hasMore, loadMore, isLoadingMore, isLoading, isFetching } = usePagedList({
    queryKey: ['purchasing-agg', runId, abcFilter, search, ordering, itemFilters],
    pageSize: 200,
    getKey: rowKey,
    fetchPage: (page, pageSize, signal) => purchasingApi.aggregated({
      abc_class: abcFilter !== 'all' ? abcFilter : undefined,
      search:    search || undefined,
      ordering,
      page,
      page_size: pageSize,
      ...advParams,
    }, { signal }).then(r => r.data),
    staleTime: 5 * 60_000,
    placeholderData: keepPreviousData,
    enabled: !!runId,
  })

  const monthName = rows[0]?.season_month || ''
  const columns = aggColumns(monthName)
  const co = useColumnOrder('purchasing.network', columns)
  const [colW, onResizeStart] = useColWidths(columns)
  const boxRef = useRef(null)
  // `gap` leaves room for the count line under the box, so the box never grows a second scrollbar
  const { height } = useFillHeight(boxRef, { gap: LIST_COUNT_GAP, deps: [isLoading, co.isCustom] })
  const resetKey = JSON.stringify([abcFilter, search, ordering, itemFilters])   // no runId: a re-run keeps your place
  const { resetNote } = useKeepPlace({ containerRef: boxRef, rows, getKey: rowKey, resetKey,
                                       persistKey: 'purchasing.network' })

  if (isLoading) return <TableSkeleton />

  const totalW = co.ordered.reduce((a, c) => a + colW[c.key], 0)

  return (
    <>
    <SeasonalityBar />
    {(co.isCustom || isFetching || resetNote) && (
      <div className="px-4 py-1 flex items-center gap-3">
        {isFetching && <span className="text-xs text-gray-400 animate-pulse">جارٍ التحديث...</span>}
        {resetNote && <span className="text-xs text-indigo-500">{resetNote}</span>}
        <span className="mr-auto"><ColumnOrderReset isCustom={co.isCustom} reset={co.reset} /></span>
      </div>
    )}
    <div ref={boxRef} className="overflow-x-auto overflow-y-auto" style={{ height }}>
      <table style={{ tableLayout: 'fixed', width: totalW, borderCollapse: 'collapse' }} className="text-sm">
        <thead>
          <tr className="text-gray-500 text-xs font-bold">
            {co.ordered.map(c => (
              <ColHead key={c.key} c={c} ordering={ordering} onSort={onSort}
                       widths={colW} onResizeStart={onResizeStart} co={co} />
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-gray-100">
          {rows.length === 0 && (
            <tr>
              <td colSpan={co.ordered.length} className="text-center py-12 text-gray-400">لا توجد بيانات — شغّل المحرك أولاً</td>
            </tr>
          )}
          {rows.map(row => (
            <tr key={row.id} data-row-key={rowKey(row)} className="hover:bg-gray-50 transition-colors">
              {co.ordered.map(c => <Fragment key={c.key}>{c.cell(row)}</Fragment>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
    <ListCount className="px-4 py-2" shown={rows.length} total={total} hasMore={hasMore}
               onMore={loadMore} busy={isLoadingMore} />
    </>
  )
}

// ── Per-Branch Tab ────────────────────────────────────────────────────────────

// By-branch columns (this table has no code column). Widths by key.
function branchColumns(monthName) {
  return [
    { key: 'name', label: 'الصنف', field: 'item__name', align: 'right', width: 260,
      cell: row => <td className="px-3 py-2 font-medium text-gray-900 whitespace-nowrap" title={row.item_name}>{row.item_name}</td> },
    { key: 'abc', label: 'ABC', field: 'abc_class', align: 'center', width: 70,
      cell: row => <td className="px-3 py-2 text-center"><AbcBadge cls={row.abc_class} /></td> },
    { key: 'branch', label: 'الفرع', field: 'branch__name_ar', align: 'center', width: 120,
      cell: row => <td className="px-3 py-2 text-center text-xs text-gray-500">{row.branch_name}</td> },
    { key: 'rate_30d', label: '30يوم', field: '-rate_30d', align: 'center', width: 90,
      cell: row => <td className="px-3 py-2 text-center text-gray-600">{fmt(row.rate_30d)}</td> },
    { key: 'rate_90d', label: '90يوم', field: '-rate_90d', align: 'center', width: 90,
      cell: row => <td className="px-3 py-2 text-center text-gray-600">{fmt(row.rate_90d)}</td> },
    { key: 'rate_365d', label: '365يوم', field: '-rate_365d', align: 'center', width: 90,
      cell: row => <td className="px-3 py-2 text-center text-gray-600">{fmt(row.rate_365d)}</td> },
    { key: 'avg', label: 'متوسط/شهر', field: '-monthly_avg', align: 'center', width: 110,
      cell: row => <td className="px-3 py-2 text-center font-semibold text-gray-800">{fmt(row.monthly_avg)}</td> },
    { key: 'safety', label: 'أمان', field: '-safety_stock', align: 'center', width: 90,
      cell: row => <td className="px-3 py-2 text-center text-indigo-600">{fmt(row.safety_stock)}</td> },
    { key: 'stock', label: 'مخزون', field: '-current_stock', align: 'center', width: 100,
      cell: row => (
        <td className={`px-3 py-2 text-center font-bold ${Number(row.gap) > 0 ? 'text-red-600' : 'text-green-600'}`}>
          {fmt(row.current_stock)}
        </td>
      ) },
    { key: 'in_transit', label: 'بالطريق', field: '-in_transit_qty', align: 'center', width: 90,
      title: 'بضاعة في الطريق — مُرسلة للفرع ولم تُستلم بعد (تُخصم من الفجوة)',
      cell: row => (
        <td className="px-3 py-2 text-center text-xs"
            title="بضاعة في الطريق — مُرسلة للفرع ولم تُستلم بعد">
          {Number(row.in_transit_qty) > 0
            ? <span className="font-semibold text-sky-600">🚚 {fmt(row.in_transit_qty)}</span>
            : <span className="text-gray-300">—</span>}
        </td>
      ) },
    { key: 'coverage', label: 'تغطية', field: 'coverage_months', align: 'center', width: 90,
      cell: row => (
        <td className="px-3 py-2 text-center text-gray-500 text-xs">
          {row.coverage_months != null ? `${fmt(row.coverage_months)} شهر` : '—'}
        </td>
      ) },
    { key: 'gap', label: 'فجوة', field: '-gap', align: 'center', width: 90,
      cell: row => (
        <td className={`px-3 py-2 text-center font-bold text-sm ${Number(row.gap) > 0 ? 'text-red-600' : 'text-gray-300'}`}>
          {Number(row.gap) > 0 ? `▲${fmt(row.gap)}` : '—'}
        </td>
      ) },
    { key: 'priority', label: 'أولوية', field: '-priority', align: 'center', width: 90,
      cell: row => (
        <td className="px-3 py-2 text-center">
          {Number(row.priority) > 0
            ? <span className="text-xs font-bold text-red-600">{fmt(row.priority, 2)}</span>
            : <span className="text-gray-300 text-xs">—</span>
          }
        </td>
      ) },
    { key: 'status', label: 'الحالة', align: 'center', width: 100,
      cell: row => <td className="px-3 py-2 text-center"><StockBadge status={row.stock_status} /></td> },
    { key: 'last_sale', label: 'آخر بيع', align: 'center', width: 100,
      cell: row => <td className="px-3 py-2 text-center text-xs text-gray-400">{row.last_sale_date || '—'}</td> },
    { key: 'gross_margin', label: 'هامش م%', align: 'center', width: 90, title: 'هامش الربح الإجمالي القياسي',
      cell: row => (
        <td className="px-3 py-2 text-center">
          <MarginCell pct={row.std_gross_margin_pct}
            title={`هامش إجمالي | سعر الشراء: ${Number(row.cost_price||0).toFixed(3)} ج.م`} />
        </td>
      ) },
    { key: 'net_margin', label: 'هامش ص%', align: 'center', width: 90, title: 'هامش الربح الصافي بعد الخصم',
      cell: row => (
        <td className="px-3 py-2 text-center">
          <MarginCell pct={row.net_margin_pct}
            title={`هامش صافي | إيرادات فعلية: ${fmt(row.net_sales_revenue||0,0)} ج.م`} />
        </td>
      ) },
    { key: 'season', label: `موسمية ${monthName}`, field: '-season_sort', align: 'center', width: 110,
      title: 'مؤشر الموسمية للصنف على الشبكة للشهر الحالي (⚠ = السنوات غير متسقة)',
      cell: row => <td className="px-3 py-2 text-center"><SeasonCell row={row} /></td> },
    { key: 'season_note', label: 'ملاحظات الموسمية', align: 'center', width: 280, title: 'ملاحظات وتحفظات الموسمية',
      cell: row => <td className="px-3 py-2"><SeasonNote row={row} /></td> },
  ]
}

function BranchTab({ abcFilter, search, ordering, onSort, branches: baseBranches, runId, itemFilters = {} }) {
  const { branches, showClosed, toggle: closedToggle } = useClosedBranches(baseBranches)
  const [selectedBranch, setSelectedBranch] = useState([])   // multi-select branch ids (none = all)
  const [needsPurchase,  setNeedsPurchase]  = useState(false)

  const advParams = buildAdvParams(itemFilters)

  const { rows, total, hasMore, loadMore, isLoadingMore, isLoading, isFetching } = usePagedList({
    queryKey: ['purchasing-metrics', runId, abcFilter, search, ordering,
               selectedBranch, needsPurchase, itemFilters],
    pageSize: 200,
    getKey: rowKey,
    fetchPage: (page, pageSize, signal) => purchasingApi.metrics({
      abc_class:      abcFilter !== 'all' ? abcFilter : undefined,
      search:         search || undefined,
      ordering,
      branch:         selectedBranch.length ? selectedBranch.join(',') : undefined,
      needs_purchase: needsPurchase ? '1' : undefined,
      page,
      page_size:      pageSize,
      ...advParams,
    }, { signal }).then(r => r.data),
    staleTime: 5 * 60_000,
    placeholderData: keepPreviousData,
    enabled: !!runId,
  })

  const monthName = rows[0]?.season_month || ''
  const columns = branchColumns(monthName)
  const co = useColumnOrder('purchasing.branch', columns)
  const [colW, onResizeStart] = useColWidths(columns)
  const boxRef = useRef(null)
  const { height } = useFillHeight(boxRef, { gap: LIST_COUNT_GAP, deps: [isLoading] })
  const resetKey = JSON.stringify([abcFilter, search, ordering, selectedBranch, needsPurchase, itemFilters])
  const { resetNote } = useKeepPlace({ containerRef: boxRef, rows, getKey: rowKey, resetKey,
                                       persistKey: 'purchasing.branch' })

  return (
    <div>
      <SeasonalityBar />
      {/* Branch filter + needs-purchase toggle */}
      <div className="flex flex-wrap items-center gap-3 px-4 py-3 bg-white border-b border-gray-100">
        <BranchMultiSelect className="w-[200px]" branches={branches} showClosed={showClosed}
          selected={selectedBranch} onChange={setSelectedBranch} />
        {closedToggle}

        <label className="flex items-center gap-2 cursor-pointer select-none text-sm text-gray-700">
          <input
            type="checkbox"
            checked={needsPurchase}
            onChange={e => setNeedsPurchase(e.target.checked)}
            className="rounded"
          />
          يحتاج شراء فقط
        </label>

        {isFetching && <span className="text-xs text-gray-400 animate-pulse">جارٍ التحديث...</span>}
        <span className="text-xs text-gray-400 mr-auto">{total.toLocaleString('en-US')} صنف</span>
        {resetNote && <span className="text-xs text-indigo-500">{resetNote}</span>}
        <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
      </div>

      {isLoading ? <TableSkeleton /> : (
        <>
        <div ref={boxRef} className="overflow-x-auto overflow-y-auto" style={{ height }}>
          <table style={{ tableLayout: 'fixed', width: co.ordered.reduce((a, c) => a + colW[c.key], 0), borderCollapse:'collapse' }} className="text-sm">
            <thead>
              <tr className="text-gray-500 text-xs font-bold">
                {co.ordered.map(c => (
                  <ColHead key={c.key} c={c} ordering={ordering} onSort={onSort}
                           widths={colW} onResizeStart={onResizeStart} co={co} />
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {rows.length === 0 && (
                <tr>
                  <td colSpan={co.ordered.length} className="text-center py-12 text-gray-400">لا توجد نتائج</td>
                </tr>
              )}
              {rows.map(row => (
                <tr key={row.id} data-row-key={rowKey(row)} className="hover:bg-gray-50 transition-colors">
                  {co.ordered.map(c => <Fragment key={c.key}>{c.cell(row)}</Fragment>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <ListCount className="px-4 py-2" shown={rows.length} total={total} hasMore={hasMore}
                   onMore={loadMore} busy={isLoadingMore} />
        </>
      )}
    </div>
  )
}

// ── Transfer Recommendations Tab ─────────────────────────────────────────────

const STATUS_COLORS = {
  pending:  'bg-amber-100  text-amber-700  ring-amber-300',
  approved: 'bg-green-100  text-green-700  ring-green-300',
  rejected: 'bg-red-100    text-red-700    ring-red-300',
  executed: 'bg-gray-100   text-gray-500   ring-gray-200',
}
const STATUS_LABELS = {
  pending: 'انتظار', approved: 'موافق', rejected: 'مرفوض', executed: 'منفّذ',
}
// multi-select filter options ({code, name})
// acted-row result shown in place of the buttons
const ACTED_LABELS = { approved: '✓ تمت الموافقة', rejected: '✕ تم الرفض', executed: '✓ تم التنفيذ' }
const recKey = r => String(r.id)
// «تراجع» shows while the server's undo window is open; the server still decides on the click
const undoOpen = r => !!r.undo_until && r.status !== 'pending' && Date.now() < Date.parse(r.undo_until)
const TRANSFER_STATUS_OPTIONS = Object.entries(STATUS_LABELS).map(([code, name]) => ({ code, name }))
const TRANSFER_ABC_OPTIONS = ['A', 'B', 'C'].map(c => ({ code: c, name: c }))
const EXPORT_ABC_OPTIONS = ['A', 'B', 'C', 'X'].map(c => ({ code: c, name: c }))

export function TransferRecsTab({ canReview }) {   // purchasing approve: admin / purchasing / supply groups (Z-12b)
  const qc = useQueryClient()

  // Standard filters
  // multi-select filters (none ticked = all); the list still opens on «انتظار»
  const [statusFilter,     setStatusFilter]     = useState(['pending'])
  const [abcFilter,        setAbcFilter]         = useState([])
  const [fromBranchFilter, setFromBranchFilter]  = useState([])
  const [toBranchFilter,   setToBranchFilter]    = useState([])
  const [search,           setSearch]            = useState('')
  const [ordering,         setOrdering]          = useState('-priority_score')
  const [reviewing,        setReviewing]         = useState(null)
  // Advanced item filters
  const [itemFilters,      setItemFilters]       = useState({ ...EMPTY_ITEM_FILTERS })
  const [showAdvanced,     setShowAdvanced]      = useState(false)

  // Summary (header cards)
  const { data: summary } = useQuery({
    queryKey: ['purchasing-transfer-summary'],
    queryFn:  () => purchasingApi.transferRecSummary().then(r => r.data),
    staleTime: 2 * 60_000,
    retry: false,
  })

  // Branches for filter dropdowns
  const { data: branches = [] } = useQuery({
    queryKey: ['branches'],
    queryFn:  () => branchesApi.list().then(r => r.data.results || r.data),
  })

  // Filter options for advanced dropdowns
  const { data: filterOpts } = useQuery({
    queryKey: ['purchasing-filter-options'],
    queryFn:  () => purchasingApi.filterOptions().then(r => r.data),
    staleTime: 10 * 60_000,
  })

  const advParams = buildAdvParams(itemFilters)

  // Recommendations list
  const { rows, total, hasMore, loadMore, isLoadingMore, isLoading, isFetching, refetch } = usePagedList({
    queryKey: ['purchasing-transfer-recs', statusFilter, abcFilter,
               fromBranchFilter, toBranchFilter, search, ordering, itemFilters],
    pageSize: 300,
    getKey: recKey,
    fetchPage: (page, pageSize, signal) => purchasingApi.transferRecs({
      status:      statusFilter.length     ? statusFilter.join(',')     : undefined,
      abc_class:   abcFilter.length        ? abcFilter.join(',')        : undefined,
      from_branch: fromBranchFilter.length ? fromBranchFilter.join(',') : undefined,
      to_branch:   toBranchFilter.length   ? toBranchFilter.join(',')   : undefined,
      search:      search           || undefined,
      ordering,
      page,
      page_size:   pageSize,
      ...advParams,
    }, { signal }).then(r => r.data),
    staleTime: 2 * 60_000,
    placeholderData: keepPreviousData,
    retry: false,
  })

  // A row acted on stays in place (faded, with its result and «تراجع») until a filter change, «تحديث»
  // or leaving the tab; the next pending row becomes the active one.
  const resetKey = JSON.stringify([statusFilter, abcFilter, fromBranchFilter, toBranchFilter, search,
                                   ordering, itemFilters])
  const acted = useActedRows({ rows, getKey: recKey, resetKey })
  const [undoErrors, setUndoErrors] = useState({})   // key → server detail of a refused undo

  const invalidateRecs = () => {
    qc.invalidateQueries({ queryKey: ['purchasing-transfer-recs'] })
    qc.invalidateQueries({ queryKey: ['purchasing-transfer-summary'] })
  }

  // Approve / reject / executed mutation
  const reviewMutation = useMutation({
    mutationFn: ({ id, status, notes }) =>
      purchasingApi.transferRecStatus(id, { status, notes }).then(r => r.data),
    onSuccess: (row, vars) => {
      const key = String(vars.id)
      acted.mark(key, vars.status, row)
      setUndoErrors(e => { const n = { ...e }; delete n[key]; return n })
      const list = acted.rows
      const at = list.findIndex(r => recKey(r) === key)
      const next = list.slice(at + 1).find(r => r.status === 'pending' && !acted.actedOf(recKey(r)))
      if (next) kb.focusRow(recKey(next))   // kb is set below; this runs after render
      invalidateRecs()
      setReviewing(null)
    },
  })
  const { mutate: reviewMutate, isPending: reviewBusy } = reviewMutation

  const handleReview = useCallback((id, action) => {
    reviewMutate({ id, status: action, notes: '' })
  }, [reviewMutate])

  // Undo: the server decides (window, permission, not yet sent to a transfer request)
  const undoMutation = useMutation({
    mutationFn: id => purchasingApi.transferRecUndo(id).then(r => r.data),
    onSuccess: (row, id) => {
      const key = String(id)
      acted.unmark(key, row)
      setUndoErrors(e => { const n = { ...e }; delete n[key]; return n })
      invalidateRecs()
    },
    onError: (err, id) => {
      setUndoErrors(e => ({ ...e, [String(id)]: err?.response?.data?.detail || 'تعذّر التراجع' }))
    },
  })

  // Letter keys on the active row: A approves, R rejects (pending rows only; Enter does nothing here)
  // (a decided row can still come back «انتظار» until the refetch lands — never send a second decision)
  const { actedOf } = acted
  const keyActions = useMemo(() => {
    if (!canReview) return {}
    const open = r => r.status === 'pending' && !actedOf(recKey(r)) && !reviewBusy
    return {
      KeyA: r => { if (open(r)) handleReview(r.id, 'approved') },
      KeyR: r => { if (open(r)) handleReview(r.id, 'rejected') },
    }
  }, [canReview, reviewBusy, handleReview, actedOf])
  const kb = useGridKeyboard({ rows: acted.rows, getKey: recKey, keyActions })
  const boxRef = kb.containerProps.ref   // the one container ref: keyboard, fill-height and keep-place
  const { height } = useFillHeight(boxRef, { gap: LIST_COUNT_GAP, deps: [isLoading, showAdvanced, !!summary] })
  const { resetNote } = useKeepPlace({ containerRef: boxRef, rows: acted.rows, getKey: recKey, resetKey,
                                       persistKey: 'purchasing.transfers' })

  const refresh = () => {
    acted.clear()
    setUndoErrors({})
    refetch()
  }

  const s = summary || {}

  // Columns — default «كود» then «الصنف»; `group` drives the sticky group-header row.
  const columns = [
    { key: 'code', group: 'item', label: 'كود', field: 'item__softech_id', align: 'right',
      cell: rec => <td className="px-3 py-2 text-gray-400 font-mono text-xs whitespace-nowrap">{rec.item_code || '—'}</td> },
    { key: 'name', group: 'item', label: 'الصنف', field: 'item__name', align: 'right',
      cell: rec => <td className="px-3 py-2 font-medium text-gray-900 min-w-[200px]" title={rec.item_name}>{rec.item_name}</td> },
    { key: 'abc', group: 'item', label: 'ABC', field: 'abc_class', align: 'center',
      cell: rec => <td className="px-3 py-2 text-center"><AbcBadge cls={rec.abc_class} /></td> },
    // Source branch
    { key: 'from_branch', group: 'from', label: 'من فرع', field: 'from_branch__name_ar', align: 'center',
      cell: rec => <td className="px-3 py-2 text-center text-xs text-blue-700 font-semibold">{rec.from_branch_name}</td> },
    { key: 'from_stock', group: 'from', label: 'رصيد', field: '-from_stock', align: 'center',
      cell: rec => (
        <td className="px-3 py-2 text-center text-xs text-blue-600">
          <span title={`فائض: ${fmt(rec.from_surplus)}`}>{fmt(rec.from_stock)}</span>
        </td>
      ) },
    { key: 'from_avg', group: 'from', label: 'معدل/شهر', field: '-from_monthly_avg', align: 'center',
      cell: rec => <td className="px-3 py-2 text-center text-xs text-blue-500">{fmt(rec.from_monthly_avg, 1)}</td> },
    // Destination branch
    { key: 'to_branch', group: 'to', label: 'إلى فرع', field: 'to_branch__name_ar', align: 'center',
      cell: rec => <td className="px-3 py-2 text-center text-xs text-indigo-700 font-semibold">{rec.to_branch_name}</td> },
    { key: 'to_stock', group: 'to', label: 'رصيد', field: '-to_stock', align: 'center',
      cell: rec => <td className="px-3 py-2 text-center text-xs text-indigo-600">{fmt(rec.to_stock)}</td> },
    { key: 'to_avg', group: 'to', label: 'معدل/شهر', field: '-to_monthly_avg', align: 'center',
      cell: rec => <td className="px-3 py-2 text-center text-xs text-indigo-500">{fmt(rec.to_monthly_avg, 1)}</td> },
    // Transfer
    { key: 'qty', group: 'xfer', label: 'كمية', field: '-quantity', align: 'center',
      cell: rec => <td className="px-3 py-2 text-center font-bold text-gray-800">{fmt(rec.quantity)}</td> },
    { key: 'value', group: 'xfer', label: 'قيمة (ج.م)', field: '-estimated_value', align: 'center',
      cell: rec => <td className="px-3 py-2 text-center text-emerald-700 font-semibold">{fmt(rec.estimated_value, 0)}</td> },
    { key: 'priority', group: 'xfer', label: 'أولوية', field: '-priority_score', align: 'center',
      cell: rec => (
        <td className="px-3 py-2 text-center">
          <span className="text-xs font-bold text-red-600">{fmt(rec.priority_score, 2)}</span>
        </td>
      ) },
    { key: 'gross_margin', group: 'xfer', label: 'هامش م%', align: 'center', title: 'هامش الربح الإجمالي القياسي',
      cell: rec => (
        <td className="px-3 py-2 text-center">
          <MarginCell pct={rec.std_gross_margin_pct}
            title={`هامش إجمالي | سعر الشراء: ${Number(rec.cost_price||0).toFixed(3)} ج.م`} />
        </td>
      ) },
    { key: 'status', group: 'xfer', label: 'الحالة', field: 'status', align: 'center',
      cell: rec => (
        <td className="px-3 py-2 text-center">
          <span className={`inline-flex items-center px-2 py-0.5 rounded text-xs font-medium ring-1 ${STATUS_COLORS[rec.status] || ''}`}>
            {STATUS_LABELS[rec.status] || rec.status}
          </span>
        </td>
      ) },
    ...(canReview ? [{
      key: 'action', group: 'xfer', label: 'إجراء', align: 'center', pinned: true,
      cell: rec => {
        const key = recKey(rec)
        const done = acted.actedOf(key)
        const undoLink = undoOpen(rec) && (
          <button type="button" onClick={() => undoMutation.mutate(rec.id)}
            disabled={undoMutation.isPending}
            className="text-xs text-brand-600 underline hover:text-brand-800 disabled:opacity-50">
            تراجع
          </button>
        )
        const err = undoErrors[key] && <div className="text-[11px] text-red-600 mt-0.5">{undoErrors[key]}</div>
        if (done) return (
          <td className="px-3 py-2 text-center whitespace-nowrap">
            <span className="text-xs font-semibold text-gray-700">{ACTED_LABELS[done.result] || done.result}</span>
            {undoLink && <> · {undoLink}</>}
            {err}
          </td>
        )
        return (
        <td className="px-3 py-2 text-center">
          {rec.status === 'pending' && (
            <div className="flex gap-1 justify-center">
              <button data-tour="purchasing-engine-transfer-approve"
                onClick={() => handleReview(rec.id, 'approved')}
                disabled={reviewBusy}
                className="text-xs px-2 py-0.5 rounded bg-green-600 text-white hover:bg-green-700 disabled:opacity-50"
              >
                ✓ موافق
              </button>
              <button data-tour="purchasing-engine-transfer-reject"
                onClick={() => handleReview(rec.id, 'rejected')}
                disabled={reviewBusy}
                className="text-xs px-2 py-0.5 rounded bg-red-100 text-red-700 hover:bg-red-200 disabled:opacity-50"
              >
                ✕ رفض
              </button>
            </div>
          )}
          {rec.status === 'approved' && (
            <button data-tour="purchasing-engine-transfer-executed"
              onClick={() => handleReview(rec.id, 'executed')}
              disabled={reviewBusy}
              className="text-xs px-2 py-0.5 rounded bg-indigo-600 text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              ✓ منفّذ
            </button>
          )}
          {undoLink && <div>{undoLink}</div>}
          {err}
        </td>
        )
      },
    }] : []),
  ]
  const co = useColumnOrder('purchasing.transfers', columns)

  return (
    <div dir="rtl">

      {/* Summary cards */}
      {summary && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 p-4">
          <div className="rounded-xl border border-indigo-100 bg-indigo-50 p-4">
            <div className="text-xs font-medium text-indigo-600 opacity-70">إجمالي التوصيات</div>
            <div className="text-2xl font-black text-indigo-700 mt-1">{fmt(s.total_recs, 0)}</div>
            <div className="text-xs text-indigo-500 mt-0.5">{fmt(s.items_covered, 0)} صنف</div>
          </div>
          <div className="rounded-xl border border-amber-100 bg-amber-50 p-4">
            <div className="text-xs font-medium text-amber-600 opacity-70">انتظار مراجعة</div>
            <div className="text-2xl font-black text-amber-700 mt-1">{fmt(s.pending_recs, 0)}</div>
          </div>
          <div className="rounded-xl border border-green-100 bg-green-50 p-4">
            <div className="text-xs font-medium text-green-600 opacity-70">موافق عليها</div>
            <div className="text-2xl font-black text-green-700 mt-1">{fmt(s.approved_recs, 0)}</div>
          </div>
          <div className="rounded-xl border border-emerald-100 bg-emerald-50 p-4">
            <div className="text-xs font-medium text-emerald-600 opacity-70">قيمة التحويلات (ج.م)</div>
            <div className="text-2xl font-black text-emerald-700 mt-1">{fmt(s.total_value, 0)}</div>
          </div>
        </div>
      )}

      {/* Filters bar */}
      <div className="flex flex-wrap items-center gap-2 px-4 py-3 border-b border-gray-100 bg-white">
        {/* Status · ABC · from / to branch — each takes several values (none = all) */}
        <MultiSelectFilter className="w-[140px]" showCode={false} allLabel="كل الحالات"
          options={TRANSFER_STATUS_OPTIONS} selected={statusFilter} onChange={setStatusFilter} />
        <MultiSelectFilter className="w-[120px]" showCode={false} allLabel="كل الفئات"
          options={TRANSFER_ABC_OPTIONS} selected={abcFilter} onChange={setAbcFilter} />
        <BranchMultiSelect className="w-[170px]" branches={branches} allLabel="من: كل الفروع"
          selected={fromBranchFilter} onChange={setFromBranchFilter} />
        <BranchMultiSelect className="w-[170px]" branches={branches} allLabel="إلى: كل الفروع"
          selected={toBranchFilter} onChange={setToBranchFilter} />

        {/* Search */}
        <input
          type="text" value={search} onChange={e => setSearch(e.target.value)}
          placeholder="ابحث عن صنف..."
          className="border border-gray-200 rounded-lg px-3 py-1.5 text-xs w-40 focus:outline-none focus:border-brand-400"
        />

        {/* Advanced filters toggle */}
        <button data-tour="purchasing-engine-transfer-filters"
          onClick={() => setShowAdvanced(v => !v)}
          className={`text-xs px-2 py-1.5 rounded-lg border transition-colors ${
            showAdvanced
              ? 'bg-indigo-600 text-white border-indigo-600'
              : 'border-gray-200 text-gray-500 hover:border-indigo-400 hover:text-indigo-600'
          }`}
        >
          🔍 {showAdvanced ? 'إخفاء الفلاتر' : 'فلاتر متقدمة'}
        </button>

        <button type="button" onClick={refresh}
          className="text-xs px-2 py-1.5 rounded-lg border border-gray-200 text-gray-500 hover:border-indigo-400 hover:text-indigo-600">
          تحديث
        </button>
        {isFetching && <span className="text-xs text-gray-400 animate-pulse">جارٍ التحديث...</span>}
        <span className="text-xs text-gray-400 mr-auto">{total.toLocaleString('en-US')} توصية</span>
        {resetNote && <span className="text-xs text-indigo-500">{resetNote}</span>}
        <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
      </div>

      {/* Advanced filter panel */}
      {showAdvanced && (
        <AdvancedFiltersBar
          opts={filterOpts}
          filters={itemFilters}
          onChange={setItemFilters}
        />
      )}

      {/* Table */}
      {isLoading ? <TableSkeleton /> : (
        <>
        <div {...kb.containerProps} className={`overflow-x-auto overflow-y-auto ${kb.containerProps.className}`}
             style={{ height }}>
          {/* ROW 1 height ≈ 28px (py-1.5 × 2 = 12px + ~10px text ≈ 26-28px) → row 2 uses top: 28 */}
          <table className="w-full text-sm border-separate border-spacing-0">
            <thead>
              {/* Group header row — sticky row 1 (top: 0). Built from the columns' current order:
                  adjacent columns of the same group share one cell (فرع المصدر / فرع الهدف). */}
              <tr className="text-gray-400 text-[10px] font-semibold">
                {groupRuns(co.ordered).map((g, i) => (
                  <th key={i} colSpan={g.span} className={XFER_GROUPS[g.group]?.cls}
                      style={{ position: 'sticky', top: 0, zIndex: 21, backgroundColor: '#f3f4f6' }}>
                    {XFER_GROUPS[g.group]?.label}
                  </th>
                ))}
              </tr>
              {/* Column header row — sticky row 2 (top: 28px to clear row 1) */}
              <tr className="text-gray-500 text-xs font-bold">
                {co.ordered.map(c => (
                  <ColHead key={c.key} c={c} ordering={ordering} onSort={setOrdering} co={co} stickyTop={28} />
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {acted.rows.length === 0 && (
                <tr>
                  <td colSpan={co.ordered.length} className="text-center py-12 text-gray-400">
                    لا توجد توصيات — شغّل المحرك لإنشاء توصيات التحويل
                  </td>
                </tr>
              )}
              {acted.rows.map(rec => {
                const key = recKey(rec)
                const rp = kb.rowProps(rec)
                return (
                  <tr key={key} data-row-key={key} {...rp}
                      className={`hover:bg-gray-50 transition-colors ${acted.actedOf(key) ? 'opacity-50' : ''} ${rp.className}`}>
                    {co.ordered.map(c => <Fragment key={c.key}>{c.cell(rec)}</Fragment>)}
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        <ListCount className="px-4 py-2" shown={rows.length} total={total} hasMore={hasMore}
                   onMore={loadMore} busy={isLoadingMore} />
        </>
      )}
    </div>
  )
}

// Group header cells of the transfers grid (item / transfer groups have an empty cell)
const XFER_GROUPS = {
  from: { label: 'فرع المصدر', cls: 'px-3 py-1.5 text-center text-blue-500 border-x border-gray-200' },
  to:   { label: 'فرع الهدف',  cls: 'px-3 py-1.5 text-center text-indigo-500 border-x border-gray-200' },
}

// [{group, span}] — runs of adjacent columns sharing a `group`
function groupRuns(cols) {
  const runs = []
  for (const c of cols) {
    const last = runs[runs.length - 1]
    if (last && last.group === c.group) last.span += 1
    else runs.push({ group: c.group, span: 1 })
  }
  return runs
}

// ── Sortable Table Header ─────────────────────────────────────────────────────

// Column-move props from useColumnOrder (colProps / dropTarget), merged onto a header <th>:
// grab cursor while movable, the shared brand drop marker on the target, and a guard so a
// mousedown on the resize grip never starts a column drag.
function orderThProps(colProps, dropTarget, className) {
  if (!colProps) return { className }
  const target = dropTarget != null && dropTarget === colProps['data-col']
  const { onDragStart, ...rest } = colProps
  return {
    ...rest,
    className: [className, colProps.draggable ? 'cursor-grab active:cursor-grabbing' : '',
                target ? 'border-s-2 border-s-brand-600' : ''].filter(Boolean).join(' '),
    ...(target ? { 'data-drop-target': 'true' } : {}),
    onMouseDownCapture: e => {
      e.currentTarget.dataset.resizing = e.target?.closest?.('[data-resize-handle]') ? '1' : ''
    },
    ...(onDragStart ? {
      onDragStart: e => {
        if (e.currentTarget?.dataset?.resizing === '1') { e.preventDefault(); return }
        onDragStart(e)
      },
    } : {}),
  }
}

function ResizeGrip({ onResizeStart }) {
  return (
    <span
      data-resize-handle=""
      draggable={false}
      onMouseDown={e => onResizeStart(e)}
      onClick={e => e.stopPropagation()}
      style={{ position: 'absolute', right: 0, top: 0, bottom: 0, width: 5,
               cursor: 'col-resize', zIndex: 1 }}
      className="group"
    >
      <span className="absolute inset-0 rounded-sm opacity-0 group-hover:opacity-100 bg-brand-400 transition-opacity" />
    </span>
  )
}

// stickyTop: pixel offset from the top of the scroll container (default 0 for single-row headers;
//            pass the first-row height in px for a second row in a 2-row header)
// width / onResizeStart: optional column-resize support
// colProps / dropTarget: optional column-move support (useColumnOrder)
function SortTh({ label, field, current, onSort, align = 'right', stickyTop = 0, width, onResizeStart, title: titleProp,
                  colProps, dropTarget }) {
  // `field` may carry a leading '-' = "first click sorts descending"; the ordering sent is always a valid DRF term
  const base = field.replace(/^-/, '')
  const firstDesc = field.startsWith('-')
  const cur = String(current || '')
  const active = cur.replace(/^-/, '') === base
  const curDesc = cur.startsWith('-')
  const next = !active ? (firstDesc ? `-${base}` : base) : (curDesc ? base : `-${base}`)

  return (
    <th
      title={titleProp}
      aria-sort={active ? (curDesc ? 'descending' : 'ascending') : 'none'}
      style={{ position: 'sticky', top: stickyTop, zIndex: 20, backgroundColor: '#f9fafb',
               width: width || undefined, minWidth: 60, userSelect: 'none' }}
      {...orderThProps(colProps, dropTarget,
        `px-3 py-2 text-${align} hover:bg-gray-100 select-none whitespace-nowrap border-b border-gray-200`)}
    >
      <button type="button" onClick={() => onSort(next)}
              onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') e.stopPropagation() }}
              className="bg-transparent p-0 cursor-pointer [font:inherit] [color:inherit]">
        {label} <span className="text-xs"><SortIcon active={active} dir={curDesc ? 'desc' : 'asc'} /></span>
      </button>
      {onResizeStart && <ResizeGrip onResizeStart={onResizeStart} />}
    </th>
  )
}

// Plain (non-sortable) th with optional resize handle
function PlainTh({ children, align = 'center', stickyTop = 0, width, onResizeStart, title: titleProp,
                   colProps, dropTarget }) {
  return (
    <th
      title={titleProp}
      tabIndex={colProps?.draggable ? 0 : undefined /* no button inside: focusable for Alt+←/→ */}
      style={{ position: 'sticky', top: stickyTop, zIndex: 20, backgroundColor: '#f9fafb',
               width: width || undefined, minWidth: 60, userSelect: 'none' }}
      {...orderThProps(colProps, dropTarget,
        `px-3 py-2 text-${align} border-b border-gray-200 whitespace-nowrap select-none`)}
    >
      {children}
      {onResizeStart && <ResizeGrip onResizeStart={onResizeStart} />}
    </th>
  )
}

// ── Advanced Filters — shared helpers ────────────────────────────────────────

// Categorical filters are MULTI-SELECT (arrays). Labels mirror the SOFTECH item
// card. Ranges + booleans handled separately.
const MULTI_KEYS = [
  'medicine_type', 'category', 'shape_code', 'effect_code', 'origin_code',
  'supplier_code', 'producer_code', 'family_code',
  'store_classif', 'nosale_classif', 'insurance_type', 'item_level',
  'branch_trans', 'supplier_trans', 'customer_trans',
]
const PURCH_SV_KEYS = ['abc', 'search', 'item_filters']
const EMPTY_ITEM_FILTERS = {
  ...Object.fromEntries(MULTI_KEYS.map(k => [k, []])),
  requires_fridge: false, is_fast_moving: false, has_points: false,
  is_active: '',            // '' = all, '0' = archived only
  price_min: '', price_max: '',        // سعر الجمهور
  discount_min: '', discount_max: '',  // خصم أساسى %
}

/**
 * Convert itemFilters state to query params for API calls.
 * Boolean flags → '1' string; empty strings → undefined (omitted).
 */
function buildAdvParams(f) {
  const csv = a => (Array.isArray(a) && a.length) ? a.join(',') : undefined
  const num = v => (v !== '' && v != null) ? v : undefined
  const out = { }
  for (const k of MULTI_KEYS) out[k] = csv(f[k])
  out.requires_fridge = f.requires_fridge ? '1' : undefined
  out.is_fast_moving  = f.is_fast_moving  ? '1' : undefined
  out.has_points      = f.has_points      ? '1' : undefined
  out.is_active       = f.is_active       || undefined
  out.price_min       = num(f.price_min)
  out.price_max       = num(f.price_max)
  out.discount_min    = num(f.discount_min)
  out.discount_max    = num(f.discount_max)
  return out
}

/** Count how many filters are active (for the badge on the toggle button). */
function countActiveFilters(f) {
  let n = 0
  for (const k of MULTI_KEYS) if (Array.isArray(f[k]) && f[k].length) n++
  if (f.requires_fridge) n++
  if (f.is_fast_moving)  n++
  if (f.has_points)      n++
  if (f.is_active)       n++
  for (const k of ['price_min', 'price_max', 'discount_min', 'discount_max'])
    if (f[k] !== '' && f[k] != null) n++
  return n
}

// Shared select class
const SEL = 'border border-gray-200 rounded-lg px-2 py-1 text-xs focus:outline-none focus:border-brand-400 bg-white'
// Shared checkbox-label class
const CHK_LBL = 'flex items-center gap-1.5 cursor-pointer select-none text-xs bg-white border border-gray-200 rounded-lg px-2 py-1'

// ── Reusable multi-select dropdown (count badge + optional type-ahead) ───────
function MultiSelect({ label, options = [], value = [], onChange,
                       getVal = o => String(o.code), getLabel = o => o.name_ar || o.name || o.code,
                       searchable = false, width = 'w-56' }) {
  const [open, setOpen] = useState(false)
  const [q, setQ]       = useState('')
  const ref = useRef(null)
  if (!options.length) return null
  const sel = new Set(value)
  const ql  = q.trim()
  const list = (searchable && ql)
    ? options.filter(o => wildcardMatch([getLabel(o), getVal(o)], ql))
    : options
  const toggle = v => onChange(sel.has(v) ? value.filter(x => x !== v) : [...value, v])

  return (
    <div>
      <button type="button" ref={ref} onClick={() => setOpen(o => !o)}
        className={`${SEL} flex items-center gap-1 ${value.length ? 'border-brand-400 text-brand-700 font-semibold' : 'text-gray-600'}`}>
        <span className="truncate max-w-[140px]">{label}</span>
        {value.length > 0 && (
          <span className="bg-brand-600 text-white rounded-full px-1.5 text-[10px] font-bold">{value.length}</span>
        )}
        <span className="text-gray-400 text-[10px]">▾</span>
      </button>
      <Popover open={open} anchorRef={ref} onClose={() => setOpen(false)} className={width} ariaLabel={label}>
          {searchable && (
            <input autoFocus value={q} onChange={e => setQ(e.target.value)} placeholder="بحث..."
              className="w-full border-b border-gray-100 px-2.5 py-1.5 text-xs focus:outline-none" />
          )}
          {value.length > 0 && (
            <button type="button" onClick={() => onChange([])}
              className="w-full text-right px-2.5 py-1 text-[11px] text-red-500 hover:bg-red-50 border-b border-gray-100">
              ✕ مسح ({value.length})
            </button>
          )}
          <div className="max-h-56 overflow-y-auto py-0.5">
            {list.length === 0 && <div className="px-2.5 py-2 text-[11px] text-gray-400">لا نتائج</div>}
            {list.slice(0, 300).map(o => {
              const v = getVal(o)
              return (
                <label key={v} className="flex items-center gap-2 px-2.5 py-1 text-xs hover:bg-gray-50 cursor-pointer">
                  <input type="checkbox" checked={sel.has(v)} onChange={() => toggle(v)} className="rounded shrink-0" />
                  <span className="truncate">{getLabel(o)}</span>
                </label>
              )
            })}
            {list.length > 300 && (
              <div className="px-2.5 py-1 text-[10px] text-gray-400">+{list.length - 300} — ابحث للتضييق</div>
            )}
          </div>
      </Popover>
    </div>
  )
}

// ── Numeric range (min / max) ────────────────────────────────────────────────
function RangeFilter({ label, suffix = '', vMin, vMax, onMin, onMax, step = '1' }) {
  const active = (vMin !== '' && vMin != null) || (vMax !== '' && vMax != null)
  return (
    <div className={`flex items-center gap-1 rounded-lg border px-2 py-1 bg-white ${active ? 'border-brand-400' : 'border-gray-200'}`}>
      <span className={`text-[11px] shrink-0 ${active ? 'text-brand-700 font-semibold' : 'text-gray-500'}`}>{label}</span>
      <input type="number" step={step} value={vMin} onChange={e => onMin(e.target.value)} placeholder="من"
        className="w-14 text-xs text-center focus:outline-none bg-transparent" />
      <span className="text-gray-300">–</span>
      <input type="number" step={step} value={vMax} onChange={e => onMax(e.target.value)} placeholder="إلى"
        className="w-14 text-xs text-center focus:outline-none bg-transparent" />
      {suffix && <span className="text-[10px] text-gray-400 shrink-0">{suffix}</span>}
    </div>
  )
}

function AdvancedFiltersBar({ opts = {}, filters, onChange }) {
  const hasActive = countActiveFilters(filters) > 0
  const set = (k, v) => onChange({ ...filters, [k]: v })

  return (
    <div className="bg-indigo-50/60 border-b border-indigo-100 px-4 py-2 space-y-2">

      {/* Row 1 — تصنيفات الصنف (labels match the SOFTECH item card) */}
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs font-semibold text-indigo-500 shrink-0">📦 تصنيف الصنف:</span>
        <MultiSelect label="تصنيف عام" options={opts.medicine_types} value={filters.medicine_type}
          onChange={v => set('medicine_type', v)} />
        <MultiSelect label="تصنيف (الشكل الصيدلى)" options={opts.categories} value={filters.category}
          getVal={c => String(c.id)} getLabel={c => c.name_ar || c.name} searchable
          onChange={v => set('category', v)} />
        <MultiSelect label="الشكل الدوائى" options={opts.shapes} value={filters.shape_code}
          searchable onChange={v => set('shape_code', v)} />
        <MultiSelect label="الاستخدام" options={opts.effects} value={filters.effect_code}
          searchable onChange={v => set('effect_code', v)} />
        <MultiSelect label="المنشأ" options={opts.origins} value={filters.origin_code}
          onChange={v => set('origin_code', v)} />
      </div>

      {/* Row 2 — المصدر (supplier / producer / family) + ranges */}
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs font-semibold text-indigo-500 shrink-0">🏭 المصدر والسعر:</span>
        <MultiSelect label="المورد" options={opts.suppliers} value={filters.supplier_code}
          getLabel={s => s.name || s.code} searchable onChange={v => set('supplier_code', v)} />
        <MultiSelect label="الشركة المنتجة" options={opts.producers} value={filters.producer_code}
          searchable onChange={v => set('producer_code', v)} />
        <MultiSelect label="العائلة" options={opts.families} value={filters.family_code}
          searchable onChange={v => set('family_code', v)} />
        <RangeFilter label="سعر الجمهور" suffix="ج.م" step="1"
          vMin={filters.price_min} vMax={filters.price_max}
          onMin={v => set('price_min', v)} onMax={v => set('price_max', v)} />
        <RangeFilter label="خصم أساسى" suffix="%" step="0.5"
          vMin={filters.discount_min} vMax={filters.discount_max}
          onMin={v => set('discount_min', v)} onMax={v => set('discount_max', v)} />
      </div>

      {/* Row 3 — تصنيفات التعاقد والتأمين + flags */}
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs font-semibold text-indigo-500 shrink-0">⚙️ تعاقدات:</span>
        <MultiSelect label="تصنيف خصم التعاقدات" options={opts.store_classif_options} value={filters.store_classif}
          getLabel={s => s.name || s.code} searchable onChange={v => set('store_classif', v)} />
        <MultiSelect label="تصنيف منع الصرف" options={opts.nosale_classif_options} value={filters.nosale_classif}
          onChange={v => set('nosale_classif', v)} />
        <MultiSelect label="تصنيف التأمين الصحى" options={opts.insurance_types} value={filters.insurance_type}
          onChange={v => set('insurance_type', v)} />
        <MultiSelect label="مستوى الصنف" options={opts.item_level_options} value={filters.item_level}
          onChange={v => set('item_level', v)} />
        <label className={`${CHK_LBL} text-sky-700`}>
          <input type="checkbox" checked={filters.requires_fridge}
            onChange={e => set('requires_fridge', e.target.checked)} className="rounded" /> ❄ تبريد
        </label>
        <label className={`${CHK_LBL} text-orange-700`}>
          <input type="checkbox" checked={filters.is_fast_moving}
            onChange={e => set('is_fast_moving', e.target.checked)} className="rounded" /> ⚡ سريع التداول
        </label>
        <label className={`${CHK_LBL} text-purple-700`}>
          <input type="checkbox" checked={filters.has_points}
            onChange={e => set('has_points', e.target.checked)} className="rounded" /> 🎁 نقاط
        </label>
        <label className={`${CHK_LBL} text-gray-600`}>
          <input type="checkbox" checked={filters.is_active === '0'}
            onChange={e => set('is_active', e.target.checked ? '0' : '')} className="rounded" /> 🗃 أرشيف فقط
        </label>
      </div>

      {/* Row 4 — الصلاحيات */}
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs font-semibold text-indigo-500 shrink-0">🔒 الصلاحيات:</span>
        <MultiSelect label="صلاحية الفروع" options={opts.trans_options} value={filters.branch_trans}
          onChange={v => set('branch_trans', v)} />
        <MultiSelect label="صلاحية الموردين" options={opts.trans_options} value={filters.supplier_trans}
          onChange={v => set('supplier_trans', v)} />
        <MultiSelect label="صلاحية العملاء" options={opts.trans_options} value={filters.customer_trans}
          onChange={v => set('customer_trans', v)} />
        {hasActive && (
          <button data-tour="purchasing-engine-filters-clear" onClick={() => onChange({ ...EMPTY_ITEM_FILTERS })}
            className="text-xs text-red-500 hover:text-red-700 mr-auto whitespace-nowrap">
            ✕ مسح كل الفلاتر ({countActiveFilters(filters)})
          </button>
        )}
      </div>
    </div>
  )
}

// ── Skeleton ──────────────────────────────────────────────────────────────────

function TableSkeleton() {
  return (
    <div className="p-4 space-y-2">
      {[...Array(8)].map((_, i) => (
        <div key={i} className="h-9 bg-gray-100 rounded animate-pulse" />
      ))}
    </div>
  )
}

// ── Lost Sales Tab ────────────────────────────────────────────────────────────

const ROOT_CAUSE_LABELS = {
  purchasing: { label: 'شراء غير كافٍ',    color: 'bg-red-100    text-red-700',    icon: '🛒' },
  supplier:   { label: 'تأخر المورد',       color: 'bg-orange-100 text-orange-700', icon: '🚚' },
  transfer:   { label: 'متاح في فرع آخر',  color: 'bg-blue-100   text-blue-700',   icon: '🔄' },
  expiry:     { label: 'منتهي الصلاحية',    color: 'bg-purple-100 text-purple-700', icon: '⚠️' },
  forecast:   { label: 'ارتفاع مفاجئ',      color: 'bg-yellow-100 text-yellow-700', icon: '📈' },
  unknown:    { label: 'غير محدد',          color: 'bg-gray-100   text-gray-500',   icon: '❓' },
}

function RootCauseBadge({ cause }) {
  const meta = ROOT_CAUSE_LABELS[cause] || ROOT_CAUSE_LABELS.unknown
  return (
    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium ${meta.color}`}>
      <span>{meta.icon}</span>
      <span>{meta.label}</span>
    </span>
  )
}

function LostSalesTab() {
  const { data: summary, isLoading, isError } = useQuery({
    queryKey: ['lost-sales-summary'],
    queryFn:  () => purchasingApi.lostSalesSummary().then(r => r.data),
    staleTime: 60_000,
  })
  // the server's top-20 by lost revenue; the headers re-order those 20
  const { sorted: topItems, headerProps: lsH } = useSortableRows(summary?.top_items || [], {})
  const fmtCur = v => Number(v || 0).toLocaleString('en-US', { maximumFractionDigits: 0 })
  // Columns — default «كود» then «الصنف»
  const lsColumns = [
    { key: 'code', sortKey: 'item_code', type: 'text', label: 'كود',
      cell: item => <td className="px-3 py-2 font-mono text-xs text-brand-600">{item.item_code}</td> },
    { key: 'name', sortKey: 'item_name', type: 'text', label: 'الصنف',
      cell: item => <td className="px-3 py-2 font-medium text-gray-800 max-w-xs break-words">{item.item_name}</td> },
    { key: 'lost_revenue', sortKey: 'lost_revenue_30d', type: 'number', label: 'الإيراد الضائع',
      cell: item => <td className="px-3 py-2 text-red-600 font-semibold">{fmtCur(item.lost_revenue_30d)} ج.م</td> },
    { key: 'branches', sortKey: 'branches_affected', type: 'number', label: 'الفروع المتأثرة',
      cell: item => (
        <td className="px-3 py-2 text-center">
          <span className="bg-gray-100 text-gray-600 text-xs px-2 py-0.5 rounded-full font-medium">
            {item.branches_affected}
          </span>
        </td>
      ) },
    { key: 'root_cause', sortKey: 'root_cause', type: 'text', label: 'السبب',
      cell: item => <td className="px-3 py-2"><RootCauseBadge cause={item.root_cause} /></td> },
  ]
  const co = useColumnOrder('purchasing.lost_sales', lsColumns)

  if (isLoading) return (
    <div className="flex items-center justify-center py-16 text-gray-400 text-sm animate-pulse">
      جارٍ تحميل بيانات المبيعات الضائعة...
    </div>
  )

  if (isError || !summary) return (
    <div className="flex flex-col items-center justify-center py-16 text-gray-400 text-sm gap-2">
      <span className="text-3xl">💸</span>
      <span>لم يتم تشغيل محرك المبيعات الضائعة بعد</span>
      <span className="text-xs">سيُشغَّل تلقائياً مع الضغط على «تشغيل المحرك»</span>
    </div>
  )

  const totalRev    = Number(summary.total_lost_revenue_30d || 0)
  const totalMargin = Number(summary.total_lost_margin_30d  || 0)
  const itemsCount  = summary.items_with_stockout || 0
  const avgAvail    = summary.avg_availability_pct ?? 100

  return (
    <div className="space-y-5 p-4" dir="rtl">

      {/* KPI cards */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <SummaryCard
          label="الإيراد الضائع (30 يوم)"
          value={`${fmtCur(totalRev)} ج.م`}
          color={totalRev > 10000 ? 'red' : totalRev > 0 ? 'amber' : 'green'}
        />
        <SummaryCard
          label="هامش الربح الضائع (30 يوم)"
          value={`${fmtCur(totalMargin)} ج.م`}
          color={totalMargin > 5000 ? 'red' : 'amber'}
        />
        <SummaryCard
          label="أصناف مع نفاد مخزون"
          value={itemsCount}
          sub="خلال 30 يوم"
          color={itemsCount > 50 ? 'red' : itemsCount > 0 ? 'amber' : 'green'}
        />
        <SummaryCard
          label="متوسط معدل التوفر"
          value={`${avgAvail.toFixed(1)}%`}
          sub="عبر الفروع والأصناف"
          color={avgAvail < 85 ? 'red' : avgAvail < 95 ? 'amber' : 'green'}
        />
      </div>

      {/* Root cause breakdown */}
      {summary.root_cause_breakdown?.length > 0 && (
        <div className="bg-white border border-gray-100 rounded-2xl p-4 shadow-sm">
          <h3 className="text-sm font-bold text-gray-700 mb-3">🔍 تحليل الأسباب الجذرية</h3>
          <div className="space-y-2">
            {summary.root_cause_breakdown.map(r => {
              const meta   = ROOT_CAUSE_LABELS[r.root_cause] || ROOT_CAUSE_LABELS.unknown
              const lostRev = Number(r.lost_revenue || 0)
              const maxRev  = Number(summary.root_cause_breakdown[0]?.lost_revenue || 1)
              const barPct  = maxRev > 0 ? Math.round(lostRev / maxRev * 100) : 0
              return (
                <div key={r.root_cause} className="flex items-center gap-3">
                  <div className="w-28 flex-shrink-0">
                    <RootCauseBadge cause={r.root_cause} />
                  </div>
                  <div className="flex-1 bg-gray-100 rounded-full h-2">
                    <div
                      className="h-2 rounded-full bg-red-400 transition-all"
                      style={{ width: `${barPct}%` }}
                    />
                  </div>
                  <div className="text-xs text-gray-600 w-20 text-left font-mono">
                    {fmtCur(lostRev)} ج.م
                  </div>
                  <div className="text-xs text-gray-400 w-12 text-left">
                    {r.count} صنف
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      )}

      {/* Top items table */}
      {summary.top_items?.length > 0 && (
        <div className="bg-white border border-gray-100 rounded-2xl shadow-sm overflow-hidden">
          <div className="px-4 py-3 border-b border-gray-100 flex items-center justify-between">
            <h3 className="text-sm font-bold text-gray-700">📋 أعلى الأصناف خسارةً (30 يوم)</h3>
            <span className="flex items-center gap-3">
              <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
              <span className="text-xs text-gray-400">أول 20 صنف بترتيب الإيراد الضائع — ترتيب العناوين على هذه الـ20 فقط</span>
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="bg-gray-50 text-gray-500 text-xs">
                  {co.ordered.map(c => (
                    <SharedSortTh key={c.key} {...lsH(c.sortKey, c.type)} className="px-3 py-2 text-right font-semibold"
                                  colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SharedSortTh>
                  ))}
                </tr>
              </thead>
              <tbody>
                {topItems.map((item, i) => (
                  <tr key={i} className="border-t border-gray-50 hover:bg-gray-50">
                    {co.ordered.map(c => <Fragment key={c.key}>{c.cell(item)}</Fragment>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Run metadata */}
      {summary.run && (
        <div className="text-xs text-gray-400 text-center">
          آخر تشغيل محرك المبيعات الضائعة:
          {' '}{new Date(summary.run.started_at).toLocaleString('en-US')}
          {' · '}{summary.run.branch_item_pairs?.toLocaleString('en-US')} زوج (فرع × صنف)
        </div>
      )}

    </div>
  )
}

// ── Main Page ─────────────────────────────────────────────────────────────────

const ABC_TABS = [
  { value: 'all', label: 'كل الأصناف' },
  { value: 'A',   label: 'A — الأكثر أهمية' },
  { value: 'B',   label: 'B — متوسط' },
  { value: 'C',   label: 'C — أقل أهمية' },
  { value: 'X',   label: 'X — بلا مبيعات' },
]

const VIEW_TABS = [
  { value: 'agg',       label: '📦 الشبكة (ABC)' },
  { value: 'branch',    label: '🏭 بالفرع' },
  { value: 'transfer',  label: '🔄 التحويلات المقترحة' },
  { value: 'lostsales', label: '💸 مبيعات ضائعة' },
]

export default function PurchasingDashboard() {
  const { user }   = useAuthStore()
  const qc         = useQueryClient()
  // role review decision 2: full re-sync, catch-up, items sync and settings are admin actions (server-enforced)
  const isAdmin    = user?.role === 'admin'
  // quick engine run («▶ تشغيل») also for the Purchasing role + SOFTECH supply groups;
  // full re-sync / catch-up / items sync / ⚙ settings stay admin only (server-enforced, Z-2)
  const canRunEngine = isAdmin || user?.role === 'purchasing' || !!user?.can_run_engine

  const [viewTab,   setViewTab]   = useState('agg')
  useHelpTab(viewTab)
  const [abcFilter, setAbcFilter] = useState('all')
  const [search,    setSearch]    = useState('')
  const [ordering,  setOrdering]  = useState('-total_monthly_value')

  // When switching tabs, reset ordering to sensible defaults
  const handleViewTab = (v) => {
    setViewTab(v)
    setOrdering(v === 'agg' ? '-total_monthly_value' : '-priority')
  }

  // Advanced item filters — shared across Aggregated and Branch tabs
  const [itemFilters,    setItemFilters]    = useState({ ...EMPTY_ITEM_FILTERS })
  const [showAdvFilters, setShowAdvFilters] = useState(false)
  // C23 saved views: ABC tab + search + the advanced item filters (shared by the Aggregated / Branch tabs)
  const sv = useSavedViews('purchasing', {
    keys: PURCH_SV_KEYS,
    getFilters: () => ({ abc: abcFilter, search, item_filters: itemFilters }),
    applyFilters: f => {
      setAbcFilter(f.abc || 'all'); setSearch(f.search || '')
      const adv = { ...EMPTY_ITEM_FILTERS, ...pickKnown(f.item_filters, Object.keys(EMPTY_ITEM_FILTERS)) }
      setItemFilters(adv)
      if (Object.keys(EMPTY_ITEM_FILTERS).some(k => JSON.stringify(adv[k]) !== JSON.stringify(EMPTY_ITEM_FILTERS[k]))) setShowAdvFilters(true)
    },
  })

  // Filter options for dropdown population (medicine_type, supplier, family, categories)
  const { data: filterOpts } = useQuery({
    queryKey: ['purchasing-filter-options'],
    queryFn:  () => purchasingApi.filterOptions().then(r => r.data),
    staleTime: 10 * 60_000,
    retry: false,
  })

  // ── Engine run tracking ───────────────────────────────────────────────────
  // triggerTime:   set when user presses a trigger button — enables fast-poll
  // isFullTrigger: true when user pressed "Full Sync 365d" (longer estimate)
  // preTriggerRunId: runId snapshot taken just before trigger fires (to detect new run)
  const [triggerTime,      setTriggerTime]      = useState(null)
  const [isFullTrigger,    setIsFullTrigger]    = useState(false)
  const [preTriggerRunId,  setPreTriggerRunId]  = useState(null)
  const wasRunning = useRef(false)
  const runningId = useRef(null)
  const toast      = useToast()
  const { confirm: confirmInline, ui: confirmUi } = useConfirm()

  // Fast-poll window: 12 min for full-sync (365d ≈ 8 min), 5 min for incremental
  const maxPollMs = isFullTrigger ? 12 * 60_000 : 5 * 60_000
  const isPolling = !!(triggerTime && (Date.now() - triggerTime < maxPollMs))

  // ── Active run (live progress) ────────────────────────────────────────────
  // Polls /runs/active/ fast when triggered or a run is visible, slow otherwise.
  // Returns null (not the axios response) when 404 so the UI treats it as "idle".
  const { data: activeRunData } = useQuery({
    queryKey: ['purchasing-run-active'],
    queryFn:  () => purchasingApi.activeRun()
      .then(r => r.data)
      .catch(err => (err?.response?.status === 404 ? null : Promise.reject(err))),
    refetchInterval: (data) => (isPolling || data) ? 3_000 : 20_000,
    retry: false,
    staleTime: 0,
  })

  const isRunning = activeRunData?.status === 'running'

  // When a run transitions running → done, reload all dependent data
  useEffect(() => {
    if (isRunning) {
      wasRunning.current = true
      runningId.current = activeRunData?.id ?? runningId.current
    } else if (wasRunning.current) {
      wasRunning.current = false
      const finishedId = runningId.current
      runningId.current = null
      setTriggerTime(null)
      setPreTriggerRunId(null)
      // Small delay so DB writes settle before we re-fetch
      setTimeout(() => {
        qc.invalidateQueries({ queryKey: ['purchasing-run-latest'] })
        qc.invalidateQueries({ queryKey: ['purchasing-summary'] })
        qc.invalidateQueries({ queryKey: ['purchasing-run-last-attempt'] })
        // Table rows auto-refresh when runId changes (they key on runId)
        // One alert with the outcome of the run this page watched (the run itself
        // happens on the server — nothing runs on the user's PC).
        purchasingApi.lastAttempt().then(({ data: r }) => {
          if (!r || (finishedId && r.id !== finishedId)) return
          if (r.status === 'success') toast.success('✓ اكتمل تشغيل المحرك', 'تم تحديث توصيات الشراء بأحدث البيانات.')
          else if (r.status === 'failed') toast.error('✗ فشل تشغيل المحرك', r.error_message || '', 10_000)
        }).catch(() => {})
      }, 1_500)
    }
  }, [isRunning, qc])  // eslint-disable-line react-hooks/exhaustive-deps

  // ── Latest successful run (drives table data) ─────────────────────────────
  // Poll at 15s while waiting for engine; otherwise every 5 minutes.
  // 5s was too aggressive — caused 10+ requests/minute in the server log.
  const { data: latestRun } = useQuery({
    queryKey: ['purchasing-run-latest'],
    queryFn:  () => purchasingApi.latestRun().then(r => r.data),
    refetchInterval: isPolling ? 15_000 : 5 * 60_000,
    staleTime: isPolling ? 10_000 : 4 * 60_000,
    retry: false,
  })

  const runId = latestRun?.id

  // ── Last attempt (any status) ─────────────────────────────────────────────
  // Surfaces a failed / partial / still-running latest attempt in the header,
  // even when the table below is still showing the older successful run.
  const { data: lastAttempt } = useQuery({
    queryKey: ['purchasing-run-last-attempt'],
    queryFn:  () => purchasingApi.lastAttempt().then(r => r.data).catch(() => null),
    refetchInterval: isPolling ? 15_000 : 5 * 60_000,
    staleTime: isPolling ? 10_000 : 4 * 60_000,
    retry: false,
  })

  // Legacy stop-fast-poll on new run ID (belt + braces with the effect above)
  useEffect(() => {
    if (preTriggerRunId && runId && runId !== preTriggerRunId) {
      setTriggerTime(null)
      setPreTriggerRunId(null)
    }
  }, [runId, preTriggerRunId])

  // Branches list for filter dropdown
  const { data: branches = [] } = useQuery({
    queryKey: ['branches'],
    queryFn:  () => branchesApi.list().then(r => r.data.results || r.data),
  })

  // Summary stats — keyed on runId so it always matches the visible table data
  const { data: summaryData } = useQuery({
    queryKey: ['purchasing-summary', runId],
    queryFn:  () => purchasingApi.summary().then(r => {
      const d = r.data
      return {
        totalItems:        d.total_items        || 0,
        countA:            d.count_A            || 0,
        countB:            d.count_B            || 0,
        countC:            d.count_C            || 0,
        countX:            d.count_X            || 0,
        itemsWithGap:      d.items_with_gap     || 0,
        totalGapValue:     d.total_gap_value    || 0,
        totalMonthlyValue: d.total_monthly_value|| 0,
        unmatchedSoftech:  d.unmatched_softech  || 0,
      }
    }),
    staleTime: 5 * 60_000,
    retry: false,
  })

  // ── Export state ─────────────────────────────────────────────────────────
  const [exportOpen,   setExportOpen]   = useState(false)
  const [exportBranch, setExportBranch] = useState([])   // multi-select branch ids (none = all)
  const [exportAbc,    setExportAbc]    = useState([])   // multi-select ABC classes (none = all)
  const [advBudget,    setAdvBudget]    = useState('')
  // Pivot demand-sheet horizon (empty = engine's 1-month; e.g. 0.8 = fill to 0.8 mo)
  const [pivotCoverage, setPivotCoverage] = useState('')
  const [pivotRoundAt,  setPivotRoundAt]  = useState('total')   // total | branch
  const exportRef = useRef(null)   // the تصدير button: anchor for the floating menu (Popover closes it on outside click / Escape)
  const closeExport = useCallback(() => setExportOpen(false), [])

  // Performance Stage 4: the file is built as a background job (start → progress → download);
  // the buyer keeps working meanwhile. Same query, same file as the old direct download.
  const exportJob = useExportJob({
    storageKey: 'export-job:purchasing',
    start: (params) => purchasingApi.startExport(params),
    fileName: (params) => {
      const slug = params.view === 'pivot' ? 'pivot' : (params.view === 'aggregated' ? 'network' : 'branch')
      return `purchasing-${slug}-${new Date().toISOString().slice(0, 10)}.${params.format === 'csv' ? 'csv' : 'xlsx'}`
    },
  })

  const handleExport = useCallback((format, viewOverride) => {
    setExportOpen(false)
    const view = viewOverride || (viewTab === 'agg' ? 'aggregated' : 'metrics')
    // Demand-fill horizon: applies to every export (flat + pivot) when the user
    // set a coverage. Empty = engine's frozen 1-month order (revert). round_at
    // (total|branch) only affects the pivot sheet; the backend ignores it for
    // flat views. round_dir=nearest rounds order qtys to whole packs.
    const demandExtra = String(pivotCoverage).trim() !== ''
      ? { coverage_months: pivotCoverage, round_at: pivotRoundAt, round_dir: 'nearest' }
      : {}
    exportJob.run({
      format,
      view,
      branch:    exportBranch.length ? exportBranch.join(',') : undefined,
      abc_class: exportAbc.length    ? exportAbc.join(',')    : undefined,
      ...demandExtra,
    })
  }, [viewTab, exportBranch, exportAbc, pivotCoverage, pivotRoundAt, exportJob])

  // Experimental ADVANCED pathway — parallel current-vs-advanced comparison sheet.
  // (Stage 4: both advanced files are background jobs too, same names as before)
  const advJob = useExportJob({
    storageKey: 'export-job:purchasing-advanced',
    start: (params) => exportJobsApi.start('/purchasing/advanced-export/', params),
    fileName: () => `purchasing-advanced-${new Date().toISOString().slice(0, 10)}.xlsx`,
  })
  const handleAdvancedExport = useCallback(() => {
    setExportOpen(false)
    advJob.run({
      branch:    exportBranch.length ? exportBranch.join(',') : undefined,
      abc_class: exportAbc.length    ? exportAbc.join(',')    : undefined,
      budget:    advBudget    || undefined,
    })
  }, [exportBranch, exportAbc, advBudget, advJob])

  // Advanced SUPPLIER pivot — one row per item, per-branch cols, pack rounding.
  const advPivotJob = useExportJob({
    storageKey: 'export-job:purchasing-adv-pivot',
    start: () => exportJobsApi.start('/purchasing/advanced-pivot-export/', {}),   // network-wide (all branches)
    fileName: () => `advanced-supplier-order-${new Date().toISOString().slice(0, 10)}.xlsx`,
  })
  const handleAdvancedPivotExport = useCallback(() => {
    setExportOpen(false)
    advPivotJob.run()
  }, [advPivotJob])
  const exportJobs = [exportJob, advJob, advPivotJob]
  const exporting = exportJobs.some(j => j.busy)

  // ── Engine params dialog ──────────────────────────────────────────────────
  const [paramsOpen,  setParamsOpen]  = useState(false)
  const [params,      setParams]      = useState(null)   // loaded from /config/
  const [paramsSaving, setParamsSaving] = useState(false)

  const { data: configData } = useQuery({
    queryKey: ['purchasing-config'],
    queryFn:  () => purchasingApi.config(),
    staleTime: 60_000,
    enabled: !!isAdmin,
  })
  useEffect(() => {
    if (configData?.data) setParams(configData.data)
  }, [configData])

  const handleSaveParams = async () => {
    if (!params) return
    setParamsSaving(true)
    try {
      await purchasingApi.updateConfig(params)
      qc.invalidateQueries({ queryKey: ['purchasing-config'] })
      setParamsOpen(false)
    } catch (err) {
      toast.error('خطأ في حفظ الإعدادات: ' + (err?.response?.data?.errors
        ? JSON.stringify(err.response.data.errors) : err.message))
    } finally {
      setParamsSaving(false)
    }
  }

  // Manual trigger mutation
  // opts may include { full: true } to force a full 365-day SOFTECH re-sync.
  const triggerMutation = useMutation({
    mutationFn: (opts = {}) => purchasingApi.triggerRun(opts),
    onSuccess: (_data, opts) => {
      setTriggerTime(Date.now())
      setIsFullTrigger(!!(opts?.full))
      setPreTriggerRunId(runId)         // snapshot old runId to detect new run
      qc.invalidateQueries({ queryKey: ['purchasing-run-latest'] })
      qc.invalidateQueries({ queryKey: ['purchasing-run-active'] })   // immediately start polling active
    },
  })

  // Catch-up: robust chunked sales backfill + engine run — used when the
  // scheduled 2 AM sync missed SOFTECH and the sales data went stale.
  const catchupMutation = useMutation({
    mutationFn: () => purchasingApi.catchupSync(),
    onSuccess: () => {
      setTriggerTime(Date.now())
      setIsFullTrigger(true)            // treat like a long run for progress polling
      setPreTriggerRunId(runId)
      qc.invalidateQueries({ queryKey: ['purchasing-run-latest'] })
      qc.invalidateQueries({ queryKey: ['purchasing-run-active'] })
    },
    onError: (err) => {
      const msg = err?.response?.data?.detail || 'تعذّرت مزامنة التعويض'
      toast.error(msg)
    },
  })

  // Items/catalog refresh — new items + column updates (price, itemtrans, امر
  // التوريد, tax). Runs in the background; we poll /sync/logs/ for OUR SyncRun id
  // and surface an inline toast on completion (no need to open the Sync page).
  const [itemsSyncRunId, setItemsSyncRunId] = useState(null)
  const [itemsToast,     setItemsToast]     = useState(null)   // { type, msg }
  const itemsSyncMutation = useMutation({
    mutationFn: () => purchasingApi.syncItems(),
    onSuccess: (res) => {
      setItemsToast({ type: 'info', msg: '📦 جارٍ مزامنة كتالوج الأصناف…' })
      setItemsSyncRunId(res?.data?.sync_run_id ?? null)
    },
    onError: (err) => setItemsToast({ type: 'error', msg: err?.response?.data?.detail || 'تعذّرت مزامنة الأصناف' }),
  })

  // Poll /sync/logs/ while an items sync we started is in flight; match by id so
  // concurrent scheduled sync lanes don't spoof completion. (RQ v5 removed
  // useQuery onSuccess → read `data` in an effect below.)
  const itemsPoll = useQuery({
    queryKey: ['items-sync-poll', itemsSyncRunId],
    queryFn:  () => syncApi.logs().then(r => r.data),
    enabled:  itemsSyncRunId != null,
    refetchInterval: 2500,
  })

  useEffect(() => {
    if (itemsSyncRunId == null) return
    const runs = itemsPoll.data
    const run  = Array.isArray(runs) ? runs.find(x => x.id === itemsSyncRunId) : null
    if (!run) return
    if (run.status === 'running') {
      // Live phase from SyncRun.progress (categories → items → barcodes).
      const p = run.progress || {}
      if (p.message) {
        const step = p.step && p.steps ? ` (${p.step}/${p.steps})` : ''
        setItemsToast({ type: 'info', msg: `📦 ${p.message}${step}` })
      }
      return
    }
    if (run.status === 'success') {
      setItemsToast({ type: 'success', msg: `✓ تم تحديث الأصناف — ${(run.records_synced || 0).toLocaleString('en-US')} سجل` })
    } else {
      setItemsToast({ type: 'error', msg: `✗ فشلت مزامنة الأصناف: ${run.error_message || ''}`.trim() })
    }
    setItemsSyncRunId(null)   // stop polling
  }, [itemsPoll.data, itemsSyncRunId])

  // Auto-dismiss the toast a few seconds after it reaches a terminal state.
  useEffect(() => {
    if (!itemsToast || itemsToast.type === 'info') return
    const t = setTimeout(() => setItemsToast(null), 7000)
    return () => clearTimeout(t)
  }, [itemsToast])

  const s = summaryData || {}

  // Sales-data staleness (drives the catch-up button emphasis). Days between the
  // latest sale the run saw and when it ran.
  const saleStaleDays = latestRun?.data_through_date
    ? Math.max(0, Math.floor(
        (new Date(latestRun.finished_at || Date.now()) - new Date(latestRun.data_through_date)) / 86_400_000))
    : 0
  const salesStale = saleStaleDays > 2

  // ── Derived helpers for params modal ────────────────────────────────────────
  const weightsSum = params
    ? +((params.weight_30d || 0) + (params.weight_90d || 0) + (params.weight_365d || 0)).toFixed(4)
    : 0
  const weightsOk = Math.abs(weightsSum - 1) < 0.001

  const handleParamChange = (field, raw) => {
    const v = raw === '' ? '' : parseFloat(raw)
    setParams(prev => ({ ...prev, [field]: v }))
  }

  // Run engine with the currently-displayed params as one-time overrides (does NOT save to DB)
  const handleRunWithParams = () => {
    if (!weightsOk) {
      toast.warning('مجموع الأوزان يجب أن يكون 1.0 قبل التشغيل')
      return
    }
    setPreTriggerRunId(runId)
    triggerMutation.mutate({ params, full: false })
    setParamsOpen(false)
  }

  return (
    <div className="min-h-full bg-gray-50" dir="rtl">
      {confirmUi}

      {/* ── Engine params modal ──────────────────────────────────────────────── */}
      {paramsOpen && (
        <div
          className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4"
          onClick={e => { if (e.target === e.currentTarget) setParamsOpen(false) }}
        >
          <div className="bg-white rounded-2xl shadow-2xl w-full max-w-sm flex flex-col max-h-[90vh]" dir="rtl">
            {/* Modal header — sticky */}
            <div className="flex items-center justify-between px-5 py-4 border-b border-gray-100 shrink-0">
              <h3 className="font-black text-gray-900 text-base">⚙ إعدادات محرك الطلب</h3>
              <button
                onClick={() => setParamsOpen(false)}
                className="text-gray-400 hover:text-gray-600 text-lg leading-none"
              >✕</button>
            </div>

            {/* Scrollable body */}
            <div className="px-5 py-4 space-y-5 overflow-y-auto flex-1 min-h-0">

              {/* Weights section */}
              <div>
                <p className="text-xs font-bold text-gray-500 uppercase tracking-wide mb-3">
                  أوزان المعدل الموزون
                </p>
                <div className="space-y-2.5">
                  {[
                    { field: 'weight_30d',  label: 'وزن معدل 30 يوم',  hint: '0.0 – 1.0' },
                    { field: 'weight_90d',  label: 'وزن معدل 90 يوم',  hint: '0.0 – 1.0' },
                    { field: 'weight_365d', label: 'وزن معدل 365 يوم', hint: '0.0 – 1.0' },
                  ].map(({ field, label, hint }) => (
                    <label key={field} className="flex items-center justify-between gap-3">
                      <span className="text-sm text-gray-700 flex-1">{label}</span>
                      <div className="flex items-center gap-1.5">
                        <span className="text-xs text-gray-400">{hint}</span>
                        <input
                          type="number"
                          step="0.05"
                          min="0"
                          max="1"
                          value={params?.[field] ?? ''}
                          onChange={e => handleParamChange(field, e.target.value)}
                          className="w-20 border border-gray-200 rounded-lg px-2 py-1 text-sm text-center
                                     focus:outline-none focus:border-brand-400"
                        />
                      </div>
                    </label>
                  ))}
                </div>
                {/* Weights sum indicator */}
                <div className={`mt-2 text-xs font-semibold px-2 py-1 rounded-lg inline-flex items-center gap-1 ${
                  weightsOk ? 'bg-green-50 text-green-700' : 'bg-red-50 text-red-600'
                }`}>
                  {weightsOk ? '✓' : '⚠'} المجموع: {weightsSum}
                  {!weightsOk && ' (يجب أن يكون 1.0)'}
                </div>
              </div>

              {/* ── Safety stock tiers ─────────────────────────────────────── */}
              <div className="border border-amber-200 bg-amber-50/50 rounded-xl p-3.5 space-y-3">
                <p className="text-xs font-bold text-amber-800 uppercase tracking-wide">
                  ⚖ كمية الأمان (MinRequired)
                </p>

                {/* Explanation banner */}
                <div className="text-[11px] text-amber-700 bg-amber-100/60 rounded-lg px-3 py-2 leading-relaxed">
                  المنطق: يُضرب المتوسط الشهري × المعامل للحصول على <b>الفعّال</b>،
                  ثم يُختار الصف المناسب من الجدول أدناه.
                  الخانات الثابتة (◼) قابلة للتعديل مباشرة.
                </div>

                {/* Multiplier + high-threshold row */}
                <div className="grid grid-cols-2 gap-2">
                  <label className="flex flex-col gap-0.5">
                    <span className="text-[11px] font-semibold text-gray-600">المعامل (×)</span>
                    <span className="text-[10px] text-gray-400">يُضرب في المتوسط · 1.0 = Excel</span>
                    <input
                      type="number" step="0.1" min="0.5" max="3.0"
                      value={params?.ss_multiplier ?? ''}
                      onChange={e => handleParamChange('ss_multiplier', e.target.value)}
                      className="border border-amber-200 rounded-lg px-2 py-1 text-sm text-center
                                 focus:outline-none focus:border-amber-400 bg-white"
                    />
                  </label>
                  <label className="flex flex-col gap-0.5">
                    <span className="text-[11px] font-semibold text-gray-600">حد الصيغة (≥)</span>
                    <span className="text-[10px] text-gray-400">الفعّال ≥ هذا {fa()} تقريب لأعلى</span>
                    <input
                      type="number" step="0.5" min="0.5" max="10"
                      value={params?.ss_high_threshold ?? ''}
                      onChange={e => handleParamChange('ss_high_threshold', e.target.value)}
                      className="border border-amber-200 rounded-lg px-2 py-1 text-sm text-center
                                 focus:outline-none focus:border-amber-400 bg-white"
                    />
                  </label>
                </div>

                {/* Tier table — header */}
                <div className="rounded-lg overflow-hidden border border-amber-200 text-[11px]">
                  <div className="grid grid-cols-3 bg-amber-100 text-amber-800 font-bold px-2 py-1.5 text-center">
                    <span>نطاق الفعّال</span>
                    <span>القاعدة</span>
                    <span>كمية الأمان</span>
                  </div>

                  {/* Tier rows — rendered live using current param values */}
                  {(() => {
                    const m    = parseFloat(params?.ss_multiplier)     || 1.0
                    const high = parseFloat(params?.ss_high_threshold) || 2.0
                    const mid  = parseFloat(params?.ss_tier_mid)       ?? 2.0
                    const low  = parseFloat(params?.ss_tier_low)       ?? 1.0
                    const vlow = parseFloat(params?.ss_tier_vlow)      ?? 0.5

                    const rowCls = 'grid grid-cols-3 px-2 py-1.5 text-center items-center border-t border-amber-100'
                    const inputCls = 'w-14 border border-amber-300 rounded px-1 py-0.5 text-center text-xs bg-white focus:outline-none focus:border-amber-500 mx-auto block'

                    return (
                      <>
                        {/* High-demand tier: formula */}
                        <div className={`${rowCls} bg-red-50`}>
                          <span className="text-red-700 font-semibold">≥ {high}</span>
                          <span className="text-gray-500">تقريب لأعلى<br/><span className="text-[10px]">⌈فعّال⌉</span></span>
                          <span className="text-red-700 font-bold">
                            مثال: {high} {fa()} {Math.ceil(high * m)}, {high * 2} {fa()} {Math.ceil(high * 2 * m)}
                          </span>
                        </div>

                        {/* Mid tier */}
                        <div className={`${rowCls} bg-orange-50`}>
                          <span className="text-orange-700">0.5 – {high}</span>
                          <span className="text-gray-500">ثابت ◼</span>
                          <input
                            type="number" step="0.5" min="0" max="50"
                            value={params?.ss_tier_mid ?? ''}
                            onChange={e => handleParamChange('ss_tier_mid', e.target.value)}
                            className={inputCls}
                          />
                        </div>

                        {/* Low tier */}
                        <div className={`${rowCls} bg-yellow-50`}>
                          <span className="text-yellow-700">0.16 – 0.5</span>
                          <span className="text-gray-500">ثابت ◼</span>
                          <input
                            type="number" step="0.5" min="0" max="50"
                            value={params?.ss_tier_low ?? ''}
                            onChange={e => handleParamChange('ss_tier_low', e.target.value)}
                            className={inputCls}
                          />
                        </div>

                        {/* Very-low tier */}
                        <div className={`${rowCls} bg-green-50`}>
                          <span className="text-green-700">0.016 – 0.16</span>
                          <span className="text-gray-500">ثابت ◼</span>
                          <input
                            type="number" step="0.5" min="0" max="50"
                            value={params?.ss_tier_vlow ?? ''}
                            onChange={e => handleParamChange('ss_tier_vlow', e.target.value)}
                            className={inputCls}
                          />
                        </div>

                        {/* Zero tier */}
                        <div className={`${rowCls} bg-gray-50`}>
                          <span className="text-gray-400">{'< 0.016'}</span>
                          <span className="text-gray-400">لا يُحسب</span>
                          <span className="text-gray-400 font-bold">0</span>
                        </div>
                      </>
                    )
                  })()}
                </div>

                {/* Live preview examples */}
                <div className="text-[11px] bg-white/80 rounded-lg border border-amber-100 px-2.5 py-2">
                  <div className="font-semibold text-amber-800 mb-1.5">معاينة حية — أمثلة:</div>
                  <div className="grid grid-cols-2 gap-x-4 gap-y-0.5">
                    {[0.01, 0.05, 0.3, 0.8, 2, 5, 15].map(avg => {
                      const m    = parseFloat(params?.ss_multiplier)     || 1.0
                      const high = parseFloat(params?.ss_high_threshold) || 2.0
                      const mid  = parseFloat(params?.ss_tier_mid)       ?? 2.0
                      const low  = parseFloat(params?.ss_tier_low)       ?? 1.0
                      const vlow = parseFloat(params?.ss_tier_vlow)      ?? 0.5
                      const eff  = avg * m
                      const ss   = eff >= high ? Math.ceil(eff)
                                 : eff >= 0.5  ? mid
                                 : eff >= 0.16 ? low
                                 : eff >= 0.016 ? vlow
                                 : 0
                      const tier = eff >= high ? 'عالي' : eff >= 0.5 ? 'متوسط' : eff >= 0.16 ? 'منخفض' : eff >= 0.016 ? 'نادر' : 'صفر'
                      return (
                        <div key={avg} className="flex justify-between text-gray-600 py-0.5 border-b border-gray-50">
                          <span>متوسط <b>{avg}</b>/شهر</span>
                          <span>{fa()} أمان <b className="text-amber-700">{ss}</b> <span className="text-gray-400">({tier})</span></span>
                        </div>
                      )
                    })}
                  </div>
                </div>

                {/* Reset all to defaults */}
                <button data-tour="purchasing-engine-settings-safety-reset"
                  type="button"
                  onClick={() => {
                    handleParamChange('ss_multiplier',     '1.0')
                    handleParamChange('ss_high_threshold', '2.0')
                    handleParamChange('ss_tier_mid',       '2.0')
                    handleParamChange('ss_tier_low',       '1.0')
                    handleParamChange('ss_tier_vlow',      '0.5')
                  }}
                  className="text-[11px] text-amber-600 hover:text-amber-800 underline"
                >
                  إعادة جميع إعدادات الأمان للافتراضي
                </button>
              </div>

              {/* ABC thresholds */}
              <div>
                <p className="text-xs font-bold text-gray-500 uppercase tracking-wide mb-3">
                  حدود تصنيف ABC (تراكمي %)
                </p>
                <div className="space-y-2.5">
                  {[
                    { field: 'abc_a_threshold', label: 'نهاية فئة A (%)', hint: 'افتراضي: 70' },
                    { field: 'abc_b_threshold', label: 'نهاية فئة B (%)', hint: 'افتراضي: 90' },
                  ].map(({ field, label, hint }) => (
                    <label key={field} className="flex items-center justify-between gap-3">
                      <span className="text-sm text-gray-700 flex-1">{label}</span>
                      <div className="flex items-center gap-1.5">
                        <span className="text-xs text-gray-400">{hint}</span>
                        <input
                          type="number"
                          step="1"
                          min="1"
                          max="99"
                          value={params?.[field] ?? ''}
                          onChange={e => handleParamChange(field, e.target.value)}
                          className="w-20 border border-gray-200 rounded-lg px-2 py-1 text-sm text-center
                                     focus:outline-none focus:border-brand-400"
                        />
                      </div>
                    </label>
                  ))}
                </div>
                <p className="text-xs text-gray-400 mt-1.5">
                  A ≤ {params?.abc_a_threshold ?? '—'}% &nbsp;·&nbsp;
                  B ≤ {params?.abc_b_threshold ?? '—'}% &nbsp;·&nbsp;
                  C ≤ 100%
                </p>
              </div>

              {/* ── Coverage horizon (per ABC class) ────────────────────────── */}
              <div className="border border-indigo-200 bg-indigo-50/50 rounded-xl p-3.5 space-y-3">
                <p className="text-xs font-bold text-indigo-800 uppercase tracking-wide">
                  📦 أشهر التغطية (لكل فئة ABC)
                </p>

                <div className="text-[11px] text-indigo-700 bg-indigo-100/60 rounded-lg px-3 py-2 leading-relaxed">
                  عدد أشهر الاستهلاك التي يُملأ إليها المخزون لكل فئة.
                  الهدف = <b>الأكبر</b> من ( كمية الأمان ، المتوسط الشهري × أشهر التغطية ).
                  كمية الأمان تبقى ثابتة (شهر واحد) فلا تتضخم الأصناف بطيئة الحركة والمرتفعة الثمن —
                  التغطية تُضاعف فقط الاستهلاك الفعلي.
                  <b> 1.0 = السلوك الحالي.</b>
                </div>

                <div className="grid grid-cols-3 gap-2">
                  {[
                    { field: 'coverage_months_a', label: 'فئة A', tone: 'text-emerald-700' },
                    { field: 'coverage_months_b', label: 'فئة B', tone: 'text-amber-700' },
                    { field: 'coverage_months_c', label: 'فئة C', tone: 'text-sky-700' },
                  ].map(({ field, label, tone }) => (
                    <label key={field} className="flex flex-col gap-0.5">
                      <span className={`text-[11px] font-bold ${tone}`}>{label}</span>
                      <span className="text-[10px] text-gray-400">شهر</span>
                      <input
                        type="number" step="0.25" min="0.25" max="6"
                        value={params?.[field] ?? ''}
                        onChange={e => handleParamChange(field, e.target.value)}
                        className="border border-indigo-200 rounded-lg px-2 py-1 text-sm text-center
                                   focus:outline-none focus:border-indigo-400 bg-white"
                      />
                    </label>
                  ))}
                </div>

                {/* Live preview — how a rate/mo maps to target per class */}
                <div className="text-[11px] bg-white/80 rounded-lg border border-indigo-100 px-2.5 py-2">
                  <div className="font-semibold text-indigo-800 mb-1.5">
                    معاينة — الهدف حسب المتوسط الشهري (مخزون أمان مثال):
                  </div>
                  <div className="space-y-0.5">
                    {(() => {
                      const m    = parseFloat(params?.ss_multiplier)     || 1.0
                      const high = parseFloat(params?.ss_high_threshold) || 2.0
                      const mid  = parseFloat(params?.ss_tier_mid)  ?? 2.0
                      const low  = parseFloat(params?.ss_tier_low)  ?? 1.0
                      const vlow = parseFloat(params?.ss_tier_vlow) ?? 0.5
                      const cA = parseFloat(params?.coverage_months_a) || 1.0
                      const cB = parseFloat(params?.coverage_months_b) || 1.0
                      const cC = parseFloat(params?.coverage_months_c) || 1.0
                      const floorOf = (avg) => {
                        const eff = avg * m
                        return eff >= high ? Math.ceil(eff)
                             : eff >= 0.5  ? mid
                             : eff >= 0.16 ? low
                             : eff >= 0.016 ? vlow : 0
                      }
                      const tgt = (avg, c) => {
                        const t = Math.max(floorOf(avg), avg * c)
                        return Math.round(t * 100) / 100
                      }
                      return [0.08, 0.3, 1, 5].map(avg => (
                        <div key={avg} className="flex justify-between text-gray-600 border-b border-gray-50 py-0.5">
                          <span>متوسط <b>{avg}</b>/شهر</span>
                          <span className="tabular-nums">
                            A{fa()}<b className="text-emerald-700">{tgt(avg, cA)}</b> &nbsp;
                            B{fa()}<b className="text-amber-700">{tgt(avg, cB)}</b> &nbsp;
                            C{fa()}<b className="text-sky-700">{tgt(avg, cC)}</b>
                          </span>
                        </div>
                      ))
                    })()}
                  </div>
                </div>

                <button data-tour="purchasing-engine-settings-coverage-reset"
                  type="button"
                  onClick={() => {
                    handleParamChange('coverage_months_a', '1.0')
                    handleParamChange('coverage_months_b', '1.0')
                    handleParamChange('coverage_months_c', '1.0')
                  }}
                  className="text-[11px] text-indigo-600 hover:text-indigo-800 underline"
                >
                  إعادة التغطية للافتراضي (1 شهر)
                </button>
              </div>

              {/* ── In-transit freshness cutoff ─────────────────────────────── */}
              <div className="border border-sky-200 bg-sky-50/50 rounded-xl p-3.5 space-y-2">
                <p className="text-xs font-bold text-sky-800 uppercase tracking-wide">
                  🚚 عمر البضاعة بالطريق
                </p>
                <div className="text-[11px] text-sky-700 bg-sky-100/60 rounded-lg px-3 py-2 leading-relaxed">
                  التحويلات الأقدم من هذا العمر تُعتبر مستندات قديمة/غير مطابقة (استُلمت ولم يُربط سند الاستلام، أو مكرّرة/ملغاة)
                  ولا تُحتسب ضمن البضاعة بالطريق. التحويلات الحقيقية تُستلم خلال ~٣ أيام.
                  <b> 0 = بدون حد.</b>
                </div>
                <label className="flex items-center justify-between gap-3">
                  <span className="text-sm text-gray-700 flex-1">أقصى عمر (أيام)</span>
                  <div className="flex items-center gap-1.5">
                    <span className="text-xs text-gray-400">افتراضي 14</span>
                    <input
                      type="number" step="1" min="0" max="365"
                      value={params?.in_transit_max_age_days ?? ''}
                      onChange={e => handleParamChange('in_transit_max_age_days', e.target.value)}
                      className="w-20 border border-sky-200 rounded-lg px-2 py-1 text-sm text-center
                                 focus:outline-none focus:border-sky-400 bg-white"
                    />
                  </div>
                </label>
              </div>

            </div>

            {/* Modal footer — sticky */}
            <div className="flex gap-2 px-5 py-4 border-t border-gray-100 bg-gray-50 rounded-b-2xl shrink-0">
              {/* Save as default (writes to DB) */}
              <button data-tour="purchasing-engine-settings-save"
                onClick={handleSaveParams}
                disabled={paramsSaving || !params}
                className="flex-1 text-xs px-3 py-2 rounded-lg bg-gray-700 text-white hover:bg-gray-800
                           disabled:opacity-50 font-semibold transition-colors"
              >
                {paramsSaving ? '⏳ حفظ...' : '💾 حفظ كافتراضي'}
              </button>
              {/* Run now with these params as one-time overrides */}
              <button data-tour="purchasing-engine-settings-run"
                onClick={handleRunWithParams}
                disabled={triggerMutation.isLoading || !params || !weightsOk}
                className="flex-1 text-xs px-3 py-2 rounded-lg bg-brand-600 text-white hover:bg-brand-700
                           disabled:opacity-50 font-semibold transition-colors"
              >
                {triggerMutation.isLoading ? '⏳ جارٍ...' : '▶ تشغيل الآن'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Page Header */}
      <div className="bg-white border-b border-gray-200 px-6 py-4 sticky top-0 z-30">
        <div className="flex items-center justify-between gap-4 flex-wrap">
          <div>
            <h1 className="text-lg font-black text-gray-900">لوحة المشتريات الأمثل</h1>
            <p className="text-xs text-gray-400 mt-0.5">
              تحليل معدلات الطلب · مخزون الأمان · الفجوات · تصنيف ABC
            </p>
          </div>
          <div className="flex items-center gap-3 flex-wrap">
            <RunStatusBadge run={latestRun} lastAttempt={lastAttempt} />

            {/* Export button + dropdown */}
            <div>
              <button ref={exportRef} data-tour="purchasing-engine-export"
                onClick={() => setExportOpen(v => !v)}
                disabled={exporting}
                className="text-xs px-3 py-1.5 rounded-lg border border-gray-300 bg-white text-gray-700
                           hover:bg-gray-50 disabled:opacity-50 flex items-center gap-1.5"
              >
                {exporting ? '⏳ جارٍ التصدير...' : '⬇ تصدير'}
              </button>
              <Popover open={!exportOpen && exportJobs.some(j => j.running || j.error)} anchorRef={exportRef}
                onClose={NOOP} role="status" ariaLabel="تقدم التصدير" className="w-72 p-2"
                data-tour="purchasing-engine-export-progress">
                {exportJobs.map((j, i) => <ExportJobStatus key={i} exp={j} className="w-full" />)}
              </Popover>

              <Popover open={exportOpen} anchorRef={exportRef} onClose={closeExport}
                ariaLabel="خيارات التصدير" className="p-3 w-72">
                  <p className="text-xs font-semibold text-gray-500 mb-2">خيارات التصدير</p>

                  {/* Branch filter (only relevant in branch view) */}
                  {viewTab === 'branch' && (
                    <div className="mb-2">
                      <label className="text-xs text-gray-500 block mb-1">الفرع</label>
                      <BranchMultiSelect className="w-full" menuClassName="min-w-[240px]" branches={branches}
                        selected={exportBranch} onChange={setExportBranch} />
                    </div>
                  )}

                  {/* ABC filter */}
                  <div className="mb-3">
                    <label className="text-xs text-gray-500 block mb-1">تصنيف ABC</label>
                    <MultiSelectFilter className="w-full" showCode={false} allLabel="كل الفئات"
                      options={EXPORT_ABC_OPTIONS} selected={exportAbc} onChange={setExportAbc} />
                  </div>

                  {/* Demand-fill horizon — applies to ALL exports below (flat + pivot).
                      Empty = the normal 1-month order (revert). */}
                  <div className="border-t border-gray-100 pt-2 mb-2">
                    <div className="flex items-center gap-1.5 mb-1">
                      <span className="text-[11px] text-gray-500 shrink-0">📦 تعبئة الطلب لـ</span>
                      <input type="number" min="0.1" step="0.1" value={pivotCoverage}
                        onChange={e => setPivotCoverage(e.target.value)} placeholder="1 (افتراضي)"
                        className="w-20 border border-gray-200 rounded-lg px-2 py-1 text-xs text-center focus:outline-none focus:border-indigo-400" />
                      <span className="text-[10px] text-gray-400 shrink-0">شهر</span>
                      <select value={pivotRoundAt} onChange={e => setPivotRoundAt(e.target.value)}
                        className="flex-1 border border-gray-200 rounded-lg px-1.5 py-1 text-[11px]"
                        title="مكان التقريب لأقرب عبوة كاملة (المحوري فقط)">
                        <option value="total">تقريب على الإجمالي (المحوري)</option>
                        <option value="branch">تقريب لكل فرع (المحوري)</option>
                      </select>
                    </div>
                    <p className="text-[10px] text-gray-400">
                      اترك الحقل فارغاً للطلب الشهري المعتاد. أقل من 1 = تقليل الطلب لنسبة الشهر (مثال 0.8 = 80%). أكبر من 1 = شراء أعمق مع الحفاظ على حد الأمان للأصناف بطيئة الحركة (بلا تضخيم). يطبَّق على كل التصديرات أدناه.
                    </p>
                  </div>

                  <div className="flex gap-2 mb-2">
                    <button data-tour="purchasing-engine-export-excel"
                      onClick={() => handleExport('xlsx')}
                      className="flex-1 text-xs px-2 py-1.5 rounded-lg bg-emerald-600 text-white
                                 hover:bg-emerald-700 font-semibold flex items-center justify-center gap-1"
                    >
                      📊 Excel
                      {String(pivotCoverage).trim() !== '' && (
                        <span className="text-[10px] bg-white/20 rounded px-1">{pivotCoverage}m</span>
                      )}
                    </button>
                    <button data-tour="purchasing-engine-export-csv"
                      onClick={() => handleExport('csv')}
                      className="flex-1 text-xs px-2 py-1.5 rounded-lg bg-gray-100 text-gray-700
                                 hover:bg-gray-200 font-semibold"
                    >
                      📄 CSV
                    </button>
                  </div>

                  {/* Pivot Excel — matches Power Query reference format */}
                  <div className="border-t border-gray-100 pt-2">
                    <p className="text-xs text-gray-400 mb-1.5">تصدير المحوري (مطابق لنموذج Power Query) — يستخدم إعداد التعبئة أعلاه</p>

                    <button data-tour="purchasing-engine-pivot-export"
                      onClick={() => handleExport('xlsx', 'pivot')}
                      className="w-full text-xs px-2 py-1.5 rounded-lg bg-indigo-600 text-white
                                 hover:bg-indigo-700 font-semibold flex items-center justify-center gap-1.5"
                    >
                      🗂 Pivot Excel (أولويات النواقص)
                      {String(pivotCoverage).trim() !== '' && (
                        <span className="text-[10px] bg-white/20 rounded px-1">{pivotCoverage} شهر</span>
                      )}
                    </button>
                  </div>

                  {/* Experimental advanced pathway — parallel comparison */}
                  <div className="border-t border-gray-100 pt-2">
                    <p className="text-xs text-gray-400 mb-1.5">تحليل متقدم (تجريبى — مقارنة الحالى بالمتقدم)</p>
                    <div className="flex items-center gap-1.5 mb-1.5">
                      <span className="text-[11px] text-gray-500 shrink-0">💰 ميزانية الشراء</span>
                      <input type="number" min="0" step="1000" value={advBudget}
                        onChange={e => setAdvBudget(e.target.value)} placeholder="بلا حد"
                        className="flex-1 border border-gray-200 rounded-lg px-2 py-1 text-xs text-center focus:outline-none focus:border-fuchsia-400" />
                      <span className="text-[10px] text-gray-400">ج.م</span>
                    </div>
                    <button data-tour="purchasing-engine-advanced-export"
                      onClick={handleAdvancedExport}
                      className="w-full text-xs px-2 py-1.5 rounded-lg bg-fuchsia-600 text-white
                                 hover:bg-fuchsia-700 font-semibold flex items-center justify-center gap-1.5"
                      title="محرك موازٍ لا يمسّ الحساب الحالى: تنقية الجملة، الاتجاه، الموسمية، أمان إحصائى، نقطة إعادة الطلب، تصنيف الطلب، وأولوية الشراء حسب العائد ضمن ميزانية. يُفضّل اختيار فرع واحد."
                    >
                      🧪 تحليل متقدم (A–E)
                    </button>
                    <p className="text-[10px] text-gray-400 mt-1">حدّد ميزانية لترتيب المشتريات حسب العائد وتمييز الممول/المؤجل. على كل الفروع قد يستغرق دقيقة — اختر فرعاً للأسرع.</p>

                    <button data-tour="purchasing-engine-advanced-pivot"
                      onClick={handleAdvancedPivotExport}
                      className="w-full mt-2 text-xs px-2 py-1.5 rounded-lg bg-fuchsia-100 text-fuchsia-800
                                 hover:bg-fuchsia-200 font-semibold flex items-center justify-center gap-1.5 border border-fuchsia-300"
                      title="ورقة طلب الموردين: صف واحد لكل صنف، أعمدة الفروع، القطع لكل فرع بوحدات كاملة والشراء بعبوات كاملة. تشمل ورقة شرح للطريقة."
                    >
                      📦 طلب الموردين (محورى — صف لكل صنف)
                    </button>
                    <p className="text-[10px] text-gray-400 mt-1">صف واحد لكل صنف · قطع كل فرع (وحدات) · شراء بعبوات كاملة · ورقة «الشرح» بالملف.</p>
                  </div>
              </Popover>
            </div>

            {canRunEngine && (
              <div className="flex items-center gap-2 flex-wrap">
                <>
                {/* ── Catch-up ── robust chunked backfill for when the scheduled
                    sync missed SOFTECH and sales went stale. Emphasised when stale. */}
                <button data-tour="purchasing-engine-catchup"
                  onClick={async () => {
                    if (isRunning || catchupMutation.isLoading) return
                    if (!(await confirmInline(
                      (salesStale ? `المبيعات متأخرة ${saleStaleDays} يوم. ` : '') +
                      'مزامنة تعويضية: تجلب المبيعات المتأخرة على دفعات ثم تعيد تشغيل المحرك.\n'
                      + 'قد تستغرق عدة دقائق. هل تريد المتابعة؟',
                      { confirmLabel: 'متابعة' }
                    ))) return
                    catchupMutation.mutate()
                  }}
                  disabled={isRunning || triggerMutation.isLoading || catchupMutation.isLoading}
                  className={`text-xs px-3 py-1.5 rounded-lg border font-semibold transition-colors
                             flex items-center gap-1.5 disabled:opacity-40 ${
                    salesStale
                      ? 'border-red-400 bg-red-50 text-red-700 hover:bg-red-100 animate-pulse'
                      : 'border-gray-300 bg-white text-gray-600 hover:bg-gray-50'
                  }`}
                  title="تعويض المبيعات المتأخرة (مزامنة على دفعات لا تتوقف عند الفجوات الكبيرة) ثم إعادة تشغيل المحرك — استخدمها إذا لم تصل مزامنة الـ2 صباحاً إلى SOFTECH"
                >
                  {catchupMutation.isLoading ? '⏳ جارٍ...' : '⟳ تعويض المبيعات'}
                  {salesStale && !catchupMutation.isLoading && ` (${saleStaleDays}ي)`}
                </button>

                {/* ── Full Sync 365d ── re-syncs the complete rolling year from SOFTECH (admin only;
                    catch-up and the items sync follow the engine-run rule — Z-11g) */}
                {isAdmin && (
                <button data-tour="purchasing-engine-full-sync"
                  onClick={async () => {
                    if (isRunning) return
                    if (!(await confirmInline(
                      'مزامنة كاملة 365 يوم من SOFTECH — ستستغرق 5 – 8 دقائق.\nهل تريد المتابعة؟',
                      { confirmLabel: 'متابعة' }
                    ))) return
                    triggerMutation.mutate({ full: true })
                  }}
                  disabled={isRunning || triggerMutation.isLoading}
                  className="text-xs px-3 py-1.5 rounded-lg border border-amber-400 bg-amber-50
                             text-amber-700 hover:bg-amber-100 disabled:opacity-40 font-semibold
                             transition-colors flex items-center gap-1.5"
                  title="مزامنة كاملة 365 يوم من SOFTECH — تحدّث كتالوج الأصناف (أصناف جديدة + الأسعار وصلاحيات الحركة وحالة امر التوريد) ثم مبيعات السنة وإعادة الحساب — تستغرق 5-8 دقائق"
                >
                  🔄 مزامنة كاملة
                </button>
                )}

                {/* ── Items catalog sync ── new items + price/itemtrans/امر التوريد updates */}
                <button data-tour="purchasing-engine-items-sync"
                  onClick={async () => {
                    if (itemsSyncMutation.isLoading) return
                    if (!(await confirmInline(
                      'مزامنة كتالوج الأصناف من SOFTECH: أصناف جديدة + تحديث الأسعار وصلاحيات الحركة وحالة امر التوريد والضرائب.\nهل تريد المتابعة؟',
                      { confirmLabel: 'متابعة' }
                    ))) return
                    itemsSyncMutation.mutate()
                  }}
                  disabled={itemsSyncMutation.isLoading || itemsSyncRunId != null}
                  className="text-xs px-3 py-1.5 rounded-lg border border-sky-400 bg-sky-50
                             text-sky-700 hover:bg-sky-100 disabled:opacity-40 font-semibold
                             transition-colors flex items-center gap-1.5"
                  title="مزامنة جدول الأصناف فقط (الفئات + الأصناف + الباركود) — أسرع من المزامنة الكاملة، لالتقاط أصناف جديدة أو تغييرات الأعمدة (السعر، صلاحيات الحركة، امر التوريد، الضريبة)"
                >
                  {(itemsSyncMutation.isLoading || itemsSyncRunId != null) ? '⏳ جارٍ...' : '📦 مزامنة الأصناف'}
                </button>
                </>

                {/* ── Settings + Quick Run ── */}
                <div className="flex items-center rounded-lg overflow-hidden border border-brand-600 shadow-sm">
                  {/* ⚙ Settings — opens params modal (admin/pharmacist only) */}
                  {isAdmin && (
                  <button data-tour="purchasing-engine-settings"
                    onClick={() => setParamsOpen(true)}
                    className="text-xs px-2.5 py-1.5 bg-white text-brand-700 hover:bg-brand-50
                               border-r border-brand-200 transition-colors"
                    title="ضبط معاملات المحرك"
                  >
                    ⚙
                  </button>
                  )}
                  {/* ▶ Run — incremental (gap-based lookback, typically < 1 min) */}
                  <button data-tour="purchasing-engine-run"
                    onClick={() => triggerMutation.mutate({ full: false })}
                    disabled={isRunning || triggerMutation.isLoading}
                    className="text-xs px-3 py-1.5 bg-brand-600 text-white hover:bg-brand-700
                               disabled:opacity-50 font-semibold transition-colors"
                    title="تشغيل سريع — يزامن من آخر تاريخ بيانات فقط (< دقيقة)"
                  >
                    {isRunning ? '⏳ جارٍ...' : '▶ تشغيل'}
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* ── Engine progress banner — visible while a run is active ── */}
      {isRunning && <EngineRunProgress run={activeRunData} />}

      <div className="max-w-screen-2xl mx-auto px-4 py-6 space-y-5">

        {/* Summary cards */}
        {summaryData && (
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-7 gap-3" data-tour="purchasing-engine-summary">
            <SummaryCard
              label="إجمالي الأصناف"
              value={fmt(s.totalItems, 0)}
              color="brand"
            />
            <SummaryCard
              label="فئة A (أعلى 70%)"
              value={fmt(s.countA, 0)}
              color="green"
              sub="الأعلى قيمةً"
            />
            <SummaryCard
              label="فئة B (70–90%)"
              value={fmt(s.countB, 0)}
              color="brand"
              sub="متوسطة"
            />
            <SummaryCard
              label="فئة C (90–100%)"
              value={fmt(s.countC, 0)}
              color="brand"
              sub="الأقل قيمةً"
            />
            <SummaryCard
              label="أصناف تحتاج شراء"
              value={fmt(s.itemsWithGap, 0)}
              color={s.itemsWithGap > 0 ? 'red' : 'green'}
              sub={s.itemsWithGap > 0 ? 'فجوة في المخزون' : 'مخزون كافٍ'}
            />
            <SummaryCard
              label="قيمة الفجوة (ج.م)"
              value={`${fmt(s.totalGapValue, 0)}`}
              color={s.totalGapValue > 0 ? 'amber' : 'green'}
              sub="إجمالي المطلوب شراؤه"
            />
            <SummaryCard
              label="قيمة مبيعات/شهر"
              value={`${fmt(s.totalMonthlyValue, 0)}`}
              color="brand"
              sub={s.unmatchedSoftech > 0 ? `${fmt(s.unmatchedSoftech, 0)} صنف غير مربوط` : 'ج.م شبكة كاملة'}
            />
          </div>
        )}

        {/* Main card */}
        <div className="bg-white rounded-2xl border border-gray-100 shadow-sm overflow-hidden">

          {/* View tabs */}
          <div className="flex items-center border-b border-gray-100 px-4 pt-3 gap-1" data-tour="purchasing-engine-view-tabs">
            {VIEW_TABS.map(t => (
              <button
                key={t.value}
                onClick={() => handleViewTab(t.value)}
                className={`px-4 py-2 text-sm font-semibold rounded-t-lg transition-colors ${
                  viewTab === t.value
                    ? 'bg-brand-600 text-white'
                    : 'text-gray-500 hover:text-gray-800 hover:bg-gray-50'
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>

          {/* ABC filter + search bar — hidden on Transfer and Lost Sales tabs */}
          {viewTab !== 'transfer' && viewTab !== 'lostsales' && (
            <>
              <div className="flex flex-wrap items-center gap-2 px-4 py-3 border-b border-gray-100" data-tour="purchasing-engine-abc-filter">
                {ABC_TABS.map(t => (
                  <button
                    key={t.value}
                    onClick={() => setAbcFilter(t.value)}
                    className={`px-3 py-1 text-xs font-bold rounded-full border transition-colors ${
                      abcFilter === t.value
                        ? 'bg-brand-600 text-white border-brand-600'
                        : 'border-gray-200 text-gray-500 hover:border-gray-400'
                    }`}
                  >
                    {t.label}
                  </button>
                ))}

                {/* Advanced filters toggle */}
                <button
                  onClick={() => setShowAdvFilters(v => !v)}
                  className={`px-3 py-1 text-xs font-semibold rounded-full border transition-colors ${
                    showAdvFilters
                      ? 'bg-indigo-600 text-white border-indigo-600'
                      : 'border-gray-200 text-gray-500 hover:border-indigo-400 hover:text-indigo-600'
                  }`}
                >
                  🔍 {showAdvFilters ? 'إخفاء الفلاتر' : 'فلاتر متقدمة'}
                </button>

                <div className="mr-auto flex items-center gap-2">
                  <SavedViewsMenu sv={sv} />
                  <input data-tour="purchasing-engine-search"
                    type="text"
                    placeholder="ابحث عن صنف..."
                    value={search}
                    onChange={e => setSearch(e.target.value)}
                    className="border border-gray-200 rounded-lg px-3 py-1.5 text-sm w-48 focus:outline-none focus:border-brand-400"
                  />
                </div>
              </div>

              {/* Advanced filter panel (collapsible) */}
              {showAdvFilters && (
                <AdvancedFiltersBar
                  opts={filterOpts}
                  filters={itemFilters}
                  onChange={setItemFilters}
                />
              )}
            </>
          )}

          {/* Table content */}
          {viewTab === 'agg' ? (
            <AggregatedTab
              abcFilter={abcFilter}
              search={search}
              ordering={ordering}
              onSort={setOrdering}
              runId={runId}
              itemFilters={itemFilters}
            />
          ) : viewTab === 'branch' ? (
            <BranchTab
              abcFilter={abcFilter}
              search={search}
              ordering={ordering}
              onSort={setOrdering}
              branches={branches}
              runId={runId}
              itemFilters={itemFilters}
            />
          ) : viewTab === 'transfer' ? (
            <TransferRecsTab canReview={canRunEngine} />
          ) : (
            <LostSalesTab />
          )}
        </div>

        {/* Engine info footer */}
        <div className="text-xs text-gray-400 text-center pb-4 space-y-0.5">
          <div>البيانات من SOFTECH ERP (آخر 365 يوم) · الرصيد الحالي من stkbal مباشرةً · تُحدَّث يدوياً</div>
          {params && (
            <div className="font-mono">
              المعادلة الحالية: موزون = معدل30×{((params.weight_30d||0)*100).toFixed(0)}%
              {' + '}معدل90×{((params.weight_90d||0)*100).toFixed(0)}%
              {' + '}معدل365×{((params.weight_365d||0)*100).toFixed(0)}%
              &nbsp;·&nbsp; ABC: A≤{params.abc_a_threshold}% / B≤{params.abc_b_threshold}%
            </div>
          )}
        </div>

      </div>

      {/* Items-sync inline toast — polls /sync/logs/ for our SyncRun; no need to
          open the Sync page. Separate from the demand-engine progress bar. */}
      {itemsToast && (
        <div
          dir="rtl" role="status"
          className={`fixed bottom-4 left-4 z-50 max-w-sm rounded-lg shadow-lg px-4 py-2.5 text-sm
                     flex items-center gap-2 border ${
            itemsToast.type === 'success' ? 'bg-emerald-50 border-emerald-300 text-emerald-800'
            : itemsToast.type === 'error' ? 'bg-red-50 border-red-300 text-red-800'
            : 'bg-sky-50 border-sky-300 text-sky-800'}`}
        >
          {itemsToast.type === 'info' && (
            <span className="animate-spin inline-block h-3.5 w-3.5 border-b-2 border-sky-500 rounded-full shrink-0" />
          )}
          <span className="flex-1">{itemsToast.msg}</span>
          <button onClick={() => setItemsToast(null)}
            className="opacity-60 hover:opacity-100 text-base leading-none">×</button>
        </div>
      )}
    </div>
  )
}
