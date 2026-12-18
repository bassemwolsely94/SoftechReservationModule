/**
 * InsuranceClaimsPage.jsx
 * مطالبات التأمين — Insurance Claims list
 *
 * Features:
 *   - Advanced filters: client, subclient, date range, status, year
 *   - Multi-select rows with bulk actions
 *   - "Discover from Softech" panel: query Softech by date range → pick & import
 *   - Quick status badge + print button per row
 */
import { Fragment, useState, useEffect, useCallback, useMemo, useRef } from 'react'
import useSortableRows from '../hooks/useSortableRows'
import SortTh from '../components/SortTh'
import ColumnOrderReset from '../components/ColumnOrderReset'
import useColumnOrder from '../hooks/useColumnOrder'
import { useNavigate } from 'react-router-dom'
import { insuranceApi } from '../api/client'
import DataFreshnessBar from '../components/DataFreshnessBar'
import MultiSelectFilter from '../components/MultiSelectFilter'
import InsuranceReceiptResults from '../components/InsuranceReceiptResults'
import { wildcardMatch } from '../utils/wildcard'
import { fa } from '../utils/flowArrow'
import { useToast } from '../components/ui'
import { useConfirm } from '../components/InlineConfirm'
import useRowSelection from '../hooks/useRowSelection'
import useActedRows from '../hooks/useActedRows'
import SelectAllBox from '../components/SelectAllBox'
import SelectionBar from '../components/SelectionBar'
import BulkResultNote from '../components/BulkResultNote'
import { runEach } from '../utils/bulkRun'
import { settleBulk } from '../utils/bulkSettle'

// stable keys for the selection / acted hooks
const claimKey = c => c.id
const discoverKey = r => `${r.subclient_id}__${r.motalbano}`

// ── Helpers ────────────────────────────────────────────────────────────────────
const fmt = (n) => Number(n || 0).toLocaleString('en-US', { minimumFractionDigits: 2 })
const fmtPlain = (n) => Number(n || 0).toLocaleString('en-US', { minimumFractionDigits: 2 })

const STATUS_CFG = {
  draft:          { label: 'مسودة',          color: 'bg-gray-100 text-gray-600' },
  ready:          { label: 'جاهزة للطباعة',  color: 'bg-blue-100 text-blue-700' },
  submitted:      { label: 'مُقدَّمة',       color: 'bg-amber-100 text-amber-700' },
  under_review:   { label: 'قيد المراجعة',  color: 'bg-purple-100 text-purple-700' },
  partially_paid: { label: 'مدفوعة جزئياً', color: 'bg-teal-100 text-teal-700' },
  paid:           { label: 'مدفوعة',         color: 'bg-green-100 text-green-700' },
  rejected:       { label: 'مرفوضة',         color: 'bg-red-100 text-red-600' },
  cancelled:      { label: 'ملغاة',           color: 'bg-gray-100 text-gray-400' },
}

function StatusBadge({ status }) {
  const cfg = STATUS_CFG[status] || { label: status, color: 'bg-gray-100 text-gray-500' }
  return (
    <span className={`text-xs px-2 py-0.5 rounded-full font-medium whitespace-nowrap ${cfg.color}`}>
      {cfg.label}
    </span>
  )
}

function Btn({ children, onClick, variant = 'primary', size = 'md', className = '', disabled, 'data-tour': dataTour }) {
  const base = 'inline-flex items-center gap-1.5 rounded font-medium transition-colors disabled:opacity-50 disabled:cursor-not-allowed'
  const sizes = { sm: 'px-2.5 py-1 text-xs', md: 'px-4 py-2 text-sm', lg: 'px-5 py-2.5 text-base' }
  const variants = {
    primary:   'bg-blue-600 text-white hover:bg-blue-700',
    secondary: 'bg-white border border-gray-300 text-gray-700 hover:bg-gray-50',
    success:   'bg-green-600 text-white hover:bg-green-700',
    danger:    'bg-red-600 text-white hover:bg-red-700',
    ghost:     'text-gray-600 hover:text-gray-900 hover:bg-gray-100',
  }
  return (
    <button onClick={onClick} disabled={disabled} data-tour={dataTour}
      className={`${base} ${sizes[size]} ${variants[variant]} ${className}`}>
      {children}
    </button>
  )
}

// ── Discover from Softech panel ────────────────────────────────────────────────
// ── Movable columns (grid wave 3): drag a header / Alt+←→; saved per user, «استعادة الترتيب» resets ──
const TH_D = 'px-3 py-2 text-xs font-semibold text-gray-500'
// Discover results: cell(r, x) — x = the row's flags (imported / configured / selected) + toggleSelect
const DISCOVER_COLS = [
  { key: 'sel', pinned: true,
    head: (x, cp) => (
      <th key="sel" className="w-8 px-2 py-2" {...cp}>
        <SelectAllBox selection={x.sel} label="تحديد الكل غير المستورد" className="rounded" />
      </th>),
    cell: (r, x) => (
      <td className="px-2 py-2 text-center">
        {x.canSelect && (() => {
          const bp = x.sel.boxProps(r)
          return <input type="checkbox" className="rounded" aria-label="تحديد" {...bp}
            onClick={e => { e.stopPropagation(); bp.onClick(e) }} />
        })()}
        {x.isImported && <span className="text-green-500 text-xs">✓</span>}
        {!x.isConfigured && !x.isImported && (
          <span className="text-amber-500 text-xs" title="عميل غير مُعدّ">!</span>
        )}
      </td>) },
  { key: 'motalbano', label: 'رقم المطالبة', type: 'number',
    cell: (r, x) => (
      <td className="px-3 py-2 font-mono text-blue-700 font-semibold">#{r.motalbano}
        {x.acted && <div className="text-[11px] font-semibold text-gray-600">✓ تم الاستيراد</div>}
        {x.failure && <div className="font-sans text-[11px] font-normal text-amber-700">{x.failure}</div>}
      </td>) },
  { key: 'client_name_short', label: 'العميل / كود', cell: (r, x) => (
    <td className="px-3 py-2">
      {x.isConfigured ? (
        <span className="font-medium text-gray-800">{r.client_name_short}</span>
      ) : (
        <div>
          {r.softech_personname
            ? <span className="font-medium text-gray-700">{r.softech_personname}</span>
            : <span className="text-amber-700">عميل غير معروف</span>}
          <span className="text-amber-600 font-mono text-xs block">كود: {r.personcode}</span>
        </div>
      )}
    </td>) },
  { key: 'subclient_name', label: 'الفئة', cell: r => (
    <td className="px-3 py-2 text-gray-600 text-xs">
      {r.subclient_name || <span className="text-amber-600">غير مُعدّ</span>}
    </td>) },
  { key: 'motfromdate', label: 'الفترة', type: 'date', cell: r => (
    <td className="px-3 py-2 text-gray-500 text-xs whitespace-nowrap">
      {r.motfromdate} {fa()} {r.mottodate}
    </td>) },
  { key: 'rxcount', label: 'الروشتات', type: 'number', cell: r => <td className="px-3 py-2 text-center">{r.rxcount}</td> },
  { key: 'docvaluetotal', label: 'الإجمالى', type: 'number', align: 'left', cell: r => (
    <td className="px-3 py-2 text-left font-mono text-gray-700 text-xs">
      {fmtPlain(r.docvaluetotal)}
    </td>) },
  { key: 'status', label: 'الحالة', cell: (r, x) => (
    <td className="px-3 py-2">
      {x.isImported ? (
        <span className="text-xs bg-green-100 text-green-700 px-2 py-0.5 rounded-full whitespace-nowrap">
          {r.existing_claim?.claim_number || 'مستوردة'}
        </span>
      ) : !x.isConfigured ? (
        <span className="text-xs bg-amber-100 text-amber-700 px-2 py-0.5 rounded-full whitespace-nowrap">
          يحتاج إعداد
        </span>
      ) : (
        <span className="text-xs bg-blue-100 text-blue-700 px-2 py-0.5 rounded-full whitespace-nowrap">
          جاهزة للاستيراد
        </span>
      )}
    </td>) },
]

