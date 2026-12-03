/** «القوائم الرسمية» — official (filed / audited) figures: lines × years, edited inline, per period (FY / H1).
 *  The balance-sheet balance check per year is computed by the server and only displayed here. */
import { useRef, useState } from 'react'
import { useQueries, useQuery, useQueryClient } from '@tanstack/react-query'
import { biApi } from '../../api/client'
import { Badge, ErrorLine, InlineInput, asRows, errText, money, saveBlob } from './shared'

const KINDS = [['is', 'قائمة الدخل'], ['bs', 'الميزانية']]
const PERIODS = [['FY', 'السنة كاملة'], ['H1', 'النصف الأول']]

export default function OfficialTab() {
  const qc = useQueryClient()
  const thisYear = new Date().getFullYear()
  const [fromYear, setFromYear] = useState(thisYear - 5)
  const [kind, setKind] = useState('is')
  const [period, setPeriod] = useState('FY')
  const [msg, setMsg] = useState({ type: '', text: '', rows: [] })
  const fileRef = useRef(null)

  const years = Array.from({ length: 6 }, (_, i) => fromYear + i).filter(y => y <= thisYear)
  const lines = useQuery({ queryKey: ['bi', 'lines'], queryFn: () => biApi.lines().then(r => asRows(r.data)) })
  const officials = useQueries({
    queries: years.map(y => ({
      queryKey: ['bi', 'official', y, period],
      queryFn: () => biApi.official({ year: y, period }).then(r => r.data),
    })),
  })
  const balances = useQueries({
    queries: years.map(y => ({
      queryKey: ['bi', 'official-balance', y],
      queryFn: () => biApi.officialBalance({ year: y }).then(r => r.data),
    })),
  })

  const rows = (lines.data || []).filter(l => l.kind === kind)
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['bi', 'official'] })
    qc.invalidateQueries({ queryKey: ['bi', 'official-balance'] })
    qc.invalidateQueries({ queryKey: ['bi', 'recon'] })
    qc.invalidateQueries({ queryKey: ['bi', 'actuals'] })
  }

  // a figure save never carries `note`: the server keeps the period note unchanged when it is absent, so a
  // stale cached note can never overwrite a newer one. Only the note cell (edited by the user) sends it.
  const saveCell = async (year, code, value) => {
    await biApi.saveOfficial(year, { period, figures: { [code]: value } })
    refresh()
  }
  const saveNote = async (year, note) => {
    await biApi.saveOfficial(year, { period, figures: {}, note })
    refresh()
  }

  const download = async () => {
    setMsg({ type: '', text: '', rows: [] })
    try { saveBlob(await biApi.officialTemplate(years.join(',')), 'bi-official-template.xlsx') }
    catch (e) { setMsg({ type: 'error', text: errText(e, 'تعذّر تنزيل القالب'), rows: [] }) }
  }
  const upload = async (e) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    setMsg({ type: '', text: '', rows: [] })
    try {
      await biApi.uploadOfficial(file)
      setMsg({ type: 'ok', text: 'تم رفع الملف وحفظ الأرقام.', rows: [] })
      refresh()
    } catch (err) {
      const d = err?.response?.data
      setMsg({ type: 'error', text: errText(err, 'تعذّر رفع الملف'), rows: Array.isArray(d?.rows) ? d.rows : [] })
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <div className="inline-flex rounded-lg border border-gray-300 overflow-hidden text-sm">
          {KINDS.map(([k, l]) => (
            <button key={k} onClick={() => setKind(k)}
              className={`px-3 py-1.5 ${kind === k ? 'bg-brand-600 text-white' : 'bg-white text-gray-600 hover:bg-gray-50'}`}>{l}</button>
          ))}
        </div>
        <div className="inline-flex rounded-lg border border-gray-300 overflow-hidden text-sm">
          {PERIODS.map(([k, l]) => (
            <button key={k} onClick={() => setPeriod(k)}
              className={`px-3 py-1.5 ${period === k ? 'bg-brand-600 text-white' : 'bg-white text-gray-600 hover:bg-gray-50'}`}>{l}</button>
          ))}
        </div>
        <div className="flex items-center gap-1 text-sm">
          <button onClick={() => setFromYear(y => y - 1)} className="px-2 py-1 border rounded bg-white" aria-label="سنوات أقدم">›</button>
          <span className="tabular-nums text-gray-600">{years[0]}–{years[years.length - 1]}</span>
          <button onClick={() => setFromYear(y => Math.min(y + 1, thisYear))} className="px-2 py-1 border rounded bg-white" aria-label="سنوات أحدث">‹</button>
        </div>
        <div className="ms-auto flex gap-2" data-tour="bi-official-files">
          <button onClick={download} className="px-3 py-1.5 text-sm rounded-lg border border-gray-300 bg-white hover:bg-gray-50">⬇ تنزيل القالب</button>
          <button onClick={() => fileRef.current?.click()} className="px-3 py-1.5 text-sm rounded-lg border border-gray-300 bg-white hover:bg-gray-50">⬆ رفع ملف</button>
          <input ref={fileRef} type="file" accept=".xlsx" className="hidden" onChange={upload} />
        </div>
      </div>

      {msg.text && (
        <div className={`text-sm ${msg.type === 'ok' ? 'text-green-700' : 'text-red-600'}`} role="status">
          {msg.text}
          {msg.rows.length > 0 && (
            <ul className="list-disc ms-6 mt-1">
              {msg.rows.map((r, i) => <li key={i}>{typeof r === 'string' ? r : `سطر ${r.row ?? ''}: ${r.error || r.message || ''}`}</li>)}
            </ul>
          )}
        </div>
      )}

      {(lines.isLoading || officials.some(o => o.isLoading)) && <div className="text-sm text-gray-500">جارٍ التحميل…</div>}
      {lines.isError && <ErrorLine>{errText(lines.error, 'تعذّر تحميل البنود')}</ErrorLine>}

      <div className="overflow-x-auto bg-white rounded-xl border border-gray-200" data-tour="bi-official-grid">
        <table className="min-w-full text-sm">
          <thead className="bg-gray-50 text-gray-600">
            <tr>
              <th className="text-start px-3 py-2">البند</th>
              {years.map((y, i) => (
                <th key={y} className="px-3 py-2 text-end">
                  {y}
                  {kind === 'bs' && balances[i]?.data && (
                    <div data-tour="bi-official-balance">
                      {balances[i].data.balanced
                        ? <Badge tone="green">متوازنة</Badge>
                        : <Badge tone="red">غير متوازنة {money(balances[i].data.difference)}</Badge>}
                    </div>
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(l => (
              <tr key={l.code} className={`border-t border-gray-100 ${l.is_total ? 'font-bold bg-gray-50' : ''}`}>
                <td className="px-3 py-1.5 whitespace-nowrap">{l.label_ar}</td>
                {years.map((y, i) => {
                  const v = officials[i]?.data?.figures?.[l.code]
                  return (
                    <td key={y} className="px-2 py-1 w-36">
                      {/* total lines are official figures too (typed, never computed here) — editable, bold */}
                      <InlineInput type="number" value={v ?? ''}
                        className={`text-end tabular-nums ${l.is_total ? 'font-bold' : ''}`}
                        onSave={val => saveCell(y, l.code, val)} />
                    </td>
                  )
                })}
              </tr>
            ))}
            <tr className="border-t border-gray-100">
              <td className="px-3 py-1.5 text-gray-600">ملاحظة المصدر</td>
              {years.map((y, i) => (
                <td key={y} className="px-2 py-1">
                  <InlineInput value={officials[i]?.data?.note || ''} placeholder="مثال: ميزانية مدقّقة"
                    onSave={val => saveNote(y, val)} />
                </td>
              ))}
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  )
}
