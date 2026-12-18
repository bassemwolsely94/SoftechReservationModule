/**
 * InsuranceClaimDetailPage.jsx
 * Claim detail: prescriptions, adjustments, supplements, manual Rx, payments, deductions.
 *
 * Tabs:
 *   - الروشتات    : Prescription list with adjust/exclude actions
 *   - الملاحق     : Supplements (before/within/after)
 *   - إضافة يدوية : Manually add external prescriptions
 *   - التحصيل     : Payments & deductions
 *   - المراجعة    : Audit — drill into items per prescription
 */
import { Fragment, useState, useEffect, useCallback, useRef, useMemo } from 'react'
import { createPortal } from 'react-dom'
import { useParams, useNavigate, useSearchParams } from 'react-router-dom'
import { insuranceApi } from '../api/client'
import DataTable from '../components/DataTable'
import ClaimFiscalStatus from '../components/ClaimFiscalStatus'
import { wildcardMatch } from '../utils/wildcard'
import { filterClaimItems } from '../utils/claimItemsSearch'
import useGridKeyboard from '../hooks/useGridKeyboard'
import useHelpTab from '../help/useHelpTab'
import { fa } from '../utils/flowArrow'
import useSortableRows from '../hooks/useSortableRows'
import { nextSort, sortRows, ariaSortOf } from '../hooks/sortCompare'
import SortTh from '../components/SortTh'
import useColumnOrder from '../hooks/useColumnOrder'
import ColumnOrderReset from '../components/ColumnOrderReset'
import ItemSearchWidget from '../components/ItemSearchWidget'
import { useToast } from '../components/ui'
import { useConfirm } from '../components/InlineConfirm'
import useRowSelection from '../hooks/useRowSelection'
import SelectionBar from '../components/SelectionBar'
import SelectAllBox from '../components/SelectAllBox'
import useActedRows from '../hooks/useActedRows'
import { settleBulk } from '../utils/bulkSettle'

const DANGER_DELETE = { tone: 'danger', confirmLabel: 'حذف نهائياً' }

const fmt = (n) => Number(n || 0).toLocaleString('en-US', { minimumFractionDigits: 2 })
const toLatinDigits = (s) => s ? String(s).replace(/[٠-٩]/g, d => String.fromCharCode(d.charCodeAt(0) - 0x660)) : s

// ── Row selection helpers (table UX wave 2b) — the six tick lists below ──
// Display only: the server decides what happened; these read its answers back onto the ticked rows.
const _ALWAYS = () => true
const _NOT_EXCLUDED = (r) => !r.is_excluded
const _rxKey = (r) => r.id
const _READ_FAILED = 'تعذر قراءة الحالة بعد الإرسال — حدّث الصفحة'
const _NOT_EXCLUDED_WHY = 'لم يُستبعد'
// done rows stay in place (faded, with a chip) after the re-read drops them: useActedRows on B, C, E and I
const _ACTED_LABEL = { assigned: 'خُصّصت', unassigned: 'أُلغي تخصيصها', excluded: 'استُبعدت', follows: 'يتبع الجهة',
  not_follows: 'لا يتبع الجهة', applied: 'طُبِّق' }
const _chip = (acted) => (acted ? <span className="block text-[10px] text-green-700">✓ {_ACTED_LABEL[acted.result] || acted.result}</span> : null)
const _FADE = (acted) => (acted ? 'opacity-50' : '')
// the rows of a DataTable in the order shown (it reports it through onSorted), so Shift ranges follow the screen.
// Same as taxinvoicing/ui.jsx useDisplayedRows: undefined until reported or if the row set changed meanwhile.
function useDisplayedRowsLocal(rows) {
  const [shown, setShown] = useState(null)
  const visible = useMemo(() => {
    if (!shown || shown.length !== rows.length) return undefined
    const set = new Set(rows)
    return shown.every(r => set.has(r)) ? shown : undefined
  }, [shown, rows])
  // DataTable re-sorts on every render (its columns are rebuilt): keep the same array while the order is unchanged
  const onSorted = useCallback(next => setShown(prev => (prev && prev.length === next.length && prev.every((r, i) => r === next[i]) ? prev : next)), [])
  return [visible, onSorted]
}
const _failNote = (text) => (text ? <span className="block text-[10px] text-amber-700">{text}</span> : null)
// the reasons of the run that just ended, shown under a row only while that row is still ticked
const _failOf = (failedBy, key, ticked) => (ticked ? failedBy[key] : undefined)
// A / E / F bulk-exclude answers with counts only, so read the claim again: a prescription / manual receipt is done
// only if the fresh claim lists it as excluded. A failed read means nothing can be said: the caller fails every row.
const _excludedIn = (claim) => ({
  rx: new Set((claim?.prescriptions || []).filter(p => p.is_excluded).map(p => p.id)),
  manual: new Set((claim?.manual_rx || []).filter(m => m.is_excluded).map(m => m.id)),
})
const _readExcluded = async (claimId) => _excludedIn((await insuranceApi.claimDetail(claimId)).data)

// ── Movable columns (grid wave 3) — one header / cell renderer for every grid on this page ──
// column: { key, label, cell: (row, …) => <td>, th?: header class, title?, type?: sort type,
//           sort?: sort field (default key; false = unsortable), pinned?: true (checkbox / actions) }
// Only the column ORDER moves; every cell, number format and total is rendered exactly as before.
function colHeads(co, hp) {
  return co.ordered.map(c => (
    <SortTh key={c.key} {...(hp && c.sort !== false && !c.pinned ? hp(c.sort || c.key, c.type || 'text') : {})}
      className={c.th} title={c.title} colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
  ))
}
const colCells = (co, row, ...extra) => co.ordered.map(c => <Fragment key={c.key}>{c.cell(row, ...extra)}</Fragment>)

const STATUS_LABELS = {
  draft: 'مسودة', ready: 'جاهزة للطباعة', submitted: 'مُقدَّمة',
  under_review: 'قيد المراجعة', partially_paid: 'مدفوعة جزئياً',
  paid: 'مدفوعة', rejected: 'مرفوضة', cancelled: 'ملغاة',
}

function Btn({ children, onClick, variant = 'primary', size = 'sm', className = '', disabled, 'data-tour': dataTour }) {
  const v = {
    primary: 'bg-blue-600 text-white hover:bg-blue-700',
    secondary: 'bg-white border border-gray-300 text-gray-700 hover:bg-gray-50',
    success: 'bg-green-600 text-white hover:bg-green-700',
    danger: 'bg-red-50 border border-red-200 text-red-600 hover:bg-red-100',
    warning: 'bg-amber-50 border border-amber-200 text-amber-700 hover:bg-amber-100',
  }
  const s = { sm: 'px-2.5 py-1 text-xs', md: 'px-4 py-2 text-sm' }
  return (
    <button onClick={onClick} disabled={disabled} data-tour={dataTour}
      className={`inline-flex items-center gap-1 rounded font-medium transition-colors disabled:opacity-50 ${s[size]} ${v[variant]} ${className}`}>
      {children}
    </button>
  )
}

// ── Prescription Row ───────────────────────────────────────────────────────────
/**
 * PatientNameAutocomplete — suggests full patient names from the same insurer's
 * history (exact ID-card spelling preserved).  Debounced; keyboard-navigable.
 * Picking a suggestion fills the EXACT stored spelling. onCommit fires on Enter/pick.
 */
const _sugCache = new Map()   // module-level tiny cache: `${claimId}|${q}` → results

function PatientNameAutocomplete({ claimId, value, onChange, onCommit, className, autoFocus }) {
  const [sugs, setSugs]   = useState([])
  const [open, setOpen]   = useState(false)
  const [hi, setHi]       = useState(-1)
  const [loading, setLoading] = useState(false)
  const [rect, setRect]   = useState(null)
  const inputRef = useRef(null)
  const reqId    = useRef(0)

  const measure = () => {
    const el = inputRef.current
    if (el) setRect(el.getBoundingClientRect())
  }

  useEffect(() => {
    const q = (value ?? '').trim()
    if (q.length < 2) { setSugs([]); setOpen(false); return }
    const key = `${claimId}|${q}`
    if (_sugCache.has(key)) {
      const filtered = _sugCache.get(key).filter(s => s.name !== q)
      setSugs(filtered); setHi(-1); if (filtered.length) { measure(); setOpen(true) } else setOpen(false)
      return
    }
    const my = ++reqId.current
    setLoading(true)
    const t = setTimeout(async () => {
      try {
        const { data } = await insuranceApi.patientNameSuggest(claimId, q)
        _sugCache.set(key, data || [])
        if (my !== reqId.current) return           // a newer keystroke superseded this
        const filtered = (data || []).filter(s => s.name !== q)
        setSugs(filtered); setHi(-1)
        if (filtered.length) { measure(); setOpen(true) } else setOpen(false)
      } catch { if (my === reqId.current) { setSugs([]); setOpen(false) } }
      finally { if (my === reqId.current) setLoading(false) }
    }, 140)
    return () => clearTimeout(t)
  }, [value, claimId])

  // keep the portal glued to the input while open
  useEffect(() => {
    if (!open) return
    const onScroll = () => measure()
    window.addEventListener('scroll', onScroll, true)
    window.addEventListener('resize', onScroll)
    return () => { window.removeEventListener('scroll', onScroll, true); window.removeEventListener('resize', onScroll) }
  }, [open])

  const pick = (s) => { onChange(s.name); setOpen(false); setSugs([]); onCommit && onCommit(s.name) }

  return (
    <span className="relative inline-block">
      <input
        ref={inputRef}
        value={value ?? ''}
        autoFocus={autoFocus}
        onChange={e => onChange(e.target.value)}
        onKeyDown={e => {
          if (open && sugs.length) {
            if (e.key === 'ArrowDown') { e.preventDefault(); setHi(h => Math.min(h + 1, sugs.length - 1)); return }
            if (e.key === 'ArrowUp')   { e.preventDefault(); setHi(h => Math.max(h - 1, -1)); return }
            if (e.key === 'Enter' && hi >= 0) { e.preventDefault(); pick(sugs[hi]); return }
            if (e.key === 'Escape')    { setOpen(false); return }
          }
          if (e.key === 'Enter') onCommit && onCommit(value)
        }}
        onBlur={() => setTimeout(() => setOpen(false), 150)}
        onFocus={() => { if (sugs.length) { measure(); setOpen(true) } }}
        className={className} />
      {open && rect && createPortal(
        <div
          style={{ position: 'fixed', top: rect.bottom + 2, right: window.innerWidth - rect.right, width: Math.max(rect.width, 240), zIndex: 9999 }}
          className="max-h-64 overflow-auto bg-white border border-gray-200 rounded-lg shadow-xl text-right">
          {sugs.map((s, i) => (
            <button key={s.name + i} type="button"
              onMouseDown={e => { e.preventDefault(); pick(s) }}
              className={`w-full text-right px-3 py-1.5 text-sm flex items-center justify-between gap-2 ${i === hi ? 'bg-blue-50' : 'hover:bg-gray-50'}`}>
              <span className="flex items-center gap-1.5 min-w-0">
                <span className="font-medium text-gray-800 truncate">{s.name}</span>
                {s.kind === 'complete' && <span className="text-[9px] bg-emerald-100 text-emerald-700 rounded px-1 py-0.5 shrink-0">إكمال</span>}
                {s.kind === 'spelling' && <span className="text-[9px] bg-sky-100 text-sky-700 rounded px-1 py-0.5 shrink-0">تصحيح إملائي</span>}
              </span>
              <span className="text-[10px] text-gray-400 shrink-0" dir="ltr">
                {s.count}× {s.last ? '· ' + s.last : ''}
              </span>
            </button>
          ))}
          {loading && <div className="px-3 py-1 text-[11px] text-gray-400">…</div>}
        </div>,
        document.body)}
    </span>
  )
}

// الروشتات grid columns (InsuranceClaimDetailPage). RxRow / ManualRxRow render their cells in `order`
// (the user's saved column order); the checkbox and the two action columns stay pinned.
const RX_COLS = [
  { key: 'sel', pinned: true },
  { key: 'sequence', label: 'م', type: 'number', align: 'center' },
  { key: 'softech_docdate', label: 'التاريخ', type: 'date' },
  { key: 'softech_docnumber', label: 'رقم الفاتورة', type: 'text' },
  { key: 'softech_branchcode', label: 'الفرع', type: 'text', align: 'center' },
  { key: 'patient_name', label: 'اسم المريض', type: 'text' },
  { key: 'local_before', label: 'محلى', type: 'number', align: 'left' },
  { key: 'imported_before', label: 'مستورد', type: 'number', align: 'left' },
  { key: 'tarsia_before', label: 'ترسية', type: 'number', align: 'left' },
  { key: 'gross_before', label: 'الإجمالى', type: 'number', align: 'left' },
  { key: 'net_after', label: 'الصافى', type: 'number', align: 'left' },
  { key: 'flags', pinned: true },
  { key: 'actions', pinned: true },
]
const RX_COL_KEYS = RX_COLS.map(c => c.key)
const RX_DEFAULT_SORT = { key: 'sequence', dir: 'asc', type: 'number' }
const rxSortVal = (r, key) => (key === 'net_after' ? (r.effective_net_after ?? r.net_after) : r[key])

export function RxRow({ rx, claimId, discPcts, onRefresh, sug, selected, onToggleSelect, boxProps, failNote, overlayDate, order }) {
  const toast = useToast()
  const { confirm: confirmInline, ask, ui: confirmUi } = useConfirm()
  const [showAdjust, setShowAdjust] = useState(false)
  const [showLines, setShowLines]   = useState(false)
  const [lines, setLines]           = useState(rx.lines || null)
  const [linesLoading, setLinesLoading] = useState(false)
  const [editLines, setEditLines]   = useState(false)   // unlock line editing (also unlocks the patient name)
  const [lineEdits, setLineEdits]   = useState({})      // lineId → {item_code, quantity, unit_price, lookup}
  const [savingLine, setSavingLine] = useState(null)
  const [nameSearchFor, setNameSearchFor] = useState(null)   // the ONE line whose name box is open
  const [nameDraft, setNameDraft]   = useState(null)    // patient-name edit buffer (null = not touched)
  const [savingName, setSavingName] = useState(false)
  const [editingName, setEditingName] = useState(false) // name-only edit, INDEPENDENT of the line lock

  const saveName = async (override) => {
    // `override` (from a picked suggestion) beats the async-stale nameDraft.
    // Guard: ignore a non-string arg (e.g. a click event) so it can't crash.
    const src = (typeof override === 'string') ? override : nameDraft
    const v = (src ?? '').trim()
    if (v === '' || v === (rx.patient_name || '')) { setNameDraft(null); setEditingName(false); return }
    setSavingName(true)
    try {
      await insuranceApi.updatePatientName(claimId, rx.id, v)
      setNameDraft(null); setEditingName(false); onRefresh()
    } finally { setSavingName(false) }
  }

  const revertName = async () => {
    setSavingName(true)
    try {
      await insuranceApi.revertPatientName(claimId, rx.id)
      setNameDraft(null); setEditingName(false); onRefresh()
    } finally { setSavingName(false) }
  }

  const reloadLines = async () => {
    const { data } = await insuranceApi.prescriptionLines(claimId, rx.id)
    setLines(data)
  }
  const lookupNewItem = async (lineId, code) => {
    if (!code) return
    try {
      const { data } = await insuranceApi.itemOverrideLookup(code)
      // the price follows the looked-up item (a different pick brings its own price) UNLESS the
      // user typed one by hand (price_typed, cleared when the line editor resets after a save)
      setLineEdits(s => {
        const cur = s[lineId] || {}
        const price = cur.price_typed
          ? cur.unit_price
          : (data.found ? data.pack_price : (cur.unit_price ?? ''))
        return { ...s, [lineId]: { ...cur, lookup: data, unit_price: price } }
      })
    } catch { setLineEdits(s => ({ ...s, [lineId]: { ...s[lineId], lookup: { found: false } } })) }
  }
  const saveLine = async (lineId) => {
    const e = lineEdits[lineId] || {}
    const payload = {}
    if (e.item_code && e.item_code.trim()) payload.item_code = e.item_code.trim()
    if (e.quantity !== undefined && e.quantity !== '') payload.quantity = e.quantity
    if (e.unit_price !== undefined && e.unit_price !== '') payload.unit_price = e.unit_price
    if (Object.keys(payload).length === 0) return
    if (!await confirmInline('⚠️ تعديل بند مصروف يدوياً (تغيير الصنف/الكمية/السعر) سيغيّر إجمالى المطالبة. متابعة؟')) return
    setSavingLine(lineId)
    try {
      await insuranceApi.editLine(claimId, rx.id, lineId, payload)
      setLineEdits(s => { const n = { ...s }; delete n[lineId]; return n })
      await reloadLines(); onRefresh()
    } finally { setSavingLine(null) }
  }
  const resetLine = async (lineId) => {
    if (!await confirmInline('استرجاع البند إلى قيمه الأصلية؟')) return
    setSavingLine(lineId)
    try {
      await insuranceApi.resetLine(claimId, rx.id, lineId)
      await reloadLines(); onRefresh()
    } finally { setSavingLine(null) }
  }
  const [adjForm, setAdjForm]       = useState({
    local_before: '', imported_before: '', tarsia_before: '', net_override: '', reason: '',
  })
  const [saving, setSaving] = useState(false)

  const isExcluded = rx.is_excluded
  const isAdjusted = rx.is_adjusted

  const net  = rx.effective_net_after ?? rx.net_after
  const local = rx.effective_local_before ?? rx.local_before
  const imported = rx.effective_imported_before ?? rx.imported_before

  async function saveAdjust() {
    setSaving(true)
    try {
      const payload = { reason: adjForm.reason }
      if (adjForm.local_before !== '')    payload.local_before    = adjForm.local_before
      if (adjForm.imported_before !== '') payload.imported_before = adjForm.imported_before
      if (adjForm.tarsia_before !== '')   payload.tarsia_before   = adjForm.tarsia_before
      if (adjForm.net_override !== '')    payload.net_override    = adjForm.net_override
      await insuranceApi.adjustRx(claimId, rx.id, payload)
      setShowAdjust(false)
      onRefresh()
    } finally { setSaving(false) }
  }

  async function removeAdjust() {
    await insuranceApi.removeAdjustment(claimId, rx.id)
    onRefresh()
  }

  async function toggleExclude() {
    try {
      if (isExcluded) {
        await insuranceApi.includeRx(claimId, rx.id)
      } else {
        const reason = await ask('سبب الاستثناء (اختياري):', { confirmLabel: 'استثناء' })
        if (reason === null) return  // user cancelled
        await insuranceApi.excludeRx(claimId, rx.id, { reason })
      }
      await onRefresh()
    } catch (e) {
      toast.error('حدث خطأ: ' + (e?.response?.data?.error || e?.message || 'خطأ غير متوقع'))
    }
  }

  const mismatch = rx.softech_mismatch && !isExcluded
  const tds = {
    sel: (
          <td key="sel" className="px-2 py-2 text-center">
            {boxProps ? <input type="checkbox" {...boxProps} aria-label={`تحديد ${rx.patient_name || ''}`} />
              : onToggleSelect && <input type="checkbox" checked={!!selected} onChange={onToggleSelect} />}
          </td>
    ),
    sequence: (
          <td key="sequence" className="px-3 py-2 text-gray-400 text-xs">{rx.sequence}</td>
    ),
    softech_docdate: (
          <td key="softech_docdate" className="px-3 py-2 text-xs text-gray-500">
            {overlayDate && overlayDate !== rx.softech_docdate ? (
              <span title={`تاريخ مؤقت (تعديل تاريخ نشط) — التاريخ المخزَّن ${rx.softech_docdate}`}>
                <span className="text-amber-700 font-medium">{overlayDate}</span>
                <span className="mr-1 px-1 rounded bg-amber-100 text-amber-800 text-[10px]">معدّل</span>
              </span>
            ) : rx.softech_docdate}
          </td>
    ),
    softech_docnumber: (
          <td key="softech_docnumber" className="px-3 py-2 text-xs font-mono text-gray-500">{rx.softech_docnumber || '—'}</td>
    ),
    softech_branchcode: (
          <td key="softech_branchcode" className="px-3 py-2 text-xs text-center text-gray-500">{rx.softech_branchcode || '—'}</td>
    ),
    patient_name: (
          <td key="patient_name" className="px-3 py-2 font-medium text-gray-800">
            {mismatch && (
              <span title={`صافينا ${fmt(net)} مقابل سوفتك ${fmt(rx.softech_net)} (فرق ${rx.softech_net_diff > 0 ? '+' : ''}${fmt(rx.softech_net_diff)})`}
                className="text-amber-500 ml-1">⚑</span>
            )}
            {rx.is_manual && (
              <span title="روشتة مضافة يدوياً (تفصيلية)"
                className="text-[10px] bg-indigo-100 text-indigo-700 px-1.5 py-0.5 rounded ml-1">يدوي</span>
            )}
            {(editLines || editingName) ? (
              <span className="inline-flex items-center gap-1">
                <PatientNameAutocomplete
                  claimId={claimId}
                  value={nameDraft ?? rx.patient_name ?? ''}
                  onChange={setNameDraft}
                  onCommit={(v) => saveName(v)}
                  autoFocus={editingName}
                  className="border border-blue-300 rounded px-2 py-0.5 text-sm w-52" />
                <button data-tour="insurance-claim-rx-name-save" onClick={() => saveName()} disabled={savingName}
                  className="text-[11px] bg-blue-600 text-white rounded px-1.5 py-0.5 disabled:opacity-50">
                  {savingName ? '…' : 'حفظ الاسم'}
                </button>
                {editingName && !editLines && (
                  <button onClick={() => { setNameDraft(null); setEditingName(false) }} disabled={savingName}
                    className="text-[11px] text-gray-400 hover:text-gray-600">إلغاء</button>
                )}
                {rx.softech_patient_name && rx.patient_name !== rx.softech_patient_name && (
                  <button data-tour="insurance-claim-rx-name-revert" onClick={revertName} disabled={savingName}
                    title={`استرجاع اسم سوفتك الأصلي: ${rx.softech_patient_name}`}
                    className="text-[11px] bg-amber-50 border border-amber-200 text-amber-700 rounded px-1.5 py-0.5 disabled:opacity-50">
                    ↩ اسم سوفتك
                  </button>
                )}
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 group flex-wrap">
                <span>{rx.patient_name || '—'}</span>
                <button data-tour="insurance-claim-rx-name-edit" onClick={() => { setNameDraft(rx.patient_name || ''); setEditingName(true) }}
                  title="تعديل الاسم (بدون فتح قفل البنود)"
                  className="text-[11px] text-gray-300 hover:text-blue-600">✎</button>
                {sug && sug.type === 'complete' && (
                  <button data-tour="insurance-claim-rx-name-complete" onClick={() => saveName(sug.suggestion)} disabled={savingName}
                    title={`إكمال الاسم رباعياً من السجل — اضغط للتطبيق (قابل للتراجع):\n${sug.suggestion}`}
                    className="text-[10px] bg-emerald-50 border border-emerald-200 text-emerald-700 rounded px-1.5 py-0.5 hover:bg-emerald-100 disabled:opacity-50">
                    ⇢ إكمال: {sug.suggestion}
                  </button>
                )}
                {sug && sug.type === 'spelling' && (
                  <button data-tour="insurance-claim-rx-name-spelling" onClick={() => saveName(sug.suggestion)} disabled={savingName}
                    title={`تصحيح إملائى مقترح — اضغط للتطبيق (قابل للتراجع):\n${sug.suggestion}`}
                    className="text-[10px] bg-sky-50 border border-sky-200 text-sky-700 rounded px-1.5 py-0.5 hover:bg-sky-100 disabled:opacity-50">
                    ✎ {sug.suggestion}
                  </button>
                )}
                {rx.softech_patient_name && rx.patient_name !== rx.softech_patient_name && (
                  <button onClick={revertName} disabled={savingName}
                    title={`استرجاع اسم سوفتك الأصلي: ${rx.softech_patient_name}`}
                    className="text-[10px] bg-amber-50 border border-amber-200 text-amber-700 rounded px-1 py-0.5 disabled:opacity-50">
                    ↩
                  </button>
                )}
              </span>
            )}
            {_failNote(failNote)}
          </td>
    ),
    local_before: (
          <td key="local_before" className="px-3 py-2 text-left font-mono text-gray-600">{fmt(local)}</td>
    ),
    imported_before: (
          <td key="imported_before" className="px-3 py-2 text-left font-mono text-gray-600">{fmt(imported)}</td>
    ),
    tarsia_before: (
          <td key="tarsia_before" className="px-3 py-2 text-left font-mono text-gray-600">{fmt(rx.effective_tarsia_before ?? rx.tarsia_before)}</td>
    ),
    gross_before: (
          <td key="gross_before" className="px-3 py-2 text-left font-mono">{fmt(rx.gross_before)}</td>
    ),
    net_after: (
          <td key="net_after" className="px-3 py-2 text-left font-mono font-semibold text-gray-900">
            {fmt(net)}
            {mismatch && (
              <span className="block text-[10px] font-normal text-amber-600">
                سوفتك {fmt(rx.softech_net)}
              </span>
            )}
          </td>
    ),
    flags: (
          <td key="flags" className="px-3 py-2">
            {isAdjusted && <span className="text-xs bg-amber-100 text-amber-700 px-1.5 rounded">معدَّل</span>}
          </td>
    ),
    actions: (
          <td key="actions" className="px-3 py-2">
            <div className="flex gap-1">
              <Btn onClick={async () => {
                if (!showLines && !lines) {
                  setLinesLoading(true)
                  try {
                    const { data } = await insuranceApi.prescriptionLines(claimId, rx.id)
                    setLines(data)
                  } finally { setLinesLoading(false) }
                }
                setShowLines(s => !s)
              }} variant="secondary" data-tour="insurance-claim-rx-lines">
                {linesLoading ? '...' : showLines ? '▲' : '▼'} بنود
              </Btn>
              <Btn onClick={() => {
                setAdjForm({
                  local_before:    Number(local).toFixed(2),
                  imported_before: Number(imported).toFixed(2),
                  tarsia_before:   Number(rx.effective_tarsia_before ?? rx.tarsia_before).toFixed(2),
                  net_override:    '',
                  reason: '',
                })
                setShowAdjust(true)
              }} variant="warning" data-tour="insurance-claim-rx-adjust">تعديل</Btn>
              {isAdjusted && <Btn data-tour="insurance-claim-rx-remove-adjust" onClick={removeAdjust} variant="secondary">× إزالة التعديل</Btn>}
              <Btn onClick={toggleExclude} variant={isExcluded ? 'secondary' : 'danger'} data-tour="insurance-claim-rx-exclude">
                {isExcluded ? 'إعادة إدراج' : 'استثناء'}
              </Btn>
              {rx.is_manual && (
                <Btn data-tour="insurance-claim-rx-delete-manual" variant="danger" onClick={async () => {
                  if (!await confirmInline('حذف هذه الروشتة المضافة يدوياً نهائياً؟', DANGER_DELETE)) return
                  await insuranceApi.deleteManualPrescription(claimId, rx.id)
                  onRefresh()
                }}>حذف يدوي</Btn>
              )}
            </div>
          </td>
    ),
  }
  return (
    <>
      {confirmUi}
      <tr className={`border-b border-gray-100 text-sm ${isExcluded ? 'opacity-40 line-through' : ''} ${mismatch ? 'bg-amber-50' : ''} ${selected ? 'bg-blue-50/60' : ''}`}>
        {(order || RX_COL_KEYS).map(k => tds[k])}
      </tr>

      {/* Item lines drill-down */}
      {showLines && lines && (
        <tr>
          <td colSpan={12} className="bg-gray-50 px-6 py-3">
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs text-gray-500">
                بنود الروشتة ({lines.length})
                {lines.filter(l => l.variance?.has_variance).length > 0 && (
                  <span className="text-amber-600 mr-2" title="أصناف بها فرق عن الكتالوج الحالى — عرض فقط، لا يظهر فى المستندات المصدَّرة">
                    · ⚠️ {lines.filter(l => l.variance?.has_variance).length} صنف يختلف عن الكتالوج
                  </span>
                )}
                {lines.filter(l => l.variance?.softech_class_mismatch).length > 0 && (
                  <span className="text-orange-600 mr-2" title="أصناف تصنيفنا لها يختلف عن تصنيف سوفتك الخام">
                    · ⚑ {lines.filter(l => l.variance?.softech_class_mismatch).length} صنف تصنيفه يخالف سوفتك
                  </span>
                )}
                {lines.filter(l => l.variance?.value_discrepancy).length > 0 && (
                  <span className="text-rose-600 mr-2" title="أصناف إجمالى قيمتها محسوب من كمية مُقرَّبة (٣ خانات) وقد يختلف عن سوفتك — راجعها">
                    · 💰 {lines.filter(l => l.variance?.value_discrepancy).length} صنف قيمته قد تخالف سوفتك
                  </span>
                )}
              </span>
              <button onClick={() => setEditLines(v => !v)} data-tour="insurance-claim-rx-unlock-lines"
                className={`text-xs rounded px-2 py-1 border ${editLines
                  ? 'bg-red-50 text-red-700 border-red-200'
                  : 'bg-white text-gray-600 border-gray-300 hover:bg-gray-50'}`}>
                {editLines ? '🔒 قفل التعديل' : '🔓 تفعيل تعديل البنود'}
              </button>
            </div>
            {mismatch && (
              <div className="mb-2 rounded border border-amber-200 bg-amber-50 px-3 py-2 text-[11px] text-amber-800 leading-relaxed">
                ⚑ صافى هذه الروشتة يختلف عن سوفتك بمقدار{' '}
                <b className="font-mono">{rx.softech_net_diff > 0 ? '+' : ''}{fmt(rx.softech_net_diff)}</b>{' '}
                (صافينا {fmt(net)} مقابل سوفتك {fmt(rx.softech_net)}).
                {lines.some(l => l.variance?.discount_discrepancy)
                  ? ' السبب أصناف بعينها 💸 طبّق سوفتك عليها خصماً يخالف نسبة الفئة الموحّدة — راجع البنود المعلَّمة أدناه. عرض فقط — لا يؤثر على التصدير.'
                  : lines.some(l => l.variance?.softech_class_mismatch)
                  ? ' الأصناف المعلَّمة ⚑ تصنيفها لدينا يخالف سوفتك — راجعها.'
                  : lines.some(l => l.variance?.softech_line_net != null)
                  ? ' لا يوجد بند مفرد يفسّر الفرق (فروق تقريب متراكمة). عرض فقط — لا يؤثر على التصدير.'
                  : ' الفرق ناتج عن خصم سوفتك على مستوى الصنف — شغّل «تحديث صافى سوفتك للبنود» لتحديد الصنف المسبّب بدقة.'}
              </div>
            )}
            <table className="w-full text-xs">
              <thead>
                <tr className="text-gray-500 border-b">
                  <th className="text-right pb-1">الكود</th>
                  <th className="text-right pb-1">الصنف</th>
                  <th className="text-right pb-1">التصنيف</th>
                  <th className="text-left pb-1">الكمية</th>
                  {editLines && <th className="text-left pb-1">السعر</th>}
                  <th className="text-left pb-1">الإجمالى</th>
                  <th className="text-left pb-1">الخصم</th>
                  <th className="text-left pb-1">الصافى</th>
                  {editLines && <th className="text-left pb-1"></th>}
                </tr>
              </thead>
              <tbody>
                {lines.map(l => {
                  const e = lineEdits[l.id] || {}
                  const catBadge = (cat) => (
                    <span className={`px-1.5 rounded text-xs ${
                      cat === 'local' ? 'bg-blue-50 text-blue-700' :
                      cat === 'imported' ? 'bg-purple-50 text-purple-700' : 'bg-teal-50 text-teal-700'}`}>
                      {cat === 'local' ? 'محلى' : cat === 'imported' ? 'مستورد' : 'ترسية'}
                    </span>
                  )
                  const setE = (patch) => setLineEdits(s => ({ ...s, [l.id]: { ...s[l.id], ...patch } }))
                  const v = l.variance
                  const hasDrift = v && v.has_variance                 // frozen vs current catalog
                  const hasSoftClass = v && v.softech_class_mismatch   // our class ≠ SOFTECH raw
                  const flagged = hasDrift || hasSoftClass
                  const driftTip = hasDrift ? [
                    v.cat_changed && `التصنيف: ${l.item_category_display || l.item_category} ← ${v.current_category_label}`,
                    v.price_changed && `السعر الحالى: ${fmt(v.current_unit_price)}`,
                    `فرق الصافى: ${v.net_delta > 0 ? '+' : ''}${fmt(v.net_delta)}`,
                  ].filter(Boolean).join(' · ') : ''
                  const hasValueDisc = v && v.value_discrepancy       // gross computed from rounded qty
                  const hasDiscDisc = v && v.discount_discrepancy    // our net ≠ SOFTECH's own line net
                  if (!editLines) {
                    return (
                      <tr key={l.id} className={`border-b border-gray-100 ${flagged || hasValueDisc || hasDiscDisc ? 'bg-amber-50' : ''}`}>
                        <td className="py-1 font-mono text-gray-500 text-[11px]">{l.softech_itemcode}</td>
                        <td className="py-1 text-gray-700">
                          {hasDrift && (
                            <span title={`صنف به فرق عن الكتالوج الحالى (عرض فقط — لا يؤثر على التصدير) — ${driftTip}`}
                              className="text-amber-500 ml-1">⚠️</span>
                          )}
                          {hasSoftClass && (
                            <span title={`تصنيفنا (${l.item_category_display || l.item_category}) يختلف عن تصنيف سوفتك الخام (${v.softech_raw_category_label}) — سبب محتمل لاختلاف الصافى عن سوفتك`}
                              className="text-orange-600 ml-1">⚑</span>
                          )}
                          {hasValueDisc && (
                            <span title="إجمالى هذا البند محسوب من كمية مُقرَّبة (٣ خانات) وقد يختلف عن قيمة سوفتك الحقيقية — راجعه واعتمده من تبويب مراجعة الفروق"
                              className="text-rose-600 ml-1">💰</span>
                          )}
                          {hasDiscDisc && (
                            <span title={`خصم سوفتك لهذا الصنف يختلف عن نسبة الفئة — صافينا ${fmt(l.net_amount)} مقابل سوفتك ${fmt(v.softech_line_net)} (فرق ${v.softech_net_diff > 0 ? '+' : ''}${fmt(v.softech_net_diff)}). هذا البند هو سبب اختلاف صافى الروشتة عن سوفتك.`}
                              className="text-rose-700 ml-1 font-bold">💸</span>
                          )}
                          {l.item_name}
                          {l.is_manually_edited && <span className="text-[10px] bg-purple-100 text-purple-700 px-1 rounded mr-1">مُعدَّل</span>}
                        </td>
                        <td className="py-1">
                          {catBadge(l.item_category)}
                          {hasDrift && v.cat_changed && (
                            <span className="text-[10px] text-amber-600 mr-1" title={`التصنيف الحالى فى الكتالوج: ${v.current_category_label}`}>
                              {fa()} {v.current_category_label}
                            </span>
                          )}
                          {hasSoftClass && (
                            <span className="text-[10px] text-orange-600 mr-1" title="تصنيف سوفتك الخام">
                              (سوفتك: {v.softech_raw_category_label})
                            </span>
                          )}
                        </td>
                        <td className="py-1 text-left">{l.quantity}</td>
                        <td className="py-1 text-left font-mono">{fmt(l.line_total)}</td>
                        <td className="py-1 text-left font-mono text-red-600">{fmt(l.discount_amt)} ({l.discount_pct}%)</td>
                        <td className="py-1 text-left font-mono font-semibold">{fmt(l.net_amount)}</td>
                      </tr>
                    )
                  }
                  return (
                    <tr key={l.id} className="border-b border-gray-100">
                      <td className="py-1">
                        <div className="flex gap-1 items-center">
                          <input value={e.item_code ?? l.softech_itemcode} placeholder="كود جديد"
                            onChange={ev => setE({ item_code: ev.target.value })}
                            className="w-20 border border-gray-300 rounded px-1 py-0.5 font-mono" />
                          <button data-tour="insurance-claim-line-lookup" onClick={() => lookupNewItem(l.id, (e.item_code ?? l.softech_itemcode).trim())}
                            className="text-blue-600 hover:underline">بحث</button>
                          <button type="button" data-tour="insurance-claim-line-by-name"
                            onClick={() => setNameSearchFor(f => (f === l.id ? null : l.id))}
                            className="text-blue-600 hover:underline">بالاسم</button>
                        </div>
                        {/* or find it by name (this line only): a pick fills the code and runs the same
                            lookup as «بحث»; the save stays «حفظ» below */}
                        {nameSearchFor === l.id && (
                          <div className="mt-1 min-w-[16rem]">
                            <ItemSearchWidget mode="single" autoFocus placeholder="ابحث بالاسم…"
                              onSelect={(it) => { if (!it?.softech_id) return
                                setE({ item_code: it.softech_id }); lookupNewItem(l.id, it.softech_id)
                                setNameSearchFor(null) }} />
                          </div>
                        )}
                        {e.lookup && (e.lookup.found
                          ? <div className="text-[10px] text-gray-500">{e.lookup.item_name} · {fmt(e.lookup.pack_price)}</div>
                          : <div className="text-[10px] text-amber-600">غير موجود</div>)}
                      </td>
                      <td className="py-1 text-gray-700">{e.lookup?.found ? e.lookup.item_name : l.item_name}</td>
                      <td className="py-1">{catBadge(e.lookup?.found ? e.lookup.current_category : l.item_category)}</td>
                      <td className="py-1 text-left">
                        <input type="number" step="0.001" value={e.quantity ?? l.quantity}
                          onChange={ev => setE({ quantity: ev.target.value })}
                          className="w-16 border border-gray-300 rounded px-1 py-0.5 text-left" />
                      </td>
                      <td className="py-1 text-left">
                        <input type="number" step="0.001" value={e.unit_price ?? l.unit_price}
                          onChange={ev => setE({ unit_price: ev.target.value, price_typed: true })}
                          className="w-20 border border-gray-300 rounded px-1 py-0.5 text-left" />
                      </td>
                      <td className="py-1 text-left font-mono">{fmt(l.line_total)}</td>
                      <td className="py-1 text-left font-mono text-red-600">{fmt(l.discount_amt)}</td>
                      <td className="py-1 text-left font-mono font-semibold">{fmt(l.net_amount)}</td>
                      <td className="py-1 text-left">
                        <div className="flex gap-1">
                          <button data-tour="insurance-claim-line-save" onClick={() => saveLine(l.id)} disabled={savingLine === l.id}
                            className="bg-blue-600 text-white rounded px-2 py-0.5 hover:bg-blue-700 disabled:opacity-50">
                            {savingLine === l.id ? '…' : 'حفظ'}
                          </button>
                          {l.is_manually_edited && (
                            <button data-tour="insurance-claim-line-reset" onClick={() => resetLine(l.id)} disabled={savingLine === l.id}
                              className="text-gray-500 hover:text-gray-800">استرجاع</button>
                          )}
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
            {editLines && (
              <p className="text-[11px] text-amber-700 mt-2">
                ⚠️ وضع التعديل مُفعَّل — تغيير الكود يستبدل الصنف بسعره وتصنيفه الجديد من الكتالوج. غيّر الكمية أو السعر ثم اضغط حفظ. القيم الأصلية محفوظة (استرجاع).
              </p>
            )}
          </td>
        </tr>
      )}

      {/* Adjust Modal */}
      {showAdjust && (
        <tr>
          <td colSpan={12}>
            <div className="bg-amber-50 border-y border-amber-200 px-6 py-4">
              <p className="text-sm font-semibold text-amber-800 mb-3">تعديل قيم الروشتة</p>
              <div className="grid grid-cols-4 gap-3 mb-3">
                {[
                  ['محلى قبل الخصم', 'local_before'],
                  ['مستورد قبل الخصم', 'imported_before'],
                  ['ترسية قبل الخصم', 'tarsia_before'],
                  ['صافى الفاتورة (تجاوز مباشر)', 'net_override'],
                ].map(([label, key]) => (
                  <div key={key}>
                    <label className="text-xs text-gray-600 mb-1 block">{label}</label>
                    <input type="number" step="any"
                      className="w-full border border-gray-300 rounded px-2 py-1 text-sm"
                      value={adjForm[key]}
                      onChange={e => setAdjForm(p => ({ ...p, [key]: e.target.value }))} />
                  </div>
                ))}
              </div>
              <div className="mb-3">
                <label className="text-xs text-gray-600 mb-1 block">سبب التعديل *</label>
                <input type="text"
                  className="w-full border border-gray-300 rounded px-2 py-1 text-sm"
                  value={adjForm.reason}
                  onChange={e => setAdjForm(p => ({ ...p, reason: e.target.value }))} />
              </div>
              <div className="flex gap-2">
                <Btn data-tour="insurance-claim-rx-adjust-save" onClick={saveAdjust} disabled={saving || !adjForm.reason} variant="primary" size="md">
                  {saving ? 'جارٍ الحفظ...' : 'حفظ التعديل'}
                </Btn>
                <Btn onClick={() => setShowAdjust(false)} variant="secondary" size="md">إلغاء</Btn>
              </div>
            </div>
          </td>
        </tr>
      )}
    </>
  )
}

// ── Manual Rx row (shown inside the الروشتات list, blue-flagged) ────────────────
// Manual receipts are aggregate values (no itemised lines), so their actions are
// confirmation-gated and clearly distinguished from real prescriptions.
function ManualRxRow({ mrx, claimId, onRefresh, onManage, order }) {
  const { confirm: confirmInline, ui: confirmUi } = useConfirm()
  const [showLines, setShowLines] = useState(false)
  const [showEdit, setShowEdit]   = useState(false)
  const [saving, setSaving]       = useState(false)
  const [form, setForm] = useState({ local_before: '', imported_before: '', tarsia_before: '', net_override: '' })

  const excluded = mrx.is_excluded

  const openEdit = async () => {
    if (!await confirmInline('⚠️ هذه روشتة مُضافة يدوياً. تعديل قيمها يدوياً سيغيّر إجمالى المطالبة. هل تريد المتابعة؟')) return
    setForm({
      local_before:    Number(mrx.local_before).toFixed(2),
      imported_before: Number(mrx.imported_before).toFixed(2),
      tarsia_before:   Number(mrx.tarsia_before).toFixed(2),
      net_override:    '',
    })
    setShowEdit(true)
  }

  async function save() {
    setSaving(true)
    try {
      const payload = {
        local_before: form.local_before, imported_before: form.imported_before,
        tarsia_before: form.tarsia_before,
      }
      if (form.net_override !== '') payload.net_override = form.net_override
      await insuranceApi.updateManualRx(claimId, mrx.id, payload)
      setShowEdit(false); onRefresh()
    } finally { setSaving(false) }
  }

  async function toggleExclude() {
    const msg = excluded
      ? 'إعادة إدراج هذه الروشتة اليدوية في المطالبة؟'
      : '⚠️ استثناء روشتة يدوية — ستُحذف قيمتها من إجمالى المطالبة (يمكن إعادة إدراجها). متابعة؟'
    if (!await confirmInline(msg)) return
    await insuranceApi.updateManualRx(claimId, mrx.id, { is_excluded: !excluded })
    onRefresh()
  }

  async function revertName() {
    await insuranceApi.updateManualRx(claimId, mrx.id, { revert: true })
    onRefresh()
  }

  const tds = {
    sel: (
          <td key="sel" className="px-2 py-2"></td>
    ),
    sequence: (
          <td key="sequence" className="px-3 py-2 text-blue-400 text-xs">—</td>
    ),
    softech_docdate: (
          <td key="softech_docdate" className="px-3 py-2 text-xs text-gray-500">{mrx.print_date || mrx.softech_docdate || '—'}</td>
    ),
    softech_docnumber: (
          <td key="softech_docnumber" className="px-3 py-2 text-xs font-mono text-gray-500">{mrx.softech_docnumber || '—'}</td>
    ),
    softech_branchcode: (
          <td key="softech_branchcode" className="px-3 py-2 text-xs text-center text-gray-500">{mrx.softech_branchcode || '—'}</td>
    ),
    patient_name: (
          <td key="patient_name" className="px-3 py-2 font-medium text-gray-800">
            <span className="text-[10px] bg-blue-600 text-white rounded px-1.5 py-0.5 ml-1">يدوي</span>
            {mrx.patient_name || '—'}
            {mrx.is_manually_edited && <span className="text-[10px] bg-purple-100 text-purple-700 px-1.5 rounded mr-1">مُعدَّلة يدوياً</span>}
            {mrx.softech_patient_name && mrx.patient_name !== mrx.softech_patient_name && (
              <button onClick={revertName}
                title={`استرجاع اسم سوفتك الأصلي: ${mrx.softech_patient_name}`}
                className="text-[10px] bg-amber-50 border border-amber-200 text-amber-700 rounded px-1.5 py-0.5 mr-1">
                ↩ اسم سوفتك
              </button>
            )}
          </td>
    ),
    local_before: (
          <td key="local_before" className="px-3 py-2 text-left font-mono text-gray-600">{fmt(mrx.local_before)}</td>
    ),
    imported_before: (
          <td key="imported_before" className="px-3 py-2 text-left font-mono text-gray-600">{fmt(mrx.imported_before)}</td>
    ),
    tarsia_before: (
          <td key="tarsia_before" className="px-3 py-2 text-left font-mono text-gray-600">{fmt(mrx.tarsia_before)}</td>
    ),
    gross_before: (
          <td key="gross_before" className="px-3 py-2 text-left font-mono">{fmt(mrx.gross_before)}</td>
    ),
    net_after: (
          <td key="net_after" className="px-3 py-2 text-left font-mono font-semibold text-gray-900">{fmt(mrx.net_after)}</td>
    ),
    flags: (
          <td key="flags" className="px-3 py-2">
            <span className="text-[10px] bg-blue-100 text-blue-700 px-1.5 rounded">إضافة يدوية</span>
          </td>
    ),
    actions: (
          <td key="actions" className="px-3 py-2">
            <div className="flex gap-1">
              <Btn onClick={() => setShowLines(s => !s)} variant="secondary">{showLines ? '▲' : '▼'} بنود</Btn>
              <Btn data-tour="insurance-claim-manual-edit" onClick={openEdit} variant="warning">تعديل</Btn>
              <Btn data-tour="insurance-claim-manual-manage" onClick={onManage} variant="secondary">إدارة</Btn>
              <Btn data-tour="insurance-claim-manual-exclude" onClick={toggleExclude} variant={excluded ? 'secondary' : 'danger'}>
                {excluded ? 'إعادة إدراج' : 'استثناء'}
              </Btn>
            </div>
          </td>
    ),
  }
  return (
    <>
      {confirmUi}
      <tr className={`border-b border-blue-100 text-sm bg-blue-50/60 ${excluded ? 'opacity-40 line-through' : ''}`}>
        {(order || RX_COL_KEYS).map(k => tds[k])}
      </tr>

      {/* "بنود" — manual receipts have no itemised lines; show the aggregate split */}
      {showLines && (
        <tr>
          <td colSpan={12} className="bg-blue-50/40 px-6 py-3">
            <p className="text-xs text-blue-800 mb-2">
              ℹ️ روشتة مُضافة يدوياً — قيم مُجمّعة بلا بنود مفصّلة. التفصيل حسب التصنيف:
            </p>
            <div className="grid grid-cols-3 gap-3 max-w-lg text-xs">
              {[['محلى', mrx.local_before, mrx.local_discount],
                ['مستورد', mrx.imported_before, mrx.imported_discount],
                ['ترسية', mrx.tarsia_before, mrx.tarsia_discount]].map(([lbl, before, disc]) => (
                <div key={lbl} className="bg-white rounded border border-blue-100 p-2">
                  <div className="text-gray-500">{lbl}</div>
                  <div className="font-mono">قبل الخصم: {fmt(before)}</div>
                  <div className="font-mono text-red-600">الخصم: {fmt(disc)}</div>
                </div>
              ))}
            </div>
            <div className="mt-2 text-xs font-mono text-gray-700">
              الإجمالى {fmt(mrx.gross_before)} · إجمالى الخصم {fmt(mrx.total_discount)} · الصافى {fmt(mrx.net_after)}
            </div>
          </td>
        </tr>
      )}

      {/* Inline edit form */}
      {showEdit && (
        <tr>
          <td colSpan={12} className="bg-blue-50 px-6 py-3">
            <p className="text-xs font-semibold text-blue-900 mb-2">تعديل روشتة يدوية — عدّل التصنيف أو حدّد صافياً مباشرة</p>
            <div className="grid grid-cols-4 gap-3 max-w-2xl">
              {[['محلى قبل الخصم', 'local_before'], ['مستورد قبل الخصم', 'imported_before'],
                ['ترسية قبل الخصم', 'tarsia_before'], ['صافى مباشر (اختياري)', 'net_override']].map(([lbl, key]) => (
                <div key={key}>
                  <label className="block text-xs text-gray-600 mb-1">{lbl}</label>
                  <input type="number" step="any" value={form[key]}
                    onChange={e => setForm(f => ({ ...f, [key]: e.target.value }))}
                    className="w-full border border-gray-300 rounded px-2 py-1.5 text-sm" />
                </div>
              ))}
            </div>
            <p className="text-[11px] text-gray-500 mt-1">
              إن تركت "الصافى المباشر" فارغاً يُحتسب تلقائياً: محلى×{'(1−'}نسبة المحلى{')'} + مستورد×… (معادلة Power Query).
            </p>
            <div className="flex gap-2 mt-2">
              <Btn data-tour="insurance-claim-manual-edit-save" onClick={save} disabled={saving} variant="primary" size="md">{saving ? 'جارٍ الحفظ…' : 'حفظ التعديل'}</Btn>
              <Btn onClick={() => setShowEdit(false)} variant="secondary" size="md">إلغاء</Btn>
            </div>
          </td>
        </tr>
      )}
    </>
  )
}

// ── Supplement row (بنود / تعديل / استثناء, confirmation-gated) ─────────────────
// Supplements are aggregate blocks (no itemised lines), like manual receipts.
function SupplementRow({ sup, claimId, supTypeLabel, rates, onChanged, onDelete }) {
  const { confirm: confirmInline, ui: confirmUi } = useConfirm()
  const [showLines, setShowLines] = useState(false)
  const [showEdit, setShowEdit]   = useState(false)
  const [saving, setSaving]       = useState(false)
  const [form, setForm] = useState({ label: '', local_before: '', imported_before: '', tarsia_before: '' })
  const excluded = sup.is_excluded

  const openEdit = async () => {
    if (!await confirmInline('⚠️ هذا ملحق مُدخَل يدوياً. تعديل قيمه سيغيّر إجمالى المطالبة. هل تريد المتابعة؟')) return
    setForm({
      label: sup.label || '',
      local_before:    Number(sup.local_before).toFixed(2),
      imported_before: Number(sup.imported_before).toFixed(2),
      tarsia_before:   Number(sup.tarsia_before).toFixed(2),
    })
    setShowEdit(true)
  }

  async function save() {
    setSaving(true)
    try {
      await insuranceApi.updateSupplement(claimId, sup.id, {
        label: form.label,
        local_before: form.local_before, imported_before: form.imported_before, tarsia_before: form.tarsia_before,
      })
      setShowEdit(false); onChanged()
    } finally { setSaving(false) }
  }

  async function toggleExclude() {
    const msg = excluded
      ? 'إعادة إدراج هذا الملحق في المطالبة؟'
      : '⚠️ استثناء ملحق — ستُحذف قيمته من إجمالى المطالبة (يمكن إعادة إدراجه). متابعة؟'
    if (!await confirmInline(msg)) return
    await insuranceApi.updateSupplement(claimId, sup.id, { is_excluded: !excluded })
    onChanged()
  }

  const previewNet = (() => {
    const g = Number(form.local_before||0) + Number(form.imported_before||0) + Number(form.tarsia_before||0)
    const d = (Number(form.local_before||0)*rates.local + Number(form.imported_before||0)*rates.imported + Number(form.tarsia_before||0)*rates.tarsia) / 100
    return g - d
  })()

  return (
    <div className={`bg-white border rounded-lg ${excluded ? 'border-gray-200 opacity-50' : 'border-blue-200'}`}>
      {confirmUi}
      <div className="p-3 flex justify-between items-center">
        <div className={excluded ? 'line-through' : ''}>
          <span className="text-xs font-semibold text-blue-700 bg-blue-50 px-2 rounded mr-2">
            {supTypeLabel[sup.supplement_type] || sup.supplement_type}
          </span>
          <span className="font-medium text-gray-800">{sup.label}</span>
          {sup.print_date && <span className="text-xs text-gray-400 mr-2">{sup.print_date}</span>}
          {sup.is_manually_edited && <span className="text-[10px] bg-purple-100 text-purple-700 px-1.5 rounded mr-1">مُعدَّل يدوياً</span>}
        </div>
        <div className="flex items-center gap-3">
          <span className="text-sm font-mono text-gray-600">{fmt(sup.gross_before)} {fa()} <span className="font-semibold">{fmt(sup.net_after)}</span></span>
          <Btn variant="secondary" onClick={() => setShowLines(s => !s)}>{showLines ? '▲' : '▼'} بنود</Btn>
          <Btn data-tour="insurance-claim-supplement-edit" variant="warning" onClick={openEdit}>تعديل</Btn>
          <Btn data-tour="insurance-claim-supplement-exclude" variant={excluded ? 'secondary' : 'danger'} onClick={toggleExclude}>
            {excluded ? 'إعادة إدراج' : 'استثناء'}
          </Btn>
          <Btn data-tour="insurance-claim-supplement-delete" variant="danger" onClick={onDelete}>حذف</Btn>
        </div>
      </div>

      {showLines && (
        <div className="border-t border-blue-100 bg-blue-50/40 px-4 py-3">
          <p className="text-xs text-blue-800 mb-2">ℹ️ ملحق مُجمّع بلا بنود مفصّلة. التفصيل حسب التصنيف:</p>
          <div className="grid grid-cols-3 gap-3 max-w-lg text-xs">
            {[['محلى', sup.local_before, sup.local_discount],
              ['مستورد', sup.imported_before, sup.imported_discount],
              ['ترسية', sup.tarsia_before, sup.tarsia_discount]].map(([lbl, before, disc]) => (
              <div key={lbl} className="bg-white rounded border border-blue-100 p-2">
                <div className="text-gray-500">{lbl}</div>
                <div className="font-mono">قبل الخصم: {fmt(before)}</div>
                <div className="font-mono text-red-600">الخصم: {fmt(disc)}</div>
              </div>
            ))}
          </div>
          <div className="mt-2 text-xs font-mono text-gray-700">
            عدد الروشتات {sup.rx_count} · الإجمالى {fmt(sup.gross_before)} · إجمالى الخصم {fmt(sup.total_discount)} · الصافى {fmt(sup.net_after)}
          </div>
        </div>
      )}

      {showEdit && (
        <div className="border-t border-blue-100 bg-blue-50 px-4 py-3">
          <p className="text-xs font-semibold text-blue-900 mb-2">تعديل ملحق — الصافى يُحتسب تلقائياً من التصنيف</p>
          <div className="grid grid-cols-4 gap-3 max-w-3xl">
            <div>
              <label className="block text-xs text-gray-600 mb-1">التسمية</label>
              <input value={form.label} onChange={e => setForm(f => ({ ...f, label: e.target.value }))}
                className="w-full border border-gray-300 rounded px-2 py-1.5 text-sm" />
            </div>
            {[['محلى قبل الخصم', 'local_before'], ['مستورد قبل الخصم', 'imported_before'], ['ترسية قبل الخصم', 'tarsia_before']].map(([lbl, key]) => (
              <div key={key}>
                <label className="block text-xs text-gray-600 mb-1">{lbl}</label>
                <input type="number" step="any" value={form[key]}
                  onChange={e => setForm(f => ({ ...f, [key]: e.target.value }))}
                  className="w-full border border-gray-300 rounded px-2 py-1.5 text-sm" />
              </div>
            ))}
          </div>
          <p className="text-[11px] text-gray-500 mt-1">
            الصافى المتوقع: <span className="font-mono">{fmt(previewNet)}</span> (محلى {rates.local}% · مستورد {rates.imported}% · ترسية {rates.tarsia}%)
          </p>
          <div className="flex gap-2 mt-2">
            <Btn data-tour="insurance-claim-supplement-save" onClick={save} disabled={saving} variant="primary" size="md">{saving ? 'جارٍ الحفظ…' : 'حفظ التعديل'}</Btn>
            <Btn onClick={() => setShowEdit(false)} variant="secondary" size="md">إلغاء</Btn>
          </div>
        </div>
      )}
    </div>
  )
}

// ── Supplements Tab ────────────────────────────────────────────────────────────
function SupplementsTab({ claimId, claim, onRefresh }) {
  const { confirm: confirmInline, ui: confirmUi } = useConfirm()
  const [sups, setSups]     = useState([])
  const [showAdd, setShowAdd] = useState(false)
  const [form, setForm]     = useState({
    supplement_type: 'before_claim',
    label: 'ملحق يوميات',
    print_date: '',
    rx_count: 1,
    local_before: 0, imported_before: 0, tarsia_before: 0,
    notes: '',
  })
  const [addError, setAddError] = useState(null)

  const load = () => insuranceApi.supplements(claimId).then(r => setSups(r.data))

  useEffect(() => { load() }, [claimId])

  const set = (k, v) => setForm(p => ({ ...p, [k]: v }))

  // Live preview of computed totals (server recomputes identically from rates)
  const rates = {
    local:    Number(claim?.applied_local_disc_pct || 0),
    imported: Number(claim?.applied_imported_disc_pct || 0),
    tarsia:   Number(claim?.applied_tarsia_disc_pct || 0),
  }
  const previewGross = Number(form.local_before||0) + Number(form.imported_before||0) + Number(form.tarsia_before||0)
  const previewDisc  = (Number(form.local_before||0)*rates.local + Number(form.imported_before||0)*rates.imported + Number(form.tarsia_before||0)*rates.tarsia) / 100
  const previewNet   = previewGross - previewDisc

  const addSup = async () => {
    setAddError(null)
    // within_claim must have a print_date; before/after send null (computed at edges)
    if (form.supplement_type === 'within_claim' && !form.print_date) {
      setAddError('حدد تاريخ اليوم الذي سيُطبع تحته الملحق')
      return
    }
    try {
      await insuranceApi.addSupplement(claimId, {
        ...form,
        print_date: form.print_date || null,
      })
      setShowAdd(false)
      setForm({
        supplement_type: 'before_claim', label: 'ملحق يوميات', print_date: '',
        rx_count: 1, local_before: 0, imported_before: 0, tarsia_before: 0, notes: '',
      })
      load(); onRefresh()
    } catch (e) {
      setAddError(e.response?.data?.error || JSON.stringify(e.response?.data) || 'تعذّر حفظ الملحق')
    }
  }

  const delSup = async (id) => {
    if (!await confirmInline('حذف هذا الملحق نهائياً؟', DANGER_DELETE)) return
    await insuranceApi.deleteSupplement(claimId, id)
    load()
    onRefresh()
  }

  const supTypeLabel = {
    before_claim: 'ملحق سابق', within_claim: 'ملحق يوم',
    after_claim: 'ملحق لاحق', standalone: 'ملحق مستقل',
  }

  const inp = 'w-full border border-gray-300 rounded px-2 py-1.5 text-sm'

  return (
    <div className="p-4">
      {confirmUi}
      <div className="flex justify-between items-center mb-4">
        <h3 className="font-semibold text-gray-700">الملاحق ({sups.length})</h3>
        <Btn data-tour="insurance-claim-supplement-add" onClick={() => setShowAdd(!showAdd)} size="md">+ إضافة ملحق</Btn>
      </div>

      {showAdd && (
        <div className="bg-blue-50 border border-blue-200 rounded-lg p-4 mb-4">
          <div className="grid grid-cols-3 gap-3 mb-3">
            <div>
              <label className="text-xs text-gray-600 mb-1 block">نوع الملحق</label>
              <select className={inp} value={form.supplement_type} onChange={e => set('supplement_type', e.target.value)}>
                {Object.entries(supTypeLabel).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </div>
            <div>
              <label className="text-xs text-gray-600 mb-1 block">التسمية</label>
              <input className={inp} value={form.label} onChange={e => set('label', e.target.value)} />
            </div>
            <div>
              <label className="text-xs text-gray-600 mb-1 block">تاريخ الطباعة</label>
              <input type="date" className={inp} value={form.print_date} onChange={e => set('print_date', e.target.value)} />
            </div>
          </div>
          <div className="grid grid-cols-4 gap-3 mb-3">
            {[
              ['محلى قبل الخصم', 'local_before'], ['مستورد قبل الخصم', 'imported_before'],
              ['ترسية قبل الخصم', 'tarsia_before'], ['عدد الروشتات', 'rx_count'],
            ].map(([label, key]) => (
              <div key={key}>
                <label className="text-xs text-gray-600 mb-1 block">{label}</label>
                <input type="number" step="any" className={inp}
                  value={form[key]} onChange={e => set(key, e.target.value)} />
              </div>
            ))}
          </div>
          {/* Computed preview — gross/discount/net derived from contract rates */}
          <div className="flex gap-6 mb-3 text-sm bg-white border border-gray-200 rounded px-3 py-2">
            <span className="text-gray-500">الإجمالى: <span className="font-mono text-gray-800">{fmt(previewGross)}</span></span>
            <span className="text-gray-500">الخصم: <span className="font-mono text-red-600">{fmt(previewDisc)}</span></span>
            <span className="text-gray-500">الصافى: <span className="font-mono font-semibold text-gray-900">{fmt(previewNet)}</span></span>
            <span className="text-xs text-gray-400 self-center">
              (يُحتسب تلقائياً: محلى {rates.local}% · مستورد {rates.imported}% · ترسية {rates.tarsia}%)
            </span>
          </div>
          {addError && <p className="text-red-600 text-sm mb-2">{addError}</p>}
          <div className="flex gap-2">
            <Btn data-tour="insurance-claim-supplement-add-save" onClick={addSup} size="md">حفظ الملحق</Btn>
            <Btn onClick={() => setShowAdd(false)} variant="secondary" size="md">إلغاء</Btn>
          </div>
        </div>
      )}

      <div className="space-y-2">
        {sups.map(s => (
          <SupplementRow key={s.id} sup={s} claimId={claimId}
            supTypeLabel={supTypeLabel} rates={rates}
            onChanged={() => { load(); onRefresh() }}
            onDelete={() => delSup(s.id)} />
        ))}
        {sups.length === 0 && <p className="text-gray-400 text-sm text-center py-8">لا توجد ملاحق</p>}
      </div>
    </div>
  )
}

// ── Manual Rx Tab ──────────────────────────────────────────────────────────────
function ManualRxTab({ claimId, claim, onRefresh }) {
  const { confirm: confirmInline, ui: confirmUi } = useConfirm()
  const [manualRx, setManualRx] = useState([])
  const [docnumber, setDocnumber] = useState('')
  const [branch, setBranch] = useState('')   // receipt numbers repeat across branches — branch disambiguates + keeps the lookup fast
  const [lookupResult, setLookupResult] = useState(null)
  const [lookupLoading, setLookupLoading] = useState(false)
  const [lookupError, setLookupError] = useState(null)
  const [addError, setAddError] = useState(null)
  const [adding, setAdding] = useState(false)
  const [override, setOverride] = useState('')   // '' = automatic
  const [printDate, setPrintDate] = useState('')
  const [mode, setMode] = useState('simple')     // 'simple' totals-only | 'detailed' full prescription
  const [patientName, setPatientName] = useState('')  // editable, autocomplete-backed (exact ID-card spelling)

  const load = () => {
    insuranceApi.claimDetail(claimId).then(r => setManualRx(r.data.manual_rx || []))
  }
  useEffect(() => { load() }, [claimId])

  const lookup = async () => {
    if (!docnumber) return
    setLookupLoading(true); setLookupError(null); setLookupResult(null); setAddError(null)
    try {
      const { data } = await insuranceApi.lookupRx(claimId, docnumber, branch)
      setLookupResult(data)
      setPatientName(data.patient_name || '')
      setOverride(''); setPrintDate('')
    } catch (e) {
      setLookupError(e.response?.data?.error || 'لم يتم العثور على الفاتورة')
    } finally { setLookupLoading(false) }
  }

  // Auto-placement preview: where will this Rx land, based on its date?
  const autoPlacement = (() => {
    if (!lookupResult?.softech_docdate || !claim) return null
    const d = lookupResult.softech_docdate
    if (claim.period_from && d < claim.period_from)
      return { kind: 'before', text: `ملحق سابق (قبل ${claim.period_from})` }
    if (claim.period_to && d > claim.period_to)
      return { kind: 'after', text: `ملحق لاحق (بعد ${claim.period_to})` }
    return { kind: 'date', text: `ضمن يوم ${d}` }
  })()

  const addRx = async () => {
    setAdding(true); setAddError(null)
    try {
      await insuranceApi.addManualRx(claimId, {
        softech_docnumber: docnumber,
        branchcode: lookupResult?.softech_branchcode || '',
        position: override || undefined,          // undefined → server auto-derives
        print_date: override === 'date' ? (printDate || lookupResult?.softech_docdate) : null,
        mode,                                     // 'simple' totals-only | 'detailed' full prescription
        patient_name: (patientName || '').trim() || undefined,  // override → exact ID-card spelling
        reason: '',
      })
      setDocnumber(''); setBranch(''); setLookupResult(null); setOverride(''); setPrintDate(''); setPatientName('')
      load(); onRefresh()
    } catch (e) {
      setAddError(e.response?.data?.error || 'تعذّرت الإضافة')
    } finally { setAdding(false) }
  }

  const removeRx = async (id) => {
    if (!await confirmInline('حذف هذه الروشتة المضافة يدوياً نهائياً؟', DANGER_DELETE)) return
    await insuranceApi.removeManualRx(claimId, id)
    load(); onRefresh()
  }

  const posLabels = { before: 'ملحق سابق', after: 'ملحق لاحق', date: 'يوم محدد' }

  return (
    <div className="p-4">
      {confirmUi}
      <h3 className="font-semibold text-gray-700 mb-1">إضافة روشتة يدوياً من سوفتك</h3>
      <p className="text-xs text-gray-500 mb-4">
        أدخل رقم فاتورة تأمينية — حتى لو كانت تخص كود عميل آخر. تُوضع تلقائياً في يوم
        صرفها داخل المطالبة، أو كملحق سابق/لاحق إذا كان تاريخها خارج فترة المطالبة.
      </p>

      <div className="bg-gray-50 border border-gray-200 rounded-lg p-4 mb-4">
        <div className="flex gap-3 mb-3">
          <div className="flex-1">
            <label className="text-xs text-gray-600 mb-1 block">رقم الفاتورة في سوفتك</label>
            <input type="text"
              className="w-full border border-gray-300 rounded px-3 py-2 text-sm"
              value={docnumber} onChange={e => setDocnumber(e.target.value)}
              onKeyDown={e => e.key === 'Enter' && lookup()}
              placeholder="أدخل رقم الفاتورة..." />
          </div>
          <div className="w-28">
            <label className="text-xs text-gray-600 mb-1 block">الفرع</label>
            <input type="text"
              className="w-full border border-gray-300 rounded px-3 py-2 text-sm"
              value={branch} onChange={e => setBranch(e.target.value)}
              onKeyDown={e => e.key === 'Enter' && lookup()}
              placeholder="مثال: 150" />
          </div>
          <div className="self-end">
            <Btn onClick={lookup} disabled={lookupLoading} size="md" data-tour="insurance-claim-manual-lookup">
              {lookupLoading ? 'جارٍ البحث...' : 'بحث'}
            </Btn>
          </div>
        </div>

        {lookupError && <p className="text-red-600 text-sm">{lookupError}</p>}

        {lookupResult && (
          <div className="bg-white border border-gray-200 rounded p-3 mt-2">
            {lookupResult.original_client_warning && (
              <div className="mb-2 p-2 bg-amber-50 border border-amber-200 text-amber-700 text-xs rounded">
                ⚠️ {lookupResult.original_client_warning}
              </div>
            )}
            <div className="grid grid-cols-3 gap-3 text-sm mb-3">
              <div className="col-span-3 flex items-center gap-2">
                <span className="text-gray-500 text-xs shrink-0">المريض:</span>
                <PatientNameAutocomplete
                  claimId={claimId}
                  value={patientName}
                  onChange={setPatientName}
                  className="border border-gray-300 rounded px-2 py-1 text-sm w-64" />
                <span className="text-[10px] text-gray-400">اكتب الاسم رباعياً كما فى البطاقة تماماً</span>
              </div>
              <div><span className="text-gray-500 text-xs">التاريخ:</span> {lookupResult.softech_docdate}</div>
              <div><span className="text-gray-500 text-xs">الصافى:</span> <span className="font-mono font-semibold">{fmt(lookupResult.net_after)}</span></div>
              <div><span className="text-gray-500 text-xs">محلى:</span> {fmt(lookupResult.local_before)}</div>
              <div><span className="text-gray-500 text-xs">مستورد:</span> {fmt(lookupResult.imported_before)}</div>
              <div><span className="text-gray-500 text-xs">الفرع:</span> {lookupResult.softech_branchcode}</div>
            </div>

            {/* Add mode: totals-only vs full item detail */}
            <div className="mb-3">
              <label className="text-xs text-gray-600 mb-1 block">طريقة الإضافة</label>
              <div className="inline-flex rounded-lg border border-gray-300 overflow-hidden text-xs">
                <button data-tour="insurance-claim-manual-mode" type="button" onClick={() => setMode('simple')}
                  className={`px-3 py-1.5 ${mode === 'simple' ? 'bg-blue-600 text-white' : 'bg-white text-gray-600 hover:bg-gray-50'}`}>
                  إجمالى فقط
                </button>
                <button type="button" onClick={() => setMode('detailed')}
                  className={`px-3 py-1.5 border-r border-gray-300 ${mode === 'detailed' ? 'bg-blue-600 text-white' : 'bg-white text-gray-600 hover:bg-gray-50'}`}>
                  تفصيلى بالأصناف
                </button>
              </div>
              <p className="text-[11px] text-gray-500 mt-1">
                {mode === 'detailed'
                  ? `📋 ستُضاف كروشتة كاملة (${lookupResult.lines?.length ?? '؟'} صنف) تظهر في «الروشتات» و«أصناف المطالبة» و«فحص الفروقات» و«فصل الأسماء»، ويمكن تعديل أصنافها بندًا بندًا (🔓 تفعيل تعديل البنود).`
                  : 'ℹ️ ستُضاف بإجمالياتها فقط (محلى/مستورد/ترسية) كما كان سابقاً.'}
              </p>
            </div>

            {/* Auto-placement preview */}
            {autoPlacement && override === '' && (
              <div className="mb-3 p-2 bg-blue-50 border border-blue-200 text-blue-700 text-xs rounded">
                📍 سيتم وضعها تلقائياً: <strong>{autoPlacement.text}</strong>
              </div>
            )}

            <div className="flex gap-3 items-end flex-wrap">
              <div>
                <label className="text-xs text-gray-600 mb-1 block">الموضع</label>
                <select className="border border-gray-300 rounded px-2 py-1.5 text-sm"
                  value={override} onChange={e => setOverride(e.target.value)}>
                  <option value="">تلقائي (حسب التاريخ)</option>
                  {Object.entries(posLabels).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
              </div>
              {override === 'date' && (
                <div>
                  <label className="text-xs text-gray-600 mb-1 block">تاريخ الطباعة</label>
                  <input type="date"
                    className="border border-gray-300 rounded px-2 py-1.5 text-sm"
                    value={printDate || lookupResult.softech_docdate || ''}
                    onChange={e => setPrintDate(e.target.value)} />
                </div>
              )}
              <Btn onClick={addRx} variant="success" size="md" disabled={adding} data-tour="insurance-claim-manual-add">
                {adding ? 'جارٍ الإضافة...' : 'إضافة للمطالبة'}
              </Btn>
            </div>
            {addError && <p className="text-red-600 text-sm mt-2">{addError}</p>}
          </div>
        )}
      </div>

      {(() => {
        const detailed = (claim?.prescriptions || []).filter(p => p.is_manual)
        const total = manualRx.length + detailed.length
        return (
          <div className="space-y-2">
            {detailed.length > 0 && (
              <div className="text-xs font-semibold text-gray-600 mb-1">
                إضافات تفصيلية (كروشتة كاملة) — {detailed.length} · تُعدَّل وتُحذف من تبويب «الروشتات»
              </div>
            )}
            {detailed.map(rx => (
              <div key={`d${rx.id}`} className="bg-indigo-50/50 border border-indigo-200 rounded-lg p-3 flex justify-between items-center">
                <div>
                  <span className="text-[10px] bg-indigo-600 text-white px-1.5 py-0.5 rounded mr-2">تفصيلى</span>
                  <span className="font-mono text-xs text-gray-500 mr-2">#{rx.softech_docnumber}</span>
                  <span className="font-medium text-gray-800">{rx.patient_name || '—'}</span>
                  <span className="text-xs text-gray-400 mr-2">{rx.softech_docdate} · فرع {rx.softech_branchcode}</span>
                </div>
                <span className="font-mono text-sm font-semibold">{fmt(rx.net_after)}</span>
              </div>
            ))}
            {manualRx.length > 0 && detailed.length > 0 && (
              <div className="text-xs font-semibold text-gray-600 mt-3 mb-1">إضافات بالإجمالى فقط — {manualRx.length}</div>
            )}
            {manualRx.map(mrx => (
              <div key={mrx.id} className="bg-white border border-gray-200 rounded-lg p-3 flex justify-between items-center">
                <div>
                  <span className="text-xs bg-purple-50 text-purple-700 px-2 rounded mr-2">
                    {posLabels[mrx.position] || mrx.position}
                    {mrx.position === 'date' && mrx.print_date ? ` ${mrx.print_date}` : ''}
                  </span>
                  <span className="font-mono text-xs text-gray-500 mr-2">#{mrx.softech_docnumber}</span>
                  <span className="font-medium text-gray-800">{mrx.patient_name || '—'}</span>
                  <span className="text-xs text-gray-400 mr-2">{mrx.softech_docdate}</span>
                </div>
                <div className="flex items-center gap-3">
                  <span className="font-mono text-sm font-semibold">{fmt(mrx.net_after)}</span>
                  <Btn data-tour="insurance-claim-manual-delete" variant="danger" onClick={() => removeRx(mrx.id)}>حذف</Btn>
                </div>
              </div>
            ))}
            {total === 0 && <p className="text-gray-400 text-sm text-center py-6">لا توجد روشتات مضافة يدوياً</p>}
          </div>
        )
      })()}
    </div>
  )
}

// ── Payments Tab ───────────────────────────────────────────────────────────────
function PaymentsTab({ claim, onRefresh }) {
  const [payments, setPayments]     = useState(claim.payments || [])
  const [deductions, setDeductions] = useState(claim.deductions || [])
  const [form, setForm]             = useState({ payment_date: '', amount: '', reference: '', notes: '' })
  const [dedForm, setDedForm]       = useState({ reason_code: 'other', reason_detail: '', amount: '', item_name: '', docnumber: '' })
  const [dedErr, setDedErr]         = useState(null)

  const totalPaid     = payments.reduce((s, p) => s + Number(p.amount), 0)
  const totalDeducted = deductions.reduce((s, d) => s + Number(d.amount), 0)
  const balance       = Number(claim.final_net_after) - totalPaid - totalDeducted

  const addPayment = async () => {
    await insuranceApi.addPayment(claim.id, form)
    const { data } = await insuranceApi.claimDetail(claim.id)
    setPayments(data.payments || [])
    setForm({ payment_date: '', amount: '', reference: '', notes: '' })
    onRefresh()
  }

  const addDeduction = async () => {
    setDedErr(null)
    try { await insuranceApi.addDeduction(claim.id, dedForm) }
    catch (e) { setDedErr(e.response?.data?.error || 'تعذّر تسجيل الخصم'); return }
    const { data } = await insuranceApi.claimDetail(claim.id)
    setDeductions(data.deductions || [])
    setDedForm({ reason_code: 'other', reason_detail: '', amount: '', item_name: '', docnumber: '' })
    onRefresh()
  }

  const inp = 'w-full border border-gray-300 rounded px-2 py-1.5 text-sm'

  return (
    <div className="p-4 grid grid-cols-2 gap-6">
      {/* Payments */}
      <div>
        <div className="flex justify-between items-center mb-3">
          <h3 className="font-semibold text-gray-700">التحصيلات</h3>
          <span className="text-sm font-mono font-semibold text-green-700">{fmt(totalPaid)} ج.م</span>
        </div>
        <div className="bg-gray-50 border border-gray-200 rounded p-3 mb-3 space-y-2">
          <input type="date" className={inp} value={form.payment_date} onChange={e => setForm(p => ({...p, payment_date: e.target.value}))} />
          <input type="number" step="any" placeholder="المبلغ" className={inp} value={form.amount} onChange={e => setForm(p => ({...p, amount: e.target.value}))} />
          <input placeholder="رقم التحويل / الشيك" className={inp} value={form.reference} onChange={e => setForm(p => ({...p, reference: e.target.value}))} />
          <Btn onClick={addPayment} disabled={!form.payment_date || !form.amount} size="md" data-tour="insurance-claim-payment-add">+ تسجيل دفعة</Btn>
        </div>
        {payments.map(p => (
          <div key={p.id} className="border-b border-gray-100 py-2 flex justify-between text-sm">
            <div>
              <span className="font-mono text-green-700 font-semibold">{fmt(p.amount)}</span>
              <span className="text-gray-400 text-xs mr-2">{p.payment_date}</span>
              {p.reference && <span className="text-gray-400 text-xs mr-1">#{p.reference}</span>}
            </div>
          </div>
        ))}
      </div>

      {/* Deductions */}
      <div>
        <div className="flex justify-between items-center mb-3">
          <h3 className="font-semibold text-gray-700">الخصومات / المرفوضات</h3>
          <span className="text-sm font-mono font-semibold text-red-600">{fmt(totalDeducted)} ج.م</span>
        </div>
        <div className="bg-gray-50 border border-gray-200 rounded p-3 mb-3 space-y-2">
          <select className={inp} value={dedForm.reason_code} onChange={e => setDedForm(p => ({...p, reason_code: e.target.value}))}>
            <option value="not_covered">صنف غير مشمول</option>
            <option value="duplicate">روشتة مكررة</option>
            <option value="over_limit">تجاوز الحد المسموح</option>
            <option value="missing_docs">وثائق ناقصة</option>
            <option value="classification">خطأ في التصنيف</option>
            <option value="not_member">المريض لا يتبع الجهة</option>
            <option value="other">أخرى</option>
          </select>
          {dedForm.reason_code === 'not_member' && (
            <input placeholder="رقم إيصال المريض (إلزامى) — يُضاف لسجل المرضى كغير تابع" className={inp} dir="ltr"
              data-tour="insurance-claim-deduction-docnumber"
              value={dedForm.docnumber} onChange={e => setDedForm(p => ({...p, docnumber: e.target.value}))} />
          )}
          {dedErr && <div className="text-xs text-red-600">{dedErr}</div>}
          <input placeholder="الصنف المرفوض (اختياري)" className={inp} value={dedForm.item_name} onChange={e => setDedForm(p => ({...p, item_name: e.target.value}))} />
          <input placeholder="التفاصيل" className={inp} value={dedForm.reason_detail} onChange={e => setDedForm(p => ({...p, reason_detail: e.target.value}))} />
          <input type="number" step="any" placeholder="قيمة الخصم" className={inp} value={dedForm.amount} onChange={e => setDedForm(p => ({...p, amount: e.target.value}))} />
          <Btn onClick={addDeduction} disabled={!dedForm.amount || (dedForm.reason_code === 'not_member' && !dedForm.docnumber.trim())} variant="danger" size="md" data-tour="insurance-claim-deduction-add">+ تسجيل خصم</Btn>
        </div>
        {deductions.map(d => (
          <div key={d.id} className="border-b border-gray-100 py-2 flex justify-between text-sm">
            <div>
              <span className="font-mono text-red-600 font-semibold">{fmt(d.amount)}</span>
              <span className="text-gray-500 text-xs mr-2">{d.reason_detail || d.reason_display}</span>
            </div>
          </div>
        ))}
        <div className="mt-4 pt-3 border-t border-gray-200">
          <div className="flex justify-between text-sm font-semibold">
            <span>الرصيد المتبقي:</span>
            <span className={balance > 0 ? 'text-amber-700' : 'text-green-700'}>{fmt(balance)}</span>
          </div>
        </div>
      </div>
    </div>
  )
}

// ── Billing Groups Tab ───────────────────────────────────────────────────────
// Split a claim into sub-categories (sub-personcodes) and export each separately.
// «اقتراحات من سجل المرضى»: the فئة فوترة each receipt's patient was billed under on
// earlier claims of this جهة (or a list linked to a فئة). Nothing is pre-ticked.
const _BG_STATUS = { full: 'مقترح', conflict: 'أكثر من فئة', none: 'بلا سجل', assigned: 'مُخصص' }
const _sugKey = (r) => r.prescription_id
function BillingGroupSuggestions({ claimId, onAssigned, version = 0 }) {
  const [data, setData]   = useState(null)
  const [busy, setBusy]   = useState(false)
  const [failedBy, setFailedBy] = useState({})    // rx id → why the last assign left it ticked
  const [pick, setPick]   = useState({})          // rx id → chosen group id (conflicts / overrides)
  const [show, setShow]   = useState('full')      // full | conflict | none | all
  const [msg, setMsg]     = useState(null)

  const load = () => {
    setBusy(true)
    insuranceApi.billingGroupSuggestions(claimId)
      // table UX 2b: ticks are not reset here (a refused group stays ticked); a row that left the list loses its tick by
      // pruning, and a picked group is kept only for rows still waiting
      .then(r => {
        setData(r.data)
        const waiting = new Set((r.data?.rows || []).filter(x => x.status !== 'assigned').map(x => x.prescription_id))
        setPick(p => Object.fromEntries(Object.entries(p).filter(([k]) => waiting.has(Number(k)))))
      })
      .catch(() => setMsg('تعذّر تحميل الاقتراحات'))
      .finally(() => setBusy(false))
  }
  useEffect(() => { load() }, [claimId, version])   // eslint-disable-line -- reloads after any change on the board
  const target = (r) => pick[r.prescription_id] ?? r.suggested_group_id
  const groupName = (id) => data?.groups.find(g => g.id === Number(id))?.name || ''
  const shown = useMemo(
    () => (data?.rows || []).filter(r => r.status !== 'assigned' && (show === 'all' || r.status === show)),
    [data, show])
  // shared sortable header; the group column sorts by the chosen group's name (inline getValue: reads the live `pick`)
  const acted = useActedRows({ rows: shown, getKey: _sugKey, resetKey: `${claimId}|${show}` })
  const { sorted: rows, headerProps } = useSortableRows(acted.rows, {
    defaultSort: { key: 'sequence', dir: 'asc', type: 'number' },
    getValue: (r, k) => (k === 'group' ? groupName(target(r)) : r[k]),
  })
  // table UX 2b: only a row with a target group can be ticked; the ticks follow the rows shown, and a tab change clears them
  const hasTarget = useCallback(r => !acted.actedOf(r.prescription_id) && !!(pick[r.prescription_id] ?? r.suggested_group_id), [pick, acted.actedOf])
  const sel = useRowSelection({ rows, getKey: _sugKey, isSelectable: hasTarget, resetKey: `${claimId}|${show}` })
  const TH = 'text-right px-2 py-1.5 whitespace-nowrap'
  const co = useColumnOrder('insurance.claim.billing_suggest', [
    { key: 'sel', pinned: true, th: 'px-2 py-1.5 w-6',
      label: <SelectAllBox selection={sel} label="تحديد كل الاقتراحات الظاهرة" />,
      cell: r => <td className="px-2 py-1 text-center"><input type="checkbox" {...sel.boxProps(r)}
        aria-label={`تحديد ${r.patient_name || ''}`} /></td> },
    { key: 'sequence', label: 'م', type: 'number', th: TH,
      cell: r => <td className="px-2 py-1 text-center font-mono text-gray-500">{r.sequence || '—'}</td> },
    { key: 'patient_name', label: 'المريض', th: TH, cell: r => (
      <td className="px-2 py-1 text-gray-800">{r.patient_name}{_chip(acted.actedOf(r.prescription_id))}{_failNote(_failOf(failedBy, r.prescription_id, sel.isSelected(r.prescription_id)))}</td>) },
    { key: 'docnumber', label: 'الإيصال', type: 'number', th: TH,
      cell: r => <td className="px-2 py-1 font-mono text-gray-500">#{r.docnumber}</td> },
    { key: 'group', label: 'فئة الفوترة', th: TH, cell: r => (
      <td className="px-2 py-1">
        <select value={target(r) || ''} onChange={e => setPick(p => ({ ...p, [r.prescription_id]: e.target.value ? Number(e.target.value) : null }))}
          className={`border rounded px-1 py-0.5 text-xs ${r.status === 'conflict' && !pick[r.prescription_id] ? 'border-amber-400' : 'border-gray-300'}`}>
          <option value="">— اختر —</option>
          {data.groups.map(g => <option key={g.id} value={g.id}>{g.name}</option>)}
        </select>
        {r.status !== 'full' && <span className="mr-1 text-[10px] text-gray-400">{_BG_STATUS[r.status]}</span>}
      </td>) },
    { key: 'evidence', label: 'الدليل', sort: false, th: 'text-right px-2 py-1.5', cell: r => (
      <td className="px-2 py-1 text-gray-500">
        {r.options.map((o, i) => (
          <div key={i}>{o.label}: {o.from_list ? 'قائمة' : `${o.count}× · ${o.last || ''}`}{o.match === 'partial' ? ' · جزئية' : ''}</div>
        ))}
        {!r.options.length && '—'}
      </td>) },
    { key: 'net_after', label: 'الصافى', type: 'number', th: TH,
      cell: r => <td className="px-2 py-1 text-left font-mono">{fmt(r.net_after)}</td> },
  ])
  if (!data) return busy ? <div className="text-xs text-gray-400 mb-3">جارٍ مطابقة المرضى مع سجل فئات الفوترة…</div> : null
  // nothing to suggest (every unassigned patient has no history) → stay out of the way
  if (!data.groups.length || !((data.counts?.full || 0) + (data.counts?.conflict || 0))) return null

  const chosen = data.rows.filter(r => sel.isSelected(r.prescription_id) && target(r))
  const c = data.counts || {}

  // One assign-rx call per target group, each all-or-nothing (a 409 refuses that whole group). The loop still stops at
  // the first refusal, as before: its group's rows, and any group not reached, stay ticked with the reason under the row.
  const assign = async () => {
    const byGroup = {}
    for (const r of chosen) (byGroup[target(r)] ||= []).push(r.prescription_id)
    setBusy(true); setMsg(null); setFailedBy({})
    const done = []
    const failed = []
    let refused = null
    for (const [gid, ids] of Object.entries(byGroup)) {
      if (refused) { ids.forEach(i => failed.push({ id: i, detail: 'لم يُنفَّذ — توقّف عند خطأ سابق' })); continue }
      try {
        await insuranceApi.assignRxToGroup(Number(gid), ids, [], [])
        done.push(...ids)
      } catch (e) {
        refused = e.response?.data?.error || 'تعذّر التخصيص'
        ids.forEach(i => failed.push({ id: i, detail: refused }))
      }
    }
    const byId = new Map(data.rows.map(r => [r.prescription_id, r]))
    setFailedBy(settleBulk({ done, failed }, { selection: sel, acted, rowOf: id => byId.get(id), doneResult: 'assigned' }))
    if (refused) setMsg(done.length ? `خُصّصت ${done.length} روشتة قبل الخطأ — ${refused}` : refused)
    else setMsg(`خُصّصت ${chosen.length} روشتة على ${Object.keys(byGroup).length} فئة`)
    if (done.length) { load(); onAssigned && onAssigned() }
    setBusy(false)
  }

  return (
    <div className="mb-4 bg-white border border-blue-200 rounded-xl p-3" data-tour="insurance-claim-billing-suggest">
      <div className="flex items-center gap-2 flex-wrap mb-2">
        <span className="font-semibold text-gray-800 text-sm">اقتراحات من سجل المرضى</span>
        {[['full', `مقترح ${c.full || 0}`], ['conflict', `أكثر من فئة ${c.conflict || 0}`], ['none', `بلا سجل ${c.none || 0}`], ['all', 'الكل']].map(([k, l]) => (
          <button key={k} onClick={() => setShow(k)}
            className={`text-xs rounded px-2 py-0.5 border ${show === k ? 'bg-blue-600 text-white border-blue-600' : 'bg-white text-gray-600 border-gray-200'}`}>{l}</button>
        ))}
        <span className="text-[11px] text-gray-400">من المطالبات السابقة لنفس الجهة وقوائم الفصل المرتبطة بفئة فوترة — لا يُحدَّد شىء تلقائياً</span>
        <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
      </div>
      {msg && <div className="mb-2 text-xs text-blue-800 bg-blue-50 rounded px-2 py-1">{msg}</div>}
      <div className="max-h-80 overflow-auto border border-gray-100 rounded">
        <table className="w-full text-xs">
          <thead className="bg-gray-50 text-gray-500 sticky top-0"><tr>{colHeads(co, headerProps)}</tr></thead>
          <tbody className="divide-y divide-gray-100">
            {rows.map(r => (
              <tr key={r.prescription_id} className={`${sel.isSelected(r.prescription_id) ? 'bg-blue-50/50' : ''} ${_FADE(acted.actedOf(r.prescription_id))}`}>{colCells(co, r)}</tr>
            ))}
            {!rows.length && <tr><td colSpan={co.ordered.length} className="px-2 py-6 text-center text-gray-400">لا روشتات فى هذا التصنيف.</td></tr>}
          </tbody>
        </table>
      </div>
      <SelectionBar selection={sel} testId="billing-suggest-bar">
        <button onClick={assign} disabled={busy || !chosen.length} data-tour="insurance-claim-billing-suggest-assign"
          className="px-3 py-1 text-xs rounded bg-blue-600 text-white disabled:opacity-40">تخصيص المحدد لفئته ({chosen.length})</button>
      </SelectionBar>
    </div>
  )
}

// ── «فئات الفوترة» board: category cards on top, one grid of every receipt below ─────
// The grid shows each receipt's current فئة. Moving a receipt out of another فئة is always
// an explicit action (the row's فئة picker, or «انقلها أيضاً» after a bulk add) — never silent.
// Everything reloads from the server after any change, so a deleted فئة's receipts come
// straight back as «غير مخصص».
const _BG_COLORS = ['bg-purple-100 text-purple-800 border-purple-300', 'bg-sky-100 text-sky-800 border-sky-300',
  'bg-emerald-100 text-emerald-800 border-emerald-300', 'bg-amber-100 text-amber-800 border-amber-300',
  'bg-rose-100 text-rose-800 border-rose-300', 'bg-indigo-100 text-indigo-800 border-indigo-300',
  'bg-teal-100 text-teal-800 border-teal-300', 'bg-orange-100 text-orange-800 border-orange-300']
const _BG_KIND = { manual: ['يدوى', 'bg-blue-100 text-blue-700'], sup: ['ملحق', 'bg-green-100 text-green-700'] }
const _BG_EMPTY_FORM = { code: '', name: '', description: '', filter_relative_degree: '', filter_dept_name: '',
  filter_hi_type_code: '', filter_patient_no_prefix: '' }
const _bgKey = (r) => r.key
const _bgIds = (keys) => ({
  p: keys.filter(k => k[0] === 'p').map(k => Number(k.slice(1))),
  m: keys.filter(k => k[0] === 'm').map(k => Number(k.slice(1))),
  s: keys.filter(k => k[0] === 's').map(k => Number(k.slice(1))),
})

function BillingGroupsTab({ claim, claimId, onRefresh }) {
  const { confirm: confirmInline, ui: confirmUi } = useConfirm()
  const [board, setBoard]     = useState(null)
  const [busy, setBusy]       = useState(false)
  const [view, setView]       = useState('unassigned')   // 'unassigned' | 'all' | group id
  const [q, setQ]             = useState('')
  const [msg, setMsg]         = useState(null)            // { text, tone }
  const [conflict, setConflict] = useState(null)          // { group, keys, list } after a 409
  const [form, setForm]       = useState(null)            // null | { ...fields, id? }
  const [exporting, setExporting] = useState(null)
  const [ver, setVer]         = useState(0)              // bumps after every change → the suggestions reload too

  const load = useCallback(async () => {
    try {
      const { data } = await insuranceApi.billingBoard(claimId)
      setBoard(data)
      setView(v => (typeof v === 'number' && !data.groups.some(g => g.id === v)) ? 'unassigned' : v)
    } catch { setMsg({ text: 'تعذّر تحميل فئات الفوترة', tone: 'err' }) }
  }, [claimId])
  useEffect(() => { load() }, [load])

  const changed = async (text) => { await load(); setVer(v => v + 1); onRefresh && onRefresh(); if (text) setMsg({ text, tone: 'ok' }) }
  const errText = (e, fb) => e?.response?.data?.error || e?.response?.data?.detail || fb
  const run = async (fn, fb) => {
    setBusy(true); setMsg(null)
    try { await fn() } catch (e) { setMsg({ text: errText(e, fb), tone: 'err' }) } finally { setBusy(false) }
  }

  const groups = useMemo(() => board?.groups || [], [board])
  const color = useMemo(() => Object.fromEntries(groups.map((g, i) => [g.id, _BG_COLORS[i % _BG_COLORS.length]])), [groups])
  const gName = (id) => groups.find(g => g.id === id)
  const locked = !!board?.locked

  const shown = useMemo(() => {
    let rows = board?.rows || []
    if (view === 'unassigned') rows = rows.filter(r => !r.group_id)
    else if (view !== 'all') rows = rows.filter(r => r.group_id === view)
    const s = q.trim()
    if (s) rows = rows.filter(r => wildcardMatch([r.patient_name, r.docnumber, r.relative_degree], s))
    return rows
  }, [board, view, q])
  const selKey = `${claimId}|${view}|${q}`
  const acted = useActedRows({ rows: shown, getKey: _bgKey, resetKey: selKey })
  const { sorted: rows, headerProps } = useSortableRows(acted.rows, {
    defaultSort: { key: 'sequence', dir: 'asc', type: 'number' },
    getValue: (r, k) => (k === 'group' ? (gName(r.group_id)?.code || '') : r[k]),
  })
  // table UX 2b: the ticks follow the rows shown; changing the card (view) or the search clears them, so a tick can
  // never be sent while hidden. A refused add (409) leaves them ticked under the conflict panel.
  const notActed = useCallback(r => !acted.actedOf(r.key), [acted.actedOf])
  const sel = useRowSelection({ rows, getKey: _bgKey, isSelectable: notActed, resetKey: selKey })
  const kb = useGridKeyboard({ rows, getKey: _bgKey, ...sel.kbProps })
  // the rows that were acted on untick; any other tick (a row picked with the row's own فئة picker) stays as it was
  const untick = (keys) => { const gone = new Set(keys); sel.setOnly([...sel.selected].filter(k => !gone.has(k))) }
  const selRows = (board?.rows || []).filter(r => sel.isSelected(r.key))
  const selNet = selRows.reduce((a, r) => a + Number(r.net_after || 0), 0)

  // ── actions ──
  // `bulk`: the bar / conflict panel (the rows then stay in place, faded, even if the re-read drops them); false = the
  // row's own فئة picker, which acts on that row alone and leaves it as a normal row
  const markActed = (keys, result) => keys.forEach(k => acted.mark(k, result, (board?.rows || []).find(r => r.key === k)))
  const assignTo = (group, keys, move = false, bulk = true) => run(async () => {
    const ids = _bgIds(keys)
    try {
      const { data } = await insuranceApi.assignRxToGroup(group.id, ids.p, ids.m, ids.s, move)
      setConflict(null); untick(keys); if (bulk) markActed(keys, 'assigned')
      await changed(`أُضيف ${data.updated} إلى «${group.name}»`)
    } catch (e) {
      if (e?.response?.status === 409) { setConflict({ group, keys, list: e.response.data.conflicts || [] }); return }
      throw e
    }
  }, 'تعذّر التخصيص')
  const unassignKeys = (keys, bulk = true) => run(async () => {
    const byGroup = {}
    for (const r of (board?.rows || []).filter(x => keys.includes(x.key) && x.group_id)) (byGroup[r.group_id] ||= []).push(r.key)
    let n = 0
    const freed = []
    try {
      for (const [gid, ks] of Object.entries(byGroup)) {
        const ids = _bgIds(ks)
        const { data } = await insuranceApi.unassignRxFromGroup(Number(gid), ids.p, ids.m, ids.s)
        n += data.unassigned
        freed.push(...ks)
      }
    } catch (e) {
      // a group that already went through is done: untick it and show the board as it is now; the rest stay ticked
      if (freed.length) { untick(freed); if (bulk) markActed(freed, 'unassigned'); await changed() }
      throw e
    }
    if (bulk) markActed(freed, 'unassigned')
    untick(keys)   // rows that were in no فئة had nothing to free and untick with the rest, as before
    await changed(`أُلغى تخصيص ${n} — عادت «غير مخصص»`)
  }, 'تعذّر إلغاء التخصيص')
  // the row's فئة picker: choosing another فئة IS the explicit move
  const setRowGroup = (r, gid) => (gid ? assignTo(gName(gid), [r.key], true, false) : unassignKeys([r.key], false))
  const autoAssign = (g) => run(async () => {
    const { data } = await insuranceApi.autoAssignGroup(g.id)
    await changed(data.assigned ? `«${g.name}»: خُصّص تلقائياً ${data.assigned} من غير المخصص` : `«${g.name}»: لا يوجد غير مخصص يطابق قواعد الفئة`)
    setView(g.id)
  }, 'تعذّر التخصيص التلقائى')
  const delGroup = async (g) => {
    const n = (board?.rows || []).filter(r => r.group_id === g.id).length
    if (!await confirmInline(`حذف فئة الفوترة «${g.name}»؟${n ? `\n${n} روشتة ستعود «غير مخصص» ويمكن إضافتها لفئة أخرى.` : ''}`, DANGER_DELETE)) return
    run(async () => { const { data } = await insuranceApi.deleteBillingGroup(g.id); await changed(`حُذفت «${g.name}» — ${data?.freed ?? 0} عادت غير مخصصة`) }, 'تعذّر الحذف')
  }
  const saveForm = () => {
    if (!form.code?.trim() || !form.name?.trim()) { setMsg({ text: 'الكود والاسم مطلوبان', tone: 'err' }); return }
    run(async () => {
      const { id, ...body } = form
      if (id) await insuranceApi.updateBillingGroup(id, body)
      else { const { data } = await insuranceApi.createBillingGroup({ ...body, claim: claimId }); setView(data.id) }
      setForm(null); await changed(id ? 'حُفظت الفئة' : 'أُضيفت الفئة — اختر الروشتات من «غير مخصص» وأضفها لها')
    }, 'تعذّر حفظ الفئة')
  }
  const exportGroup = async (g) => {
    setExporting(g.id)
    try {
      const { data } = await insuranceApi.exportGroup(g.id, 'all')
      const url = URL.createObjectURL(new Blob([data], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }))
      const a = document.createElement('a'); a.href = url; a.download = `مطالبة_${claim?.claim_number || claimId}_${g.code}.xlsx`
      document.body.appendChild(a); a.click(); document.body.removeChild(a)
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch { setMsg({ text: 'فشل التصدير', tone: 'err' }) } finally { setExporting(null) }
  }

  const BTH = 'text-right px-2 py-1.5 whitespace-nowrap'
  const co = useColumnOrder('insurance.claim.billing', [
    { key: 'sel', pinned: true, th: 'px-2 py-1.5 w-6',
      label: <SelectAllBox selection={sel} label="تحديد كل الروشتات الظاهرة" />,
      cell: r => <td className="px-2 py-1 text-center"><input type="checkbox" {...sel.boxProps(r)} aria-label={`تحديد ${r.patient_name || ''}`} /></td> },
    { key: 'sequence', label: 'م', type: 'number', th: BTH,
      cell: r => <td className="px-2 py-1 text-center font-mono text-gray-500">{r.sequence || '—'}</td> },
    { key: 'docnumber', label: 'الإيصال', type: 'number', th: BTH,
      cell: r => <td className="px-2 py-1 font-mono text-gray-500">{r.docnumber || '—'}</td> },
    { key: 'date', label: 'التاريخ', type: 'date', th: BTH,
      cell: r => <td className="px-2 py-1 font-mono text-gray-500 whitespace-nowrap">{r.date || '—'}</td> },
    { key: 'patient_name', label: 'المريض', th: BTH, cell: r => {
      const kind = _BG_KIND[r.kind]
      return <td className="px-2 py-1 text-gray-800">{r.patient_name || '—'}
        {kind && <span className={`mr-1 text-[10px] rounded px-1 ${kind[1]}`}>{kind[0]}</span>}{_chip(acted.actedOf(r.key))}</td>
    } },
    { key: 'relative_degree', label: 'القرابة', th: BTH, cell: r => <td className="px-2 py-1 text-gray-500">{r.relative_degree || ''}</td> },
    { key: 'group', label: 'الفئة', th: BTH, cell: r => {
      const g = gName(r.group_id)
      return (
        <td className="px-2 py-1">
          {locked
            ? (g ? <span className={`border rounded px-1.5 font-mono ${color[g.id]}`}>{g.code}</span> : <span className="text-gray-400">غير مخصص</span>)
            : <select value={r.group_id || ''} disabled={busy} onChange={e => setRowGroup(r, e.target.value ? Number(e.target.value) : null)}
                title={g ? `فى «${g.name}» — اختيار فئة أخرى ينقلها` : 'اختر فئة لإضافتها'}
                className={`border rounded px-1 py-0.5 text-xs ${g ? color[g.id] : 'border-gray-300 text-gray-500'}`}>
                <option value="">— غير مخصص —</option>
                {groups.map(x => <option key={x.id} value={x.id}>{x.code} · {x.name}</option>)}
              </select>}
        </td>)
    } },
    { key: 'net_after', label: 'الصافى', type: 'number', th: BTH,
      cell: r => <td className="px-2 py-1 text-left font-mono">{fmt(r.net_after)}</td> },
  ])

  if (!board) return <div className="p-6 text-sm text-gray-400">جارٍ تحميل فئات الفوترة…</div>
  const T = board.totals
  const inp = 'w-full border border-gray-300 rounded px-2 py-1.5 text-sm'
  const card = (active) => `text-right rounded-xl border p-3 min-w-[170px] transition ${active ? 'ring-2 ring-blue-500 border-blue-400 bg-blue-50/40' : 'border-gray-200 bg-white hover:border-gray-300'}`
  const inOther = selRows.filter(r => r.group_id).length
  const viewLabel = view === 'unassigned' ? 'غير مخصص' : view === 'all' ? 'كل الروشتات' : gName(view)?.name

  return (
    <div className="p-4 space-y-3" data-tour="insurance-claim-billing-board">
      {confirmUi}
      <div className="flex justify-between items-start flex-wrap gap-2">
        <div>
          <h3 className="font-semibold text-gray-700">فئات الفوترة (تقسيم المطالبة)</h3>
          <p className="text-xs text-gray-500 mt-0.5">اختر بطاقة لعرض روشتاتها، حدّد الروشتات ثم أضفها لفئة. الروشتة فى فئة أخرى تظهر بلونها ولا تُنقل إلا بأمر صريح.</p>
        </div>
        {!locked && <Btn data-tour="insurance-claim-billing-new" onClick={() => setForm(form && !form.id ? null : { ..._BG_EMPTY_FORM })} size="md">+ فئة جديدة</Btn>}
      </div>
      {locked && <div className="text-xs rounded border border-amber-300 bg-amber-50 text-amber-800 px-3 py-2">المطالبة مقفلة (مُقدَّمة/مدفوعة) — العرض والتصدير فقط.</div>}

      <BillingGroupSuggestions claimId={claimId} version={ver} onAssigned={() => changed()} />

      {form && (
        <div className="bg-gray-50 border border-gray-200 rounded-lg p-3" data-tour="insurance-claim-billing-form">
          <div className="grid grid-cols-2 md:grid-cols-6 gap-2 mb-2">
            <label className="text-xs text-gray-600">كود الفئة *<input className={inp} value={form.code} onChange={e => setForm({ ...form, code: e.target.value })} placeholder="مثال: 101" /></label>
            <label className="text-xs text-gray-600 md:col-span-2">اسم الفئة *<input className={inp} value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} /></label>
            <label className="text-xs text-gray-600">درجة القرابة
              <select className={inp} value={form.filter_relative_degree} onChange={e => setForm({ ...form, filter_relative_degree: e.target.value })}>
                {['', 'للعضو', 'للزوجة', 'للزوج', 'للأبناء', 'للوالدين'].map(d => <option key={d} value={d}>{d || '— أى —'}</option>)}
              </select></label>
            <label className="text-xs text-gray-600">الإدارة<input className={inp} value={form.filter_dept_name} onChange={e => setForm({ ...form, filter_dept_name: e.target.value })} /></label>
            <label className="text-xs text-gray-600">بادئة رقم المريض<input className={inp} value={form.filter_patient_no_prefix} onChange={e => setForm({ ...form, filter_patient_no_prefix: e.target.value })} /></label>
          </div>
          <div className="flex gap-2 items-center">
            <Btn data-tour="insurance-claim-billing-save" onClick={saveForm} disabled={busy} size="md">{form.id ? 'حفظ التعديل' : 'حفظ الفئة'}</Btn>
            <Btn onClick={() => setForm(null)} variant="secondary" size="md">إلغاء</Btn>
            <span className="text-[11px] text-gray-400">قواعد «تخصيص تلقائى» اختيارية — بدونها يأخذ كل غير المخصص.</span>
          </div>
        </div>
      )}

      {/* category cards */}
      <div className="flex gap-2 overflow-x-auto pb-1" data-tour="insurance-claim-billing-cards">
        <button onClick={() => setView('unassigned')} className={card(view === 'unassigned')}>
          <div className="text-sm font-semibold text-amber-700">غير مخصص</div>
          <div className="text-xs text-gray-500 mt-1">{T.unassigned_count} روشتة</div>
          <div className="font-mono text-sm font-semibold">{fmt(T.unassigned_net)}</div>
        </button>
        {groups.map(g => (
          <div key={g.id} className={card(view === g.id)}>
            <button onClick={() => setView(g.id)} className="w-full text-right">
              <div className="flex items-center gap-1.5">
                <span className={`text-[11px] font-mono font-semibold border rounded px-1.5 ${color[g.id]}`}>{g.code}</span>
                <span className="text-sm font-semibold text-gray-800 truncate max-w-[200px]" title={g.name}>{g.name}</span>
              </div>
              <div className="text-xs text-gray-500 mt-1">{g.row_count} روشتة · إجمالى {fmt(g.gross_before)} · خصم {fmt(g.total_discount)}</div>
              <div className="font-mono text-sm font-semibold">صافى {fmt(g.net_after)}</div>
            </button>
            <div className="flex gap-1 mt-2 text-[11px]">
              {!locked && <button onClick={() => autoAssign(g)} disabled={busy} data-tour="insurance-claim-billing-auto-assign"
                title="يضيف لهذه الفئة غير المخصص فقط (حسب قواعدها إن وُجدت) — لا يأخذ من فئة أخرى"
                className="px-2 py-0.5 rounded border border-gray-300 bg-white hover:bg-gray-50">تلقائى</button>}
              <button onClick={() => exportGroup(g)} disabled={exporting === g.id} data-tour="insurance-claim-billing-export"
                className="px-2 py-0.5 rounded border border-green-300 text-green-700 bg-white hover:bg-green-50">{exporting === g.id ? '…' : 'تصدير'}</button>
              {!locked && <button onClick={() => setForm({ ..._BG_EMPTY_FORM, ...g })} className="px-2 py-0.5 rounded border border-gray-300 bg-white hover:bg-gray-50">تعديل</button>}
              {!locked && <button onClick={() => delGroup(g)} data-tour="insurance-claim-billing-delete"
                className="px-2 py-0.5 rounded border border-red-200 text-red-600 bg-white hover:bg-red-50">حذف</button>}
            </div>
          </div>
        ))}
        <button onClick={() => setView('all')} className={card(view === 'all')}>
          <div className="text-sm font-semibold text-gray-700">الكل</div>
          <div className="text-xs text-gray-500 mt-1">{T.rows} روشتة</div>
          <div className="font-mono text-sm font-semibold">{fmt(T.net)}</div>
        </button>
      </div>
      <div className={`text-xs ${T.balanced ? 'text-gray-500' : 'text-red-600 font-semibold'}`}>
        مجموع الفئات {fmt(T.groups_net)} + غير مخصص {fmt(T.unassigned_net)} = {fmt(T.groups_net + T.unassigned_net)} {T.balanced ? '✓' : '≠'} روشتات المطالبة {fmt(T.net)}
        {T.excluded_count > 0 && <span className="text-gray-400"> · {T.excluded_count} مستبعدة خارج الفئات</span>}
      </div>

      {msg && <div className={`text-xs rounded px-3 py-2 ${msg.tone === 'err' ? 'bg-red-50 text-red-700 border border-red-200' : 'bg-blue-50 text-blue-800 border border-blue-200'}`}>{msg.text}</div>}
      {conflict && (
        <div className="text-xs rounded border border-amber-300 bg-amber-50 px-3 py-2 space-y-1.5" data-tour="insurance-claim-billing-conflict">
          <div className="font-semibold text-amber-900">{conflict.list.length} من المحدد فى فئة أخرى بالفعل:</div>
          <div className="text-amber-800">{conflict.list.slice(0, 8).map(c => `${c.patient_name} (#${c.docnumber}) ← ${c.group}`).join('، ')}{conflict.list.length > 8 ? '…' : ''}</div>
          <div className="flex gap-2">
            <button onClick={() => assignTo(conflict.group, conflict.keys, true)} disabled={busy} className="px-2.5 py-1 rounded bg-amber-600 text-white">انقلها أيضاً إلى «{conflict.group.name}»</button>
            {conflict.keys.length > conflict.list.length && (
              <button onClick={() => { const other = new Set(conflict.list.map(c => c.key)); assignTo(conflict.group, conflict.keys.filter(k => !other.has(k))) }}
                disabled={busy} className="px-2.5 py-1 rounded border border-gray-300 bg-white">أضف غير المخصص فقط ({conflict.keys.length - conflict.list.length})</button>
            )}
            <button onClick={() => setConflict(null)} className="px-2.5 py-1 rounded border border-gray-300 bg-white">إلغاء</button>
          </div>
        </div>
      )}

      {/* bulk bar + grid */}
      <div className="flex items-center gap-2 flex-wrap">
        <span className="text-sm font-semibold text-gray-700">{viewLabel}</span>
        <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
        <input value={q} onChange={e => setQ(e.target.value)} placeholder="بحث بالاسم أو الإيصال… (* و % بدائل)"
          className="border border-gray-300 rounded px-2 py-1 text-xs w-56" />
        {!groups.length && <span className="text-xs text-gray-400">أنشئ فئة أولاً بـ «+ فئة جديدة».</span>}
      </div>
      <div {...kb.containerProps} className="max-h-[60vh] overflow-auto border border-gray-200 rounded-lg bg-white" data-tour="insurance-claim-billing-grid">
        <table className="w-full text-xs">
          <thead className="bg-gray-50 text-gray-500 sticky top-0 z-10"><tr>{colHeads(co, headerProps)}</tr></thead>
          <tbody className="divide-y divide-gray-100">
            {rows.map(r => {
              const rp = kb.rowProps(r)
              return (
                <tr key={r.key} {...rp} className={`${sel.isSelected(r.key) ? 'bg-blue-50/60' : 'hover:bg-gray-50'} ${_FADE(acted.actedOf(r.key))} ${rp.className}`}>{colCells(co, r)}</tr>
              )
            })}
            {!rows.length && <tr><td colSpan={co.ordered.length} className="px-2 py-8 text-center text-gray-400">
              {view === 'unassigned' ? 'كل الروشتات مخصصة ✓' : 'لا روشتات هنا.'}</td></tr>}
          </tbody>
        </table>
      </div>
      <SelectionBar selection={sel} testId="billing-board-bar">
        {!locked && (
          <span className="flex items-center gap-1 flex-wrap text-xs bg-blue-50 border border-blue-200 rounded px-2 py-1" data-tour="insurance-claim-billing-bulk">
            {fmt(selNet)}{inOther > 0 && <span className="text-amber-700"> ({inOther} فى فئة)</span>} — أضف إلى:
            {groups.map(g => (
              <button key={g.id} onClick={() => assignTo(g, [...sel.selected])} disabled={busy}
                className={`px-2 py-0.5 rounded border font-mono ${color[g.id]}`} title={g.name}>{g.code}</button>
            ))}
            {inOther > 0 && <button onClick={() => unassignKeys([...sel.selected])} disabled={busy}
              className="px-2 py-0.5 rounded border border-gray-300 bg-white">إلغاء التخصيص</button>}
          </span>
        )}
      </SelectionBar>
    </div>
  )
}

// ── Main Page ──────────────────────────────────────────────────────────────────
export default function InsuranceClaimDetailPage() {
  const toast = useToast()
  const { confirm: confirmInline, ask, ui: confirmUi } = useConfirm()
  const { id }   = useParams()
  const navigate = useNavigate()
  const [claim, setClaim]   = useState(null)
  const [loading, setLoading] = useState(true)
  const [tab, setTab]       = useState('prescriptions')
  useHelpTab(tab)
  // «فتح ↗» from the claims list's receipt search lands here as ?rx=<receipt no.> → pre-filter الروشتات
  const [searchParams] = useSearchParams()
  const [rxFilter, setRxFilter] = useState(() => (searchParams.get('rx') || '').trim())
  const [rxSort, setRxSort] = useState(null)   // shared sort state (null = sequence order)
  const [nameFilterMode, setNameFilterMode] = useState('')   // '' | 'complete' | 'spelling'
  const [rxFailed, setRxFailed] = useState({})               // rx id → why the last bulk exclude left it ticked
  const [bulkBusy, setBulkBusy] = useState(false)
  const [showWizard, setShowWizard] = useState(false)
  const [showResync, setShowResync] = useState(false)
  // Item-name search across prescriptions (backend lookup — lines aren't in the payload)
  const [itemMatchIds, setItemMatchIds]   = useState(null)   // Set of rx ids, or null
  const [itemMatchInfo, setItemMatchInfo] = useState([])
  // Name-completion/spelling suggestions per prescription (for the grid markers)
  const [nameSug, setNameSug] = useState({})   // rx_id → {type, suggestion, ...}

  const loadNameSug = useCallback(() => {
    insuranceApi.nameSuggestions(id)
      .then(r => {
        const m = {}
        for (const row of (r.data.rows || [])) m[row.rx_id] = row
        setNameSug(m)
      })
      .catch(() => setNameSug({}))
  }, [id])

  const load = useCallback(async () => {
    const { data } = await insuranceApi.claimDetail(id)
    setClaim(data)
    setLoading(false)
    loadNameSug()
    return data
  }, [id, loadNameSug])

  useEffect(() => { load() }, [load])

  useEffect(() => {
    const q = rxFilter.trim()
    if (q.length < 2) { setItemMatchIds(null); setItemMatchInfo([]); return }
    let cancelled = false
    const t = setTimeout(() => {
      insuranceApi.prescriptionsByItem(id, q)
        .then(r => { if (!cancelled) {
          setItemMatchIds(new Set(r.data.prescription_ids || []))
          setItemMatchInfo(r.data.matched_items || [])
        } })
        .catch(() => { if (!cancelled) { setItemMatchIds(null); setItemMatchInfo([]) } })
    }, 300)
    return () => { cancelled = true; clearTimeout(t) }
  }, [rxFilter, id])

  // «تعديل نشط»: any temporary receipt line-edit still shown on our documents (overlay_active)
  const [lineEditActive, setLineEditActive] = useState({ line: 0, date: 0 })
  const [dateOverlays, setDateOverlays] = useState({})   // "docno|branch" -> effective date (display only)
  useEffect(() => {
    const refresh = () => Promise.all([
      insuranceApi.lineEditRuns(id).then(r => r.data || []).catch(() => []),
      insuranceApi.dateEditRuns(id).then(r => r.data || []).catch(() => []),
    ]).then(([le, de]) => {
      const dOn = de.filter(_overlayOn)
      setLineEditActive({ line: le.filter(_overlayOn).length, date: dOn.length })
      setDateOverlays(Object.fromEntries(dOn.map(r => [`${r.docnumber}|${r.branch}`, r.new_date])))
    })
    refresh()
    window.addEventListener(LINE_EDIT_CHANGED, refresh)
    return () => window.removeEventListener(LINE_EDIT_CHANGED, refresh)
  }, [id])

  const rxCo = useColumnOrder('insurance.claim.prescriptions', RX_COLS)
  const rxOrder = rxCo.ordered.map(c => c.key)

  // الروشتات as shown (client search / name filter, then sort). Table UX 2b: the ticks follow this list, so a
  // search or filter that hides a ticked row drops its tick and nothing hidden reaches «استثناء المحدد».
  const filteredRx = useMemo(() => (claim?.prescriptions || []).filter(rx =>
    (!rxFilter ||
      wildcardMatch(rx.patient_name, rxFilter) ||
      rx.softech_docnumber?.includes(rxFilter) ||
      (itemMatchIds && itemMatchIds.has(rx.id)))
    && (!nameFilterMode || nameSug[rx.id]?.type === nameFilterMode)
  ), [claim, rxFilter, itemMatchIds, nameFilterMode, nameSug])
  const rxEffSort = rxSort || RX_DEFAULT_SORT
  const sortedRx = useMemo(() => sortRows(filteredRx, rxEffSort, rxSortVal), [filteredRx, rxEffSort])
  const rxSel = useRowSelection({ rows: sortedRx, getKey: _rxKey, isSelectable: _NOT_EXCLUDED,
    resetKey: `${id}|${rxFilter}|${nameFilterMode}` })

  if (loading) return <div className="p-8 text-center text-gray-400">جارٍ التحميل...</div>
  if (!claim)  return <div className="p-8 text-center text-red-500">المطالبة غير موجودة</div>

  const tabs = [
    { id: 'prescriptions', label: `الروشتات (${claim.final_rx_count})` },
    { id: 'items',         label: 'أصناف المطالبة' },
    { id: 'billing',       label: `فئات الفوترة (${claim.billing_groups?.length || 0})` },
    { id: 'supplements',   label: `الملاحق (${claim.supplements?.length || 0})` },
    { id: 'manual',        label: `إضافة يدوية (${(claim.manual_rx?.length || 0) + (claim.prescriptions?.filter(p => p.is_manual).length || 0)})` },
    { id: 'payments',      label: 'التحصيل' },
    { id: 'pivot',         label: 'تحليل البيانات' },
    { id: 'separation',    label: 'فصل الأسماء' },
    { id: 'name_review',   label: 'مراجعة الأسماء' },
    { id: 'discrepancy',   label: 'فحص الفروقات' },
    { id: 'revision',      label: 'مراجعة الفروق' },
    { id: 'softech_reprice', label: 'تعديلات سوفتك' },
    { id: 'readiness',     label: 'الجاهزية للإصدار' },
    { id: 'activity',      label: 'سجل النشاط' },
  ]

  // name-suggestion counts (for the grid banner + optional filter)
  const completeCount = Object.values(nameSug).filter(s => s.type === 'complete').length
  const spellingCount = Object.values(nameSug).filter(s => s.type === 'spelling').length

  const filteredManual = (claim.manual_rx || []).filter(m =>
    !nameFilterMode && (
      !rxFilter ||
      wildcardMatch(m.patient_name, rxFilter) ||
      m.softech_docnumber?.includes(rxFilter))
  )

  // ── Sortable الروشتات grid (real + manual share these field names; shared sortCompare helpers) ──
  const sortedManual = sortRows(filteredManual, rxEffSort, rxSortVal)
  const rxHead = (key, type = 'text') => {
    const active = rxEffSort.key === key
    return { active, dir: active ? rxEffSort.dir : undefined, ariaSort: ariaSortOf(active, rxEffSort.dir),
             onSort: () => setRxSort(nextSort(rxSort, key, type, RX_DEFAULT_SORT)) }
  }

  // ── bulk exclude (prescriptions only) — table UX 2b ──────────────────────────
  // bulk-exclude answers with counts only ({excluded, claim_net_after}), so the claim is read again: a ticked
  // prescription is done only if the fresh claim lists it as excluded; the rest stay ticked with «لم يُستبعد».
  const bulkExcludeSelected = async () => {
    const ids = [...rxSel.selected]
    if (!ids.length) return
    const reason = await ask(`سبب استثناء ${ids.length} روشتة (اختيارى):`, { confirmLabel: 'التالي' })
    if (reason === null) return
    if (!await confirmInline(`استثناء ${ids.length} روشتة من المطالبة؟ (يمكن إعادة إدراجها لاحقاً)`)) return
    setBulkBusy(true); setRxFailed({})
    try {
      await insuranceApi.bulkExclude(id, ids, reason || 'استبعاد جماعى')
    } catch (e) {
      toast.error(e?.response?.data?.error || 'تعذّر الاستبعاد الجماعى')
      setBulkBusy(false)
      return
    }
    let fresh = null
    try { fresh = await load() } catch { fresh = null }
    const out = fresh ? _excludedIn(fresh).rx : null
    const result = out
      ? { done: ids.filter(i => out.has(i)), failed: ids.filter(i => !out.has(i)).map(i => ({ id: i, detail: _NOT_EXCLUDED_WHY })) }
      : { done: [], failed: ids.map(i => ({ id: i, detail: _READ_FAILED })) }
    setRxFailed(settleBulk(result, { selection: rxSel }))
    setBulkBusy(false)
  }
  const discPcts = {
    local:    claim.applied_local_disc_pct,
    imported: claim.applied_imported_disc_pct,
    tarsia:   claim.applied_tarsia_disc_pct,
  }

  return (
    <div className="min-h-screen bg-gray-50" dir="rtl">
      {confirmUi}
      {/* Header */}
      <div className="bg-white border-b border-gray-200 px-6 py-4">
        <div className="flex items-center gap-3 mb-2">
          <button onClick={() => navigate('/insurance')} className="text-blue-600 text-sm hover:underline">
            ← مطالبات التأمين
          </button>
          <span className="text-gray-300">/</span>
          <span className="font-mono text-sm text-gray-700">{claim.claim_number}</span>
        </div>
        <div className="flex justify-between items-start">
          <div>
            <h1 className="text-xl font-bold text-gray-900">{claim.client_name} — {claim.subclient_name}</h1>
            <p className="text-sm text-gray-500 mt-0.5">
              {claim.period_from} إلى {claim.period_to}
            </p>
            <ClaimFiscalStatus claimId={claim.id} />
          </div>
          <div className="flex gap-2 items-center">
            {claim.is_locked && (
              <span className="px-2 py-1 bg-gray-200 text-gray-600 text-xs rounded">🔒 مقفلة</span>
            )}
            {!claim.is_locked && (
              <button data-tour="insurance-claim-resync"
                onClick={() => setShowResync(true)}
                title="جلب تعديلات سوفتك الجديدة (إضافة/حذف/تغيير) دون المساس بالتعديلات المحلية"
                className="px-4 py-2 bg-amber-500 text-white text-sm rounded hover:bg-amber-600">
                🔄 مزامنة سوفتك
              </button>
            )}
            <button data-tour="insurance-claim-issue"
              onClick={() => setShowWizard(true)}
              className="px-4 py-2 bg-blue-600 text-white text-sm rounded hover:bg-blue-700">
              إصدار المطالبة
            </button>
            <button data-tour="insurance-claim-print"
              onClick={() => navigate(`/insurance/claims/${id}/print`)}
              className="px-4 py-2 bg-green-600 text-white text-sm rounded hover:bg-green-700">
              طباعة / تصدير
            </button>
          </div>
        </div>

        {/* KPI strip */}
        <div className="flex gap-6 mt-4 pt-4 border-t border-gray-100" data-tour="insurance-claim-kpis">
          {[
            { label: 'عدد الروشتات', value: claim.final_rx_count },
            { label: 'محلى', value: fmt(claim.final_local_before) },
            { label: 'مستورد', value: fmt(claim.final_imported_before) },
            { label: 'الإجمالى', value: fmt(claim.final_gross_before) },
            { label: 'الخصم', value: fmt(claim.final_total_discount), cls: 'text-red-600' },
            { label: 'الصافى', value: fmt(claim.final_net_after), cls: 'text-gray-900 font-bold text-lg' },
          ].map(k => (
            <div key={k.label}>
              <p className="text-xs text-gray-500">{k.label}</p>
              <p className={`font-mono mt-0.5 ${k.cls || 'text-gray-700'}`}>{k.value}</p>
            </div>
          ))}
          <div>
            <p className="text-xs text-gray-500">نسب الخصم</p>
            <p className="text-xs text-gray-600 mt-0.5">
              محلى {claim.applied_local_disc_pct}% | مستورد {claim.applied_imported_disc_pct}% | ترسية {claim.applied_tarsia_disc_pct}%
            </p>
          </div>
        </div>
      </div>

      {(lineEditActive.line + lineEditActive.date) > 0 && (
        <div className="bg-amber-50 border-b border-amber-300 px-6 py-1.5 text-xs text-amber-800 flex items-center gap-2" dir="rtl">
          <span data-tour="insurance-claim-lineedit-active-badge"
            className="px-2 py-0.5 rounded-full bg-amber-500 text-white font-semibold">✎ تعديل نشط</span>
          <span>{[lineEditActive.line > 0 && `${lineEditActive.line} إيصال ببنود مُعدَّلة مؤقتاً`,
                  lineEditActive.date > 0 && `${lineEditActive.date} إيصال بتاريخ مُعدَّل مؤقتاً`]
                  .filter(Boolean).join(' · ')} — مستنداتنا تطبع بالتعديل حتى الاسترجاع.</span>
          <button onClick={() => setTab('softech_reprice')} className="text-blue-600 hover:underline"
            data-tour="insurance-claim-lineedit-active-open">عرض فى «تعديلات سوفتك»</button>
        </div>
      )}

      {/* Tabs */}
      <div className="bg-white border-b border-gray-200 px-6">
        <div className="flex gap-1" data-tour="insurance-claim-tabs">
          {tabs.map(t => (
            <button key={t.id} onClick={() => setTab(t.id)}
              className={`px-4 py-3 text-sm font-medium border-b-2 transition-colors ${
                tab === t.id
                  ? 'border-blue-600 text-blue-700'
                  : 'border-transparent text-gray-500 hover:text-gray-700'
              }`}>
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {/* Tab content */}
      {tab === 'prescriptions' && (
        <div className="px-6 py-4">
          <div className="mb-3 flex gap-3 items-center">
            <input data-tour="insurance-claim-rx-search"
              className="border border-gray-300 rounded px-3 py-1.5 text-sm w-72"
              placeholder="بحث باسم المريض أو رقم الفاتورة أو اسم الصنف..."
              value={rxFilter}
              onChange={e => setRxFilter(e.target.value)}
            />
            <span className="text-sm text-gray-500">{filteredRx.length + filteredManual.length} روشتة</span>
            {filteredManual.length > 0 && (
              <span className="text-xs bg-blue-100 text-blue-700 rounded px-2 py-0.5">
                منها {filteredManual.length} يدوية
              </span>
            )}
            <ColumnOrderReset isCustom={rxCo.isCustom} reset={rxCo.reset} />
            {itemMatchIds && itemMatchInfo.length > 0 && (
              <span className="text-xs bg-emerald-100 text-emerald-700 rounded px-2 py-0.5"
                title={itemMatchInfo.map(m => `${m.code} — ${m.name}`).join('\n')}>
                🔎 صنف: {itemMatchIds.size} روشتة تحتوي «{itemMatchInfo[0].name}»
                {itemMatchInfo.length > 1 ? ` +${itemMatchInfo.length - 1}` : ''}
              </span>
            )}
          </div>

          {/* Name-completion hint banner — high-visibility, filterable */}
          {(completeCount > 0 || spellingCount > 0) && (
            <div className="mb-3 flex items-center gap-2 flex-wrap bg-emerald-50 border border-emerald-200 rounded-lg px-3 py-2">
              <span className="text-sm">🟢</span>
              {completeCount > 0 && (
                <button data-tour="insurance-claim-rx-complete-filter" onClick={() => setNameFilterMode(m => m === 'complete' ? '' : 'complete')}
                  className={`text-xs font-semibold rounded px-2.5 py-1 border ${nameFilterMode === 'complete'
                    ? 'bg-emerald-600 text-white border-emerald-600'
                    : 'bg-white text-emerald-700 border-emerald-300 hover:bg-emerald-100'}`}>
                  ⇢ {completeCount} اسم يمكن إكمالها رباعياً {nameFilterMode === 'complete' ? '(عرض الكل)' : '(عرضها فقط)'}
                </button>
              )}
              {spellingCount > 0 && (
                <button data-tour="insurance-claim-rx-spelling-filter" onClick={() => setNameFilterMode(m => m === 'spelling' ? '' : 'spelling')}
                  className={`text-xs font-semibold rounded px-2.5 py-1 border ${nameFilterMode === 'spelling'
                    ? 'bg-sky-600 text-white border-sky-600'
                    : 'bg-white text-sky-700 border-sky-300 hover:bg-sky-100'}`}>
                  ✎ {spellingCount} تصحيح إملائى {nameFilterMode === 'spelling' ? '(عرض الكل)' : '(عرضها فقط)'}
                </button>
              )}
              <span className="text-[11px] text-emerald-800">
                اضغط الاقتراح بجوار الاسم لتطبيقه (قابل للتراجع)، أو راجعها دفعة واحدة من
              </span>
              <button onClick={() => setTab('name_review')}
                className="text-[11px] font-semibold text-emerald-700 underline hover:text-emerald-900">
                تبويب «مراجعة الأسماء»
              </button>
            </div>
          )}
          <div className="bg-white rounded-xl border border-gray-200 overflow-hidden" data-tour="insurance-claim-rx-table">
            <div className="overflow-y-auto overflow-x-auto" style={{ maxHeight: 'calc(100vh - 300px)' }}>
              <table className="w-full text-sm">
                <thead className="bg-gray-50 border-b border-gray-200 sticky top-0 z-10">
                  <tr>
                    {rxCo.ordered.map(c => c.key === 'sel' ? (
                      <th key="sel" data-col="sel" className="px-2 py-2 w-8 text-center">
                        <SelectAllBox selection={rxSel} label="تحديد كل الروشتات الظاهرة" />
                      </th>
                    ) : c.pinned ? <th key={c.key} data-col={c.key} className="px-3 py-2"></th> : (
                      <SortTh key={c.key} {...rxHead(c.key, c.type)} colProps={rxCo.colProps(c.key)} dropTarget={rxCo.dropTarget}
                        className={`px-3 py-2 text-xs font-semibold whitespace-nowrap ${
                          c.align === 'left' ? 'text-left' : c.align === 'center' ? 'text-center' : 'text-right'
                        } text-gray-500`}>{c.label}</SortTh>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {sortedRx.map(rx => (
                    <RxRow key={rx.id} rx={rx} claimId={id} discPcts={discPcts} onRefresh={load} sug={nameSug[rx.id]}
                      overlayDate={dateOverlays[`${rx.softech_docnumber}|${rx.softech_branchcode}`]}
                      boxProps={rxSel.boxProps(rx)} failNote={_failOf(rxFailed, rx.id, rxSel.isSelected(rx.id))} order={rxOrder} />
                  ))}
                  {sortedManual.map(m => (
                    <ManualRxRow key={`m${m.id}`} mrx={m} claimId={id} onRefresh={load} onManage={() => setTab('manual')} order={rxOrder} />
                  ))}
                </tbody>
              </table>
            </div>
            <SelectionBar selection={rxSel}>
              <button onClick={bulkExcludeSelected} disabled={bulkBusy} data-tour="insurance-claim-rx-bulk-exclude"
                className="text-xs px-3 py-1 rounded bg-red-600 text-white hover:bg-red-700 disabled:opacity-50">
                {bulkBusy ? '…' : `استثناء المحدد (${rxSel.count})`}
              </button>
            </SelectionBar>
          </div>
        </div>
      )}

      {tab === 'items' && (
        <ClaimItemsTab claimId={id} claim={claim} onRefresh={load} />
      )}

      {tab === 'billing' && (
        <BillingGroupsTab claim={claim} claimId={id} onRefresh={load} />
      )}

      {tab === 'supplements' && (
        <SupplementsTab claimId={id} claim={claim} onRefresh={load} />
      )}

      {tab === 'manual' && (
        <ManualRxTab claimId={id} claim={claim} onRefresh={load} />
      )}

      {tab === 'payments' && (
        <PaymentsTab claim={claim} onRefresh={load} />
      )}

      {tab === 'pivot' && (
        <PivotTab claimId={id} />
      )}

      {tab === 'discrepancy' && (
        <DiscrepancyTab claimId={id} claim={claim} onRefresh={load} />
      )}

      {tab === 'revision' && (
        <RevisionTab claimId={id} />
      )}

      {tab === 'separation' && (
        <SeparationTab claimId={id} onRefresh={load} />
      )}

      {tab === 'name_review' && (
        <NameReviewTab claimId={id} onRefresh={load} />
      )}

      {tab === 'softech_reprice' && (
        <SoftechRepriceTab claimId={id} claim={claim} />
      )}

      {tab === 'readiness' && (
        <ReadinessTab claimId={id} />
      )}

      {tab === 'activity' && (
        <ActivityTab claimId={id} />
      )}

      {showWizard && (
        <IssuanceWizard claim={claim} onClose={() => setShowWizard(false)} onRefresh={load} />
      )}
      {showResync && (
        <ResyncModal claimId={id} claim={claim} onClose={() => setShowResync(false)} onRefresh={load} />
      )}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════════
// RE-SYNC MODAL — surgical import of SOFTECH delta (new / removed / changed)
// ═══════════════════════════════════════════════════════════════════════════════
function ResyncModal({ claimId, claim, onClose, onRefresh }) {
  const { confirm: confirmInline, ui: confirmUi } = useConfirm()
  const [pv, setPv]       = useState(null)
  const [loading, setLoading] = useState(false)
  const [err, setErr]     = useState(null)
  // table UX 2b: not row selection — a modal's one-off approve list (changed Rx to re-freeze), not a list of ticked rows
  const [approved, setApproved] = useState(new Set())   // changed rx_ids to re-freeze
  const [busy, setBusy]   = useState(false)
  const [done, setDone]   = useState(null)
  const [runs, setRuns]   = useState([])
  const [motalbaNo, setMotalbaNo] = useState(claim?.softech_motalba_no || '')

  const loadRuns = () => insuranceApi.resyncRuns(claimId).then(r => setRuns(r.data)).catch(() => {})

  const runPreview = (mno) => {
    if (!mno) { setErr('أدخل رقم مطالبة سوفتك لجلب بياناتها.'); return }
    setLoading(true); setErr(null); setPv(null)
    insuranceApi.resyncPreview(claimId, mno)
      .then(r => setPv(r.data))
      .catch(e => setErr(e.response?.data?.error || 'تعذّرت المزامنة'))
      .finally(() => setLoading(false))
  }

  useEffect(() => {
    loadRuns()
    if (claim?.softech_motalba_no) runPreview(claim.softech_motalba_no)
  }, [claimId])   // eslint-disable-line

  const revertRun = async (runId) => {
    if (!await confirmInline('التراجع عن هذه المزامنة؟ ستُحذف الروشتات المُضافة، ويُلغى استثناء المحذوفة، وتُستعاد الروشتات المُعاد تجميدها.')) return
    setBusy(true); setErr(null)
    try {
      await insuranceApi.resyncRevert(claimId, runId)
      loadRuns(); onRefresh && onRefresh()
    } catch (e) {
      setErr(e.response?.data?.error || 'تعذّر التراجع')
    } finally { setBusy(false) }
  }

  const toggle = (id) => setApproved(s => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n })

  const apply = async () => {
    if (!await confirmInline('تطبيق المزامنة؟ ستُضاف الروشتات الجديدة، وتُستثنى المحذوفة، وتُعاد الروشتات المتغيّرة المحددة فقط. التعديلات المحلية الأخرى لن تُمس.')) return
    setBusy(true); setErr(null)
    try {
      const { data } = await insuranceApi.resyncApply(claimId, { confirm: true, approved_change_ids: [...approved], motalba_no: motalbaNo || undefined })
      setDone(data); onRefresh && onRefresh()
    } catch (e) {
      setErr(e.response?.data?.error || 'تعذّر التطبيق')
    } finally { setBusy(false) }
  }

  const c = pv?.counts
  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4" onClick={onClose}>
      {confirmUi}
      <div className="bg-white rounded-xl w-full max-w-3xl max-h-[85vh] overflow-hidden flex flex-col" onClick={e => e.stopPropagation()}>
        <div className="px-5 py-3 border-b border-gray-200 flex items-center justify-between">
          <h3 className="font-bold text-gray-800">🔄 مزامنة تعديلات سوفتك {pv?.motalba_no ? `— مطالبة ${pv.motalba_no}` : ''}</h3>
          <button onClick={onClose} className="text-gray-400 hover:text-gray-600 text-xl">×</button>
        </div>
        <div className="p-5 overflow-y-auto">
          {/* motalba number — editable when the claim has none stored, or to override */}
          {!done && (
            <div className="flex items-end gap-2 mb-3 flex-wrap">
              <label className="text-xs text-gray-600">رقم مطالبة سوفتك
                <input className="block mt-0.5 border border-gray-300 rounded px-3 py-1.5 text-sm w-36"
                  value={motalbaNo} onChange={e => setMotalbaNo(e.target.value)}
                  placeholder="مثال: 82" onKeyDown={e => e.key === 'Enter' && runPreview(motalbaNo.trim())} />
              </label>
              <button data-tour="insurance-claim-resync-preview" onClick={() => runPreview(motalbaNo.trim())} disabled={loading || !motalbaNo.trim()}
                className="px-3 py-1.5 bg-gray-800 text-white text-sm rounded disabled:opacity-50">جلب ومقارنة</button>
              {!claim?.softech_motalba_no && (
                <span className="text-[11px] text-amber-600">هذه المطالبة ليس لها رقم مطالبة سوفتك محفوظ — أدخله ليُحفظ عند التطبيق.</span>
              )}
            </div>
          )}
          {loading && <div className="text-sm text-gray-400 py-8 text-center">جارٍ مقارنة الحالة الحالية فى سوفتك…</div>}
          {err && <div className="text-sm text-red-600 bg-red-50 border border-red-200 rounded p-3 mb-3">{err}</div>}
          {done && (
            <div className="text-sm text-green-700 bg-green-50 border border-green-200 rounded p-3 mb-3">
              ✓ تمت المزامنة: أُضيفت {done.added} · استُثنيت {done.removed} · أُعيد تجميد {done.changed}.
              {done.reprice_flags?.length > 0 && (
                <div className="mt-1 text-amber-700">
                  ⚠️ روشتات محذوفة لها تعديل سعر مُطبَّق — راجع استرجاع السعر من «تعديلات سوفتك»:
                  {done.reprice_flags.map(f => ` #${f.docnumber}`).join('،')}
                </div>
              )}
            </div>
          )}
          {pv && !done && (
            <>
              <div className="flex gap-2 flex-wrap mb-4 text-xs">
                <span className="rounded px-2 py-1 bg-emerald-100 text-emerald-800">جديدة {c.new}</span>
                <span className="rounded px-2 py-1 bg-red-100 text-red-700">محذوفة {c.removed}</span>
                <span className="rounded px-2 py-1 bg-amber-100 text-amber-800">متغيّرة {c.changed}</span>
                <span className="rounded px-2 py-1 bg-gray-100 text-gray-600">بدون تغيير {c.unchanged}</span>
                <span className="rounded px-2 py-1 bg-blue-100 text-blue-700" title="إضافات يدوية من مطالبات أخرى — لن تُمس">محمية (يدوية) {c.protected_manual}</span>
                {c.ambiguous_legacy > 0 && (
                  <span className="rounded px-2 py-1 bg-gray-100 text-gray-700" title="روشتات قديمة بدون نوع مستند ورقمها موجود أكتر من مرة فى نفس الفرع — مش هتتمس، راجعها يدوياً">غير محسومة {c.ambiguous_legacy}</span>
                )}
              </div>
              {c.new + c.removed + c.changed === 0 && (
                <div className="text-sm text-gray-500 bg-gray-50 border border-gray-200 rounded p-4 text-center">
                  ✓ لا توجد تعديلات جديدة فى سوفتك — كل شىء متطابق.
                </div>
              )}
              {c.new > 0 && (
                <Section title={`روشتات جديدة (${c.new}) — ستُضاف`}>
                  {pv.new.map(x => (
                    <div key={x.docnumber} className="text-xs flex justify-between border-b border-gray-100 py-1">
                      <span><span className="font-mono">#{x.docnumber}</span> · فرع {x.branch} · {x.date}</span>
                      <span className="font-mono text-gray-600">{fmt(x.net)}</span>
                    </div>
                  ))}
                </Section>
              )}
              {c.removed > 0 && (
                <Section title={`روشتات محذوفة من سوفتك (${c.removed}) — ستُستثنى (قابل للتراجع)`}>
                  {pv.removed.map(x => (
                    <div key={x.docnumber} className="text-xs flex justify-between border-b border-gray-100 py-1">
                      <span><span className="font-mono">#{x.docnumber}</span> · {x.patient}
                        {x.has_reprice && <span className="text-amber-700"> · ⚠️ لها تعديل سعر — راجع الاسترجاع</span>}
                        {x.already_excluded && <span className="text-gray-400"> · مستثناة بالفعل</span>}
                      </span>
                      <span className="font-mono text-gray-600">{fmt(x.net)}</span>
                    </div>
                  ))}
                </Section>
              )}
              {c.changed > 0 && (
                <Section title={`روشتات تغيّرت فى سوفتك (${c.changed}) — حدد ما تريد إعادة تجميده`}>
                  <p className="text-[11px] text-gray-500 mb-1">إعادة التجميد تعتمد بيانات سوفتك الحالية وتلغى التعديلات المحلية على هذه الروشتة فقط.</p>
                  {pv.changed.map(x => (
                    <label key={x.rx_id} className="text-xs flex items-center gap-2 border-b border-gray-100 py-1 cursor-pointer">
                      <input type="checkbox" checked={approved.has(x.rx_id)} onChange={() => toggle(x.rx_id)} />
                      <span className="flex-1"><span className="font-mono">#{x.docnumber}</span> · {x.patient}</span>
                      <span className="font-mono text-gray-500">صافينا {fmt(x.our_net)} {fa()} سوفتك {fmt(x.softech_net)}
                        <span className={x.diff >= 0 ? 'text-emerald-600' : 'text-red-600'}> ({x.diff >= 0 ? '+' : ''}{fmt(x.diff)})</span>
                      </span>
                    </label>
                  ))}
                </Section>
              )}
            </>
          )}

          {/* Previous re-sync runs — revert */}
          {runs.length > 0 && (
            <div className="mt-4 border-t border-gray-200 pt-3">
              <div className="text-xs font-semibold text-gray-700 mb-1">سجل عمليات المزامنة</div>
              {runs.map(r => (
                <div key={r.id} className="text-xs flex items-center justify-between border-b border-gray-100 py-1.5">
                  <span>
                    #{r.id} · {toLatinDigits(new Date(r.applied_at).toLocaleString('ar-EG', { dateStyle: 'short', timeStyle: 'short' }))}
                    {' · '}<span className="text-emerald-700">+{r.added}</span>
                    {' / '}<span className="text-red-600">{r.removed}</span>
                    {' / '}<span className="text-amber-700">~{r.changed}</span>
                    {r.status === 'reverted' && <span className="text-gray-400"> · مُتراجَع</span>}
                  </span>
                  {r.status === 'applied' && (
                    <button data-tour="insurance-claim-resync-revert" onClick={() => revertRun(r.id)} disabled={busy}
                      className="text-[11px] text-red-500 hover:text-red-700 disabled:opacity-50">↩ تراجع</button>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
        {pv && !done && (c.new + c.removed + c.changed > 0) && (
          <div className="px-5 py-3 border-t border-gray-200 flex justify-end gap-2">
            <button onClick={onClose} className="px-4 py-2 text-sm text-gray-600 rounded border border-gray-300">إلغاء</button>
            <button onClick={apply} disabled={busy} data-tour="insurance-claim-resync-apply"
              className="px-4 py-2 text-sm bg-amber-600 text-white rounded hover:bg-amber-700 disabled:opacity-50">
              {busy ? 'جارٍ التطبيق…' : `تطبيق المزامنة (${c.new} إضافة · ${c.removed} استثناء · ${approved.size} إعادة تجميد)`}
            </button>
          </div>
        )}
        {done && (
          <div className="px-5 py-3 border-t border-gray-200 flex justify-end">
            <button onClick={onClose} className="px-4 py-2 text-sm bg-gray-800 text-white rounded">إغلاق</button>
          </div>
        )}
      </div>
    </div>
  )
}

function Section({ title, children }) {
  return (
    <div className="mb-4">
      <div className="text-xs font-semibold text-gray-700 mb-1">{title}</div>
      <div className="border border-gray-200 rounded p-2 max-h-52 overflow-y-auto">{children}</div>
    </div>
  )
}


// ═══════════════════════════════════════════════════════════════════════════════
// ISSUANCE WIZARD — guided اصدار مطالبة: readiness → review → generate → submit
// Orchestrates existing endpoints (readiness, omissions, discrepancy/apply,
// submission package, cover letter, change-status). No duplicated logic.
// ═══════════════════════════════════════════════════════════════════════════════

function IssuanceWizard({ claim, onClose, onRefresh }) {
  const toast = useToast()
  const claimId = claim.id
  const [step, setStep] = useState(1)
  const [readiness, setReadiness] = useState(null)
  const [omissions, setOmissions] = useState(null)
  const [loading, setLoading] = useState(false)
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState(false)

  // Step 1: load readiness + omissions
  useEffect(() => {
    if (step === 1) {
      setLoading(true)
      Promise.all([
        insuranceApi.readiness(claimId).then(r => r.data).catch(() => null),
        insuranceApi.omissions(claimId).then(r => r.data).catch(() => null),
      ]).then(([rd, om]) => { setReadiness(rd); setOmissions(om) })
        .finally(() => setLoading(false))
    }
  }, [step, claimId])

  const dl = async (apiCall, fname) => {
    setBusy(true)
    try {
      const { data } = await apiCall()
      const url = URL.createObjectURL(new Blob([data]))
      const a = document.createElement('a'); a.href = url; a.download = fname
      document.body.appendChild(a); a.click(); document.body.removeChild(a)
      setTimeout(() => URL.revokeObjectURL(url), 1000)   // Edge reads the blob after click
    } finally { setBusy(false) }
  }

  const submitClaim = async () => {
    setBusy(true)
    try {
      await insuranceApi.changeStatus(claimId, { status: 'submitted' })
      setDone(true)
      onRefresh && onRefresh()
    } catch (e) {
      toast.error(e.response?.data?.error || 'تعذّر تقديم المطالبة')
    } finally { setBusy(false) }
  }

  const steps = ['الجاهزية', 'المراجعة', 'التوليد', 'الإصدار']
  const canProceedFrom1 = readiness?.can_issue

  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4" dir="rtl">
      <div className="bg-white rounded-2xl shadow-xl w-full max-w-2xl max-h-[90vh] overflow-hidden flex flex-col">
        {/* Header + stepper */}
        <div className="px-5 py-4 border-b border-gray-200 flex items-center justify-between">
          <h3 className="font-bold text-gray-800">إصدار المطالبة — {claim.claim_number}</h3>
          <button onClick={onClose} className="text-gray-400 hover:text-gray-600 text-xl leading-none">×</button>
        </div>
        <div className="px-5 py-3 flex gap-2 border-b border-gray-100">
          {steps.map((s, i) => (
            <div key={s} className={`flex items-center gap-1.5 text-xs ${
              step === i + 1 ? 'text-blue-700 font-bold' : step > i + 1 ? 'text-green-600' : 'text-gray-400'}`}>
              <span className={`w-5 h-5 rounded-full grid place-items-center text-[10px] ${
                step === i + 1 ? 'bg-blue-100' : step > i + 1 ? 'bg-green-100' : 'bg-gray-100'}`}>
                {step > i + 1 ? '✓' : i + 1}
              </span>
              {s}
            </div>
          ))}
        </div>

        <div className="p-5 overflow-y-auto flex-1">
          {loading && <div className="text-sm text-gray-400">جارٍ التحميل…</div>}

          {/* STEP 1 — Readiness */}
          {step === 1 && !loading && readiness && (
            <div>
              <div className={`rounded-xl border p-3 mb-3 ${readiness.can_issue ? 'bg-green-50 border-green-200' : 'bg-red-50 border-red-200'}`}>
                <p className={`font-bold ${readiness.can_issue ? 'text-green-700' : 'text-red-700'}`}>
                  {readiness.can_issue ? '✓ جاهزة للإصدار' : '✕ يوجد أخطاء تمنع الإصدار'}
                  <span className="text-sm font-normal text-gray-500"> · درجة {readiness.health_score}</span>
                </p>
              </div>
              <div className="space-y-1.5">
                {readiness.checks.filter(c => c.severity !== 'ok').map(c => {
                  const cfg = SEV_CFG[c.severity] || SEV_CFG.info
                  return (
                    <div key={c.key} className={`rounded-lg border p-2 text-sm ${cfg.cls}`}>
                      <span className="font-medium">{cfg.icon} {c.label}</span>
                      {c.count > 0 && <span className="text-xs"> ({c.count})</span>}
                      {c.detail && <p className="text-xs text-gray-600 mt-0.5">{c.detail}</p>}
                    </div>
                  )
                })}
                {readiness.checks.every(c => c.severity === 'ok') && (
                  <p className="text-sm text-green-600">كل الفحوصات سليمة ✓</p>
                )}
              </div>
            </div>
          )}

          {/* STEP 2 — Review (omissions) */}
          {step === 2 && (
            <div>
              <p className="font-semibold text-gray-700 mb-2">النواقص (فواتير لم تُدرج)</p>
              {!omissions?.can_check ? (
                <p className="text-sm text-gray-500">{omissions?.reason || 'تعذّر الفحص'}</p>
              ) : omissions.missing_count === 0 ? (
                <p className="text-sm text-green-600">✓ كل فواتير المطالبة في سوفتك مُدرجة ({omissions.imported}/{omissions.motalba_docs}).</p>
              ) : (
                <div>
                  <div className="bg-amber-50 border border-amber-200 rounded-lg p-3 mb-2 text-sm text-amber-700">
                    ⚠️ {omissions.missing_count} فاتورة غير مُدرجة بقيمة {fmt(omissions.value_missing)} ج.م —
                    راجعها قبل الإصدار حتى لا تفقد إيراداً.
                  </div>
                  <div className="flex flex-wrap gap-1 max-h-40 overflow-y-auto">
                    {omissions.missing.slice(0, 60).map((m, i) => (
                      <span key={i} className="text-[11px] font-mono bg-gray-50 border border-gray-200 rounded px-1.5 py-0.5">
                        #{m.docnumber} · {fmt(m.value)}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* STEP 3 — Generate */}
          {step === 3 && (
            <div className="space-y-3">
              <p className="font-semibold text-gray-700">توليد مستندات المطالبة</p>
              <button disabled={busy} data-tour="insurance-claim-issue-package"
                onClick={() => dl(() => insuranceApi.submissionPackage(claimId), `مطالبة_${claim.claim_number}.zip`)}
                className="w-full px-4 py-3 bg-blue-600 text-white text-sm rounded-lg hover:bg-blue-700 disabled:opacity-50">
                📦 تنزيل حزمة التقديم كاملة (Excel + خطاب التقديم)
              </button>
              <div className="flex gap-2">
                <button data-tour="insurance-claim-issue-cover-letter" disabled={busy}
                  onClick={() => dl(() => insuranceApi.coverLetter(claimId), `خطاب_${claim.claim_number}.docx`)}
                  className="flex-1 px-3 py-2 bg-gray-100 text-gray-700 text-sm rounded hover:bg-gray-200 disabled:opacity-50">
                  📄 خطاب التقديم (Word)
                </button>
                <button data-tour="insurance-claim-issue-tables" disabled={busy}
                  onClick={() => dl(() => insuranceApi.exportExcel(claimId, 'all'), `جداول_${claim.claim_number}.xlsx`)}
                  className="flex-1 px-3 py-2 bg-gray-100 text-gray-700 text-sm rounded hover:bg-gray-200 disabled:opacity-50">
                  📊 الجداول (Excel)
                </button>
              </div>
            </div>
          )}

          {/* STEP 4 — Submit */}
          {step === 4 && (
            <div className="text-center py-4">
              {done ? (
                <div>
                  <p className="text-4xl mb-2">✅</p>
                  <p className="font-bold text-green-700">تم تقديم المطالبة وقفلها</p>
                  <p className="text-sm text-gray-500 mt-1">أي تعديل لاحق يتم عبر ملحق.</p>
                </div>
              ) : (
                <div>
                  <p className="text-sm text-gray-600 mb-3">
                    سيتم تغيير حالة المطالبة إلى «مُقدَّمة» وقفلها لمنع التعديل العرضي.
                    التعديلات اللاحقة تتم عبر ملحق.
                  </p>
                  <button disabled={busy} onClick={submitClaim} data-tour="insurance-claim-issue-submit-lock"
                    className="px-6 py-3 bg-green-600 text-white rounded-lg hover:bg-green-700 disabled:opacity-50">
                    {busy ? 'جارٍ التقديم…' : 'تأكيد التقديم والقفل'}
                  </button>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Footer nav */}
        <div className="px-5 py-3 border-t border-gray-200 flex justify-between">
          <button onClick={() => setStep(s => Math.max(1, s - 1))} disabled={step === 1 || done}
            className="px-4 py-2 text-sm text-gray-600 hover:text-gray-800 disabled:opacity-30">السابق</button>
          {done ? (
            <button onClick={onClose} className="px-4 py-2 bg-green-600 text-white text-sm rounded">إغلاق</button>
          ) : step < 4 ? (
            <button
              onClick={() => setStep(s => s + 1)}
              disabled={step === 1 && !canProceedFrom1}
              title={step === 1 && !canProceedFrom1 ? 'أصلح الأخطاء أولاً' : ''}
              className="px-4 py-2 bg-blue-600 text-white text-sm rounded hover:bg-blue-700 disabled:opacity-40">
              التالي
            </button>
          ) : <span />}
        </div>
      </div>
    </div>
  )
}


// ═══════════════════════════════════════════════════════════════════════════════
// READINESS TAB — pre-flight validation before issuing (اصدار مطالبة)
// ═══════════════════════════════════════════════════════════════════════════════

const SEV_CFG = {
  error:   { cls: 'bg-red-50 border-red-200 text-red-700',       icon: '✕', badge: 'bg-red-100 text-red-700' },
  warning: { cls: 'bg-amber-50 border-amber-200 text-amber-700', icon: '!', badge: 'bg-amber-100 text-amber-700' },
  info:    { cls: 'bg-blue-50 border-blue-200 text-blue-700',    icon: 'i', badge: 'bg-blue-100 text-blue-700' },
  ok:      { cls: 'bg-green-50 border-green-200 text-green-700', icon: '✓', badge: 'bg-green-100 text-green-700' },
}

// ── Name separation tab — wrong-insurer roster check + manual separation lists ──
function SeparationTab({ claimId, onRefresh }) {
  const [mode, setMode] = useState('roster')
  const btn = (k, label) => (
    <button onClick={() => setMode(k)}
      className={`px-3 py-1.5 text-sm rounded ${mode === k ? 'bg-blue-600 text-white' : 'bg-white border border-gray-300 text-gray-600 hover:bg-gray-50'}`}>
      {label}
    </button>
  )
  return (
    <div>
      <div className="px-6 pt-4 flex gap-2" data-tour="insurance-claim-separation-mode">
        {btn('roster', 'تخصيص خاطئ (سجل الجهات)')}
        {btn('lists', 'قوائم الفصل')}
      </div>
      {mode === 'roster'
        ? <RosterCheckView claimId={claimId} onRefresh={onRefresh} />
        : <SeparationListsView claimId={claimId} onRefresh={onRefresh} />}
    </div>
  )
}

const _ROSTER_CAT = {
  wrong:  { label: 'جهة/فئة خاطئة',  cls: 'bg-red-100 text-red-700' },
  shared: { label: 'مُفوتر لجهة أخرى أيضاً', cls: 'bg-amber-100 text-amber-700' },
  sister: { label: 'نفس الشركة',      cls: 'bg-yellow-50 text-yellow-700' },
  new:    { label: 'اسم جديد',        cls: 'bg-blue-50 text-blue-700' },
}
const _ROSTER_SCOPE = {
  company:  { label: 'جهة أخرى',      cls: 'text-red-600' },
  division: { label: 'فئة أخرى',      cls: 'text-orange-600' },
  sister:   { label: 'نفس الشركة',    cls: 'text-yellow-700' },
}

// Sort values for the roster grid; category keeps the backend's priority order
// (wrong → shared → sister → new), full matches before partial ones.
const _ROSTER_RANK = { wrong: 0, shared: 1, sister: 2, new: 3 }
const _ROSTER_NUMERIC = new Set(['sequence', 'category', 'where_count', 'here_count', 'gross_before', 'net_after'])
const _rosterSortVal = (r, k) => {
  if (k === 'category')    return _ROSTER_RANK[r.category] * 2 + (r.confidence === 'full' ? 0 : 1)
  if (k === 'where')       return r.where[0]?.label || ''
  if (k === 'where_count') return r.where[0]?.count || 0
  if (_ROSTER_NUMERIC.has(k)) return Number(r[k] || 0)
  return r[k] || ''
}

// Wrong-allocation check: each receipt's patient vs the cumulative rosters built from
// earlier motalbas (جهة → فئة → فئة فوترة). The backend classifies; we only display/act.
// receipts and manual receipts share the grid — one key for both
const _rosterKey = (r) => r.kind === 'manual' ? `m${r.manual_rx_id}` : `r${r.prescription_id}`

function RosterCheckView({ claimId, onRefresh }) {
  const { confirm: confirmInline, ui: confirmUi } = useConfirm()
  const [data, setData]   = useState(null)
  const [loading, setLoad] = useState(true)
  const [cats, setCats]   = useState(new Set(['wrong', 'shared']))
  const [loadVer, setLoadVer] = useState(0)     // bumps when the roster is opened / re-read from scratch → clears the ticks
  const [failedBy, setFailedBy] = useState({})  // row key → why the last bulk action left it ticked
  const [busy, setBusy]   = useState(false)
  const [msg, setMsg]     = useState(null)
  // Nothing is ever ticked by itself — not on open. «تحديد المطابقات الكاملة» is explicit. After one of our own actions
  // the list is read again WITHOUT clearing (keepTicks): a row the action did not finish must stay ticked.
  const load = (keepTicks = false) => {
    setLoad(true)
    insuranceApi.rosterCheck(claimId)
      .then(r => {
        setData(r.data)
        if (!keepTicks) setLoadVer(v => v + 1)
      })
      .catch(e => setMsg(e.response?.data?.error || 'تعذّر فحص سجل المرضى'))
      .finally(() => setLoad(false))
  }
  useEffect(() => { load() }, [claimId])   // eslint-disable-line

  const shown = useMemo(() => (data?.rows || []).filter(r => cats.has(r.category)), [data, cats])
  const selKey = `${claimId}|${loadVer}|${[...cats].sort().join(',')}`
  const acted = useActedRows({ rows: shown, getKey: _rosterKey, resetKey: selKey })
  const { sorted: rows, headerProps } = useSortableRows(acted.rows, {
    defaultSort: { key: 'category', dir: 'asc', type: 'number' }, getValue: _rosterSortVal,
  })
  // table UX 2b: ticks follow the rows shown; the category filter or a fresh load clears them
  const notActed = useCallback(r => !acted.actedOf(_rosterKey(r)), [acted.actedOf])
  const sel = useRowSelection({ rows, getKey: _rosterKey, isSelectable: notActed, resetKey: selKey })
  const kb = useGridKeyboard({ rows, getKey: _rosterKey, ...sel.kbProps })
  const toggleCat = (c) => setCats(s => { const n = new Set(s); n.has(c) ? n.delete(c) : n.add(c); return n })
  const errText = (e, fb) => !e.response ? 'تعذّر الاتصال بالسيرفر'
    : (e.response.data?.error || e.response.data?.detail || `${fb} (خطأ ${e.response.status})`)

  const picked = () => (data?.rows || []).filter(r => sel.isSelected(_rosterKey(r)))
  const idsOf = (rs) => ({
    prescription_ids: rs.filter(r => r.kind !== 'manual').map(r => r.prescription_id),
    manual_rx_ids:    rs.filter(r => r.kind === 'manual').map(r => r.manual_rx_id),
  })
  // rosterDecision records a verdict and answers {updated, verdict}. One call, so it is all-or-nothing from here: the
  // ticked rows are done only if it answered updated ≥ rows sent. `bulk` = the bar's button (acts on every ticked row);
  // a row's own button acts on that row alone and never changes the other ticks.
  const decide = async (rs, verdict, target = null, { bulk = false } = {}) => {
    if (!rs.length) return
    const keys = rs.map(_rosterKey)
    setBusy(true); setMsg(null); setFailedBy({})
    try {
      const { data: res } = await insuranceApi.rosterDecision(claimId, { ...idsOf(rs), verdict, target })
      if (!(Number(res?.updated) >= rs.length)) {
        const why = `سُجّل ${res?.updated ?? 0} من ${rs.length} — راجع`
        if (bulk) setFailedBy(Object.fromEntries(keys.map(k => [k, why])))
        setMsg(why)
      } else {
        const byKey = new Map(rs.map(r => [_rosterKey(r), r]))
        const result = verdict === 'member' ? 'follows' : verdict === 'not_member' ? 'not_follows' : null   // «clear» leaves the row as it is
        if (bulk) {
          setFailedBy(settleBulk({ done: keys, failed: [] }, result
            ? { selection: sel, acted, rowOf: k => byKey.get(k), doneResult: result } : { selection: sel }))
        } else {
          const gone = new Set(keys)
          sel.setOnly([...sel.selected].filter(k => !gone.has(k)))
          if (result) keys.forEach(k => acted.mark(k, result, byKey.get(k)))
        }
        setMsg(verdict === 'member' ? `سُجّل ${rs.length} اسم كتابع لهذه الجهة — لن يُعلَّم مجدداً`
          : verdict === 'clear' ? 'أُلغي القرار' : `سُجّل ${rs.length} اسم كغير تابع لهذه الجهة`)
      }
      load(true)
    } catch (e) {
      const why = errText(e, 'تعذّر حفظ القرار')
      if (bulk) setFailedBy(Object.fromEntries(keys.map(k => [k, why])))
      setMsg(why)
    } finally { setBusy(false) }
  }

  // «استبعاد»: bulk-exclude answers with counts only and the manual receipts go one by one, so the claim is read again
  // afterwards. A ticked row is done only if the fresh claim lists it as excluded; the rest stay ticked with the reason
  // (the error, if a call failed). If the claim cannot be read nothing is marked done.
  const doExclude = async () => {
    const rs = picked()
    if (!rs.length) return
    const ids = rs.filter(r => r.kind !== 'manual').map(r => r.prescription_id)
    const manualIds = rs.filter(r => r.kind === 'manual').map(r => r.manual_rx_id)
    const tops = [...new Set(rs.map(r => r.where[0]?.label).filter(Boolean))]
    const reason = tops.length === 1 ? `تخصيص خاطئ ← ${tops[0]}` : 'تخصيص خاطئ — يتبع جهة أخرى'
    if (!await confirmInline(`استبعاد ${rs.length} روشتة من هذه المطالبة لإعادة فوترتها على جهتها الصحيحة؟ يمكن التراجع بإعادة إدراجها.`)) return
    setBusy(true); setMsg(null); setFailedBy({})
    let excluded = null
    let err = null
    try {
      excluded = ids.length ? (await insuranceApi.bulkExclude(claimId, ids, reason)).data : null
      for (const mid of manualIds) await insuranceApi.updateManualRx(claimId, mid, { is_excluded: true })
      await insuranceApi.rosterDecision(claimId, { prescription_ids: ids, manual_rx_ids: manualIds, verdict: 'not_member', note: reason })
    } catch (e) { err = errText(e, 'تعذّر الاستبعاد') }
    let seen = null
    try { seen = await _readExcluded(claimId) } catch { seen = null }
    const isOut = (r) => (r.kind === 'manual' ? seen.manual.has(r.manual_rx_id) : seen.rx.has(r.prescription_id))
    const done = []
    const failed = []
    for (const r of rs) {
      const key = _rosterKey(r)
      if (!seen) failed.push({ id: key, detail: _READ_FAILED })
      else if (isOut(r)) done.push(key)
      else failed.push({ id: key, detail: err || _NOT_EXCLUDED_WHY })
    }
    const byKey = new Map(rs.map(r => [_rosterKey(r), r]))
    setFailedBy(settleBulk({ done, failed }, { selection: sel, acted, rowOf: k => byKey.get(k), doneResult: 'excluded' }))
    setMsg(err || (`تم استبعاد ${(excluded?.excluded || 0) + manualIds.length} روشتة`
      + (excluded ? ` · الصافى الآن ${fmt(excluded.claim_net_after)}` : '')
      + (failed.length ? ` · ${failed.length} لم تُستبعد` : '')))
    load(true); onRefresh && onRefresh()
    setBusy(false)
  }

  const rth = (align = 'right') => `text-${align} px-2 py-2 font-semibold whitespace-nowrap`
  const co = useColumnOrder('insurance.claim.roster', [
    { key: 'sel', pinned: true, th: 'px-2 py-2 w-8',
      label: <SelectAllBox selection={sel} label="تحديد كل الصفوف الظاهرة" />,
      cell: r => <td className="px-2 py-1.5 text-center">
        <input type="checkbox" {...sel.boxProps(r)} aria-label={`تحديد ${r.patient_name || ''}`} />
      </td> },
    { key: 'sequence', label: 'م', th: rth('center'),
      cell: r => <td className="px-2 py-1.5 text-center font-mono text-gray-500">{r.sequence || '—'}</td> },
    { key: 'patient_name', label: 'اسم المريض', th: rth(), cell: r => (
      <td className="px-2 py-1.5 font-medium text-gray-800">
        {r.patient_name}
        {r.kind === 'manual' && <span className="mr-1 text-[10px] rounded px-1 bg-gray-100 text-gray-600">يدوية</span>}
        {r.deducted && <span className="mr-1 text-[10px] rounded px-1 bg-red-100 text-red-700" title="سُجّل خصم «المريض لا يتبع الجهة» على هذه الروشتة">خصمتها الشركة</span>}
        {_chip(acted.actedOf(_rosterKey(r)))}
        {_failNote(_failOf(failedBy, _rosterKey(r), sel.isSelected(_rosterKey(r))))}
      </td>) },
    { key: 'category', label: 'الحالة', th: rth('center'), cell: r => {
      const cat = _ROSTER_CAT[r.category]
      return (
        <td className="px-2 py-1.5 text-center whitespace-nowrap">
          <span className={`text-[10px] rounded px-1.5 py-0.5 ${cat.cls}`}>{cat.label}</span>
          {r.confidence === 'partial' && <span className="block text-[10px] text-gray-400">مطابقة جزئية</span>}
          {r.decided && <span className="block text-[10px] text-gray-500">قرار مُسجَّل</span>}
        </td>)
    } },
    { key: 'where', label: 'مُفوتر سابقاً على', th: rth(), cell: r => (
      <td className="px-2 py-1.5 text-xs">
        {r.where.slice(0, 3).map((w, i) => (
          <div key={i} className="flex items-center gap-1">
            <span className={`${_ROSTER_SCOPE[w.scope].cls} whitespace-nowrap`}>{_ROSTER_SCOPE[w.scope].label}:</span>
            <span className="text-gray-700">{w.label}</span>
            <span className="text-gray-400 whitespace-nowrap">
              · {w.from_list ? 'قائمة' : `${w.count}×`}{w.last ? ` · ${w.last}` : ''}
              {w.matched_name !== r.patient_name ? ` · «${w.matched_name}»` : ''}
            </span>
            {r.category === 'wrong' && w.scope !== 'sister' && (
              <button disabled={busy} title="تسجيل أن الاسم يتبع هذه الجهة (لا يغيّر المطالبة)"
                onClick={() => decide([r], 'not_member',
                  { client_id: w.client_id, subclient_id: w.subclient_id, group_label: w.group_label })}
                className="text-[10px] text-blue-600 hover:underline whitespace-nowrap">يتبعها</button>
            )}
          </div>
        ))}
        {r.where.length === 0 && <span className="text-gray-300">—</span>}
      </td>) },
    { key: 'where_count', label: 'مرات هناك', th: rth('center'),
      cell: r => <td className="px-2 py-1.5 text-center text-xs">{r.where[0] ? (r.where[0].from_list ? 'قائمة' : r.where[0].count) : '—'}</td> },
    { key: 'here_count', label: 'مرات هنا', th: rth('center'), cell: r => <td className="px-2 py-1.5 text-center text-xs">{r.here_count || '—'}</td> },
    { key: 'docnumber', label: 'رقم الفاتورة', th: rth(), cell: r => <td className="px-2 py-1.5 font-mono text-xs">{r.docnumber || '—'}</td> },
    { key: 'docdate', label: 'التاريخ', th: rth(), cell: r => <td className="px-2 py-1.5 text-xs text-gray-600">{r.docdate || '—'}</td> },
    { key: 'branch', label: 'الفرع', th: rth('center'), cell: r => <td className="px-2 py-1.5 text-center text-xs">{r.branch || '—'}</td> },
    { key: 'group_label', label: 'فئة الفوترة', th: rth(), cell: r => <td className="px-2 py-1.5 text-xs text-gray-500">{r.group_label || '—'}</td> },
    { key: 'gross_before', label: 'الإجمالى', th: rth('left'), cell: r => <td className="px-2 py-1.5 text-left font-mono text-gray-600">{fmt(r.gross_before)}</td> },
    { key: 'net_after', label: 'الصافى', th: rth('left'), cell: r => <td className="px-2 py-1.5 text-left font-mono">{fmt(r.net_after)}</td> },
    { key: 'actions', pinned: true, th: 'px-2 py-2', cell: r => (
      <td className="px-2 py-1.5 text-xs whitespace-nowrap">
        {r.decided && (
          <button disabled={busy} onClick={() => decide([r], 'clear')}
            className="text-gray-400 hover:text-gray-700">↩ إلغاء القرار</button>
        )}
      </td>) },
  ])
  const rosterHead = k => headerProps(k, _ROSTER_NUMERIC.has(k) ? 'number' : k === 'docdate' ? 'date' : 'text')

  if (loading && !data) return <div className="px-6 py-6 text-sm text-gray-400">جارٍ مطابقة الأسماء مع سجل الجهات…</div>
  if (!data) return msg ? <div className="px-6 py-6 text-sm text-red-600">{msg}</div> : null
  const c = data.counts

  return (
    <div className="px-6 py-4">
      {confirmUi}
      <div className="flex items-center gap-2 flex-wrap mb-2" data-tour="insurance-claim-roster-filters">
        <span className="text-sm font-semibold text-gray-700">{data.unit.client}{data.unit.subclient ? ` — ${data.unit.subclient}` : ''}</span>
        {Object.entries(_ROSTER_CAT).map(([k, v]) => (
          <button key={k} onClick={() => toggleCat(k)}
            className={`text-xs rounded px-2 py-1 border ${cats.has(k) ? `${v.cls} border-current` : 'bg-white text-gray-400 border-gray-200'}`}>
            {v.label} {c[k]}{k === 'wrong' && data.wrong_net ? ` · ${fmt(data.wrong_net)}` : ''}
          </button>
        ))}
        <span className="text-xs text-gray-400">مطابق للسجل {c.known} · السجل {data.roster_names} اسم</span>
        <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
        <a href={`/insurance/rosters`} className="text-xs text-blue-600 hover:underline mr-auto" data-tour="insurance-claim-roster-open-rosters">سجل مرضى الجهات ←</a>
      </div>
      <p className="text-xs text-gray-500 mb-3">
        كل اسم يُقارن بأسماء المطالبات السابقة لكل جهة وفئة وفئة فوترة (سجل يكبر تلقائياً كل شهر).
        <span className="text-red-700"> «جهة/فئة خاطئة»</span> = الاسم لم يُفوتر هنا من قبل لكنه مُفوتر على جهة أو فئة أخرى — هذه هي الروشتات التي تُخصم ثم تُعاد.
        لا يُحدَّد أى سطر تلقائياً — اختر بنفسك، أو «تحديد المطابقات الكاملة».
      </p>
      {msg && <div className="mb-3 rounded border border-blue-200 bg-blue-50 px-3 py-2 text-xs text-blue-800">{msg}</div>}

      <div className="mb-3 flex gap-2 flex-wrap">
        <button onClick={() => sel.setOnly(rows.filter(x => x.category === 'wrong' && x.confidence === 'full').map(_rosterKey))}
          disabled={busy || !rows.some(x => x.category === 'wrong' && x.confidence === 'full')}
          data-tour="insurance-claim-roster-select-full"
          className="px-3 py-2 bg-white border border-gray-300 text-gray-700 text-sm rounded hover:bg-gray-50 disabled:opacity-40">
          تحديد المطابقات الكاملة ({rows.filter(x => x.category === 'wrong' && x.confidence === 'full').length})
        </button>
      </div>

      <div {...kb.containerProps} data-tour="insurance-claim-roster-grid"
        className="bg-white rounded-xl border border-gray-200 overflow-auto max-h-[calc(100vh-320px)] outline-none">
        <table className="w-full text-sm">
          <thead className="bg-gray-50 border-b border-gray-200 text-gray-500 text-xs sticky top-0 z-10">
            <tr>{colHeads(co, rosterHead)}</tr>
          </thead>
          <tbody className="divide-y divide-gray-100">
            {rows.map(r => {
              const rp = kb.rowProps(r)
              return (
                <tr key={_rosterKey(r)} {...rp} className={`hover:bg-gray-50 align-top ${_FADE(acted.actedOf(_rosterKey(r)))} ${rp.className}`}>{colCells(co, r)}</tr>
              )
            })}
            {rows.length === 0 && (
              <tr><td colSpan={co.ordered.length} className="px-3 py-8 text-center text-gray-400">لا أسماء في الفئات المختارة.</td></tr>
            )}
          </tbody>
        </table>
      </div>
      <SelectionBar selection={sel}>
        <button onClick={doExclude} disabled={busy || sel.count === 0} data-tour="insurance-claim-roster-exclude"
          className="px-3 py-1 bg-red-600 text-white text-sm rounded hover:bg-red-700 disabled:opacity-50">
          {busy ? 'جارٍ…' : `استبعاد المحدد (${sel.count})`}
        </button>
        <button onClick={() => decide(picked(), 'member', null, { bulk: true })} disabled={busy || sel.count === 0} data-tour="insurance-claim-roster-member"
          className="px-3 py-1 bg-white border border-green-600 text-green-700 text-sm rounded hover:bg-green-50 disabled:opacity-50">
          يتبع هذه الجهة ({sel.count})
        </button>
      </SelectionBar>
    </div>
  )
}

// ── Manual separation lists (قوائم الفصل) ─────────────────────────────────────
const _sepMatchValue = (m, k) => (k === 'match_type' ? (m.match_type === 'full' ? 0 : 1)   // full first
  : k === 'reviewed' ? (m.reviewed ? 1 : 0) : m[k])
const _sepKey = (m) => m.prescription_id
function SeparationListsView({ claimId, onRefresh }) {
  const { confirm: confirmInline, ui: confirmUi } = useConfirm()
  const [data, setData]   = useState(null)
  const [listId, setListId] = useState('')
  const [loading, setLoad]  = useState(true)
  const [loadVer, setLoadVer] = useState(0)     // bumps on every fresh load of the matches → clears the ticks
  const [failedBy, setFailedBy] = useState({})  // prescription id → why the last bulk exclude left it ticked
  const [busy, setBusy]     = useState(false)
  const [msg, setMsg]       = useState(null)
  const navigate = useNavigate()
  const { sorted: sortedMatches, headerProps } = useSortableRows(data?.matches, {
    defaultSort: { key: 'match_type', dir: 'asc', type: 'number' }, getValue: _sepMatchValue,
  })

  // never pre-ticked — see «تحديد المطابقات الكاملة». After our own exclude the matches are read again WITHOUT
  // clearing (keepTicks): a row the exclude did not finish must stay ticked.
  const load = (lid, keepTicks = false) => {
    setLoad(true)
    insuranceApi.separationMatches(claimId, lid || '')
      .then(r => {
        setData(r.data)
        if (!keepTicks) setLoadVer(v => v + 1)
      })
      .finally(() => setLoad(false))
  }
  useEffect(() => { load(listId) }, [claimId, listId])   // eslint-disable-line

  // table UX 2b: a match already excluded cannot be ticked; a list change or a fresh load clears the ticks
  const sel = useRowSelection({ rows: sortedMatches, getKey: _sepKey, isSelectable: _NOT_EXCLUDED,
    resetKey: `${claimId}|${listId}|${loadVer}` })

  const errText = (e, fallback) => {
    if (!e.response) return 'تعذّر الاتصال بالسيرفر — تأكد أن السيرفر يعمل ثم أعد المحاولة'
    return e.response.data?.error || e.response.data?.detail || `${fallback} (خطأ ${e.response.status})`
  }

  // `bulk` = the bar's button on the ticked rows: they untick when marked (done) and stay ticked with the reason if the
  // call fails or marks fewer than were sent. The row's own checkbox and «تعليم الكل» do not touch the ticks.
  const setReviewed = async (ids, reviewed, { bulk = false } = {}) => {
    if (!ids.length) return
    setMsg(null); setFailedBy({})
    try {
      const { data: res } = await insuranceApi.markReviewed(claimId, ids, reviewed)
      if (bulk && !(Number(res?.updated) >= ids.length)) {
        const why = `عُلّم ${res?.updated ?? 0} من ${ids.length} — راجع`
        setFailedBy(settleBulk({ done: [], failed: ids.map(i => ({ id: i, detail: why })) }, { selection: sel }))
        setMsg(why)
        return
      }
      if (bulk) setFailedBy(settleBulk({ done: ids, failed: [] }, { selection: sel }))
      setData(d => ({
        ...d,
        matches: d.matches.map(m => ids.includes(m.prescription_id) ? { ...m, reviewed } : m),
        reviewed_count: d.matches.filter(m => ids.includes(m.prescription_id) ? reviewed : m.reviewed).length,
      }))
      setMsg(`تم تعليم ${ids.length} روشتة كمُراجَعة`)
    } catch (e) {
      const why = errText(e, 'تعذّر تعليم المراجعة')
      if (bulk) setFailedBy(settleBulk({ done: [], failed: ids.map(i => ({ id: i, detail: why })) }, { selection: sel }))
      setMsg(why)
    }
  }

  // bulk-exclude answers with counts only ({excluded, claim_net_after}), so the claim is read again afterwards: a ticked
  // match is done only if the fresh claim lists it as excluded; the rest stay ticked with the reason (the error, if the
  // call failed). If the claim cannot be read nothing is marked done.
  const doExclude = async () => {
    const ids = [...sel.selected]
    if (!ids.length) return
    if (!await confirmInline(`استبعاد ${ids.length} روشتة من هذه المطالبة (لفصلها إلى مطالبة أخرى)؟ يمكن التراجع بإعادة إدراجها.`)) return
    setBusy(true); setMsg(null); setFailedBy({})
    let res = null
    let err = null
    try { res = (await insuranceApi.bulkExclude(claimId, ids, 'فصل — قائمة الأسماء')).data } catch (e) { err = errText(e, 'تعذّر الاستبعاد') }
    let seen = null
    try { seen = await _readExcluded(claimId) } catch { seen = null }
    const failed = ids.filter(i => !seen || !seen.rx.has(i))
      .map(i => ({ id: i, detail: !seen ? _READ_FAILED : (err || _NOT_EXCLUDED_WHY) }))
    const bad = new Set(failed.map(f => f.id))
    setFailedBy(settleBulk({ done: ids.filter(i => !bad.has(i)), failed }, { selection: sel }))
    setMsg(err || `تم استبعاد ${res?.excluded ?? 0} روشتة · الصافى الآن ${fmt(res?.claim_net_after)}`
      + (failed.length ? ` · ${failed.length} لم تُستبعد` : ''))
    load(listId, true); onRefresh && onRefresh()
    setBusy(false)
  }

  const sth = (align = 'right') => `text-${align} px-2 py-2 font-semibold whitespace-nowrap`
  const co = useColumnOrder('insurance.claim.separation', [
    { key: 'sel', pinned: true, th: 'px-2 py-2 w-8',
      label: <SelectAllBox selection={sel} label="تحديد كل المطابقات الظاهرة" />,
      cell: m => (
      <td className="px-2 py-1.5 text-center">
        <input type="checkbox" {...sel.boxProps(m)} aria-label={`تحديد ${m.patient_name || ''}`} />
      </td>) },
    { key: 'sequence', label: 'م', type: 'number', th: sth('center'),
      cell: m => <td className="px-2 py-1.5 text-center font-mono text-gray-500">{m.sequence || '—'}</td> },
    { key: 'patient_name', label: 'اسم المريض (بالروشتة)', th: sth(), cell: m => (
      <td className="px-2 py-1.5 font-medium text-gray-800">
        {m.patient_name}
        {m.dept_name && <span className="block text-[10px] text-gray-400">{m.dept_name}</span>}
        {_failNote(_failOf(failedBy, m.prescription_id, sel.isSelected(m.prescription_id)))}
      </td>) },
    { key: 'matched_name', label: 'الاسم في القائمة', th: sth(), cell: m => <td className="px-2 py-1.5 text-gray-600">{m.matched_name}</td> },
    { key: 'match_type', label: 'المطابقة', type: 'number', th: sth('center'), cell: m => (
      <td className="px-2 py-1.5 text-center">
        <span className={`text-[10px] rounded px-1.5 py-0.5 ${m.match_type === 'full'
          ? 'bg-green-100 text-green-700' : 'bg-amber-100 text-amber-700'}`}>
          {m.match_type === 'full' ? 'كاملة' : 'جزئية'}
        </span>
      </td>) },
    { key: 'reviewed', label: 'روجعت', type: 'number', th: sth('center'), cell: m => (
      <td className="px-2 py-1.5 text-center">
        <input type="checkbox" checked={!!m.reviewed}
          onChange={e => setReviewed([m.prescription_id], e.target.checked)}
          className="accent-green-600" title="تم مراجعة هذه الروشتة" />
      </td>) },
    { key: 'docnumber', label: 'رقم الفاتورة', th: sth(), cell: m => <td className="px-2 py-1.5 font-mono text-xs">{m.docnumber || '—'}</td> },
    { key: 'docdate', label: 'التاريخ', type: 'date', th: sth(), cell: m => <td className="px-2 py-1.5 text-xs text-gray-600">{m.docdate || '—'}</td> },
    { key: 'branch', label: 'الفرع', th: sth('center'), cell: m => <td className="px-2 py-1.5 text-center text-xs">{m.branch || '—'}</td> },
    { key: 'national_id', label: 'الرقم القومي/المالي', th: sth(),
      cell: m => <td className="px-2 py-1.5 font-mono text-xs">{m.national_id || <span className="text-gray-300">—</span>}</td> },
    { key: 'list_label', label: 'القائمة', th: sth(), cell: m => <td className="px-2 py-1.5 text-xs text-gray-500">{m.list_label}</td> },
    { key: 'gross_before', label: 'الإجمالى', type: 'number', th: sth('left'),
      cell: m => <td className="px-2 py-1.5 text-left font-mono text-gray-600">{fmt(m.gross_before)}</td> },
    { key: 'net_after', label: 'الصافى', type: 'number', th: sth('left'),
      cell: m => <td className="px-2 py-1.5 text-left font-mono">{fmt(m.net_after)}</td> },
    { key: 'state', label: 'الحالة', sort: false, th: 'text-center px-2 py-2 font-semibold', cell: m => (
      <td className="px-2 py-1.5 text-center text-xs">
        {m.is_excluded ? <span className="text-red-600">مُستبعدة</span> : <span className="text-gray-400">—</span>}
      </td>) },
  ])

  if (loading) return <div className="px-6 py-6 text-sm text-gray-400">جارٍ فحص الأسماء…</div>
  if (!data)   return null

  return (
    <div className="px-6 py-4">
      {confirmUi}
      <div className="flex items-center gap-3 flex-wrap mb-3">
        <span className="text-sm font-semibold text-gray-700">فصل الأسماء</span>
        <select value={listId} onChange={e => setListId(e.target.value)}
          className="border border-gray-300 rounded px-2 py-1.5 text-sm">
          <option value="">كل القوائم المُفعَّلة</option>
          {data.lists.map(l => <option key={l.id} value={l.id}>{l.label} ({l.name_count})</option>)}
        </select>
        <span className="text-sm text-gray-500">{data.match_count} مطابقة من {data.checked_names} اسم</span>
        <span className={`text-xs rounded px-2 py-0.5 ${data.reviewed_count >= data.match_count && data.match_count > 0
          ? 'bg-green-100 text-green-700' : 'bg-gray-100 text-gray-600'}`}>
          روجِع {data.reviewed_count} / {data.match_count}
        </span>
        <button onClick={() => navigate('/insurance/separation-lists')}
          className="text-xs text-blue-600 hover:underline mr-auto">⚙ إدارة قوائم الأسماء</button>
        <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
      </div>
      <p className="text-xs text-gray-500 mb-3">
        الروشتات التي يطابق اسم مريضها اسماً في قائمة الفصل. راجع واختر ثم استبعدها من هذه المطالبة لإضافتها لاحقاً إلى مطالبتها الصحيحة.
        لا يُحدَّد أى سطر تلقائياً؛ المطابقة الجزئية تحتاج مراجعة خاصة.
      </p>
      {msg && <div className="mb-3 rounded border border-blue-200 bg-blue-50 px-3 py-2 text-xs text-blue-800">{msg}</div>}

      <div className="mb-3 flex gap-2">
        <button onClick={() => sel.setOnly(data.matches.filter(m => m.match_type === 'full' && !m.is_excluded).map(m => m.prescription_id))}
          disabled={!data.matches.some(m => m.match_type === 'full' && !m.is_excluded)}
          data-tour="insurance-claim-separation-select-full"
          className="px-3 py-2 bg-white border border-gray-300 text-gray-700 text-sm rounded hover:bg-gray-50 disabled:opacity-40">
          تحديد المطابقات الكاملة ({data.matches.filter(m => m.match_type === 'full' && !m.is_excluded).length})
        </button>
        <button data-tour="insurance-claim-separation-mark-all" onClick={() => setReviewed(data.matches.map(m => m.prescription_id), true)}
          className="px-3 py-2 bg-white border border-gray-300 text-gray-700 text-sm rounded hover:bg-gray-50">
          تعليم الكل كمُراجَع
        </button>
      </div>

      <div className="bg-white rounded-xl border border-gray-200 overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-gray-50 border-b border-gray-200 text-gray-500">
            <tr>{colHeads(co, headerProps)}</tr>
          </thead>
          <tbody className="divide-y divide-gray-100">
            {sortedMatches.map(m => (
              <tr key={m.prescription_id} className={`hover:bg-gray-50 ${m.is_excluded ? 'opacity-50' : ''}`}>{colCells(co, m)}</tr>
            ))}
            {data.matches.length === 0 && (
              <tr><td colSpan={co.ordered.length} className="px-3 py-8 text-center text-gray-400">لا مطابقات في هذه المطالبة.</td></tr>
            )}
          </tbody>
        </table>
      </div>
      <SelectionBar selection={sel}>
        <button onClick={doExclude} disabled={busy || sel.count === 0} data-tour="insurance-claim-separation-exclude"
          className="px-3 py-1 bg-red-600 text-white text-sm rounded hover:bg-red-700 disabled:opacity-50">
          {busy ? 'جارٍ…' : `استبعاد المحدد (${sel.count})`}
        </button>
        <button data-tour="insurance-claim-separation-mark-reviewed" onClick={() => setReviewed([...sel.selected], true, { bulk: true })} disabled={sel.count === 0}
          className="px-3 py-1 bg-green-600 text-white text-sm rounded hover:bg-green-700 disabled:opacity-50">
          تعليم المحدد كمُراجَع ({sel.count})
        </button>
      </SelectionBar>
    </div>
  )
}

// ── Activity / audit-log tab ───────────────────────────────────────────────
const _AUDIT_TONE = {
  status_change: 'bg-blue-50 text-blue-700',   apply_master: 'bg-indigo-50 text-indigo-700',
  apply_overrides: 'bg-indigo-50 text-indigo-700', apply_review: 'bg-purple-50 text-purple-700',
  revert_apply: 'bg-gray-100 text-gray-600',   line_edit: 'bg-amber-50 text-amber-700',
  line_reset: 'bg-gray-100 text-gray-600',     patient_edit: 'bg-amber-50 text-amber-700',
  rx_adjust: 'bg-amber-50 text-amber-700',     rx_exclude: 'bg-red-50 text-red-700',
  manual_add: 'bg-emerald-50 text-emerald-700', manual_delete: 'bg-red-50 text-red-700',
  supplement: 'bg-teal-50 text-teal-700',      payment: 'bg-green-50 text-green-700',
  deduction: 'bg-orange-50 text-orange-700',   billing_group: 'bg-sky-50 text-sky-700',
  bulk_exclude: 'bg-red-50 text-red-700',      other: 'bg-gray-100 text-gray-600',
}

// ── Name review: bulk-fix incomplete / misspelled patient names ────────────────
const _NAME_TYPE_RANK = { complete: 0, spelling: 1, ambiguous: 2 }
const _nameSortVal = (r, k, sel) => {
  if (k === 'count' || k === 'sequence') return Number(r[k] || 0)
  if (k === 'type')       return _NAME_TYPE_RANK[r.type] ?? 3
  if (k === 'selected')   return sel[r.rx_id] != null ? 0 : 1
  if (k === 'suggestion') return sel[r.rx_id] || r.suggestion || ''
  return r[k] || ''
}

function NameReviewTab({ claimId, onRefresh }) {
  const { confirm: confirmInline, ui: confirmUi } = useConfirm()
  const [rows, setRows]     = useState(null)
  const [loading, setLoading] = useState(true)
  // table UX 2b: not row selection — each ticked row carries the name the user chose for it ({rx_id: name}), which the shared hook (keys only) cannot hold
  const [sel, setSel]       = useState({})     // rx_id → chosen name
  const [busy, setBusy]     = useState(false)
  const [msg, setMsg]       = useState(null)

  const load = () => {
    setLoading(true)
    insuranceApi.nameSuggestions(claimId)
      .then(r => {
        setRows(r.data.rows || [])
        setSel({})   // never pre-ticked: «تحديد الكل» picks the clear suggestions on purpose
      })
      .finally(() => setLoading(false))
  }
  useEffect(() => { load() }, [claimId])   // eslint-disable-line

  const toggle = (row) => setSel(s => {
    const n = { ...s }
    if (n[row.rx_id] != null) delete n[row.rx_id]
    else n[row.rx_id] = row.suggestion || (row.options && row.options[0]) || ''
    return n
  })
  const setChoice = (rxId, name) => setSel(s => ({ ...s, [rxId]: name }))

  // inline getValue on purpose: the «الاقتراح» / selected keys read the live `sel`
  const { sorted, headerProps } = useSortableRows(rows, {
    defaultSort: { key: 'date', dir: 'asc', type: 'date' }, getValue: (r, k) => _nameSortVal(r, k, sel),
  })
  const nameHead = k => headerProps(k, k === 'count' || k === 'sequence' || k === 'type' ? 'number' : k === 'date' ? 'date' : 'text')
  const nth = (align = 'right') => `text-${align} px-2 py-2 font-semibold whitespace-nowrap`
  // «تحديد الكل» never guesses for a multi-option name: those need a manual pick first.
  const pickable = (row) => sel[row.rx_id] != null || (row.suggestion && row.type !== 'ambiguous')
  const selectAll = () => setSel(s => {
    const n = { ...s }
    for (const row of sorted) if (n[row.rx_id] == null && pickable(row)) n[row.rx_id] = row.suggestion
    return n
  })
  const pickableRows = sorted.filter(pickable)
  const allSelected = pickableRows.length > 0 && pickableRows.every(r => sel[r.rx_id] != null)
  const kb = useGridKeyboard({
    rows: sorted, getKey: r => r.rx_id,
    onToggle: r => toggle(r),
    onSelectAll: selectAll,
  })

  const applySel = async () => {
    const choices = {}
    for (const [k, v] of Object.entries(sel)) if (v && v.trim()) choices[k] = v.trim()
    if (!Object.keys(choices).length) return
    if (!await confirmInline(`تطبيق ${Object.keys(choices).length} اسم؟ (الاسم حقل طباعة فقط — لا يؤثر على الإجماليات، وقابل للتراجع لكل روشتة).`)) return
    setBusy(true); setMsg(null)
    try {
      const { data } = await insuranceApi.applyNameSuggestions(claimId, choices)
      setMsg(`تم تطبيق ${data.applied} اسم.`)
      load(); onRefresh && onRefresh()
    } catch (e) {
      setMsg(e.response?.data?.error || 'تعذّر التطبيق')
    } finally { setBusy(false) }
  }

  const revertOne = async (rxId) => {
    setBusy(true)
    try { await insuranceApi.revertPatientName(claimId, rxId); load(); onRefresh && onRefresh() }
    finally { setBusy(false) }
  }

  const typeBadge = (t) => t === 'complete'
    ? <span className="text-[10px] bg-emerald-100 text-emerald-700 rounded px-1.5 py-0.5">إكمال</span>
    : t === 'spelling'
    ? <span className="text-[10px] bg-sky-100 text-sky-700 rounded px-1.5 py-0.5">تصحيح إملائي</span>
    : <span className="text-[10px] bg-amber-100 text-amber-700 rounded px-1.5 py-0.5">متعدد — اختر يدوياً</span>

  const co = useColumnOrder('insurance.claim.name_review', [
    { key: 'sel', pinned: true, th: 'px-2 py-2 w-8',
      label: <input type="checkbox" title="تحديد الكل / إلغاء تحديد الكل"
        checked={allSelected}
        onChange={e => e.target.checked ? selectAll() : setSel({})} />,
      cell: row => <td className="px-2 py-1.5 text-center">
        <input type="checkbox" checked={sel[row.rx_id] != null} onChange={() => toggle(row)} />
      </td> },
    { key: 'sequence', label: 'م', th: nth('center'), cell: row => <td className="px-2 text-center font-mono text-xs text-gray-500">{row.sequence || '—'}</td> },
    { key: 'date', label: 'التاريخ', th: nth(), cell: row => <td className="px-2 text-xs text-gray-500 whitespace-nowrap">{row.date}</td> },
    { key: 'docnumber', label: 'الإيصال', th: nth(), cell: row => <td className="px-2 text-xs font-mono text-gray-500">#{row.docnumber}</td> },
    { key: 'current_name', label: 'الاسم الحالى', th: nth(), cell: row => <td className="px-2 text-gray-800">{row.current_name}</td> },
    { key: 'type', label: 'النوع', th: nth('center'), cell: row => <td className="px-2 text-center">{typeBadge(row.type)}</td> },
    { key: 'suggestion', label: 'الاقتراح', th: nth(), cell: row => (
      <td className="px-2">
        <div className="flex items-center gap-2 flex-wrap">
          {row.type === 'ambiguous' ? (
            <select value={sel[row.rx_id] ?? ''} onChange={e => setChoice(row.rx_id, e.target.value)}
              className="border border-gray-300 rounded px-2 py-1 text-xs">
              <option value="">— اختر —</option>
              {(row.options || []).map(o => <option key={o} value={o}>{o}</option>)}
            </select>
          ) : (
            <span className="font-medium text-gray-900">{row.suggestion}</span>
          )}
        </div>
      </td>) },
    { key: 'count', label: 'مرات فى السجل', th: nth('center'),
      cell: row => <td className="px-2 text-center text-xs text-gray-500" dir="ltr">{row.count ? `${row.count}×` : '—'}</td> },
    { key: 'actions', pinned: true, th: 'px-2 py-2', cell: row => (
      <td className="px-2 text-left">
        {row.softech_name && row.current_name !== row.softech_name && (
          <button data-tour="insurance-claim-name-review-revert" onClick={() => revertOne(row.rx_id)} disabled={busy}
            title={`استرجاع اسم سوفتك: ${row.softech_name}`}
            className="text-[11px] bg-amber-50 border border-amber-200 text-amber-700 rounded px-1.5 py-0.5">
            ↩ سوفتك
          </button>
        )}
      </td>) },
  ])

  if (loading) return <div className="px-6 py-6 text-sm text-gray-400">جارٍ فحص الأسماء…</div>

  const selCount = Object.values(sel).filter(v => v && v.trim()).length

  return (
    <div className="px-6 py-4">
      {confirmUi}
      <div className="flex items-center justify-between mb-3 flex-wrap gap-2">
        <div>
          <h3 className="font-semibold text-gray-800">مراجعة أسماء المرضى</h3>
          <p className="text-xs text-gray-500">
            اقتراحات آمنة من سجل نفس الجهة: إكمال الاسم رباعياً أو تصحيح الإملاء. الاسم حقل طباعة فقط
            (لا يؤثر على الإجماليات) وقابل للتراجع. الأسماء متعددة الاحتمالات تُترك للاختيار اليدوى تفادياً لأى خطأ.
          </p>
        </div>
        <button onClick={applySel} disabled={busy || selCount === 0} data-tour="insurance-claim-name-review-apply"
          className="px-4 py-2 bg-blue-600 text-white text-sm rounded disabled:opacity-40">
          تطبيق المحدد ({selCount})
        </button>
      </div>
      {msg && <div className="mb-2 text-sm text-blue-700">{msg}</div>}
      {rows.length === 0 ? (
        <div className="text-sm text-green-600 bg-green-50 border border-green-200 rounded-lg p-4">
          ✓ لا توجد أسماء تحتاج إلى تصحيح أو إكمال حسب السجل التاريخى.
        </div>
      ) : (
        <>
        <div className="mb-2 flex gap-2 flex-wrap items-center">
          <button onClick={selectAll} disabled={busy || allSelected} data-tour="insurance-claim-name-review-select-all"
            className="px-3 py-1.5 bg-white border border-gray-300 text-gray-700 text-xs rounded hover:bg-gray-50 disabled:opacity-40">
            تحديد الكل
          </button>
          <button onClick={() => setSel({})} disabled={busy || selCount === 0}
            className="px-3 py-1.5 bg-white border border-gray-300 text-gray-700 text-xs rounded hover:bg-gray-50 disabled:opacity-40">
            إلغاء تحديد الكل
          </button>
          <span className="text-[11px] text-gray-400">
            {rows.length} اسم · الأسماء متعددة الاحتمالات لا تُحدَّد إلا بعد اختيار الاسم يدوياً
          </span>
          <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
        </div>
        <div {...kb.containerProps} data-tour="insurance-claim-name-review-grid"
          className="bg-white rounded-xl border border-gray-200 overflow-auto max-h-[calc(100vh-320px)] outline-none">
        <table className="w-full text-sm">
          <thead className="bg-gray-50 border-b border-gray-200 text-gray-500 text-xs sticky top-0 z-10">
            <tr>{colHeads(co, nameHead)}</tr>
          </thead>
          <tbody className="divide-y divide-gray-100">
            {sorted.map(row => {
              const rp = kb.rowProps(row)
              return (
                <tr key={row.rx_id} {...rp} className={`hover:bg-gray-50 ${rp.className}`}>{colCells(co, row)}</tr>
              )
            })}
          </tbody>
        </table>
        </div>
        </>
      )}
    </div>
  )
}

function ActivityTab({ claimId }) {
  const [data, setData]       = useState(null)
  const [loading, setLoading] = useState(true)
  const [filter, setFilter]   = useState('')

  const load = () => {
    setLoading(true)
    insuranceApi.auditLog(claimId, filter ? { action: filter } : {})
      .then(r => setData(r.data)).catch(() => setData({ events: [], count: 0 }))
      .finally(() => setLoading(false))
  }
  useEffect(() => { load() }, [claimId, filter])

  const events = data?.events || []
  // distinct actions present (for the filter chips)
  const [allActions, setAllActions] = useState([])
  useEffect(() => {
    if (!filter && data?.events) {
      const seen = {}
      data.events.forEach(e => { seen[e.action] = e.action_label })
      setAllActions(Object.entries(seen))
    }
  }, [data, filter])

  const fmtDelta = (b, a) => {
    if (b?.net != null && a?.net != null) {
      const d = Number(a.net) - Number(b.net)
      return <span className={d > 0.005 ? 'text-green-600' : d < -0.005 ? 'text-red-600' : 'text-gray-400'}>
        {' '}({fmt(b.net)} {fa()} {fmt(a.net)}{Math.abs(d) > 0.005 ? `, ${d > 0 ? '+' : ''}${fmt(d)}` : ''})
      </span>
    }
    return null
  }

  return (
    <div className="px-6 py-4">
      <div className="flex items-center justify-between flex-wrap gap-2 mb-3">
        <h3 className="text-sm font-semibold text-gray-700">
          سجل النشاط {data ? <span className="text-gray-400 font-normal">({data.count} حدث)</span> : ''}
        </h3>
        <div className="flex items-center gap-2 flex-wrap">
          <button onClick={() => setFilter('')}
            className={`text-xs px-2 py-1 rounded border ${filter === '' ? 'bg-blue-600 text-white border-blue-600' : 'bg-white text-gray-600 border-gray-300'}`}>الكل</button>
          {allActions.map(([a, label]) => (
            <button key={a} onClick={() => setFilter(a)}
              className={`text-xs px-2 py-1 rounded border ${filter === a ? 'bg-blue-600 text-white border-blue-600' : 'bg-white text-gray-600 border-gray-300 hover:bg-gray-50'}`}>{label}</button>
          ))}
          <button onClick={load} className="text-xs px-2 py-1 rounded border bg-white text-gray-500 border-gray-300 hover:bg-gray-50">↻ تحديث</button>
        </div>
      </div>

      {loading ? (
        <p className="text-gray-400 text-sm text-center py-10">جارٍ التحميل…</p>
      ) : events.length === 0 ? (
        <p className="text-gray-400 text-sm text-center py-10">لا يوجد نشاط مُسجَّل بعد.</p>
      ) : (
        <ol className="relative border-r-2 border-gray-100 pr-4 space-y-0">
          {events.map(e => (
            <li key={e.id} className="relative pb-4">
              <span className="absolute -right-[9px] top-1.5 w-3 h-3 rounded-full bg-white border-2 border-gray-300" />
              <div className="flex items-center gap-2 flex-wrap">
                <span className={`text-[11px] rounded px-1.5 py-0.5 ${_AUDIT_TONE[e.action] || _AUDIT_TONE.other}`}>{e.action_label}</span>
                <span className="text-xs text-gray-400 font-mono">
                  {toLatinDigits(new Date(e.at).toLocaleString('ar-EG'))}
                </span>
                {e.actor && <span className="text-xs text-gray-500">— {e.actor}</span>}
              </div>
              <div className="text-sm text-gray-800 mt-0.5">
                {e.summary}{fmtDelta(e.before, e.after)}
              </div>
              {e.reason && <div className="text-xs text-gray-500 mt-0.5">السبب: {e.reason}</div>}
            </li>
          ))}
        </ol>
      )}
    </div>
  )
}

// ── Revision tab: sortable/filterable flagged lines + manual sign-off ─────────
const _FLAG_META = {
  value:         { icon: '💰', label: 'فرق قيمة', cls: 'bg-rose-50 text-rose-700',
                   tip: 'الإجمالى محسوب من كمية مُقرَّبة (٣ خانات) وقد يخالف قيمة سوفتك الحقيقية' },
  discount:      { icon: '💸', label: 'خصم سوفتك', cls: 'bg-rose-100 text-rose-800',
                   tip: 'خصم سوفتك لهذا الصنف يخالف نسبة الفئة — هذا البند سبب اختلاف صافى الروشتة عن سوفتك' },
  drift:         { icon: '⚠️', label: 'فرق كتالوج', cls: 'bg-amber-50 text-amber-700',
                   tip: 'التصنيف/السعر الحالى فى الكتالوج يختلف عن اللقطة المجمَّدة' },
  softech_class: { icon: '⚑', label: 'تصنيف سوفتك', cls: 'bg-orange-50 text-orange-700',
                   tip: 'تصنيفنا للصنف يخالف تصنيف سوفتك الخام' },
}

function RevisionTab({ claimId }) {
  const [data, setData]       = useState(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving]   = useState(null)
  const [flagFilter, setFlagFilter] = useState('')     // '', 'value', 'drift', 'softech_class'
  const [statusFilter, setStatusFilter] = useState('') // '', 'pending', 'approved'
  const [q, setQ]             = useState('')
  const [noteDraft, setNoteDraft] = useState({})

  const load = () => {
    setLoading(true)
    insuranceApi.flaggedLines(claimId)
      .then(r => setData(r.data)).catch(() => setData({ lines: [], count: 0 }))
      .finally(() => setLoading(false))
  }
  useEffect(() => { load() }, [claimId])

  const review = async (row, approved) => {
    setSaving(row.line_id)
    try {
      await insuranceApi.reviewLine(claimId, row.prescription_id, row.line_id,
        { approved, note: noteDraft[row.line_id] ?? row.review_note ?? '' })
      await load()
    } finally { setSaving(null) }
  }

  const rows = (data?.lines || [])
    .filter(r => !flagFilter || r.flags.includes(flagFilter))
    .filter(r => !statusFilter
      || (statusFilter === 'pending' && !r.review_approved)
      || (statusFilter === 'approved' && r.review_approved))
    .filter(r => !q || wildcardMatch([r.item_name, r.itemcode, r.patient_name, r.docnumber], q))
  const { sorted, headerProps } = useSortableRows(rows, { defaultSort: { key: 'net_amount', dir: 'desc', type: 'number' } })
  // keyboard flow (shared review-grid keys): Enter approves the line and moves on, Space
  // toggles approve / un-approve
  const kb = useGridKeyboard({
    rows: sorted, getKey: r => r.line_id, advanceOnConfirm: true,
    onConfirm: r => { if (!r.review_approved && saving == null) review(r, true) },
    onToggle: r => { if (saving == null) review(r, !r.review_approved) },
  })
  const revHead = key => headerProps(key, ['quantity', 'line_total', 'net_amount', 'sequence', 'docnumber'].includes(key) ? 'number' : key === 'docdate' ? 'date' : 'text')
  const co = useColumnOrder('insurance.claim.revision', [
    { key: 'flags', label: 'العلامات', sort: false, th: 'text-right pb-1 pt-2 px-2', cell: r => (
      <td className="px-2 py-1.5 whitespace-nowrap">
        {r.flags.map(f => (
          <span key={f} title={_FLAG_META[f]?.tip}
            className={`inline-block text-[10px] rounded px-1 ml-0.5 ${_FLAG_META[f]?.cls}`}>
            {_FLAG_META[f]?.icon}
          </span>
        ))}
      </td>) },
    { key: 'itemcode', label: 'الكود', th: 'pb-1 text-right px-2', cell: r => <td className="px-2 py-1.5 font-mono text-gray-500">{r.itemcode}</td> },
    { key: 'item_name', label: 'الصنف', th: 'pb-1 text-right px-2', cell: r => <td className="px-2 py-1.5 text-gray-800">{r.item_name}</td> },
    { key: 'patient_name', label: 'المريض', th: 'pb-1 text-right px-2', cell: r => <td className="px-2 py-1.5 text-gray-600">{r.patient_name || '—'}</td> },
    { key: 'sequence', label: 'م', th: 'pb-1 text-center px-2', cell: r => <td className="px-2 py-1.5 text-center font-mono text-gray-500">{r.sequence || '—'}</td> },
    { key: 'docnumber', label: 'الروشتة', th: 'pb-1 text-right px-2', cell: r => <td className="px-2 py-1.5 font-mono text-gray-500">{r.docnumber}</td> },
    { key: 'branchcode', label: 'الفرع', th: 'pb-1 text-center px-2', cell: r => <td className="px-2 py-1.5 text-center font-mono text-gray-600">{r.branchcode}</td> },
    { key: 'docdate', label: 'التاريخ', th: 'pb-1 text-right px-2', cell: r => <td className="px-2 py-1.5 font-mono text-gray-500 whitespace-nowrap">{r.docdate || '—'}</td> },
    { key: 'quantity', label: 'الكمية', th: 'pb-1 text-left px-2', cell: r => <td className="px-2 py-1.5 text-left font-mono">{r.quantity}</td> },
    { key: 'line_total', label: 'الإجمالى', th: 'pb-1 text-left px-2', cell: r => <td className="px-2 py-1.5 text-left font-mono">{fmt(r.line_total)}</td> },
    { key: 'net_amount', label: 'الصافى', th: 'pb-1 text-left px-2', cell: r => <td className="px-2 py-1.5 text-left font-mono font-semibold">{fmt(r.net_amount)}</td> },
    { key: 'approval', label: 'الاعتماد', pinned: true, th: 'text-center pb-1 pt-2 px-2', cell: r => (
      <td className="px-2 py-1.5 text-center whitespace-nowrap">
        {r.review_approved ? (
          <div className="flex flex-col items-center gap-0.5">
            <button data-tour="insurance-claim-revision-unapprove" onClick={() => review(r, false)} disabled={saving === r.line_id}
              className="text-[11px] text-green-700 bg-green-100 rounded px-2 py-0.5 hover:bg-green-200 disabled:opacity-50">
              ✓ معتمَد
            </button>
            {r.reviewed_by && <span className="text-[9px] text-gray-400">{r.reviewed_by}</span>}
          </div>
        ) : (
          <button onClick={() => review(r, true)} disabled={saving === r.line_id} data-tour="insurance-claim-revision-approve"
            className="text-[11px] bg-blue-600 text-white rounded px-2 py-0.5 hover:bg-blue-700 disabled:opacity-50">
            {saving === r.line_id ? '…' : 'اعتماد'}
          </button>
        )}
      </td>) },
    { key: 'note', label: 'ملاحظة المراجعة', pinned: true, th: 'text-right pb-1 pt-2 px-2', cell: r => (
      <td className="px-2 py-1.5">
        <input
          value={noteDraft[r.line_id] ?? r.review_note ?? ''}
          onChange={e => setNoteDraft(s => ({ ...s, [r.line_id]: e.target.value }))}
          onBlur={e => { if ((e.target.value || '') !== (r.review_note || '')) review(r, r.review_approved) }}
          placeholder="سبب الاعتماد / ملاحظة…"
          className="border border-gray-200 rounded px-2 py-0.5 text-[11px] w-full min-w-[140px]" />
      </td>) },
  ])

  if (loading && !data) return <div className="px-6 py-6 text-sm text-gray-400">جارٍ تحميل البنود المُعلَّمة…</div>

  const chip = (val, cur, set, label) => (
    <button onClick={() => set(cur === val ? '' : val)}
      className={`text-xs px-2 py-1 rounded border ${cur === val
        ? 'bg-blue-600 text-white border-blue-600' : 'bg-white text-gray-600 border-gray-300 hover:bg-gray-50'}`}>{label}</button>
  )

  return (
    <div className="px-6 py-4">
      <div className="flex items-center justify-between flex-wrap gap-2 mb-2">
        <h3 className="text-sm font-semibold text-gray-700">
          مراجعة الفروق {data ? <span className="text-gray-400 font-normal">
            ({data.count} بند مُعلَّم · {data.pending_count} بانتظار الاعتماد · 💰 {data.value_count} فرق قيمة)</span> : ''}
        </h3>
        <span className="flex items-center gap-2">
          <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
          <button onClick={load} className="text-xs px-2 py-1 rounded border bg-white text-gray-500 border-gray-300 hover:bg-gray-50">↻ تحديث</button>
        </span>
      </div>
      <p className="text-[11px] text-gray-400 mb-3 leading-relaxed">
        كل بند به علامة فرق (💰 قيمة قد تخالف سوفتك · ⚠️ فرق عن الكتالوج · ⚑ تصنيف يخالف سوفتك). المراجعة والاعتماد
        تسجيليان فقط ولا يغيّران القيم المجمَّدة أو المستندات المصدَّرة — الهدف توثيق أنك راجعت الفرق ووافقت عليه قبل التسليم.
      </p>

      <div className="flex items-center gap-2 flex-wrap mb-3">
        <span className="text-xs text-gray-400">النوع:</span>
        {chip('value', flagFilter, setFlagFilter, '💰 قيمة')}
        {chip('drift', flagFilter, setFlagFilter, '⚠️ كتالوج')}
        {chip('softech_class', flagFilter, setFlagFilter, '⚑ تصنيف')}
        <span className="text-xs text-gray-400 mr-2">الحالة:</span>
        {chip('pending', statusFilter, setStatusFilter, 'بانتظار الاعتماد')}
        {chip('approved', statusFilter, setStatusFilter, 'معتمَد')}
        <input value={q} onChange={e => setQ(e.target.value)} placeholder="بحث بالصنف/الكود/المريض/الروشتة…"
          className="border border-gray-300 rounded px-2 py-1 text-xs w-56 mr-2" />
        <span className="text-[11px] text-gray-400 mr-auto">⌨ ↑↓ تنقل · Enter اعتماد والتالي · مسافة اعتماد/إلغاء</span>
      </div>

      {sorted.length === 0 ? (
        <p className="text-gray-400 text-sm text-center py-10">
          {data?.count ? 'لا توجد بنود مطابقة للتصفية.' : 'لا توجد بنود بها فروق تحتاج مراجعة. 🎉'}
        </p>
      ) : (
        <div {...kb.containerProps} className={`overflow-x-auto border border-gray-200 rounded-lg ${kb.containerProps.className}`}>
          <table className="w-full text-xs">
            <thead className="bg-gray-50 text-gray-500 border-b">
              <tr>{colHeads(co, revHead)}</tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {sorted.map(r => (
                <tr key={r.line_id} {...kb.rowProps(r)}
                  className={`${r.review_approved ? 'bg-green-50/40' : ''} ${kb.rowProps(r).className}`}>{colCells(co, r)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════════
// SOFTECH RE-PRICE TAB — preview a receipt price edit on HQ+branch, gated apply,
// rebalance the contract client's running balance, and revert. WRITES are disabled
// unless the backend flag INSURANCE_SOFTECH_WRITE_ENABLED is on.
// ═══════════════════════════════════════════════════════════════════════════════
// ── Temporary SOFTECH receipt-date edit (for the 7-day reprint window) ─────────
function SoftechDateEditCard({ claimId, claim, inp }) {
  const [docno, setDocno]   = useState('')
  const [branch, setBranch] = useState('')
  const [newDate, setNewDate] = useState('')
  const [plan, setPlan]     = useState(null)      // previewed, guard-checked date change
  const [typed, setTyped]   = useState('')
  const [reason, setReason] = useState('')
  const [runs, setRuns]     = useState([])
  const [busy, setBusy]     = useState(false)
  const [msg, setMsg]       = useState(null)
  const [choosing, setChoosing] = useState(null)  // run id showing the «سوفتك فقط / النظامين» choice
  const { confirm: confirmInline, ui: confirmUi } = useConfirm()

  const loadRuns = () => insuranceApi.dateEditRuns(claimId).then(r => setRuns(r.data)).catch(() => {})
  useEffect(() => { loadRuns() }, [claimId])   // eslint-disable-line

  const back = () => { setPlan(null); setTyped(''); setReason('') }
  const preview = async () => {
    if (!docno.trim() || !branch.trim() || !newDate) return
    setBusy(true); setMsg(null)
    try {
      const { data } = await insuranceApi.dateEditPlan(claimId, { docno: docno.trim(), branch: branch.trim(), new_date: newDate })
      setPlan(data); setTyped(''); setReason('')
    } catch (e) { setMsg({ err: e.response?.data?.error || 'تعذّرت المعاينة' }) }
    finally { setBusy(false) }
  }
  const apply = async () => {
    setBusy(true); setMsg(null)
    try {
      const { data } = await insuranceApi.dateEditPlanApply(claimId, plan.id, { confirm_text: typed.trim(), reason })
      setMsg({ ok: `تم توحيد التاريخ (الإيصال + المطالبة): ${data.old_date} ${fa()} ${data.new_date}. اطبع الإيصال الآن ثم استرجع تاريخ الإيصال من الشريط بالأعلى (يبقى تاريخ المطالبة مصححاً).` })
      back(); loadRuns()
    } catch (e) { setMsg({ err: e.response?.data?.error || 'تعذّر التطبيق' }) }
    finally { setBusy(false) }
  }
  const revert = async (r, target) => {
    const what = target === 'softech'
      ? `استرجاع تاريخ الإيصال #${r.docnumber} فى سوفتك فقط؟ يبقى التاريخ المعدّل ظاهراً فى مستنداتنا حتى تلغيه.`
      : `استرجاع تاريخ الإيصال #${r.docnumber} فى سوفتك وإلغاء التعديل من مستنداتنا؟`
    if (!await confirmInline(what)) return
    setChoosing(null); setBusy(true); setMsg(null)
    try { await insuranceApi.dateEditRevert(claimId, r.id, target); setMsg({ ok: 'تم استرجاع التاريخ الأصلى.' }); loadRuns(); _notifyLineEdit() }
    catch (e) { setMsg({ err: e.response?.data?.error || 'تعذّر الاسترجاع' }) }
    finally { setBusy(false) }
  }
  const revertOverlay = async (r) => {
    if (!await confirmInline(`إلغاء تعديل تاريخ الإيصال #${r.docnumber} من مستنداتنا؟ (لا كتابة على سوفتك)`)) return
    setBusy(true); setMsg(null)
    try { await insuranceApi.dateEditRevertOverlay(claimId, r.id); setMsg({ ok: 'أُلغى التعديل من مستنداتنا.' }); loadRuns(); _notifyLineEdit() }
    catch (e) { setMsg({ err: e.response?.data?.error || 'تعذّر الإلغاء' }) }
    finally { setBusy(false) }
  }

  const open = runs.filter(r => r.status === 'applied' || _overlayOn(r))
  const daysOpen = (r) => Math.floor((Date.now() - new Date(r.applied_at).getTime()) / 86400000)
  const issues = plan?.issues || []
  const typedOk = plan && typed.trim().replace(/^#/, '') === String(plan.docno)
  const reasonOk = !plan?.needs_reason || reason.trim().length >= (plan?.reason_min_chars || 10)
  const editable = ['draft', 'ready'].includes(claim?.status)
  const canApply = plan && !plan.blocked && plan.write_enabled && editable && typedOk && reasonOk && !busy
  const pill = (done, current) => done ? 'done' : current ? 'current' : 'todo'

  return (
    <div className="bg-white border border-purple-200 rounded-xl p-4">
      {confirmUi}
      <div className="text-sm font-medium text-purple-800 mb-1">📅 تعديل تاريخ الإيصال (مؤقت — للطباعة ثم الاسترجاع)</div>
      <p className="text-[11px] text-gray-500 mb-3">
        عند إعادة إدخال روشتة مُرتجعة كفاتورة جديدة تأخذ تاريخ اليوم، اضبط التاريخ المطبوع ليقع ضمن ٧ أيام من تاريخ الروشتة الفعلى،
        اطبع النسخة الجديدة، ثم استرجع تاريخ الإيصال الأصلى.
        <br/>عند التطبيق: يُوحَّد التاريخ على <b>الإيصال (HQ + الفرع)</b> و<b>المطالبة (motalba)</b>.
        عند الاسترجاع: يُعاد <b>تاريخ الإيصال فقط</b> — بينما يبقى تاريخ المطالبة على القيمة المصححة. (لا يُمَس وقت المعاملة.)
        <br/>التاريخ المعدّل يظهر أيضاً فى مستنداتنا. الاسترجاع يتيح الاختيار: <b>سوفتك فقط</b> (يبقى التاريخ المعدّل فى مستنداتنا) أو <b>النظامين</b>.
      </p>

      {open.length > 0 && (
        <div className="mb-3 rounded-lg border border-amber-300 bg-amber-50 p-2.5" data-tour="insurance-claim-date-open-edits">
          <div className="text-xs font-semibold text-amber-800 mb-1">⚠ {open.length} إيصال تاريخه مُعدَّل ولم يُسترجع بالكامل — استرجعه بعد الطباعة</div>
          {open.map(r => (
            <div key={r.id} className="text-xs py-0.5 border-b border-amber-100 last:border-0">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <span>
                  {r.sequence ? <span className="font-mono text-gray-500">م {r.sequence} · </span> : null}
                  <span className="font-mono">#{r.docnumber}</span> فرع {r.branch} · {r.old_date} {fa()} {r.new_date}
                  {r.status === 'applied'
                    ? <span className={daysOpen(r) >= 1 ? 'text-red-600' : 'text-gray-500'}> · منذ {daysOpen(r) === 0 ? 'اليوم' : `${daysOpen(r)} يوم`}</span>
                    : <span className="px-1.5 mr-1 rounded bg-blue-100 text-blue-800">سوفتك مُسترجَع — التاريخ ظاهر بمستنداتنا</span>}
                </span>
                <span className="flex items-center gap-1">
                  {r.status === 'applied' && choosing !== r.id && (
                    <button data-tour="insurance-claim-date-revert" onClick={() => setChoosing(r.id)} disabled={busy}
                      className="text-[11px] px-2 py-0.5 rounded border border-red-300 text-red-600 hover:bg-red-50">↩ استرجاع التاريخ</button>
                  )}
                  {r.status === 'reverted' && _overlayOn(r) && (
                    <button data-tour="insurance-claim-date-revert-overlay" onClick={() => revertOverlay(r)} disabled={busy}
                      className="text-[11px] px-2 py-0.5 rounded border border-blue-300 text-blue-700 hover:bg-blue-50">إلغاء التعديل من مستنداتنا</button>
                  )}
                </span>
              </div>
              {choosing === r.id && (
                <div className="mt-1 flex items-center gap-1.5 flex-wrap" data-tour="insurance-claim-date-revert-choice">
                  <span className="text-gray-600">استرجاع من:</span>
                  <button data-tour="insurance-claim-date-revert-softech" onClick={() => revert(r, 'softech')} disabled={busy}
                    className="text-[11px] px-2 py-0.5 rounded border border-red-300 text-red-600 hover:bg-red-50">استرجاع سوفتك فقط</button>
                  <button data-tour="insurance-claim-date-revert-both" onClick={() => revert(r, 'both')} disabled={busy}
                    className="text-[11px] px-2 py-0.5 rounded bg-red-600 text-white hover:bg-red-700">استرجاع النظامين</button>
                  <button onClick={() => setChoosing(null)} className="text-[11px] text-gray-500 hover:underline">إلغاء</button>
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      <StepPills steps={[
        { label: 'الإيصال والتاريخ', state: pill(!!plan, !plan) },
        { label: 'معاينة', state: pill(plan && !plan.blocked, !!plan && plan.blocked) },
        { label: 'تأكيد', state: pill(false, !!plan && !plan.blocked) },
      ]} />
      <fieldset disabled={!!plan || busy} className="flex flex-wrap items-end gap-2">
        <label className="text-xs text-gray-500">رقم الإيصال<input className={`${inp} w-32 block mt-0.5`} dir="ltr" value={docno} onChange={e => setDocno(e.target.value)} /></label>
        <label className="text-xs text-gray-500">الفرع<input className={`${inp} w-24 block mt-0.5`} dir="ltr" value={branch} onChange={e => setBranch(e.target.value)} /></label>
        <label className="text-xs text-gray-500">التاريخ الجديد<input type="date" className={`${inp} w-40 block mt-0.5`} value={newDate} onChange={e => setNewDate(e.target.value)} /></label>
        <button onClick={preview} disabled={!docno.trim() || !branch.trim() || !newDate} data-tour="insurance-claim-date-preview"
          className="px-3 py-1.5 bg-gray-800 text-white text-sm rounded disabled:opacity-50">معاينة — قراءة فقط</button>
      </fieldset>

      {plan && (
        <div className="mt-3 rounded-lg border-2 border-purple-200 p-3 space-y-2 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            {plan.sequence ? <span className="px-2 py-0.5 rounded bg-gray-100 font-mono">م {plan.sequence}</span> : null}
            <span className="px-2 py-0.5 rounded bg-gray-100"><span className="font-mono">#{plan.docno}</span> فرع {plan.branch}</span>
            {plan.patient && <span className="text-gray-700">{plan.patient}</span>}
            <span className="font-mono text-gray-800">{plan.current_date} {fa()} <b>{plan.new_date}</b></span>
            <span className={plan.branch_reachable ? 'text-green-600' : 'text-red-600'}>الفرع {plan.branch_reachable ? 'متصل' : 'غير متاح'}</span>
            <button onClick={back} disabled={busy} className="mr-auto text-blue-600 hover:underline">← رجوع للتعديل</button>
          </div>
          {issues.length === 0
            ? <div className="text-green-600">✓ التاريخ سليم</div>
            : issues.map((i, k) => <div key={k} className={`border rounded px-2 py-1 ${_issueCls(i.level)}`}>{i.message}</div>)}
          {plan.blocked ? (
            <div className="rounded border border-red-300 bg-red-50 p-2 text-red-700">⛔ لا يمكن التطبيق — ارجع للتعديل وصحّح.</div>
          ) : (
            <div className="rounded border border-purple-200 bg-purple-50/40 p-2 space-y-2" data-tour="insurance-claim-date-confirm">
              <div className="text-purple-900">سيتغيّر التاريخ المطبوع على HQ والفرع وفى المطالبة (motalba). الاسترجاع يعيد تاريخ الإيصال فقط.</div>
              {!plan.write_enabled && <div className="text-red-700">الكتابة إلى سوفتك معطّلة على هذا السيرفر.</div>}
              {!editable && <div className="text-red-700">المطالبة ليست مسودة/جاهزة — التعديل محظور.</div>}
              {plan.needs_reason && (
                <label className="block text-amber-800">سبب تجاوز التحذيرات (إلزامى، {plan.reason_min_chars} أحرف على الأقل)
                  <textarea rows={2} value={reason} onChange={e => setReason(e.target.value)}
                    className="mt-1 w-full border border-amber-300 rounded px-2 py-1 text-sm" /></label>
              )}
              <div className="flex flex-wrap items-end gap-2">
                <label className="text-gray-700">للتأكيد اكتب رقم الإيصال: <b className="font-mono">{plan.docno}</b>
                  <input value={typed} onChange={e => setTyped(e.target.value)} dir="ltr" inputMode="numeric"
                    data-tour="insurance-claim-date-confirm-docno"
                    className={`block mt-1 w-32 border rounded px-2 py-1.5 text-sm text-center font-mono ${typed && !typedOk ? 'border-red-400' : 'border-gray-300'}`} /></label>
                <button onClick={apply} disabled={!canApply} data-tour="insurance-claim-date-apply"
                  className="px-4 py-2 bg-purple-600 text-white text-sm rounded-lg hover:bg-purple-700 disabled:opacity-40">
                  {busy ? 'جارٍ الكتابة…' : 'تطبيق التاريخ على سوفتك'}</button>
              </div>
            </div>
          )}
        </div>
      )}

      {msg?.ok && <div className="mt-2 text-xs text-green-700">{msg.ok}</div>}
      {msg?.err && <div className="mt-2 text-xs text-red-600">{msg.err}</div>}
      {runs.length > 0 && (
        <details className="mt-3 border-t border-gray-100 pt-2">
          <summary className="text-xs font-medium text-gray-600 cursor-pointer">سجل تعديلات التاريخ ({runs.length})</summary>
          {runs.map(r => (
            <div key={r.id} className="text-xs flex items-center justify-between border-b border-gray-100 py-1">
              <span>{r.sequence ? <span className="font-mono text-gray-500">م {r.sequence} · </span> : null}
                <span className="font-mono">#{r.docnumber}</span> فرع {r.branch} · {r.old_date} {fa()} {r.new_date}
                {r.status === 'applied' && <span className="text-amber-600"> · لم يُسترجع</span>}
                {r.status === 'reverted' && <span className="text-gray-400"> · مُسترجَع</span>}
                {r.status === 'failed' && <span className="text-red-500" title={r.error}> · فشل</span>}
                {r.reason && <span className="text-gray-400" title={r.reason}> · ✎ سبب</span>}
              </span>
            </div>
          ))}
        </details>
      )}
    </div>
  )
}

// ── Temporary SOFTECH receipt line-edit (replace / qty / price — print, then revert; add+omit refused, audit INS-1) ──
// The backend computes every total and runs every guard; this card only collects the
// ops, displays the read-only preview and the typed confirmation.
const LINE_EDIT_CHANGED = 'insurance-lineedit-changed'
// an overlay counts only on an applied or SOFTECH-reverted run (never a failed/applying one)
const _overlayOn = (r) => !!r.overlay_active && ['applied', 'reverted'].includes(r.status)
const _notifyLineEdit = () => window.dispatchEvent(new Event(LINE_EDIT_CHANGED))

function LineItemPicker({ onPick, onCancel }) {
  return (
    <div className="mt-1 p-2 border border-blue-200 rounded bg-blue-50/40" data-tour="insurance-claim-lineedit-item-search">
      <ItemSearchWidget mode="single" autoFocus placeholder="ابحث بالاسم أو الكود…"
        onSelect={(it) => { if (it?.softech_id) onPick(it) }} />
      <button onClick={onCancel} className="mt-1 text-[11px] text-gray-500 hover:underline">إلغاء</button>
    </div>
  )
}

function SoftechLineEditCard({ claimId, claim, inp }) {
  const { confirm: confirmInline, ui: confirmUi } = useConfirm()
  const [docno, setDocno]   = useState('')
  const [branch, setBranch] = useState('')
  const [lines, setLines]   = useState(null)      // receipt lines (loaded read-only)
  const [edits, setEdits]   = useState({})        // line index → {op:'omit'} | {op:'replace', to, name, qty, price}
  const [adds, setAdds]     = useState([])        // [{itemcode, name, qty, price}]
  const [picking, setPicking] = useState(null)    // line index | 'add'
  const [plan, setPlan]     = useState(null)
  const [typed, setTyped]   = useState('')
  const [reason, setReason] = useState('')
  const [runs, setRuns]     = useState([])
  const [busy, setBusy]     = useState(false)
  const [msg, setMsg]       = useState(null)
  const [choosing, setChoosing] = useState(null)  // run id showing the revert-target choice

  const loadRuns = () => insuranceApi.lineEditRuns(claimId).then(r => setRuns(r.data || [])).catch(() => {})
  useEffect(() => { loadRuns() }, [claimId])   // eslint-disable-line -- loadRuns is re-created each render; refetch on claim change only

  // the preview expires server-side after plan.expires_in seconds: count down, then go back to edit mode
  const [left, setLeft] = useState(null)
  useEffect(() => {
    if (!plan || plan.expires_in == null) { setLeft(null); return undefined }
    const deadline = Date.now() + plan.expires_in * 1000
    const tick = () => {
      const s = Math.max(0, Math.round((deadline - Date.now()) / 1000))
      setLeft(s)
      if (s === 0) { setPlan(null); setTyped(''); setReason(''); setMsg({ warn: 'انتهت صلاحية المعاينة — اضغط «معاينة» من جديد.' }) }
    }
    tick()
    const t = setInterval(tick, 1000)
    return () => clearInterval(t)
  }, [plan])

  const reset = () => { setLines(null); setEdits({}); setAdds([]); setPicking(null); setPlan(null); setTyped(''); setReason('') }
  const back = () => { setPlan(null); setTyped(''); setReason('') }

  const loadLines = async () => {
    if (!docno.trim() || !branch.trim()) return
    setBusy(true); setMsg(null)
    try {
      const { data } = await insuranceApi.lineEditReceiptLines(claimId, docno.trim(), branch.trim())
      setLines(data.lines || []); setEdits({}); setAdds([]); setPlan(null)
    } catch (e) { setMsg({ err: e.response?.data?.error || 'تعذّر جلب البنود' }) }
    finally { setBusy(false) }
  }

  const setEdit = (i, v) => setEdits(p => { const n = { ...p }; if (v) n[i] = v; else delete n[i]; return n })
  const patchEdit = (i, k, v) => setEdits(p => ({ ...p, [i]: { ...p[i], [k]: v } }))
  const patchAdd = (k, i, v) => setAdds(p => p.map((a, j) => j === k ? { ...a, [i]: v } : a))

  const buildOps = () => {
    const ops = []
    Object.entries(edits).forEach(([i, e]) => {
      const ln = lines[Number(i)]
      const flag = ln.dblitemflag != null ? { dblitemflag: ln.dblitemflag } : {}
      if (e.op === 'omit') ops.push({ op: 'omit', itemcode: ln.itemcode, ...flag })
      else if (e.op === 'replace' && e.to) ops.push({ op: 'replace', from: ln.itemcode, ...flag, to: e.to, qty: e.qty, price: e.price })
    })
    adds.forEach(a => ops.push({ op: 'add', itemcode: a.itemcode, qty: a.qty, price: a.price }))
    return ops
  }
  const ops = lines ? buildOps() : []

  const preview = async () => {
    if (!ops.length) return
    setBusy(true); setMsg(null)
    try {
      const { data } = await insuranceApi.lineEditPlan(claimId, { docno: docno.trim(), branch: branch.trim(), ops })
      setPlan(data); setTyped(''); setReason('')
    } catch (e) { setMsg({ err: e.response?.data?.error || 'تعذّرت المعاينة' }) }
    finally { setBusy(false) }
  }
  const apply = async () => {
    setBusy(true); setMsg(null)
    try {
      const { data } = await insuranceApi.lineEditApply(claimId, plan.id, { confirm_text: typed.trim(), reason })
      setMsg({ ok: `تم تعديل بنود الإيصال #${plan.docno} (فرق الصافى ${data.net_delta}). أعد طباعة الإيصال من سوفتك الآن — ومستنداتنا تطبع بالتعديل أيضاً — ثم استرجع من السجل بالأسفل.`,
               warn: data.warning })
      reset(); loadRuns(); _notifyLineEdit()
    } catch (e) { setMsg({ err: e.response?.data?.error || 'تعذّر التطبيق' }) }
    finally { setBusy(false) }
  }
  const revert = async (run, target) => {
    const what = target === 'softech'
      ? `استرجاع بنود الإيصال #${run.docnumber} فى سوفتك فقط؟ يبقى التعديل ظاهراً فى مستنداتنا حتى تلغيه.`
      : `استرجاع بنود الإيصال #${run.docnumber} فى سوفتك وإلغاء التعديل من مستنداتنا؟`
    if (!await confirmInline(what)) return
    setChoosing(null); setBusy(true); setMsg(null)
    try { await insuranceApi.lineEditRevert(claimId, run.id, target); setMsg({ ok: 'تم الاسترجاع.' }); loadRuns(); _notifyLineEdit() }
    catch (e) { setMsg({ err: e.response?.data?.error || 'تعذّر الاسترجاع' }) }
    finally { setBusy(false) }
  }
  const revertOverlay = async (run) => {
    if (!await confirmInline(`إلغاء تعديل الإيصال #${run.docnumber} من مستنداتنا؟ (لا كتابة على سوفتك)`)) return
    setBusy(true); setMsg(null)
    try { await insuranceApi.lineEditRevertOverlay(claimId, run.id); setMsg({ ok: 'أُلغى التعديل من مستنداتنا.' }); loadRuns(); _notifyLineEdit() }
    catch (e) { setMsg({ err: e.response?.data?.error || 'تعذّر الإلغاء' }) }
    finally { setBusy(false) }
  }

  const open = runs.filter(r => r.status === 'applied' || _overlayOn(r))
  const issues = plan?.issues || []
  const typedOk = plan && typed.trim().replace(/^#/, '') === String(plan.docno)
  const reasonOk = !plan?.needs_reason || reason.trim().length >= (plan?.reason_min_chars || 10)
  const editable = ['draft', 'ready'].includes(claim?.status)
  const canApply = plan && !plan.blocked && plan.write_enabled && editable && typedOk && reasonOk && !busy
  const pill = (done, current) => done ? 'done' : current ? 'current' : 'todo'
  const opLabel = { replace: 'استبدال', omit: 'حذف', add: 'إضافة' }
  const statusBadge = (r) => {
    if (r.status === 'applied') return <span className="px-1.5 rounded bg-amber-100 text-amber-800">مُطبَّق على سوفتك</span>
    if (r.status === 'failed') return <span className="px-1.5 rounded bg-red-100 text-red-700" title={r.error}>فشل</span>
    if (_overlayOn(r)) return <span className="px-1.5 rounded bg-blue-100 text-blue-800">سوفتك مُسترجَع — التعديل ظاهر بمستنداتنا</span>
    return <span className="px-1.5 rounded bg-gray-100 text-gray-500">مُسترجَع</span>
  }
  const runOps = (r) => (r.ops || []).map(o => o.op === 'replace' ? `${o.from} ${fa()} ${o.to}` : `${opLabel[o.op] || o.op} ${o.itemcode}`).join('، ')

  return (
    <div className="bg-white border border-purple-200 rounded-xl p-4" data-tour="insurance-claim-lineedit-card">
      {confirmUi}
      <div className="text-sm font-medium text-purple-800 mb-1">✎ تعديل بنود الإيصال — مؤقت للطباعة ثم الاسترجاع</div>
      <p className="text-[11px] text-gray-500 mb-3">
        استبدل صنفاً أو احذف بنداً أو أضف صنفاً على إيصال سوفتك، اطبع النسخة المعدّلة، ثم استرجع.
        كل الإجماليات تُحسب على الخادم وتُعرض للمعاينة قبل أى كتابة.
        <br/>الاسترجاع يتيح الاختيار: <b>سوفتك فقط</b> (يبقى التعديل فى مستنداتنا) أو <b>النظامين</b>.
      </p>

      {open.length > 0 && (
        <div className="mb-3 rounded-lg border border-amber-300 bg-amber-50 p-2.5" data-tour="insurance-claim-lineedit-open-edits">
          <div className="text-xs font-semibold text-amber-800 mb-1">⚠ {open.length} إيصال ببنود مُعدَّلة لم يُسترجع بالكامل</div>
          {open.map(r => (
            <div key={r.id} className="text-xs py-1 border-b border-amber-100 last:border-0">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <span>
                  {r.sequence ? <span className="font-mono text-gray-500">م {r.sequence} · </span> : null}
                  <span className="font-mono">#{r.docnumber}</span> فرع {r.branch} · {runOps(r)} · Δ <span className="font-mono">{r.net_delta}</span> · {statusBadge(r)}
                </span>
                <span className="flex items-center gap-1">
                  {r.status === 'applied' && choosing !== r.id && (
                    <button data-tour="insurance-claim-lineedit-revert" onClick={() => setChoosing(r.id)} disabled={busy}
                      className="text-[11px] px-2 py-0.5 rounded border border-red-300 text-red-600 hover:bg-red-50">↩ استرجاع</button>
                  )}
                  {r.status === 'reverted' && _overlayOn(r) && (
                    <button data-tour="insurance-claim-lineedit-revert-overlay" onClick={() => revertOverlay(r)} disabled={busy}
                      className="text-[11px] px-2 py-0.5 rounded border border-blue-300 text-blue-700 hover:bg-blue-50">إلغاء التعديل من مستنداتنا</button>
                  )}
                </span>
              </div>
              {choosing === r.id && (
                <div className="mt-1 flex items-center gap-1.5 flex-wrap" data-tour="insurance-claim-lineedit-revert-choice">
                  <span className="text-gray-600">استرجاع من:</span>
                  <button data-tour="insurance-claim-lineedit-revert-softech" onClick={() => revert(r, 'softech')} disabled={busy}
                    className="text-[11px] px-2 py-0.5 rounded border border-red-300 text-red-600 hover:bg-red-50">استرجاع سوفتك فقط</button>
                  <button data-tour="insurance-claim-lineedit-revert-both" onClick={() => revert(r, 'both')} disabled={busy}
                    className="text-[11px] px-2 py-0.5 rounded bg-red-600 text-white hover:bg-red-700">استرجاع النظامين</button>
                  <button onClick={() => setChoosing(null)} className="text-[11px] text-gray-500 hover:underline">إلغاء</button>
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      <StepPills steps={[
        { label: 'الإيصال والبنود', state: pill(!!plan, !plan) },
        { label: 'معاينة', state: pill(plan && !plan.blocked, !!plan && plan.blocked) },
        { label: 'تأكيد', state: pill(false, !!plan && !plan.blocked) },
      ]} />
      <fieldset disabled={!!plan || busy} className="space-y-2">
        <div className="flex flex-wrap items-end gap-2">
          <label className="text-xs text-gray-500">رقم الإيصال<input className={`${inp} w-32 block mt-0.5`} dir="ltr" value={docno}
            data-tour="insurance-claim-lineedit-docno" onChange={e => { setDocno(e.target.value); setLines(null) }} /></label>
          <label className="text-xs text-gray-500">الفرع<input className={`${inp} w-24 block mt-0.5`} dir="ltr" value={branch}
            data-tour="insurance-claim-lineedit-branch" onChange={e => { setBranch(e.target.value); setLines(null) }} /></label>
          <button onClick={loadLines} disabled={!docno.trim() || !branch.trim()} data-tour="insurance-claim-lineedit-load"
            className="px-3 py-1.5 border border-gray-300 text-sm rounded hover:bg-gray-50 disabled:opacity-50">عرض بنود الإيصال</button>
        </div>

        {lines && (
          <div className="border border-gray-200 rounded-lg overflow-hidden" data-tour="insurance-claim-lineedit-lines">
            {lines.length === 0 && <div className="p-2 text-xs text-gray-500">لا توجد بنود على هذا الإيصال.</div>}
            {lines.map((ln, i) => {
              const e = edits[i]
              return (
                <div key={i} className={`p-2 text-xs border-b border-gray-100 ${e?.op === 'omit' ? 'bg-red-50/50' : e ? 'bg-purple-50/40' : ''}`}>
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className={`font-mono ${e?.op === 'omit' ? 'line-through text-gray-400' : ''}`}>{ln.itemcode}</span>
                    {lines.filter(o => o.itemcode === ln.itemcode).length > 1 && <span className="px-1 rounded bg-gray-100 text-gray-500">سطر {ln.dblitemflag}</span>}
                    <span className={e?.op === 'omit' ? 'line-through text-gray-400' : 'text-gray-800'}>{ln.item_name}</span>
                    <span className="text-gray-500">كمية {ln.qty} · سعر {ln.itemsaleprice} · صافى {ln.transprice_total}</span>
                    <span className="mr-auto flex gap-1">
                      <button data-tour="insurance-claim-lineedit-replace" onClick={() => setPicking(i)}
                        className={`px-2 py-0.5 rounded border ${e?.op === 'replace' ? 'bg-purple-600 text-white border-purple-600' : 'border-purple-300 text-purple-700 hover:bg-purple-50'}`}>استبدال</button>
                      {e && <button onClick={() => setEdit(i, null)} className="px-2 py-0.5 text-gray-500 hover:underline">تراجع</button>}
                    </span>
                  </div>
                  {e?.op === 'replace' && (
                    <div className="mt-1 flex items-end gap-2 flex-wrap">
                      <span className="text-purple-800">{fa()} <span className="font-mono">{e.to}</span> {e.name}</span>
                      <label className="text-gray-500">الكمية<input className={`${inp} w-20 block`} dir="ltr" value={e.qty}
                        data-tour="insurance-claim-lineedit-qty" onChange={ev => patchEdit(i, 'qty', ev.target.value)} /></label>
                      <label className="text-gray-500">السعر<input className={`${inp} w-24 block`} dir="ltr" value={e.price}
                        data-tour="insurance-claim-lineedit-price" onChange={ev => patchEdit(i, 'price', ev.target.value)} /></label>
                    </div>
                  )}
                  {picking === i && (
                    <LineItemPicker onCancel={() => setPicking(null)}
                      onPick={(it) => { setEdit(i, { op: 'replace', to: String(it.softech_id), name: it.name, qty: ln.qty, price: it.pack_price != null ? String(it.pack_price) : '' }); setPicking(null) }} />
                  )}
                </div>
              )
            })}
            {adds.map((a, k) => (
              <div key={`a${k}`} className="p-2 text-xs border-b border-gray-100 bg-green-50/50 flex items-end gap-2 flex-wrap">
                <span className="text-green-800">+ <span className="font-mono">{a.itemcode}</span> {a.name}</span>
                <label className="text-gray-500">الكمية<input className={`${inp} w-20 block`} dir="ltr" value={a.qty}
                  data-tour="insurance-claim-lineedit-add-qty" onChange={ev => patchAdd(k, 'qty', ev.target.value)} /></label>
                <label className="text-gray-500">السعر<input className={`${inp} w-24 block`} dir="ltr" value={a.price}
                  data-tour="insurance-claim-lineedit-add-price" onChange={ev => patchAdd(k, 'price', ev.target.value)} /></label>
                <button onClick={() => setAdds(p => p.filter((_, j) => j !== k))} className="text-gray-500 hover:underline">إزالة</button>
              </div>
            ))}
            <div className="p-2 flex items-center gap-2">
              <span className="text-xs text-gray-500">الحذف والإضافة متوقفان: سوفتك يسجّل أى بند يُدخل كبيع ويخصمه من المخزون.</span>
              <button onClick={preview} disabled={!ops.length} data-tour="insurance-claim-lineedit-preview"
                className="mr-auto px-3 py-1.5 bg-gray-800 text-white text-sm rounded disabled:opacity-50">معاينة — قراءة فقط ({ops.length})</button>
            </div>
            {picking === 'add' && (
              <div className="px-2 pb-2">
                <LineItemPicker onCancel={() => setPicking(null)}
                  onPick={(it) => { setAdds(p => [...p, { itemcode: String(it.softech_id), name: it.name, qty: '1', price: it.pack_price != null ? String(it.pack_price) : '' }]); setPicking(null) }} />
              </div>
            )}
          </div>
        )}
      </fieldset>

      {plan && (
        <div className="mt-3 rounded-lg border-2 border-purple-200 p-3 space-y-2 text-xs" data-tour="insurance-claim-lineedit-plan">
          <div className="flex flex-wrap items-center gap-2">
            <span className="px-2 py-0.5 rounded bg-gray-100"><span className="font-mono">#{plan.docno}</span> فرع {plan.branch}</span>
            <span className="font-mono text-gray-800">الإجمالى {plan.current_docvalue} {fa()} <b>{plan.new_docvalue ?? '—'}</b></span>
            <span className="font-mono">فرق الصافى <b>{plan.net_delta}</b></span>
            <button onClick={back} disabled={busy} className="mr-auto text-blue-600 hover:underline">← رجوع للتعديل</button>
          </div>
          {left != null && (
            <div className="text-[11px] text-gray-500" data-tour="insurance-claim-lineedit-expires">
              تنتهى صلاحية المعاينة خلال {Math.floor(left / 60)}:{String(left % 60).padStart(2, '0')}</div>
          )}
          {(plan.diff || []).length > 0 && (
            <table className="w-full text-[11px] border border-gray-100">
              <thead className="bg-gray-50 text-gray-600"><tr>
                <th className="p-1 text-right">العملية</th><th className="p-1 text-right">الصنف</th>
                <th className="p-1 text-right">الكمية</th><th className="p-1 text-right">السعر</th><th className="p-1 text-right">Δ صافى</th></tr></thead>
              <tbody>
                {plan.diff.map((d, k) => (
                  <tr key={k} className="border-t border-gray-100">
                    <td className="p-1">{opLabel[d.op] || d.op}</td>
                    <td className="p-1 font-mono">{d.op === 'replace' ? <>{d.from} {fa()} {d.to}</> : d.itemcode}</td>
                    <td className="p-1 font-mono">{d.old_qty != null ? <>{d.old_qty} {fa()} {d.qty}</> : d.qty}</td>
                    <td className="p-1 font-mono">{d.old_price != null ? <>{d.old_price} {fa()} {d.price}</> : (d.price ?? '—')}</td>
                    <td className="p-1 font-mono">{d.net_delta}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {issues.length === 0
            ? <div className="text-green-600">✓ لا ملاحظات</div>
            : issues.map((i, k) => <div key={k} className={`border rounded px-2 py-1 ${_issueCls(i.level)}`}>{i.message}</div>)}
          {plan.blocked ? (
            <div className="rounded border border-red-300 bg-red-50 p-2 text-red-700">⛔ لا يمكن التطبيق — ارجع للتعديل وصحّح.</div>
          ) : (
            <div className="rounded border border-purple-200 bg-purple-50/40 p-2 space-y-2" data-tour="insurance-claim-lineedit-confirm">
              <div className="text-purple-900">ستتغيّر بنود الإيصال وإجمالياته على HQ والفرع وفى المطالبة (motalba)، مؤقتاً حتى الاسترجاع.</div>
              {!plan.write_enabled && <div className="text-red-700">الكتابة إلى سوفتك معطّلة على هذا السيرفر — المعاينة متاحة فقط.</div>}
              {!editable && <div className="text-red-700">المطالبة ليست مسودة/جاهزة — التعديل محظور.</div>}
              {plan.needs_reason && (
                <label className="block text-amber-800">سبب تجاوز التحذيرات (إلزامى، {plan.reason_min_chars} أحرف على الأقل)
                  <textarea rows={2} value={reason} onChange={e => setReason(e.target.value)} data-tour="insurance-claim-lineedit-reason"
                    className="mt-1 w-full border border-amber-300 rounded px-2 py-1 text-sm" /></label>
              )}
              <div className="flex flex-wrap items-end gap-2">
                <label className="text-gray-700">للتأكيد اكتب رقم الإيصال: <b className="font-mono">{plan.docno}</b>
                  <input value={typed} onChange={e => setTyped(e.target.value)} dir="ltr" inputMode="numeric"
                    data-tour="insurance-claim-lineedit-confirm-docno"
                    className={`block mt-1 w-32 border rounded px-2 py-1.5 text-sm text-center font-mono ${typed && !typedOk ? 'border-red-400' : 'border-gray-300'}`} /></label>
                <button onClick={apply} disabled={!canApply} data-tour="insurance-claim-lineedit-apply"
                  className="px-4 py-2 bg-purple-600 text-white text-sm rounded-lg hover:bg-purple-700 disabled:opacity-40">
                  {busy ? 'جارٍ الكتابة…' : 'تطبيق التعديل على سوفتك'}</button>
              </div>
            </div>
          )}
        </div>
      )}

      {msg?.ok && <div className="mt-2 text-xs text-green-700" data-tour="insurance-claim-lineedit-print-hint">🖨 {msg.ok}</div>}
      {msg?.warn && <div className="mt-1 text-xs text-amber-700">⚠ {msg.warn}</div>}
      {msg?.err && <div className="mt-2 text-xs text-red-600">{msg.err}</div>}
      {runs.length > 0 && (
        <details className="mt-3 border-t border-gray-100 pt-2" data-tour="insurance-claim-lineedit-runs">
          <summary className="text-xs font-medium text-gray-600 cursor-pointer">سجل تعديلات البنود ({runs.length})</summary>
          {runs.map(r => (
            <div key={r.id} className="text-xs border-b border-gray-100 py-1">
              {r.sequence ? <span className="font-mono text-gray-500">م {r.sequence} · </span> : null}
              <span className="font-mono">#{r.docnumber}</span> فرع {r.branch} · {runOps(r)} · Δ <span className="font-mono">{r.net_delta}</span> · {statusBadge(r)}
              {r.reason && <span className="text-gray-400" title={r.reason}> · ✎ سبب</span>}
            </div>
          ))}
        </details>
      )}
    </div>
  )
}

// ── SOFTECH re-price: step pills + the shared review → confirm → result panel ──
function StepPills({ steps }) {
  return (
    <div className="flex items-center gap-1.5 flex-wrap mb-3 text-[11px]">
      {steps.map((s, i) => (
        <span key={i} className="flex items-center gap-1.5">
          {i > 0 && <span className="text-gray-300">←</span>}
          <span className={`px-2 py-0.5 rounded-full border ${
            s.state === 'done' ? 'bg-green-50 border-green-300 text-green-700'
            : s.state === 'current' ? 'bg-blue-600 border-blue-600 text-white'
            : 'bg-white border-gray-200 text-gray-400'}`}>
            {s.state === 'done' ? '✓' : i + 1} {s.label}
          </span>
        </span>
      ))}
    </div>
  )
}

const _issueCls = (lvl) => lvl === 'block'
  ? 'bg-red-50 border-red-200 text-red-700' : 'bg-amber-50 border-amber-200 text-amber-800'

// The plan was built and guard-checked by the backend; this only displays it and
// collects the typed confirmation (+ reason when it warned).  Nothing is written
// until «تطبيق» and the server re-checks everything again.
function RepricePlanReview({ claimId, claim, plan, setPlan, onBack, onChanged }) {
  const [typed, setTyped]   = useState('')
  const [reason, setReason] = useState('')
  const [busy, setBusy]     = useState(false)
  const [err, setErr]       = useState(null)
  const [result, setResult] = useState(null)
  const [undoArmed, setUndoArmed] = useState(false)
  const [left, setLeft]     = useState(plan.expires_in)

  useEffect(() => {
    const deadline = Date.now() + plan.expires_in * 1000
    const t = setInterval(() => setLeft(Math.max(0, Math.round((deadline - Date.now()) / 1000))), 1000)
    return () => clearInterval(t)
  }, [plan.id])   // eslint-disable-line

  const applied  = plan.status === 'applied' || plan.status === 'reverted'
  const receipts = plan.receipts || []
  const blocks   = receipts.filter(r => r.blocked).length
  const warns    = receipts.reduce((n, r) => n + r.issues.filter(i => i.level === 'warn').length, 0)
                   + (plan.plan_issues || []).length
  const reasonOk = !plan.needs_reason || reason.trim().length >= plan.reason_min_chars
  const typedOk  = typed.trim() === String(plan.receipt_count)
  const draft    = claim?.status === 'draft'
  const canApply = !applied && !plan.blocked && plan.write_enabled && draft && left > 0 && typedOk && reasonOk && !busy
  const step = applied ? 4 : plan.blocked ? 2 : 3

  const apply = async () => {
    setBusy(true); setErr(null)
    try {
      const { data } = await insuranceApi.repricePlanApply(claimId, plan.id, { confirm_count: typed.trim(), reason })
      setResult(data); setPlan(data.plan); onChanged && onChanged()
    } catch (e) { setErr(e?.response?.data?.detail || 'تعذّر التطبيق') }
    finally { setBusy(false) }
  }
  const undoAll = async () => {
    if (!undoArmed) { setUndoArmed(true); return }
    setBusy(true); setErr(null); setUndoArmed(false)
    try {
      const { data } = await insuranceApi.repricePlanRevert(claimId, plan.id)
      setResult(r => ({ ...(r || {}), undo: data })); setPlan(data.plan); onChanged && onChanged()
    } catch (e) { setErr(e?.response?.data?.detail || 'تعذّر التراجع') }
    finally { setBusy(false) }
  }
  const previewWithoutBlocked = async () => {
    const keep = new Set(receipts.filter(r => !r.blocked).map(r => `${r.docno}__${r.branch}`))
    setBusy(true); setErr(null)
    try {
      const { data } = await insuranceApi.repricePlan(claimId, { source: plan.source,
        receipts: (plan.plan || []).filter(p => keep.has(`${p.docno}__${p.branch}`)) })
      setTyped(''); setReason(''); setPlan(data)
    } catch (e) { setErr(e?.response?.data?.detail || 'تعذّرت المعاينة') }
    finally { setBusy(false) }
  }
  const runOf = (r) => (plan.runs || []).find(x => String(x.docno) === String(r.docno) && String(x.branch) === String(r.branch))
  const fmtLeft = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`

  return (
    <div className="bg-white border-2 border-blue-200 rounded-xl p-4 space-y-3" data-tour="insurance-claim-reprice-review">
      <StepPills steps={[
        { label: 'اختيار', state: 'done' },
        { label: 'معاينة', state: step === 2 ? 'current' : 'done' },
        { label: 'تأكيد', state: step === 3 ? 'current' : step > 3 ? 'done' : 'todo' },
        { label: 'النتيجة', state: step === 4 ? 'current' : 'todo' },
      ]} />

      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span className="px-2 py-1 rounded bg-gray-100 text-gray-700">{plan.receipt_count} إيصال</span>
        <span className="px-2 py-1 rounded bg-gray-100 text-gray-700 font-mono" dir="ltr">Δ {plan.net_delta}</span>
        {blocks > 0 && <span className="px-2 py-1 rounded bg-red-100 text-red-700">⛔ {blocks} إيصال مرفوض</span>}
        {warns > 0 && <span className="px-2 py-1 rounded bg-amber-100 text-amber-800">⚠ {warns} تحذير</span>}
        {!applied && <span className={`px-2 py-1 rounded ${left > 60 ? 'bg-gray-50 text-gray-500' : 'bg-red-50 text-red-600'}`}>
          صلاحية المعاينة {left > 0 ? fmtLeft : 'انتهت'}</span>}
        {!applied && <button onClick={onBack} disabled={busy} className="mr-auto text-blue-600 hover:underline">← رجوع للتعديل</button>}
      </div>

      {(plan.plan_issues || []).map((i, k) =>
        <div key={k} className={`text-xs border rounded px-2 py-1 ${_issueCls(i.level)}`}>{i.message}</div>)}

      <div className="border border-gray-100 rounded-lg overflow-auto max-h-[50vh]">
        <table className="w-full text-xs">
          <thead className="bg-gray-50 text-gray-500 sticky top-0">
            <tr>
              <th className="text-center px-2 py-1.5">م</th>
              <th className="text-right px-2 py-1.5">الإيصال</th>
              <th className="text-right px-2 py-1.5">المريض</th>
              <th className="text-right px-2 py-1.5">الصنف</th>
              <th className="text-left px-2 py-1.5">سعر سوفتك</th>
              <th className="text-left px-2 py-1.5">السعر الجديد</th>
              <th className="text-left px-2 py-1.5">المطالبة / الكتالوج</th>
              <th className="text-left px-2 py-1.5">صافى الإيصال</th>
              <th className="text-right px-2 py-1.5">{applied ? 'النتيجة' : 'الفحص'}</th>
            </tr>
          </thead>
          <tbody>
            {receipts.map(r => {
              const run = runOf(r)
              return (r.items.length ? r.items : [{ itemcode: '—' }]).map((it, k) => (
                <tr key={`${r.docno}-${r.branch}-${k}`} className={`border-t border-gray-100 align-top ${r.blocked ? 'bg-red-50/50' : ''}`}>
                  {k === 0 && <>
                    <td rowSpan={r.items.length || 1} className="px-2 py-1.5 text-center font-mono text-gray-500">{r.sequence || '—'}</td>
                    <td rowSpan={r.items.length || 1} className="px-2 py-1.5 font-mono whitespace-nowrap">#{r.docno}<div className="text-gray-400">فرع {r.branch}</div></td>
                    <td rowSpan={r.items.length || 1} className="px-2 py-1.5 text-gray-700">{r.patient || '—'}<div className="text-gray-400 font-mono">{r.docdate || ''}</div></td>
                  </>}
                  <td className="px-2 py-1.5"><span className="font-mono text-gray-500">{it.itemcode}</span> <span className="text-gray-700">{it.item_name}</span></td>
                  <td className="px-2 py-1.5 text-left font-mono">{it.softech_price ?? '—'}</td>
                  <td className="px-2 py-1.5 text-left font-mono font-bold text-gray-900">{it.new_price}</td>
                  <td className="px-2 py-1.5 text-left font-mono text-gray-500">{it.claim_price ?? '—'} / {it.catalog_price ?? '—'}</td>
                  {k === 0 && <>
                    <td rowSpan={r.items.length || 1} className="px-2 py-1.5 text-left font-mono whitespace-nowrap">
                      {r.old_docvalue ?? '—'} {fa()} {r.new_docvalue ?? '—'}
                      <div className={Number(r.net_delta) ? 'text-blue-700' : 'text-gray-400'} dir="ltr">Δ {r.net_delta}</div>
                    </td>
                    <td rowSpan={r.items.length || 1} className="px-2 py-1.5 min-w-[220px]">
                      {applied && run ? (run.status === 'applied'
                        ? <span className="text-green-700">✓ مُطبَّق #{run.id}</span>
                        : run.status === 'reverted' ? <span className="text-gray-500">↩ مُتراجَع #{run.id}</span>
                        : <span className="text-red-600" title={run.error}>✕ فشل: {run.error}</span>)
                        : r.issues.length === 0 ? <span className="text-green-600">✓ سليم</span>
                        : r.issues.map((i, j) => <div key={j} className={`border rounded px-1.5 py-0.5 mb-0.5 ${_issueCls(i.level)}`}>{i.message}</div>)}
                    </td>
                  </>}
                </tr>
              ))
            })}
          </tbody>
        </table>
      </div>

      {err && <div className="text-sm rounded-lg p-2 bg-red-50 text-red-700">{err}</div>}

      {plan.already_in_softech?.items > 0 && (
        <div className="text-xs text-gray-500">
          تم تخطّى {plan.already_in_softech.items} صنف مكتوب فى سوفتك بنفس السعر بالفعل
          {plan.already_in_softech.receipts > 0 ? ` (${plan.already_in_softech.receipts} إيصال لا يحتاج تعديلاً)` : ''}.
        </div>
      )}
      {(plan.info?.conflicts || []).length > 0 && (
        <div className="text-xs border rounded px-2 py-1 bg-amber-50 border-amber-200 text-amber-800">
          {plan.info.conflicts.length} صنف بسعرين مختلفين على نفس الإيصال — تُرك للتعديل اليدوى:
          {' '}{plan.info.conflicts.map(c => `#${c.docno}/${c.itemcode}`).join('، ')}
        </div>
      )}

      {!applied && (plan.blocked ? (
        <div className="rounded-lg border border-red-300 bg-red-50 p-3 text-sm text-red-700 flex flex-wrap items-center gap-3">
          <span>⛔ لا يمكن التطبيق: يوجد إيصال مرفوض. صحّح السعر، أو استبعد المرفوض وأعد المعاينة للباقى.</span>
          {receipts.some(r => !r.blocked) && (
            <button onClick={previewWithoutBlocked} disabled={busy} data-tour="insurance-claim-reprice-drop-blocked"
              className="px-3 py-1.5 text-xs rounded bg-white border border-red-300 text-red-700 hover:bg-red-100">
              استبعاد {blocks} مرفوض وإعادة المعاينة لـ {receipts.length - blocks} إيصال</button>
          )}
        </div>
      ) : (
        <div className="rounded-lg border border-red-200 bg-red-50/40 p-3 space-y-2" data-tour="insurance-claim-reprice-confirm">
          <div className="text-sm font-semibold text-red-800">③ تأكيد الكتابة إلى سوفتك</div>
          <ul className="text-xs text-gray-700 list-disc pr-5 space-y-0.5">
            <li>سيُعدَّل سعر الصنف داخل سوفتك على <b>HQ والفرع</b> (الإيصال + التحصيل + سطر المطالبة فى سوفتك).</li>
            <li>كل إيصال عملية مستقلة قابلة للتراجع، و«تراجع عن الدفعة كلها» متاح بعد التطبيق.</li>
            <li>راجع عمود «السعر الجديد»: هو سعر العبوة للجمهور — ليس رقم إيصال ولا كود صنف.</li>
          </ul>
          {!plan.write_enabled && <div className="text-xs text-red-700">الكتابة إلى سوفتك معطّلة على هذا السيرفر.</div>}
          {!draft && <div className="text-xs text-red-700">المطالبة ليست مسودة — التعديل محظور.</div>}
          {plan.needs_reason && (
            <label className="block text-xs text-amber-800">
              سبب تجاوز التحذيرات (إلزامى، {plan.reason_min_chars} أحرف على الأقل)
              <textarea value={reason} onChange={e => setReason(e.target.value)} rows={2}
                className="mt-1 w-full border border-amber-300 rounded px-2 py-1 text-sm" />
            </label>
          )}
          <div className="flex flex-wrap items-end gap-2">
            <label className="text-xs text-gray-700">
              للتأكيد اكتب عدد الإيصالات: <b className="font-mono">{plan.receipt_count}</b>
              <input value={typed} onChange={e => setTyped(e.target.value)} inputMode="numeric" dir="ltr"
                data-tour="insurance-claim-reprice-confirm-count"
                className={`block mt-1 w-28 border rounded px-2 py-1.5 text-sm text-center font-mono ${typed && !typedOk ? 'border-red-400' : 'border-gray-300'}`} />
            </label>
            <button onClick={apply} disabled={!canApply} data-tour="insurance-claim-reprice-apply"
              className="px-4 py-2 bg-red-600 text-white text-sm rounded-lg hover:bg-red-700 disabled:opacity-40">
              {busy ? 'جارٍ الكتابة…' : `تطبيق على سوفتك (${plan.receipt_count} إيصال)`}
            </button>
          </div>
        </div>
      ))}

      {applied && (
        <div className="rounded-lg border border-gray-200 bg-gray-50 p-3 flex flex-wrap items-center gap-3 text-sm">
          <span className="font-semibold">④ النتيجة:</span>
          <span className="text-green-700">✓ {(plan.runs || []).filter(r => r.status === 'applied').length} مُطبَّق</span>
          {(plan.runs || []).some(r => r.status === 'failed') && <span className="text-red-600">✕ {(plan.runs || []).filter(r => r.status === 'failed').length} فشل</span>}
          {(plan.runs || []).some(r => r.status === 'reverted') && <span className="text-gray-500">↩ {(plan.runs || []).filter(r => r.status === 'reverted').length} مُتراجَع</span>}
          {(plan.runs || []).some(r => r.status === 'applied') && (
            <button onClick={undoAll} disabled={busy} data-tour="insurance-claim-reprice-undo-plan"
              className={`px-3 py-1.5 text-xs rounded border ${undoArmed ? 'bg-red-600 text-white border-red-600' : 'border-red-300 text-red-600 hover:bg-red-50'}`}>
              {undoArmed ? 'اضغط مرة أخرى لتأكيد التراجع عن الدفعة كلها' : '↩ تراجع عن الدفعة كلها'}
            </button>
          )}
          <button onClick={onBack} className="mr-auto text-blue-600 text-xs hover:underline">معاينة جديدة</button>
        </div>
      )}
    </div>
  )
}

function SoftechRepriceTab({ claimId, claim }) {
  const { confirm: confirmInline, ui: confirmUi } = useConfirm()
  const [docno, setDocno]   = useState('')
  const [branch, setBranch] = useState('')
  const [recLines, setRecLines]   = useState(null)   // ① the receipt's SOFTECH lines
  const [recPrices, setRecPrices] = useState({})     // ① itemcode → typed new price
  const [busy, setBusy]     = useState(false)
  const [msg, setMsg]       = useState(null)
  const [runs, setRuns]     = useState([])
  const { sorted: sortedRuns, headerProps: runHead } = useSortableRows(runs)
  // ② item-code → multi-receipt batch
  const [bCode, setBCode]   = useState('')
  const [bList, setBList]   = useState(null)        // {receipts:[...]}
  // table UX 2b: not row selection — it only feeds a read-only preview; the SOFTECH write is the server-pinned plan with a typed count
  const [bSel, setBSel]     = useState(new Set())
  const [bPrice, setBPrice] = useState('')
  // the previewed plan under review (one at a time) and which section built it
  const [plan, setPlan]         = useState(null)
  const [planFrom, setPlanFrom] = useState(null)

  const loadRuns = () => insuranceApi.repriceRuns(claimId).then(r => setRuns(r.data)).catch(() => {})
  useEffect(() => { loadRuns() }, [claimId])   // eslint-disable-line

  const exportRuns = async (status) => {
    try {
      const { data: blob } = await insuranceApi.repriceRunsExport(claimId, status)
      const url = URL.createObjectURL(new Blob([blob], {
        type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      }))
      const a = document.createElement('a')
      a.href = url
      a.download = status === 'failed' ? `تعديلات_سوفتك_فاشلة_${claimId}.xlsx` : `تعديلات_سوفتك_${claimId}.xlsx`
      document.body.appendChild(a); a.click(); document.body.removeChild(a)
      setTimeout(() => URL.revokeObjectURL(url), 1000)   // Edge reads the blob after click
    } catch { /* noop */ }
  }

  const exportReplacementChecklist = async () => {
    try {
      const { data: blob } = await insuranceApi.repriceReplacementChecklist(claimId)
      const url = URL.createObjectURL(new Blob([blob], {
        type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      }))
      const a = document.createElement('a')
      a.href = url
      a.download = `كشف_الموطلبة_${claimId}.xlsx`
      document.body.appendChild(a); a.click(); document.body.removeChild(a)
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch { /* noop */ }
  }

  const resetPlan = () => setPlan(null)

  // ① receipt-driven: fetch the receipt's lines, type a new price next to each item to change
  const fetchLines = async () => {
    if (!docno.trim() || !branch.trim()) return
    setBusy(true); setMsg(null); setRecLines(null); setRecPrices({}); resetPlan()
    try {
      const { data } = await insuranceApi.repriceReceiptLines(claimId, docno.trim(), branch.trim())
      setRecLines(data.lines || [])
    } catch (e) { setMsg({ err: e?.response?.data?.detail || 'تعذّر جلب البنود' }) }
    finally { setBusy(false) }
  }
  const recTyped = Object.entries(recPrices).filter(([, v]) => String(v).trim() !== '')
  const previewReceipt = async () => {
    if (!recTyped.length) return
    setBusy(true); setMsg(null)
    try {
      const { data } = await insuranceApi.repricePlan(claimId, { source: 'receipt',
        receipts: [{ docno: docno.trim(), branch: branch.trim(), prices: Object.fromEntries(recTyped) }] })
      setPlan(data); setPlanFrom('receipt')
    } catch (e) { setMsg({ err: e?.response?.data?.detail || 'تعذّرت المعاينة' }) }
    finally { setBusy(false) }
  }

  // ② item-driven: one item, many receipts of this claim, one new price
  const searchItem = async () => {
    if (!bCode.trim()) return
    setBusy(true); setMsg(null); setBList(null); setBPrice(''); resetPlan()
    try {
      const { data } = await insuranceApi.repriceItemReceipts(claimId, bCode.trim())
      setBList(data)
      setBSel(new Set((data.receipts || []).map(r => `${r.docno}__${r.branch}`)))
    } catch (e) { setMsg({ err: e?.response?.data?.detail || 'تعذّر البحث' }) }
    finally { setBusy(false) }
  }
  const bChosen = (bList?.receipts || []).filter(r => bSel.has(`${r.docno}__${r.branch}`))
  const claimPrices = [...new Set(bChosen.map(r => String(Number(r.unit_price))))]
  const previewBatch = async () => {
    if (!bChosen.length || String(bPrice).trim() === '') return
    setBusy(true); setMsg(null)
    try {
      const { data } = await insuranceApi.repricePlan(claimId, { source: 'item',
        receipts: bChosen.map(r => ({ docno: r.docno, branch: r.branch, prices: { [bList.itemcode]: String(bPrice).trim() } })) })
      setPlan(data); setPlanFrom('item')
    } catch (e) { setMsg({ err: e?.response?.data?.detail || 'تعذّرت المعاينة' }) }
    finally { setBusy(false) }
  }

  const doRebalance = async (run) => {
    // read-only footprint first
    let foot
    try { foot = (await insuranceApi.repriceRebalance(claimId, run.id, {})).data } catch { /* ignore */ }
    const n = foot?.affected ?? '؟'
    if (foot && foot.is_ledger === false) {
      setMsg({ err: `هذا الحساب لا يحمل رصيداً تراكمياً دفترياً (فحص ${foot.ledger_checked} عملية) — إعادة الضبط محظورة لتجنّب إفساد قيمة غير دفترية.` })
      return
    }
    if (!await confirmInline(`إعادة ضبط الرصيد التراكمى لعميل التعاقد ${run.cust_branch_code} (رصيد ${foot?.edit_balance ?? '—'}): سيُزاح ${n} صف على HQ فقط (ترتيب الرصيد) بمقدار صافى Δ ${run.net_delta}. القيمة داخلية (رصيد ائتمان) ولا تظهر على الإيصال المطبوع. متابعة؟`)) return
    setBusy(true); setMsg(null)
    try {
      const { data } = await insuranceApi.repriceRebalance(claimId, run.id, { confirm: true })
      setMsg({ ok: `أُعيد ضبط ${data.updated} صف.` })
      loadRuns()
    } catch (e) { setMsg({ err: e?.response?.data?.detail || 'تعذّرت إعادة الضبط' }) }
    finally { setBusy(false) }
  }

  const doRevert = async (run) => {
    if (!await confirmInline(`التراجع عن العملية #${run.id}؟`)) return
    setBusy(true); setMsg(null)
    try { await insuranceApi.repriceRevert(claimId, run.id); setMsg({ ok: 'تم التراجع.' }); loadRuns() }
    catch (e) { setMsg({ err: e?.response?.data?.detail || 'تعذّر التراجع' }) }
    finally { setBusy(false) }
  }

  // ② batch receipt list (pick the receipts) + runs history: movable columns
  const bKey = r => `${r.docno}__${r.branch}`
  const { sorted: bRows, headerProps: bHead } = useSortableRows(bList?.receipts)
  const bAll = bList ? bSel.size === bList.receipts.length : false
  const bco = useColumnOrder('insurance.claim.reprice_batch', [
    { key: 'sel', pinned: true, th: 'px-2 py-1',
      label: <input type="checkbox" checked={bAll} title="تحديد الكل / إلغاء تحديد الكل"
        onChange={() => setBSel(s => s.size === bList.receipts.length ? new Set() : new Set(bList.receipts.map(bKey)))} />,
      cell: r => <td className="px-2 py-1 text-center"><input type="checkbox" checked={bSel.has(bKey(r))}
        onChange={() => setBSel(s => { const n = new Set(s); n.has(bKey(r)) ? n.delete(bKey(r)) : n.add(bKey(r)); return n })} /></td> },
    { key: 'sequence', label: 'م', type: 'number', th: 'text-center px-2 py-1',
      cell: r => <td className="px-2 py-1 text-center font-mono text-gray-500">{r.sequence || '—'}</td> },
    { key: 'docno', label: 'الإيصال', type: 'number', th: 'text-right px-2 py-1', cell: r => <td className="px-2 py-1 font-mono text-gray-600">#{r.docno}</td> },
    { key: 'branch', label: 'الفرع', th: 'text-center px-2 py-1', cell: r => <td className="px-2 py-1 text-center font-mono">{r.branch}</td> },
    { key: 'docdate', label: 'التاريخ', type: 'date', th: 'text-right px-2 py-1',
      cell: r => <td className="px-2 py-1 font-mono text-gray-500 whitespace-nowrap">{r.docdate || '—'}</td> },
    { key: 'patient', label: 'المريض', th: 'text-right px-2 py-1', cell: r => <td className="px-2 py-1 text-gray-700">{r.patient || '—'}</td> },
    { key: 'unit_price', label: 'سعر المطالبة', type: 'number', th: 'text-left px-2 py-1',
      cell: r => <td className="px-2 py-1 text-left font-mono">{fmt(r.unit_price)}</td> },
    { key: 'quantity', label: 'كمية', type: 'number', th: 'text-left px-2 py-1', cell: r => <td className="px-2 py-1 text-left font-mono">{r.quantity}</td> },
  ])
  const rco = useColumnOrder('insurance.claim.reprice_runs', [
    { key: 'applied_at', label: 'التاريخ', type: 'date', th: 'text-right py-1', cell: r => (
      <td className="py-1 text-center whitespace-nowrap" dir="ltr">
        {r.applied_at ? toLatinDigits(new Date(r.applied_at).toLocaleString('ar-EG', { dateStyle: 'short', timeStyle: 'short' })) : '—'}
      </td>) },
    { key: 'docnumber', label: 'الإيصال', type: 'number', cell: r => <td className="font-mono">#{r.docnumber}</td> },
    { key: 'branch', label: 'الفرع', cell: r => <td className="text-center">{r.branch}</td> },
    { key: 'status', label: 'الحالة', cell: r => {
      const statusLabel = { preview: 'معاينة', applied: 'مُطبَّق', reverted: 'مُتراجَع', failed: 'فشل' }[r.status] || r.status
      const statusCls = r.status === 'failed' ? 'text-red-600 font-semibold'
        : r.status === 'applied' ? 'text-green-600' : 'text-gray-500'
      return <td className={`text-center ${statusCls}`} title={r.status === 'failed' ? (r.error || '') : ''}>{statusLabel}</td>
    } },
    { key: 'net_delta', label: 'صافى Δ', type: 'number', cell: r => <td className="text-center font-mono">{r.net_delta}</td> },
    { key: 'cust_branch_code', label: 'عميل التعاقد', cell: r => <td className="text-center">{r.cust_branch_code}</td> },
    { key: 'plan_id', label: 'الخطة', type: 'number',
      cell: r => <td className="text-center text-gray-500" title={r.reason || ''}>{r.plan_id ? `#${r.plan_id}${r.reason ? ' ✎' : ''}` : '—'}</td> },
    { key: 'actions', pinned: true, cell: r => (
      <td className="text-left space-x-1 space-x-reverse">
        {r.status === 'applied' && <>
          <button data-tour="insurance-claim-reprice-rebalance" onClick={() => doRebalance(r)} disabled={busy || r.rebalanced} className="text-sky-600 disabled:text-gray-300"
            title="اختيارى وتقريبى — يصحّح رصيد الائتمان الداخلى فقط (لا يظهر على الإيصال المطبوع)">
            {r.rebalanced ? '✓ أُعيد الضبط' : 'إعادة ضبط الرصيد (اختيارى)'}</button>
          <button data-tour="insurance-claim-reprice-revert" onClick={() => doRevert(r)} disabled={busy} className="text-red-500">تراجع</button>
        </>}
      </td>) },
  ])

  const inp = 'border border-gray-300 rounded px-2 py-1.5 text-sm disabled:bg-gray-50'
  const reviewing = !!plan
  const pill = (done, current) => done ? 'done' : current ? 'current' : 'todo'

  return (
    <div className="space-y-4" dir="rtl">
      {confirmUi}
      <div className="bg-amber-50 border border-amber-200 rounded-lg p-3 text-xs text-amber-800">
        تعديل سعر إيصال داخل سوفتك (stktrans + stktransm + branchesales) على HQ والفرع، ليتطابق الإيصال المطبوع مع المطالبة بعد إعادة التسعير.
        لا كتابة بدون معاينة: اختر ← عاين (قراءة فقط، مع فحص الأسعار) ← اكتب عدد الإيصالات للتأكيد ← تطبيق. كل إيصال قابل للتراجع.
      </div>

      <SoftechDateEditCard claimId={claimId} claim={claim} inp={inp} />
      <SoftechLineEditCard claimId={claimId} claim={claim} inp={inp} />

      {/* ─── (1) Receipt-driven ─── */}
      <fieldset disabled={reviewing || busy} className={`bg-white border rounded-xl p-4 ${planFrom === 'receipt' && reviewing ? 'border-blue-300' : 'border-gray-200'} ${reviewing && planFrom !== 'receipt' ? 'opacity-50' : ''}`}>
        <div className="text-sm font-medium text-gray-700 mb-2">١) تعديل بإيصال — كل أصناف الإيصال الواحد فى عملية واحدة</div>
        <StepPills steps={[
          { label: 'الإيصال', state: pill(!!recLines, !recLines) },
          { label: 'الأسعار الجديدة', state: pill(reviewing && planFrom === 'receipt', !!recLines && !(reviewing && planFrom === 'receipt')) },
          { label: 'المعاينة والتأكيد', state: pill(false, reviewing && planFrom === 'receipt') },
        ]} />
        <div className="flex flex-wrap items-end gap-2 mb-3">
          <label className="text-xs text-gray-500">رقم الإيصال<input className={`${inp} w-32 block mt-0.5`} value={docno} dir="ltr"
            onChange={e => { setDocno(e.target.value); setRecLines(null); setRecPrices({}) }}
            onKeyDown={e => e.key === 'Enter' && fetchLines()} /></label>
          <label className="text-xs text-gray-500">الفرع<input className={`${inp} w-24 block mt-0.5`} value={branch} dir="ltr"
            onChange={e => { setBranch(e.target.value); setRecLines(null); setRecPrices({}) }}
            onKeyDown={e => e.key === 'Enter' && fetchLines()} /></label>
          <button data-tour="insurance-claim-reprice-fetch" onClick={fetchLines} disabled={!docno.trim() || !branch.trim()}
            className="px-3 py-1.5 bg-sky-600 text-white text-sm rounded hover:bg-sky-700 disabled:opacity-50">جلب البنود</button>
        </div>
        {recLines && (recLines.length === 0
          ? <div className="text-xs text-gray-400">لا توجد بنود لهذا الإيصال.</div>
          : <>
            <div className="border border-gray-100 rounded-lg overflow-hidden mb-2">
              <table className="w-full text-xs">
                <thead className="bg-gray-50 text-gray-500"><tr>
                  <th className="text-right px-2 py-1">الكود</th><th className="text-right px-2 py-1">الصنف</th>
                  <th className="text-left px-2 py-1">كمية</th><th className="text-left px-2 py-1">سعر سوفتك الحالى</th>
                  <th className="text-left px-2 py-1">السعر الجديد (اتركه فارغاً بلا تغيير)</th></tr></thead>
                <tbody>
                  {recLines.map((l, i) => (
                    <tr key={i} className={`border-t border-gray-100 ${String(recPrices[l.itemcode] ?? '').trim() ? 'bg-sky-50/50' : ''}`}>
                      <td className="px-2 py-1 font-mono text-gray-500">{l.itemcode}</td>
                      <td className="px-2 py-1 text-gray-800">{l.item_name}</td>
                      <td className="px-2 py-1 text-left font-mono">{l.qty}</td>
                      <td className="px-2 py-1 text-left font-mono">{fmt(l.itemsaleprice)}</td>
                      <td className="px-2 py-1 text-left">
                        <input inputMode="decimal" dir="ltr" placeholder="—" value={recPrices[l.itemcode] ?? ''}
                          onChange={e => setRecPrices(p => ({ ...p, [l.itemcode]: e.target.value }))}
                          className={`${inp} w-28 text-left font-mono`} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <button onClick={previewReceipt} disabled={!recTyped.length} data-tour="insurance-claim-reprice-preview"
              className="px-3 py-1.5 bg-gray-800 text-white text-sm rounded disabled:opacity-40">
              معاينة {recTyped.length ? `(${recTyped.length} صنف)` : ''} — قراءة فقط
            </button>
          </>)}
      </fieldset>
      {reviewing && planFrom === 'receipt' &&
        <RepricePlanReview claimId={claimId} claim={claim} plan={plan} setPlan={setPlan} onBack={resetPlan} onChanged={loadRuns} />}

      {/* ─── (2) Item-driven batch ─── */}
      <fieldset disabled={reviewing || busy} className={`bg-white border rounded-xl p-4 ${planFrom === 'item' && reviewing ? 'border-blue-300' : 'border-gray-200'} ${reviewing && planFrom !== 'item' ? 'opacity-50' : ''}`}>
        <div className="text-sm font-medium text-gray-700 mb-2">٢) تعديل صنف عبر عدة إيصالات — نفس السعر لصنف واحد فى إيصالات هذه المطالبة</div>
        <StepPills steps={[
          { label: 'الصنف', state: pill(!!bList, !bList) },
          { label: 'الإيصالات والسعر', state: pill(reviewing && planFrom === 'item', !!bList && !(reviewing && planFrom === 'item')) },
          { label: 'المعاينة والتأكيد', state: pill(false, reviewing && planFrom === 'item') },
        ]} />
        <div className="flex flex-wrap items-end gap-2 mb-2">
          <label className="text-xs text-gray-500">كود الصنف<input className={`${inp} w-36 block mt-0.5`} value={bCode} dir="ltr"
            onChange={e => { setBCode(e.target.value); setBList(null); setBPrice('') }}
            onKeyDown={e => e.key === 'Enter' && searchItem()} /></label>
          <button data-tour="insurance-claim-reprice-batch-search" onClick={searchItem} disabled={!bCode.trim()}
            className="px-3 py-1.5 bg-sky-600 text-white text-sm rounded hover:bg-sky-700 disabled:opacity-50">بحث</button>
        </div>
        {bList && (bList.receipts.length === 0
          ? <div className="text-xs text-gray-400">لا توجد إيصالات بهذا الصنف فى هذه المطالبة.</div>
          : <>
          <ColumnOrderReset isCustom={bco.isCustom} reset={bco.reset} className="mb-1" />
          <div className="border border-gray-100 rounded-lg overflow-auto max-h-72 mb-2">
            <table className="w-full text-xs">
              <thead className="bg-gray-50 text-gray-500 sticky top-0"><tr>{colHeads(bco, bHead)}</tr></thead>
              <tbody>
                {bRows.map((r, i) => (
                  <tr key={i} className="border-t border-gray-100">{colCells(bco, r)}</tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex flex-wrap items-end gap-2">
            <label className="text-xs text-gray-500">السعر الجديد للعبوة (ليس رقم إيصال)
              <input inputMode="decimal" dir="ltr" className={`${inp} w-32 block mt-0.5 text-left font-mono`} value={bPrice}
                onChange={e => setBPrice(e.target.value)} /></label>
            {claimPrices.length === 1 && Number(claimPrices[0]) > 0 && String(bPrice).trim() !== claimPrices[0] && (
              <button onClick={() => setBPrice(claimPrices[0])} className="text-xs text-blue-600 hover:underline pb-2">
                استخدم سعر المطالبة ({claimPrices[0]})</button>
            )}
            <button onClick={previewBatch} disabled={!bChosen.length || String(bPrice).trim() === ''} data-tour="insurance-claim-reprice-batch-preview"
              className="px-3 py-1.5 bg-gray-800 text-white text-sm rounded disabled:opacity-40">
              معاينة {bChosen.length} إيصال — قراءة فقط
            </button>
          </div>
          </>)}
      </fieldset>
      {reviewing && planFrom === 'item' &&
        <RepricePlanReview claimId={claimId} claim={claim} plan={plan} setPlan={setPlan} onBack={resetPlan} onChanged={loadRuns} />}

      {msg && <div className={`text-sm rounded-lg p-2 ${msg.err ? 'bg-red-50 text-red-700' : 'bg-green-50 text-green-700'}`}>{msg.err || msg.ok}</div>}

      {/* Runs history */}
      <div className="bg-white border border-gray-200 rounded-xl p-4">
        <div className="flex items-center justify-between mb-2">
          <div className="font-medium text-gray-800 text-sm">
            سجل تعديلات سوفتك ({runs.length})
            {runs.some(r => r.status === 'failed') &&
              <span className="text-red-500 font-normal"> · {runs.filter(r => r.status === 'failed').length} فشل</span>}
          </div>
          {runs.length > 0 && (
            <div className="flex gap-2">
              <ColumnOrderReset isCustom={rco.isCustom} reset={rco.reset} />
              <button data-tour="insurance-claim-reprice-export-log" onClick={() => exportRuns()} className="text-xs px-2 py-1 rounded border border-gray-300 text-gray-600 hover:bg-gray-50">
                📥 تصدير السجل
              </button>
              {runs.some(r => r.status === 'applied') &&
                <button data-tour="insurance-claim-reprice-replacement-checklist" onClick={exportReplacementChecklist}
                  title="كشف مطبوع بكل روشتات الموطلبة مرتّبة حسب التاريخ؛ الروشتات المعدّلة فى سوفتك مميّزة «يحتاج استبدال» مع خانة تأشير «تم الاستبدال»"
                  className="text-xs px-2 py-1 rounded border border-emerald-300 text-emerald-700 hover:bg-emerald-50">
                  🖨 كشف الموطلبة
                </button>}
              {runs.some(r => r.status === 'failed') &&
                <button onClick={() => exportRuns('failed')} className="text-xs px-2 py-1 rounded border border-red-300 text-red-600 hover:bg-red-50">
                  📥 تصدير الفاشلة فقط
                </button>}
            </div>
          )}
        </div>
        {runs.length === 0 ? <div className="text-xs text-gray-400">لا توجد عمليات.</div> : (
          <table className="w-full text-xs">
            <thead className="text-gray-500"><tr>{colHeads(rco, runHead)}</tr></thead>
            <tbody>
              {sortedRuns.map(r => (
                <tr key={r.id} className={`border-t border-gray-100 ${r.status === 'failed' ? 'bg-red-50/60' : ''}`}>{colCells(rco, r)}</tr>
              ))}
            </tbody>
          </table>
        )}
        {runs.some(r => r.status === 'failed') && (
          <div className="mt-3 border-t border-red-100 pt-2">
            <div className="text-[11px] font-semibold text-red-600 mb-1">التعديلات الفاشلة (سبب الفشل)</div>
            {runs.filter(r => r.status === 'failed').map(r => (
              <div key={`e-${r.id}`} className="text-[11px] text-red-700 mb-0.5">
                <span className="font-mono">#{r.docnumber}</span> / فرع {r.branch}: {r.error || '—'}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

// per-branch breakdown of the short-patient-name check (sortable)
function ShortNameBranches({ branches }) {
  const { sorted, headerProps } = useSortableRows(branches, {
    getValue: (b, k) => (k === 'single' ? b['فردى'] : k === 'double' ? b['ثنائى'] : k === 'triple' ? b['ثلاثى'] : b[k]),
  })
  return (
    <table className="text-[11px] border border-gray-200 rounded">
      <thead className="bg-gray-50 text-gray-500">
        <tr>
          <SortTh {...headerProps('branch')} className="text-right px-2 py-1">الفرع</SortTh>
          <SortTh {...headerProps('failed', 'number')} className="text-left px-2 py-1">غير رباعية</SortTh>
          <SortTh {...headerProps('total', 'number')} className="text-left px-2 py-1">من إجمالى</SortTh>
          <SortTh {...headerProps('single', 'number')} className="text-left px-2 py-1 text-red-600">فردى</SortTh>
          <SortTh {...headerProps('double', 'number')} className="text-left px-2 py-1 text-orange-600">ثنائى</SortTh>
          <SortTh {...headerProps('triple', 'number')} className="text-left px-2 py-1 text-amber-600">ثلاثى</SortTh>
        </tr>
      </thead>
      <tbody>
        {sorted.map(b => (
          <tr key={b.branch} className="border-t border-gray-100">
            <td className="px-2 py-1 font-mono">{b.branch}</td>
            <td className="px-2 py-1 text-left font-semibold">{b.failed}</td>
            <td className="px-2 py-1 text-left text-gray-500">{b.total}</td>
            <td className="px-2 py-1 text-left">{b['فردى'] || 0}</td>
            <td className="px-2 py-1 text-left">{b['ثنائى'] || 0}</td>
            <td className="px-2 py-1 text-left">{b['ثلاثى'] || 0}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function ReadinessTab({ claimId }) {
  const [data, setData]       = useState(null)
  const [loading, setLoading] = useState(true)

  const run = () => {
    setLoading(true)
    insuranceApi.readiness(claimId)
      .then(r => setData(r.data))
      .finally(() => setLoading(false))
  }
  useEffect(() => { run() }, [claimId])

  if (loading) return <div className="px-6 py-6 text-sm text-gray-400">جارٍ فحص الجاهزية…</div>
  if (!data)   return null

  const scoreColor = data.health_score >= 90 ? 'text-green-600'
                   : data.health_score >= 60 ? 'text-amber-600' : 'text-red-600'

  // Sort: errors → warnings → info → ok
  const order = { error: 0, warning: 1, info: 2, ok: 3 }
  const checks = [...data.checks].sort((a, b) => order[a.severity] - order[b.severity])

  return (
    <div className="px-6 py-4">
      {/* Gate banner */}
      <div className={`rounded-xl border p-4 mb-4 flex items-center justify-between flex-wrap gap-3 ${
        data.can_issue ? 'bg-green-50 border-green-200' : 'bg-red-50 border-red-200'}`}>
        <div className="flex items-center gap-4">
          <div className="text-center">
            <p className="text-xs text-gray-500">درجة الجاهزية</p>
            <p className={`text-2xl font-bold font-mono ${scoreColor}`}>{data.health_score}</p>
          </div>
          <div>
            <p className={`font-bold ${data.can_issue ? 'text-green-700' : 'text-red-700'}`}>
              {data.can_issue ? '✓ المطالبة جاهزة للإصدار' : '✕ لا يمكن الإصدار — يوجد ما يجب إصلاحه'}
            </p>
            <p className="text-xs text-gray-500 mt-0.5">
              {data.summary.errors} خطأ · {data.summary.warnings} تحذير · {data.summary.rx_active} روشتة
            </p>
          </div>
        </div>
        <button onClick={run} data-tour="insurance-claim-readiness-recheck" className="px-3 py-2 bg-white border border-gray-300 text-sm rounded hover:bg-gray-50">
          إعادة الفحص
        </button>
      </div>

      {/* Checks */}
      <div className="space-y-2">
        {checks.map(c => {
          const cfg = SEV_CFG[c.severity] || SEV_CFG.info
          return (
            <div key={c.key} className={`rounded-lg border p-3 ${cfg.cls}`}>
              <div className="flex items-center gap-2">
                <span className={`w-5 h-5 rounded-full grid place-items-center text-xs font-bold ${cfg.badge}`}>
                  {cfg.icon}
                </span>
                <span className="font-medium text-gray-800">{c.label}</span>
                {c.count > 0 && (
                  <span className={`text-xs px-1.5 rounded ${cfg.badge}`}>{c.count}</span>
                )}
              </div>
              {c.detail && <p className="text-xs text-gray-600 mt-1 mr-7">{c.detail}</p>}

              {/* Short patient-name check: tier badges + per-branch breakdown */}
              {c.key === 'short_patient_names' && c.branches && (
                <div className="mt-2 mr-7 space-y-2">
                  <div className="flex flex-wrap gap-1.5 items-center">
                    <span className="text-[11px] rounded px-1.5 py-0.5 bg-red-100 text-red-700 font-medium" title="اسم فردى — أعلى خطورة">فردى {c.tiers?.['فردى'] || 0}</span>
                    <span className="text-[11px] rounded px-1.5 py-0.5 bg-orange-100 text-orange-700 font-medium" title="اسم ثنائى — خطورة عالية">ثنائى {c.tiers?.['ثنائى'] || 0}</span>
                    <span className="text-[11px] rounded px-1.5 py-0.5 bg-amber-100 text-amber-700 font-medium" title="اسم ثلاثى — تحذير أخف">ثلاثى {c.tiers?.['ثلاثى'] || 0}</span>
                    {c.completable > 0 && (
                      <span className="text-[11px] rounded px-2 py-0.5 bg-emerald-100 text-emerald-800 font-semibold border border-emerald-300"
                        title="عدد الأسماء التى يمكن إكمالها رباعياً تلقائياً من السجل — من تبويب «مراجعة الأسماء» أو مباشرة من شبكة الروشتات">
                        ⇢ قابل للإكمال {c.completable}
                      </span>
                    )}
                  </div>
                  <details>
                    <summary className="text-[11px] text-gray-600 cursor-pointer select-none hover:text-gray-800">
                      التوزيع حسب الفرع ({c.branches.length} فرع)
                    </summary>
                    <div className="overflow-x-auto mt-1">
                      <ShortNameBranches branches={c.branches} />
                    </div>
                  </details>
                  <details>
                    <summary className="text-[11px] text-gray-600 cursor-pointer select-none hover:text-gray-800">
                      عرض الروشتات ({c.count})
                    </summary>
                    <div className="mt-1 flex flex-wrap gap-1">
                      {c.items.slice(0, 200).map((it, i) => (
                        <span key={i} title={`${it.tokens} مقاطع · فرع ${it.branch}${it.completion ? ' · إكمال مقترح: ' + it.completion : ''}`}
                          className={`text-[11px] rounded px-1.5 py-0.5 border ${
                            it.completion
                              ? 'bg-emerald-50 text-emerald-800 border-emerald-300'
                              : it.tier_severity === 'high'
                              ? (it.tokens === 1 ? 'bg-red-50 text-red-700 border-red-200'
                                                 : 'bg-orange-50 text-orange-700 border-orange-200')
                              : 'bg-amber-50 text-amber-700 border-amber-200'}`}>
                          <span className="font-mono">#{it.docnumber}</span> {it.patient}
                          {it.completion
                            ? <span className="text-emerald-600"> ⇢ {it.completion}</span>
                            : <span className="opacity-60"> · {it.tier}</span>}
                        </span>
                      ))}
                      {c.count > 200 && <span className="text-[11px] text-gray-500">+{c.count - 200}…</span>}
                    </div>
                  </details>
                </div>
              )}

              {c.key !== 'short_patient_names' && c.items?.length > 0 && (() => {
                const isItemCodes = !!c.items[0]?.item_code
                return (
                  <details className="mt-1 mr-7">
                    <summary className="text-[11px] text-gray-600 cursor-pointer select-none hover:text-gray-800">
                      {isItemCodes ? `عرض الأصناف (${c.items.length})` : `عرض القائمة (${c.items.length})`}
                    </summary>
                    <div className="mt-1 flex flex-wrap gap-1">
                      {c.items.slice(0, 50).map((it, i) => (
                        <span key={i} className="text-[11px] bg-white/60 border border-current/20 rounded px-1.5 py-0.5">
                          {isItemCodes
                            ? <><span className="font-mono">{it.item_code}</span> — {it.item_name}
                                {it.category_label ? <span className="text-gray-500"> · {it.category_label}</span> : null}
                                {it.lines > 1 ? <span className="text-gray-400"> ×{it.lines}</span> : null}</>
                            : <span className="font-mono">#{it.docnumber}{it.claim ? ` ${fa()} ${it.claim}` : ''}{it.patient ? ` (${it.patient})` : ''}</span>}
                        </span>
                      ))}
                      {c.items.length > 50 && <span className="text-[11px] text-gray-500">+{c.items.length - 50}…</span>}
                    </div>
                  </details>
                )
              })()}
            </div>
          )
        })}
      </div>
    </div>
  )
}


// ═══════════════════════════════════════════════════════════════════════════════
// CLAIM ITEMS TAB — one row per dispensed item, with discount, all revisable
// ═══════════════════════════════════════════════════════════════════════════════

const CAT_BADGE = {
  local:    'bg-green-100 text-green-700',
  imported: 'bg-amber-100 text-amber-700',
  tarsia:   'bg-purple-100 text-purple-700',
}
function ItemCat({ category, label }) {
  return <span className={`inline-block rounded px-1.5 py-0.5 text-xs font-medium ${CAT_BADGE[category] || 'bg-gray-100 text-gray-600'}`}>{label}</span>
}

function ClaimItemsTab({ claimId, claim, onRefresh }) {
  const { confirm: confirmInline, ui: confirmUi } = useConfirm()
  const [data, setData]     = useState(null)
  const [loading, setLoad]  = useState(true)
  const [q, setQ]           = useState('')
  const [matchMode, setMatchMode] = useState('contains')  // contains | begins | ends
  const [searchIn, setSearchIn]   = useState('both')      // both | code | name
  const [catFilter, setCat] = useState('')     // '', local, imported, tarsia, mixed
  const [itemSort, setItemSort] = useState(null)   // shared sort state (null = largest gross first)
  const [sel, setSel]       = useState({})     // item_code -> chosen category
  const [busy, setBusy]     = useState(null)
  const [msg, setMsg]       = useState(null)

  const load = () => {
    setLoad(true)
    insuranceApi.claimItems(claimId).then(r => setData(r.data)).finally(() => setLoad(false))
  }
  useEffect(() => { load() }, [claimId])   // eslint-disable-line

  const apply = async (code) => {
    const cat = sel[code]
    if (!cat) return
    if (!await confirmInline(`تعيين التصنيف "${{ local: 'محلى', imported: 'مستورد', tarsia: 'ترسية' }[cat]}" لكل بنود الصنف ${code} في هذه المطالبة؟`)) return
    setBusy(code); setMsg(null)
    try {
      const { data: res } = await insuranceApi.applyReviewDecision(claimId, code, cat)
      setMsg(`تم تصنيف ${code}: ${res.lines_updated} بند · الصافى ${fmt(res.net_before)} ${fa()} ${fmt(res.net_after)} (${res.net_delta > 0 ? '+' : ''}${fmt(res.net_delta)})`)
      load(); onRefresh && onRefresh()
    } catch (e) {
      setMsg(e.response?.data?.error || 'تعذّر تطبيق التصنيف')
    } finally { setBusy(null) }
  }

  const exportItems = async () => {
    setBusy('export'); setMsg(null)
    try {
      const { data: blob } = await insuranceApi.claimItemsExport(claimId)
      const url = URL.createObjectURL(new Blob([blob], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }))
      const a = document.createElement('a'); a.href = url; a.download = `أصناف_المطالبة_${claim?.claim_number || claimId}.xlsx`
      document.body.appendChild(a); a.click(); document.body.removeChild(a)
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch { setMsg('تعذّر تصدير الأصناف') } finally { setBusy(null) }
  }

  const ith = (align = 'right') => `text-${align} px-2 py-2 font-semibold whitespace-nowrap text-gray-500`
  const co = useColumnOrder('insurance.claim.items', [
    { key: 'row', label: 'م', pinned: true, th: 'text-right px-2 py-2 text-gray-500 font-semibold',
      cell: (it, i) => <td className="px-2 py-1.5 text-gray-400">{i + 1}</td> },
    { key: 'item_code', label: 'الكود', th: ith(), cell: it => (
      <td className="px-2 py-1.5 font-mono text-xs">
        {it.item_code}
        {it.on_force  && <span title="على قائمة الفرض" className="ml-1">🔒</span>}
        {it.on_review && <span title="على قائمة المراجعة (منشأ مزدوج)" className="ml-1">🔀</span>}
      </td>) },
    { key: 'item_name', label: 'الصنف', th: ith(), cell: it => <td className="px-2 py-1.5">{it.item_name}</td> },
    { key: 'origin', label: 'المنشأ', th: ith(),
      cell: it => <td className="px-2 py-1.5 text-xs text-gray-600">{it.origin || <span className="text-gray-300">—</span>}</td> },
    { key: 'contract_classif', label: 'تصنيف التعاقدات', th: ith(), cell: it => (
      <td className="px-2 py-1.5 text-xs text-gray-600">
        {it.contract_classif
          ? <span title={`كود: ${it.contract_classif_code}`}>{it.contract_classif}</span>
          : <span className="text-gray-300">—</span>}
      </td>) },
    { key: 'basic_discount', label: 'خصم أساسى', type: 'number', th: ith('left'),
      cell: it => <td className="px-2 py-1.5 text-left text-gray-600">{it.basic_discount != null ? `${it.basic_discount}%` : '—'}</td> },
    { key: 'line_count', label: 'عدد بنود الصرف', type: 'number', th: ith('center'),
      cell: it => <td className="px-2 py-1.5 text-center text-gray-500">{it.line_count}</td> },
    { key: 'gross', label: 'الإجمالى', type: 'number', th: ith('left'), cell: it => <td className="px-2 py-1.5 text-left">{fmt(it.gross)}</td> },
    { key: 'discount_pct', label: 'نسبة الخصم', type: 'number', th: ith('left'),
      cell: it => <td className="px-2 py-1.5 text-left text-gray-500">{it.discount_pct}%</td> },
    { key: 'discount', label: 'قيمة الخصم', type: 'number', th: ith('left'), cell: it => <td className="px-2 py-1.5 text-left">{fmt(it.discount)}</td> },
    { key: 'net', label: 'الصافى', type: 'number', th: ith('left'), cell: it => <td className="px-2 py-1.5 text-left font-medium">{fmt(it.net)}</td> },
    { key: 'category', label: 'التصنيف', th: ith(), cell: it => {
      const catalogMismatch = it.catalog_category && !it.is_mixed && it.catalog_category !== it.category
      return (
        <td className="px-2 py-1.5">
          {it.is_mixed
            ? <span className="text-xs">
                {it.categories.map(c => <span key={c.category} className="ml-1"><ItemCat category={c.category} label={`${c.label} ×${c.count}`} /></span>)}
              </span>
            : <ItemCat category={it.category} label={it.category_label} />}
          {catalogMismatch && (
            <span title={`تصنيف الكتالوج الحالى: ${it.catalog_label}`}
              className="ml-1 text-[10px] text-amber-600">⚠ كتالوج: {it.catalog_label}</span>
          )}
        </td>)
    } },
    { key: 'assign', label: 'تعديل التصنيف لهذه المطالبة', pinned: true, th: 'text-right px-2 py-2 text-gray-500 font-semibold', cell: it => {
      const sv = sel[it.item_code] || it.category || 'local'
      return (
        <td className="px-2 py-1.5">
          <div className="flex items-center gap-1">
            <select value={sv} onChange={e => setSel(s => ({ ...s, [it.item_code]: e.target.value }))}
              className="border border-gray-300 rounded px-2 py-1 text-xs">
              <option value="local">محلى</option>
              <option value="imported">مستورد</option>
              <option value="tarsia">ترسية</option>
            </select>
            <button onClick={() => apply(it.item_code)} disabled={busy === it.item_code} data-tour="insurance-claim-items-assign-class"
              className="px-2.5 py-1 bg-blue-600 text-white text-xs rounded hover:bg-blue-700 disabled:opacity-50">
              {busy === it.item_code ? '…' : 'تطبيق'}
            </button>
          </div>
        </td>)
    } },
  ])

  if (loading) return <div className="px-6 py-6 text-sm text-gray-400">جارٍ تحميل الأصناف…</div>
  if (!data)   return null

  let items = data.items
  items = filterClaimItems(items, q, matchMode, searchIn)   // search rules; «*» alone = no filter
  if (catFilter === 'mixed') items = items.filter(it => it.is_mixed)
  else if (catFilter)        items = items.filter(it => it.category === catFilter)
  const ITEM_DEFAULT_SORT = { key: 'gross', dir: 'desc', type: 'number' }
  const itemEff = itemSort || ITEM_DEFAULT_SORT
  items = sortRows(items, itemEff, (it, k) => it[k])
  const itemHead = (k, type) => {
    const active = itemEff.key === k
    return { active, dir: active ? itemEff.dir : undefined, ariaSort: ariaSortOf(active, itemEff.dir),
             onSort: () => setItemSort(nextSort(itemSort, k, type, ITEM_DEFAULT_SORT)) }
  }

  return (
    <div className="px-6 py-4">
      {confirmUi}
      <div className="flex items-center gap-2 flex-wrap mb-3">
        <select value={matchMode} onChange={e => setMatchMode(e.target.value)}
          title="طريقة المطابقة" className="border border-gray-300 rounded px-2 py-2 text-sm">
          <option value="contains">يحتوي على</option>
          <option value="notcontains">لا يحتوي على</option>
          <option value="begins">يبدأ بـ</option>
          <option value="ends">ينتهي بـ</option>
        </select>
        <input value={q} onChange={e => setQ(e.target.value)} placeholder="بحث بكود أو اسم الصنف…"
          className="border border-gray-300 rounded px-3 py-2 text-sm w-56" />
        <select value={searchIn} onChange={e => setSearchIn(e.target.value)}
          title="نطاق البحث" className="border border-gray-300 rounded px-2 py-2 text-sm">
          <option value="both">الكود + الاسم</option>
          <option value="code">الكود فقط</option>
          <option value="name">الاسم فقط</option>
        </select>
        {q.trim() && (
          <button onClick={() => setQ('')} title="مسح البحث"
            className="text-gray-400 hover:text-gray-700 text-sm px-1">✕</button>
        )}
        <select value={catFilter} onChange={e => setCat(e.target.value)}
          className="border border-gray-300 rounded px-2 py-2 text-sm">
          <option value="">كل التصنيفات</option>
          <option value="local">محلى</option>
          <option value="imported">مستورد</option>
          <option value="tarsia">ترسية</option>
          <option value="mixed">مختلط (منشأ مزدوج)</option>
        </select>
        <span className="text-sm text-gray-500">{items.length} صنف من {data.item_count}</span>
        <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
        <span className="text-xs text-gray-400 mr-auto">
          نسب الخصم — محلى {data.rates.local}% · مستورد {data.rates.imported}% · ترسية {data.rates.tarsia}%
        </span>
        <button onClick={exportItems} disabled={busy === 'export'} data-tour="insurance-claim-items-export"
          title="كل أصناف المطالبة (بدون فلاتر البحث). لتصدير أصناف عدة مطالبات معاً: تقارير المطالبات ← المطالبات"
          className="px-3 py-2 bg-green-600 text-white text-sm rounded hover:bg-green-700 disabled:opacity-50">
          {busy === 'export' ? 'جارٍ…' : '📥 تصدير Excel'}</button>
      </div>
      {msg && <div className="mb-3 rounded border border-blue-200 bg-blue-50 px-3 py-2 text-xs text-blue-800">{msg}</div>}

      <div className="bg-white rounded-xl border border-gray-200 overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-gray-50 border-b border-gray-200">
            <tr>{colHeads(co, itemHead)}</tr>
          </thead>
          <tbody className="divide-y divide-gray-100">
            {items.map((it, i) => (
              <tr key={it.item_code} className="hover:bg-gray-50">{colCells(co, it, i)}</tr>
            ))}
            {items.length === 0 && (
              <tr><td colSpan={co.ordered.length} className="px-3 py-8 text-center text-gray-400">لا أصناف مطابقة.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}


// ═══════════════════════════════════════════════════════════════════════════════
// VALUE DISCREPANCY TAB
// Compares the frozen snapshot classification against current item master data
// and shows where category / discount / net drifted. Reuses <DataTable>.
// ═══════════════════════════════════════════════════════════════════════════════

// per-prescription net differences vs SOFTECH (sortable)
function SoftechMismatchTable({ rows }) {
  const { sorted, headerProps } = useSortableRows(rows)
  const co = useColumnOrder('insurance.claim.softech_mismatch', [
    { key: 'sequence', label: 'م', type: 'number', th: 'text-center px-2 py-2',
      cell: r => <td className="px-2 py-2 text-center font-mono text-gray-500">{r.sequence || '—'}</td> },
    { key: 'docnumber', label: 'الفاتورة', type: 'number', th: 'text-right px-3 py-2', cell: r => <td className="px-3 py-2 font-mono">#{r.docnumber}</td> },
    { key: 'patient_name', label: 'المريض', th: 'text-right px-3 py-2', cell: r => <td className="px-3 py-2">{r.patient_name || '—'}</td> },
    { key: 'docdate', label: 'التاريخ', type: 'date', th: 'text-right px-3 py-2', cell: r => <td className="px-3 py-2 text-gray-500">{r.docdate || '—'}</td> },
    { key: 'our_gross', label: 'صافينا', type: 'number', th: 'text-left px-3 py-2', cell: r => <td className="px-3 py-2 text-left font-mono">{fmt(r.our_gross)}</td> },
    { key: 'softech_gross', label: 'صافى سوفتك', type: 'number', th: 'text-left px-3 py-2', cell: r => (
      <td className="px-3 py-2 text-left font-mono"
        title={r.softech_gross !== r.softech_at_import ? `عند الاستيراد ${fmt(r.softech_at_import)}` : ''}>
        {fmt(r.softech_gross)}</td>) },
    { key: 'diff', label: 'الفرق', type: 'number', th: 'text-left px-3 py-2', cell: r => (
      <td className="px-3 py-2 text-left font-mono font-bold text-amber-700">
        {r.diff > 0 ? '+' : ''}{fmt(r.diff)}
      </td>) },
    { key: 'softech_status', label: 'سوفتك', th: 'text-center px-3 py-2', cell: r => (
      <td className="px-3 py-2 text-center whitespace-nowrap">
        {r.softech_status === 'pending'
          ? <span className="text-blue-700" title={`أصناف: ${(r.pending_items || []).join('، ')}`}>⇢ بانتظار المزامنة</span>
          : r.softech_status === 'edited'
          ? <span className="text-green-700" title={`عمليات #${(r.softech_runs || []).join('، #')}`}>✓ عُدِّل</span>
          : <span className="text-gray-400">—</span>}
      </td>) },
    { key: 'hint', label: 'ملاحظة', th: 'text-right px-3 py-2', cell: r => <td className="px-3 py-2 text-gray-600">{r.hint}</td> },
  ])
  return (
    <>
    {co.isCustom && <div className="px-3 pt-2"><ColumnOrderReset isCustom={co.isCustom} reset={co.reset} /></div>}
    <table className="w-full text-xs">
      <thead className="bg-amber-100/60 text-amber-900">
        <tr>{colHeads(co, headerProps)}</tr>
      </thead>
      <tbody className="divide-y divide-amber-100">
        {sorted.map((r) => (
          <tr key={r.prescription_id} className={`hover:bg-amber-50/50 ${r.softech_status === 'pending' ? 'bg-blue-50/60' : ''}`}>{colCells(co, r)}</tr>
        ))}
      </tbody>
    </table>
    </>
  )
}

// dual-origin items: pick the classification for this motalba (sortable; the picker itself stays an editor)
function DualOriginTable({ items, reviewSel, setReviewSel, reviewBusy, applyReview }) {
  const { sorted, headerProps } = useSortableRows(items, {
    getValue: (it, k) => (k === 'current' ? it.current_categories.map(c => c.label).join(' ') : it[k]),
  })
  const DTH = 'text-right px-2 py-1 font-semibold'
  const selOf = it => reviewSel[it.item_code]
    || (it.current_categories.length === 1 ? it.current_categories[0].category : it.suggested) || 'local'
  const co = useColumnOrder('insurance.claim.dual_origin', [
    { key: 'item_code', label: 'كود', th: DTH, cell: it => <td className="px-2 py-1 font-mono">{it.item_code}</td> },
    { key: 'item_name', label: 'الصنف', th: DTH, cell: it => <td className="px-2 py-1">{it.item_name}</td> },
    { key: 'line_count', label: 'عدد البنود', type: 'number', th: DTH, cell: it => <td className="px-2 py-1 text-center">{it.line_count}</td> },
    { key: 'total_value', label: 'الإجمالى', type: 'number', th: DTH, cell: it => <td className="px-2 py-1 text-left">{fmt(it.total_value)}</td> },
    { key: 'current', label: 'التصنيف الحالى', th: DTH, cell: it => (
      <td className="px-2 py-1">
        {it.current_categories.map(c => (
          <span key={c.category} className={`inline-block rounded px-1.5 py-0.5 ml-1 ${
            c.category === 'imported' ? 'bg-amber-100 text-amber-700'
            : c.category === 'tarsia' ? 'bg-purple-100 text-purple-700'
            : 'bg-green-100 text-green-700'}`}>
            {c.label}{it.is_mixed ? ` ×${c.count}` : ''}
          </span>
        ))}
      </td>) },
    { key: 'pick', label: 'التصنيف لهذه المطالبة', pinned: true, th: DTH, cell: it => (
      <td className="px-2 py-1">
        <select value={selOf(it)}
          onChange={e => setReviewSel(s => ({ ...s, [it.item_code]: e.target.value }))}
          className="border border-gray-300 rounded px-2 py-1 text-xs">
          <option value="local">محلى</option>
          <option value="imported">مستورد</option>
          <option value="tarsia">ترسية</option>
        </select>
      </td>) },
    { key: 'apply', label: '', pinned: true, th: DTH, cell: it => (
      <td className="px-2 py-1">
        <button data-tour="insurance-claim-discrepancy-review-apply" onClick={() => applyReview(it.item_code, selOf(it))} disabled={reviewBusy === it.item_code}
          className="px-2.5 py-1 bg-purple-600 text-white rounded hover:bg-purple-700 disabled:opacity-50">
          {reviewBusy === it.item_code ? '…' : 'تطبيق'}
        </button>
      </td>) },
  ])
  return (
    <>
    {co.isCustom && <div className="mb-1"><ColumnOrderReset isCustom={co.isCustom} reset={co.reset} /></div>}
    <table className="w-full text-xs">
      <thead className="text-purple-700">
        <tr>{colHeads(co, headerProps)}</tr>
      </thead>
      <tbody>
        {sorted.map(it => (
          <tr key={it.item_code} className="border-t border-purple-100">{colCells(co, it)}</tr>
        ))}
      </tbody>
    </table>
    </>
  )
}

const _lineKey = (l) => l.line_id
const _hasLine = (l) => !!l.line_id
function DiscrepancyTab({ claimId, claim, onRefresh }) {
  const toast = useToast()
  const { confirm: confirmInline, ui: confirmUi } = useConfirm()
  const [data, setData]       = useState(null)
  // write the catalog-applied prices into SOFTECH (one guarded plan, all receipts)
  const [syncPlan, setSyncPlan] = useState(null)
  const [syncBusy, setSyncBusy] = useState(false)
  const [syncMsg, setSyncMsg]   = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError]     = useState(null)
  const [exporting, setExporting] = useState(false)
  const [applying, setApplying]   = useState(false)
  const [applyMsg, setApplyMsg]   = useState(null)
  const [applyPrice, setApplyPrice]       = useState(true)
  const [applyCategory, setApplyCategory] = useState(true)
  // table UX 2b: ticked drifted lines. Empty NEVER means all: «تطبيق على المحدد» needs ticks, and the whole claim goes
  // only through the explicit «تطبيق على كل البنود المتغيّرة» (all: true).
  // lines the apply fixed leave the drift list on the re-read: they stay in place, faded, with a chip (not selectable)
  const acted = useActedRows({ rows: data?.lines, getKey: _lineKey, resetKey: String(claimId) })
  const [visibleLines, onSorted] = useDisplayedRowsLocal(acted.rows)   // Shift ranges follow the order DataTable shows
  const lineFree = useCallback(l => _hasLine(l) && !acted.actedOf(l.line_id), [acted.actedOf])
  const sel = useRowSelection({ rows: acted.rows, visibleRows: visibleLines, getKey: _lineKey, isSelectable: lineFree, resetKey: String(claimId) })
  const [lineFailed, setLineFailed] = useState({})   // line id → why the last apply left it ticked

  const [history, setHistory] = useState([])
  const loadHistory = () => insuranceApi.applyHistory(claimId).then(r => setHistory(r.data)).catch(() => {})

  const [ovPreview, setOvPreview] = useState(null)   // overrides-preview result
  const [ovApplying, setOvApplying] = useState(false)
  const [ovMsg, setOvMsg] = useState(null)
  const loadOverrides = () => insuranceApi.overridesPreview(claimId)
    .then(r => setOvPreview(r.data)).catch(() => setOvPreview(null))

  // Dual-origin (review) items — decide category per motalba
  const [reviewItems, setReviewItems] = useState([])
  const [reviewSel, setReviewSel] = useState({})   // item_code -> chosen category
  const [reviewBusy, setReviewBusy] = useState(null)
  const [reviewMsg, setReviewMsg] = useState(null)
  const loadReview = () => insuranceApi.reviewItems(claimId)
    .then(r => setReviewItems(r.data.items || [])).catch(() => setReviewItems([]))

  const applyReview = async (code, cat) => {
    // `cat` is the EFFECTIVE selection (the dropdown shows a computed default even
    // when reviewSel[code] is still empty) — never read reviewSel here or the
    // button silently no-ops when the user leaves the default untouched.
    if (!cat) return
    setReviewBusy(code); setReviewMsg(null)
    try {
      const { data: res } = await insuranceApi.applyReviewDecision(claimId, code, cat)
      setReviewMsg(`تم تصنيف ${code}: ${res.lines_updated} بند · الصافى ${fmt(res.net_before)} ${fa()} ${fmt(res.net_after)} (${res.net_delta > 0 ? '+' : ''}${fmt(res.net_delta)})`)
      await reload(); await loadHistory(); await loadReview()
      onRefresh && onRefresh()
    } catch (e) {
      setReviewMsg(e.response?.data?.error || 'تعذّر تطبيق التصنيف')
    } finally { setReviewBusy(null) }
  }

  const applyOverrides = async () => {
    if (!await confirmInline('سيتم تطبيق تصويبات تصنيف الأصناف على هذه المطالبة (قابل للتراجع). متابعة؟')) return
    setOvApplying(true); setOvMsg(null)
    try {
      const { data: res } = await insuranceApi.applyOverrides(claimId)
      setOvMsg(`تم تصويب ${res.lines_updated} بند في ${res.prescriptions_updated} روشتة · `
        + `الصافى ${fmt(res.net_before)} ${fa()} ${fmt(res.net_after)} (${res.net_delta > 0 ? '+' : ''}${fmt(res.net_delta)})`)
      await reload(); await loadHistory(); await loadOverrides()
      onRefresh && onRefresh()
    } catch (e) {
      setOvMsg(e.response?.data?.error || 'تعذّر تطبيق التصويبات')
    } finally { setOvApplying(false) }
  }

  const reload = () => {
    setLoading(true); setError(null)
    return insuranceApi.discrepancy(claimId)
      .then(r => setData(r.data))
      .catch(e => setError(e.response?.data?.error || 'تعذّر حساب الفروقات'))
      .finally(() => setLoading(false))
  }
  useEffect(() => { reload(); loadHistory(); loadOverrides(); loadReview() }, [claimId])
  // refresh after a SOFTECH write without unmounting the open review
  const refreshQuiet = () => insuranceApi.discrepancy(claimId).then(r => setData(r.data)).catch(() => {})

  const startSync = async () => {
    setSyncBusy(true); setSyncMsg(null); setSyncPlan(null)
    try {
      const { data: d } = await insuranceApi.repricePlanFromCatalog(claimId)
      if (d.nothing_to_do) setSyncMsg({ ok: d.detail })
      else setSyncPlan(d)
    } catch (e) { setSyncMsg({ err: e?.response?.data?.detail || 'تعذّرت المعاينة' }) }
    finally { setSyncBusy(false) }
  }
  const hasPriceApply = history.some(r => !r.reverted && r.apply_price)

  const revertRun = async (runId) => {
    if (!await confirmInline('سيتم استرجاع القيم الأصلية لهذه العملية. متابعة؟')) return
    try {
      await insuranceApi.revertApplyRun(claimId, runId)
      await reload(); await loadHistory()
      onRefresh && onRefresh()
    } catch (e) {
      toast.error(e.response?.data?.error || 'تعذّر التراجع')
    }
  }

  const exportExcel = async () => {
    setExporting(true)
    try {
      const { data: blob } = await insuranceApi.discrepancyExport(claimId)
      const url = URL.createObjectURL(new Blob([blob], {
        type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      }))
      const a = document.createElement('a')
      a.href = url; a.download = `فروقات_${claimId}.xlsx`
      document.body.appendChild(a); a.click(); document.body.removeChild(a)
      setTimeout(() => URL.revokeObjectURL(url), 1000)   // Edge reads the blob after click
    } finally { setExporting(false) }
  }

  // `all` = the explicit whole-claim button (sends all: true); otherwise only the ticked lines (line_ids).
  // The answer has counts and skipped[{line_id, error}] but not which lines changed, so the drift list is read again:
  // a ticked line is done only if it was not skipped AND is gone from the fresh list; a skipped one carries its error,
  // one that is neither skipped nor fixed stays ticked as «لم يُحدَّث», and if the list cannot be read nothing is done.
  const applyMaster = async (all) => {
    if (!applyPrice && !applyCategory) return
    const ids = all ? null : [...sel.selected]
    if (!all && !ids.length) return
    const scope = ids ? `${ids.length} بند محدد` : 'كل البنود المتغيّرة'
    const what = [applyCategory && 'التصنيف', applyPrice && 'الأسعار'].filter(Boolean).join(' و')
    if (!await confirmInline(`سيتم تحديث ${scope} لتطابق ${what} الحالية في الكتالوج. هذا الإجراء يعدّل قيم المطالبة المجمّدة (قابل للتراجع). متابعة؟`)) return
    setApplying(true); setApplyMsg(null); setLineFailed({})
    try {
      const { data: res } = await insuranceApi.applyCurrentMaster(claimId, {
        apply_price: applyPrice, apply_category: applyCategory,
        ...(ids ? { line_ids: ids } : { all: true }),
      })
      let msg = `تم التحديث: ${res.lines_updated} بند في ${res.prescriptions_updated} روشتة · `
        + `الصافى ${fmt(res.net_before)} ${fa()} ${fmt(res.net_after)} (${res.net_delta > 0 ? '+' : ''}${fmt(res.net_delta)})`
      if (res.skipped_count) {
        const codes = (res.skipped || []).slice(0, 8)
          .map(s => `${s.itemcode || s.line_id} (${s.error})`).join('، ')
        msg += ` · ⚠️ تم تخطّى ${res.skipped_count} بند لتعذّر معالجته: ${codes}`
          + (res.skipped_count > 8 ? ' …' : '')
      }
      setApplyMsg(msg)
      const skipped = new Map((res.skipped || []).filter(x => x.line_id != null).map(x => [x.line_id, x.error || 'تعذّر']))
      let fresh = null
      try { fresh = (await insuranceApi.discrepancy(claimId)).data; setData(fresh) } catch { fresh = null }
      if (!fresh) setApplyMsg(m => `${m} · تم التطبيق لكن تعذر تحديث القائمة — حدّث الصفحة`)
      const before = new Map((data?.lines || []).map(l => [l.line_id, l]))
      if (ids) {
        const left = fresh ? new Set((fresh.lines || []).map(l => l.line_id)) : null
        const done = []
        const failed = []
        for (const i of ids) {
          if (skipped.has(i)) failed.push({ id: i, detail: skipped.get(i) })
          else if (!left) failed.push({ id: i, detail: _READ_FAILED })
          else if (left.has(i)) failed.push({ id: i, detail: 'لم يُحدَّث' })
          else done.push(i)
        }
        setLineFailed(settleBulk({ done, failed }, { selection: sel, acted, rowOf: i => before.get(i), doneResult: 'applied' }))
      } else {
        setLineFailed(Object.fromEntries(skipped))   // «all» acts on no ticks: only skipped lines get a reason
        // a line that was listed and is gone from the fresh list (and not skipped) was fixed: keep it in place, faded
        if (fresh) {
          const left = new Set((fresh.lines || []).map(l => l.line_id))
          before.forEach((row, i) => { if (i != null && !left.has(i) && !skipped.has(i)) acted.mark(i, 'applied', row) })
        }
      }
      await loadHistory()
      onRefresh && onRefresh()
    } catch (e) {
      const why = e.response?.data?.error || 'تعذّر تطبيق التحديث'
      setApplyMsg(why)
      if (ids) setLineFailed(Object.fromEntries(ids.map(i => [i, why])))
    } finally { setApplying(false) }
  }

  if (loading) return <div className="px-6 py-6 text-sm text-gray-400">جارٍ فحص الفروقات…</div>
  if (error)   return <div className="px-6 py-6 text-sm text-red-600">{error}</div>
  if (!data)   return null

  const s = data.summary
  const hasDrift = s.changed_lines > 0

  const deltaCls = v => v > 0.005 ? 'text-green-600' : v < -0.005 ? 'text-red-600' : 'text-gray-400'

  const columns = [
    { key: '_sel', sortable: false, pinned: true, width: 40, align: 'center',
      label: (
        <span onClick={e => e.stopPropagation()}><SelectAllBox selection={sel} label="تحديد كل البنود الظاهرة" /></span>
      ),
      render: (_v, r) => (
        <input type="checkbox" {...sel.boxProps(r)}
          aria-label={`تحديد ${r.item_name || r.itemcode || ''}`} />
      ) },
    { key: 'sequence', label: 'م', type: 'number', width: 45, align: 'center',
      render: (v) => <span className="font-mono text-xs text-gray-500">{v || '—'}</span> },
    { key: 'docnumber', label: 'الفاتورة', type: 'text', width: 80,
      render: (v) => <span className="font-mono text-xs">#{v}</span> },
    { key: 'branchcode', label: 'الفرع', type: 'text', width: 55, align: 'center',
      render: (v) => <span className="font-mono text-xs text-gray-600">{v}</span> },
    { key: 'itemcode', label: 'الكود', type: 'text', width: 70,
      render: (v) => <span className="font-mono text-xs text-gray-500">{v}</span> },
    { key: 'item_name', label: 'الصنف', type: 'text', width: 180,
      render: (v, r) => <>{v}{_chip(acted.actedOf(r.line_id))}{_failNote(_failOf(lineFailed, r.line_id, sel.isSelected(r.line_id)))}</> },
    { key: 'quantity', label: 'كمية', type: 'number', width: 60, align: 'center' },
    { key: 'frozen_unit_price', label: 'سعر مجمّد', type: 'number', width: 95, align: 'left',
      render: v => fmt(v) },
    { key: 'current_unit_price', label: 'سعر حالي', type: 'number', width: 95, align: 'left',
      render: (v, r) => (
        <span className={Math.abs((r.price_delta)||0) > 0.001 ? 'font-bold text-amber-700' : ''}>{fmt(v)}</span>
      ) },
    { key: 'frozen_category_label',  label: 'تصنيف مجمّد', type: 'text', width: 95 },
    { key: 'current_category_label', label: 'تصنيف حالي', type: 'text', width: 95,
      render: (v, r) => (
        <span className={r.frozen_category !== r.current_category
          ? 'font-bold text-amber-700' : ''}>{v}</span>
      ) },
    { key: 'frozen_net',  label: 'صافى مجمّد', type: 'number', width: 100, align: 'left',
      render: v => fmt(v) },
    { key: 'current_net', label: 'صافى حالي', type: 'number', width: 100, align: 'left',
      render: v => fmt(v) },
    { key: 'net_delta', label: 'الفرق', type: 'number', width: 100, align: 'left',
      cellClass: 'font-bold',
      render: v => <span className={deltaCls(v)}>{v > 0 ? '+' : ''}{fmt(v)}</span> },
  ]

  return (
    <div className="px-6 py-4">
      {confirmUi}
      {/* Item-classification corrections (تصويبات) — apply active overrides */}
      {ovPreview && ovPreview.affected_lines > 0 && (
        <div className="mb-4 rounded-lg border border-indigo-200 bg-indigo-50/60 p-3">
          <div className="flex items-center justify-between gap-3 flex-wrap">
            <div className="text-sm text-indigo-900">
              🏷 <b>تصويبات تصنيف الأصناف:</b> {ovPreview.affected_lines} بند في {ovPreview.affected_rx} روشتة
              سيُعاد تصنيفها · الأثر على الصافى{' '}
              <span className={ovPreview.net_delta < 0 ? 'text-red-600 font-bold' : 'text-green-600 font-bold'}>
                {ovPreview.net_delta > 0 ? '+' : ''}{fmt(ovPreview.net_delta)}
              </span>{' '}
              ({fmt(ovPreview.net_before)} {fa()} {fmt(ovPreview.net_projected)})
            </div>
            <button onClick={applyOverrides} disabled={ovApplying} data-tour="insurance-claim-discrepancy-apply-overrides"
              className="px-3 py-2 bg-indigo-600 text-white text-sm rounded hover:bg-indigo-700 disabled:opacity-50">
              {ovApplying ? 'جارٍ التطبيق…' : 'تطبيق التصويبات'}
            </button>
          </div>
          {ovMsg && <div className="mt-2 text-xs text-indigo-800">{ovMsg}</div>}
          <div className="mt-2 overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="text-indigo-700">
                <tr>
                  {['الفاتورة', 'الصنف', 'من', 'إلى', 'الإجمالى', 'فرق الصافى'].map((h, i) => (
                    <th key={i} className="text-right px-2 py-1 font-semibold">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {ovPreview.lines.slice(0, 50).map((l, i) => (
                  <tr key={i} className="border-t border-indigo-100">
                    <td className="px-2 py-1 font-mono">#{l.docnumber}</td>
                    <td className="px-2 py-1">{l.item_name || l.item_code}</td>
                    <td className="px-2 py-1 text-amber-700">{l.from_label}</td>
                    <td className="px-2 py-1 text-green-700 font-medium">{l.to_label}</td>
                    <td className="px-2 py-1 text-left">{fmt(l.line_total)}</td>
                    <td className="px-2 py-1 text-left text-red-600">{l.net_delta > 0 ? '+' : ''}{fmt(l.net_delta)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
      {ovPreview && ovPreview.affected_lines === 0 && ovMsg && (
        <div className="mb-4 rounded-lg border border-green-200 bg-green-50 p-2 text-xs text-green-800">{ovMsg}</div>
      )}

      {/* Dual-origin items — decide classification PER MOTALBA */}
      {reviewItems.length > 0 && (
        <div className="mb-4 rounded-lg border border-purple-200 bg-purple-50/50 p-3">
          <div className="text-sm text-purple-900 mb-2">
            🔀 <b>أصناف مزدوجة المنشأ — قرار يدوي لهذه المطالبة:</b>{' '}
            هذه الأصناف قد تكون محلى أو مستورد حسب المنشأ المصروف. حدّد التصنيف الصحيح لكل صنف في هذه المطالبة.
          </div>
          {reviewMsg && <div className="mb-2 text-xs text-purple-800">{reviewMsg}</div>}
          <div className="overflow-x-auto">
            <DualOriginTable items={reviewItems} reviewSel={reviewSel} setReviewSel={setReviewSel} reviewBusy={reviewBusy} applyReview={applyReview} />
          </div>
        </div>
      )}

      {/* Action bar */}
      <div className="flex items-center gap-3 flex-wrap mb-4">
        <button onClick={exportExcel} disabled={exporting} data-tour="insurance-claim-discrepancy-export"
          className="px-3 py-2 bg-gray-100 text-gray-700 text-sm rounded hover:bg-gray-200 disabled:opacity-50">
          {exporting ? 'جارٍ التصدير…' : 'تصدير Excel'}
        </button>
        <div className="h-6 w-px bg-gray-200" />
        <span className="text-xs text-gray-500">طبّق:</span>
        <label className="text-sm text-gray-600 flex items-center gap-1">
          <input type="checkbox" checked={applyCategory} onChange={e => setApplyCategory(e.target.checked)} />
          التصنيف
        </label>
        <label className="text-sm text-gray-600 flex items-center gap-1">
          <input type="checkbox" checked={applyPrice} onChange={e => setApplyPrice(e.target.checked)} />
          الأسعار
        </label>
        <div className="h-6 w-px bg-gray-200" />
        <span className={`text-xs ${sel.count ? 'text-blue-700 font-medium' : 'text-gray-400'}`}>
          {sel.count ? `${sel.count} بند محدد` : 'لم يُحدَّد بند — لن يُطبَّق شىء إلا بزر «كل البنود المتغيّرة»'}
        </span>
        <button onClick={() => applyMaster(false)} disabled={applying || !hasDrift || sel.count === 0 || (!applyPrice && !applyCategory)}
          data-tour="insurance-claim-discrepancy-apply-catalog"
          className="px-3 py-2 bg-blue-600 text-white text-sm rounded hover:bg-blue-700 disabled:opacity-50">
          {applying ? 'جارٍ التطبيق…' : `تطبيق على المحدد (${sel.count})`}
        </button>
        <button onClick={() => applyMaster(true)} disabled={applying || !hasDrift || (!applyPrice && !applyCategory)}
          data-tour="insurance-claim-discrepancy-apply-all"
          className="px-3 py-2 bg-white border border-blue-600 text-blue-700 text-sm rounded hover:bg-blue-50 disabled:opacity-50">
          {applying ? 'جارٍ التطبيق…' : `تطبيق على كل البنود المتغيّرة (${s.changed_lines})`}
        </button>
        {applyMsg && <span className="text-xs text-gray-600">{applyMsg}</span>}
      </div>
      <p className="text-[11px] text-gray-400 -mt-2 mb-4">
        حدِّد خانتَي «التصنيف»/«الأسعار» لتطبيق أحدهما أو كليهما، وحدِّد صفوفاً بعينها من الجدول لتطبيق التصويب على جزء من البنود فقط.
      </p>

      {/* Summary cards */}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-3 mb-4">
        {[
          { label: 'بنود متغيّرة', value: s.changed_lines, sub: `من ${s.total_lines} بند`,
            cls: hasDrift ? 'text-amber-700' : 'text-green-600' },
          { label: 'تغيّر تصنيف', value: s.category_changes, cls: s.category_changes ? 'text-amber-700' : 'text-gray-400' },
          { label: 'تغيّر سعر', value: s.price_changes, cls: s.price_changes ? 'text-amber-700' : 'text-gray-400' },
          { label: 'فرق الخصم', value: fmt(s.discount_delta), cls: deltaCls(s.discount_delta) },
          { label: 'فرق الصافى الكلي', value: `${s.net_delta > 0 ? '+' : ''}${fmt(s.net_delta)}`,
            cls: deltaCls(s.net_delta), big: true },
        ].map(c => (
          <div key={c.label} className="bg-white border border-gray-200 rounded-xl p-3">
            <p className="text-xs text-gray-500">{c.label}</p>
            <p className={`font-mono mt-1 ${c.big ? 'text-lg font-bold' : 'font-semibold'} ${c.cls || 'text-gray-800'}`}>
              {c.value}
            </p>
            {c.sub && <p className="text-[11px] text-gray-400 mt-0.5">{c.sub}</p>}
          </div>
        ))}
      </div>

      {s.items_not_found > 0 && (
        <div className="mb-3 text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">
          ⚠️ {s.items_not_found} صنف غير موجود في الكتالوج الحالي — تم الإبقاء على قيمته المجمّدة.
        </div>
      )}

      {hasPriceApply && (
        <div className="mb-4 bg-white border border-blue-200 rounded-xl p-4" data-tour="insurance-claim-softech-sync">
          <div className="flex items-start justify-between gap-3 flex-wrap">
            <div>
              <p className="font-semibold text-gray-800 text-sm">مزامنة سوفتك بنفس الأسعار</p>
              <p className="text-xs text-gray-500 mt-0.5">
                يكتب الأسعار التى حدّثها «تطبيق بيانات الكتالوج» على إيصالات سوفتك — كل إيصال بكل أصنافه فى عملية واحدة،
                ويتخطّى ما هو مكتوب فى سوفتك بالفعل. معاينة قراءة فقط أولاً، ثم تأكيد بكتابة عدد الإيصالات.
                {data?.softech_reconciliation?.pending_count > 0 &&
                  <b className="text-blue-700"> · {data.softech_reconciliation.pending_count} روشتة بانتظار المزامنة</b>}
              </p>
            </div>
            <button onClick={startSync} disabled={syncBusy || !!syncPlan} data-tour="insurance-claim-softech-sync-preview"
              className="px-4 py-2 bg-gray-800 text-white text-sm rounded-lg disabled:opacity-40 shrink-0">
              {syncBusy ? 'جارٍ القراءة من سوفتك…' : 'معاينة المزامنة — قراءة فقط'}
            </button>
          </div>
          {syncMsg && <div className={`mt-2 text-sm rounded-lg p-2 ${syncMsg.err ? 'bg-red-50 text-red-700' : 'bg-green-50 text-green-700'}`}>{syncMsg.err || syncMsg.ok}</div>}
          {syncPlan && (
            <div className="mt-3">
              <RepricePlanReview claimId={claimId} claim={claim} plan={syncPlan} setPlan={setSyncPlan}
                onBack={() => setSyncPlan(null)} onChanged={refreshQuiet} />
            </div>
          )}
        </div>
      )}

      {/* SOFTECH gross reconciliation — prescriptions whose gross disagrees with SOFTECH */}
      {data.softech_reconciliation?.can_check && (
        <div className="mb-4">
          {data.softech_reconciliation.mismatch_count === 0 ? (
            <div className="bg-green-50 border border-green-200 rounded-xl px-4 py-3 text-sm text-green-700">
              ✓ صافى كل الروشتات مطابق لسوفتك.
            </div>
          ) : (
            <div className="bg-amber-50 border border-amber-300 rounded-xl p-4">
              <div className="flex items-center justify-between mb-2">
                <p className="font-bold text-amber-800 text-sm">
                  ⚑ روشتات صافيها يختلف عن سوفتك (سلوك Power Query)
                </p>
                <span className="text-xs font-mono text-amber-700">
                  صافينا {fmt(data.softech_reconciliation.our_gross)} مقابل سوفتك {fmt(data.softech_reconciliation.softech_gross)}
                  <span className="font-bold"> ({data.softech_reconciliation.gross_delta > 0 ? '+' : ''}{fmt(data.softech_reconciliation.gross_delta)})</span>
                </span>
              </div>
              <p className="text-xs text-amber-700 mb-3">
                نطبّق معادلة Power Query (محلى×0.83 + مستورد×0.94) وليس صافى سوفتك، لذا الاختلاف متوقع في {data.softech_reconciliation.mismatch_count} روشتة.
                راجع الروشتات التالية وقرّر: احتفظ بقيمة Power Query (تجاوز) أو صحّح التصنيف يدوياً (تبويب البنود / تعديل الروشتة).
                صافى سوفتك هنا يشمل تعديلات «تعديلات سوفتك» المُطبَّقة.
              </p>
              <div className="flex flex-wrap gap-2 mb-2 text-[11px]">
                {data.softech_reconciliation.fixed_by_softech > 0 &&
                  <span className="px-2 py-0.5 rounded bg-green-100 text-green-700">✓ {data.softech_reconciliation.fixed_by_softech} أُصلحت بتعديل سوفتك</span>}
                {data.softech_reconciliation.pending_count > 0 &&
                  <span className="px-2 py-0.5 rounded bg-blue-100 text-blue-700">⇢ {data.softech_reconciliation.pending_count} بانتظار المزامنة</span>}
                <span className="px-2 py-0.5 rounded bg-amber-100 text-amber-800">
                  {data.softech_reconciliation.prescriptions.filter(r => r.softech_status !== 'pending').length} خصم — لا يُصلحه تعديل السعر</span>
              </div>
              <div className="overflow-x-auto rounded-lg border border-amber-200 bg-white">
                <SoftechMismatchTable rows={data.softech_reconciliation.prescriptions} />
              </div>
            </div>
          )}
        </div>
      )}

      {!hasDrift && acted.rows.length === 0 ? (
        <div className="bg-green-50 border border-green-200 rounded-xl px-4 py-6 text-center text-green-700 text-sm">
          ✓ لا توجد فروقات — تصنيف جميع الأصناف مطابق لبيانات الكتالوج الحالية.
        </div>
      ) : (
        <>
          {/* Category moves summary */}
          {data.category_moves.length > 0 && (
            <div className="bg-white border border-gray-200 rounded-xl p-3 mb-4">
              <p className="text-sm font-semibold text-gray-700 mb-2">حركات التصنيف</p>
              <div className="flex flex-wrap gap-2">
                {data.category_moves.map((m, i) => (
                  <div key={i} className="text-xs bg-gray-50 border border-gray-200 rounded-lg px-3 py-1.5">
                    <span className="font-medium">{m.from_label}</span>
                    <span className="text-gray-400 mx-1">{fa()}</span>
                    <span className="font-bold text-amber-700">{m.to_label}</span>
                    <span className="text-gray-400 mx-2">·</span>
                    <span>{m.count} بند</span>
                    <span className="text-gray-400 mx-2">·</span>
                    <span className={deltaCls(m.net_delta)}>
                      {m.net_delta > 0 ? '+' : ''}{fmt(m.net_delta)}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}

          <DataTable
            gridKey="insurance.claim.discrepancy"
            columns={columns}
            rows={acted.rows}
            rowKey={(r, i) => `${r.prescription_id}-${r.itemcode}-${i}`}
            rowClassName={r => _FADE(acted.actedOf(r.line_id))}
            onSorted={onSorted}
            emptyLabel="لا توجد فروقات"
            maxHeight="calc(100vh - 460px)"
          />
          <SelectionBar selection={sel} />
        </>
      )}

      {/* Apply history + undo */}
      {history.length > 0 && (
        <div className="mt-5">
          <p className="text-sm font-semibold text-gray-700 mb-2">سجل تطبيق بيانات الكتالوج</p>
          <div className="space-y-1.5">
            {history.map(run => (
              <div key={run.id}
                className={`flex items-center justify-between gap-3 px-3 py-2 rounded-lg border text-sm ${
                  run.reverted ? 'bg-gray-50 border-gray-200 opacity-70'
                               : 'bg-white border-gray-200'}`}>
                <div className="flex items-center gap-3 min-w-0">
                  <span className="text-xs text-gray-400 font-mono">
                    {toLatinDigits(new Date(run.applied_at).toLocaleString('ar-EG'))}
                  </span>
                  <span className="text-gray-700">
                    {run.lines_updated} بند · {run.prescriptions_updated} روشتة
                  </span>
                  <span className="text-xs text-gray-500">
                    {[run.apply_category && 'تصنيف', run.apply_price && 'سعر'].filter(Boolean).join(' + ')}
                  </span>
                  <span className={`text-[11px] rounded px-1.5 py-0.5 shrink-0 ${
                    run.scoped ? 'bg-blue-50 text-blue-700 border border-blue-200'
                               : 'bg-gray-100 text-gray-500'}`}
                    title={run.scoped ? `طُبِّق على ${run.scope_count} بند محدد من الجدول` : 'طُبِّق على كل البنود المتغيّرة'}>
                    {run.scoped ? `محدد · ${run.scope_count} بند` : 'الكل'}
                  </span>
                  <span className={`font-mono text-xs ${deltaCls(run.net_delta)}`}>
                    {run.net_delta > 0 ? '+' : ''}{fmt(run.net_delta)}
                  </span>
                  {run.applied_by && <span className="text-xs text-gray-400">— {run.applied_by}</span>}
                </div>
                {run.reverted ? (
                  <span className="text-xs text-gray-500 shrink-0">
                    تم التراجع{run.reverted_by ? ` — ${run.reverted_by}` : ''}
                  </span>
                ) : (
                  <button data-tour="insurance-claim-discrepancy-revert" onClick={() => revertRun(run.id)}
                    className="px-3 py-1 bg-amber-100 text-amber-700 text-xs rounded hover:bg-amber-200 shrink-0">
                    تراجع
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}


// ═══════════════════════════════════════════════════════════════════════════════
// PIVOT / CROSS-TAB ANALYSIS TAB
// Reuses the shared <DataTable> component and the /pivot backend endpoint.
// No charting lib needed — table-based summary + cross-tab.
// ═══════════════════════════════════════════════════════════════════════════════

// Multi-select dimension picker: chips (in order) + an "add" dropdown
function DimPicker({ label, selected, available, onChange, accent = 'blue' }) {
  const remaining = available.filter(d => !selected.includes(d.key))
  const labelOf = (k) => available.find(d => d.key === k)?.label || k
  const chip = accent === 'purple' ? 'bg-purple-100 text-purple-700' : 'bg-blue-100 text-blue-700'
  return (
    <div className="min-w-[220px]">
      <label className="block text-xs text-gray-500 mb-1">{label}</label>
      <div className="flex flex-wrap items-center gap-1 border border-gray-300 rounded px-2 py-1.5 min-h-[38px]">
        {selected.map((k, i) => (
          <span key={k} className={`inline-flex items-center gap-1 text-xs rounded px-1.5 py-0.5 ${chip}`}>
            {i > 0 && <span className="text-gray-400">›</span>}
            {labelOf(k)}
            <button onClick={() => onChange(selected.filter(x => x !== k))}
              className="text-current/70 hover:text-red-600 font-bold">×</button>
          </span>
        ))}
        {remaining.length > 0 && (
          <select value="" onChange={e => e.target.value && onChange([...selected, e.target.value])}
            className="text-xs border-0 bg-transparent focus:outline-none text-gray-500 cursor-pointer">
            <option value="">{selected.length ? '+ إضافة' : '— اختر —'}</option>
            {remaining.map(d => <option key={d.key} value={d.key}>{d.label}</option>)}
          </select>
        )}
      </div>
    </div>
  )
}

function PivotTab({ claimId }) {
  const { ask, ui: confirmUi } = useConfirm()
  const [source,  setSource]  = useState('prescriptions')
  const [config,  setConfig]  = useState({ dimensions: [], measures: [] })
  const [rowDims, setRowDims] = useState(['relative'])   // multiple row groupings
  const [colDims, setColDims] = useState([])             // multiple column groupings
  const [measure, setMeasure] = useState('net')
  const [result,  setResult]  = useState(null)
  const [loading, setLoading] = useState(false)
  const [error,   setError]   = useState(null)

  useEffect(() => {
    insuranceApi.pivotConfig(source)
      .then(r => {
        setConfig(r.data)
        const dims = r.data.dimensions.map(d => d.key)
        const meas = r.data.measures.map(m => m.key)
        setRowDims(prev => { const f = prev.filter(k => dims.includes(k)); return f.length ? f : [dims[0]].filter(Boolean) })
        setColDims(prev => prev.filter(k => dims.includes(k)))
        if (!meas.includes(measure)) setMeasure(meas[0] || '')
      })
      .catch(() => setConfig({ dimensions: [], measures: [] }))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [source])

  const [exporting, setExporting] = useState(false)
  const [templates, setTemplates] = useState([])
  const loadTemplates = () => insuranceApi.pivotTemplates().then(r => setTemplates(r.data.results || r.data)).catch(() => {})
  useEffect(() => { loadTemplates() }, [])

  const applyTemplate = (t) => {
    if (!t) return
    setSource(t.source)
    setRowDims((t.row_dim || '').split(',').filter(Boolean))
    setColDims((t.col_dim || '').split(',').filter(Boolean))
    setMeasure(t.measure)
  }
  const saveTemplate = async () => {
    const name = await ask('اسم القالب؟', { confirmLabel: 'حفظ', input: { required: true } })
    if (!name) return
    await insuranceApi.savePivotTemplate({ name, source, row_dim: rowDims.join(','), col_dim: colDims.join(','), measure })
    loadTemplates()
  }

  const run = useCallback(() => {
    if (!rowDims.length && !colDims.length) { setResult(null); return }
    setLoading(true); setError(null)
    insuranceApi.pivot({ source, rows: rowDims.join(','), cols: colDims.join(','), measure, claim_id: claimId })
      .then(r => setResult(r.data))
      .catch(e => setError(e.response?.data?.error || 'تعذّر تنفيذ التحليل'))
      .finally(() => setLoading(false))
  }, [source, rowDims, colDims, measure, claimId])

  useEffect(() => { run() }, [run])

  async function exportExcel() {
    setExporting(true)
    try {
      const { data } = await insuranceApi.pivotExport({
        source, rows: rowDims.join(','), cols: colDims.join(','), measure, claim_id: claimId,
      })
      const blob = new Blob([data], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' })
      const url  = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url; link.download = `تحليل_${claimId}.xlsx`
      document.body.appendChild(link); link.click(); document.body.removeChild(link)
      setTimeout(() => URL.revokeObjectURL(url), 1000)   // Edge reads the blob after click
    } catch { setError('تعذّر تصدير الملف') } finally { setExporting(false) }
  }

  // Build DataTable columns + rows from the multi-dim result
  const { columns, tableRows } = (() => {
    if (!result) return { columns: [], tableRows: [] }
    const rd = result.row_dims || []
    const cols = rd.map((d, i) => ({
      key: `d${i}`, label: d.label, type: 'text', align: 'right', width: 180,
    }))
    const hasCols = (result.columns || []).length > 0
    if (hasCols) {
      result.columns.forEach(c => cols.push({
        key: c.key, label: c.labels.join(' / '), type: 'number', align: 'left', width: 130, render: v => fmt(v),
      }))
      cols.push({ key: '_total', label: 'الإجمالى', type: 'number', align: 'left', width: 140,
        cellClass: 'font-bold bg-gray-50', render: v => fmt(v) })
    } else {
      cols.push({ key: '_total', label: result.measure_label, type: 'number', align: 'left', width: 160, render: v => fmt(v) })
    }
    const tableRows = (result.rows || []).map(r => {
      const o = { _total: r._total }
      ;(r.dims || []).forEach((dv, i) => { o[`d${i}`] = dv })
      if (hasCols) Object.assign(o, r.values || {})
      return o
    })
    return { columns: cols, tableRows }
  })()

  const sel = 'border border-gray-300 rounded px-2 py-1.5 text-sm'

  return (
    <div className="px-6 py-4">
      {confirmUi}
      <div className="flex flex-wrap gap-3 items-end mb-4 bg-white rounded-xl border border-gray-200 p-4">
        <div>
          <label className="block text-xs text-gray-500 mb-1">المصدر</label>
          <select className={sel} value={source} onChange={e => setSource(e.target.value)}>
            <option value="prescriptions">الروشتات</option>
            <option value="lines">بنود الأصناف</option>
          </select>
        </div>
        <DimPicker label="تجميع الصفوف (يمكن اختيار أكثر من بُعد)" selected={rowDims}
          available={config.dimensions} onChange={setRowDims} accent="blue" />
        <DimPicker label="تجميع الأعمدة (اختياري، متعدد)" selected={colDims}
          available={config.dimensions.filter(d => !rowDims.includes(d.key))} onChange={setColDims} accent="purple" />
        <div>
          <label className="block text-xs text-gray-500 mb-1">المقياس</label>
          <select className={sel} value={measure} onChange={e => setMeasure(e.target.value)}>
            {config.measures.map(m => <option key={m.key} value={m.key}>{m.label}</option>)}
          </select>
        </div>
        <div>
          <label className="block text-xs text-gray-500 mb-1">قالب محفوظ</label>
          <div className="flex items-center gap-1">
            <select className={sel} value=""
              onChange={e => { const t = templates.find(x => String(x.id) === e.target.value); if (t) applyTemplate(t) }}>
              <option value="">— اختر —</option>
              {templates.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}
            </select>
            <button data-tour="insurance-claim-pivot-save-template" onClick={saveTemplate} title="حفظ الإعداد الحالي كقالب"
              className="px-2 py-1.5 bg-gray-100 text-gray-700 text-sm rounded hover:bg-gray-200">💾</button>
          </div>
        </div>
        {result && (
          <div className="mr-auto flex items-center gap-4">
            <div className="text-left">
              <p className="text-xs text-gray-500">الإجمالى الكلي</p>
              <p className="font-mono font-bold text-lg text-gray-900">{fmt(result.grand_total)}</p>
            </div>
            <button data-tour="insurance-claim-pivot-export" onClick={exportExcel} disabled={exporting || !result.rows?.length}
              className="px-4 py-2 bg-green-600 text-white text-sm rounded hover:bg-green-700 disabled:opacity-50">
              {exporting ? 'جارٍ التصدير…' : 'تصدير Excel'}
            </button>
          </div>
        )}
      </div>

      {error && <div className="text-sm text-red-600 mb-3">{error}</div>}
      {loading && <div className="text-sm text-gray-400 mb-3">جارٍ التحليل…</div>}

      {result && (
        <>
          <DataTable
            gridKey="insurance.claim.pivot"
            columns={columns}
            rows={tableRows}
            rowKey={(r, i) => `${r.d0 || ''}-${i}`}
            emptyLabel="لا توجد بيانات للتحليل"
            maxHeight="calc(100vh - 360px)"
            defaultSort={{ key: '_total', dir: 'desc' }}
          />
          {(result.columns?.length > 0) && (
            <div className="mt-2 bg-gray-50 border border-gray-200 rounded-lg px-4 py-2 text-xs text-gray-600 flex flex-wrap gap-4">
              <span className="font-semibold">إجماليات الأعمدة:</span>
              {result.columns.map(c => (
                <span key={c.key}>{c.labels.join(' / ')}: <span className="font-mono">{fmt(result.totals[c.key])}</span></span>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  )
}
