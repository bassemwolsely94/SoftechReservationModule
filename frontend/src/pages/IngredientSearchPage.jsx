/**
 * IngredientSearchPage.jsx — Structured Active-Ingredient Search (/ingredient-search)
 *
 * The Track-A payoff: find every medicine containing a molecule, at a specific
 * concentration, in a dosage form, or in a pharmacological class — over the
 * materialized item↔molecule index. Read-only; never touches SOFTECH.
 */
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery, keepPreviousData } from '@tanstack/react-query'
import { compositionApi } from '../api/client'
import useServerSort from '../hooks/useServerSort'
import SortTh from '../components/SortTh'
import MultiSelectFilter from '../components/MultiSelectFilter'
import ColumnOrderReset from '../components/ColumnOrderReset'
import useColumnOrder from '../hooks/useColumnOrder'

// results grid — `sort` = [ordering field, type]; each user may drag their own order
const COLUMNS = [
  { key: 'item', label: 'الصنف', sort: ['item_name', 'text'], cell: r => (
    <td key="item" className="px-3 py-2">
      {r.item
        ? <Link data-tour="chronic-ingredient-search-item" to={`/products/${r.item}`} className="text-primary hover:underline">{r.item_name}</Link>
        : <span className="text-content">{r.item_name || '—'}</span>}
      <span className="block text-[11px] text-muted">#{r.item_softech_id}</span>
    </td>) },
  { key: 'molecule', label: 'المادة الفعّالة', sort: ['molecule', 'text'], cell: r => <td key="molecule" className="px-3 py-2 font-medium text-content">{r.molecule}</td> },
  { key: 'strength', label: 'التركيز', sort: ['strength_value', 'number'], cell: r => (
    <td key="strength" className="px-3 py-2 text-primary">{r.strength_value != null ? `${Number(r.strength_value)}${r.strength_unit}` : '—'}</td>) },
  { key: 'form', label: 'الشكل', sort: ['dosage_form', 'text'], cell: r => <td key="form" className="px-3 py-2 text-content">{r.dosage_form || '—'}</td> },
  { key: 'class', label: 'التصنيف', sort: ['ingredient_class__name', 'text'], cell: r => (
    <td key="class" className="px-3 py-2 text-content">{r.class_name || r.class_name_ar || '—'}</td>) },
  { key: 'source', label: 'المصدر', sort: ['source', 'text'], cell: r => (
    <td key="source" className="px-3 py-2">
      <span data-tour="chronic-ingredient-search-badge" className={`rounded px-1.5 text-[11px] ${r.source === 'approved' ? 'bg-green-100 text-green-700' : 'bg-amber-100 text-amber-700'}`}>
        {r.source === 'approved' ? 'معتمد' : 'مقترح'}
      </span>
    </td>) },
]

