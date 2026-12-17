/** «ما الذي يحرّك النتيجة أكثر» — one assumption at a time moved down and up by its step, ranked by the larger
 *  change in the chosen metric. Calculated only when asked (it takes a few seconds on a big plan). */
import { Fragment, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { biApi } from '../../api/client'
import SortTh from '../SortTh'
import ColumnOrderReset from '../ColumnOrderReset'
import useColumnOrder from '../../hooks/useColumnOrder'
import useSortableRows from '../../hooks/useSortableRows'
import { ErrorLine, errText, money, METRIC_LABELS } from './shared'

const cell = (v) => (v === null || v === undefined ? '—' : money(v))

// grid bi.plan.sweep: the server's ranking is the default row order; each user may drag their own column order
const COLUMNS = [
  { key: 'key', label: 'الافتراض', sort: 'text', cell: (r, x) => <td className="px-3 py-2">{x.label[r.key] || r.key}</td> },
  { key: 'step', label: 'الخطوة', sort: 'number', cell: r => <td className="px-3 py-2 tabular-nums">{r.step}</td> },
  { key: 'down', label: 'عند الخفض', sort: 'number', cell: r => <td className="px-3 py-2 tabular-nums">{cell(r.down)}</td> },
  { key: 'up', label: 'عند الرفع', sort: 'number', cell: r => <td className="px-3 py-2 tabular-nums">{cell(r.up)}</td> },
  { key: 'swing', label: 'الأثر', sort: 'number', cell: (r, x) => (
    <td className="px-3 py-2 w-48"><div className="h-2 rounded bg-brand-500" style={{ width: `${x.biggest > 0 ? (Number(r.swing) / x.biggest) * 100 : 0}%` }} title={money(r.swing)} /></td>) },
]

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
  const co = useColumnOrder('bi.plan.sweep', COLUMNS)
  const grid = useSortableRows(data?.rows || [], { getValue: (r, k) => (k === 'key' ? label[r.key] || r.key : r[k]) })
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
          <div className="px-3 pt-2 text-xs text-gray-500 flex flex-wrap items-center gap-3">
            <span>{METRIC_LABELS[data.metric]} في الأساس: {cell(data.base)}</span>
            <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} className="ms-auto" />
          </div>
          <table className="w-full text-sm">
            <thead className="bg-gray-50 text-gray-600"><tr>
              {co.ordered.map(c => (
                <SortTh key={c.key} {...grid.headerProps(c.key, c.sort)} className="px-3 py-2 text-start font-semibold"
                  colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
              ))}</tr></thead>
            <tbody>
              {grid.sorted.map(r => (
                <tr key={r.key} className="border-t border-gray-100">
                  {co.ordered.map(c => <Fragment key={c.key}>{c.cell(r, { label, biggest })}</Fragment>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
