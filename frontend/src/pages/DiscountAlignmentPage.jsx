import { Fragment, useState, useMemo, useCallback } from 'react'
import { useQuery, useMutation, useQueryClient, keepPreviousData } from '@tanstack/react-query'
import { pricingApprovalsApi } from '../api/client'
import useSortableRows from '../hooks/useSortableRows'
import SortTh from '../components/SortTh'
import useColumnOrder from '../hooks/useColumnOrder'
import useRowSelection from '../hooks/useRowSelection'
import useActedRows from '../hooks/useActedRows'
import SelectionBar from '../components/SelectionBar'
import SelectAllBox from '../components/SelectAllBox'
import { settleBulk } from '../utils/bulkSettle'
import ColumnOrderReset from '../components/ColumnOrderReset'
import { useToast } from '../components/ui'
import { useConfirm } from '../components/InlineConfirm'

const FLAG_META = {
  origin_vs_discount: { label: 'الخصم ≠ نسبة المنشأ',       cls: 'bg-red-100 text-red-700' },
  store_vs_discount:  { label: 'الخصم ≠ نسبة التعاقد',      cls: 'bg-orange-100 text-orange-700' },
  origin_vs_store:    { label: 'المنشأ ≠ التعاقد',          cls: 'bg-amber-100 text-amber-800' },
  master_vs_discount: { label: 'الخصم ≠ السياسة الرئيسية',  cls: 'bg-purple-100 text-purple-700' },
}
const FLAG_OPTIONS = [{ value: '', label: 'كل التنبيهات' },
  ...Object.entries(FLAG_META).map(([v, m]) => ({ value: v, label: m.label }))]

// Target % the classification labels SHOULD reflect (master-policy direction:
// the real discount is the truth, labels get fixed to match).
const getKey = r => r.item_id
const MAX_APPLY = 1000   // the server refuses more than 1000 items in one call

// Per-item results come back keyed by `softech_id` (only the not-found case carries `item_id`). Map them
// onto the ticked item ids: a result that maps to no loaded row, or an id with no result, is never done.
export function settleAlignment(ids, results, rows) {
  const itemOf = new Map(rows.map(r => [String(r.softech_id), r.item_id]))
  const byItem = new Map()
  for (const res of results || []) {
    const id = itemOf.get(String(res.softech_id)) ?? res.item_id
    if (id !== undefined && id !== null) byItem.set(id, res)
  }
  const done = []
  const failed = []
  for (const id of ids) {
    const res = byItem.get(id)
    if (!res) failed.push({ id, detail: 'لم يصل رد من السيرفر' })
    else if (res.ok === false || res.ok === undefined) failed.push({ id, detail: res.error || 'فشل' })
    else done.push({ id, result: res.unchanged ? 'unchanged' : 'applied' })
  }
  return { done, failed }
}

const targetPct = r => (r.master_pct != null ? Number(r.master_pct) : Number(r.pharmacy_discp))

function Pct({ v }) {
  if (v == null || v === '') return <span className="text-gray-300">—</span>
  return <span className="tabular-nums">{Number(v)}%</span>
}

