/** «الأحداث» — dated events of a plan (open / close a branch, capex, facility draw). One inline add form per kind showing
 *  only that kind's fields; which fields are required comes from /api/bi/plan-meta/ (event_required). The server validates. */
import { useState } from 'react'
import { MONTHS_AR, ErrorLine, errText, money } from './shared'

// Display labels only: which fields exist, which are required and the allowed values come from plan-meta.
// [label, type] for every field an event can carry; `tenor_months (term_loan only)` in the meta shows for a term loan only
const FIELD = {
  amount: ['المبلغ', 'number'], life_months: ['العمر الإنتاجي (شهر)', 'number'], mature_sales: ['المبيعات الشهرية عند النضج', 'number'],
  monthly_cost: ['التكلفة الشهرية', 'number'], ramp_months: ['مدة النمو حتى النضج (شهر)', 'number'], margin_pct: ['هامش الربح %', 'number'],
  fac_kind: ['نوع التسهيل', 'fac_kind'], rate_pct: ['سعر الفائدة %', 'number'], repayment: ['السداد', 'repayment'],
  tenor_months: ['المدة (شهر)', 'number'], grace_months: ['السماح (شهر)', 'number'], upfront_fee: ['رسوم مقدّمة', 'number'],
  branch: ['الفرع', 'branch'],
}
const EXTRA = {   // optional fields offered next to the required ones, per kind
  branch_open: ['amount', 'life_months', 'ramp_months', 'margin_pct'],
  branch_close: [], capex: ['amount', 'branch'],
  facility_draw: ['amount', 'grace_months', 'upfront_fee'],
}
const inputCls = 'block border border-gray-300 rounded px-2 py-1.5 text-sm w-full bg-white'
const fieldsFor = (meta, kind) => {
  const req = (meta.event_required[kind] || []).map(f => f.split(' ')[0])
  const first = kind === 'capex' || kind === 'facility_draw' ? ['amount'] : []
  return [...new Set([...first, ...req, ...EXTRA[kind]])]
}

/** The Arabic label of a stored facility kind / repayment (the option lists come from plan-meta). */
const optionLabel = (meta, type, v) => (type === 'fac_kind' ? meta.facility_kinds : type === 'repayment' ? meta.repayments : [])
  .find(o => o.value === v)?.label || v

function EventForm({ kind, meta, years, onSave, onClose }) {
  const [f, setF] = useState({ year: String(years[0]), month: '1', label: '', note: '', fac_kind: 'term_loan', repayment: 'equal_principal' })
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (k, v) => setF(x => ({ ...x, [k]: v }))
  const required = new Set((meta.event_required[kind] || []).map(x => x.split(' ')[0]))
  const save = async () => {
    setErr(''); setBusy(true)
    const body = { kind, year: Number(f.year), month: Number(f.month), label: f.label, note: f.note }
    fieldsFor(meta, kind).forEach(k => {
      if (k === 'tenor_months' && f.fac_kind !== 'term_loan') return
      if (f[k] !== undefined && f[k] !== '') body[k] = f[k]
    })
    try { await onSave(body); onClose() } catch (e) { setErr(errText(e)); setBusy(false) }
  }
  const control = (k) => {
    const type = FIELD[k][1]
    const opts = type === 'fac_kind' ? meta.facility_kinds : type === 'repayment' ? meta.repayments
      : type === 'branch' ? meta.branches.map(b => ({ value: b.id, label: b.name })) : null
    return opts ? (
      <select value={f[k] ?? ''} onChange={e => set(k, e.target.value)} className={inputCls}>
        {type === 'branch' && <option value="">—</option>}
        {opts.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}</select>
    ) : <input type="number" step="any" value={f[k] ?? ''} onChange={e => set(k, e.target.value)} className={`${inputCls} text-end`} />
  }
  return (
    <div className="bg-brand-50 border border-brand-200 rounded-lg p-3 space-y-2">
      <div className="text-sm font-medium text-gray-700">{meta.event_kinds.find(k => k.value === kind)?.label}</div>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
        <label className="text-xs text-gray-500">السنة
          <select value={f.year} onChange={e => set('year', e.target.value)} className={inputCls}>
            {years.map(y => <option key={y} value={y}>{y}</option>)}</select></label>
        <label className="text-xs text-gray-500">الشهر
          <select value={f.month} onChange={e => set('month', e.target.value)} className={inputCls}>
            {MONTHS_AR.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}</select></label>
        <label className="text-xs text-gray-500 col-span-2">الوصف
          <input value={f.label} onChange={e => set('label', e.target.value)} className={inputCls} /></label>
        {fieldsFor(meta, kind).filter(k => k !== 'tenor_months' || f.fac_kind === 'term_loan').map(k => (
          <label key={k} className="text-xs text-gray-500">{FIELD[k][0]}{required.has(k) ? ' *' : ''}{control(k)}</label>
        ))}
        <label className="text-xs text-gray-500 col-span-2">لماذا؟ (مطلوب)
          <input value={f.note} onChange={e => set('note', e.target.value)} className={inputCls} /></label>
      </div>
      <div className="flex items-center gap-2">
        <button disabled={busy} onClick={save} className="px-4 py-1.5 text-sm rounded-lg bg-brand-600 text-white disabled:opacity-40">حفظ</button>
        <button onClick={onClose} className="px-3 py-1.5 text-sm rounded-lg text-gray-500 hover:bg-gray-100">إلغاء</button>
      </div>
      <ErrorLine>{err}</ErrorLine>
    </div>
  )
}

