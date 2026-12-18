/** «المطابقة» — official vs system, per line of the chosen year. The difference is the server's number;
 *  an explanation is typed inline, and a note written for an older difference is highlighted as stale. */
import { Fragment, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { biApi } from '../../api/client'
import SortTh from '../SortTh'
import ColumnOrderReset from '../ColumnOrderReset'
import useColumnOrder from '../../hooks/useColumnOrder'
import useSortableRows from '../../hooks/useSortableRows'
import { YearSelect, Badge, ErrorLine, InlineInput, asRows, errText, money } from './shared'

const hasDiffOf = (r) => r.difference !== null && r.difference !== undefined && Number(r.difference) !== 0

// grid bi.recon: each user may drag their own order; the difference is the server's number, shown as-is
// an edited note keeps its row where it is under a sort (same key as the <tr>)
const rowId = r => r.line || r.code

const COLUMNS = [
  { key: 'label', label: 'البند', th: 'text-start', sort: 'text', cell: r => <td className="px-3 py-1.5 whitespace-nowrap">{r.label}</td> },
  { key: 'system', label: 'النظام', th: 'text-end', sort: 'number', cell: r => <td className="px-3 py-1.5 text-end tabular-nums">{money(r.system)}</td> },
  { key: 'official', label: 'الرسمي', th: 'text-end', sort: 'number', cell: r => <td className="px-3 py-1.5 text-end tabular-nums">{money(r.official)}</td> },
  { key: 'difference', label: 'الفرق', th: 'text-end', sort: 'number', cell: r => (
    <td className={`px-3 py-1.5 text-end tabular-nums ${hasDiffOf(r) ? 'text-red-600 font-semibold' : ''}`}>{money(r.difference)}</td>) },
  { key: 'note', label: 'التفسير', th: 'text-start w-1/3', sort: 'text', cell: (r, saveNote) => (
    <td className="px-3 py-1">
      <InlineInput value={r.note || ''} placeholder={hasDiffOf(r) ? 'اكتب سبب الفرق…' : ''}
        onSave={v => saveNote(r, v)} />
      {r.stale && <div className="mt-1"><Badge tone="amber">الملاحظة قديمة — الفرق تغيّر</Badge></div>}
    </td>) },
]

export default function ReconTab() {
  const qc = useQueryClient()
  const [year, setYear] = useState(new Date().getFullYear() - 1)
  const q = useQuery({ queryKey: ['bi', 'recon', year], queryFn: () => biApi.recon({ year }).then(r => r.data) })
  const rows = asRows(q.data)

  const saveNote = async (row, text) => {
    await biApi.saveReconNote(year, row.line || row.code, { explanation: text })
    qc.invalidateQueries({ queryKey: ['bi', 'recon'] })
  }
  const co = useColumnOrder('bi.recon', COLUMNS)
  const grid = useSortableRows(rows, { stableBy: rowId })

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3">
        <YearSelect value={year} onChange={setYear} />
        <span className="text-sm text-gray-500">الفرق = الرسمي − النظام. اكتب سبب كل فرق؛ الملاحظة القديمة تُظلَّل لو تغيّر الفرق بعدها.</span>
        <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} className="ms-auto" />
      </div>
      {q.isLoading && <div className="text-sm text-gray-500">جارٍ التحميل…</div>}
      {q.isError && <ErrorLine>{errText(q.error, 'تعذّر التحميل')}</ErrorLine>}
      <div className="overflow-x-auto bg-white rounded-xl border border-gray-200" data-tour="bi-recon-table">
        <table className="min-w-full text-sm">
          <thead className="bg-gray-50 text-gray-600">
            <tr>
              {co.ordered.map(c => (
                <SortTh key={c.key} {...grid.headerProps(c.key, c.sort)} className={`px-3 py-2 ${c.th}`}
                  colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
              ))}
            </tr>
          </thead>
          <tbody>
            {grid.sorted.map(r => (
              <tr key={r.line || r.code} className={`border-t border-gray-100 align-top ${r.stale ? 'bg-amber-50' : ''}`}>
                {co.ordered.map(c => <Fragment key={c.key}>{c.cell(r, saveNote)}</Fragment>)}
              </tr>
            ))}
            {!q.isLoading && rows.length === 0 && (
              <tr><td colSpan={co.ordered.length} className="px-3 py-6 text-center text-gray-400">لا توجد أرقام رسمية لهذه السنة بعد.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
