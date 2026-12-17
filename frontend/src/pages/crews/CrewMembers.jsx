/**
 * Members tab (الأعضاء) of /crews: who is in the selected crew on a chosen day (default today).
 * Sortable, with the review-grid keyboard (↑↓ to move). Off-payroll members carry the badge.
 */
import { cloneElement, Fragment, useState } from 'react'
import useColumnOrder from '../../hooks/useColumnOrder'
import ColumnOrderReset from '../../components/ColumnOrderReset'
import { useQuery } from '@tanstack/react-query'
import { crewsApi } from '../../api/client'
import useSortableRows from '../../hooks/useSortableRows'
import useGridKeyboard from '../../hooks/useGridKeyboard'
import SortTh from '../../components/SortTh'
import { INPUT, OffPayrollBadge, TD, TH, errText, todayIso } from './util'

const getKey = m => m.key
const SOURCE = { rule: 'قاعدة', manual: 'يدوي' }
const getValue = (m, k) => (k === 'codes' ? (m.softech_usercodes || []).join(' ')
  : k === 'exts' ? (m.extensions || []).join(' ') : k === 'source' ? SOURCE[m.source] || m.source : m[k])

export default function CrewMembers({ crewId }) {
  const [day, setDay] = useState(todayIso())
  const q = useQuery({
    queryKey: ['crews', 'members', crewId, day],
    queryFn: () => crewsApi.members(crewId, day).then(r => r.data),
  })
  const rows = q.data || []
  const { sorted, headerProps: h } = useSortableRows(rows, { persistKey: 'crews-members', getValue })
  const kb = useGridKeyboard({ rows: sorted, getKey })

  const co = useColumnOrder('crews.members', [{ key: 'name' }, { key: 'hr_number' }, { key: 'job_title' }, { key: 'branch_label' }, { key: 'codes' }, { key: 'exts' }, { key: 'source' }])
  const heads = {
    name: <SortTh {...h('name', 'text')} className={TH}>الاسم</SortTh>,
    hr_number: <SortTh {...h('hr_number', 'text')} className={TH}>الرقم الوظيفي</SortTh>,
    job_title: <SortTh {...h('job_title', 'text')} className={TH}>الوظيفة</SortTh>,
    branch_label: <SortTh {...h('branch_label', 'text')} className={TH}>الفرع</SortTh>,
    codes: <SortTh {...h('codes', 'text')} className={TH}>أكواد المستخدم</SortTh>,
    exts: <SortTh {...h('exts', 'text')} className={TH}>الأرقام الداخلية</SortTh>,
    source: <SortTh {...h('source', 'text')} className={TH}>المصدر</SortTh>,
  }
  return (
    <div className="space-y-3">
      <label className="flex items-center gap-2 text-sm">
        <span className="text-gray-600">في يوم</span>
        <input type="date" className={INPUT} value={day} onChange={e => setDay(e.target.value || todayIso())} />
        <span className="text-xs text-gray-500">{q.isLoading ? '…' : `${rows.length} شخصًا`}</span>
        <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
      </label>
      {q.isError && <p className="text-sm text-red-600">{errText(q.error)}</p>}
      <div {...kb.containerProps} className={`card p-0 overflow-x-auto ${kb.containerProps.className}`} data-tour="crews-members-grid">
        <table className="w-full">
          <thead className="bg-gray-50"><tr>
            {co.ordered.map(c => cloneElement(heads[c.key], { key: c.key, colProps: co.colProps(c.key), dropTarget: co.dropTarget }))}
          </tr></thead>
          <tbody className="divide-y divide-gray-100">
            {sorted.map(m => {
              const cells = {
                name: (
                <td className={TD}>{m.name || m.key}{m.off_payroll && <OffPayrollBadge />}</td>
                ),
                hr_number: (
                <td className={`${TD} tabular-nums`}>{m.hr_number || '—'}</td>
                ),
                job_title: (
                <td className={TD}>{m.job_title || '—'}</td>
                ),
                branch_label: (
                <td className={TD}>{m.branch_label || '—'}</td>
                ),
                codes: (
                <td className={`${TD} text-xs`} dir="ltr">{(m.softech_usercodes || []).join(', ') || '—'}</td>
                ),
                exts: (
                <td className={`${TD} text-xs`} dir="ltr">{(m.extensions || []).join(', ') || '—'}</td>
                ),
                source: (
                <td className={TD}>{SOURCE[m.source] || m.source}</td>
                ),
              }
              return (
              <tr key={m.key} {...kb.rowProps(m)}>
                {co.ordered.map(c => <Fragment key={c.key}>{cells[c.key]}</Fragment>)}
              </tr>
              )
            })}
            {!q.isLoading && rows.length === 0 && (
              <tr><td colSpan={co.ordered.length} className={`${TD} text-gray-500`}>لا أعضاء في هذا اليوم.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
