/**
 * ReferralStatsPage (/referral-stats) — referring-doctor performance from committed POS
 * sales. Read-only report: orders, net value, distinct patients, last referral per doctor.
 */
import { useEffect, useState } from 'react'
import api from '../api/client'
import { money } from '../hooks/usePosOrder'
import useSortableRows from '../hooks/useSortableRows'
import SortTh from '../components/SortTh'
import ColumnOrderReset from '../components/ColumnOrderReset'
import useColumnOrder from '../hooks/useColumnOrder'

const COLUMNS = [
  { key: 'doctor_name', type: 'text', label: 'الطبيب', td: 'font-semibold text-content', cell: r => r.doctor_name },
  { key: 'doctor_code', type: 'text', label: 'الكود', td: 'mono text-xs text-faint', cell: r => r.doctor_code || '—' },
  { key: 'orders', type: 'number', label: 'عدد الطلبات', td: 'tabnum', cell: r => r.orders },
  { key: 'total_net', type: 'number', label: 'إجمالي الصافي', td: 'tabnum', cell: r => money(r.total_net) },
  { key: 'patients', type: 'number', label: 'عدد المرضى', td: 'tabnum', cell: r => r.patients },
  { key: 'last_referral', type: 'date', label: 'آخر إحالة', td: 'text-xs text-faint',
    cell: r => (r.last_referral ? String(r.last_referral).slice(0, 10) : '—') },
]

export default function ReferralStatsPage() {
  const [data, setData] = useState(null)
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [loading, setLoading] = useState(false)

  const load = () => {
    setLoading(true)
    api.get('/pos-orders/referral-stats/', { params: { from: from || undefined, to: to || undefined } })
      .then(r => setData(r.data)).catch(() => setData({ results: [], summary: {} }))
      .finally(() => setLoading(false))
  }
  useEffect(() => { load() }, [])   // eslint-disable-line

  const rows = data?.results || []
  const { sorted, headerProps } = useSortableRows(rows, { persistKey: 'referral-stats' })
  const sum = data?.summary || {}
  const co = useColumnOrder('analytics.referral_stats', COLUMNS)

  return (
    <div className="page-body">
      <div className="mb-4">
        <h1 className="text-lg font-bold text-content">إحصاءات إحالات الأطباء</h1>
        <p className="text-xs text-faint">أداء الأطباء المُحيلين من مبيعات نقطة البيع المُرحَّلة.</p>
      </div>

      <div className="card mb-3 flex flex-wrap items-end gap-3" data-tour="analytics-referral-stats-dates">
        <label className="text-xs text-muted">من تاريخ
          <input type="date" value={from} onChange={e => setFrom(e.target.value)} className="input-field mt-0.5" /></label>
        <label className="text-xs text-muted">إلى تاريخ
          <input type="date" value={to} onChange={e => setTo(e.target.value)} className="input-field mt-0.5" /></label>
        <button onClick={load} disabled={loading} className="btn-primary" data-tour="analytics-referral-stats-apply">{loading ? '…' : 'تطبيق'}</button>
      </div>

      {/* summary */}
      <div className="grid grid-cols-3 gap-3 mb-3" data-tour="analytics-referral-stats-summary">
        <Stat label="أطباء مُحيلون" value={sum.doctors ?? '—'} />
        <Stat label="عدد الطلبات" value={sum.orders ?? '—'} />
        <Stat label="إجمالي الصافي" value={sum.total_net != null ? money(sum.total_net) : '—'} />
      </div>

      <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} className="mb-1" />
      <div className="card p-0 overflow-x-auto" data-tour="analytics-referral-stats-table">
        <table className="data-table">
          <thead><tr>
            {co.ordered.map(c => (
              <SortTh key={c.key} {...headerProps(c.key, c.type)} colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
            ))}
          </tr></thead>
          <tbody>
            {sorted.map((r, i) => (
              <tr key={i}>
                {co.ordered.map(c => <td key={c.key} className={c.td}>{c.cell(r)}</td>)}
              </tr>
            ))}
            {!rows.length && !loading && (
              <tr><td colSpan={co.ordered.length} className="text-center text-faint py-10">لا إحالات في هذه الفترة.</td></tr>)}
          </tbody>
        </table>
      </div>
    </div>
  )
}

const Stat = ({ label, value }) => (
  <div className="card">
    <div className="text-[11px] text-faint">{label}</div>
    <div className="text-xl font-bold text-content tabnum">{value}</div>
  </div>
)
