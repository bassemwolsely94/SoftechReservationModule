/**
 * JournalPage.jsx — «القيود»
 * Route: /finance/journal
 *
 * Review grid of ledger entries (drafts first): filters, multi-select on the shared row selection
 * (header box, Shift ranges, review keyboard ↑↓ Space Enter Ctrl+A), «اعتماد المحدد» in the selection bar →
 * bulk approve with each refusal shown on its row. A row opens EntryEditor in a side panel; «قيد جديد» opens a blank one.
 */
import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { glApi } from '../../../api/client'
import { usePermissions } from '../../../hooks/usePermission'
import useSortableRows from '../../../hooks/useSortableRows'
import useGridKeyboard from '../../../hooks/useGridKeyboard'
import useRowSelection from '../../../hooks/useRowSelection'
import useActedRows from '../../../hooks/useActedRows'
import SelectionBar from '../../../components/SelectionBar'
import SelectAllBox from '../../../components/SelectAllBox'
import { settleBulk } from '../../../utils/bulkSettle'
import useHelpTab from '../../../help/useHelpTab'
import SortTh from '../../../components/SortTh'
import ColumnOrderReset from '../../../components/ColumnOrderReset'
import useColumnOrder from '../../../hooks/useColumnOrder'
import DataFreshnessBar from '../../../components/DataFreshnessBar'
import ProgressBar from '../../../components/ProgressBar'
import BranchMultiSelect from '../../../components/BranchMultiSelect'
import MultiSelectFilter from '../../../components/MultiSelectFilter'
import { SkeletonTable, EmptyState } from '../../../components/ui'
import EntryEditor from './EntryEditor'
import ExceptionsTab from './ExceptionsTab'
import { SOURCE_TYPES } from './RuleEditor'
import {
  BOOKS, STATUS, StatusPill, money, errOf, listOf, todayIso, useGlBranches,
  inputCls, btnPrimary, btnPlain, ErrorBox,
} from './glUi'

// multi-select filter options ({code, name}); «يدوي» = entries with no source document
const STATUS_OPTIONS = Object.entries(STATUS).map(([code, s]) => ({ code, name: s.label }))
const BOOK_OPTIONS = Object.entries(BOOKS).map(([code, name]) => ({ code, name }))
const SOURCE_OPTIONS = [...Object.entries(SOURCE_TYPES).map(([code, name]) => ({ code, name })), { code: 'manual', name: 'يدوي' }]
const csv = (v) => (v || '').split(',').filter(Boolean)

const KEYS_HINT = '⌨ ↑↓ تنقل · مسافة تحديد · Enter فتح القيد · Shift+↑/↓ مدى · Ctrl+A تحديد الكل'