export default function IngredientSearchPage() {
  const [molecule, setMolecule] = useState('')
  const [strengthValue, setStrengthValue] = useState('')
  // unit / dosage form / class are multi-select (none ticked = all); sent as ?k=a,b
  const [strengthUnit, setStrengthUnit] = useState([])
  const [dosageForm, setDosageForm] = useState([])
  const [classKey, setClassKey] = useState([])
  const [source, setSource] = useState('')
  const [page, setPage] = useState(1)
  const [ordering, setOrdering] = useState('')
  const { headerProps } = useServerSort(ordering, o => { setOrdering(o); setPage(1) },
    { allowed: ['item_name', 'molecule', 'strength_value', 'dosage_form', 'ingredient_class__name', 'source'] })

  const co = useColumnOrder('chronic.ingredient-search', COLUMNS)

  const { data: facets } = useQuery({
    queryKey: ['ai-facets'],
    queryFn: () => compositionApi.searchFacets().then(r => r.data),
  })
  const { data: suggestions = [] } = useQuery({
    queryKey: ['ai-molecules', molecule],
    queryFn: () => compositionApi.searchMolecules(molecule).then(r => r.data),
    enabled: molecule.length >= 2,
  })

  const params = { page }
  if (molecule) params.molecule = molecule
  if (strengthValue) params.strength_value = strengthValue
  if (strengthUnit.length) params.strength_unit = strengthUnit.join(',')
  if (dosageForm.length) params.dosage_form = dosageForm.join(',')
  if (classKey.length) params.class_key = classKey.join(',')
  if (source) params.source = source
  if (ordering) params.ordering = ordering
  const hasQuery = molecule || dosageForm.length > 0 || classKey.length > 0

  const { data: results, isFetching } = useQuery({
    queryKey: ['ai-search', params],
    queryFn: () => compositionApi.search(params).then(r => r.data),
    enabled: !!hasQuery,
    placeholderData: keepPreviousData,
  })

  const rows = results?.results || []
  const reset = () => { setStrengthValue(''); setStrengthUnit([]); setDosageForm([]); setClassKey([]); setSource(''); setPage(1) }
  const unitOptions = (facets?.units || []).map(u => ({ code: u, name: u }))
  const formOptions = (facets?.dosage_forms || []).map(f => ({ code: f, name: f }))
  const classOptions = (facets?.classes || []).map(c => ({ code: c.key, name: c.name_ar ? `${c.name} — ${c.name_ar}` : c.name }))

  return (
    <div className="p-4 space-y-4" dir="rtl">
      <div data-tour="chronic-ingredient-search-header">
        <h1 className="text-xl font-bold text-content">بحث المواد الفعّالة</h1>
        <p className="text-sm text-muted">ابحث عن كل الأدوية التي تحتوي على مادة فعّالة أو تركيز أو شكل صيدلي أو تصنيف معيّن.</p>
      </div>

      {/* Search + filters */}
      <div className="rounded-lg border border-line bg-surface p-3 space-y-2">
        <div data-tour="chronic-ingredient-search-molecule" className="relative">
          <input
            value={molecule}
            onChange={e => { setPage(1); setMolecule(e.target.value.toUpperCase()) }}
            placeholder="المادة الفعّالة (مثال: AMLODIPINE)"
            className="w-full rounded border border-line bg-surface px-3 py-2 text-sm text-content"
            list="molecule-suggestions"
          />
          <datalist id="molecule-suggestions">
            {suggestions.map(s => <option key={s.molecule} value={s.molecule}>{`${s.molecule} — ${s.items} صنف`}</option>)}
          </datalist>
        </div>
        <div data-tour="chronic-ingredient-search-filters" className="flex flex-wrap items-center gap-2">
          <input
            value={strengthValue} onChange={e => { setPage(1); setStrengthValue(e.target.value) }}
            placeholder="التركيز" type="number" step="any"
            className="w-24 rounded border border-line bg-surface px-2 py-1.5 text-sm text-content"
          />
          <MultiSelectFilter className="w-[130px]" showCode={false} allLabel="كل الوحدات"
            options={unitOptions} selected={strengthUnit} onChange={v => { setPage(1); setStrengthUnit(v) }} />
          <MultiSelectFilter className="w-[180px]" showCode={false} allLabel="كل الأشكال الصيدلية" menuClassName="min-w-[280px]"
            options={formOptions} selected={dosageForm} onChange={v => { setPage(1); setDosageForm(v) }} />
          <MultiSelectFilter className="w-[220px]" showCode={false} allLabel="كل التصنيفات" menuClassName="min-w-[280px]"
            options={classOptions} selected={classKey} onChange={v => { setPage(1); setClassKey(v) }} />
          <select data-tour="chronic-ingredient-search-source" value={source} onChange={e => { setPage(1); setSource(e.target.value) }}
            className="rounded border border-line bg-surface px-2 py-1.5 text-sm text-content">
            <option value="">معتمد + مقترح</option>
            <option value="approved">معتمد فقط</option>
            <option value="parsed">مقترح فقط</option>
          </select>
          <button data-tour="chronic-ingredient-search-clear" onClick={reset} className="rounded border border-line px-3 py-1.5 text-sm text-muted hover:bg-bg">مسح</button>
        </div>
      </div>

      {/* Results */}
      {!hasQuery && <div className="text-center text-muted py-10">ابدأ بكتابة مادة فعّالة أو اختر شكلاً/تصنيفاً.</div>}
      {hasQuery && (
        <div data-tour="chronic-ingredient-search-results" className="rounded-lg border border-line bg-surface overflow-hidden">
          <div className="flex items-center justify-between border-b border-line px-3 py-2 text-sm">
            <span className="text-content font-medium">{results ? `${results.count} نتيجة` : '…'}</span>
            <span className="flex items-center gap-3">
              <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
              {isFetching && <span className="text-muted text-xs">جارٍ البحث…</span>}
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-bg text-muted text-xs">
                <tr>
                  {co.ordered.map(c => (
                    <SortTh key={c.key} {...headerProps(...c.sort)} className="px-3 py-2 text-right"
                      colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map(r => (
                  <tr key={r.id} className="border-t border-line hover:bg-bg">
                    {co.ordered.map(c => c.cell(r))}
                  </tr>
                ))}
                {rows.length === 0 && !isFetching && (
                  <tr><td colSpan={co.ordered.length} className="px-3 py-8 text-center text-muted">لا توجد نتائج</td></tr>
                )}
              </tbody>
            </table>
          </div>
          {results && (results.next || results.previous) && (
            <div className="flex items-center justify-center gap-3 border-t border-line py-2">
              <button disabled={!results.previous} onClick={() => setPage(p => Math.max(1, p - 1))}
                className="rounded border border-line px-3 py-1 text-sm disabled:opacity-40">السابق</button>
              <span className="text-sm text-muted">صفحة {page}</span>
              <button disabled={!results.next} onClick={() => setPage(p => p + 1)}
                className="rounded border border-line px-3 py-1 text-sm disabled:opacity-40">التالي</button>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
