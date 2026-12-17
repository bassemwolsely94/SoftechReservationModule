/** FacilityPanel — the side panel of one bank facility (never a modal): terms form, reference-rate rows, a
 *  12-month actuals grid (the bank's own figures, saved per cell on blur — each save sends the WHOLE month row)
 *  and the projected schedule. The server validates every term and computes the schedule; this only shows it. */
import { Fragment, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { biApi } from '../../api/client'
import SortTh from '../SortTh'
import ColumnOrderReset from '../ColumnOrderReset'
import useColumnOrder from '../../hooks/useColumnOrder'
import useSortableRows from '../../hooks/useSortableRows'
import { MONTHS_AR, ErrorLine, InlineInput, YearSelect, errText, money } from './shared'

export const KINDS = [['overdraft', 'جاري مدين'], ['revolving', 'خط متجدد'], ['term_loan', 'قرض لأجل'],
  ['lc', 'اعتماد مستندي'], ['supplier_credit', 'ائتمان موردين']]
export const STATUSES = [['proposed', 'مقترح'], ['active', 'ساري'], ['closed', 'مغلق']]
const RATE_TYPES = [['fixed', 'ثابت'], ['floating', 'متغير']]
const REPAYMENTS = [['equal_principal', 'أقساط أصل متساوية'], ['annuity', 'قسط ثابت'], ['bullet', 'دفعة واحدة'], ['revolving', 'متجدد']]
const PHASES = { grace: 'سماح', repay: 'سداد', bullet: 'دفعة واحدة' }
export const labelOf = (list, k) => list.find(x => x[0] === k)?.[1] || k

// [field, label, type, options] — the whole list is exactly the server's FACILITY_FIELDS
const FIELDS = [
  ['code', 'الرمز', 'text'], ['lender', 'الجهة المقرضة', 'text'], ['kind', 'النوع', 'select', KINDS],
  ['limit', 'الحد', 'number'], ['principal', 'أصل القرض', 'number'],
  ['rate_type', 'نوع السعر', 'select', RATE_TYPES], ['fixed_rate', 'السعر الثابت %', 'number'], ['margin', 'الهامش %', 'number'],
  ['start', 'تاريخ البداية', 'date'], ['tenor_months', 'المدة (شهر)', 'number'], ['grace_months', 'السماح (شهر)', 'number'],
  ['repayment', 'السداد', 'select', REPAYMENTS], ['payment_day', 'يوم السداد', 'number'],
  ['upfront_fee', 'رسوم مقدّمة', 'number'], ['annual_fee_pct', 'رسوم سنوية %', 'number'],
  ['status', 'الحالة', 'select', STATUSES], ['closed_on', 'تاريخ الإغلاق', 'date'],
  ['dscr_min', 'حد DSCR الأدنى', 'number'], ['debt_ebitda_max', 'حد الدين / EBITDA الأقصى', 'number'],
  ['utilisation_max_pct', 'حد الاستخدام الأقصى %', 'number'],
  ['collateral_note', 'الضمانات', 'text'], ['note', 'ملاحظة', 'text'],
]
// blank nullable terms clear to null; blank free-text notes clear to '' (the server accepts both)
const NULLABLE = new Set(['principal', 'fixed_rate', 'margin', 'tenor_months', 'closed_on', 'note', 'collateral_note'])
const BLANK = { kind: 'term_loan', rate_type: 'fixed', repayment: 'equal_principal', status: 'active', grace_months: '0', payment_day: '1' }

const inputCls = 'block border border-gray-300 rounded px-2 py-1.5 text-sm w-full bg-white'

function formFrom(d) {
  const out = {}
  FIELDS.forEach(([k]) => { out[k] = d?.[k] === null || d?.[k] === undefined ? '' : String(d[k]) })
  return d ? out : { ...out, ...BLANK }
}

/** The server answers {errors: {field: [msg]}}; show them next to the fields. */
function fieldErrors(e) {
  const errs = e?.response?.data?.errors
  if (errs && typeof errs === 'object') {
    return Object.fromEntries(Object.entries(errs).map(([k, v]) => [k, Array.isArray(v) ? v.join(' · ') : String(v)]))
  }
  return { _: errText(e) }
}

function Terms({ detail, onSaved }) {
  const [form, setForm] = useState(() => formFrom(detail))
  const [errs, setErrs] = useState({})
  const [busy, setBusy] = useState(false)
  const set = (k, v) => setForm(f => ({ ...f, [k]: v }))

  const save = async () => {
    setErrs({}); setBusy(true)
    // other blank terms are left out (the server default / current value stays); the NULLABLE ones are sent blank to clear
    const body = {}
    FIELDS.forEach(([k]) => { if (form[k] !== '' || NULLABLE.has(k)) body[k] = form[k] })
    try {
      const res = detail ? await biApi.patchFacility(detail.id, body) : await biApi.addFacility(body)
      onSaved(res.data)
    } catch (e) { setErrs(fieldErrors(e)) }
    finally { setBusy(false) }
  }

  return (
    <section className="space-y-2" data-tour="bi-facility-terms">
      <h3 className="text-sm font-semibold text-gray-700">الشروط</h3>
      <div className="grid grid-cols-2 gap-2">
        {FIELDS.map(([k, label, type, opts]) => (
          <label key={k} className="text-xs text-gray-500">{label}
            {type === 'select' ? (
              <select value={form[k]} onChange={e => set(k, e.target.value)} className={inputCls}>
                {opts.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
            ) : (
              <input type={type} step={type === 'number' ? 'any' : undefined} value={form[k]}
                onChange={e => set(k, e.target.value)} className={`${inputCls} ${type === 'number' ? 'text-end' : ''}`} />
            )}
            <ErrorLine>{errs[k]}</ErrorLine>
          </label>
        ))}
      </div>
      <ErrorLine>{errs._}</ErrorLine>
      <button onClick={save} disabled={busy}
        className="px-4 py-1.5 text-sm rounded-lg bg-brand-600 text-white disabled:opacity-40">حفظ الشروط</button>
    </section>
  )
}

function Rates({ detail, refresh }) {
  const [form, setForm] = useState({ effective_from: '', reference_rate: '', note: '' })
  const [err, setErr] = useState('')
  const add = async () => {
    setErr('')
    try {
      await biApi.addFacilityRate(detail.id, form)
      setForm({ effective_from: '', reference_rate: '', note: '' }); refresh()
    } catch (e) { setErr(errText(e)) }
  }
  const del = async (r) => {
    setErr('')
    try { await biApi.deleteFacilityRate(detail.id, r.id); refresh() } catch (e) { setErr(errText(e)) }
  }
  return (
    <section className="space-y-2" data-tour="bi-facility-rates">
      <h3 className="text-sm font-semibold text-gray-700">أسعار الفائدة المرجعية</h3>
      {detail.rate_type === 'fixed' && (
        <div className="text-xs text-gray-500">السعر ثابت — لا حاجة لأسعار مرجعية.</div>
      )}
      <table className="w-full text-sm">
        <tbody>
          {detail.rates.map(r => (
            <tr key={r.id} className="border-t border-gray-100">
              <td className="py-1 tabular-nums">{r.effective_from}</td>
              <td className="py-1 text-end tabular-nums">{money(r.reference_rate)}%</td>
              <td className="py-1 text-gray-500 ps-3">{r.note}</td>
              <td className="py-1 text-end"><button onClick={() => del(r)} className="text-red-600 text-xs hover:underline">حذف</button></td>
            </tr>
          ))}
          {detail.rates.length === 0 && <tr><td className="py-2 text-gray-400 text-xs">لا توجد أسعار مسجّلة.</td></tr>}
        </tbody>
      </table>
      <div className="flex flex-wrap items-end gap-2">
        <label className="text-xs text-gray-500">يسري من
          <input type="date" value={form.effective_from} onChange={e => setForm(f => ({ ...f, effective_from: e.target.value }))}
            className="block border border-gray-300 rounded px-2 py-1.5 text-sm" />
        </label>
        <label className="text-xs text-gray-500">السعر المرجعي %
          <input type="number" step="any" value={form.reference_rate} onChange={e => setForm(f => ({ ...f, reference_rate: e.target.value }))}
            className="block border border-gray-300 rounded px-2 py-1.5 text-sm w-28 text-end" />
        </label>
        <label className="text-xs text-gray-500 flex-1 min-w-24">ملاحظة
          <input value={form.note} onChange={e => setForm(f => ({ ...f, note: e.target.value }))}
            className="block border border-gray-300 rounded px-2 py-1.5 text-sm w-full" />
        </label>
        <button onClick={add} disabled={!form.effective_from || form.reference_rate === ''}
          className="px-3 py-1.5 text-sm rounded-lg border border-gray-300 bg-white hover:bg-gray-50 disabled:opacity-40">+ إضافة</button>
      </div>
      <ErrorLine>{err}</ErrorLine>
    </section>
  )
}

const MONTH_COLS = [['drawn_balance', 'الرصيد المسحوب'], ['interest', 'الفائدة'], ['principal_paid', 'الأصل المسدَّد'], ['fees', 'الرسوم']]

function Months({ detail, refresh }) {
  const [year, setYear] = useState(new Date().getFullYear())
  const [busy, setBusy] = useState(false)
  // this year's rows only, all of them (the server returns exactly that year when ?year= is given), so a row
  // that exists is never shown as blank and never overwritten with zeros
  const q = useQuery({ queryKey: ['bi', 'facility', detail.id, 'months', year],
    queryFn: () => biApi.facility(detail.id, { year }).then(r => r.data) })
  const loaded = q.data && !q.isFetching
  const byMonth = Object.fromEntries((q.data?.months || []).filter(m => m.year === year).map(m => [m.month, m]))

  // the server wants the WHOLE row: send the row's real values for the other fields plus the one just edited.
  // One save at a time: the grid is locked until the save and the refetch finish, so no edit sends a stale row.
  const save = async (month, field, value) => {
    const row = byMonth[month] || {}
    const body = { drawn_balance: row.drawn_balance ?? '', interest: row.interest ?? '', principal_paid: row.principal_paid ?? '',
      fees: row.fees ?? '', note: row.note ?? '', [field]: value }
    setBusy(true)
    try {
      await biApi.saveFacilityMonth(detail.id, year, month, body)
      await refresh()
    } finally { setBusy(false) }
  }
  return (
    <section className="space-y-2" data-tour="bi-facility-months">
      <div className="flex items-center gap-3">
        <h3 className="text-sm font-semibold text-gray-700">أرقام البنك الفعلية</h3>
        <YearSelect value={year} onChange={setYear} count={6} />
      </div>
      <div className="text-xs text-gray-500">تُحفظ كل خانة عند الخروج منها. الرصيد المسحوب مطلوب أولاً لأي شهر جديد.</div>
      {q.isError && <ErrorLine>{errText(q.error, 'تعذّر تحميل أرقام هذه السنة')}</ErrorLine>}
      <div className="overflow-x-auto">
        <table className="min-w-full text-sm">
          <thead className="text-gray-600 bg-gray-50">
            <tr>
              <th className="text-start px-2 py-1">الشهر</th>
              {MONTH_COLS.map(([k, l]) => <th key={k} className="px-2 py-1 text-end whitespace-nowrap">{l}</th>)}
              <th className="px-2 py-1 text-start">ملاحظة</th>
            </tr>
          </thead>
          <tbody>
            {MONTHS_AR.map((name, i) => {
              const row = byMonth[i + 1]
              return (
                <tr key={name} className="border-t border-gray-100 align-top">
                  <td className="px-2 py-1 whitespace-nowrap">{name}</td>
                  {MONTH_COLS.map(([k]) => (
                    <td key={k} className="px-1 py-1 min-w-24">
                      <InlineInput type="number" className="text-end tabular-nums" value={row ? row[k] : ''}
                        disabled={!loaded || busy} onSave={v => save(i + 1, k, v)} />
                    </td>
                  ))}
                  <td className="px-1 py-1 min-w-28"><InlineInput value={row?.note || ''} disabled={!loaded || busy} onSave={v => save(i + 1, 'note', v)} /></td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </section>
  )
}

// the projected schedule (grid bi.facility.schedule): read-only, the server's figures as they are
const SCHEDULE_COLUMNS = [
  { key: 'n', label: '#', th: 'text-start', sort: 'number', cell: s => <td className="px-2 py-1">{s.n}</td> },
  { key: 'date', label: 'التاريخ', th: 'text-start', sort: 'date', cell: s => <td className="px-2 py-1 tabular-nums">{s.date}</td> },
  { key: 'phase', label: 'المرحلة', th: 'text-start', sort: 'text', cell: s => <td className="px-2 py-1">{PHASES[s.phase] || s.phase}</td> },
  { key: 'opening', label: 'الرصيد', th: 'text-end', sort: 'number', cell: s => <td className="px-2 py-1 text-end tabular-nums">{money(s.opening)}</td> },
  { key: 'principal', label: 'الأصل', th: 'text-end', sort: 'number', cell: s => <td className="px-2 py-1 text-end tabular-nums">{money(s.principal)}</td> },
  { key: 'interest', label: 'الفائدة', th: 'text-end', sort: 'number', cell: s => (
    <td className="px-2 py-1 text-end tabular-nums" title={s.interest === null ? 'لا يوجد سعر مرجعي لهذا التاريخ' : undefined}>{money(s.interest)}</td>) },
  { key: 'payment', label: 'القسط', th: 'text-end', sort: 'number', cell: s => <td className="px-2 py-1 text-end tabular-nums">{money(s.payment)}</td> },
  { key: 'closing', label: 'الختامي', th: 'text-end', sort: 'number', cell: s => <td className="px-2 py-1 text-end tabular-nums">{money(s.closing)}</td> },
]
const scheduleValue = (s, k) => (k === 'phase' ? PHASES[s.phase] || s.phase : s[k])

function Schedule({ schedule }) {
  const co = useColumnOrder('bi.facility.schedule', SCHEDULE_COLUMNS)
  const grid = useSortableRows(schedule, { getValue: scheduleValue })
  return (
    <section className="space-y-2" data-tour="bi-facility-schedule">
      <div className="flex items-center gap-3">
        <h3 className="text-sm font-semibold text-gray-700">الجدول المتوقع</h3>
        <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} className="ms-auto" />
      </div>
      <div className="text-xs text-gray-500">توقّع فقط من الشروط والأسعار؛ الأرقام الفعلية هي أرقام البنك أعلاه.</div>
      {schedule.length === 0 ? (
        <div className="text-xs text-gray-400">لا يوجد جدول لهذا التسهيل.</div>
      ) : (
        <div className="overflow-x-auto max-h-80 overflow-y-auto">
          <table className="min-w-full text-xs">
            <thead className="bg-gray-50 text-gray-600 sticky top-0">
              <tr>
                {co.ordered.map(c => (
                  <SortTh key={c.key} {...grid.headerProps(c.key, c.sort)} className={`px-2 py-1 ${c.th}`}
                    colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
                ))}
              </tr>
            </thead>
            <tbody>
              {grid.sorted.map(s => (
                <tr key={s.n} className="border-t border-gray-100">
                  {co.ordered.map(c => <Fragment key={c.key}>{c.cell(s)}</Fragment>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

/** `id` = a facility id, or null for a new one. `onSavedNew(facility)` lets the parent open the saved row. */
export default function FacilityPanel({ id, onClose, onSavedNew }) {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['bi', 'facility', id], enabled: id !== null,
    queryFn: () => biApi.facility(id).then(r => r.data) })

  const refresh = () => Promise.all([
    qc.invalidateQueries({ queryKey: ['bi', 'facility'] }),
    qc.invalidateQueries({ queryKey: ['bi', 'facilities'] }),
    qc.invalidateQueries({ queryKey: ['bi', 'ratios'] }),
    qc.invalidateQueries({ queryKey: ['bi', 'cash'] }),
  ])
  const saved = (row) => { refresh(); if (id === null) onSavedNew(row) }
  const d = q.data

  return (
    <aside className="fixed inset-y-0 left-0 w-full max-w-2xl bg-white border-s border-gray-200 shadow-xl z-40 flex flex-col" dir="rtl"
      data-tour="bi-facility-panel">
      <div className="flex items-center justify-between px-4 py-3 border-b border-gray-200 shrink-0">
        <div className="font-semibold text-gray-800">{id === null ? 'تسهيل جديد' : d ? `${d.lender} · ${d.code}` : 'تسهيل'}</div>
        <button onClick={onClose} className="text-gray-500 hover:text-gray-800 text-lg px-2" aria-label="إغلاق">✕</button>
      </div>
      <div className="flex-1 overflow-y-auto p-4 space-y-6">
        {id !== null && q.isLoading && <div className="text-sm text-gray-500">جارٍ التحميل…</div>}
        {id !== null && q.isError && <ErrorLine>{errText(q.error, 'تعذّر تحميل التسهيل')}</ErrorLine>}
        {id === null && <Terms key="new" detail={null} onSaved={saved} />}
        {d && (
          <>
            <Terms key={`${d.id}-${d.updated_at}`} detail={d} onSaved={saved} />
            <Rates detail={d} refresh={refresh} />
            <Months detail={d} refresh={refresh} />
            <Schedule schedule={d.schedule} />
          </>
        )}
      </div>
    </aside>
  )
}
