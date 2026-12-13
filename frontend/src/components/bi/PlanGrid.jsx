/** «شبكة افتراضين» — two different assumptions each moved −2…+2 steps (25 runs), one metric in the cells. The base
 *  cell is outlined; cells are tinted by value (red below zero for the cash metrics). Calculated only when asked. */
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { biApi } from '../../api/client'
import { ErrorLine, errText, money, METRIC_LABELS } from './shared'

const CASH = ['net_profit', 'closing_cash', 'min_cash']

function tint(v, metric, lo, hi) {
  if (v === null || v === undefined) return undefined
  const n = Number(v)
  if (CASH.includes(metric) && n < 0) return { backgroundColor: 'rgba(220,38,38,0.15)' }
  const span = hi - lo
  return { backgroundColor: `rgba(37,99,235,${span > 0 ? (0.04 + 0.2 * ((n - lo) / span)).toFixed(3) : 0.04})` }
}

export default function PlanGrid({ id, keys, metrics }) {
  const [x, setX] = useState(keys[0].key)
  const [y, setY] = useState(keys[Math.min(1, keys.length - 1)].key)
  const [metric, setMetric] = useState(metrics[0])
  const [asked, setAsked] = useState(null)
  const q = useQuery({ queryKey: ['bi', 'plan-stress', id, 'grid', asked], enabled: asked !== null, retry: false,
    queryFn: () => biApi.planStressGrid(id, asked.x, asked.y, asked.metric).then(r => r.data) })
  const label = Object.fromEntries(keys.map(k => [k.key, k.label]))
  const m = metrics.includes(metric) ? metric : metrics[0]
  const same = asked && asked.x === x && asked.y === y && asked.metric === m
  const data = same ? q.data : undefined   // never show another selection's result
  const nums = data ? data.cells.flat().filter(v => v !== null).map(Number) : []
  const lo = Math.min(...nums), hi = Math.max(...nums)
  const sel = 'border border-gray-300 rounded-lg px-2 py-1.5 text-sm bg-white'
  const go = () => { const next = { x, y, metric: m }; if (asked && asked.x === x && asked.y === y && asked.metric === m) q.refetch(); else setAsked(next) }
  const signed = (v) => (Number(v) > 0 ? `+${v}` : v)
  return (
    <div className="space-y-2">
      <h4 className="text-sm font-semibold text-gray-700">شبكة افتراضين</h4>
      <div className="flex flex-wrap items-center gap-2">
        <label className="text-xs text-gray-500">الصفوف
          <select value={y} onChange={e => setY(e.target.value)} className={`${sel} block`}>{keys.map(k => <option key={k.key} value={k.key}>{k.label}</option>)}</select></label>
        <label className="text-xs text-gray-500">الأعمدة
          <select value={x} onChange={e => setX(e.target.value)} className={`${sel} block`}>{keys.map(k => <option key={k.key} value={k.key}>{k.label}</option>)}</select></label>
        <label className="text-xs text-gray-500">المقياس
          <select value={m} onChange={e => setMetric(e.target.value)} className={`${sel} block`}>{metrics.map(k => <option key={k} value={k}>{METRIC_LABELS[k]}</option>)}</select></label>
        <button disabled={q.isFetching || x === y} onClick={go} className="px-3 py-1.5 text-sm rounded-lg border border-gray-300 disabled:opacity-40 self-end">احسب</button>
        {q.isFetching && same && <span className="text-sm text-gray-500 self-end">جارٍ الحساب…</span>}
      </div>
      {x === y && <div className="text-xs text-gray-500">اختر افتراضين مختلفين.</div>}
      {q.isError && same && <ErrorLine>{errText(q.error, 'تعذّر الحساب')}</ErrorLine>}
      {data && (
        <div className="overflow-x-auto bg-white rounded-xl border border-gray-200">
          <div className="px-3 pt-2 text-xs text-gray-500">{METRIC_LABELS[data.metric]} — الأعمدة: {label[data.x.key]} · الصفوف: {label[data.y.key]}</div>
          <table className="w-full text-sm">
            <thead className="bg-gray-50 text-gray-600"><tr><th className="px-3 py-2" />
              {data.x.values.map(v => <th key={v} className="px-3 py-2 tabular-nums">{signed(v)}</th>)}</tr></thead>
            <tbody>
              {data.cells.map((row, i) => (
                <tr key={data.y.values[i]} className="border-t border-gray-100">
                  <th className="px-3 py-2 bg-gray-50 text-gray-600 tabular-nums">{signed(data.y.values[i])}</th>
                  {row.map((v, j) => (
                    <td key={data.x.values[j]} style={tint(v, data.metric, lo, hi)}
                      className={`px-3 py-2 text-center tabular-nums ${i === 2 && j === 2 ? 'outline outline-2 -outline-offset-2 outline-gray-800 font-semibold' : ''}`}>{v === null ? '—' : money(v)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
