/** «الخطط» — the list of plans and, below it, the selected plan (?tab=plans&plan=<id>). Labels, kinds, statuses and
 *  the horizon limit come from /api/bi/plan-meta/; the server validates and owns every rule. No modals: the new-plan
 *  form is an inline row and the plan opens in the page. */
import { Fragment, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { biApi } from '../../api/client'
import SortTh from '../SortTh'
import ColumnOrderReset from '../ColumnOrderReset'
import useColumnOrder from '../../hooks/useColumnOrder'
import useSortableRows from '../../hooks/useSortableRows'
import { MONTHS_AR, Badge, ErrorLine, asRows, errText } from './shared'
import PlanEditor from './PlanEditor'

const STATUS_TONE = { draft: 'amber', approved: 'green', locked: 'gray' }
const inputCls = 'block border border-gray-300 rounded px-2 py-1.5 text-sm w-full bg-white'
const BLANK = { name: '', kind: 'budget', base_year: String(new Date().getFullYear()), base_month: '12', horizon_months: '12', note: '' }

// the plan list (grid bi.plans): each user may drag their own column order
const COLUMNS = [
  { key: 'name', label: 'الاسم', th: 'text-start', sort: 'text', cell: p => <td className="px-3 py-1.5 font-medium">{p.name}</td> },
  { key: 'kind', label: 'النوع', th: 'text-start', sort: 'text', cell: p => <td className="px-3 py-1.5">{p.kind_label}</td> },
  { key: 'base', label: 'شهر الأساس', th: 'text-start', sort: 'number', cell: p => <td className="px-3 py-1.5 tabular-nums">{p.base_year} / {p.base_month}</td> },
  { key: 'horizon_months', label: 'المدة (شهر)', th: 'text-end', sort: 'number', cell: p => <td className="px-3 py-1.5 text-end tabular-nums">{p.horizon_months}</td> },
  { key: 'status', label: 'الحالة', th: 'text-start', sort: 'text', cell: p => <td className="px-3 py-1.5"><Badge tone={STATUS_TONE[p.status]}>{p.status_label || p.status}</Badge></td> },
  { key: 'version', label: 'النسخة', th: 'text-end', sort: 'number', cell: p => <td className="px-3 py-1.5 text-end tabular-nums">{p.version}</td> },
]
const sortValue = (p, k) => (k === 'base' ? Number(p.base_year) * 100 + Number(p.base_month)
  : k === 'kind' ? p.kind_label : k === 'status' ? p.status_label || p.status : p[k])

function NewPlanRow({ meta, onCreated, onCancel }) {
  const [form, setForm] = useState(BLANK)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (k, v) => setForm(f => ({ ...f, [k]: v }))
  const save = async () => {
    setErr(''); setBusy(true)
    try { const res = await biApi.createPlan(form); onCreated(res.data) }
    catch (e) { setErr(errText(e)); setBusy(false) }
  }
  return (
    <div className="bg-white rounded-xl border border-brand-200 p-3 space-y-2" data-tour="bi-plans-new">
      <div className="grid grid-cols-2 md:grid-cols-6 gap-2">
        <label className="text-xs text-gray-500 md:col-span-2">اسم الخطة
          <input value={form.name} onChange={e => set('name', e.target.value)} className={inputCls} /></label>
        <label className="text-xs text-gray-500">النوع
          <select value={form.kind} onChange={e => set('kind', e.target.value)} className={inputCls}>
            {(meta?.plan_kinds || []).map(k => <option key={k.value} value={k.value}>{k.label}</option>)}
          </select></label>
        <label className="text-xs text-gray-500">شهر الأساس
          <div className="flex gap-1">
            <input type="number" value={form.base_year} onChange={e => set('base_year', e.target.value)} className={`${inputCls} text-end`} />
            <select value={form.base_month} onChange={e => set('base_month', e.target.value)} className={inputCls}>
              {MONTHS_AR.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}
            </select>
          </div></label>
        <label className="text-xs text-gray-500">المدة (شهر){meta?.max_horizon ? ` — حتى ${meta.max_horizon}` : ''}
          <input type="number" min="1" value={form.horizon_months} onChange={e => set('horizon_months', e.target.value)} className={`${inputCls} text-end`} /></label>
        <label className="text-xs text-gray-500">ملاحظة
          <input value={form.note} onChange={e => set('note', e.target.value)} className={inputCls} /></label>
      </div>
      <div className="flex items-center gap-2">
        <button onClick={save} disabled={busy} className="px-4 py-1.5 text-sm rounded-lg bg-brand-600 text-white disabled:opacity-40">إنشاء الخطة</button>
        <button onClick={onCancel} className="px-3 py-1.5 text-sm rounded-lg text-gray-500 hover:bg-gray-100">إلغاء</button>
      </div>
      <ErrorLine>{err}</ErrorLine>
    </div>
  )
}

export default function PlansTab() {
  const qc = useQueryClient()
  const [params, setParams] = useSearchParams()
  const [adding, setAdding] = useState(false)
  const selected = params.get('plan')

  const meta = useQuery({ queryKey: ['bi', 'plan-meta'], staleTime: 300000, queryFn: () => biApi.planMeta().then(r => r.data) })
  const plans = useQuery({ queryKey: ['bi', 'plans'], queryFn: () => biApi.plans().then(r => asRows(r.data)) })

  const open = (id) => setParams(id ? { tab: 'plans', plan: String(id) } : { tab: 'plans' })
  const co = useColumnOrder('bi.plans', COLUMNS)
  const grid = useSortableRows(plans.data || [], { getValue: sortValue })

  return (
    <div className="space-y-5" dir="rtl">
      <section className="space-y-2">
        <div className="flex items-center gap-3">
          <h2 className="text-base font-semibold text-gray-800">الخطط والموازنات</h2>
          {!adding && (
            <button onClick={() => setAdding(true)} className="px-3 py-1 text-sm rounded-lg bg-brand-600 text-white">+ خطة جديدة</button>
          )}
          <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} className="ms-auto" />
        </div>
        {adding && <NewPlanRow meta={meta.data} onCancel={() => setAdding(false)}
          onCreated={(p) => { setAdding(false); qc.invalidateQueries({ queryKey: ['bi', 'plans'] }); open(p.id) }} />}
        {plans.isLoading && <div className="text-sm text-gray-500">جارٍ التحميل…</div>}
        {plans.isError && <ErrorLine>{errText(plans.error, 'تعذّر تحميل الخطط')}</ErrorLine>}
        {plans.data && plans.data.length === 0 && <div className="text-sm text-gray-500">لا توجد خطط بعد — أنشئ أول خطة من «+ خطة جديدة».</div>}
        {plans.data && plans.data.length > 0 && (
          <div className="overflow-x-auto bg-white rounded-xl border border-gray-200">
            <table className="min-w-full text-sm">
              <thead className="bg-gray-50 text-gray-600">
                <tr>
                  {co.ordered.map(c => (
                    <SortTh key={c.key} {...grid.headerProps(c.key, c.sort)} className={`${c.th} px-3 py-2`}
                      colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
                  ))}
                </tr>
              </thead>
              <tbody>
                {grid.sorted.map(p => (
                  <tr key={p.id} onClick={() => open(p.id)}
                    className={`border-t border-gray-100 cursor-pointer hover:bg-gray-50 ${String(p.id) === selected ? 'bg-brand-50' : ''}`}>
                    {co.ordered.map(c => <Fragment key={c.key}>{c.cell(p)}</Fragment>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      {selected && meta.data && <PlanEditor key={selected} id={selected} meta={meta.data} onOpenPlan={open} />}
    </div>
  )
}