// Create a NEW classification tier in a SOFTECH lookup table (Phase 3).
// Preview-first: shows the exact proposed row (copied from a template) before writing.
function CreateTierModal({ onClose, onCreated }) {
  const toast = useToast()
  const { confirm: confirmInline, ui: confirmUi } = useConfirm()
  const [kind, setKind]   = useState('store')       // 'store' | 'origin'
  const [label, setLabel] = useState('')
  const [code, setCode]   = useState('')
  const [preview, setPreview] = useState(null)
  const [busy, setBusy]   = useState(false)

  const doPreview = async () => {
    if (!label.trim()) { toast.warning('أدخل اسم التصنيف (يُفضّل أن يتضمن النسبة، مثال: Med: Imported 20%)'); return }
    setBusy(true); setPreview(null)
    try {
      const r = await pricingApprovalsApi.tierPreview({ kind, label, code: code || undefined })
      setPreview(r.data)
    } catch (e) { toast.error(e?.response?.data?.detail || 'تعذّرت المعاينة (تأكد من اتصال SOFTECH)') }
    finally { setBusy(false) }
  }

  const doCreate = async () => {
    if (!preview) { toast.warning('اعرض المعاينة أولاً'); return }
    if (preview.code_exists) { toast.warning('الكود مستخدم بالفعل — غيّر الكود'); return }
    if (!await confirmInline(
      `إنشاء تصنيف جديد فى SOFTECH (${preview.table}):\n` +
      `• الكود: ${preview.new_code}\n• الاسم: ${label}\n\n` +
      `سيُنسخ صف موجود كقالب مع تغيير الكود والاسم فقط. متابعة؟`,
      { confirmLabel: 'إنشاء فى SOFTECH' }
    )) return
    setBusy(true)
    try {
      const r = await pricingApprovalsApi.tierCreate({ kind, label, code: code || undefined })
      toast.success(`تم الإنشاء — الكود ${r.data.code}. يمكنك الآن توجيه الأصناف إليه.`)
      onCreated?.(); onClose()
    } catch (e) { toast.error(e?.response?.data?.detail || 'فشل الإنشاء') }
    finally { setBusy(false) }
  }

  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4" dir="rtl" onClick={onClose}>
      {confirmUi}
      <div className="bg-white rounded-2xl shadow-2xl w-full max-w-xl max-h-[85vh] overflow-hidden flex flex-col" onClick={e => e.stopPropagation()}>
        <div className="px-5 py-3 border-b border-gray-100 flex items-center justify-between">
          <h3 className="font-black text-gray-900">➕ تصنيف جديد فى SOFTECH</h3>
          <button onClick={onClose} className="text-gray-400 hover:text-gray-700 text-lg">✕</button>
        </div>
        <div className="p-5 space-y-3 overflow-y-auto">
          <div className="flex gap-2">
            <label className="flex-1">
              <span className="text-xs text-gray-500 block mb-1">النوع</span>
              <select value={kind} onChange={e => { setKind(e.target.value); setPreview(null) }}
                className="w-full border border-gray-200 rounded-lg px-2 py-1.5 text-sm">
                <option value="store">تصنيف خصم التعاقدات (custdiscpclassif)</option>
                <option value="origin">المنشأ (itemsorigin)</option>
              </select>
            </label>
            <label className="w-28">
              <span className="text-xs text-gray-500 block mb-1">الكود (اختياري)</span>
              <input value={code} onChange={e => { setCode(e.target.value); setPreview(null) }} placeholder="تلقائى"
                className="w-full border border-gray-200 rounded-lg px-2 py-1.5 text-sm text-center" />
            </label>
          </div>
          <label className="block">
            <span className="text-xs text-gray-500 block mb-1">الاسم (يتضمن النسبة)</span>
            <input value={label} onChange={e => { setLabel(e.target.value); setPreview(null) }}
              placeholder="مثال: Med: Imported 20%"
              className="w-full border border-gray-200 rounded-lg px-3 py-1.5 text-sm" />
          </label>

          <button data-tour="pricing-alignment-tier-preview" onClick={doPreview} disabled={busy}
            className="text-xs px-3 py-1.5 rounded-lg bg-gray-700 text-white font-semibold hover:bg-gray-800 disabled:opacity-50">
            {busy ? '⏳...' : '👁 معاينة'}
          </button>

          {preview && (
            <div className="border border-gray-200 rounded-lg p-3 bg-gray-50 text-xs space-y-1.5">
              <div className="flex items-center gap-2">
                <span className="font-semibold">الجدول:</span> <code>{preview.table}</code>
                <span className="font-semibold mr-2">الكود الجديد:</span> <b>{preview.new_code}</b>
                {preview.code_exists && <span className="text-red-600 font-semibold">⚠ الكود مستخدم!</span>}
              </div>
              <div className="text-gray-500">أعمدة الاسم: {preview.desc_cols.join('، ') || '—'} · إجمالى الأعمدة: {preview.columns.length}</div>
              <div className="font-semibold text-gray-700 pt-1">الصف المقترح:</div>
              <div className="max-h-40 overflow-y-auto bg-white rounded border border-gray-100 p-2 grid grid-cols-2 gap-x-3 gap-y-0.5">
                {Object.entries(preview.proposed_row).map(([k, v]) => (
                  <div key={k} className={preview.desc_cols.includes(k) || k === preview.code_col ? 'text-indigo-700 font-semibold' : 'text-gray-500'}>
                    <span className="text-gray-400">{k}:</span> {v ?? '∅'}
                  </div>
                ))}
              </div>
              <p className="text-[10px] text-gray-400">الأعمدة الأخرى مأخوذة من صف قالب موجود (لضمان القيم الإلزامية).</p>
            </div>
          )}
        </div>
        <div className="px-5 py-3 border-t border-gray-100 flex gap-2 justify-end">
          <button onClick={onClose} className="text-xs px-3 py-1.5 rounded-lg border border-gray-200 text-gray-600">إلغاء</button>
          <button data-tour="pricing-alignment-tier-create-softech" onClick={doCreate} disabled={busy || !preview || preview.code_exists}
            className="text-xs px-4 py-1.5 rounded-lg bg-indigo-600 text-white font-semibold hover:bg-indigo-700 disabled:opacity-40">
            {busy ? '⏳ جارٍ...' : '✔ إنشاء فى SOFTECH'}
          </button>
        </div>
      </div>
    </div>
  )
}

