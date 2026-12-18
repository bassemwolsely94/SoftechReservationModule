/**
 * InsuranceReportsPage — «تقارير المطالبات»: dashboard + reports over every motalba whose
 * claim period overlaps the chosen dates. All numbers come from the backend
 * (apps/insurance/portfolio.py); this page only displays, sorts, orders and exports.
 */
import MultiSelectFilter from '../components/MultiSelectFilter'
import { Fragment, useState, useEffect, useMemo } from 'react'
import { useNavigate } from 'react-router-dom'
import { insuranceApi } from '../api/client'
import useBranchLabels from '../hooks/useBranchLabels'
import useSortableRows from '../hooks/useSortableRows'
import { nextSort, sortRows, ariaSortOf } from '../hooks/sortCompare'
import SortTh from '../components/SortTh'
import ColumnOrderReset from '../components/ColumnOrderReset'
import useColumnOrder from '../hooks/useColumnOrder'

const inp = 'border border-gray-300 rounded px-3 py-2 text-sm focus:outline-none focus:ring-1 focus:ring-blue-500'
const n0 = (v) => Number(v || 0).toLocaleString('en-US', { maximumFractionDigits: 0 })
const n2 = (v) => Number(v || 0).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const pct = (v) => `${Number(v || 0).toFixed(1)}%`
const STATUS = { draft: 'مسودة', ready: 'جاهزة', submitted: 'مُقدَّمة', under_review: 'قيد المراجعة',
  partially_paid: 'مدفوعة جزئياً', paid: 'مدفوعة', rejected: 'مرفوضة', cancelled: 'ملغاة' }
const TABS = [
  ['dashboard', 'لوحة المؤشرات'], ['motalbas', 'المطالبات'], ['bridge', 'جسر القيمة'], ['branches', 'الفروع'],
  ['claim_branch', 'المطالبة × الفرع'], ['sellers', 'البائعون'], ['categories', 'الفئات المالية'],
  ['moves', 'تحويلات بين المطالبات'],
]

function monthStart() { const d = new Date(); d.setMonth(d.getMonth() - 1); d.setDate(1); return d.toISOString().slice(0, 10) }
function monthEnd() { const d = new Date(); d.setDate(0); return d.toISOString().slice(0, 10) }

// a sortable table over plain rows; cols = [key, label, kind(text|int|money|pct), total?]
// gridKey: movable columns (grid wave 3) — drag a header / Alt+←→, saved per user; the totals label sits in the
// first column (in the user's order) that has no sum.
function Grid({ rows, cols, initial, tour, total = true, gridKey }) {
  const kindOf = Object.fromEntries(cols.map(([k, , kind]) => [k, kind === 'text' ? 'text' : 'number']))
  const first = initial || cols[0][0]
  const { sorted, headerProps } = useSortableRows(rows, { defaultSort: { key: first, dir: 'desc', type: kindOf[first] || 'number' } })
  const fmt = (v, kind) => kind === 'money' ? n2(v) : kind === 'int' ? n0(v) : kind === 'pct' ? pct(v) : (v ?? '—')
  const sums = cols.filter(c => c[2] === 'money' || c[2] === 'int')
  const co = useColumnOrder(gridKey, cols.map(([key]) => ({ key })))
  const byKey = Object.fromEntries(cols.map(c => [c[0], c]))
  const shown = co.ordered.map(c => byKey[c.key])
  const labelAt = shown.findIndex(c => !sums.some(s => s[0] === c[0]))
  return (
    <div className="space-y-1">
    {gridKey && <div className="text-left"><ColumnOrderReset isCustom={co.isCustom} reset={co.reset} /></div>}
    <div className="bg-white rounded-xl border border-gray-200 overflow-auto max-h-[calc(100vh-330px)]" data-tour={tour}>
      <table className="w-full text-xs">
        <thead className="bg-gray-50 text-gray-500 sticky top-0 z-10"><tr>
          {shown.map(([k, l, kind]) => (
            <SortTh key={k} {...headerProps(k, kindOf[k])}
              className={`px-2 py-2 font-semibold whitespace-nowrap ${kind === 'text' ? 'text-right' : 'text-left'}`}
              colProps={gridKey ? co.colProps(k) : undefined} dropTarget={co.dropTarget}>{l}</SortTh>
          ))}</tr></thead>
        <tbody className="divide-y divide-gray-100">
          {sorted.map((r, i) => (
            <tr key={i} className="hover:bg-gray-50">
              {shown.map(([k, , kind]) => (
                <td key={k} className={`px-2 py-1.5 whitespace-nowrap ${kind === 'text' ? 'text-right text-gray-800' : 'text-left font-mono'}`}>{fmt(r[k], kind)}</td>
              ))}
            </tr>
          ))}
          {total && rows.length > 0 && (
            <tr className="bg-green-50 font-bold">
              {shown.map(([k, , kind], i) => (
                <td key={k} className={`px-2 py-1.5 ${kind === 'text' ? 'text-right' : 'text-left font-mono'}`}>
                  {i === labelAt ? 'الإجمالى' : sums.some(s => s[0] === k) ? fmt(rows.reduce((s, r) => s + Number(r[k] || 0), 0), kind) : ''}
                </td>
              ))}
            </tr>
          )}
          {!rows.length && <tr><td colSpan={shown.length} className="px-3 py-8 text-center text-gray-400">لا بيانات.</td></tr>}
        </tbody>
      </table>
    </div>
    </div>
  )
}

