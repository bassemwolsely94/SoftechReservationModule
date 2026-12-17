/**
 * KpiBoardPage.jsx — /kpi-board  (doc 16)
 * Daily follow-up: branch × KPI matrix (تارجت/تحقيق). The server's kpi_board.board_snapshot
 * decides every number (the Excel export writes the same snapshot): achieved runs to the last
 * FULL day of data (data_through — never a partial today), targets are the APPROVED SalesTargets
 * (inline edit, or bulk «اعتمد من سيناريو»), % is vs the target pro-rated to that same day.
 */
import { Fragment, useState, useMemo } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { kpiApi, targetsApi, forecastApi } from '../api/client'
import useAuthStore from '../store/authStore'
import DataFreshnessBar from '../components/DataFreshnessBar'

const MONTHS = ['يناير','فبراير','مارس','أبريل','مايو','يونيو','يوليو','أغسطس','سبتمبر','أكتوبر','نوفمبر','ديسمبر']
const PACE = {
  ahead:   { label: 'متقدّم',  cls: 'text-emerald-700 bg-emerald-50' },
  behind:  { label: 'متأخّر',  cls: 'text-amber-700 bg-amber-50' },
  met:     { label: 'تحقّق',   cls: 'text-emerald-700 bg-emerald-50' },
  missed:  { label: 'لم يتحقق', cls: 'text-red-700 bg-red-50' },
  pending: { label: '—',       cls: 'text-gray-400 bg-gray-50' },
}
const fmt = (n, count) => n == null ? '—'
  : Number(n).toLocaleString('en-US', { maximumFractionDigits: count ? 0 : 0 })
const pad = n => String(n).padStart(2, '0')

async function downloadExport(fetcher, filename) {
  const r = await fetcher()
  const data = r.data
  if (data instanceof Blob && data.type.includes('json')) {
    throw new Error(JSON.parse(await data.text()).detail || 'تعذّر التصدير')
  }
  const blob = data instanceof Blob ? data
    : new Blob([data], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url; a.download = filename
  document.body.appendChild(a); a.click(); a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1500)
}

function pctColor(pct) {
  if (pct == null) return 'text-gray-400'
  if (pct >= 100) return 'text-emerald-600 font-bold'
  if (pct >= 90)  return 'text-emerald-600'
  if (pct >= 75)  return 'text-amber-600'
  return 'text-red-600'
}

// Editable target <td>. Click (admin) → number input → save via onSave.
// When a scenario is selected, a «⤓» pulls just this cell's target from that model (onPull).
function TargetCell({ c, branchId, metric, isCount, canEdit, onSave, onPull, pulling, strong }) {
  const [editing, setEditing] = useState(false)
  const [val, setVal] = useState('')
  const start = () => { setVal(c.target != null ? String(c.target) : ''); setEditing(true) }
  const commit = () => {
    setEditing(false)
    const v = val.trim()
    if (v !== '' && Number(v) !== Number(c.target || 0)) {
      onSave({ target_id: c.target_id, branch_id: branchId, metric, value: Number(v) })
    }
  }
  if (editing) {
    return (
      <td className="px-1 py-2 text-center border-r border-gray-50">
        <input autoFocus type="number" value={val} onChange={e => setVal(e.target.value)}
          onBlur={commit}
          onKeyDown={e => { if (e.key === 'Enter') commit(); if (e.key === 'Escape') setEditing(false) }}
          className="w-24 text-center border border-blue-300 rounded px-1 py-0.5 tabular-nums" />
      </td>
    )
  }
  return (
    <td data-tour="analytics-kpi-board-target-cell" onClick={canEdit ? start : undefined}
        title={canEdit ? 'اضغط لتعديل الهدف' : undefined}
        className={`px-2 py-2.5 text-center tabular-nums ${strong ? 'text-gray-500' : 'text-gray-400'} ${canEdit ? 'cursor-pointer hover:bg-blue-50/60' : ''}`}>
      {fmt(c.target, isCount)}
      {canEdit && <span className="text-[8px] text-blue-300 align-top"> ✎</span>}
      {canEdit && onPull && (
        <button type="button" disabled={pulling}
          onClick={e => { e.stopPropagation(); onPull({ branch_id: branchId, metric }) }}
          title="اعتمد هذا الهدف من السيناريو المختار"
          className="align-top text-[8px] text-emerald-500 hover:text-emerald-700 disabled:opacity-40">
          {pulling ? '…' : ' ⤓'}
        </button>
      )}
    </td>
  )
}

