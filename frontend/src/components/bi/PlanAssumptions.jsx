/** «الافتراضات» — one table per key group, one column per plan year. A cell shows the assumption (or the default in
 *  grey); picking it opens ONE inline form under the table asking for the value and the required «لماذا؟» note
 *  together. «+ تخصيص» adds a month or branch override. Values and rules come from /api/bi/plan-meta/ and the server. */
import { useState } from 'react'
import { MONTHS_AR, ErrorLine, errText, money } from './shared'

// Display grouping only: keys, modes and required fields come from plan-meta, never from this table.
const GROUPS = [
  ['sales', 'المبيعات والهامش', ['sales_growth_pct', 'gross_margin_pct']],
  ['lines', 'المصروفات والإيرادات (بند بند)', ['line']],
  ['days', 'الأيام (مخزون · تحصيل · سداد)', ['stock_days', 'receivable_days', 'supplier_days']],
  ['tax', 'الضريبة والتضخم', ['tax_rate_pct', 'inflation_pct']],
  ['drawings', 'مسحوبات الملاك', ['owner_drawings']],
]
const inputCls = 'block border border-gray-300 rounded px-2 py-1.5 text-sm w-full bg-white'

function suffix(meta, a) {
  const k = meta.keys.find(x => x.key === a.key)
  if (a.key === 'line') return a.mode === 'fixed_branch' ? '' : '%'
  return k?.unit === 'pct' ? '%' : ''
}

function AssumptionForm({ init, meta, years, branches, onSave, onDelete, onClose }) {
  const [f, setF] = useState(init)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (k, v) => setF(x => ({ ...x, [k]: v }))
  const keyMeta = meta.keys.find(k => k.key === f.key)
  const go = async (fn) => {
    setErr(''); setBusy(true)
    try { await fn(); onClose() } catch (e) { setErr(errText(e)); setBusy(false) }
  }
  const body = () => ({ key: f.key, line: f.line, mode: f.key === 'line' ? f.mode : '', year: Number(f.year), month: Number(f.month),
    branch: f.branch === '' ? null : Number(f.branch), value: f.value, note: f.note })
  return (
    <div className="bg-brand-50 border border-brand-200 rounded-lg p-3 space-y-2">
      <div className="text-sm font-medium text-gray-700">{init.title}</div>
      <div className="grid grid-cols-2 md:grid-cols-6 gap-2">
        {init.override && (
          <>
            <label className="text-xs text-gray-500">السنة
              <select value={f.year} onChange={e => set('year', e.target.value)} className={inputCls}>
                {years.map(y => <option key={y} value={y}>{y}</option>)}</select></label>
            <label className="text-xs text-gray-500">الشهر
              <select value={f.month} onChange={e => set('month', e.target.value)} className={inputCls}>
                <option value="0">السنة كلها</option>
                {MONTHS_AR.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}</select></label>
            {keyMeta?.branch && (
              <label className="text-xs text-gray-500">الفرع
                <select value={f.branch} onChange={e => set('branch', e.target.value)} className={inputCls}>
                  <option value="">كل الشركة</option>
                  {branches.map(b => <option key={b.id} value={b.id}>{b.name}</option>)}</select></label>
            )}
          </>
        )}
        {f.key === 'line' && (
          <label className="text-xs text-gray-500">طريقة الاحتساب
            <select value={f.mode} onChange={e => set('mode', e.target.value)} className={inputCls}>
              <option value="">اختر…</option>
              {meta.modes.map(m => <option key={m.value} value={m.value}>{m.label}</option>)}</select></label>
        )}
        <label className="text-xs text-gray-500">القيمة
          <input type="number" step="any" value={f.value} onChange={e => set('value', e.target.value)} className={`${inputCls} text-end`} /></label>
        <label className="text-xs text-gray-500 col-span-2">لماذا؟ (مطلوب)
          <input value={f.note} onChange={e => set('note', e.target.value)} className={inputCls} /></label>
      </div>
      <div className="flex items-center gap-2">
        <button disabled={busy} onClick={() => go(() => onSave(body()))} className="px-4 py-1.5 text-sm rounded-lg bg-brand-600 text-white disabled:opacity-40">حفظ</button>
        {init.id && <button disabled={busy} onClick={() => go(() => onDelete(init.id))} className="px-3 py-1.5 text-sm rounded-lg text-red-600 hover:bg-red-50">حذف الافتراض</button>}
        <button onClick={onClose} className="px-3 py-1.5 text-sm rounded-lg text-gray-500 hover:bg-gray-100">إلغاء</button>
      </div>
      <ErrorLine>{err}</ErrorLine>
    </div>
  )
}