// Claims list: cell(claim, x) — x = selection + row actions; checkbox first and actions last stay fixed
const CLAIM_COLS = [
  { key: 'sel', pinned: true,
    head: (x, cp) => (
      <th key="sel" className="w-8 px-3 py-3" {...cp}>
        <SelectAllBox selection={x.sel} className="rounded" />
      </th>),
    cell: (claim, x) => (
      <td className="px-3 py-2.5" onClick={e => e.stopPropagation()}>
        <input type="checkbox" className="rounded" aria-label="تحديد" {...x.sel.boxProps(claim)} />
      </td>) },
  { key: 'claim_number', label: 'رقم المطالبة', cell: (claim, x) => (
    <td className="px-3 py-2.5">
      <div className="font-mono text-xs text-blue-700 font-semibold">{claim.claim_number}</div>
      {claim.softech_motalba_no && (
        <div className="text-xs text-gray-400">سوفتك #{claim.softech_motalba_no}</div>
      )}
      {x.actedOf(claim.id) && <div className="text-[11px] font-semibold text-gray-600">🗑 تم الحذف</div>}
      {x.failures[claim.id] && <div className="text-[11px] text-amber-700">{x.failures[claim.id]}</div>}
    </td>) },
  { key: 'client_name', label: 'العميل', cell: claim => <td className="px-3 py-2.5 font-medium text-gray-800">{claim.client_name}</td> },
  { key: 'subclient_name', label: 'الفئة', cell: claim => <td className="px-3 py-2.5 text-gray-600 text-xs">{claim.subclient_name}</td> },
  { key: 'period_from', label: 'الفترة', type: 'date', cell: claim => (
    <td className="px-3 py-2.5 text-gray-500 text-xs whitespace-nowrap">
      {claim.period_from} <span className="text-gray-300 mx-0.5">—</span> {claim.period_to}
    </td>) },
  { key: 'final_rx_count', label: 'الروشتات', type: 'number', align: 'center',
    cell: claim => <td className="px-3 py-2.5 text-center text-gray-700">{claim.final_rx_count}</td> },
  { key: 'final_gross_before', label: 'الإجمالى', type: 'number', align: 'left',
    cell: claim => <td className="px-3 py-2.5 text-left font-mono text-gray-700 text-xs">{fmt(claim.final_gross_before)}</td> },
  { key: 'final_total_discount', label: 'الخصم', type: 'number', align: 'left',
    cell: claim => <td className="px-3 py-2.5 text-left font-mono text-red-600 text-xs">{fmt(claim.final_total_discount)}</td> },
  { key: 'final_net_after', label: 'الصافى', type: 'number', align: 'left',
    cell: claim => <td className="px-3 py-2.5 text-left font-mono font-semibold text-gray-900 text-xs">{fmt(claim.final_net_after)}</td> },
  { key: 'total_paid', label: 'المُحصَّل', type: 'number', align: 'left',
    cell: claim => <td className="px-3 py-2.5 text-left font-mono text-green-700 text-xs">{fmt(claim.total_paid)}</td> },
  { key: 'balance', label: 'الرصيد', type: 'number', align: 'left',
    cell: claim => <td className="px-3 py-2.5 text-left font-mono text-amber-700 text-xs">{fmt(claim.balance)}</td> },
  { key: 'status', label: 'الحالة', cell: claim => <td className="px-3 py-2.5"><StatusBadge status={claim.status} /></td> },
  { key: 'actions', pinned: true, head: (x, cp) => <th key="actions" className="px-3 py-3" {...cp}></th>,
    cell: (claim, x) => (
      <td className="px-3 py-2.5 whitespace-nowrap" onClick={e => e.stopPropagation()}>
        {x.actedOf(claim.id) ? null : <>
        <button
          onClick={() => x.navigate(`/insurance/claims/${claim.id}/print`)} data-tour="insurance-claims-row-print"
          className="text-xs text-blue-600 hover:text-blue-800 border border-blue-200 rounded px-2 py-0.5">
          طباعة
        </button>
        <button data-tour="insurance-claims-row-delete"
          onClick={() => x.deleteClaims([claim.id])} disabled={x.deleting}
          title="حذف المطالبة (الاستيراد المحلى فقط)"
          className="text-xs text-red-500 hover:text-white hover:bg-red-500 border border-red-200 rounded px-2 py-0.5 mr-1 disabled:opacity-50">
          🗑
        </button>
        </>}
      </td>) },
]
const alignCls = a => (a === 'left' ? 'text-left' : a === 'center' ? 'text-center' : 'text-right')

