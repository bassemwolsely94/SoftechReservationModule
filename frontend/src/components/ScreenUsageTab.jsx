/**
 * ScreenUsageTab — /audit → «استخدام الشاشات» (P-57).
 *
 * Screens / modules over the last N days, screens nobody opened in 60 days (from the
 * menu's own routes), and — admin / HR only, enforced by the server — per staff
 * member. Usage alone is never a performance verdict: read it next to the outcome
 * KPIs (identified sales, refills, QA score).
 */
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { auditApi } from '../api/client'
import { NAV_GROUPS } from './Layout'
import useSortableRows from '../hooks/useSortableRows'
import SortTh from './SortTh'
import useColumnOrder from '../hooks/useColumnOrder'
import ColumnOrderReset from './ColumnOrderReset'

const KNOWN_ROUTES = [...new Set(NAV_GROUPS.flatMap(g => (g.items || []).map(i => i.to)))]
const VIEWS = [['screens', 'الشاشات'], ['modules', 'الأقسام'], ['staff', 'الموظفين']]

const C = 'p-2 text-center'
const num = (key, label) => ({ key, label, type: 'number', td: C, cell: r => r[key] })
const USAGE_COLUMNS = {
  screens: [
    { key: 'route', label: 'الشاشة', type: 'text', th: 'p-2 text-right', td: 'p-2 font-mono text-xs', dir: 'ltr', cell: r => r.route },
    num('visits', 'مرات الفتح'), num('users', 'عدد المستخدمين'),
  ],
  modules: [
    { key: 'module', label: 'القسم', type: 'text', th: 'p-2 text-right', td: 'p-2 font-mono text-xs', dir: 'ltr', cell: r => `/${r.module}` },
    num('weekly_active_users', 'مستخدمون هذا الأسبوع'), num('visits', 'مرات الفتح'),
  ],
  staff: [
    { key: 'name', label: 'الموظف', type: 'text', th: 'p-2 text-right', td: 'p-2', cell: r => r.name },
    { ...num('role', 'الدور'), type: 'text' }, { ...num('branch', 'الفرع'), type: 'text' },
    num('visits', 'مرات الفتح'), num('screens', 'شاشات مختلفة'),
    { key: 'last_at', label: 'آخر استخدام', type: 'date', td: 'p-2 text-center text-xs',
      cell: r => (r.last_at ? new Date(r.last_at).toLocaleDateString('en-GB') : '—') },
  ],
}

// One component per view (keyed) so the chosen sort never leaks to a view with other columns;
// each view keeps its own column order too.
function UsageTable({ view, rows }) {
  const { sorted, headerProps } = useSortableRows(rows, {
    getValue: (r, k) => (k === 'last_at' ? r.last_at : r[k]),
  })
  const co = useColumnOrder(`admin.screen_usage.${view}`, USAGE_COLUMNS[view] || [])
  return (
    <>
      {co.isCustom && <div className="px-2 pt-1 text-left"><ColumnOrderReset isCustom={co.isCustom} reset={co.reset} /></div>}
      <table className="w-full text-sm">
        <thead className="bg-gray-50 text-gray-500 text-xs">
          <tr>
            {co.ordered.map(c => (
              <SortTh key={c.key} {...headerProps(c.key, c.type)} className={c.th || 'p-2'}
                      colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
            ))}
          </tr>
        </thead>
        <tbody>
          {sorted.map((r, i) => (
            <tr key={i} className="border-t border-gray-100">
              {co.ordered.map(c => <td key={c.key} className={c.td} dir={c.dir}>{c.cell(r)}</td>)}
            </tr>
          ))}
          {!rows.length && <tr><td colSpan={6} className="p-4 text-center text-gray-400">لا يوجد استخدام مسجّل في الفترة دي</td></tr>}
        </tbody>
      </table>
    </>
  )
}

export default function ScreenUsageTab() {
  const [view, setView] = useState('screens')
  const [days, setDays] = useState(28)
  const { data, error, isLoading } = useQuery({
    queryKey: ['screen-usage', view, days],
    queryFn: () => auditApi.usage({ view, days, ...(view === 'screens' ? { known: KNOWN_ROUTES.join(',') } : {}) })
      .then(r => r.data),
    retry: false,
  })
  const denied = error?.response?.status === 403
  const rows = data?.rows || []

  return (
    <div className="space-y-4" data-tour="admin-audit-usage">
      <div className="flex flex-wrap items-center gap-2">
        {VIEWS.map(([k, label]) => (
          <button key={k} onClick={() => setView(k)}
            className={`px-3 py-1.5 rounded-lg text-sm border ${view === k ? 'bg-brand-600 text-white border-brand-600' : 'bg-white text-gray-600 border-gray-200'}`}>
            {label}
          </button>
        ))}
        <select value={days} onChange={e => setDays(Number(e.target.value))}
          className="mr-auto text-sm border border-gray-200 rounded-lg px-2 py-1.5 bg-white">
          {[7, 28, 90].map(d => <option key={d} value={d}>آخر {d} يوم</option>)}
        </select>
      </div>

      <p className="text-xs text-gray-500">
        الاستخدام وحده مش حكم على أداء حد — اقراه جنب نتائج الشغل (البيع المعرّف، المتابعات، تقييم الجودة).
      </p>

      {denied && <div className="text-sm text-amber-700 bg-amber-50 border border-amber-200 rounded-lg p-3">
        {view === 'staff' ? 'التقرير الفردي للإدارة والموارد البشرية فقط.' : 'ليس لديك صلاحية لهذا التقرير.'}
      </div>}
      {isLoading && <div className="text-sm text-gray-400">جارٍ التحميل…</div>}

      {!denied && !isLoading && (
        <div className="bg-white rounded-xl border border-gray-200 overflow-x-auto">
          <UsageTable key={view} view={view} rows={rows} />
        </div>
      )}

      {view === 'screens' && data?.zero_use?.length > 0 && (
        <div className="bg-white rounded-xl border border-gray-200 p-3" data-tour="admin-audit-usage-zero">
          <div className="text-sm font-bold text-gray-700 mb-2">شاشات محدش فتحها من ٦٠ يوم ({data.zero_use.length})</div>
          <div className="flex flex-wrap gap-1.5">
            {data.zero_use.map(r => <span key={r} dir="ltr" className="font-mono text-xs bg-gray-100 rounded px-2 py-0.5">{r}</span>)}
          </div>
        </div>
      )}
    </div>
  )
}