export default function PlanAssumptions({ plan, meta, years, editable, onSave, onDelete }) {
  const [edit, setEdit] = useState(null)   // {group, init}
  const labelOf = (key) => meta.keys.find(k => k.key === key)?.label || key
  const modeLabel = (m) => meta.modes.find(x => x.value === m)?.label || m
  const branchName = (id) => meta.branches.find(b => b.id === id)?.name || `#${id}`
  const rowsOf = (keys) => keys.flatMap(k => (k === 'line'
    ? meta.line_codes.map(l => ({ key: 'line', line: l.code, label: l.label_ar }))
    : [{ key: k, line: '', label: labelOf(k) }]))
  const find = (r, year) => plan.assumptions.find(a => a.key === r.key && a.line === r.line && a.year === year && a.month === 0 && a.branch === null)
  const open = (group, a, r, year, override) => setEdit({ group, init: {
    id: a?.id || null, key: r.key, line: r.line, mode: a?.mode || '', year: String(year), month: String(a?.month ?? 0),
    branch: a?.branch ? String(a.branch) : '', value: a?.value ?? '', note: a?.note || '', override,
    title: `${r.label} — ${a ? (override ? 'تعديل التخصيص' : 'تعديل') : override ? 'تخصيص جديد' : 'افتراض جديد'}` } })
  const overrides = (keys) => plan.assumptions.filter(a => keys.includes(a.key) && (a.month !== 0 || a.branch !== null))

  return (
    <section className="space-y-3" data-tour="bi-plan-assumptions">
      <h3 className="text-base font-semibold text-gray-800">الافتراضات</h3>
      <div className="text-xs text-gray-500">الخلية الرمادية = القيمة الافتراضية (لا افتراض مكتوب). {editable ? 'اضغط خلية لتكتب القيمة وسببها.' : ''}</div>
      {GROUPS.map(([gk, title, keys]) => {
        const rows = rowsOf(keys)
        const mine = edit && edit.group === gk
        return (
          <div key={gk} className="bg-white rounded-xl border border-gray-200 overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead className="bg-gray-50 text-gray-600"><tr>
                <th className="text-start px-3 py-2">{title}</th>
                {years.map(y => <th key={y} className="px-3 py-2 text-end">{y}</th>)}
                {editable && <th className="px-3 py-2" />}
              </tr></thead>
              <tbody>
                {rows.map(r => {
                  const dflt = meta.keys.find(k => k.key === r.key)?.default
                  return (
                    <tr key={`${r.key}-${r.line}`} className="border-t border-gray-100">
                      <td className="px-3 py-1.5 whitespace-nowrap">{r.label}</td>
                      {years.map(y => {
                        const a = find(r, y)
                        return (
                          <td key={y} className="px-3 py-1.5 text-end">
                            <button disabled={!editable} onClick={() => open(gk, a, r, y, false)}
                              className={`tabular-nums ${a ? 'text-gray-900' : 'text-gray-400'} ${editable ? 'hover:underline' : ''}`} title={a?.note}>
                              {a ? `${money(a.value)}${suffix(meta, a)}${a.key === 'line' ? ` · ${modeLabel(a.mode)}` : ''}`
                                : (dflt !== null && dflt !== undefined ? `${money(dflt)}${suffix(meta, { key: r.key })}` : 'افتراضي')}
                            </button>
                          </td>
                        )
                      })}
                      {editable && <td className="px-3 py-1.5 text-end">
                        <button onClick={() => open(gk, null, r, years[0], true)} className="text-xs text-brand-700 hover:underline">+ تخصيص</button></td>}
                    </tr>
                  )
                })}
              </tbody>
            </table>
            {overrides(keys).length > 0 && (
              <div className="border-t border-gray-100 px-3 py-2 text-xs text-gray-600 space-y-1">
                {overrides(keys).map(a => (
                  <div key={a.id}>
                    تخصيص: {labelOf(a.key)}{a.line ? ` (${meta.line_codes.find(l => l.code === a.line)?.label_ar || a.line})` : ''} — {a.year}
                    {a.month ? ` / ${MONTHS_AR[a.month - 1]}` : ''}{a.branch ? ` — ${branchName(a.branch)}` : ''}: <b className="tabular-nums">{money(a.value)}</b> — {a.note}
                    {editable && <button className="ms-2 text-brand-700 hover:underline"
                      onClick={() => open(gk, a, { key: a.key, line: a.line, label: labelOf(a.key) }, a.year, true)}>تعديل</button>}
                  </div>
                ))}
              </div>
            )}
            {mine && editable && (
              <div className="p-3 border-t border-gray-100">
                <AssumptionForm key={JSON.stringify(edit.init)} init={edit.init} meta={meta} years={years} branches={meta.branches}
                  onSave={onSave} onDelete={onDelete} onClose={() => setEdit(null)} />
              </div>
            )}
          </div>
        )
      })}
    </section>
  )
}