// «المطالبات» grid columns: cell(m, x) and total(T) (none = part of the totals label run); x = page helpers
const MONEY_COLS = [['local_before', 'محلى'], ['imported_before', 'مستورد'], ['tarsia_before', 'ترسية'], ['gross', 'الإجمالى'],
  ['discount', 'الخصم'], ['net', 'الصافى'], ['patient_share', 'نصيب المريض'], ['cost', 'التكلفة'], ['gp', 'مجمل الربح']]
const MOTALBA_COLS = [
  { key: 'sel', pinned: true,
    head: (x, cp) => (
      <th key="sel" className="px-2 py-2" {...cp}><input type="checkbox" title="تحديد / إلغاء تحديد الكل"
        checked={x.ordered.length > 0 && x.picked.size === x.ordered.length}
        onChange={e => x.setPicked(e.target.checked ? new Set(x.ordered.map(m => m.claim_id)) : new Set())} /></th>),
    cell: (m, x) => <td className="px-2 text-center"><input type="checkbox" checked={x.picked.has(m.claim_id)} onChange={() => x.togglePick(m.claim_id)} /></td>,
    total: () => <td /> },
  { key: 'move', pinned: true, head: (x, cp) => <th key="move" className="px-2 py-2" {...cp} />,
    cell: (m, x, i) => (
      <td className="px-1 whitespace-nowrap"><button onClick={() => x.move(m.claim_id, -1)} disabled={i === 0} className="px-1 text-gray-400 disabled:opacity-20">▲</button>
        <button onClick={() => x.move(m.claim_id, 1)} disabled={i === x.ordered.length - 1} className="px-1 text-gray-400 disabled:opacity-20">▼</button></td>),
    total: () => <td /> },
  { key: 'claim_number', label: 'المطالبة',
    cell: m => <td className="px-2 py-1.5 font-mono"><a className="text-blue-700 hover:underline" href={`/insurance/claims/${m.claim_id}`}>{m.claim_number}</a></td> },
  { key: 'client', label: 'الجهة', cell: m => <td className="px-2 text-gray-800 max-w-[220px] truncate" title={m.client}>{m.client}</td> },
  { key: 'subclient', label: 'الفئة', cell: m => <td className="px-2 text-gray-600">{m.subclient}</td> },
  { key: 'period_from', label: 'الفترة', type: 'date',
    cell: m => <td className="px-2 font-mono text-gray-500 whitespace-nowrap">{m.period_from} ← {m.period_to}</td> },
  { key: 'status', label: 'الحالة', cell: m => <td className="px-2">{STATUS[m.status] || m.status}</td> },
  { key: 'rx_count', label: 'روشتات', type: 'number', cell: m => <td className="px-2 text-left font-mono">{n0(m.rx_count)}</td>,
    total: T => <td className="px-2 text-left font-mono">{n0(T.rx_count)}</td> },
  ...MONEY_COLS.map(([k, label]) => ({ key: k, label, type: 'number',
    cell: m => <td className={`px-2 text-left font-mono ${k === 'gp' ? 'text-green-700 font-semibold' : ''}`}>{n2(m[k])}</td>,
    total: T => <td className="px-2 text-left font-mono">{n2(T[k])}</td> })),
  { key: 'gp_pct', label: 'GP%', type: 'number', cell: m => <td className="px-2 text-left font-mono">{pct(m.gp_pct)}</td>,
    total: T => <td className="px-2 text-left font-mono">{pct(T.gp_pct)}</td> },
  ...[['local_gp_pct', 'محلى%'], ['imported_gp_pct', 'مستورد%'], ['tarsia_gp_pct', 'ترسية%']].map(([k, label]) => ({
    key: k, label, type: 'number', cell: m => <td className="px-2 text-left font-mono">{pct(m[k])}</td> })),
  { key: 'balance', label: 'الرصيد', type: 'number', cell: m => <td className="px-2 text-left font-mono text-amber-700">{n2(m.balance)}</td>,
    total: T => <td className="px-2 text-left font-mono">{n2(T.balance)}</td> },
]

