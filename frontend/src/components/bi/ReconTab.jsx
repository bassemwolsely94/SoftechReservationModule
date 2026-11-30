/** «المطابقة» — official vs system, per line of the chosen year. The difference is the server's number;
 *  an explanation is typed inline, and a note written for an older difference is highlighted as stale. */
import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { biApi } from '../../api/client'
import { YearSelect, Badge, ErrorLine, InlineInput, asRows, errText, money } from './shared'

export default function ReconTab() {
  const qc = useQueryClient()
  const [year, setYear] = useState(new Date().getFullYear() - 1)
  const q = useQuery({ queryKey: ['bi', 'recon', year], queryFn: () => biApi.recon({ year }).then(r => r.data) })
  const rows = asRows(q.data)

  const saveNote = async (row, text) => {
    await biApi.saveReconNote(year, row.line || row.code, { explanation: text })
    qc.invalidateQueries({ queryKey: ['bi', 'recon'] })
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3">
        <YearSelect value={year} onChange={setYear} />
        <span className="text-sm text-gray-500">الفرق = الرسمي − النظام. اكتب سبب كل فرق؛ الملاحظة القديمة تُظلَّل لو تغيّر الفرق بعدها.</span>
      </div>
      {q.isLoading && <div className="text-sm text-gray-500">جارٍ التحميل…</div>}
      {q.isError && <ErrorLine>{errText(q.error, 'تعذّر التحميل')}</ErrorLine>}
      <div className="overflow-x-auto bg-white rounded-xl border border-gray-200" data-tour="bi-recon-table">
        <table className="min-w-full text-sm">
          <thead className="bg-gray-50 text-gray-600">
            <tr>
              <th className="px-3 py-2 text-start">البند</th>
              <th className="px-3 py-2 text-end">النظام</th>
              <th className="px-3 py-2 text-end">الرسمي</th>
              <th className="px-3 py-2 text-end">الفرق</th>
              <th className="px-3 py-2 text-start w-1/3">التفسير</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(r => {
              const diff = r.difference
              const hasDiff = diff !== null && diff !== undefined && Number(diff) !== 0
              return (
                <tr key={r.line || r.code} className={`border-t border-gray-100 align-top ${r.stale ? 'bg-amber-50' : ''}`}>
                  <td className="px-3 py-1.5 whitespace-nowrap">{r.label}</td>
                  <td className="px-3 py-1.5 text-end tabular-nums">{money(r.system)}</td>
                  <td className="px-3 py-1.5 text-end tabular-nums">{money(r.official)}</td>
                  <td className={`px-3 py-1.5 text-end tabular-nums ${hasDiff ? 'text-red-600 font-semibold' : ''}`}>{money(diff)}</td>
                  <td className="px-3 py-1">
                    <InlineInput value={r.note || ''} placeholder={hasDiff ? 'اكتب سبب الفرق…' : ''}
                      onSave={v => saveNote(r, v)} />
                    {r.stale && <div className="mt-1"><Badge tone="amber">الملاحظة قديمة — الفرق تغيّر</Badge></div>}
                  </td>
                </tr>
              )
            })}
            {!q.isLoading && rows.length === 0 && (
              <tr><td colSpan={5} className="px-3 py-6 text-center text-gray-400">لا توجد أرقام رسمية لهذه السنة بعد.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