export default function PlanEvents({ plan, meta, years, editable, onSave, onDelete }) {
  const [adding, setAdding] = useState(null)
  const [err, setErr] = useState('')
  const kindLabel = (k) => meta.event_kinds.find(x => x.value === k)?.label || k
  const del = async (e) => { setErr(''); try { await onDelete(e.id) } catch (x) { setErr(errText(x)) } }
  return (
    <section className="space-y-2" data-tour="bi-plan-events">
      <h3 className="text-base font-semibold text-gray-800">الأحداث</h3>
      {plan.events.length === 0 && <div className="text-sm text-gray-500">لا توجد أحداث في هذه الخطة.</div>}
      {plan.events.length > 0 && (
        <div className="bg-white rounded-xl border border-gray-200 divide-y divide-gray-100">
          {plan.events.map(e => (
            <div key={e.id} className="px-3 py-2 text-sm flex flex-wrap items-center gap-x-4 gap-y-1">
              <b>{kindLabel(e.kind)}</b>
              <span className="tabular-nums">{e.year} / {MONTHS_AR[e.month - 1]}</span>
              <span>{e.label}</span>
              {e.branch && <span>{meta.branches.find(b => b.id === e.branch)?.name || `#${e.branch}`}</span>}
              {fieldsFor(meta, e.kind).filter(k => k !== 'branch' && e[k] !== null && e[k] !== undefined && e[k] !== '').map(k => (
                <span key={k} className="text-gray-600">{FIELD[k][0]}: <span className="tabular-nums">{
                  FIELD[k][1] === 'number' ? money(e[k]) : optionLabel(meta, FIELD[k][1], e[k])}</span></span>
              ))}
              <span className="text-gray-500">— {e.note}</span>
              {editable && <button onClick={() => del(e)} className="ms-auto text-xs text-red-600 hover:underline">حذف</button>}
            </div>
          ))}
        </div>
      )}
      <ErrorLine>{err}</ErrorLine>
      {editable && !adding && (
        <div className="flex flex-wrap gap-2">
          {meta.event_kinds.map(k => (
            <button key={k.value} onClick={() => setAdding(k.value)} className="px-3 py-1 text-sm rounded-lg border border-gray-300 hover:bg-gray-50">+ {k.label}</button>
          ))}
        </div>
      )}
      {editable && adding && <EventForm key={adding} kind={adding} meta={meta} years={years} onSave={onSave} onClose={() => setAdding(null)} />}
    </section>
  )
}
