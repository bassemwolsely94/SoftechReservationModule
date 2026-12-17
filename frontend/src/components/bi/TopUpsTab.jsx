/** «مصروفات خارج سوفتيك» — accountant top-ups on income-statement lines (month blank = whole year), spread
 *  across the branches by a rule. Every change is saved at once and the server rebuilds the affected months. */
import { Fragment, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { biApi, branchesApi } from '../../api/client'
import SortTh from '../SortTh'
import ColumnOrderReset from '../ColumnOrderReset'
import useColumnOrder from '../../hooks/useColumnOrder'
import useSortableRows from '../../hooks/useSortableRows'
import { MONTHS_AR, ErrorLine, InlineInput, asRows, errText, money, yearOptions } from './shared'

export const RULES = [
  ['sales_share', 'حسب حصة المبيعات'],
  ['hq_only', 'المركز الرئيسي فقط'],
  ['equal_live', 'بالتساوي على الفروع العاملة'],
  ['fixed', 'توزيع ثابت لكل فرع'],
]
const ruleLabel = (r) => RULES.find(x => x[0] === r)?.[1] || r
const EMPTY = { year: new Date().getFullYear(), month: '', line: '', amount: '', rule: 'sales_share', note: '' }

// grid bi.topups: each user may drag their own order; every cell saves its own field (never by position),
// the delete column stays last. ctx = { patch, remove, rowErr, labelOf }
const COLUMNS = [
  { key: 'year', label: 'السنة', th: 'text-start', sort: 'number', cell: r => <td className="px-3 py-1.5 tabular-nums">{r.year}</td> },
  { key: 'month', label: 'الشهر', th: 'text-start', sort: 'number', cell: r => <td className="px-3 py-1.5">{r.month ? MONTHS_AR[r.month - 1] : 'السنة كلها'}</td> },
  { key: 'line', label: 'البند', th: 'text-start', sort: 'text', cell: (r, x) => <td className="px-3 py-1.5 whitespace-nowrap">{r.line_label || x.labelOf(r.line)}</td> },
  { key: 'amount', label: 'المبلغ', th: 'text-end w-36', sort: 'number', cell: (r, x) => (
    <td className="px-3 py-1">
      {r.rule === 'fixed' ? (
        <>
          <div className="text-end tabular-nums px-2 py-1">{money(r.amount)}</div>
          <div className="text-xs text-gray-400 text-end">توزيع ثابت: احذف السطر وأضفه بالمبلغ والتوزيع الجديدين</div>
        </>
      ) : (
        <>
          <InlineInput type="number" value={r.amount} className="text-end tabular-nums"
            onSave={v => x.patch(r, { amount: v })} />
          <div className="text-xs text-gray-400 text-end">{money(r.amount)}</div>
        </>
      )}
    </td>) },
  { key: 'rule', label: 'القاعدة', th: 'text-start', sort: 'text', cell: (r, x) => (
    <td className="px-3 py-1">
      <select value={r.rule} disabled={r.rule === 'fixed'}
        onChange={e => x.patch(r, { rule: e.target.value }).catch(() => {})}
        className="border border-gray-200 rounded px-2 py-1 text-sm bg-white">
        {RULES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
      </select>
      {r.rule === 'fixed' && <div className="text-xs text-gray-400">{ruleLabel('fixed')}</div>}
    </td>) },
  { key: 'note', label: 'ملاحظة', th: 'text-start', sort: 'text', cell: (r, x) => <td className="px-3 py-1"><InlineInput value={r.note || ''} onSave={v => x.patch(r, { note: v })} /></td> },
  { key: 'actions', label: '', th: '', pinned: true, cell: (r, x) => (
    <td className="px-3 py-1.5">
      <button onClick={() => x.remove(r)} className="text-red-600 text-xs hover:underline">حذف</button>
      <ErrorLine>{x.rowErr[r.id]}</ErrorLine>
    </td>) },
]

// an edited amount / rule / note keeps its row where it is under a sort (row keys = the server's id)
const rowId = r => r.id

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
  const co = useColumnOrder('bi.topups', COLUMNS)
  const sortValue = (r, k) => (k === 'line' ? r.line_label || labelOf(r.line) : k === 'rule' ? ruleLabel(r.rule) : r[k])
  const grid = useSortableRows(topups.data || [], { getValue: sortValue, stableBy: rowId })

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
      <div className="flex justify-end"><ColumnOrderReset isCustom={co.isCustom} reset={co.reset} /></div>

      <div className="overflow-x-auto bg-white rounded-xl border border-gray-200">
        <table className="min-w-full text-sm">
          <thead className="bg-gray-50 text-gray-600">
            <tr>
              {co.ordered.map(c => (
                <SortTh key={c.key} {...(c.sort ? grid.headerProps(c.key, c.sort) : {})} className={`px-3 py-2 ${c.th}`.trim()}
                  colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
              ))}
            </tr>
          </thead>
          <tbody>
            {grid.sorted.map(r => (
              <tr key={r.id} className="border-t border-gray-100 align-top">
                {co.ordered.map(c => <Fragment key={c.key}>{c.cell(r, { patch, remove, rowErr, labelOf })}</Fragment>)}
              </tr>
            ))}
            {topups.data?.length === 0 && (
              <tr><td colSpan={co.ordered.length} className="px-3 py-6 text-center text-gray-400">لا توجد مصروفات مسجّلة بعد.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