export default function DiscountAlignmentPage() {
  const qc = useQueryClient()
  const toast = useToast()
  const { confirm: confirmInline, ui: confirmUi } = useConfirm()
  const [search, setSearch]     = useState('')
  const [flag, setFlag]         = useState('')
  const [onlyMis, setOnlyMis]   = useState(true)
  const [inclInactive, setIncl] = useState(false)
  const [failedBy, setFailedBy]  = useState({ key: '', map: {} })
  const [newOrigin, setNewOrigin] = useState('')
  const [newStore, setNewStore]   = useState('')
  const [showCreate, setShowCreate] = useState(false)

  const { data, isLoading, isFetching } = useQuery({
    queryKey: ['discount-alignment', search, flag, onlyMis, inclInactive],
    queryFn: () => pricingApprovalsApi.alignmentScan({
      search: search || undefined, flag: flag || undefined,
      only_misaligned: onlyMis ? '1' : '0',
      include_inactive: inclInactive ? '1' : undefined, limit: 3000,
    }).then(r => r.data),
    placeholderData: keepPreviousData,
  })
  const { data: tiers } = useQuery({
    queryKey: ['alignment-tiers'],
    queryFn: () => pricingApprovalsApi.alignmentTiers().then(r => r.data),
    staleTime: 10 * 60_000,
  })

  const serverRows = useMemo(() => data?.rows || [], [data])
  // every query param of the scan clears the ticks and the faded rows (nothing hidden is ever sent)
  const resetKey = `${search}|${flag}|${onlyMis}|${inclInactive}`
  // an item we just applied stays listed, faded, with its result, until the filters change
  const acted = useActedRows({ rows: serverRows, getKey, resetKey })
  const { actedOf } = acted
  const rows = acted.rows
  const { sorted: sortedRows, headerProps } = useSortableRows(rows, {
    getValue: (r, k) => (k === 'target' ? targetPct(r) : k === 'flags' ? (r.flags || []).length : r[k]),
  })
  const stats = data?.stats || {}
  const origins = tiers?.origins || []
  const stores  = tiers?.store_classifs || []

  const isSelectable = useCallback(r => !actedOf(r.item_id), [actedOf])
  const sel = useRowSelection({ rows: sortedRows, getKey, isSelectable, resetKey })
  const failures = failedBy.key === resetKey ? failedBy.map : {}
  const selRows = useMemo(() => rows.filter(r => sel.selected.has(r.item_id)), [rows, sel.selected])
  // Distinct target %s among the selected rows (to guide/validate the fix)
  const targets = useMemo(() => [...new Set(selRows.map(targetPct).filter(Number.isFinite))], [selRows])
  const oneTarget = targets.length === 1 ? targets[0] : null


  // movable columns (grid wave 2): drag a header / Alt+←→; the tick box stays first
  const columns = [
    { key: 'sel', pinned: true, th: 'px-2 py-2 w-8 text-center',
      label: <span data-tour="pricing-alignment-select-all"><SelectAllBox selection={sel} className="rounded" /></span>,
      cell: r => (
        <td className="px-2 py-2 text-center">
          <input type="checkbox" aria-label="تحديد" {...sel.boxProps(r)} className="rounded" />
        </td>) },
    { key: 'name', label: 'الصنف', type: 'text', th: 'px-3 py-2 text-right', cell: r => (
      <td className="px-3 py-2">
        <div className="font-medium text-gray-900 whitespace-nowrap">{r.name}</div>
        <div className="text-[11px] text-gray-400">{r.softech_id}{r.no_more_use && <span className="text-red-400"> · موقوف</span>}</div>
        {actedOf(r.item_id) && (
          <div className="text-[11px] text-emerald-700">
            {actedOf(r.item_id).result === 'unchanged' ? '✓ كان مطابقًا — لم يتغير' : '✓ اتطبّق على SOFTECH'}
          </div>)}
        {failures[r.item_id] !== undefined && <div className="text-[11px] text-amber-700">{failures[r.item_id]}</div>}
      </td>) },
    { key: 'supplier_name', label: 'المورد', type: 'text', th: 'px-3 py-2 text-right', cell: r => <td className="px-3 py-2 text-xs text-gray-600 whitespace-nowrap">{r.supplier_name || r.supplier_code}</td> },
    { key: 'origin_name', label: 'المنشأ (الحالى)', type: 'text', th: 'px-3 py-2 text-right', cell: r => <td className="px-3 py-2 text-xs text-gray-600 whitespace-nowrap">{r.origin_name}</td> },
    { key: 'pharmacy_discp', label: 'خصم أساسى', type: 'number', th: 'px-3 py-2 text-center', cell: r => <td className="px-3 py-2 text-center font-bold text-gray-800"><Pct v={r.pharmacy_discp} /></td> },
    { key: 'origin_pct', label: 'منشأ %', type: 'number', th: 'px-3 py-2 text-center', cell: r => <td className="px-3 py-2 text-center text-gray-500"><Pct v={r.origin_pct} /></td> },
    { key: 'store_pct', label: 'تعاقد %', type: 'number', th: 'px-3 py-2 text-center', cell: r => <td className="px-3 py-2 text-center text-gray-500"><Pct v={r.store_pct} /></td> },
    { key: 'target', label: 'الهدف', type: 'number', th: 'px-3 py-2 text-center', cell: r => {
      const tp = targetPct(r)
      return (
        <td className="px-3 py-2">
          <div className="text-center font-bold text-emerald-700 tabular-nums">
            {Number.isFinite(tp) ? `${tp}%` : '—'}
          </div>
          {(r.suggested_origin_name || r.suggested_store_name) ? (
            <div className="text-[10px] text-emerald-600 leading-tight mt-0.5 whitespace-nowrap">
              {r.suggested_origin_name && <div>منشأ ← {r.suggested_origin_name}</div>}
              {r.suggested_store_name && <div>خصم ← {r.suggested_store_name}</div>}
            </div>
          ) : r.misaligned && (
            <div className="text-[10px] text-amber-500 mt-0.5 whitespace-nowrap" title="لا يوجد تصنيف مطابق — يلزم إنشاؤه (المرحلة 3)">
              لا تصنيف مطابق
            </div>
          )}
        </td>
      ) } },
    { key: 'flags', label: 'التنبيهات', type: 'number', th: 'px-3 py-2 text-right', cell: r => (
      <td className="px-3 py-2">
        <div className="flex flex-wrap gap-1">
          {r.flags.map(f => (
            <span key={f} className={`text-[10px] px-1.5 py-0.5 rounded font-medium ${FLAG_META[f]?.cls || 'bg-gray-100 text-gray-500'}`}>
              {FLAG_META[f]?.label || f}
            </span>
          ))}
        </div>
      </td>) },
  ]
  const co = useColumnOrder('sales.discount_alignment', columns)

  // Selected rows that carry a family-aware suggestion (for per-row apply)
  const selWithSugg = useMemo(
    () => selRows.filter(r => r.suggested_origin_code || r.suggested_store_code),
    [selRows])

  const applyMut = useMutation({
    mutationFn: ({ payload }) => pricingApprovalsApi.alignmentApply(payload).then(r => r.data),
    onSuccess: (res, { ids }) => {
      toast[res.failed ? 'warning' : 'success'](`تم التطبيق: ${res.applied} نجح · ${res.failed} فشل.`, res.note || undefined)
      const { done, failed } = settleAlignment(ids, res.results, serverRows)
      // failed rows stay ticked with their reason; applied ones untick and stay faded in place
      const map = settleBulk({ done: done.map(d => d.id), failed }, { selection: sel })
      for (const d of done) acted.mark(d.id, d.result, rows.find(r => r.item_id === d.id))
      setFailedBy({ key: resetKey, map })
      if (failed.length === 0) { setNewOrigin(''); setNewStore('') }
      qc.invalidateQueries({ queryKey: ['discount-alignment'] })
    },
    onError: (err) => toast.error(err?.response?.data?.detail || 'فشل التطبيق'),
  })

  // Uniform: one target tier for all selected
  const doApply = async () => {
    if (!newOrigin && !newStore) { toast.warning('اختر المنشأ الجديد و/أو تصنيف الخصم الجديد'); return }
    const oLbl = origins.find(o => o.code === newOrigin)?.name || '—'
    const sLbl = stores.find(s => s.code === newStore)?.name || '—'
    if (!await confirmInline(
      `تطبيق مُوحَّد على ${sel.count} صنف في SOFTECH:\n` +
      (newOrigin ? `• المنشأ ← ${oLbl}\n` : '') +
      (newStore  ? `• تصنيف الخصم ← ${sLbl}\n` : '') +
      `\nستُكتب على HQ وتنتشر للفروع خلال ~30 دقيقة. متابعة؟`,
      { confirmLabel: 'تطبيق فى SOFTECH' }
    )) return
    const ids = [...sel.selected]
    applyMut.mutate({ ids, payload: { item_ids: ids, origin_code: newOrigin || undefined, store_classif: newStore || undefined } })
  }

  // Per-row: apply each selected item's OWN family-aware suggestion
  const doApplySuggestions = async () => {
    if (selWithSugg.length === 0) { toast.warning('لا توجد اقتراحات للأصناف المحددة'); return }
    if (!await confirmInline(
      `تطبيق الاقتراح المناسب لكل صنف (${selWithSugg.length} صنف) في SOFTECH:\n` +
      `يُعيَّن لكل صنف المنشأ/تصنيف الخصم المطابق لفئته ونسبته.\n` +
      `ستُكتب على HQ وتنتشر للفروع خلال ~30 دقيقة. متابعة؟`,
      { confirmLabel: 'تطبيق فى SOFTECH' }
    )) return
    applyMut.mutate({
      ids: selWithSugg.map(r => r.item_id),
      payload: {
        changes: selWithSugg.map(r => ({
          item_id: r.item_id,
          origin_code:  r.suggested_origin_code  || undefined,
          store_classif: r.suggested_store_code  || undefined,
        })),
      },
    })
  }

  const overCap = sel.count > MAX_APPLY
  const tierOpt = t => `${t.name}${t.pct != null ? ` · ${Number(t.pct)}%` : ''}`

  return (
    <div dir="rtl" className="p-4 space-y-3">
      {confirmUi}
      {/* Header */}
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div>
          <h1 className="text-lg font-black text-gray-900">🎯 مطابقة الخصومات</h1>
          <p className="text-xs text-gray-400 mt-0.5">
            الخصم الفعلى هو المرجع — تُصحَّح تسميات التصنيف/المنشأ القديمة لتطابقه (تُكتب على SOFTECH)
          </p>
        </div>
        <div data-tour="pricing-alignment-stats" className="flex items-center gap-2">
          <div className="text-xs px-3 py-1.5 rounded-lg bg-gray-100 text-gray-600 font-semibold">
            مفحوص: <b>{(stats.checked || 0).toLocaleString('en-US')}</b>
          </div>
          <div className="text-xs px-3 py-1.5 rounded-lg bg-red-50 text-red-700 font-semibold ring-1 ring-red-200">
            غير متوافق: <b>{(stats.flagged || 0).toLocaleString('en-US')}</b>
          </div>
          {isFetching && <span className="text-xs text-gray-400 animate-pulse">جارٍ الفحص...</span>}
        </div>
      </div>

      {/* Filters */}
      <div data-tour="pricing-alignment-filters" className="flex flex-wrap items-center gap-2 bg-white border border-gray-200 rounded-xl px-3 py-2">
        <input data-tour="pricing-alignment-search" value={search} onChange={e => setSearch(e.target.value)} placeholder="🔍 ابحث باسم الصنف..."
          className="border border-gray-200 rounded-lg px-3 py-1.5 text-sm w-64 focus:outline-none focus:border-brand-400" />
        <select data-tour="pricing-alignment-flag" value={flag} onChange={e => setFlag(e.target.value)}
          className="border border-gray-200 rounded-lg px-2 py-1.5 text-sm focus:outline-none focus:border-brand-400">
          {FLAG_OPTIONS.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
        </select>
        <label data-tour="pricing-alignment-only" className="flex items-center gap-1.5 text-sm text-gray-700 cursor-pointer">
          <input type="checkbox" checked={onlyMis} onChange={e => setOnlyMis(e.target.checked)} className="rounded" /> غير المتوافقة فقط
        </label>
        <label className="flex items-center gap-1.5 text-sm text-gray-700 cursor-pointer">
          <input type="checkbox" checked={inclInactive} onChange={e => setIncl(e.target.checked)} className="rounded" /> تضمين الموقوفة
        </label>
        <button data-tour="pricing-alignment-new-tier" onClick={() => setShowCreate(true)}
          className="text-xs px-3 py-1.5 rounded-lg border border-indigo-300 bg-indigo-50 text-indigo-700 font-semibold hover:bg-indigo-100"
          title="إنشاء تصنيف/منشأ جديد فى SOFTECH عند عدم توفّر تصنيف مطابق">
          ➕ تصنيف جديد
        </button>
        <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
        <span className="text-xs text-gray-400 mr-auto">{rows.length} صف معروض</span>
      </div>

      {showCreate && (
        <CreateTierModal
          onClose={() => setShowCreate(false)}
          onCreated={() => { qc.invalidateQueries({ queryKey: ['alignment-tiers'] }); qc.invalidateQueries({ queryKey: ['discount-alignment'] }) }}
        />
      )}

      {/* Table */}
      <div data-tour="pricing-alignment-table" className="bg-white border border-gray-200 rounded-xl overflow-hidden">
        <div className="overflow-x-auto" style={{ maxHeight: 'calc(100vh - 260px)' }}>
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-gray-50 text-gray-500 text-xs font-bold z-10">
              <tr>
                {co.ordered.map(c => (
                  <SortTh key={c.key} {...(c.type ? headerProps(c.key, c.type) : {})} className={c.th}
                          colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>))}
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {isLoading && <tr><td colSpan={co.ordered.length} className="text-center py-12 text-gray-400">جارٍ التحميل...</td></tr>}
              {!isLoading && rows.length === 0 && (
                <tr><td colSpan={co.ordered.length} className="text-center py-12 text-green-600 font-semibold">✓ لا توجد أصناف غير متوافقة</td></tr>
              )}
              {sortedRows.map(r => (
                <tr key={r.item_id} data-tour="pricing-alignment-row" className={`hover:bg-gray-50 ${actedOf(r.item_id) ? 'opacity-50' : ''} ${sel.isSelected(r.item_id) ? 'bg-emerald-50/60' : r.misaligned ? 'bg-red-50/40' : ''}`}>
                  {co.ordered.map(c => <Fragment key={c.key}>{c.cell(r)}</Fragment>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <SelectionBar selection={sel} testId="alignment-bulk-bar">
        <div data-tour="pricing-alignment-bulk" className="flex flex-wrap items-center gap-2">
          {/* Lead action — apply each item's own family-aware suggestion */}
          <button data-tour="pricing-alignment-apply-suggested-softech" onClick={doApplySuggestions} disabled={applyMut.isPending || overCap || selWithSugg.length === 0}
            className="text-xs px-3 py-1.5 rounded-lg bg-emerald-600 text-white font-semibold hover:bg-emerald-700 disabled:opacity-40"
            title="يُعيَّن لكل صنف المنشأ/تصنيف الخصم المطابق لفئته (محلى/مستورد…) ونسبته">
            {applyMut.isPending ? '⏳ جارٍ...' : `✨ تطبيق المقترح لكل صنف (${selWithSugg.length})`}
          </button>
          <span className="text-gray-300">|</span>
          <span className="text-[11px] text-gray-500">أو تعيين مُوحَّد:</span>
          {oneTarget != null
            ? <span className="text-[11px] text-emerald-700">الهدف <b>{oneTarget}%</b></span>
            : targets.length > 1 && <span className="text-[11px] text-amber-700">⚠ خصومات مختلفة ({targets.map(t=>t+'%').join('، ')})</span>}
          <select data-tour="pricing-alignment-uniform" value={newOrigin} onChange={e => setNewOrigin(e.target.value)}
            className="border border-emerald-300 rounded-lg px-2 py-1 text-xs bg-white max-w-[240px]">
            <option value="">المنشأ الجديد (اختياري)…</option>
            {origins.map(o => (
              <option key={o.code} value={o.code}>
                {oneTarget != null && o.pct != null && Number(o.pct) === oneTarget ? '✓ ' : ''}{tierOpt(o)}
              </option>
            ))}
          </select>
          <select value={newStore} onChange={e => setNewStore(e.target.value)}
            className="border border-emerald-300 rounded-lg px-2 py-1 text-xs bg-white max-w-[240px]">
            <option value="">تصنيف الخصم الجديد (اختياري)…</option>
            {stores.map(s => (
              <option key={s.code} value={s.code}>
                {oneTarget != null && s.pct != null && Number(s.pct) === oneTarget ? '✓ ' : ''}{tierOpt(s)}
              </option>
            ))}
          </select>
          <button data-tour="pricing-alignment-apply-softech" onClick={doApply} disabled={applyMut.isPending || overCap}
            className="text-xs px-3 py-1.5 rounded-lg bg-emerald-600 text-white font-semibold hover:bg-emerald-700 disabled:opacity-50">
            {applyMut.isPending ? '⏳ جارٍ الكتابة...' : '✔ تطبيق على SOFTECH'}
          </button>
          {overCap && <span className="text-xs text-amber-700">الحد ١٠٠٠ صنف في المرة</span>}
        </div>
      </SelectionBar>

      <p className="text-[11px] text-gray-400">
        «الهدف» = الخصم الفعلى (خصم أساسى) وهو المرجع. حدِّد الأصناف واختر المنشأ/تصنيف الخصم الذى يطابق الهدف ثم «تطبيق على SOFTECH».
        القادم (المرحلة 3): إنشاء تصنيفات/نسب جديدة داخل جداول SOFTECH عند عدم توفّرها.
      </p>
    </div>
  )
}