function MetricPct({ c }) {
  const pace = PACE[c.pace] || {}
  return (
    <td data-tour="analytics-kpi-board-pct" className={`px-2 py-2.5 text-center tabular-nums ${pctColor(c.pct)}`}>
      {c.pct == null ? '—' : `${c.pct}%`}
      {c.pace && c.pace !== 'pending' && (
        <span className={`block text-[9px] rounded px-1 mt-0.5 ${pace.cls}`}>{pace.label}</span>
      )}
    </td>
  )
}

// MTD (pro-rated to the data-through date) target — read-only.
function MtdTarget({ c, isCount }) {
  return <td className="px-2 py-2.5 text-center tabular-nums text-indigo-600">{fmt(c.target_todate, isCount)}</td>
}

// The sub-headers repeated per metric. Clickable (sortable) when onSort is given.
const SUB_COLS = [['actual', 'محقق'], ['target_todate', 'حتى تاريخه'], ['target', 'تارجت الشهر'], ['pct', '% التحقيق']]
function SubHeaders({ metrics, sort, onSort }) {
  const arrow = (m, f) => (sort && sort.metric === m && sort.field === f) ? (sort.dir === 'asc' ? ' ▲' : ' ▼') : ''
  return (
    <tr className="bg-gray-50/60 text-[11px] text-gray-400">
      <th className="sticky right-0 bg-gray-50/60"></th>
      {metrics.map(m => (
        <Fragment key={m.key}>
          {SUB_COLS.map(([f, label], i) => (
            <th key={f} onClick={onSort ? () => onSort(m.key, f) : undefined}
              className={`px-2 py-1 font-medium ${i === 0 ? 'border-r border-gray-100' : ''} ${f === 'target_todate' ? 'text-indigo-500' : ''} ${onSort ? 'cursor-pointer hover:text-gray-700 select-none' : ''}`}>
              {label}{arrow(m.key, f)}
            </th>
          ))}
        </Fragment>
      ))}
    </tr>
  )
}

// The call-center crew's block: its targets are crew-scope (scope_type 'crew'), its forecast
// member key is cc.scope_key ('crew:<id>') — never a branch.
function CallCenterBlock({ cc, canEdit, onSave, onPull, pullingKey }) {
  const metrics = cc.metrics || []
  const saveCrew = p => onSave({ ...p, branch_id: undefined, crew_id: cc.crew_id })
  const pullCrew = onPull ? p => onPull({ metric: p.metric, scope_key: cc.scope_key }) : null
  return (
    <div className="bg-white rounded-2xl border border-gray-100 overflow-x-auto mt-4" data-tour="analytics-kpi-board-call-center">
      <div className="px-4 pt-3 pb-1 font-bold text-gray-800 text-sm">📞 الكول سنتر</div>
      <table className="w-full text-sm">
        <thead>
          <tr className="bg-gray-50 text-gray-600">
            <th></th>
            {metrics.map(m => (
              <th key={m.key} className="px-3 py-2 text-center font-bold border-r border-gray-100" colSpan={4}>{m.label}</th>
            ))}
          </tr>
          <SubHeaders metrics={metrics} />
        </thead>
        <tbody>
          <tr>
            <td className="sticky right-0 bg-white px-2 text-[11px] text-gray-400">الكول سنتر</td>
            {metrics.map(m => {
              const c = cc.cells[m.key] || {}
              return (
                <Fragment key={m.key}>
                  <td className="px-2 py-2.5 text-center tabular-nums text-gray-800 border-r border-gray-50">{fmt(c.actual, m.is_count)}</td>
                  <MtdTarget c={c} isCount={m.is_count} />
                  <TargetCell c={c} branchId={null} metric={m.key} isCount={m.is_count}
                    canEdit={canEdit} onSave={saveCrew} onPull={pullCrew}
                    pulling={pullingKey === `${cc.scope_key}:${m.key}`} />
                  <MetricPct c={c} />
                </Fragment>
              )
            })}
          </tr>
        </tbody>
      </table>
    </div>
  )
}

