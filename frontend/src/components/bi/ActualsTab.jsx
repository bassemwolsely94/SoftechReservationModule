/** «الفعلي» — the 12-month grid of the chosen year: System view or Official view, optional branch filter.
 *  Figures come ready from GET /api/bi/actuals/; provisional months are marked «مبدئي», months spread from the
 *  official statements «رسمي», months whose SOFTECH cost of sales is not synced yet «بلا تكلفة» (their profit
 *  totals come blank from the server); the Official view adds «فرق التسوية» rows under the lines. */
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { biApi, branchesApi } from '../../api/client'
import LossesGrid from './LossesGrid'
import { MONTHS_AR, YearSelect, ErrorLine, Badge, asRows, money, errText, saveBlob } from './shared'

export default function ActualsTab() {
  const [year, setYear] = useState(new Date().getFullYear())
  const [view, setView] = useState('system')
  const [branch, setBranch] = useState('')
  const [exportErr, setExportErr] = useState('')

  const params = { year, view, ...(branch ? { branch } : {}) }
  const q = useQuery({ queryKey: ['bi', 'actuals', params], queryFn: () => biApi.actuals(params).then(r => r.data) })
  const branches = useQuery({
    queryKey: ['bi', 'branches'], staleTime: 300000,
    queryFn: () => branchesApi.listAll().then(r => asRows(r.data)),
  })
  const backfill = useQuery({ queryKey: ['bi', 'backfill'], queryFn: () => biApi.backfill().then(r => r.data) })

  const d = q.data
  const provisional = new Set((d?.provisional_months || []).map(Number))
  const fromOfficial = new Set((d?.official_months || []).map(Number))
  const noCost = new Set((d?.cost_missing_months || []).map(Number))
  const recon = d?.reconciliation || []
  const counts = backfill.data?.counts || {}

  const exportXlsx = async () => {
    setExportErr('')
    try {
      const res = await biApi.exportActuals(params)   // same year / view / branch as the grid
      saveBlob(res, `bi-actuals-${year}-${view}${branch ? `-${branch}` : ''}.xlsx`)
    } catch (e) { setExportErr(errText(e, 'تعذّر التصدير')) }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3" data-tour="bi-actuals-filters">
        <YearSelect value={year} onChange={setYear} />
        <div className="inline-flex rounded-lg border border-gray-300 overflow-hidden text-sm" data-tour="bi-actuals-view">
          {[['system', 'النظام'], ['official', 'الرسمي']].map(([k, l]) => (
            <button key={k} onClick={() => setView(k)}
              className={`px-3 py-1.5 ${view === k ? 'bg-brand-600 text-white' : 'bg-white text-gray-600 hover:bg-gray-50'}`}>{l}</button>
          ))}
        </div>
        <label className="flex items-center gap-2 text-sm text-gray-600">
          الفرع
          <select value={branch} onChange={e => setBranch(e.target.value)}
            className="border border-gray-300 rounded-lg px-2 py-1.5 text-sm bg-white">
            <option value="">كل الشركة</option>
            {(branches.data || []).map(b => <option key={b.id} value={b.id}>{b.name_ar || b.name}</option>)}
          </select>
        </label>
        <button data-tour="bi-actuals-export" onClick={exportXlsx}
          className="ms-auto px-3 py-1.5 text-sm rounded-lg border border-gray-300 bg-white hover:bg-gray-50">⬇ تصدير Excel</button>
      </div>
      <ErrorLine>{exportErr}</ErrorLine>

      {backfill.data && (
        <div className="text-xs text-gray-500">
          الاسترجاع التاريخي: {money(counts.done)} شهر تم · {money(counts.pending)} بانتظار
          {Number(counts.failed) > 0 && <> · <span className="text-red-600">{money(counts.failed)} فشل</span></>}
          {Number(counts.no_source) > 0 && <> · {money(counts.no_source)} بلا مصدر</>}
        </div>
      )}

      {q.isLoading && <div className="text-gray-500 text-sm">جارٍ التحميل…</div>}
      {q.isError && <ErrorLine>{errText(q.error, 'تعذّر تحميل الأرقام')}</ErrorLine>}

      {d && (
        <div className="overflow-x-auto bg-white rounded-xl border border-gray-200" data-tour="bi-actuals-grid">
          <table className="min-w-full text-sm">
            <thead className="bg-gray-50 text-gray-600">
              <tr>
                <th className="text-start px-3 py-2 sticky start-0 bg-gray-50">البند</th>
                {(d.months || []).map(m => (
                  <th key={m} className="px-3 py-2 text-end whitespace-nowrap">
                    {MONTHS_AR[m - 1]}
                    {provisional.has(Number(m)) && <div><Badge tone="amber">مبدئي</Badge></div>}
                    {fromOfficial.has(Number(m)) && <div><Badge tone="green">رسمي</Badge></div>}
                    {noCost.has(Number(m)) && <div><Badge tone="red">بلا تكلفة</Badge></div>}
                  </th>
                ))}
                <th className="px-3 py-2 text-end">الإجمالي</th>
              </tr>
            </thead>
            <tbody>
              {(d.lines || []).map(l => {
                const bold = Boolean(l.is_total)   // the server decides which lines are totals
                return (
                  <tr key={l.code} className={`border-t border-gray-100 ${bold ? 'font-bold bg-gray-50' : ''}`}>
                    <td className="px-3 py-1.5 sticky start-0 bg-inherit whitespace-nowrap">{l.label}</td>
                    {(l.values || []).map((v, i) => (
                      <td key={i} className="px-3 py-1.5 text-end tabular-nums">{money(v)}</td>
                    ))}
                    <td className="px-3 py-1.5 text-end tabular-nums">{money(l.total)}</td>
                  </tr>
                )
              })}
              {recon.length > 0 && (
                <tr className="border-t-2 border-gray-200 bg-amber-50/60" data-tour="bi-actuals-recon">
                  <td colSpan={(d.months || []).length + 2} className="px-3 py-1.5 text-xs font-semibold text-amber-800">
                    فرق التسوية — الرسمي − النظام، موزّع على الأشهر (يُعرض بجانب الأرقام ولا يُضاف إليها)
                  </td>
                </tr>
              )}
              {recon.map(r => (
                <tr key={`recon-${r.code}`} className="border-t border-gray-100 bg-amber-50/40 text-amber-900">
                  <td className="px-3 py-1.5 sticky start-0 bg-inherit whitespace-nowrap">فرق التسوية · {r.label}</td>
                  {(r.values || []).map((v, i) => (
                    <td key={i} className="px-3 py-1.5 text-end tabular-nums">{money(v)}</td>
                  ))}
                  <td className="px-3 py-1.5 text-end tabular-nums">{money(r.total)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {noCost.size > 0 && (
        <div className="text-sm text-red-700" data-tour="bi-actuals-nocost">
          التكلفة لم تُزامن بعد للأشهر المعلّمة «بلا تكلفة» — مجمل الربح وصافي الربح يظهران فارغين لها حتى تُزامن
          تكلفة المبيعات من سوفتيك ويُعاد بناء الشهر.
        </div>
      )}

      {view === 'system' && <LossesGrid year={year} branch={branch} />}

      {fromOfficial.size > 0 && (
        <div className="text-sm text-gray-600">
          لا توجد بيانات من سوفتيك لهذه السنة — الأشهر المعلّمة «رسمي» موزّعة من القوائم الرسمية بالتساوي.
        </div>
      )}
    </div>
  )
}
