/** «مصروفات خارج سوفتيك» — accountant top-ups on income-statement lines (month blank = whole year), spread
 *  across the branches by a rule. Every change is saved at once and the server rebuilds the affected months. */
import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { biApi, branchesApi } from '../../api/client'
import { MONTHS_AR, ErrorLine, InlineInput, asRows, errText, money, yearOptions } from './shared'

export const RULES = [
  ['sales_share', 'حسب حصة المبيعات'],
  ['hq_only', 'المركز الرئيسي فقط'],
  ['equal_live', 'بالتساوي على الفروع العاملة'],
  ['fixed', 'توزيع ثابت لكل فرع'],
]
const ruleLabel = (r) => RULES.find(x => x[0] === r)?.[1] || r
const EMPTY = { year: new Date().getFullYear(), month: '', line: '', amount: '', rule: 'sales_share', note: '' }

export default function TopUpsTab() {
  const qc = useQueryClient()
  const [form, setForm] = useState(EMPTY)
  const [split, setSplit] = useState({})
  const [err, setErr] = useState('')
  const [rowErr, setRowErr] = useState({})

  const topups = useQuery({ queryKey: ['bi', 'topups'], queryFn: () => biApi.topups().then(r => asRows(r.data)) })
  const lines = useQuery({ queryKey: ['bi', 'lines'], queryFn: () => biApi.lines().then(r => asRows(r.data)) })
  const branches = useQuery({
    queryKey: ['bi', 'branches'], staleTime: 300000,
    queryFn: () => branchesApi.listAll().then(r => asRows(r.data)),
  })
  const editable = (lines.data || []).filter(l => l.kind === 'is' && !l.is_total)
  const labelOf = (code) => editable.find(l => l.code === code)?.label_ar || code

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['bi', 'topups'] })
    qc.invalidateQueries({ queryKey: ['bi', 'actuals'] })
    qc.invalidateQueries({ queryKey: ['bi', 'recon'] })
  }
  const set = (k, v) => setForm(f => ({ ...f, [k]: v }))

  const add = async () => {
    setErr('')
    const body = { ...form, month: form.month === '' ? null : Number(form.month) }
    if (form.rule === 'fixed') body.fixed_split = split
    try {
      await biApi.addTopup(body)
      setForm(f => ({ ...EMPTY, year: f.year })); setSplit({})
      refresh()
    } catch (e) { setErr(errText(e)) }
  }
  const patch = async (row, data) => {
    setRowErr(r => ({ ...r, [row.id]: '' }))
    try { await biApi.patchTopup(row.id, data); refresh() }
    catch (e) { setRowErr(r => ({ ...r, [row.id]: errText(e) })); throw e }
  }
  const remove = async (row) => {
    try { await biApi.deleteTopup(row.id); refresh() }
    catch (e) { setRowErr(r => ({ ...r, [row.id]: errText(e) })) }
  }

  return (
    <div className="space-y-4">
      <p className="text-sm text-gray-600">
        مصروفات يسجّلها المحاسب وليست في سوفتيك (إيجار، تأمين…). اترك الشهر فارغاً للسنة كلها. التعديل يُعيد حساب الأشهر المتأثرة فوراً.
      </p>

      <div className="bg-white rounded-xl border border-gray-200 p-3 space-y-2" data-tour="bi-topups-new">
        <div className="flex flex-wrap items-end gap-2">
          <label className="text-xs text-gray-500">السنة
            <select value={form.year} onChange={e => set('year', Number(e.target.value))}
              className="block border border-gray-300 rounded px-2 py-1.5 text-sm bg-white">
              {yearOptions().map(y => <option key={y} value={y}>{y}</option>)}
            </select>
          </label>
          <label className="text-xs text-gray-500">الشهر
            <select value={form.month} onChange={e => set('month', e.target.value)}
              className="block border border-gray-300 rounded px-2 py-1.5 text-sm bg-white">
              <option value="">السنة كلها</option>
              {MONTHS_AR.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}
            </select>
          </label>
          <label className="text-xs text-gray-500">البند
            <select value={form.line} onChange={e => set('line', e.target.value)}
              className="block border border-gray-300 rounded px-2 py-1.5 text-sm bg-white">
              <option value="">اختر…</option>
              {editable.map(l => <option key={l.code} value={l.code}>{l.label_ar}</option>)}
            </select>
          </label>
          <label className="text-xs text-gray-500">المبلغ
            <input type="number" value={form.amount} onChange={e => set('amount', e.target.value)}
              className="block border border-gray-300 rounded px-2 py-1.5 text-sm w-32 text-end" />
          </label>
          <label className="text-xs text-gray-500" data-tour="bi-topups-rule">قاعدة التوزيع
            <select value={form.rule} onChange={e => set('rule', e.target.value)}
              className="block border border-gray-300 rounded px-2 py-1.5 text-sm bg-white">
              {RULES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </label>
          <label className="text-xs text-gray-500 flex-1 min-w-40">ملاحظة
            <input value={form.note} onChange={e => set('note', e.target.value)}
              className="block border border-gray-300 rounded px-2 py-1.5 text-sm w-full" />
          </label>
          <button onClick={add} disabled={!form.line || form.amount === ''}
            className="px-4 py-1.5 text-sm rounded-lg bg-brand-600 text-white disabled:opacity-40">+ إضافة</button>
        </div>
        {form.rule === 'fixed' && (
          <div className="flex flex-wrap gap-2 pt-1">
            {(branches.data || []).map(b => (
              <label key={b.id} className="text-xs text-gray-500">{b.name_ar || b.name}
                <input type="number" value={split[b.id] ?? ''} onChange={e => setSplit(s => ({ ...s, [b.id]: e.target.value }))}
                  className="block border border-gray-300 rounded px-2 py-1 text-sm w-24 text-end" />
              </label>
            ))}
          </div>
        )}
        <ErrorLine>{err}</ErrorLine>
      </div>

      {topups.isLoading && <div className="text-sm text-gray-500">جارٍ التحميل…</div>}
      {topups.isError && <ErrorLine>{errText(topups.error, 'تعذّر التحميل')}</ErrorLine>}

      <div className="overflow-x-auto bg-white rounded-xl border border-gray-200">
        <table className="min-w-full text-sm">
          <thead className="bg-gray-50 text-gray-600">
            <tr>
              <th className="px-3 py-2 text-start">السنة</th>
              <th className="px-3 py-2 text-start">الشهر</th>
              <th className="px-3 py-2 text-start">البند</th>
              <th className="px-3 py-2 text-end w-36">المبلغ</th>
              <th className="px-3 py-2 text-start">القاعدة</th>
              <th className="px-3 py-2 text-start">ملاحظة</th>
              <th className="px-3 py-2" />
            </tr>
          </thead>
          <tbody>
            {(topups.data || []).map(r => (
              <tr key={r.id} className="border-t border-gray-100 align-top">
                <td className="px-3 py-1.5 tabular-nums">{r.year}</td>
                <td className="px-3 py-1.5">{r.month ? MONTHS_AR[r.month - 1] : 'السنة كلها'}</td>
                <td className="px-3 py-1.5 whitespace-nowrap">{r.line_label || labelOf(r.line)}</td>
                <td className="px-3 py-1">
                  {r.rule === 'fixed' ? (
                    <>
                      <div className="text-end tabular-nums px-2 py-1">{money(r.amount)}</div>
                      <div className="text-xs text-gray-400 text-end">توزيع ثابت: احذف السطر وأضفه بالمبلغ والتوزيع الجديدين</div>
                    </>
                  ) : (
                    <>
                      <InlineInput type="number" value={r.amount} className="text-end tabular-nums"
                        onSave={v => patch(r, { amount: v })} />
                      <div className="text-xs text-gray-400 text-end">{money(r.amount)}</div>
                    </>
                  )}
                </td>
                <td className="px-3 py-1">
                  <select value={r.rule} disabled={r.rule === 'fixed'}
                    onChange={e => patch(r, { rule: e.target.value }).catch(() => {})}
                    className="border border-gray-200 rounded px-2 py-1 text-sm bg-white">
                    {RULES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                  </select>
                  {r.rule === 'fixed' && <div className="text-xs text-gray-400">{ruleLabel('fixed')}</div>}
                </td>
                <td className="px-3 py-1"><InlineInput value={r.note || ''} onSave={v => patch(r, { note: v })} /></td>
                <td className="px-3 py-1.5">
                  <button onClick={() => remove(r)} className="text-red-600 text-xs hover:underline">حذف</button>
                  <ErrorLine>{rowErr[r.id]}</ErrorLine>
                </td>
              </tr>
            ))}
            {topups.data?.length === 0 && (
              <tr><td colSpan={7} className="px-3 py-6 text-center text-gray-400">لا توجد مصروفات مسجّلة بعد.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