// totals row in the user's column order: the first run of no-sum columns holds the label (one colSpan), other
// no-sum columns stay empty — the default order gives the same row as before
function motalbaTotals(cols, T) {
  const out = []
  let labelled = false
  for (let i = 0; i < cols.length; i++) {
    const c = cols[i]
    if (c.total) { out.push(<Fragment key={c.key}>{c.total(T)}</Fragment>); continue }
    if (labelled) { out.push(<td key={c.key} />); continue }
    let span = 1
    while (i + span < cols.length && !cols[i + span].total) span++
    out.push(<td key={c.key} className="px-2 py-1.5" colSpan={span}>الإجمالى ({n0(T.motalbas)} مطالبة)</td>)
    labelled = true
    i += span - 1
  }
  return out
}

function Bars({ rows, label, value, fmtV = n0 }) {
  const max = Math.max(1, ...rows.map(r => Number(r[value] || 0)))
  return (
    <div className="space-y-1">
      {rows.map((r, i) => (
        <div key={i} className="flex items-center gap-2 text-xs">
          <span className="w-40 truncate text-gray-600" title={r[label]}>{r[label]}</span>
          <div className="flex-1 bg-gray-100 rounded h-3">
            <div className="bg-blue-500 h-3 rounded" style={{ width: `${Math.max(1, (Number(r[value] || 0) / max) * 100)}%` }} />
          </div>
          <span className="w-24 text-left font-mono text-gray-700">{fmtV(r[value])}</span>
        </div>
      ))}
    </div>
  )
}

