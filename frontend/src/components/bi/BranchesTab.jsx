/** «الفروع» — when each branch opened / closed (month precision). It drives the live-branch count and the
 *  even spreads; an edit here marks the row «يدوي» and the server rebuilds the affected months. */
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { biApi } from '../../api/client'
import { Badge, ErrorLine, InlineInput, asRows, errText } from './shared'

const toMonth = (d) => (d ? String(d).slice(0, 7) : '')
const toDate = (m) => (m ? `${m}-01` : null)

export default function BranchesTab() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['bi', 'branch-history'], queryFn: () => biApi.branchHistory().then(r => asRows(r.data)) })

  const save = async (row, data) => {
    await biApi.patchBranch(row.id, data)
    qc.invalidateQueries({ queryKey: ['bi', 'branch-history'] })
    qc.invalidateQueries({ queryKey: ['bi', 'actuals'] })
  }

  return (
    <div className="space-y-4">
      <p className="text-sm text-gray-600">شهر الافتتاح وشهر الإغلاق لكل فرع. اترك الإغلاق فارغاً للفرع العامل.</p>
      {q.isLoading && <div className="text-sm text-gray-500">جارٍ التحميل…</div>}
      {q.isError && <ErrorLine>{errText(q.error, 'تعذّر التحميل')}</ErrorLine>}
      <div className="overflow-x-auto bg-white rounded-xl border border-gray-200" data-tour="bi-branches-table">
        <table className="min-w-full text-sm">
          <thead className="bg-gray-50 text-gray-600">
            <tr>
              <th className="px-3 py-2 text-start">الفرع</th>
              <th className="px-3 py-2 text-start">شهر الافتتاح</th>
              <th className="px-3 py-2 text-start">شهر الإغلاق</th>
              <th className="px-3 py-2 text-start">المصدر</th>
            </tr>
          </thead>
          <tbody>
            {(q.data || []).map(r => (
              <tr key={r.id} className="border-t border-gray-100 align-top">
                <td className="px-3 py-1.5 whitespace-nowrap">{r.branch_name || r.branch}</td>
                <td className="px-3 py-1 w-48">
                  <InlineInput type="month" value={toMonth(r.opened)} onSave={v => save(r, { opened: toDate(v) })} />
                </td>
                <td className="px-3 py-1 w-48">
                  <InlineInput type="month" value={toMonth(r.closed)} onSave={v => save(r, { closed: toDate(v) })} />
                </td>
                <td className="px-3 py-1.5">
                  {r.source === 'manual' ? <Badge tone="green">يدوي</Badge> : <Badge>مستنتج</Badge>}
                </td>
              </tr>
            ))}
            {q.data?.length === 0 && (
              <tr><td colSpan={4} className="px-3 py-6 text-center text-gray-400">لا توجد فروع بعد.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