function DiscoverPanel({ clients, subclients, onImported, onClose }) {
  const [dateFrom, setDateFrom]     = useState('')
  const [dateTo, setDateTo]         = useState('')
  const [clientId, setClientId]     = useState('')
  const [subClientId, setSubClientId] = useState('')
  const [loading, setLoading]       = useState(false)
  const [results, setResults]       = useState(null)
  const [run, setRun]               = useState(0)          // a new search clears ticks and acted rows
  const [importing, setImporting]   = useState(false)
  const [importLog, setImportLog]   = useState([])
  const [importSummary, setImportSummary] = useState(null)
  const [failedBy, setFailedBy]     = useState({ run: 0, map: {} })
  const acted = useActedRows({ rows: results, getKey: discoverKey, resetKey: run })
  const { actedOf } = acted
  const { sorted: sortedResults, headerProps: rHead } = useSortableRows(acted.rows)
  const isSelectable = useCallback(
    r => r.status !== 'imported' && !!r.configured && !actedOf(discoverKey(r)), [actedOf])
  const sel = useRowSelection({ rows: acted.rows, visibleRows: sortedResults, getKey: discoverKey, isSelectable, resetKey: run })
  const failures = failedBy.run === run ? failedBy.map : {}
  const dco = useColumnOrder('insurance.claims.discover', DISCOVER_COLS)

  const filteredSubs = subclients.filter(sc =>
    !clientId || String(sc.client_id) === String(clientId)
  )

  const discover = async () => {
    if (!dateFrom || !dateTo) return
    setLoading(true); setResults(null); setRun(n => n + 1); setImportLog([]); setImportSummary(null)
    try {
      const params = { date_from: dateFrom, date_to: dateTo }
      if (subClientId) params.subclient_id = subClientId
      // If a specific client is chosen but not subclient, pass client filter via subclient lookup
      const { data } = await insuranceApi.discoverMotalbas(params)
      setResults(data.results || [])
    } catch (e) {
      setResults([])
    } finally {
      setLoading(false)
    }
  }

  // bulk-import answers per claim by motalbano (its results carry no subclient). They are trusted only
  // if every sent claim answers exactly once; otherwise we only know the counts.
  const importSelected = async () => {
    if (!sel.count) return
    const picked = acted.rows.filter(r => sel.selected.has(discoverKey(r)))
    const items = picked.map(r => ({ subclient_id: r.subclient_id, motalbano: r.motalbano }))
    const sentKeys = picked.map(discoverKey)

    setImporting(true); setImportLog([])
    try {
      const { data } = await insuranceApi.bulkImport(items)
      const res = data.results || []
      setImportLog(res)
      const byMot = new Map(items.map(i => [String(i.motalbano), discoverKey(i)]))
      const keyOf = r => (r.subclient_id != null ? discoverKey(r) : (byMot.size === items.length ? byMot.get(String(r.motalbano)) : undefined))
      const keys = res.map(keyOf)
      const sent = new Set(sentKeys)
      const trusted = res.length === items.length && keys.every(k => k !== undefined && sent.has(k)) && new Set(keys).size === items.length
      const okCount = res.filter(r => r.status === 'imported').length
      // Refresh discovery results to mark newly imported ones
      const imported = new Set(res.filter(r => r.status === 'imported').map(r => String(r.motalbano)))
      setResults(prev => (prev || []).map(r => (imported.has(String(r.motalbano)) ? { ...r, status: 'imported' } : r)))
      if (trusted) {
        const done = [], failed = []
        res.forEach((r, i) => {
          if (r.status === 'imported') done.push(keys[i])
          else failed.push({ id: keys[i], detail: r.error || (r.status === 'already_imported' ? 'مستوردة مسبقاً' : String(r.status)) })
        })
        setFailedBy({ run, map: settleBulk({ done, failed }, {
          selection: sel, acted, rowOf: k => picked.find(r => discoverKey(r) === k),
          doneResult: 'imported', doneRow: r => ({ ...r, status: 'imported' }),
        }) })
        setImportSummary({ ok: okCount, other: failed.length, trusted: true })
      } else {
        setFailedBy({ run, map: settleBulk({ done: [], failed: [], partial: { ok: okCount, skipped: items.length - okCount } }, { selection: sel, acted }) })
        setImportSummary({ ok: okCount, other: items.length - okCount, trusted: false })
      }
      onImported()
    } finally {
      setImporting(false)
    }
  }

  const importableCount = (results || []).filter(r => r.status === 'not_imported' && r.configured).length
  const notImportedCount = importableCount

  const inp = 'border border-gray-300 rounded px-3 py-2 text-sm w-full focus:outline-none focus:ring-2 focus:ring-blue-500'

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/40 pt-10 pb-10 overflow-auto">
      <div className="bg-white rounded-xl shadow-2xl w-full max-w-5xl mx-4 flex flex-col max-h-[88vh]" dir="rtl">
        {/* Header */}
        <div className="flex justify-between items-center px-6 py-4 border-b border-gray-200 shrink-0">
          <div>
            <h2 className="text-lg font-bold text-gray-800">استيعراض المطالبات من سوفتك</h2>
            <p className="text-xs text-gray-500 mt-0.5">اكتشاف المطالبات الجاهزة في سوفتك ضمن نطاق تاريخ معين</p>
          </div>
          <button onClick={onClose} className="text-gray-400 hover:text-gray-600 text-xl leading-none">✕</button>
        </div>

        {/* Filter bar */}
        <div className="px-6 py-4 border-b border-gray-100 bg-gray-50 shrink-0">
          <div className="flex gap-3 flex-wrap items-end">
            <div>
              <label className="text-xs text-gray-500 mb-1 block">من تاريخ الفترة *</label>
              <input type="date" className={inp} style={{width:160}} value={dateFrom}
                onChange={e => setDateFrom(e.target.value)} />
            </div>
            <div>
              <label className="text-xs text-gray-500 mb-1 block">إلى تاريخ الفترة *</label>
              <input type="date" className={inp} style={{width:160}} value={dateTo}
                onChange={e => setDateTo(e.target.value)} />
            </div>
            <div>
              <label className="text-xs text-gray-500 mb-1 block">العميل</label>
              <select className={inp} style={{width:200}} value={clientId}
                onChange={e => { setClientId(e.target.value); setSubClientId('') }}>
                <option value="">كل العملاء</option>
                {clients.map(c => <option key={c.id} value={c.id}>{c.name_short || c.name}</option>)}
              </select>
            </div>
            <div>
              <label className="text-xs text-gray-500 mb-1 block">الفئة</label>
              <select className={inp} style={{width:200}} value={subClientId}
                onChange={e => setSubClientId(e.target.value)}>
                <option value="">كل الفئات</option>
                {filteredSubs.map(sc => <option key={sc.id} value={sc.id}>{sc.name}</option>)}
              </select>
            </div>
            <Btn onClick={discover} disabled={loading || !dateFrom || !dateTo} size="md" data-tour="insurance-claims-discover-search">
              {loading ? 'جارٍ البحث...' : '🔍 بحث في سوفتك'}
            </Btn>
          </div>
        </div>

        {/* Results */}
        <div className="flex-1 overflow-y-auto px-6 py-4">
          {results === null && !loading && (
            <div className="text-center py-16 text-gray-400">
              <p className="text-4xl mb-3">🔍</p>
              <p className="text-sm">أدخل نطاق التاريخ ثم اضغط بحث لاستعراض المطالبات المتاحة</p>
            </div>
          )}

          {loading && (
            <div className="text-center py-16 text-gray-400">
              <p className="text-2xl mb-2">⏳</p>
              <p className="text-sm">جارٍ الاستعلام من سوفتك...</p>
            </div>
          )}

          {results !== null && !loading && results.length === 0 && (
            <div className="text-center py-16 text-gray-400">
              <p className="text-sm">لا توجد مطالبات في هذه الفترة</p>
            </div>
          )}

          {results !== null && !loading && results.length > 0 && (
            <>
              {/* Toolbar */}
              <div className="flex justify-between items-center mb-3">
                <div className="flex items-center gap-3">
                  <span className="text-sm text-gray-600">
                    {results.length} مطالبة
                    {notImportedCount > 0 && (
                      <span className="text-amber-600 mr-2">({notImportedCount} غير مستوردة)</span>
                    )}
                  </span>
                  {notImportedCount > 0 && (
                    <button onClick={sel.selectVisible}
                      className="text-xs text-blue-600 hover:underline">
                      {sel.headerState === 'all' ? 'إلغاء تحديد الكل' : 'تحديد الكل غير المستورد'}
                    </button>
                  )}
                  <ColumnOrderReset isCustom={dco.isCustom} reset={dco.reset} />
                </div>
              </div>

              {importSummary && (
                <div data-testid="insurance-import-counts" role="status" className="mb-2 text-xs text-gray-700">
                  استُورد {importSummary.ok}{importSummary.other > 0 && ` · لم يُستورد ${importSummary.other}${importSummary.trusted ? ' (ما زالت محددة)' : ''}`}
                </div>
              )}

              {/* Import log */}
              {importLog.length > 0 && (
                <div className="mb-3 p-3 bg-green-50 border border-green-200 rounded text-xs">
                  {importLog.map((r, i) => (
                    <div key={i} className={r.status === 'error' ? 'text-red-600' : 'text-green-700'}>
                      {r.status === 'imported'
                        ? `✓ مطالبة ${r.motalbano} ${fa()} ${r.claim_number} (${r.rx_count} روشتة)`
                        : r.status === 'already_imported'
                        ? `— مطالبة ${r.motalbano} مستوردة مسبقاً`
                        : `✗ مطالبة ${r.motalbano}: ${r.error}`}
                    </div>
                  ))}
                </div>
              )}

              {/* Unconfigured warning */}
              {results.some(r => !r.configured) && (
                <div className="mb-3 p-3 bg-amber-50 border border-amber-200 rounded text-xs text-amber-800">
                  <strong>ملاحظة:</strong> بعض المطالبات تخص عملاء لم يتم إعدادهم بعد (كود سوفتك غير مرتبط بفئة).
                  يرجى إضافة العميل والفئة من صفحة{' '}
                  <button className="underline font-medium" onClick={onClose}>إدارة العملاء والعقود</button>
                  {' '}ثم أعد البحث.
                </div>
              )}

              {/* Results table */}
              <table className="w-full text-sm">
                <thead className="bg-gray-50 border-b border-gray-200">
                  <tr>
                    {dco.ordered.map(c => c.head ? c.head({ sel }, dco.colProps(c.key)) : (
                      <SortTh key={c.key} {...rHead(c.key, c.type || 'text')} className={`${alignCls(c.align)} ${TH_D}`}
                              colProps={dco.colProps(c.key)} dropTarget={dco.dropTarget}>{c.label}</SortTh>))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {sortedResults.map(r => {
                    const key = `${r.subclient_id}__${r.motalbano}`
                    const isImported  = r.status === 'imported'
                    const isConfigured = r.configured
                    const isSelected  = sel.selected.has(key)
                    const canSelect   = isSelectable(r)
                    const isActed     = !!actedOf(key)
                    return (
                      <tr key={key}
                        className={`${isImported ? 'bg-green-50/40' : !isConfigured ? 'bg-amber-50/40 opacity-70' : 'hover:bg-blue-50/30'} ${isActed ? 'opacity-50' : ''} cursor-pointer`}
                        onClick={e => canSelect && sel.toggle(key, { shift: e.shiftKey })}>
                        {dco.ordered.map(c => (
                          <Fragment key={c.key}>{c.cell(r, { key, isImported, isConfigured, isSelected, canSelect, sel, acted: isActed, failure: isSelected ? failures[key] : undefined })}</Fragment>))}
                      </tr>
                    )
                  })}
                </tbody>
              </table>

              <SelectionBar selection={sel} testId="insurance-import-bar">
                <Btn onClick={importSelected} disabled={importing} variant="success" size="sm" data-tour="insurance-claims-discover-import">
                  {importing ? 'جارٍ الاستيراد...' : `⬇ استيراد ${sel.count} مطالبة`}
                </Btn>
              </SelectionBar>
            </>
          )}
        </div>

        {/* Footer */}
        <div className="px-6 py-3 border-t border-gray-100 bg-gray-50 shrink-0 flex justify-end">
          <Btn variant="secondary" onClick={onClose}>إغلاق</Btn>
        </div>
      </div>
    </div>
  )
}

