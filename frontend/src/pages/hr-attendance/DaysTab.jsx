/**
 * DaysTab — one employee, one month, day by day: first punch, last punch, hours, flags.
 * A row expands inline to the raw punches and the machine each came from, and — in session mode
 * (no fixed day start) — to that day's work sessions (in → out, hours, review mark).
 *
 * A day with no punches is neutral text («بدون بصمات»). Today with no punches yet is shown muted
 * as today — it is not a problem. This page never says «absent»: that is HR's decision.
 */
import { Fragment, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { hrAttendanceApi } from '../../api/client'
import SortTh from '../../components/SortTh'
import ColumnOrderReset from '../../components/ColumnOrderReset'
import useColumnOrder from '../../hooks/useColumnOrder'
import useSortableRows from '../../hooks/useSortableRows'
import { Empty, TH, clock, errText, hm, hours, isoDay, weekdayOf } from './shared'

const KEYS = ['work_date', 'first_in', 'last_out', 'worked_minutes', 'punch_count']
const DEFAULT_SORT = { key: 'work_date', dir: 'asc', type: 'date' }
const getValue = (d, key) => (key === 'first_in' || key === 'last_out' ? (d[key] || null) : d[key])

const INFO_KIND = { leave: 'إجازة', permit: 'إذن' }

// one row per day (rows, not a calendar): each user may drag the columns; ctx = { today, open }
const COLUMNS = [
  { key: 'work_date', type: 'date', label: 'اليوم', cell: (d, { today, open }) => {
    const isToday = d.work_date === today
    return (
      <td key="work_date" className="px-3 py-2 whitespace-nowrap tabular-nums">
        {d.raw?.length > 0 && <span className="text-gray-400 me-1">{open.has(d.work_date) ? '▾' : '▸'}</span>}
        {d.work_date} <span className="text-gray-400 text-xs">{weekdayOf(d.work_date)}</span>
        {isToday && <span className="ms-1 text-xs text-sky-700">اليوم</span>}
      </td>
    )
  } },
  { key: 'first_in', type: 'text', label: 'أول بصمة', cell: d => <td key="first_in" className="px-3 py-2 tabular-nums">{clock(d.first_in)}</td> },
  { key: 'last_out', type: 'text', label: 'آخر بصمة', cell: d => <td key="last_out" className="px-3 py-2 tabular-nums">{clock(d.last_out)}</td> },
  { key: 'worked_minutes', type: 'number', label: 'الساعات',
    cell: d => <td key="worked_minutes" className="px-3 py-2 tabular-nums">{d.punch_count > 1 ? hm(d.worked_minutes) : '—'}</td> },
  { key: 'punch_count', type: 'number', label: 'البصمات', cell: d => <td key="punch_count" className="px-3 py-2 tabular-nums">{d.punch_count || '—'}</td> },
  { key: 'machines', label: 'الماكينة', cell: d => <td key="machines" className="px-3 py-2 text-gray-600">{d.machines?.join('، ') || '—'}</td> },
  { key: 'notes', label: 'ملاحظات', cell: (d, { today }) => (
    <td key="notes" className="px-3 py-2 text-xs">
      <Flags d={d} today={today} />
      {(d.info || []).map((i, n) => (
        <span key={n} className="ms-2 px-1.5 py-0.5 rounded bg-sky-50 text-sky-800 border border-sky-200">
          {INFO_KIND[i.kind] || ''} {i.label}</span>
      ))}
    </td>
  ) },
]

function Flags({ d, today }) {
  if (d.no_punches) {
    return d.work_date === today
      ? <span className="text-gray-400">اليوم — لا بصمات حتى الآن</span>
      : <span className="text-gray-500">بدون بصمات</span>
  }
  if (!d.punch_count) return <span className="text-gray-400">—</span>
  if (!d.needs_review) return <span className="text-gray-400">—</span>
  // session mode: an odd punch count or one very long pair; fixed day start: a single punch
  const why = d.sessions?.length ? 'تحتاج مراجعة' : 'بصمة واحدة — تحتاج مراجعة'
  return <span className="px-1.5 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-200">{why}</span>
}

export default function DaysTab({ employeeId, month, setMonth, employees, onPick }) {
  const [open, setOpen] = useState(() => new Set())
  const today = isoDay(new Date())
  const { data, isLoading, error } = useQuery({
    queryKey: ['hr-attendance', 'days', employeeId, month],
    enabled: !!employeeId,
    queryFn: () => hrAttendanceApi.employeeDays(employeeId, { month }).then(r => r.data),
  })
  const days = useMemo(() => data?.days || [], [data])
  const { sorted, headerProps } = useSortableRows(days, {
    defaultSort: DEFAULT_SORT, getValue, persistKey: 'hr-attendance-days', keys: KEYS })
  const toggle = date => setOpen(prev => {
    const next = new Set(prev)
    if (next.has(date)) next.delete(date); else next.add(date)
    return next
  })
  const co = useColumnOrder('attendance.days', COLUMNS)
  const emp = data?.employee
  const totals = data?.totals

  return (
    <div>
      <div className="flex flex-wrap items-end gap-2 mb-3 text-sm" data-tour="hr-attendance-days-filters">
        <label className="flex flex-col text-xs text-gray-500">الموظف
          <select value={employeeId || ''} onChange={e => onPick(e.target.value ? Number(e.target.value) : null)}
            className="mt-0.5 border border-gray-200 rounded-md px-2 py-1 text-sm bg-white min-w-[14rem]">
            <option value="">اختر موظفاً…</option>
            {/* the roster lists active employees only; a left employee opened from Month must still show */}
            {emp && !employees.some(e => e.id === emp.id) && (
              <option value={emp.id}>{emp.hr_number} · {emp.name_ar}</option>
            )}
            {employees.map(e => <option key={e.id} value={e.id}>{e.hr_number} · {e.name_ar}</option>)}
          </select>
        </label>
        <label className="flex flex-col text-xs text-gray-500">الشهر
          <input type="month" value={month} onChange={e => e.target.value && setMonth(e.target.value)}
            className="mt-0.5 border border-gray-200 rounded-md px-2 py-1 text-sm bg-white" />
        </label>
      </div>

      {!employeeId && <Empty>اختر موظفاً، أو اضغط على صفه في تبويب «الشهر».</Empty>}
      {employeeId && isLoading && <Empty>جاري التحميل…</Empty>}
      {employeeId && error && <div className="py-10 text-center text-sm text-red-600">{errText(error)}</div>}

      {emp && (
        <>
          <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm" data-tour="hr-attendance-days-summary">
            <span className="font-bold text-gray-900">{emp.name_ar}</span>
            <span className="text-gray-500">{emp.hr_number}</span>
            {emp.branch_name && <span className="text-gray-500">{emp.branch_name}</span>}
            <span className="text-gray-500 text-xs">
              {emp.day_boundary ? `اليوم يبدأ ${String(emp.day_boundary).slice(0, 5)}` : 'جلسات عمل'}</span>
            {emp.hold_resolution && <span className="text-amber-700 text-xs">بصماته معلّقة: {emp.hold_reason}</span>}
            <span className="ms-auto text-xs text-gray-600">
              أيام بها بصمات {totals.days_with_punches} · ساعات {hours(totals.worked_hours)}
              {totals.expected_hours != null && ` من ${hours(totals.expected_hours)}`}
              {' · '}تحتاج مراجعة {totals.days_needing_review}
            </span>
            <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
          </div>
          <div data-tour="hr-attendance-days-grid" className="bg-white rounded-xl border border-gray-200 overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="bg-gray-50 border-b border-gray-200 text-gray-600 text-xs">
                  {co.ordered.map(c => (
                    <SortTh key={c.key} className={TH} {...(c.type ? headerProps(c.key, c.type) : {})}
                            colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
                  ))}
                </tr>
              </thead>
              <tbody>
                {sorted.map(d => {
                  const isToday = d.work_date === today
                  const expandable = d.raw?.length > 0
                  return (
                    <Fragment key={d.work_date}>
                      <tr onClick={expandable ? () => toggle(d.work_date) : undefined}
                        className={`border-b border-gray-100 ${expandable ? 'cursor-pointer hover:bg-gray-50' : ''} ${isToday ? 'bg-sky-50/40' : ''}`}>
                        {co.ordered.map(c => c.cell(d, { today, open }))}
                      </tr>
                      {open.has(d.work_date) && (
                        <tr className="bg-gray-50/70 border-b border-gray-100">
                          <td colSpan={co.ordered.length} className="px-6 py-2">
                            {d.sessions?.length > 0 && (
                              <ul className="flex flex-wrap gap-x-6 gap-y-1 mb-1.5 text-xs text-gray-800" data-tour="hr-attendance-days-sessions">
                                {d.sessions.map((s, n) => (
                                  <li key={n}>
                                    <span className="text-gray-500">جلسة {n + 1}:</span>{' '}
                                    <span className="tabular-nums">{clock(s.first_in)} ← {s.last_out ? clock(s.last_out) : '—'}</span>
                                    {' · '}<span className="tabular-nums">{s.last_out ? hm(s.worked_minutes) : '—'}</span>
                                    {s.needs_review && <span className="ms-1 text-amber-700">تحتاج مراجعة</span>}
                                  </li>
                                ))}
                              </ul>
                            )}
                            <ul className="flex flex-wrap gap-x-6 gap-y-1 text-xs text-gray-700" data-tour="hr-attendance-days-raw">
                              {d.raw.map((r, n) => (
                                <li key={n} className={r.counted ? '' : 'text-gray-400 line-through'}
                                  title={r.counted ? '' : 'بصمة مكررة خلال دقيقتين — لا تُحسب'}>
                                  <span className="tabular-nums">{clock(r.at)}</span> · {r.machine || '—'}
                                </li>
                              ))}
                            </ul>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  )
                })}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  )
}