export default function KpiBoardPage() {
  const qc = useQueryClient()
  const { user } = useAuthStore()
  const canEdit = ['admin', 'supervisor', 'purchasing'].includes(user?.role)
  // no period picked yet → the server opens the month of the last full day of data
  const [picked, setPicked] = useState(null)
  const [exporting, setExporting]     = useState(false)
  const [exportErr, setExportErr]     = useState('')
  const [pullSid, setPullSid]         = useState('')
  const [msg, setMsg]                 = useState('')

  const { data, isLoading, isError } = useQuery({
    queryKey: ['kpi-board', picked?.year ?? 'default', picked?.month ?? 'default'],
    queryFn: () => kpiApi.board(picked || {}).then(r => r.data),
  })
  const year  = picked?.year  ?? data?.year  ?? new Date().getFullYear()
  const month = picked?.month ?? data?.month ?? new Date().getMonth() + 1
  const setYear  = y => setPicked({ year: y, month })
  const setMonth = m => setPicked({ year, month: m })
  const boardKey = ['kpi-board', picked?.year ?? 'default', picked?.month ?? 'default']

  const { data: scenarios = [] } = useQuery({
    queryKey: ['scenarios-for-board'],
    enabled: canEdit,
    queryFn: () => forecastApi.list().then(r => Array.isArray(r.data) ? r.data : (r.data.results || [])),
  })
  const branchScenarios = scenarios.filter(s => s.scope_type === 'branch' && s.year === year && s.month === month)

  const monthStart = `${year}-${pad(month)}-01`
  const monthEnd   = `${year}-${pad(month)}-${pad(new Date(year, month, 0).getDate())}`

  const saveTarget = useMutation({
    mutationFn: ({ target_id, branch_id, crew_id, metric, value }) => target_id
      ? targetsApi.update(target_id, { target_value: value })
      : targetsApi.create({ ...(crew_id ? { scope_type: 'crew', crew: crew_id } : { scope_type: 'branch', branch: branch_id }), metric,
          period_start: monthStart, period_end: monthEnd, target_value: value,
          label: `${MONTHS[month - 1]} ${year}` }),
    onSuccess: () => { setMsg('تم حفظ الهدف'); qc.invalidateQueries({ queryKey: boardKey }) },
    onError: () => setMsg('تعذّر حفظ الهدف'),
  })
  const pull = useMutation({
    mutationFn: (sid) => forecastApi.commit(sid),
    onSuccess: (r) => { setMsg(`تم اعتماد الأهداف من السيناريو (${r?.data?.targets_committed ?? ''})`); qc.invalidateQueries({ queryKey: boardKey }) },
    onError: () => setMsg('تعذّر الاعتماد من السيناريو'),
  })
  // per-cell pull: set ONE target from the selected scenario's forecast for that branch×metric
  const [pullingKey, setPullingKey] = useState('')
  const pullCell = useMutation({
    mutationFn: ({ branch_id, scope_key, metric }) => forecastApi.commitCell(pullSid,
      scope_key ? { scope_key, metric } : { branch_id, metric }),
    onMutate: ({ branch_id, scope_key, metric }) => setPullingKey(`${scope_key || branch_id}:${metric}`),
    onSuccess: () => { setMsg('تم اعتماد هذا الهدف من النموذج'); qc.invalidateQueries({ queryKey: boardKey }) },
    onError: (e) => setMsg(e?.response?.data?.detail || 'تعذّر اعتماد الهدف من النموذج'),
    onSettled: () => setPullingKey(''),
  })
  const onPull = pullSid ? (p) => pullCell.mutate(p) : null

  async function handleExport() {
    setExporting(true); setExportErr('')
    try {
      // the file is the same snapshot as the screen; its name carries the data-through day
      await downloadExport(() => kpiApi.exportSheet({ year, month }),
        `kpi_target_${year}_${pad(month)}${data?.data_through ? `_thru_${data.data_through}` : ''}.xlsx`)
    } catch (e) { setExportErr(e?.message || 'تعذّر إنشاء ملف الإكسل') } finally { setExporting(false) }
  }

  const metrics = data?.metrics || []
  const onSave = (p) => saveTarget.mutate(p)

  // sortable grid — click a sub-header to sort branches by that metric's column
  // (unsorted = the owner's branch display order, the same order as the Excel file)
  const [sort, setSort] = useState(null)
  const onSort = (metric, field) => setSort(s =>
    (s && s.metric === metric && s.field === field)
      ? (s.dir === 'desc' ? { metric, field, dir: 'asc' } : null)
      : { metric, field, dir: 'desc' })
  const sortedBranches = useMemo(() => {
    const arr = [...(data?.branches || [])]
    if (sort) arr.sort((a, b) => {
      const av = Number(a.cells[sort.metric]?.[sort.field] ?? 0)
      const bv = Number(b.cells[sort.metric]?.[sort.field] ?? 0)
      return sort.dir === 'asc' ? av - bv : bv - av
    })
    return arr
  }, [data, sort])

  return (
    <div className="p-6 max-w-[1400px] mx-auto" dir="rtl">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-2">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">📊 لوحة مؤشرات الفروع</h1>
          <p className="text-sm text-gray-500 mt-0.5">المتابعة اليومية — {MONTHS[month - 1]} {year}
            {data?.data_through && <> · <b className="text-gray-700" data-tour="analytics-kpi-board-through">البيانات حتى {data.data_through}</b> · الأهداف المعتمدة</>}
          </p>
        </div>
        <div className="flex items-center gap-2 flex-wrap" data-tour="analytics-kpi-board-period">
          <select className="input-field !w-auto" value={month} onChange={e => setMonth(+e.target.value)}>
            {MONTHS.map((m, i) => <option key={i} value={i + 1}>{m}</option>)}
          </select>
          <select className="input-field !w-auto" value={year} onChange={e => setYear(+e.target.value)}>
            {[year + 1, year, year - 1, year - 2].map(y => <option key={y} value={y}>{y}</option>)}
          </select>
          {canEdit && (
            <>
              <span className="w-px h-6 bg-gray-200 mx-1" />
              <select data-tour="analytics-kpi-board-scenario" className="input-field !w-auto" value={pullSid} onChange={e => setPullSid(e.target.value)}
                      title="اعتمد الأهداف من سيناريو تنبؤ">
                <option value="">اعتمد من سيناريو…</option>
                {branchScenarios.map(s => <option key={s.id} value={s.id}>{s.name} ({s.model_label || s.model})</option>)}
              </select>
              <button data-tour="analytics-kpi-board-approve" onClick={() => pullSid && pull.mutate(pullSid)} disabled={!pullSid || pull.isPending}
                      className="text-sm px-3 py-2 rounded-lg bg-emerald-600 text-white hover:bg-emerald-700 disabled:opacity-40">
                {pull.isPending ? '…' : 'اعتماد'}
              </button>
            </>
          )}
          <span className="w-px h-6 bg-gray-200 mx-1" />
          <button data-tour="analytics-kpi-board-export" onClick={handleExport} disabled={exporting}
                  title="نفس أرقام الشاشة: الأهداف المعتمدة والبيانات حتى آخر يوم مكتمل"
                  className="btn-primary !py-2 whitespace-nowrap disabled:opacity-60">
            {exporting ? '… جارٍ' : '⬇️ تصدير إكسل'}
          </button>
        </div>
      </div>

      {/* data freshness + sync (like التقارير السردية) */}
      {data && (
        <div data-tour="analytics-kpi-board-freshness">
        <DataFreshnessBar dataThrough={data.data_through} expectedThrough={data.expected_through}
          rebuildPending={data.rebuild_pending} daysElapsed={data.days_elapsed}
          daysTotal={data.days_total} canEdit={canEdit} invalidateKeys={[boardKey]} />
        </div>
      )}
      <p className="text-[11px] text-gray-400 mb-2">
        الترتيب: محقق · حتى تاريخه (الهدف المعتمد محسوباً حتى آخر يوم مكتمل) · تارجت الشهر (الهدف المعتمد كاملاً) · % التحقيق (= المحقق ÷ حتى تاريخه). كل الأرقام حتى نهاية آخر يوم مكتمل — اليوم الجارى لا يدخل — وملف الإكسل بنفس الأرقام.
      </p>
      {msg && <div className="mb-2 text-sm text-emerald-700 bg-emerald-50 rounded-lg px-3 py-1.5">{msg}</div>}
      {exportErr && <div className="mb-3 text-sm text-red-600 bg-red-50 rounded-lg px-3 py-2">{exportErr}</div>}

      {isLoading ? (
        <div className="text-center py-16 text-gray-400">جارٍ التحميل…</div>
      ) : isError ? (
        <div className="text-center py-16 text-red-400">تعذّر تحميل اللوحة</div>
      ) : !data?.has_data ? (
        <div className="text-center py-16 text-gray-400">
          لا توجد بيانات محسوبة لهذا الشهر.
          <div className="text-xs mt-2 text-gray-400">شغّل <code>build_kpi_rollups --year {year} --month {month}</code></div>
        </div>
      ) : (
        <div className="bg-white rounded-2xl border border-gray-100 overflow-x-auto" data-tour="analytics-kpi-board-table">
          <table className="w-full text-sm">
            <thead>
              <tr className="bg-gray-50 text-gray-600">
                <th className="text-right font-bold px-4 py-3 sticky right-0 bg-gray-50">الفرع</th>
                {metrics.map(m => (
                  <th key={m.key} className="px-3 py-3 text-center font-bold border-r border-gray-100" colSpan={4}>{m.label}</th>
                ))}
              </tr>
              <SubHeaders metrics={metrics} sort={sort} onSort={onSort} />
            </thead>
            <tbody>
              {sortedBranches.map(b => (
                <tr key={b.branch_id} className="border-t border-gray-50 hover:bg-gray-50/40">
                  <td className="px-4 py-2.5 sticky right-0 bg-white">
                    <div className="font-bold text-gray-800">{b.name}</div>
                    <div className="text-[11px] text-gray-400">{b.code}</div>
                  </td>
                  {metrics.map(m => {
                    const c = b.cells[m.key] || {}
                    return (
                      <Fragment key={m.key}>
                        <td className="px-2 py-2.5 text-center tabular-nums text-gray-800 border-r border-gray-50">{fmt(c.actual, m.is_count)}</td>
                        <MtdTarget c={c} isCount={m.is_count} />
                        <TargetCell c={c} branchId={b.branch_id} metric={m.key} isCount={m.is_count}
                          canEdit={canEdit} onSave={onSave} onPull={onPull}
                          pulling={pullingKey === `${b.branch_id}:${m.key}`} />
                        <MetricPct c={c} />
                      </Fragment>
                    )
                  })}
                </tr>
              ))}
              {/* Chain totals (read-only sum) */}
              <tr className="border-t-2 border-gray-200 bg-gray-50 font-bold" data-tour="analytics-kpi-board-totals">
                <td className="px-4 py-3 sticky right-0 bg-gray-50 text-gray-900">إجمالى الفروع</td>
                {metrics.map(m => {
                  const c = data.totals[m.key] || {}
                  return (
                    <Fragment key={m.key}>
                      <td className="px-2 py-3 text-center tabular-nums text-gray-900 border-r border-gray-100">{fmt(c.actual, m.is_count)}</td>
                      <td className="px-2 py-3 text-center tabular-nums text-indigo-600">{fmt(c.target_todate, m.is_count)}</td>
                      <td className="px-2 py-3 text-center tabular-nums text-gray-500 border-r border-gray-50">{fmt(c.target, m.is_count)}</td>
                      <MetricPct c={c} />
                    </Fragment>
                  )
                })}
              </tr>
            </tbody>
          </table>
        </div>
      )}

      {data?.call_center && <CallCenterBlock cc={data.call_center} canEdit={canEdit} onSave={onSave}
        onPull={onPull} pullingKey={pullingKey} />}

      <p className="text-[11px] text-gray-400 mt-3" data-tour="analytics-kpi-board-legend">
        القيم المالية بالجنيه · «محقق» من فواتير SOFTECH (صافى بعد المرتجعات) · «تارجت» قابل للتعديل (اضغط على الخلية){canEdit ? '' : ' — للمصرّح لهم'} أو «اعتمد من سيناريو» (كامل)، أو «⤓» لاعتماد خلية واحدة من النموذج المختار.
        تُدار الأهداف أيضاً من <a href="/targets" className="text-blue-500 hover:underline">الأهداف البيعية</a>.
      </p>
    </div>
  )
}