// ── Import single motalba modal ────────────────────────────────────────────────
function ImportModal({ subclients, onClose, onCreated }) {
  const [form, setForm] = useState({
    subclient_id: '', contract_id: '', period_from: '',
    period_to: '', softech_motalba_no: '', notes: '',
  })
  const [contracts, setContracts] = useState([])
  const [motalbas, setMotalbas]   = useState([])
  const [loadingMot, setLoadingMot] = useState(false)
  const [loading, setLoading]     = useState(false)
  const [error, setError]         = useState(null)
  const set = (k, v) => setForm(p => ({ ...p, [k]: v }))

  useEffect(() => {
    if (!form.subclient_id) { setContracts([]); setMotalbas([]); return }
    insuranceApi.contracts({ subclient_id: form.subclient_id })
      .then(r => setContracts(r.data.results || r.data))
  }, [form.subclient_id])

  const loadMotalbas = () => {
    if (!form.subclient_id) return
    setLoadingMot(true)
    insuranceApi.listMotalbas(form.subclient_id)
      .then(r => { setMotalbas(Array.isArray(r.data) ? r.data : []); setLoadingMot(false) })
      .catch(() => setLoadingMot(false))
  }

  const pickMotalba = (m) => {
    set('softech_motalba_no', String(m.motalbano))
    set('period_from', m.motfromdate || form.period_from)
    set('period_to',   m.mottodate   || form.period_to)
    setMotalbas([])
  }

  const submit = async () => {
    if (!form.subclient_id) { setError('يرجى اختيار الفئة'); return }
    if (!form.softech_motalba_no && (!form.period_from || !form.period_to)) {
      setError('أدخل رقم المطالبة أو الفترة الزمنية'); return
    }
    setLoading(true); setError(null)
    try {
      const { data } = await insuranceApi.createAndImport({
        subclient_id:       Number(form.subclient_id),
        contract_id:        form.contract_id ? Number(form.contract_id) : null,
        period_from:        form.period_from || '2000-01-01',
        period_to:          form.period_to   || '2099-12-31',
        softech_motalba_no: form.softech_motalba_no,
        notes:              form.notes,
      })
      onCreated(data.claim)
    } catch (e) {
      setError(e.response?.data?.error || 'حدث خطأ')
      // The dates span several SOFTECH motalbas — show them so one is picked by number.
      if (e.response?.status === 409 && Array.isArray(e.response.data?.motalbas)) {
        setMotalbas(e.response.data.motalbas)
      }
    } finally { setLoading(false) }
  }

  const inp = 'w-full border border-gray-300 rounded px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500'
  const lbl = 'block text-xs font-medium text-gray-600 mb-1'

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40">
      <div className="bg-white rounded-xl shadow-2xl w-full max-w-xl mx-4 p-6" dir="rtl">
        <div className="flex justify-between items-center mb-5">
          <h2 className="text-lg font-bold text-gray-800">استيراد مطالبة</h2>
          <button onClick={onClose} className="text-gray-400 hover:text-gray-600 text-xl">✕</button>
        </div>
        {error && <div className="mb-4 p-3 bg-red-50 border border-red-200 text-red-700 text-sm rounded">{error}</div>}

        <div className="space-y-4">
          <div data-tour="insurance-import-client">
            <label className={lbl}>الفئة / العميل *</label>
            <select className={inp} value={form.subclient_id}
              onChange={e => { set('subclient_id', e.target.value); setMotalbas([]) }}>
              <option value="">اختر الفئة...</option>
              {subclients.map(sc => (
                <option key={sc.id} value={sc.id}>{sc.client_name} — {sc.name}</option>
              ))}
            </select>
          </div>

          {form.subclient_id && (
            <div data-tour="insurance-import-softech" className="border border-blue-200 rounded-lg p-3 bg-blue-50">
              <div className="flex justify-between items-center mb-2">
                <span className="text-xs font-semibold text-blue-800">المطالبات المتاحة في سوفتك</span>
                <Btn data-tour="insurance-claims-import-load-motalbas" onClick={loadMotalbas} disabled={loadingMot} size="sm" variant="secondary">
                  {loadingMot ? 'جارٍ التحميل...' : 'عرض المطالبات'}
                </Btn>
              </div>
              {motalbas.length > 0 && (
                <div className="max-h-44 overflow-y-auto border border-gray-200 rounded bg-white mb-2">
                  {motalbas.map(m => (
                    <button data-tour="insurance-claims-import-pick-motalba" key={m.motalbano ?? 'none'} onClick={() => m.motalbano && pickMotalba(m)}
                      disabled={!m.motalbano}
                      className={`w-full text-right px-3 py-2 text-xs hover:bg-blue-50 border-b border-gray-100 flex justify-between items-center ${
                        String(m.motalbano) === form.softech_motalba_no ? 'bg-blue-100' : ''
                      }`}>
                      <div>
                        <span className="font-mono font-bold text-blue-700 ml-2">{m.motalbano ? `#${m.motalbano}` : 'بدون رقم'}</span>
                        <span className="text-gray-500">{m.motfromdate} {fa()} {m.mottodate}</span>
                      </div>
                      <div>
                        <span className="text-gray-500 ml-2">
                          {m.rxcount} روشتة{m.in_range != null && m.in_range !== m.rxcount ? ` (الاستيراد بالتاريخ كان سيأخذ ${m.in_range} منها)` : ''}
                        </span>
                        <span className="font-mono text-gray-800">{fmtPlain(m.docvaluetotal)}</span>
                      </div>
                    </button>
                  ))}
                </div>
              )}
              <div>
                <label className={lbl}>أو أدخل رقم المطالبة يدوياً</label>
                <input className={inp} value={form.softech_motalba_no}
                  onChange={e => set('softech_motalba_no', e.target.value)}
                  placeholder="رقم المطالبة في سوفتك..." />
              </div>
            </div>
          )}

          <div data-tour="insurance-import-period" className="grid grid-cols-2 gap-3">
            <div>
              <label className={lbl}>من تاريخ</label>
              <input type="date" className={inp} value={form.period_from}
                onChange={e => set('period_from', e.target.value)} />
            </div>
            <div>
              <label className={lbl}>إلى تاريخ</label>
              <input type="date" className={inp} value={form.period_to}
                onChange={e => set('period_to', e.target.value)} />
            </div>
          </div>

          {contracts.length > 0 && (
            <div>
              <label className={lbl}>العقد (لنسب الخصم)</label>
              <select className={inp} value={form.contract_id} data-tour="insurance-claims-import-contract"
                onChange={e => set('contract_id', e.target.value)}>
                <option value="">بدون عقد محدد</option>
                {contracts.map(c => (
                  <option key={c.id} value={c.id}>
                    {c.name || `من ${c.effective_from}`} — محلى {c.local_discount_pct}% | مستورد {c.imported_discount_pct}%
                  </option>
                ))}
              </select>
            </div>
          )}

          <div>
            <label className={lbl}>ملاحظات</label>
            <textarea className={inp} rows={2} value={form.notes}
              onChange={e => set('notes', e.target.value)} />
          </div>
        </div>

        <div data-tour="insurance-import-submit" className="flex gap-3 mt-6">
          <Btn onClick={submit} disabled={loading || !form.subclient_id} className="flex-1" data-tour="insurance-claims-import-submit">
            {loading ? 'جارٍ الاستيراد...' : 'استيراد وإنشاء المطالبة'}
          </Btn>
          <Btn variant="secondary" onClick={onClose}>إلغاء</Btn>
        </div>
      </div>
    </div>
  )
}

