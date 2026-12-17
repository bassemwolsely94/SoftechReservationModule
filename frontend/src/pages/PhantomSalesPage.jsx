/**
 * PhantomSalesPage — مبيعات وهمية (phantom substitution)
 *
 * Contract patients sell prescribed drugs back; the item is bought from internal
 * buy-back accounts + re-sold on the contract channel, never sourced from real
 * distributors. Auto-detected (phantom_ratio = buyback/sold ≥ 50%); this screen
 * lets a human confirm / exclude / reset the flag. The recommended order-% and
 * genuine need drive the demand sheet (engine reduction is separate/gated).
 */
import { Fragment, useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { purchasingApi } from '../api/client'
import useHelpTab from '../help/useHelpTab'
import useSortableRows from '../hooks/useSortableRows'
import SortTh from '../components/SortTh'
import useColumnOrder from '../hooks/useColumnOrder'
import ColumnOrderReset from '../components/ColumnOrderReset'
import MultiSelectFilter from '../components/MultiSelectFilter'
import { askBar, notify } from '../components/ui'

const pct = (x) => `${Math.round((x ?? 0) * 100)}%`
const egp = (n) => (n ?? 0).toLocaleString('en-US', { maximumFractionDigits: 0 })
const invalidate = (qc) => ['phantom-candidates', 'phantom-excluded', 'phantom-summary', 'phantom-monthly']
  .forEach(k => qc.invalidateQueries({ queryKey: [k] }))
const onErr = (e) => notify.error(e?.response?.data?.detail || e?.message || 'تعذّر تنفيذ الإجراء.')

// derived sort values (value = the reduction value); default = biggest reduction first
const phantomVal = (r, k) => (k === 'value' ? r.buyback_qty * r.cost : r[k])
const PHANTOM_DEFAULT = { key: 'value', dir: 'desc', type: 'number' }

function Stat({ label, value, tone = 'text-gray-800' }) {
  return (
    <div className="bg-white rounded-xl border border-gray-200 p-4">
      <p className="text-xs text-gray-500">{label}</p>
      <p className={`text-2xl font-bold tabular-nums ${tone}`}>{value}</p>
    </div>
  )
}

function Toolbar({ med, setMed, q, setQ, medTypes }) {
  return (
    <div className="flex flex-wrap items-center gap-2 mb-3" data-tour="shortage-phantom-toolbar">
      <MultiSelectFilter className="w-[190px]" showCode={false} allLabel="كل التصنيفات" menuClassName="min-w-[240px]"
        options={medTypes.map(([code, name]) => ({ code, name }))} selected={med} onChange={setMed} />
      <input value={q} onChange={e => setQ(e.target.value)} placeholder="بحث بالكود/الاسم…"
        className="border rounded-lg px-3 py-2 text-sm flex-1 min-w-[200px]" />
    </div>
  )
}

function Table({ rows, tab, qc }) {
  const confirm = useMutation({ mutationFn: (id) => purchasingApi.phantomConfirm({ item_id: id }), onSuccess: () => invalidate(qc), onError: onErr })
  const exclude = useMutation({
    mutationFn: ({ id, note }) => purchasingApi.phantomExclude({ item_id: id, note }),
    onSuccess: () => invalidate(qc), onError: onErr,
  })
  const reset = useMutation({ mutationFn: (id) => purchasingApi.phantomReset(id), onSuccess: () => invalidate(qc), onError: onErr })
  const { sorted, headerProps: hp } = useSortableRows(rows, { defaultSort: PHANTOM_DEFAULT, getValue: phantomVal })
  const modeOf = r => (tab === 'monthly' ? (r.override === 'excluded' ? 'excluded' : 'flagged') : tab)
  const TH = 'px-3 py-2 font-semibold whitespace-nowrap'
  // movable columns (grid wave 2): code, then the item name; «إجراء» stays last
  const columns = [
    { key: 'code', label: 'الكود', type: 'text', th: TH, cell: r => <td className="px-3 py-2 font-mono text-xs text-gray-500">{r.code}</td> },
    { key: 'name', label: 'الصنف', type: 'text', th: TH, cell: r => (
      <td className="px-3 py-2">
        {r.tier === 'watch'
          ? <span className="ml-1 text-xs px-2 py-0.5 rounded-full bg-amber-100 text-amber-700 whitespace-nowrap">مراقبة</span>
          : <span className="ml-1 text-xs px-2 py-0.5 rounded-full bg-violet-100 text-violet-700 whitespace-nowrap">شديد</span>}
        {r.name}
        {r.in_shortage && <span className="mr-1 text-xs px-2 py-0.5 rounded-full bg-red-100 text-red-700 whitespace-nowrap">📉 نقص سوق</span>}</td>) },
    { key: 'phantom_ratio', label: 'نسبة الوهمية', type: 'number', th: TH, cell: r => <td className="px-3 py-2 tabular-nums font-semibold text-violet-700">{pct(r.phantom_ratio)}</td> },
    { key: 'order_pct', label: 'النسبة الموصى بطلبها', type: 'number', th: TH, cell: r => <td className="px-3 py-2 tabular-nums font-semibold text-emerald-700">{pct(r.order_pct)}</td> },
    { key: 'sold_qty', label: 'المبيعات', type: 'number', th: TH, cell: r => <td className="px-3 py-2 tabular-nums">{egp(r.sold_qty)}</td> },
    { key: 'buyback_qty', label: 'إعادة الشراء', type: 'number', th: TH, cell: r => <td className="px-3 py-2 tabular-nums">{egp(r.buyback_qty)}</td> },
    { key: 'genuine_need', label: 'الطلب الحقيقي', type: 'number', th: TH, cell: r => <td className="px-3 py-2 tabular-nums">{egp(r.genuine_need)}</td> },
    { key: 'value', label: 'قيمة التخفيض', type: 'number', th: TH, cell: r => <td className="px-3 py-2 tabular-nums text-gray-500">{egp(r.buyback_qty * r.cost)}</td> },
    { key: 'status', label: 'الحالة', sortable: false, th: 'px-3 py-2 font-semibold', cell: r => (
      <td className="px-3 py-2 whitespace-nowrap">
        {r.override === 'confirmed' && <span className="text-xs px-2 py-0.5 rounded-full bg-violet-100 text-violet-700">مؤكَّد</span>}
        {r.override === 'excluded' && <span className="text-xs px-2 py-0.5 rounded-full bg-gray-100 text-gray-600">مستبعد</span>}
        {!r.override && <span className="text-xs px-2 py-0.5 rounded-full bg-amber-100 text-amber-700">تلقائي</span>}
      </td>) },
    { key: 'action', label: 'إجراء', sortable: false, pinned: true, th: 'px-3 py-2 font-semibold', cell: r => (
      <td className="px-3 py-2 whitespace-nowrap">
        {modeOf(r) === 'flagged' ? (
          <div data-tour="shortage-phantom-row-actions" className="flex gap-1">
            {r.override !== 'confirmed' &&
              <button data-tour="shortage-phantom-confirm" onClick={() => confirm.mutate(r.item_id)} className="px-2 py-1 text-xs text-violet-700 border border-violet-200 rounded hover:bg-violet-50">تأكيد</button>}
            <button data-tour="shortage-phantom-exclude" onClick={async () => {   // the reason is asked in the bottom bar; «إلغاء» stops the exclusion
              const note = await askBar('سبب الاستبعاد (اختياري):', { confirmLabel: 'استبعاد' })
              if (note !== null) exclude.mutate({ id: r.item_id, note: note || '' })
            }} className="px-2 py-1 text-xs text-gray-600 border border-gray-300 rounded hover:bg-gray-100">ليست وهمية</button>
          </div>
        ) : (
          <button data-tour="shortage-phantom-reset" onClick={() => reset.mutate(r.item_id)} className="px-2 py-1 text-xs text-brand-600 border border-brand-200 rounded hover:bg-brand-50">إرجاع للتلقائي</button>
        )}
      </td>) },
  ]
  const co = useColumnOrder('sales.phantom', columns)
  if (!rows.length) return <p className="text-gray-400 py-10 text-center">لا توجد أصناف</p>
  return (
    <>
    <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} className="mb-2" />
    <div className="overflow-x-auto bg-white rounded-xl border border-gray-200" data-tour="shortage-phantom-table">
      <table className="w-full text-sm text-right">
        <thead className="bg-gray-50 text-gray-600 border-b">
          <tr>
            {co.ordered.map(c => (
              <SortTh key={c.key} {...(c.sortable === false ? {} : hp(c.key, c.type))} className={c.th}
                      colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>))}
          </tr>
        </thead>
        <tbody className="divide-y">
          {sorted.map(r => (
            <tr key={r.item_id} className="hover:bg-gray-50">
              {co.ordered.map(c => <Fragment key={c.key}>{c.cell(r)}</Fragment>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
    </>
  )
}

export default function PhantomSalesPage() {
  const qc = useQueryClient()
  const [tab, setTab] = useState('flagged')
  useHelpTab(tab)
  const [med, setMed] = useState([]); const [q, setQ] = useState('')   // med: multi-select codes (none = all)
  const [month, setMonth] = useState(() => new Date().toISOString().slice(0, 7))   // C30 «جديد الشهر»: YYYY-MM
  const params = { ...(med.length ? { med: med.join(',') } : {}), ...(q.trim() ? { q: q.trim() } : {}) }
  const fetchers = {
    flagged: ['phantom-candidates', () => purchasingApi.phantomCandidates(params)],
    excluded: ['phantom-excluded', () => purchasingApi.phantomExcluded(params)],
    monthly: ['phantom-monthly', () => purchasingApi.phantomMonthly({ ...params, month })],
  }
  const { data: summary } = useQuery({ queryKey: ['phantom-summary'], queryFn: () => purchasingApi.phantomSummary().then(r => r.data) })
  const { data: medTypes } = useQuery({ queryKey: ['phantom-medtypes'], queryFn: () => purchasingApi.phantomMedTypes().then(r => r.data.med_types) })
  const { data, isLoading } = useQuery({
    queryKey: [fetchers[tab][0], params, tab === 'monthly' ? month : null],
    queryFn: () => fetchers[tab][1]().then(r => r.data),
  })
  return (
    <div dir="rtl" className="p-4 max-w-[1400px] mx-auto">
      <div data-tour="shortage-phantom-header" className="mb-4">
        <h1 className="text-xl font-bold text-gray-800">🩹 مبيعات وهمية</h1>
        <p className="text-sm text-gray-500">أصناف يُعاد شراء معظم مبيعاتها من العميل/المريض (تعاقد) لا من الموردين — تُقلَّل كميتها في شيت النواقص.
          الحد: ≥ {pct(summary?.threshold)} من المبيعات خلال {summary?.window_months} شهر.</p>
      </div>
      <div className="grid grid-cols-2 md:grid-cols-5 gap-3 mb-4" data-tour="shortage-phantom-stats">
        <Stat label="🩹 مُكتشفة" value={summary?.flagged ?? '—'} tone="text-violet-700" />
        <Stat label="⏳ بانتظار المراجعة" value={summary?.pending_review ?? '—'} tone="text-amber-600" />
        <Stat label="✓ مؤكَّدة" value={summary?.confirmed ?? '—'} tone="text-violet-700" />
        <Stat label="مستبعدة (ليست وهمية)" value={summary?.excluded ?? '—'} tone="text-gray-600" />
        <Stat label="تخفيض الطلب (تقديري)" value={`${egp(data?.total_order_reduction_value)} ج`} tone="text-emerald-700" />
      </div>
      <div className="flex gap-4 border-b mb-4" data-tour="shortage-phantom-tabs">
        {[['flagged', `المُكتشفة (${summary?.flagged ?? 0})`], ['excluded', `المستبعدة (${summary?.excluded ?? 0})`], ['monthly', '🗓 جديد الشهر']].map(([k, l]) => (
          <button key={k} onClick={() => setTab(k)} className={`px-4 py-2 text-sm font-medium -mb-px border-b-2 ${tab === k ? 'border-brand-600 text-brand-600' : 'border-transparent text-gray-500 hover:text-gray-700'}`}>{l}</button>
        ))}
      </div>
      {tab === 'monthly' && (
        <div className="flex flex-wrap items-center gap-3 mb-3 text-sm" data-tour="shortage-phantom-monthly">
          <input type="month" value={month} onChange={e => e.target.value && setMonth(e.target.value)}
            className="border rounded-lg px-3 py-2 text-sm" aria-label="الشهر" />
          <span className="text-gray-600">أصناف اتعلّمت «وهمية» لأول مرة في الشهر ده: <b className="tabular-nums">{data?.count ?? 0}</b></span>
          <span className="text-amber-700">⏳ بانتظار القرار: <b className="tabular-nums">{data?.pending ?? 0}</b> — {egp(data?.egp_pending)} ج</span>
          <span className="text-gray-500">✓ اتراجعت: <b className="tabular-nums">{data?.reviewed ?? 0}</b></span>
        </div>
      )}
      <Toolbar med={med} setMed={setMed} q={q} setQ={setQ} medTypes={medTypes || []} />
      {isLoading ? <p className="text-gray-400 py-10 text-center">جارٍ التحميل…</p>
        : <Table rows={data?.items || []} tab={tab} qc={qc} />}
    </div>
  )
}