const TH_R = 'text-right px-3 py-2'
// entries grid columns; cell(r, ctx) returns the <td>. The tick box stays first.
const ENTRY_COLUMNS = [
  { key: 'sel', label: null, pinned: true, th: 'px-2 py-2 w-8',
    head: ({ sel }) => <SelectAllBox selection={sel} label="تحديد الكل" />,
    cell: (r, { sel }) => (
      <td className="px-2 py-1.5" onClick={e => e.stopPropagation()}>
        {r.status === 'draft' && <input type="checkbox" aria-label="تحديد" {...sel.boxProps(r)} />}
      </td>) },
  { key: 'number', label: 'رقم القيد', sort: ['number'], th: TH_R,
    cell: r => <td className="px-3 py-1.5 font-mono">{r.number || <span className="text-gray-400">مسودة #{r.id}</span>}</td> },
  { key: 'entry_date', label: 'التاريخ', sort: ['entry_date', 'date'], th: TH_R, cell: r => <td className="px-3 py-1.5">{r.entry_date}</td> },
  { key: 'book', label: 'الدفتر', sort: ['book'], th: TH_R, cell: r => <td className="px-3 py-1.5">{BOOKS[r.book] || r.book}</td> },
  { key: 'branch_name', label: 'الفرع', sort: ['branch_name'], th: TH_R,
    cell: (r, { labelOf }) => <td className="px-3 py-1.5">{labelOf(r.branch_id ?? r.branch, r.branch_name) || '—'}</td> },
  { key: 'description', label: 'البيان', sort: ['description'], th: TH_R,
    cell: (r, { failures, actedOf }) => {
      const reason = failures[r.id]
      return (
        <td className="px-3 py-1.5">
          {r.description}
          {reason !== undefined && <div className="text-xs text-red-600">{reason || 'رُفض'}</div>}
          {actedOf(r.id) && <div className="text-xs text-green-700">✓ اعتُمد {r.number || ''}</div>}
        </td>
      )
    } },
  { key: 'total', label: 'المبلغ', sort: ['total', 'number'], th: 'text-left px-3 py-2',
    cell: r => <td className="px-3 py-1.5 text-left font-mono tabular-nums" dir="ltr">{totalOf(r) === null ? '—' : money(totalOf(r))}</td> },
  { key: 'status', label: 'الحالة', sort: ['status'], th: TH_R, cell: r => <td className="px-3 py-1.5"><StatusPill status={r.status} /></td> },
  { key: 'created_by_name', label: 'أنشأه', sort: ['created_by_name'], th: TH_R,
    cell: r => <td className="px-3 py-1.5 text-xs text-gray-500">{r.created_by_name || ''}</td> },
]
const ENTRY_COLUMNS_NO_SEL = ENTRY_COLUMNS.filter(c => c.key !== 'sel')

const getKey = r => r.id
const MAX_BULK = 500
/** Approve numbers entries in the order the ids arrive, so the ids go by (entry_date, id), never by tick order. */
export function approveOrder(rows, keys) {
  const byId = new Map(rows.map(r => [r.id, r]))
  return [...keys].sort((a, b) => {
    const da = byId.get(a)?.entry_date || ''
    const db = byId.get(b)?.entry_date || ''
    return da < db ? -1 : da > db ? 1 : a - b
  })
}

const totalOf = (e) => e.total_debit ?? e.total ?? e.amount ?? null

function getValue(row, key) {
  if (key === 'total') return totalOf(row)
  return row[key]
}

/** Bulk-approve reply → {id: {ok, number, detail}} whatever list/map shape the server uses. */
function resultsById(data) {
  const list = Array.isArray(data) ? data : Array.isArray(data?.results) ? data.results
    : Object.entries(data?.results || data || {}).map(([id, r]) => ({ id, ...(r || {}) }))
  return Object.fromEntries(list.map(r => [String(r.id), {
    ok: r.ok ?? (r.status === 'approved' || (!!r.number && !r.code)),
    number: r.number, detail: r.detail || r.error || '',
  }]))
}

const monthStartIso = () => `${todayIso().slice(0, 8)}01`

/** Progress of a drafting run (draft-now / redraft): polls the run until it leaves 'running'. */
function RunProgress({ runId, onFinished }) {
  const runQ = useQuery({
    queryKey: ['gl', 'draft-run', runId],
    queryFn: () => glApi.draftRun1(runId).then(r => r.data),
    enabled: !!runId,
    refetchInterval: (q) => (q.state.status === 'error' || (q.state.data && q.state.data.status !== 'running') ? false : 2000),
  })
  const run = runQ.data
  const finished = !!run && run.status !== 'running'
  const started = useRef(Date.now())
  useEffect(() => { if (finished) onFinished?.(run) }, [finished]) // eslint-disable-line react-hooks/exhaustive-deps
  if (!runId) return null
  if (runQ.isError) return <div className="text-sm rounded-lg border border-red-200 bg-red-50 text-red-700 px-3 py-2">تعذّر قراءة حالة الترحيل — حدّث الصفحة</div>
  const c = run?.counts || {}
  const msg = run ? `قُرئ ${c.read ?? 0} · جديد ${c.new ?? 0} · مسودات ${c.drafted ?? 0} · استثناءات ${c.exceptions ?? 0}` : 'جاري البدء…'
  if (!finished) return <ProgressBar label="ترحيل القيود من SOFTECH" message={msg} since={started.current} />
  const ok = run.status === 'success'
  return (
    <div className={`text-sm rounded-lg border px-3 py-2 ${ok ? 'bg-green-50 border-green-200 text-green-800' : 'bg-amber-50 border-amber-200 text-amber-800'}`}>
      {ok ? 'اكتمل الترحيل' : run.status === 'partial' ? 'اكتمل جزئياً' : 'فشل الترحيل'} — {msg}
      {run.detail?.error && <span> · {String(run.detail.error)}</span>}
      {!!run.detail?.vat_missing && <span> · {run.detail.vat_missing} فاتورة بضريبة ناقصة</span>}
      {!!run.detail?.reader_errors && <span> · تعذّرت قراءة: {Object.keys(run.detail.reader_errors).map(k => SOURCE_TYPES[k] || k).join('، ')}</span>}
    </div>
  )
}

export default function JournalPage() {
  const qc = useQueryClient()
  const perms = usePermissions('ledger')
  const { branches, labelOf } = useGlBranches()
  const [params, setParams] = useSearchParams()
  // status / book / branch / source are multi-select arrays (none ticked = all); no ?status in the
  // URL = drafts, ?status= (empty) = all, ?status=draft or ?status=draft,approved pre-fill the filter
  const [filters, setFilters] = useState({
    status: params.get('status') === null ? ['draft'] : csv(params.get('status')), book: [],
    date_from: params.get('date_from') || '', date_to: params.get('date_to') || '', branch: [],
    account: params.get('account') || '', q: '', source: [],
  })
  const tab = params.get('tab') === 'exceptions' ? 'exceptions' : 'entries'   // follows the URL
  const setTab = (t) => { const p = new URLSearchParams(params); if (t === 'exceptions') p.set('tab', t); else p.delete('tab'); setParams(p, { replace: true }) }
  useHelpTab(tab)
  const [runId, setRunId] = useState(null)
  const [runNote, setRunNote] = useState('')
  const [range, setRange] = useState({ from: monthStartIso(), to: todayIso() })
  const [failedBy, setFailedBy] = useState({ key: '', map: {} })
  const [err, setErr] = useState('')
  const [summary, setSummary] = useState('')
  const openId = params.get('entry')
  const [creating, setCreating] = useState(false)
  // the panel remounts only when the user opens another entry, not when a new draft gets its id
  const [editorKey, setEditorKey] = useState('')
  // «creating» ends only once the URL carries the new id: dropping it first would unmount the panel
  // for one render and lose its «saved» message
  useEffect(() => { if (openId) setCreating(false) }, [openId])

  const setF = (patch) => setFilters(f => ({ ...f, ...patch }))
  const apiParams = useMemo(() => {
    const { source, ...rest } = filters
    return Object.fromEntries(Object.entries({ ...rest, source_type: source })
      .map(([k, v]) => [k, Array.isArray(v) ? v.join(',') : v]).filter(([, v]) => v !== ''))
  }, [filters])
  // exceptions always come from a SOFTECH document, so «يدوي» is dropped there
  const excFilters = useMemo(() => ({
    source_type: filters.source.filter(s => s !== 'manual').join(','),
    date_from: filters.date_from, date_to: filters.date_to, branch: filters.branch.join(','),
  }), [filters.source, filters.date_from, filters.date_to, filters.branch])

  const listQ = useInfiniteQuery({
    queryKey: ['gl', 'entries', apiParams],
    queryFn: ({ pageParam }) => (pageParam ? glApi.entriesPage(pageParam) : glApi.entries(apiParams)).then(r => r.data),
    initialPageParam: null,
    getNextPageParam: (last) => (Array.isArray(last) ? undefined : last?.next || undefined),
  })
  const serverRows = useMemo(() => (listQ.data?.pages || []).flatMap(listOf), [listQ.data])
  // every query parameter that changes which entries are listed clears the ticks and the faded rows
  const resetKey = useMemo(() => JSON.stringify(apiParams), [apiParams])
  // an entry we just approved stays listed, faded, with its new number, until the list changes
  const acted = useActedRows({ rows: serverRows, getKey, resetKey })
  const rows = acted.rows
  const { actedOf } = acted
  // own key (same 'gl','exceptions' prefix, so invalidations still reach it) - never the list's key
  const badgeQ = useQuery({
    queryKey: ['gl', 'exceptions', 'counts', 'all'],
    queryFn: () => glApi.exceptionsCounts({}).then(r => r.data),
    refetchInterval: 60000,
  })
  const openExceptions = badgeQ.data?.total ?? 0
  const { sorted, headerProps } = useSortableRows(rows, { getValue, persistKey: 'gl-journal' })

  const setEntryParam = (id) => {
    const p = new URLSearchParams(params)
    if (id) p.set('entry', id); else p.delete('entry')
    setParams(p, { replace: true })
  }
  const open = (id) => { setCreating(false); setEditorKey(String(id)); setEntryParam(id) }
  const startNew = () => { setEditorKey(`new-${Date.now()}`); setCreating(true); setEntryParam(null) }
  const close = useCallback(() => {
    setCreating(false)
    const p = new URLSearchParams(params); p.delete('entry'); setParams(p, { replace: true })
  }, [params, setParams])

  const canApprove = !!perms.approve
  const isSelectable = useCallback(r => canApprove && r.status === 'draft', [canApprove])
  const sel = useRowSelection({ rows: sorted, getKey, isSelectable, resetKey })
  const failures = failedBy.key === resetKey ? failedBy.map : {}
  const co = useColumnOrder('gl.journal', canApprove ? ENTRY_COLUMNS : ENTRY_COLUMNS_NO_SEL)
  const ctx = { sel, labelOf, failures, actedOf }
  const kb = useGridKeyboard({
    rows: sorted, getKey, ...sel.kbProps,
    onConfirm: (r) => open(r.id),
  })

  const bulk = useMutation({
    mutationFn: (ids) => glApi.entriesApprove(ids).then(r => r.data),
    onSuccess: (data, ids) => {
      const res = resultsById(data)
      // an id the server did not answer for is refused, never done
      const done = ids.filter(id => res[String(id)]?.ok)
      const failed = ids.filter(id => !res[String(id)]?.ok)
        .map(id => ({ id, detail: res[String(id)]?.detail || (res[String(id)] ? 'رُفض' : 'لم يصل رد من السيرفر') }))
      setSummary(`اعتُمد ${done.length}${failed.length ? ` · رُفض ${failed.length} (السبب على كل سطر)` : ''}`)
      const map = settleBulk({ done, failed }, {
        selection: sel, acted,
        rowOf: id => ({ ...rows.find(r => r.id === id), status: 'approved', number: res[String(id)].number }),
        doneResult: 'approved',
      })
      setFailedBy({ key: resetKey, map })
      setErr('')
      qc.invalidateQueries({ queryKey: ['gl', 'entries'] })
    },
    onError: (e) => { setErr(errOf(e, 'تعذّر الاعتماد')); setSummary('') },
  })

  const draftNow = useMutation({
    mutationFn: () => glApi.draftRun({ date_from: range.from, date_to: range.to, source_types: [] }).then(r => r.data),
    onSuccess: (d) => { setRunNote(''); setRunId(d.run_id) },
    onError: async (e) => {
      if (e?.response?.status === 409) {
        setRunNote('يعمل بالفعل — هناك ترحيل جارٍ الآن')
        try {
          const r = await glApi.draftRuns({ limit: 3 })
          const run = listOf(r.data).find(x => x.status === 'running')
          if (run) setRunId(run.id)
        } catch { /* the note stays */ }
      } else setRunNote(errOf(e, 'تعذّر بدء الترحيل'))
    },
  })
  const runFinished = useCallback(() => {
    qc.invalidateQueries({ queryKey: ['gl', 'entries'] })
    qc.invalidateQueries({ queryKey: ['gl', 'exceptions'] })
    qc.invalidateQueries({ queryKey: ['data-freshness'] })
  }, [qc])
  const draftNowFn = async () => { await draftNow.mutateAsync().catch(() => {}) }
  const tabBtn = (k) => `px-4 py-1.5 ${tab === k ? 'bg-green-600 text-white' : 'bg-white text-gray-600 hover:bg-gray-50'}`

  return (
    <div className="space-y-3" dir="rtl">
      <div data-tour="finance-gl-journal-freshness">
        <DataFreshnessBar domains={['gl_drafting', 'ap_reconciliation']} canEdit={!!perms.create} onRefresh={draftNowFn} />
        <div className="flex flex-wrap items-center gap-2 text-xs text-gray-500">
          <span>«تحديث الآن» يرحّل مستندات SOFTECH كمسودات من</span>
          <input type="date" className={inputCls} value={range.from} onChange={e => setRange(r => ({ ...r, from: e.target.value }))} />
          <span>إلى</span>
          <input type="date" className={inputCls} value={range.to} onChange={e => setRange(r => ({ ...r, to: e.target.value }))} />
          {runNote && <span className="text-amber-700 font-medium">{runNote}</span>}
        </div>
        <RunProgress runId={runId} onFinished={runFinished} />
      </div>

      <div className="flex rounded-lg border border-gray-300 overflow-hidden text-sm w-fit">
        <button type="button" onClick={() => setTab('entries')} className={tabBtn('entries')}>المسودات والقيود</button>
        <button type="button" onClick={() => setTab('exceptions')} className={tabBtn('exceptions')}>
          الاستثناءات{openExceptions > 0 && <span className="ms-1.5 rounded-full bg-amber-500 text-white text-[11px] px-1.5">{openExceptions}</span>}
        </button>
      </div>

      {/* filters */}
      <div className="flex flex-wrap items-center gap-2" data-tour="finance-gl-journal-filters">
        {tab === 'entries' && (<>
        <MultiSelectFilter className="w-[140px]" showCode={false} allLabel="كل الحالات"
          options={STATUS_OPTIONS} selected={filters.status} onChange={v => setF({ status: v })} />
        <MultiSelectFilter className="w-[140px]" showCode={false} allLabel="كل الدفاتر"
          options={BOOK_OPTIONS} selected={filters.book} onChange={v => setF({ book: v })} />
        </>)}
        <label className="text-xs text-gray-500">من</label>
        <input type="date" className={inputCls} value={filters.date_from} onChange={e => setF({ date_from: e.target.value })} />
        <label className="text-xs text-gray-500">إلى</label>
        <input type="date" className={inputCls} value={filters.date_to} onChange={e => setF({ date_to: e.target.value })} />
        <BranchMultiSelect className="w-48" branches={branches}
                           selected={filters.branch} onChange={v => setF({ branch: v })} />
        <MultiSelectFilter className="w-[170px]" showCode={false} allLabel="كل المصادر" menuClassName="min-w-[220px]"
          options={SOURCE_OPTIONS} selected={filters.source} onChange={v => setF({ source: v })} />
        {tab === 'entries' && (<>
        <input className={`${inputCls} w-28`} placeholder="كود الحساب" value={filters.account}
               onChange={e => setF({ account: e.target.value.trim() })} />
        <input className={`${inputCls} w-56`} placeholder="بحث في البيان / الرقم" value={filters.q}
               onChange={e => setF({ q: e.target.value })} />
        {perms.create && (
          <button type="button" className={`${btnPlain} ms-auto`} onClick={startNew}>+ قيد يدوي</button>
        )}
        </>)}
      </div>

      {tab === 'exceptions' ? (
        <ExceptionsTab filters={excFilters} perms={perms} onRunStarted={(id) => { setRunNote(''); setRunId(id) }}
                       onBusy={() => setRunNote('يعمل بالفعل — هناك ترحيل جارٍ الآن')} />
      ) : (
        <>
      <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
      {summary && <div className="text-sm text-gray-700" data-testid="journal-approve-summary">{summary}</div>}
      <ErrorBox>{err || (listQ.isError ? errOf(listQ.error, 'تعذّر تحميل القيود') : '')}</ErrorBox>

      <div className="bg-white rounded-xl border border-gray-200 overflow-x-auto" {...kb.containerProps}>
        {listQ.isLoading ? <SkeletonTable rows={8} cols={7} /> : listQ.isError ? null : !sorted.length ? (
          <EmptyState title="لا توجد قيود" sub={filters.status.length === 1 && filters.status[0] === 'draft' ? 'لا مسودات تنتظر المراجعة' : 'غيّر عوامل التصفية'} />
        ) : (
          <table className="w-full text-sm">
            <thead className="bg-gray-50 text-gray-600 text-xs">
              <tr>
                {co.ordered.map(c => (
                  <SortTh key={c.key} {...(c.sort ? headerProps(...c.sort) : {})} className={c.th}
                          colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.head ? c.head(ctx) : c.label}</SortTh>
                ))}
              </tr>
            </thead>
            <tbody>
              {sorted.map(r => {
                const kbp = kb.rowProps(r)
                return (
                  <tr key={r.id} {...kbp}
                      className={`border-t border-gray-100 cursor-pointer hover:bg-gray-50 ${actedOf(r.id) ? 'opacity-50' : ''} ${sel.isSelected(r.id) ? 'bg-green-50/60' : ''} ${String(openId) === String(r.id) ? 'bg-blue-50/60' : ''} ${kbp.className}`}
                      onClick={() => open(r.id)}>
                    {co.ordered.map(c => <Fragment key={c.key}>{c.cell(r, ctx)}</Fragment>)}
                  </tr>
                )
              })}
            </tbody>
          </table>
        )}
      </div>
      <SelectionBar selection={sel} testId="journal-bulk-bar">
        <div className="flex items-center gap-3" data-tour="finance-gl-journal-approve">
          <button type="button" className={btnPrimary} disabled={!sel.count || sel.count > MAX_BULK || bulk.isPending}
                  onClick={() => bulk.mutate(approveOrder(rows, sel.selected))}>
            {bulk.isPending ? 'جارٍ الاعتماد…' : `اعتماد المحدد (${sel.count})`}
          </button>
          {sel.count > MAX_BULK && <span className="text-xs text-amber-700">الحد ٥٠٠ في المرة</span>}
        </div>
      </SelectionBar>
      <div className="flex items-center gap-3 text-xs text-gray-400">
        <span>{KEYS_HINT}</span>
        {listQ.hasNextPage && (
          <button type="button" className={`${btnPlain} ms-auto`} disabled={listQ.isFetchingNextPage} onClick={() => listQ.fetchNextPage()}>
            {listQ.isFetchingNextPage ? 'جارٍ التحميل…' : 'تحميل المزيد'}
          </button>
        )}
      </div>

        </>
      )}

      {(openId || creating) && (
        <EntryEditor key={editorKey || openId} entryId={openId} onClose={close}
                     onChanged={(d) => { if (d?.id && creating) setEntryParam(d.id) }} />
      )}
    </div>
  )
}