export default function InsuranceReportsPage() {
  const navigate = useNavigate()
  const bl = useBranchLabels()
  const [clients, setClients] = useState([])
  const [subs, setSubs]       = useState([])
  // الجهة / الفئة / الحالة are multi-select: nothing ticked = all
  const [f, setF] = useState({ from: monthStart(), to: monthEnd(), clients: [], subclients: [], statuses: [] })
  const [data, setData]       = useState(null)
  const [loading, setLoading] = useState(false)
  const [err, setErr]         = useState(null)
  const [tab, setTab]         = useState('dashboard')
  const [order, setOrder]     = useState([])      // custom motalba order (claim ids)
  const [groupByClient, setGroupByClient] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [picked, setPicked]   = useState(() => new Set())   // motalbas ticked for «تصدير الأصناف» (nothing pre-ticked)
  const [itemsBusy, setItemsBusy] = useState(false)

  useEffect(() => {
    Promise.all([insuranceApi.clients(), insuranceApi.subclients()]).then(([c, s]) => {
      setClients(c.data.results || c.data); setSubs(s.data.results || s.data)
    }).catch(() => {})
  }, [])
  const csv = (a) => (a.length ? a.join(',') : undefined)
  const params = () => ({ from: f.from || undefined, to: f.to || undefined, client_id: csv(f.clients),
    subclient_id: csv(f.subclients), status: csv(f.statuses) })
  const clientOpts = useMemo(() => clients.map(c => {
    const s = subs.filter(x => x.client === c.id).map(x => x.name).join('، ')
    return { code: c.id, name: s ? `${c.name} — ${s}` : c.name }
  }), [clients, subs])
  // فئات of the ticked جهات only; a ticked فئة narrows its own جهة, the other ticked جهات stay whole
  const subOpts = useMemo(() => subs.filter(s => f.clients.includes(s.client)).map(s => ({
    code: s.id, name: f.clients.length > 1 ? `${s.name} — ${clients.find(c => c.id === s.client)?.name || ''}` : s.name,
  })), [subs, clients, f.clients])
  const setClients_ = (ids) => setF(p => ({ ...p, clients: ids,
    subclients: p.subclients.filter(id => ids.includes(subs.find(s => s.id === id)?.client)) }))
  const load = () => {
    setLoading(true); setErr(null)
    insuranceApi.portfolio(params())
      .then(r => { setData(r.data); setOrd(null); setOrder(r.data.motalbas.map(m => m.claim_id)); setPicked(new Set()) })
      .catch(e => setErr(e.response?.data?.detail || 'تعذّر تحميل التقرير'))
      .finally(() => setLoading(false))
  }
  useEffect(() => { load() }, [])   // eslint-disable-line

  const ordered = useMemo(() => {
    if (!data) return []
    const pos = Object.fromEntries(order.map((id, i) => [id, i]))
    return [...data.motalbas].sort((a, b) => (pos[a.claim_id] ?? 1e9) - (pos[b.claim_id] ?? 1e9))
  }, [data, order])
  const move = (id, d) => { setOrd(null); setOrder(o => {
    const i = o.indexOf(id), j = i + d
    if (i < 0 || j < 0 || j >= o.length) return o
    const n = [...o]; [n[i], n[j]] = [n[j], n[i]]; return n
  }) }
  // header clicks and the quick buttons both re-order the motalbas (and so the export); a third click restores the server order
  const [ord, setOrd] = useState(null)
  const applyOrd = (next) => {
    setOrd(next)
    setOrder((next ? sortRows(data?.motalbas || [], next, (m, k) => m[k]) : (data?.motalbas || [])).map(m => m.claim_id))
  }
  const sortOrder = (k, dir = 'desc', type = 'text') => applyOrd({ key: k, dir, type, step: 1 })
  const orderHead = (key, type = 'text') => {
    const active = ord?.key === key
    return { active, dir: active ? ord.dir : undefined, ariaSort: ariaSortOf(active, ord?.dir), onSort: () => applyOrd(nextSort(ord, key, type)) }
  }

  const exportXlsx = async () => {
    setExporting(true)
    try {
      const { data: blob } = await insuranceApi.portfolioExport({ ...params(), order: order.join(','),
        group_by_client: groupByClient ? 1 : undefined })
      const url = URL.createObjectURL(new Blob([blob], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }))
      const a = document.createElement('a'); a.href = url; a.download = `تقارير_المطالبات_${f.from}_${f.to}.xlsx`
      document.body.appendChild(a); a.click(); document.body.removeChild(a)
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch { setErr('تعذّر التصدير') } finally { setExporting(false) }
  }

  // «أصناف المطالبات»: the ticked motalbas (in the order shown), or every listed one when none is ticked
  const exportItems = async () => {
    const ids = ordered.map(m => m.claim_id).filter(id => !picked.size || picked.has(id))
    setItemsBusy(true)
    try {
      const { data: blob } = await insuranceApi.portfolioItemsExport({ ...params(), claim_ids: ids.join(',') })
      const url = URL.createObjectURL(new Blob([blob], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }))
      const a = document.createElement('a'); a.href = url; a.download = `أصناف_المطالبات_${f.from}_${f.to}.xlsx`
      document.body.appendChild(a); a.click(); document.body.removeChild(a)
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch { setErr('تعذّر تصدير الأصناف') } finally { setItemsBusy(false) }
  }
  const togglePick = (id) => setPicked(s => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n })
  const mco = useColumnOrder('insurance.reports.motalbas', MOTALBA_COLS)
  const mx = { ordered, picked, setPicked, togglePick, move }

  const T = data?.totals || {}
  const bridgeRows = ordered.map(m => ({ claim_number: m.claim_number, client: m.client, ...Object.fromEntries(
    Object.entries(m.bridge).map(([k, v]) => [`b_${k}`, v])) }))
  const card = (label, value, sub, cls = 'text-gray-900') => (
    <div className="bg-white border border-gray-200 rounded-xl p-3">
      <div className="text-xs text-gray-500">{label}</div>
      <div className={`text-lg font-bold font-mono ${cls}`}>{value}</div>
      {sub && <div className="text-[11px] text-gray-400">{sub}</div>}
    </div>
  )

  return (
    <div className="p-6 space-y-4" dir="rtl">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <div>
          <button onClick={() => navigate('/insurance')} className="text-sm text-blue-600 hover:underline">← مطالبات التأمين</button>
          <h1 className="text-xl font-bold text-gray-800 mt-1">تقارير المطالبات</h1>
          <p className="text-xs text-gray-500">كل مطالبة تتقاطع فترتها مع التواريخ المختارة. التكلفة والبائع من سطور البيع فى سوفتك وقت البيع؛ الإيراد = صافى المطالبة + نصيب المريض. للعرض فقط.</p>
        </div>
        <button onClick={exportXlsx} disabled={!data || exporting} data-tour="insurance-reports-export"
          className="px-4 py-2 bg-green-600 text-white text-sm rounded-lg disabled:opacity-40">{exporting ? 'جارٍ التصدير…' : '📥 تصدير Excel (كل التقارير)'}</button>
      </div>

      <div className="bg-white border border-gray-200 rounded-xl p-3 flex flex-wrap items-end gap-2" data-tour="insurance-reports-filters">
        <label className="text-xs text-gray-500">من<input type="date" className={`${inp} block mt-0.5`} value={f.from} onChange={e => setF({ ...f, from: e.target.value })} /></label>
        <label className="text-xs text-gray-500">إلى<input type="date" className={`${inp} block mt-0.5`} value={f.to} onChange={e => setF({ ...f, to: e.target.value })} /></label>
        <MultiSelectFilter label="الجهة" className="w-[280px]" menuClassName="min-w-[520px]" showCode={false}
          allLabel="كل الجهات" options={clientOpts} selected={f.clients} onChange={setClients_} dataTour="insurance-reports-clients" />
        <MultiSelectFilter label="الفئة" className="w-[200px]" menuClassName="min-w-[320px]" showCode={false}
          allLabel={f.clients.length ? 'كل فئات المحدد' : 'اختر الجهة أولاً'} disabled={!f.clients.length}
          options={subOpts} selected={f.subclients} onChange={ids => setF(p => ({ ...p, subclients: ids }))} />
        <MultiSelectFilter label="الحالة" className="w-[220px]" showCode={false}
          allLabel="كل الحالات (عدا الملغاة والمرفوضة)" options={Object.entries(STATUS).map(([k, v]) => ({ code: k, name: v }))}
          selected={f.statuses} onChange={ids => setF(p => ({ ...p, statuses: ids }))} />
        <button onClick={load} disabled={loading} data-tour="insurance-reports-run" className="px-4 py-2 bg-blue-600 text-white text-sm rounded disabled:opacity-40">{loading ? 'جارٍ…' : 'عرض'}</button>
      </div>
      {err && <div className="text-sm text-red-600">{err}</div>}

      {data && (
        <>
          <div className="flex gap-1 flex-wrap border-b border-gray-200" data-tour="insurance-reports-tabs">
            {TABS.map(([k, l]) => (
              <button key={k} onClick={() => setTab(k)}
                className={`px-3 py-2 text-sm border-b-2 -mb-px ${tab === k ? 'border-blue-600 text-blue-700 font-semibold' : 'border-transparent text-gray-500 hover:text-gray-700'}`}>{l}</button>
            ))}
          </div>

          {tab === 'dashboard' && (
            <div className="space-y-4" data-tour="insurance-reports-dashboard">
              <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-6 gap-3">
                {card('المطالبات', n0(T.motalbas), `${n0(T.rx_count)} روشتة · ${n0(T.patients)} مريض`)}
                {card('صافى المطالبات', n2(T.net), `قبل الخصم ${n2(T.gross)}`)}
                {card('الإيراد (المطالبة + المريض)', n2(T.revenue), `نصيب المريض ${n2(T.patient_share)}`)}
                {card('التكلفة', n2(T.cost), 'من سوفتك وقت البيع')}
                {card('مجمل الربح', n2(T.gp), pct(T.gp_pct), 'text-green-700')}
                {card('الرصيد', n2(T.balance), `المحصل ${n2(T.collected)}`, 'text-amber-700')}
                {card('محلى (صافى)', n2(T.local_net), `ربح ${n2(T.local_gp)}`)}
                {card('مستورد (صافى)', n2(T.imported_net), `ربح ${n2(T.imported_gp)}`)}
                {card('ترسية (صافى)', n2(T.tarsia_net), `ربح ${n2(T.tarsia_gp)}`)}
                {card('زيادة القيمة من تعديلات سوفتك', n2(T.bridge_softech_edits_delta), `${n0(T.bridge_softech_edits)} إيصال`, 'text-blue-700')}
                {card('إضافات من مطالبات أخرى', n2(T.bridge_from_other_net), `${n0(T.bridge_from_other_count)} روشتة`, 'text-blue-700')}
                {card('مستبعد', n2(T.bridge_excluded_net), `${n0(T.bridge_excluded_count)} روشتة`, 'text-red-600')}
              </div>
              <div className="grid md:grid-cols-2 gap-4">
                <div className="bg-white border border-gray-200 rounded-xl p-3"><div className="text-sm font-semibold mb-2">الفروع — الصافى</div>
                  <Bars rows={data.branches.slice(0, 12).map(b => ({ ...b, label: bl(b.branch) }))} label="label" value="net" /></div>
                <div className="bg-white border border-gray-200 rounded-xl p-3"><div className="text-sm font-semibold mb-2">الفروع — نسبة مجمل الربح</div>
                  <Bars rows={data.branches.slice(0, 12).map(b => ({ ...b, label: bl(b.branch) }))} label="label" value="gp_pct" fmtV={pct} /></div>
                <div className="bg-white border border-gray-200 rounded-xl p-3"><div className="text-sm font-semibold mb-2">أكبر المطالبات — الصافى</div>
                  <Bars rows={[...data.motalbas].sort((a, b) => b.net - a.net).slice(0, 12).map(m => ({ ...m, label: `${m.claim_number} · ${m.client}` }))} label="label" value="net" /></div>
                <div className="bg-white border border-gray-200 rounded-xl p-3"><div className="text-sm font-semibold mb-2">الشهور — مجمل الربح</div>
                  <Bars rows={data.trend} label="month" value="gp" /></div>
              </div>
            </div>
          )}

          {tab === 'motalbas' && (
            <div className="space-y-2">
              <div className="flex flex-wrap items-center gap-2 text-xs" data-tour="insurance-reports-order">
                <span className="text-gray-500" title="الضغط على عنوان أى عمود فى الجدول يغيّر الترتيب ويغيّر ترتيب التصدير أيضاً">ترتيب المطالبات (يُطبَّق على التصدير — والضغط على عنوان عمود يغيّره أيضاً):</span>
                {[['period_from', 'الفترة', 'asc', 'date'], ['client', 'الجهة', 'asc'], ['net', 'الصافى', 'desc', 'number'], ['gp_pct', 'نسبة الربح', 'desc', 'number'], ['claim_number', 'الرقم', 'asc']].map(([k, l, d, t]) => (
                  <button key={k} onClick={() => sortOrder(k, d, t)} className="px-2 py-1 rounded border border-gray-300 bg-white hover:bg-gray-50">{l}</button>
                ))}
                <label className="flex items-center gap-1 mr-3"><input type="checkbox" checked={groupByClient} onChange={e => setGroupByClient(e.target.checked)} />
                  إجماليات فرعية لكل جهة فى التصدير</label>
                <button onClick={exportItems} disabled={itemsBusy || !ordered.length} data-tour="insurance-reports-items-export"
                  className="mr-auto px-3 py-1.5 rounded bg-green-600 text-white disabled:opacity-40">
                  {itemsBusy ? 'جارٍ…' : picked.size ? `📥 تصدير أصناف المحدد (${picked.size})` : `📥 تصدير أصناف كل المطالبات (${ordered.length})`}</button>
                {picked.size > 0 && <button onClick={() => setPicked(new Set())} className="px-2 py-1 rounded border border-gray-300 bg-white">إلغاء التحديد</button>}
                <ColumnOrderReset isCustom={mco.isCustom} reset={mco.reset} />
              </div>
              <div className="bg-white rounded-xl border border-gray-200 overflow-auto max-h-[calc(100vh-360px)]" data-tour="insurance-reports-motalbas">
                <table className="w-full text-xs">
                  <thead className="bg-gray-50 text-gray-500 sticky top-0"><tr>
                    {mco.ordered.map(c => c.head ? c.head(mx, mco.colProps(c.key)) : (
                      <SortTh key={c.key} {...orderHead(c.key, c.type)} className="px-2 py-2 text-right whitespace-nowrap"
                              colProps={mco.colProps(c.key)} dropTarget={mco.dropTarget}>{c.label}</SortTh>
                    ))}
                  </tr></thead>
                  <tbody className="divide-y divide-gray-100">
                    {ordered.map((m, i) => (
                      <tr key={m.claim_id} className={picked.has(m.claim_id) ? 'bg-blue-50/60' : 'hover:bg-gray-50'}>
                        {mco.ordered.map(c => <Fragment key={c.key}>{c.cell(m, mx, i)}</Fragment>)}
                      </tr>
                    ))}
                    <tr className="bg-green-50 font-bold">
                      {motalbaTotals(mco.ordered, T)}
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {tab === 'bridge' && <Grid gridKey="insurance.reports.bridge" tour="insurance-reports-bridge" rows={bridgeRows} initial="b_softech_edits_delta" cols={[
            ['claim_number', 'المطالبة', 'text'], ['client', 'الجهة', 'text'], ['b_import_net', 'قيمة الاستيراد', 'money'],
            ['b_softech_edits', 'إيصالات عُدّلت فى سوفتك', 'int'], ['b_softech_edits_delta', 'زيادة من تعديلات سوفتك', 'money'],
            ['b_catalog_delta', 'فرق تطبيق الكتالوج', 'money'], ['b_excluded_count', 'مستبعد', 'int'], ['b_excluded_net', 'قيمة المستبعد', 'money'],
            ['b_wrong_allocation', 'تخصيص خاطئ', 'int'], ['b_manual_count', 'إضافات يدوية', 'int'], ['b_manual_net', 'قيمة الإضافات', 'money'],
            ['b_from_other_count', 'من مطالبات أخرى', 'int'], ['b_from_other_net', 'قيمتها', 'money'],
            ['b_supplements_net', 'ملاحق', 'money'], ['b_other_adjustments', 'تعديلات أخرى', 'money'], ['b_final_net', 'القيمة النهائية', 'money']]} />}

          {tab === 'branches' && <Grid gridKey="insurance.reports.branches" tour="insurance-reports-branches" rows={data.branches.map(b => ({ ...b, branch_label: bl(b.branch) }))} initial="net" cols={[
            ['branch_label', 'الفرع', 'text'], ['motalbas', 'مطالبات', 'int'], ['rx', 'روشتات', 'int'], ['net', 'الصافى', 'money'],
            ['patient_share', 'نصيب المريض', 'money'], ['revenue', 'الإيراد', 'money'], ['cost', 'التكلفة', 'money'], ['gp', 'مجمل الربح', 'money'], ['gp_pct', 'GP%', 'pct']]} />}

          {tab === 'claim_branch' && <Grid gridKey="insurance.reports.claim_branch" tour="insurance-reports-claim-branch" rows={data.by_branch_claim.map(b => ({ ...b, branch_label: bl(b.branch) }))} initial="net" cols={[
            ['claim_number', 'المطالبة', 'text'], ['branch_label', 'الفرع', 'text'], ['rx', 'روشتات', 'int'], ['net', 'الصافى', 'money'],
            ['revenue', 'الإيراد', 'money'], ['cost', 'التكلفة', 'money'], ['gp', 'مجمل الربح', 'money'], ['gp_pct', 'GP%', 'pct']]} />}

          {tab === 'sellers' && <Grid gridKey="insurance.reports.sellers" tour="insurance-reports-sellers" rows={data.sellers.map(b => ({ ...b, branch_label: bl(b.branch) }))} initial="net" cols={[
            ['seller', 'البائع', 'text'], ['branch_label', 'الفرع', 'text'], ['usercode', 'كود سوفتك', 'text'], ['rx', 'روشتات', 'int'],
            ['net', 'الصافى', 'money'], ['revenue', 'الإيراد', 'money'], ['cost', 'التكلفة', 'money'], ['gp', 'مجمل الربح', 'money'], ['gp_pct', 'GP%', 'pct']]} />}

          {tab === 'categories' && <Grid gridKey="insurance.reports.categories" tour="insurance-reports-categories" rows={data.categories} initial="net" cols={[
            ['label', 'الفئة المالية', 'text'], ['gross', 'قبل الخصم', 'money'], ['net', 'الصافى', 'money'], ['cost', 'التكلفة', 'money'],
            ['gp', 'مجمل الربح', 'money'], ['gp_pct', 'GP%', 'pct']]} />}

          {tab === 'moves' && <Grid gridKey="insurance.reports.moves" tour="insurance-reports-moves" rows={data.moves.map(m => ({ ...m, from_txt: m.from_claims.join('، ') || '—', branch_label: bl(m.branch) }))}
            initial="net" cols={[['to_claim', 'أُضيفت إلى', 'text'], ['from_txt', 'من المطالبة', 'text'], ['docnumber', 'الإيصال', 'text'],
              ['branch_label', 'الفرع', 'text'], ['patient', 'المريض', 'text'], ['net', 'الصافى', 'money'], ['note', 'ملاحظة', 'text']]} />}
        </>
      )}
    </div>
  )
}
