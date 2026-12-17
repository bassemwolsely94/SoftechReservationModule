/**
 * «💰 استثناءات الأسبوع» (C32) — the same top-10 list the Sunday digest sends: the biggest open items
 * by EGP across the engines (supplier returns, dead stock, stock audit, A/P exceptions, receipt check),
 * who acts and a link to the screen that acts on it. The server ranks and dedupes; this only shows it.
 * Company-level: the API answers 403 to a branch-bound user.
 */
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { insightsApi } from '../api/client'
import SortTh from './SortTh'
import ColumnOrderReset from './ColumnOrderReset'
import useSortableRows from '../hooks/useSortableRows'
import useColumnOrder from '../hooks/useColumnOrder'

const egp = (v) => Math.round(Number(v) || 0).toLocaleString('en-US')

const COLUMNS = [
  { key: 'rank', label: '#', type: 'number', td: 'px-3 py-2 tabular-nums text-gray-400', cell: r => r.rank },
  { key: 'title', label: 'البند', td: 'px-3 py-2 text-gray-800', cell: r => r.title },
  { key: 'egp', label: 'القيمة (ج)', type: 'number', td: 'px-3 py-2 tabular-nums font-semibold', cell: r => egp(r.egp) },
  { key: 'branch_name', label: 'الفرع', td: 'px-3 py-2 text-gray-600', cell: r => r.branch_name || '—' },
  { key: 'source_label', label: 'المصدر', td: 'px-3 py-2 text-gray-600', cell: r => (<>
    {r.source_label}
    {r.sources?.length > 1 && (
      <div className="text-[11px] text-gray-400">
        يظهر أيضًا في: {r.sources.slice(1).map(s => `${s.label} (${egp(s.egp)} ج)`).join('، ')}
      </div>
    )}
  </>) },
  { key: 'owner_label', label: 'يتصرّف', td: 'px-3 py-2 text-gray-600', cell: r => r.owner_label },
  { key: 'since', label: 'منذ', type: 'date', td: 'px-3 py-2 tabular-nums text-gray-500', cell: r => r.since || '—' },
  { key: 'open', label: 'افتح', pinned: true, td: 'px-3 py-2 whitespace-nowrap', cell: r => (r.sources || [r]).map(s => (
    <Link key={s.source} to={s.link} className="text-xs text-brand-600 hover:underline ml-2">{s.label || r.source_label} ←</Link>
  )) },
]

export default function HqExceptionsTab() {
  const qc = useQueryClient()
  const [refreshing, setRefreshing] = useState(false)
  const { data, isLoading, error } = useQuery({
    queryKey: ['hq-exceptions'],
    queryFn: () => insightsApi.exceptions().then(r => r.data),
    retry: false,
  })
  const { sorted, headerProps } = useSortableRows(data?.items || [], { persistKey: 'hq-exceptions' })
  const co = useColumnOrder('insights.hq_exceptions', COLUMNS)

  const refresh = async () => {
    setRefreshing(true)
    try {
      const r = await insightsApi.exceptions({ refresh: 1 })
      qc.setQueryData(['hq-exceptions'], r.data)
    } finally { setRefreshing(false) }
  }

  if (error?.response?.status === 403) {
    return <div className="text-sm text-gray-500 py-16 text-center border border-dashed border-gray-200 rounded-2xl">
      استثناءات الأسبوع لمستخدمي كل الفروع (الإدارة والمركز الرئيسي) فقط.</div>
  }
  if (isLoading) return <div className="text-gray-400 text-sm py-8 text-center">جارٍ التحميل…</div>
  if (error) return <div className="text-sm text-red-600 py-8 text-center">تعذّر تحميل القائمة.</div>

  const total = (data?.items || []).reduce((s, r) => s + r.egp, 0)
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2" data-tour="analytics-insights-exceptions-totals">
        {Object.entries(data?.totals || {}).map(([k, t]) => (
          <Link key={k} to={t.link} className="text-xs rounded-lg border border-gray-200 bg-white px-3 py-1.5 hover:border-gray-300">
            {t.label}: <b className="tabular-nums">{egp(t.egp)} ج</b> <span className="text-gray-400">({t.count})</span>
          </Link>
        ))}
        <button onClick={refresh} disabled={refreshing} data-tour="analytics-insights-exceptions-refresh"
          className="mr-auto text-xs px-3 py-1.5 rounded-lg border border-gray-200 bg-white hover:bg-gray-50 disabled:opacity-50">
          {refreshing ? 'جارٍ التحديث…' : '🔄 تحديث'}
        </button>
        <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
      </div>
      {data?.errors?.length > 0 && (
        <div className="text-xs rounded-lg px-3 py-2 bg-amber-50 text-amber-800 border border-amber-200">
          ⚠️ لم يُقرأ: {data.errors.map(s => data.totals?.[s]?.label || s).join('، ')} — القائمة بدونها.
        </div>
      )}
      {sorted.length === 0 ? (
        <div className="text-gray-400 text-sm py-16 text-center border border-dashed border-gray-200 rounded-2xl">لا توجد استثناءات مفتوحة بقيمة.</div>
      ) : (
        <div className="overflow-x-auto bg-white border border-gray-100 rounded-xl" data-tour="analytics-insights-exceptions-list">
          <table className="w-full text-sm">
            <thead className="bg-gray-50 text-xs text-gray-500">
              <tr>
                {co.ordered.map(c => (
                  <SortTh key={c.key} {...(c.pinned ? {} : headerProps(c.key, c.type))} colProps={co.colProps(c.key)} dropTarget={co.dropTarget}
                    className="px-3 py-2 text-right">{c.label}</SortTh>))}
              </tr>
            </thead>
            <tbody>
              {sorted.map(r => (
                <tr key={r.key} className="border-t border-gray-100">
                  {co.ordered.map(c => <td key={c.key} className={c.td}>{c.cell(r)}</td>)}
                </tr>
              ))}
              <tr className="border-t border-gray-200 bg-gray-50 text-xs">
                {co.ordered.map(c => (c.key === 'title'
                  ? <td key={c.key} className="px-3 py-2 font-semibold text-gray-600">الإجمالي</td>
                  : c.key === 'egp'
                    ? <td key={c.key} className="px-3 py-2 tabular-nums font-bold">{egp(total)}</td>
                    : <td key={c.key} />))}
              </tr>
            </tbody>
          </table>
        </div>
      )}
      <p className="text-[11px] text-gray-400">قائمة {data?.as_of} — تُرسَل كل أحد كإشعار للإدارة. لا شيء يُحسب هنا: كل سطر من مخرجات الشاشة المرتبطة به.</p>
    </div>
  )
}
