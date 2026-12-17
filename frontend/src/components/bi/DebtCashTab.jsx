/** «الديون والنقدية» — facilities (bank debt), cash and working capital, and the bank ratios, for one year.
 *  Everything shown arrives ready from /api/bi/ (facilities, cash, ratios): the browser adds up and decides
 *  nothing. A missing figure is «—» with the reason; a breached covenant turns the ratio cell red. */
import { Fragment, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { biApi } from '../../api/client'
import { MONTHS_AR, YearSelect, ErrorLine, Badge, Missing, RatioCell, asRows, errText, money, saveBlob } from './shared'
import FacilityPanel, { KINDS, STATUSES, labelOf } from './FacilityPanel'
import SortTh from '../SortTh'
import ColumnOrderReset from '../ColumnOrderReset'
import useColumnOrder from '../../hooks/useColumnOrder'
import useSortableRows from '../../hooks/useSortableRows'

const SOURCE_AR = { entered: 'مدخل', official: 'رسمي', gl: 'دفتر الأستاذ', captured: 'لقطة شهرية' }

const CASH_ROWS = [
  ['cash_open', 'النقدية أول الشهر', null],
  ['cash', 'النقدية', 'cash'],
  ['inventory', 'المخزون', 'inventory'],
  ['receivables', 'العملاء (مدينون)', 'receivables'],
  ['payables', 'الموردون (دائنون)', 'payables'],
]
const DAYS_ROWS = [['stock_days', 'أيام المخزون'], ['receivable_days', 'أيام التحصيل'],
  ['supplier_days', 'أيام السداد للموردين'], ['cash_cycle', 'دورة النقدية']]

const RATIO_ROWS = [
  ['dscr', 'DSCR (تغطية خدمة الدين)', 'dscr'],
  ['interest_cover', 'تغطية الفوائد', null],
  ['debt_ebitda', 'الدين / EBITDA', 'debt_ebitda'],
  ['utilisation_pct', 'الاستخدام %', 'utilisation'],
  ['cash_cycle', 'دورة النقدية (يوم)', null],
  ['current_ratio', 'نسبة التداول', null],
]

// the facilities list: each user may drag their own column order; the rows sort in the browser
const FAC_COLS = [
  { key: 'lender', label: 'الجهة', th: 'px-3 py-2 text-start', type: 'text',
    cell: f => <td className="px-3 py-1.5">{f.lender} <span className="text-xs text-gray-400">{f.code}</span></td> },
  { key: 'kind', label: 'النوع', th: 'px-3 py-2 text-start', type: 'text',
    cell: f => <td className="px-3 py-1.5">{labelOf(KINDS, f.kind)}</td> },
  { key: 'limit', label: 'الحد', th: 'px-3 py-2 text-end', type: 'number',
    cell: f => <td className="px-3 py-1.5 text-end tabular-nums">{money(f.limit)}</td> },
  { key: 'latest_drawn_balance', label: 'المسحوب', th: 'px-3 py-2 text-end', type: 'number', cell: f => (
    <td className="px-3 py-1.5 text-end tabular-nums">
      {f.latest_drawn_balance === null ? <Missing tip="لا توجد أرقام فعلية من البنك بعد" />
        : <span title={`حتى ${f.latest_month}`}>{money(f.latest_drawn_balance)}</span>}
    </td>
  ) },
  { key: 'rate', label: 'السعر', th: 'px-3 py-2 text-start', type: 'text', cell: f => (
    <td className="px-3 py-1.5 tabular-nums">
      {f.rate_type === 'fixed' ? `${money(f.fixed_rate)}% ثابت` : `مرجعي + ${money(f.margin)}%`}
    </td>
  ) },
  { key: 'status', label: 'الحالة', th: 'px-3 py-2 text-start', type: 'text', cell: f => (
    <td className="px-3 py-1.5">
      <Badge tone={f.status === 'active' ? 'green' : f.status === 'proposed' ? 'amber' : 'gray'}>{labelOf(STATUSES, f.status)}</Badge>
    </td>
  ) },
]
const facValue = (f, key) => (key === 'kind' ? labelOf(KINDS, f.kind) : key === 'status' ? labelOf(STATUSES, f.status)
  : key === 'rate' ? `${f.rate_type === 'fixed' ? 'ثابت' : 'مرجعي'} ${f.rate_type === 'fixed' ? f.fixed_rate : f.margin}`
    : f?.[key])

/** A balance cell: the amount, its source tag, italic «مبدئي» when captured; an inline field edits the entered figure. */
function CashCell({ entry, field, year, month, onChanged }) {
  const [err, setErr] = useState('')
  const entered = entry?.source === 'entered' ? entry.amount : ''
  const save = async (v) => {
    setErr('')
    try {
      if (String(v).trim() === '') await biApi.clearCash(year, month, field)
      else await biApi.saveCash(year, month, field, v)
      onChanged()
    } catch (e) { setErr(errText(e)); throw e }
  }
  return (
    <div className="min-w-28">
      {entry ? (
        <div className={entry.provisional ? 'italic text-amber-700' : ''}>
          <span className="tabular-nums">{money(entry.amount)}</span>
          {entry.provisional && <span className="ms-1 text-xs">مبدئي</span>}
          <div className="text-[10px] text-gray-400">{SOURCE_AR[entry.source] || entry.source}</div>
        </div>
      ) : <Missing />}
      {field && <CashInput value={entered} onSave={save} />}
      <ErrorLine>{err}</ErrorLine>
    </div>
  )
}

function CashInput({ value, onSave }) {
  const [draft, setDraft] = useState(null)
  const [busy, setBusy] = useState(false)
  const commit = async () => {
    if (draft === null || draft === value) { setDraft(null); return }
    setBusy(true)
    try { await onSave(draft) } catch { /* the cell shows the server's reason */ }
    setDraft(null); setBusy(false)
  }
  return (
    <input type="number" step="any" value={draft ?? value} disabled={busy} placeholder="أدخل رقماً"
      title="رقم مدخل يدوياً — اتركه فارغاً لإلغائه والعودة للمصدر التالي"
      onChange={e => setDraft(e.target.value)} onBlur={commit}
      onKeyDown={e => { if (e.key === 'Enter') e.currentTarget.blur(); if (e.key === 'Escape') setDraft(null) }}
      className="mt-1 border border-gray-200 rounded px-1.5 py-0.5 text-xs w-full text-end disabled:bg-gray-50" />
  )
}

export default function DebtCashTab() {
  const qc = useQueryClient()
  const [year, setYear] = useState(new Date().getFullYear())
  const [panel, setPanel] = useState(undefined)   // undefined = closed, null = new facility, number = that facility
  const [msg, setMsg] = useState({ type: '', text: '', rows: [] })
  const [exportErr, setExportErr] = useState('')
  const [convertTo, setConvertTo] = useState({})
  const [convertErr, setConvertErr] = useState({})
  const fileRef = useRef(null)

  const facilities = useQuery({ queryKey: ['bi', 'facilities'], queryFn: () => biApi.facilities().then(r => asRows(r.data)) })
  const outflows = useQuery({ queryKey: ['bi', 'loan-outflows'], queryFn: () => biApi.loanOutflows().then(r => asRows(r.data)) })
  const cash = useQuery({ queryKey: ['bi', 'cash', year], queryFn: () => biApi.cash(year).then(r => r.data) })
  const ratios = useQuery({ queryKey: ['bi', 'ratios', year], queryFn: () => biApi.ratios(year).then(r => r.data) })

  const refreshAll = () => {
    qc.invalidateQueries({ queryKey: ['bi', 'facilities'] })
    qc.invalidateQueries({ queryKey: ['bi', 'facility'] })
    qc.invalidateQueries({ queryKey: ['bi', 'loan-outflows'] })
    qc.invalidateQueries({ queryKey: ['bi', 'cash'] })
    qc.invalidateQueries({ queryKey: ['bi', 'ratios'] })
  }

  const download = async () => {
    setMsg({ type: '', text: '', rows: [] })
    try { saveBlob(await biApi.facilityTemplate(year), `bi-facility-months-${year}.xlsx`) }
    catch (e) { setMsg({ type: 'error', text: errText(e, 'تعذّر تنزيل القالب'), rows: [] }) }
  }
  const upload = async (e) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    setMsg({ type: '', text: '', rows: [] })
    try {
      await biApi.uploadFacilityMonths(file)
      setMsg({ type: 'ok', text: 'تم رفع الملف وحفظ الأرقام.', rows: [] })
      refreshAll()
    } catch (err) {
      const d = err?.response?.data
      setMsg({ type: 'error', text: errText(err, 'تعذّر رفع الملف'), rows: Array.isArray(d?.rows) ? d.rows : [] })
    }
  }
  const exportXlsx = async () => {
    setExportErr('')
    try { saveBlob(await biApi.exportDebtCash(year), `bi-debt-cash-${year}.xlsx`) }
    catch (e) { setExportErr(errText(e, 'تعذّر التصدير')) }
  }
  const convert = async (o) => {
    setConvertErr(m => ({ ...m, [o.id]: '' }))
    try { await biApi.convertLoanOutflow(o.id, Number(convertTo[o.id])); refreshAll() }
    catch (e) { setConvertErr(m => ({ ...m, [o.id]: errText(e, 'تعذّر التحويل') })) }
  }

  const fac = facilities.data || []
  const facSort = useSortableRows(fac, { getValue: facValue })
  const co = useColumnOrder('bi.debt.facilities', FAC_COLS)
  const activeFac = fac.filter(f => f.status === 'active')
  const loans = outflows.data || []
  const cashMonths = cash.data?.months || []
  const ratioMonths = ratios.data?.months || []

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <YearSelect value={year} onChange={setYear} />
        <button data-tour="bi-debt-export" onClick={exportXlsx}
          className="ms-auto px-3 py-1.5 text-sm rounded-lg border border-gray-300 bg-white hover:bg-gray-50">⬇ تصدير Excel</button>
      </div>
      <ErrorLine>{exportErr}</ErrorLine>

      {/* ── facilities ── */}
      <section className="space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-base font-semibold text-gray-800">التسهيلات البنكية</h2>
          <button data-tour="bi-facility-add" onClick={() => setPanel(null)}
            className="px-3 py-1.5 text-sm rounded-lg bg-brand-600 text-white">+ تسهيل جديد</button>
          <div data-tour="bi-facility-files" className="ms-auto flex gap-2">
            <button onClick={download} className="px-3 py-1.5 text-sm rounded-lg border border-gray-300 bg-white hover:bg-gray-50">⬇ تنزيل القالب</button>
            <button onClick={() => fileRef.current?.click()} className="px-3 py-1.5 text-sm rounded-lg border border-gray-300 bg-white hover:bg-gray-50">⬆ رفع ملف</button>
            <input ref={fileRef} type="file" accept=".xlsx" className="hidden" onChange={upload} />
          </div>
          <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
        </div>
        {msg.text && (
          <div className={`text-sm ${msg.type === 'ok' ? 'text-green-700' : 'text-red-600'}`} role="alert">
            {msg.text}
            {msg.rows.length > 0 && (
              <ul className="list-disc ps-5 mt-1">
                {msg.rows.map((r, i) => <li key={i}>{typeof r === 'string' ? r : `سطر ${r.row ?? ''}: ${r.error || r.message || ''}`}</li>)}
              </ul>
            )}
          </div>
        )}

        {loans.length > 0 && (
          <div data-tour="bi-loan-convert" className="bg-amber-50 border border-amber-200 rounded-xl p-3 space-y-2">
            <div className="text-sm text-amber-900">قروض مكتوبة يدوياً في المدخلات النقدية — حوّلها إلى تسهيل ليحمل جدولها:</div>
            {loans.map(o => (
              <div key={o.id} className="flex flex-wrap items-center gap-2 text-sm">
                <span className="font-medium">{o.label}</span>
                <span className="tabular-nums text-gray-600">{money(o.amount)}</span>
                <select value={convertTo[o.id] || ''} onChange={e => setConvertTo(m => ({ ...m, [o.id]: e.target.value }))}
                  className="border border-gray-300 rounded px-2 py-1 text-sm bg-white">
                  <option value="">اختر التسهيل…</option>
                  {activeFac.map(f => <option key={f.id} value={f.id}>{f.code} — {f.lender}</option>)}
                </select>
                <button onClick={() => convert(o)} disabled={!convertTo[o.id]}
                  className="px-3 py-1 text-sm rounded-lg border border-amber-400 bg-white disabled:opacity-40">تم التحويل إلى تسهيل</button>
                <ErrorLine>{convertErr[o.id]}</ErrorLine>
              </div>
            ))}
          </div>
        )}

        {facilities.isLoading && <div className="text-sm text-gray-500">جارٍ التحميل…</div>}
        {facilities.isError && <ErrorLine>{errText(facilities.error, 'تعذّر تحميل التسهيلات')}</ErrorLine>}
        <div className="overflow-x-auto bg-white rounded-xl border border-gray-200" data-tour="bi-facilities-table">
          <table className="min-w-full text-sm">
            <thead className="bg-gray-50 text-gray-600">
              <tr>
                {co.ordered.map(c => (
                  <SortTh key={c.key} {...facSort.headerProps(c.key, c.type)} className={c.th}
                    colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
                ))}
              </tr>
            </thead>
            <tbody>
              {facSort.sorted.map(f => (
                <tr key={f.id} onClick={() => setPanel(f.id)}
                  className={`border-t border-gray-100 cursor-pointer hover:bg-gray-50 ${panel === f.id ? 'bg-brand-50' : ''}`}>
                  {co.ordered.map(c => <Fragment key={c.key}>{c.cell(f)}</Fragment>)}
                </tr>
              ))}
              {facilities.data && fac.length === 0 && (
                <tr><td colSpan={co.ordered.length} className="px-3 py-6 text-center text-gray-400">لا توجد تسهيلات مسجّلة بعد.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* ── cash and working capital ── */}
      <section className="space-y-2">
        <h2 className="text-base font-semibold text-gray-800">النقدية ورأس المال العامل</h2>
        <div className="text-xs text-gray-500">كل رصيد عليه مصدره: مدخل ← رسمي ← دفتر الأستاذ ← لقطة شهرية. «مبدئي» = لقطة لم تُغلق بعد.</div>
        {cash.isLoading && <div className="text-sm text-gray-500">جارٍ التحميل…</div>}
        {cash.isError && <ErrorLine>{errText(cash.error, 'تعذّر تحميل النقدية')}</ErrorLine>}
        {cash.data && (
          <div className="overflow-x-auto bg-white rounded-xl border border-gray-200" data-tour="bi-cash-grid">
            <table className="min-w-full text-sm">
              <thead className="bg-gray-50 text-gray-600">
                <tr>
                  <th className="text-start px-3 py-2 sticky start-0 bg-gray-50">البند</th>
                  {MONTHS_AR.map(m => <th key={m} className="px-3 py-2 text-end whitespace-nowrap">{m}</th>)}
                </tr>
              </thead>
              <tbody>
                {CASH_ROWS.map(([key, label, field]) => (
                  <tr key={key} className="border-t border-gray-100 align-top">
                    <td className="px-3 py-1.5 sticky start-0 bg-white whitespace-nowrap">{label}</td>
                    {cashMonths.map(m => (
                      <td key={m.month} className="px-3 py-1.5 text-end">
                        <CashCell entry={m[key]} field={field} year={year} month={m.month} onChanged={refreshAll} />
                      </td>
                    ))}
                  </tr>
                ))}
                {DAYS_ROWS.map(([key, label]) => (
                  <tr key={key} className="border-t border-gray-100">
                    <td className="px-3 py-1.5 sticky start-0 bg-white whitespace-nowrap">{label}</td>
                    {cashMonths.map(m => (
                      <td key={m.month} className="px-3 py-1.5 text-end tabular-nums">
                        {m[key] === null || m[key] === undefined ? <Missing /> : money(m[key])}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* ── bank ratios ── */}
      <section className="space-y-2">
        <h2 className="text-base font-semibold text-gray-800">النسب البنكية</h2>
        <div className="text-xs text-gray-500">الخلية الحمراء = تجاوز لحد تعهّد أحد التسهيلات (مرّر المؤشر لترى التسهيل والحد). «—» = رقم ناقص ولا يُقدَّر.</div>
        {ratios.isLoading && <div className="text-sm text-gray-500">جارٍ التحميل…</div>}
        {ratios.isError && <ErrorLine>{errText(ratios.error, 'تعذّر تحميل النسب')}</ErrorLine>}
        {ratios.data && (
          <div className="overflow-x-auto bg-white rounded-xl border border-gray-200" data-tour="bi-ratios-grid">
            <table className="min-w-full text-sm">
              <thead className="bg-gray-50 text-gray-600">
                <tr>
                  <th className="text-start px-3 py-2 sticky start-0 bg-gray-50">النسبة</th>
                  {MONTHS_AR.map(m => <th key={m} className="px-3 py-2 text-end whitespace-nowrap">{m}</th>)}
                </tr>
              </thead>
              <tbody>
                {RATIO_ROWS.map(([key, label, breachKey]) => (
                  <tr key={key} className="border-t border-gray-100">
                    <td className="px-3 py-1.5 sticky start-0 bg-white whitespace-nowrap">{label}</td>
                    {ratioMonths.map(m => (
                      <td key={m.month} className="px-3 py-1.5 text-end">
                        <RatioCell cell={m[key]}
                          breaches={breachKey ? (m.breaches || []).filter(b => b.ratio === breachKey) : []} />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {panel !== undefined && (
        <FacilityPanel key={panel === null ? 'new' : panel} id={panel}
          onClose={() => setPanel(undefined)} onSavedNew={row => setPanel(row.id)} />
      )}
    </div>
  )
}
