/** «الفروع» — when each branch opened / closed (month precision). It drives the live-branch count and the
 *  even spreads; an edit here marks the row «يدوي» and the server rebuilds the affected months. */
import { Fragment } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { biApi } from '../../api/client'
import SortTh from '../SortTh'
import ColumnOrderReset from '../ColumnOrderReset'
import useColumnOrder from '../../hooks/useColumnOrder'
import useSortableRows from '../../hooks/useSortableRows'
import { Badge, ErrorLine, InlineInput, asRows, errText } from './shared'

const toMonth = (d) => (d ? String(d).slice(0, 7) : '')
const toDate = (m) => (m ? `${m}-01` : null)

// each user may drag their own order (grid bi.branches); the month cells save per field, never by position
const COLUMNS = [
  { key: 'branch', label: 'الفرع', sort: 'text', cell: r => <td className="px-3 py-1.5 whitespace-nowrap">{r.branch_name || r.branch}</td> },
  { key: 'opened', label: 'شهر الافتتاح', sort: 'date', cell: (r, save) => (
    <td className="px-3 py-1 w-48">
      <InlineInput type="month" value={toMonth(r.opened)} onSave={v => save(r, { opened: toDate(v) })} />
    </td>) },
  { key: 'closed', label: 'شهر الإغلاق', sort: 'date', cell: (r, save) => (
    <td className="px-3 py-1 w-48">
      <InlineInput type="month" value={toMonth(r.closed)} onSave={v => save(r, { closed: toDate(v) })} />
    </td>) },
  { key: 'source', label: 'المصدر', sort: 'text', cell: r => (
    <td className="px-3 py-1.5">
      {r.source === 'manual' ? <Badge tone="green">يدوي</Badge> : <Badge>مستنتج</Badge>}
    </td>) },
]
const sortValue = (r, k) => (k === 'branch' ? r.branch_name || r.branch : k === 'source' ? (r.source === 'manual' ? 'يدوي' : 'مستنتج') : r[k])

export default function BranchesTab() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['bi', 'branch-history'], queryFn: () => biApi.branchHistory().then(r => asRows(r.data)) })

  const save = async (row, data) => {
    await biApi.patchBranch(row.id, data)
    qc.invalidateQueries({ queryKey: ['bi', 'branch-history'] })
    qc.invalidateQueries({ queryKey: ['bi', 'actuals'] })
  }
  const co = useColumnOrder('bi.branches', COLUMNS)
  const grid = useSortableRows(q.data || [], { getValue: sortValue })

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <p className="text-sm text-gray-600">شهر الافتتاح وشهر الإغلاق لكل فرع. اترك الإغلاق فارغاً للفرع العامل.</p>
        <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} className="ms-auto" />
      </div>
      {q.isLoading && <div className="text-sm text-gray-500">جارٍ التحميل…</div>}
      {q.isError && <ErrorLine>{errText(q.error, 'تعذّر التحميل')}</ErrorLine>}
      <div className="overflow-x-auto bg-white rounded-xl border border-gray-200" data-tour="bi-branches-table">
        <table className="min-w-full text-sm">
          <thead className="bg-gray-50 text-gray-600">
            <tr>
              {co.ordered.map(c => (
                <SortTh key={c.key} {...grid.headerProps(c.key, c.sort)} className="px-3 py-2 text-start"
                  colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
              ))}
            </tr>
          </thead>
          <tbody>
            {grid.sorted.map(r => (
              <tr key={r.id} className="border-t border-gray-100 align-top">
                {co.ordered.map(c => <Fragment key={c.key}>{c.cell(r, save)}</Fragment>)}
              </tr>
            ))}
            {q.data?.length === 0 && (
              <tr><td colSpan={co.ordered.length} className="px-3 py-6 text-center text-gray-400">لا توجد فروع بعد.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