// ── Main Page ──────────────────────────────────────────────────────────────────
export default function InsuranceClaimsPage() {
  const navigate = useNavigate()
  const toast = useToast()
  const { confirm: confirmInline, ui: confirmUi } = useConfirm()
  const [claims, setClaims]           = useState([])
  const [loading, setLoading]         = useState(true)
  const [showImport, setShowImport]   = useState(false)
  const [showDiscover, setShowDiscover] = useState(false)
  const [clients, setClients]         = useState([])
  const [subclients, setSubclients]   = useState([])
  const [deleting, setDeleting]       = useState(false)
  const [deleteResult, setDeleteResult] = useState(null)
  const [failedBy, setFailedBy]       = useState({ key: null, map: {} })
  const [syncing, setSyncing]         = useState(false)
  const [cacheStats, setCacheStats]   = useState(null)

  // ── Filters ──────────────────────────────────────────────────────────────────
  const [filters, setFilters] = useState({
    // multi-select (nothing ticked = all)
    status:       [],
    year:         [],
    client_id:    [],
    subclient_id: [],
    date_from:    '',
    date_to:      '',
    search:       '',
  })
  const setF = (k, v) => setFilters(p => ({ ...p, [k]: v }))

  // «مطالبة | روشتة»: what the search box searches. Receipt mode asks the server (every claim, active
  // or excluded, + SOFTECH motalba cache); the choice is remembered per browser.
  const [searchMode, setSearchModeState] = useState(() => {
    try { const m = localStorage.getItem('ins.claims.searchMode'); return ['receipt', 'patient'].includes(m) ? m : 'claim' } catch { return 'claim' }
  })
  const setSearchMode = (m) => {
    setSearchModeState(m)
    try { localStorage.setItem('ins.claims.searchMode', m) } catch { /* private window */ }
  }
  const [rcpt, setRcpt] = useState({ loading: false, error: '', results: null, query: '', more: false, mode: 'receipt' })
  const rcptReq = useRef(0)
  const findReceipt = useCallback(async (raw, mode) => {
    const q = (raw || '').trim()
    const req = ++rcptReq.current
    const empty = { loading: false, error: '', results: null, query: '', more: false, mode }
    if (!q) { setRcpt(empty); return }
    setRcpt({ ...empty, loading: true, query: q })
    try {
      const { data } = mode === 'patient' ? await insuranceApi.findPatientReceipts(q) : await insuranceApi.findReceipt(q)
      if (req === rcptReq.current) setRcpt({ ...empty, results: data.results || [], more: !!data.more, query: q })
    } catch (e) {
      // 404 = a backend started before this search existed (runserver --noreload) — say so plainly
      const error = e?.response?.status === 404
        ? 'السيرفر لم يُحدَّث بعد لهذا البحث — أعد تشغيل الـ backend ثم جرّب مرة أخرى'
        : (e?.response?.data?.error || 'تعذّر البحث — تأكد أن السيرفر يعمل')
      if (req === rcptReq.current) setRcpt({ ...empty, error, query: q })
    }
  }, [])
  useEffect(() => {
    if (searchMode === 'claim') { rcptReq.current++; setRcpt({ loading: false, error: '', results: null, query: '', more: false, mode: 'receipt' }); return }
    const q = filters.search.trim()
    if (q.length < (searchMode === 'patient' ? 2 : 3)) { if (!q) findReceipt('', searchMode); return }
    const t = setTimeout(() => findReceipt(q, searchMode), 400)
    return () => clearTimeout(t)
  }, [searchMode, filters.search, findReceipt])

  // «📑 تقرير إعادة التوزيع» — finance workbook across ALL claims (server builds it; read-only)
  const [realloc, setRealloc] = useState({ open: false, from: '', to: '', mode: 'action', busy: false })
  const downloadRealloc = async () => {
    if (!realloc.from || !realloc.to) { toast.error('حدّد من / إلى'); return }
    setRealloc(p => ({ ...p, busy: true }))
    try {
      const res = await insuranceApi.reallocationReport({ date_from: realloc.from, date_to: realloc.to, mode: realloc.mode })
      const url = URL.createObjectURL(new Blob([res.data]))
      const link = document.createElement('a')
      link.href = url; link.download = `تقرير_إعادة_التوزيع_${realloc.from}_${realloc.to}.xlsx`
      document.body.appendChild(link); link.click(); link.remove()
      URL.revokeObjectURL(url)
    } catch (e) {
      let msg = e?.message || 'خطأ'
      try { msg = JSON.parse(await e.response.data.text()).error || msg } catch { /* not JSON */ }
      toast.error('تعذّر إنشاء التقرير: ' + msg)
    } finally {
      setRealloc(p => ({ ...p, busy: false }))
    }
  }

  // load({ quiet: true }) refreshes in place (no spinner, so the list is not remounted after a bulk action)
  const load = useCallback(async (opts) => {
    const quiet = opts?.quiet === true
    if (!quiet) setLoading(true)
    try {
      const params = {}
      if (filters.status.length)       params.status       = filters.status.join(',')
      if (filters.year.length)         params.year         = filters.year.join(',')
      if (filters.client_id.length)    params.client_id    = filters.client_id.join(',')
      if (filters.subclient_id.length) params.subclient_id = filters.subclient_id.join(',')
      const { data } = await insuranceApi.claims(params)
      setClaims(data.results || data)
    } finally { if (!quiet) setLoading(false) }
  }, [filters.status, filters.year, filters.client_id, filters.subclient_id])   // arrays are replaced on change, never mutated

  useEffect(() => { load() }, [load])

  // Load cache stats on mount
  useEffect(() => {
    insuranceApi.cacheStats().then(r => setCacheStats(r.data)).catch(() => {})
  }, [])

  async function runSync() {
    setSyncing(true)
    try {
      const { data } = await insuranceApi.syncCache()
      if (data.status === 'ok') {
        const m = data.motalba?.upserted ?? 0
        const c = data.companiesitems?.upserted ?? 0
        toast.success('تمت المزامنة بنجاح', `مطالبات: ${m} صف\nبيانات مرضى: ${c} صف`)
        const r = await insuranceApi.cacheStats()
        setCacheStats(r.data)
      } else {
        toast.error('فشلت المزامنة: ' + (data.error || 'خطأ غير متوقع'))
      }
    } catch (e) {
      toast.error('فشلت المزامنة: ' + (e?.response?.data?.error || e?.message || 'خطأ'))
    } finally { setSyncing(false) }
  }

  useEffect(() => {
    insuranceApi.clients({}).then(r => setClients(r.data.results || r.data))
    insuranceApi.subclients({}).then(r => {
      const list = r.data.results || r.data
      setSubclients(list)
    })
  }, [])

  // ── Client-side sub-filters (date range, search) ──────────────────────────
  // Deleted claims stay listed, faded, until the server filters change (useActedRows). Ticks used to survive
  // every filter here (the list is client-filtered over what is loaded), so the selection keeps a constant
  // resetKey; keys the server no longer returns are pruned by the hook.
  const filterSig = [filters.status, filters.year, filters.client_id, filters.subclient_id].map(a => a.join(',')).join('|')
  const acted = useActedRows({ rows: claims, getKey: claimKey, resetKey: filterSig })
  const { actedOf } = acted
  const filteredClaims = useMemo(() => {
    let list = acted.rows
    if (filters.search && searchMode === 'claim') {
      list = list.filter(c =>
        wildcardMatch([c.claim_number, c.client_name, c.subclient_name, c.softech_motalba_no], filters.search)
      )
    }
    if (filters.date_from) {
      list = list.filter(c => c.period_from >= filters.date_from)
    }
    if (filters.date_to) {
      list = list.filter(c => c.period_to <= filters.date_to)
    }
    return list
  }, [acted.rows, filters.search, filters.date_from, filters.date_to, searchMode])

  // ── Sortable data grid (shared hook; newest claim number first until a header is clicked) ──
  const { sorted: sortedClaims, headerProps } = useSortableRows(filteredClaims, {
    defaultSort: { key: 'claim_number', dir: 'desc', type: 'text' },
  })
  const cco = useColumnOrder('insurance.claims', CLAIM_COLS)

  const filteredSubclients = useMemo(() =>
    subclients.filter(sc => !filters.client_id.length || filters.client_id.includes(sc.client_id)),
    [subclients, filters.client_id]
  )

  // ── Selection ──────────────────────────────────────────────────────────────
  const isSelectable = useCallback(c => !actedOf(claimKey(c)), [actedOf])
  const sel = useRowSelection({ rows: acted.rows, visibleRows: sortedClaims, getKey: claimKey, isSelectable, resetKey: 'claims' })
  const failures = failedBy.key === filterSig ? failedBy.map : {}

  // ── Delete motalba(s) ──────────────────────────────────────────────────────
  // Removes our imported copy only (prescriptions/lines cascade). SOFTECH is
  // untouched — the motalba can be re-imported. Used to drop a wrong/duplicate
  // import for a period before pulling a fresh one.
  const deleteClaims = async (ids, { fromSelection = false } = {}) => {
    const list = [...ids]
    if (!list.length || deleting) return
    const rows = claims.filter(c => list.includes(c.id))
    const nums = rows.map(c => c.claim_number)
    const locked = rows.filter(c => c.status && c.status !== 'draft')
    let warn = ''
    if (locked.length) warn = `\n⚠ ${locked.length} منها ليست مسودة (${locked.map(c => c.claim_number).slice(0,5).join('، ')}).`
    if (!(await confirmInline(
      `حذف ${list.length} مطالبة نهائياً؟\n${nums.slice(0, 12).join('، ')}${nums.length > 12 ? ' …' : ''}` +
      `${warn}\n\nيُحذف الاستيراد المحلى فقط — بيانات سوفتك لا تتأثر ويمكن إعادة الاستيراد.`,
      { tone: 'danger', confirmLabel: 'حذف نهائياً' }))) return
    setDeleting(true)
    try {
      // the same per-claim endpoint as before; one refusal does not stop the rest
      const result = await runEach(rows, c => insuranceApi.deleteClaim(c.id), claimKey)
      if (fromSelection) {
        setFailedBy({ key: filterSig, map: settleBulk(result, {
          selection: sel, acted, rowOf: id => claims.find(c => c.id === id), doneResult: 'deleted',
        }) })
      } else {
        // a single row's own button: leave the other ticks alone
        result.done.forEach(id => acted.mark(id, 'deleted', claims.find(c => c.id === id)))
        setFailedBy({ key: filterSig, map: Object.fromEntries(result.failed.map(f => [f.id, f.detail])) })
      }
      setDeleteResult(result)
      await load({ quiet: true })
    } finally {
      setDeleting(false)
    }
  }

  // ── KPIs ───────────────────────────────────────────────────────────────────
  const liveClaims   = filteredClaims.filter(c => !actedOf(c.id))   // deleted rows no longer count
  const totalNet     = liveClaims.reduce((s, c) => s + Number(c.final_net_after || 0), 0)
  const totalPaid    = liveClaims.reduce((s, c) => s + Number(c.total_paid || 0), 0)
  const totalBalance = liveClaims.reduce((s, c) => s + Number(c.balance || 0), 0)

  const years = Array.from({ length: 5 }, (_, i) => new Date().getFullYear() - i)

  const inp = 'border border-gray-300 rounded px-3 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500'
  const cx = { sel, navigate, deleteClaims, deleting, actedOf, failures }

  return (
    <div className="min-h-screen bg-gray-50" dir="rtl">
      {confirmUi}
      {/* Page header */}
      <div className="bg-white border-b border-gray-200 px-6 py-4">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-xl font-bold text-gray-900">مطالبات التأمين</h1>
            <p className="text-sm text-gray-500 mt-0.5">إدارة مطالبات التعاقدات والتأمين الصحي</p>
          </div>
          <div className="flex gap-2 items-center" data-tour="insurance-claims-actions">
            {/* Repricing writes back against CURRENT catalog prices (slow lane) */}
            <DataFreshnessBar compact domains={['catalog']} />
            {cacheStats && (
              <span className="text-xs text-gray-400 ml-1" title={
                `مطالبات: ${cacheStats.motalba?.rows || 0} صف\n` +
                `بيانات مرضى: ${cacheStats.companiesitems?.rows || 0} صف\n` +
                `آخر مزامنة: ${cacheStats.motalba?.last_synced ? new Date(cacheStats.motalba.last_synced).toLocaleString('en-GB') : 'لم تتم'}`
              }>
                💾 {(cacheStats.motalba?.rows || 0).toLocaleString('en-US')} / {(cacheStats.companiesitems?.rows || 0).toLocaleString('en-US')}
              </span>
            )}
            <Btn variant="secondary" onClick={runSync} size="sm" disabled={syncing} data-tour="insurance-claims-sync">
              {syncing ? '⏳ جارٍ المزامنة...' : '🔄 مزامنة بيانات سوفتك'}
            </Btn>
            <Btn variant="secondary" onClick={() => navigate('/insurance/clients')} size="sm" data-tour="insurance-claims-clients">
              ⚙ إدارة العملاء والعقود
            </Btn>
            <Btn variant="secondary" onClick={() => navigate('/insurance/print-profiles')} size="sm" data-tour="insurance-claims-print-profiles">
              🖨 تخصيص الطباعة
            </Btn>
            <Btn variant="secondary" onClick={() => navigate('/insurance/item-overrides')} size="sm" data-tour="insurance-claims-item-overrides">
              🏷 تصويب تصنيف الأصناف
            </Btn>
            <Btn variant="secondary" onClick={() => navigate('/insurance/reports')} size="sm" data-tour="insurance-claims-reports">📊 تقارير المطالبات</Btn>
            <Btn variant="secondary" onClick={() => setRealloc(p => ({ ...p, open: !p.open }))} size="sm" data-tour="insurance-claims-realloc">📑 تقرير إعادة التوزيع</Btn>
            <Btn variant="secondary" onClick={() => setShowDiscover(true)} size="sm" data-tour="insurance-claims-discover">
              🔍 استعراض من سوفتك
            </Btn>
            <Btn onClick={() => setShowImport(true)} size="sm" data-tour="insurance-claims-import">
              + استيراد مطالبة
            </Btn>
          </div>
        </div>
      </div>

      {realloc.open && (
        <div className="px-6 pt-3">
          <div className="bg-white border border-gray-200 rounded-lg p-3 flex flex-wrap gap-2 items-center text-sm" data-tour="insurance-claims-realloc-panel">
            <span className="font-medium text-gray-700">تقرير إعادة التوزيع وتعديلات سوفتك — كل المطالبات</span>
            <label className="text-gray-500">من</label>
            <input type="date" className={inp} value={realloc.from} onChange={e => setRealloc(p => ({ ...p, from: e.target.value }))} />
            <label className="text-gray-500">إلى</label>
            <input type="date" className={inp} value={realloc.to} onChange={e => setRealloc(p => ({ ...p, to: e.target.value }))} />
            <select className={inp} value={realloc.mode} onChange={e => setRealloc(p => ({ ...p, mode: e.target.value }))}>
              <option value="action">حسب وقت الإجراء</option>
              <option value="claim_period">حسب فترة المطالبة</option>
            </select>
            <Btn size="sm" onClick={downloadRealloc} disabled={realloc.busy || !realloc.from || !realloc.to}>
              {realloc.busy ? '⏳ جارٍ الإنشاء...' : '⬇ تنزيل Excel'}
            </Btn>
          </div>
        </div>
      )}

      {/* KPI strip */}
      <div className="grid grid-cols-3 gap-4 px-6 py-4" data-tour="insurance-claims-kpis">
        {[
          { label: 'إجمالى المطالبات المعروضة', value: fmt(totalNet), sub: `${liveClaims.length} مطالبة`, color: 'text-blue-700' },
          { label: 'المُحصَّل', value: fmt(totalPaid), color: 'text-green-700' },
          { label: 'الرصيد المتبقي', value: fmt(totalBalance), color: totalBalance > 0 ? 'text-amber-700' : 'text-gray-500' },
        ].map(kpi => (
          <div key={kpi.label} className="bg-white rounded-lg border border-gray-200 p-4">
            <p className="text-xs text-gray-500">{kpi.label}</p>
            <p className={`text-xl font-bold mt-1 ${kpi.color}`}>{kpi.value}</p>
            {kpi.sub && <p className="text-xs text-gray-400 mt-0.5">{kpi.sub}</p>}
          </div>
        ))}
      </div>

      {/* Filters */}
      <div className="px-6 pb-3 space-y-2">
        {/* Row 1: dropdowns */}
        <div className="flex gap-2 flex-wrap items-center" data-tour="insurance-claims-filters">
          <MultiSelectFilter className="w-[170px]" showCode={false} allLabel="كل الحالات"
            options={Object.entries(STATUS_CFG).map(([k, v]) => ({ code: k, name: v.label }))}
            selected={filters.status} onChange={v => setF('status', v)} />
          <MultiSelectFilter className="w-[130px]" showCode={false} allLabel="كل السنوات"
            options={years.map(y => ({ code: Number(y), name: String(y) }))}
            selected={filters.year} onChange={v => setF('year', v)} />
          <MultiSelectFilter className="w-[200px]" menuClassName="min-w-[300px]" showCode={false} allLabel="كل العملاء"
            options={clients.map(c => ({ code: c.id, name: c.name_short || c.name }))}
            selected={filters.client_id}
            onChange={v => setFilters(p => ({ ...p, client_id: v,
              subclient_id: p.subclient_id.filter(id => !v.length || v.includes(subclients.find(sc => sc.id === id)?.client_id)) }))} />
          <MultiSelectFilter className="w-[200px]" menuClassName="min-w-[300px]" showCode={false} allLabel="كل الفئات"
            options={filteredSubclients.map(sc => ({ code: sc.id,
              name: filters.client_id.length === 1 ? sc.name : `${sc.name} — ${sc.client_name || ''}` }))}
            selected={filters.subclient_id} onChange={v => setF('subclient_id', v)} />

          <Btn variant="secondary" size="sm" onClick={load} data-tour="insurance-claims-refresh">تحديث</Btn>

          {(filters.status.length || filters.year.length || filters.client_id.length || filters.subclient_id.length ||
            filters.date_from || filters.date_to || filters.search) && (
            <Btn variant="ghost" size="sm"
              onClick={() => setFilters({ status:[], year:[], client_id:[], subclient_id:[], date_from:'', date_to:'', search:'' })}>
              × مسح الفلاتر
            </Btn>
          )}
        </div>

        {/* Row 2: date range + search */}
        <div className="flex gap-2 flex-wrap items-center">
          <div className="flex items-center gap-1.5">
            <span className="text-xs text-gray-500">من:</span>
            <input type="date" className={inp} value={filters.date_from}
              onChange={e => setF('date_from', e.target.value)} />
          </div>
          <div className="flex items-center gap-1.5">
            <span className="text-xs text-gray-500">إلى:</span>
            <input type="date" className={inp} value={filters.date_to}
              onChange={e => setF('date_to', e.target.value)} />
          </div>
          <div className="inline-flex rounded-lg border border-gray-200 overflow-hidden text-xs" data-tour="insurance-claims-search-mode"
            role="group" aria-label="نوع البحث">
            {[['claim', 'مطالبة'], ['receipt', 'روشتة'], ['patient', 'مريض']].map(([m, label]) => (
              <button key={m} type="button" onClick={() => setSearchMode(m)} aria-pressed={searchMode === m}
                className={`px-3 py-1.5 ${searchMode === m ? 'bg-blue-600 text-white' : 'bg-white text-gray-600 hover:bg-gray-50'}`}>
                {label}
              </button>
            ))}
          </div>
          <input data-tour="insurance-claims-search" className={`${inp} w-64`}
            placeholder={searchMode === 'receipt' ? 'رقم الروشتة (سوفتك) ثم Enter…'
              : searchMode === 'patient' ? 'اسم المريض (* أو % للبدل)…' : 'بحث: رقم مطالبة، عميل، رقم سوفتك...'}
            value={filters.search} onChange={e => setF('search', e.target.value)}
            onKeyDown={e => { if (e.key === 'Enter' && searchMode !== 'claim') findReceipt(filters.search, searchMode) }} />
        </div>
      </div>

      {searchMode !== 'claim' && <InsuranceReceiptResults {...rcpt} />}

      <div className="px-6">
        <BulkResultNote result={deleteResult} verb="تم حذف" listFailures={false} onClose={() => setDeleteResult(null)}
                        testId="insurance-claims-bulk-result" />
      </div>

      {/* Table */}
      <div className="px-6 pb-8">
        {cco.isCustom && <div className="mb-1 text-left"><ColumnOrderReset isCustom={cco.isCustom} reset={cco.reset} /></div>}
        <div className="bg-white rounded-xl border border-gray-200 overflow-hidden" data-tour="insurance-claims-table">
          {loading ? (
            <div className="py-20 text-center text-gray-400">جارٍ التحميل...</div>
          ) : filteredClaims.length === 0 ? (
            <div className="py-20 text-center">
              <p className="text-gray-400 text-lg mb-3">لا توجد مطالبات</p>
              <div className="flex gap-3 justify-center">
                <Btn variant="secondary" onClick={() => setShowDiscover(true)}>
                  🔍 استعراض من سوفتك
                </Btn>
                <Btn onClick={() => setShowImport(true)}>+ استيراد مطالبة</Btn>
              </div>
            </div>
          ) : (
            <table className="w-full text-sm">
              <thead className="bg-gray-50 border-b border-gray-200">
                <tr>
                  {cco.ordered.map(c => c.head ? c.head(cx, cco.colProps(c.key)) : (
                    <SortTh key={c.key} {...headerProps(c.key, c.type || 'text')}
                      className={`px-3 py-3 text-xs font-semibold whitespace-nowrap ${alignCls(c.align)} text-gray-500`}
                      colProps={cco.colProps(c.key)} dropTarget={cco.dropTarget}>{c.label}</SortTh>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {sortedClaims.map(claim => (
                  <tr key={claim.id}
                    className={`hover:bg-gray-50/70 cursor-pointer ${sel.selected.has(claim.id) ? 'bg-blue-50' : ''} ${actedOf(claim.id) ? 'opacity-50' : ''}`}
                    onClick={() => { if (!actedOf(claim.id)) navigate(`/insurance/claims/${claim.id}`) }}>
                    {cco.ordered.map(c => <Fragment key={c.key}>{c.cell(claim, cx)}</Fragment>)}
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
        {filteredClaims.length > 0 && (
          <p className="text-xs text-gray-400 mt-2 text-left">
            {filteredClaims.length} مطالبة معروضة
            {filteredClaims.length !== claims.length && ` (من إجمالى ${claims.length})`}
          </p>
        )}
        <SelectionBar selection={sel} testId="insurance-claims-bulk-bar">
          <button onClick={() => deleteClaims(sel.selected, { fromSelection: true })} disabled={deleting} data-tour="insurance-claims-delete-selected"
            className="text-xs bg-white hover:bg-red-600 hover:text-white text-red-600 border border-red-300 rounded px-3 py-1 font-medium disabled:opacity-50">
            {deleting ? '⏳ جارٍ الحذف…' : `🗑 حذف المحدد (${sel.count})`}
          </button>
        </SelectionBar>
      </div>

      {/* Modals */}
      {showImport && (
        <ImportModal
          subclients={subclients}
          onClose={() => setShowImport(false)}
          onCreated={(claim) => { setShowImport(false); navigate(`/insurance/claims/${claim.id}`) }}
        />
      )}

      {showDiscover && (
        <DiscoverPanel
          clients={clients}
          subclients={subclients}
          onClose={() => setShowDiscover(false)}
          onImported={() => load()}
        />
      )}
    </div>
  )
}
