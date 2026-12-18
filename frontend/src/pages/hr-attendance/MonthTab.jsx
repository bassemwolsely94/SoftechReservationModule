/**
 * MonthTab — one row per employee with the month's totals (display only, no pay).
 * A row click opens that employee's Days tab in place (no modal). The server sorts.
 * During the Linked Gates trial (server `lg_enabled`) both hours columns show — ours and Linked
 * Gates' — and «المعتمد» marks the one the server says is official; that column comes first.
 */
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { hrAttendanceApi } from '../../api/client'
import SortTh from '../../components/SortTh'
import ColumnOrderReset from '../../components/ColumnOrderReset'
import useColumnOrder from '../../hooks/useColumnOrder'
import useServerSort from '../../hooks/useServerSort'
import { BTN, Empty, Notice, TH, blobErrText, download, errText, hours } from './shared'

const SORT_KEYS = ['hr_number', 'name_ar', 'department', 'days_with_punches', 'worked_hours',
                   'expected_hours', 'days_needing_review', 'days_no_punches', 'lg_days_with_punches',
                   'lg_worked_hours']
const OFFICIAL = <span className="ms-1 text-[10px] font-bold text-primary">المعتمد</span>

export default function MonthTab({ month, setMonth, access, onOpen }) {
  const [status, setStatus] = useState('active')
  const [ordering, setOrdering] = useState('')
  const [exportErr, setExportErr] = useState('')
  const [exporting, setExporting] = useState(false)
  const { headerProps } = useServerSort(ordering, setOrdering, { allowed: SORT_KEYS, defaultOrdering: '' })
  const params = { month, status, ordering: ordering || undefined }
  const { data, isLoading, error } = useQuery({
    queryKey: ['hr-attendance', 'month', month, status, ordering],
    queryFn: () => hrAttendanceApi.month(params).then(r => r.data),
  })
  const rows = data?.rows || []
  const both = !!data?.lg_enabled
  const lgFirst = both && data?.official === 'lg'
  // default: employee number first, then the name; each user may drag their own order
  const ourCol = { key: 'worked_hours', type: 'number', label: <>{both ? 'ساعات نظامنا' : 'ساعات العمل'}{both && !lgFirst && OFFICIAL}</>,
                   cell: r => <td key="worked_hours" className="px-3 py-2 tabular-nums">{hours(r.worked_hours)}</td> }
  const lgCols = both ? [
    { key: 'lg_worked_hours', type: 'number', label: <>ساعات لينكد جيتس{lgFirst && OFFICIAL}</>, cell: r => {
      const differs = r.lg && Number(r.lg_worked_hours) !== Number(r.worked_hours)
      return <td key="lg_worked_hours" className={`px-3 py-2 tabular-nums ${differs ? 'text-amber-700' : ''}`}>{hours(r.lg_worked_hours)}</td>
    } },
    { key: 'lg_days_with_punches', type: 'number', label: 'أيام لينكد جيتس',
      cell: r => <td key="lg_days_with_punches" className="px-3 py-2 tabular-nums text-gray-600">{r.lg_days_with_punches ?? '—'}</td> },
  ] : []
  const columns = [
    { key: 'hr_number', type: 'text', label: 'الرقم الوظيفي', cell: r => <td key="hr_number" className="px-3 py-2 tabular-nums">{r.hr_number}</td> },
    { key: 'name_ar', type: 'text', label: 'الاسم', cell: r => <td key="name_ar" className="px-3 py-2 font-medium text-gray-900">{r.name_ar}</td> },
    { key: 'department', type: 'text', label: 'القسم', cell: r => <td key="department" className="px-3 py-2 text-gray-600">{r.department || '—'}</td> },
    { key: 'days_with_punches', type: 'number', label: 'أيام بها بصمات',
      cell: r => <td key="days_with_punches" className="px-3 py-2 tabular-nums">{r.days_with_punches}</td> },
    ...(lgFirst ? [...lgCols, ourCol] : [ourCol, ...lgCols]),
    { key: 'expected_hours', type: 'number', label: 'الساعات المتوقعة',
      cell: r => <td key="expected_hours" className="px-3 py-2 tabular-nums text-gray-600">{hours(r.expected_hours)}</td> },
    { key: 'days_needing_review', type: 'number', label: 'تحتاج مراجعة', cell: r => (
      <td key="days_needing_review" className={`px-3 py-2 tabular-nums ${r.days_needing_review ? 'text-amber-700 font-bold' : 'text-gray-400'}`}>
        {r.days_needing_review}</td>) },
    { key: 'days_no_punches', type: 'number', label: 'بدون بصمات',
      cell: r => <td key="days_no_punches" className="px-3 py-2 tabular-nums text-gray-500">{r.days_no_punches}</td> },
  ]
  const co = useColumnOrder('attendance.month', columns)

  async function exportXlsx() {
    setExporting(true); setExportErr('')
    try {
      const res = await hrAttendanceApi.exportMonth({ month, status })
      download(res, `attendance-${month}.xlsx`)
    } catch (e) { setExportErr(await blobErrText(e)) }
    setExporting(false)
  }

  return (
    <div>
      <div className="flex flex-wrap items-end gap-2 mb-3 text-sm" data-tour="hr-attendance-month-filters">
        <label className="flex flex-col text-xs text-gray-500">الشهر
          <input type="month" value={month} onChange={e => e.target.value && setMonth(e.target.value)}
            className="mt-0.5 border border-gray-200 rounded-md px-2 py-1 text-sm bg-white" />
        </label>
        <label className="flex flex-col text-xs text-gray-500">الموظفون
          <select value={status} onChange={e => setStatus(e.target.value)}
            className="mt-0.5 border border-gray-200 rounded-md px-2 py-1 text-sm bg-white">
            <option value="active">على رأس العمل</option>
            <option value="left">تركوا العمل</option>
            <option value="">الكل</option>
          </select>
        </label>
        {access.can_export && (
          <button type="button" data-tour="hr-attendance-export" onClick={exportXlsx} disabled={exporting}
            className={`${BTN} bg-white border border-gray-200 text-gray-700 hover:bg-gray-50 py-1.5`}>
            {exporting ? '⏳ جارٍ التجهيز…' : '📥 تصدير Excel'}
          </button>
        )}
        <Notice>{exportErr}</Notice>
        <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} className="mb-1.5" />
      </div>

      <div data-tour="hr-attendance-month-grid" className="bg-white rounded-xl border border-gray-200 overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="bg-gray-50 border-b border-gray-200 text-gray-600 text-xs">
              {co.ordered.map(c => (
                <SortTh key={c.key} className={TH} {...headerProps(c.key, c.type)}
                        colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(r => (
              <tr key={r.id} onClick={() => onOpen(r.id)} tabIndex={0}
                onKeyDown={e => { if (e.key === 'Enter') onOpen(r.id) }}
                className="border-b border-gray-100 hover:bg-gray-50 cursor-pointer" title="فتح أيام الموظف">
                {co.ordered.map(c => c.cell(r))}
              </tr>
            ))}
          </tbody>
        </table>
        {isLoading && <Empty>جاري التحميل…</Empty>}
        {error && <div className="py-10 text-center text-sm text-red-600">{errText(error)}</div>}
        {!isLoading && !error && rows.length === 0 && <Empty>لا يوجد موظفون بهذه الفلاتر</Empty>}
      </div>
    </div>
  )
}
