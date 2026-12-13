/** «ما الذي يحرّك النتيجة أكثر» — one assumption at a time moved down and up by its step, ranked by the larger
 *  change in the chosen metric. Calculated only when asked (it takes a few seconds on a big plan). */
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { biApi } from '../../api/client'
import { ErrorLine, errText, money, METRIC_LABELS } from './shared'

const cell = (v) => (v === null || v === undefined ? '—' : money(v))

export default function PlanSweep({ id, keys, metrics }) {
  const [metric, setMetric] = useState(metrics[0])
  const [asked, setAsked] = useState(null)
  const q = useQuery({ queryKey: ['bi', 'plan-stress', id, 'sweep', asked], enabled: asked !== null, retry: false,
    queryFn: () => biApi.planStressSweep(id, asked).then(r => r.data) })
  const label = Object.fromEntries(keys.map(k => [k.key, k.label]))
  const m0 = metrics.includes(metric) ? metric : metrics[0]
  const data = asked === m0 ? q.data : undefined   // never show another metric's result under this select
  const biggest = data ? Math.max(...data.rows.map(r => Number(r.swing)), 0) : 0
  const m = m0
  return (
    <div className="space-y-2">
      <h4 className="text-sm font-semibold text-gray-700">ما الذي يحرّك النتيجة أكثر</h4>
      <div className="flex flex-wrap items-center gap-2">
        <select value={m} onChange={e => setMetric(e.target.value)} className="border border-gray-300 rounded-lg px-2 py-1.5 text-sm bg-white">
          {metrics.map(k => <option key={k} value={k}>{METRIC_LABELS[k]}</option>)}</select>
        <button disabled={q.isFetching} onClick={() => (asked === m ? q.refetch() : setAsked(m))}
          className="px-3 py-1.5 text-sm rounded-lg border border-gray-300 disabled:opacity-40">احسب</button>
        {q.isFetching && asked === m0 && <span className="text-sm text-gray-500">جارٍ الحساب…</span>}
      </div>
      {q.isError && asked === m0 && <ErrorLine>{errText(q.error, 'تعذّر الحساب')}</ErrorLine>}
      {data && (
        <div className="overflow-x-auto bg-white rounded-xl border border-gray-200">
          <div className="px-3 pt-2 text-xs text-gray-500">{METRIC_LABELS[data.metric]} في الأساس: {cell(data.base)}</div>
          <table className="w-full text-sm">
            <thead className="bg-gray-50 text-gray-600"><tr>
              {['الافتراض', 'الخطوة', 'عند الخفض', 'عند الرفع', 'الأثر'].map(h => <th key={h} className="px-3 py-2 text-start font-semibold">{h}</th>)}</tr></thead>
            <tbody>
              {data.rows.map(r => (
                <tr key={r.key} className="border-t border-gray-100">
                  <td className="px-3 py-2">{label[r.key] || r.key}</td>
                  <td className="px-3 py-2 tabular-nums">{r.step}</td>
                  <td className="px-3 py-2 tabular-nums">{cell(r.down)}</td>
                  <td className="px-3 py-2 tabular-nums">{cell(r.up)}</td>
                  <td className="px-3 py-2 w-48"><div className="h-2 rounded bg-brand-500" style={{ width: `${biggest > 0 ? (Number(r.swing) / biggest) * 100 : 0}%` }} title={money(r.swing)} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
