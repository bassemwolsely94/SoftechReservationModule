/**
 * ProcurementMarginPage.jsx
 *
 * Module 5 + 8: Margin analysis + price control engine.
 * Shows margin distribution, low-margin suppliers/items, price drift alerts.
 */
import { Fragment, useState, useEffect, useCallback } from 'react'
import { procurementIntelApi } from '../api/client'
import DataFreshnessBar from '../components/DataFreshnessBar'
import { usePermissionAny } from '../hooks/usePermission'
import useHelpTab from '../help/useHelpTab'
import useSortableRows from '../hooks/useSortableRows'
import SortTh from '../components/SortTh'
import useColumnOrder from '../hooks/useColumnOrder'
import ColumnOrderReset from '../components/ColumnOrderReset'

const fmt = (n, d = 0) => n == null ? '—' : Number(n).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d })
const pct = (n, d = 1) => n == null ? '—' : `${Number(n).toFixed(d)}%`

const MARGIN_COLOR = m => {
  const v = Number(m)
  if (v < 0)   return 'text-red-700 bg-red-50'
  if (v < 10)  return 'text-orange-700 bg-orange-50'
  if (v < 20)  return 'text-amber-700 bg-amber-50'
  return 'text-emerald-700 bg-emerald-50'
}

const DRIFT_COLOR = d => {
  const v = Number(d)
  if (v > 30) return 'text-red-700 font-bold'
  if (v > 15) return 'text-orange-600 font-semibold'
  return 'text-gray-700'
}

function HistogramBar({ bucket, count, maxCount }) {
  const w = maxCount > 0 ? Math.max(2, (count / maxCount) * 100) : 0
  const colors = {
    '<0%':    'bg-red-500',
    '0-10%':  'bg-orange-400',
    '10-20%': 'bg-amber-400',
    '20-30%': 'bg-yellow-400',
    '30-40%': 'bg-lime-400',
    '>40%':   'bg-emerald-500',
  }
  return (
    <div className="flex items-center gap-3 mb-2 text-sm">
      <span className="w-16 text-right text-xs text-gray-600 shrink-0">{bucket}</span>
      <div className="flex-1 bg-gray-100 rounded-full h-5 relative">
        <div
          className={`${colors[bucket] || 'bg-blue-400'} h-5 rounded-full transition-all`}
          style={{ width: `${w}%` }}
        />
        <span className="absolute right-2 top-0 h-full flex items-center text-xs font-mono font-semibold text-gray-700">
          {fmt(count)}
        </span>
      </div>
    </div>
  )
}

// ── Tab: Margin Analysis ──────────────────────────────────────────────────────

// ── Movable columns (grid wave 1): drag a header / Alt+←→; saved per user, «استعادة الترتيب» resets ──
//   { key (= sort key), label, type (sort type), th (header class), cell: row => <td>… }
const heads = (co, hp) => co.ordered.map(c => (
  <SortTh key={c.key} {...hp(c.key, c.type)} className={c.th} colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>))
const cells = (co, row) => co.ordered.map(c => <Fragment key={c.key}>{c.cell(row)}</Fragment>)

const LOW_ITEM_COLS = [
  { key: 'item_code', label: 'كود', type: 'text', th: 'text-right pb-2', cell: r => <td className="py-1 font-mono text-gray-700">{r.item_code}</td> },
  { key: 'avg_margin', label: 'هامش%', type: 'number', th: 'text-right pb-2', cell: r => (
    <td className="py-1">
      <span className={`px-1.5 py-0.5 rounded text-xs ${MARGIN_COLOR(r.avg_margin)}`}>
        {pct(r.avg_margin, 2)}
      </span>
    </td>) },
  { key: 'net_value', label: 'قيمة', type: 'number', th: 'text-right pb-2', cell: r => <td className="py-1 font-mono text-gray-600">{fmt(r.net_value)}</td> },
]
const SUPPLIER_COLS = [
  { key: 'supplier_code', label: 'كود المورد', type: 'text', th: 'text-right pb-2 font-medium',
    cell: r => <td className="py-2 font-mono text-gray-700">{r.supplier_code}</td> },
  { key: 'avg_margin', label: 'متوسط الهامش', type: 'number', th: 'text-right pb-2 font-medium', cell: r => (
    <td className="py-2">
      <span className={`px-2 py-0.5 rounded-full text-xs font-semibold ${MARGIN_COLOR(r.avg_margin)}`}>
        {pct(r.avg_margin, 2)}
      </span>
    </td>) },
  { key: 'net_value', label: 'صافي القيمة', type: 'number', th: 'text-right pb-2 font-medium', cell: r => <td className="py-2 font-mono text-gray-700">{fmt(r.net_value)}</td> },
  { key: 'item_count', label: 'الأصناف', type: 'number', th: 'text-right pb-2 font-medium', cell: r => <td className="py-2 text-gray-600">{r.item_count}</td> },
]
const DP = 'text-right px-3 py-3 font-medium'
const DRIFT_COLS = [
  { key: 'item', label: 'الصنف', type: 'text', th: 'text-right px-4 py-3 font-medium', cell: item => (
    <td className="px-4 py-2.5">
      <p className="font-medium text-gray-800 break-words max-w-xs">{item.item_name || item.item_code}</p>
      <p className="text-xs text-gray-400">{item.item_code}</p>
    </td>) },
  { key: 'supplier', label: 'المورد', type: 'text', th: DP, cell: item => (
    <td className="px-3 py-2.5">
      <p className="text-gray-700">{item.supplier_name || item.supplier_code}</p>
      <p className="text-xs text-gray-400">{item.supplier_code}</p>
    </td>) },
  { key: 'min_price', label: 'سعر أدنى', type: 'number', th: DP, cell: item => <td className="px-3 py-2.5 font-mono text-gray-700">{fmt(item.min_price, 4)}</td> },
  { key: 'max_price', label: 'سعر أعلى', type: 'number', th: DP, cell: item => <td className="px-3 py-2.5 font-mono text-gray-700">{fmt(item.max_price, 4)}</td> },
  { key: 'avg_price', label: 'متوسط', type: 'number', th: DP, cell: item => <td className="px-3 py-2.5 font-mono text-gray-700">{fmt(item.avg_price, 4)}</td> },
  { key: 'last_price', label: 'آخر سعر', type: 'number', th: DP,
    cell: item => <td className="px-3 py-2.5 font-mono font-semibold text-gray-800">{fmt(item.last_price, 4)}</td> },
  { key: 'price_drift_pct', label: 'تذبذب%', type: 'number', th: DP, cell: item => (
    <td className="px-3 py-2.5">
      <span className={`font-mono text-sm ${DRIFT_COLOR(item.price_drift_pct)}`}>
        {item.price_drift_pct > 0 ? '+' : ''}{pct(item.price_drift_pct, 1)}
      </span>
    </td>) },
  { key: 'purchase_count', label: 'عدد الشراء', type: 'number', th: DP, cell: item => <td className="px-3 py-2.5 text-gray-600">{item.purchase_count}</td> },
]

function MarginTab({ days, setDays }) {
  const [data, setData]     = useState(null)
  const [loading, setLoading] = useState(true)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const res = await procurementIntelApi.margins({ days })
      setData(res.data)
    } finally {
      setLoading(false)
    }
  }, [days])

  useEffect(() => { load() }, [load])

  const { sorted: byItem, headerProps: biH } = useSortableRows(data?.by_item || [], {})
  const { sorted: bySupplier, headerProps: bsH } = useSortableRows(data?.by_supplier || [], {})
  const ico = useColumnOrder('procurement.margins.low_items', LOW_ITEM_COLS)
  const sco = useColumnOrder('procurement.margins.by_supplier', SUPPLIER_COLS)

  if (loading) return <div className="py-12 text-center text-brand-600 animate-pulse">جارٍ التحميل…</div>
  if (!data) return null

  const maxBucket = Math.max(...(data.histogram || []).map(h => h.count), 1)

  return (
    <div className="space-y-5">
      {/* Overall KPIs */}
      <div data-tour="purchasing-margins-kpis" className="grid grid-cols-3 gap-3">
        <div className="bg-white border border-gray-200 rounded-xl p-4">
          <p className="text-xs text-gray-500">متوسط الهامش</p>
          <p className={`text-xl font-bold mt-1 ${Number(data.overall?.avg_margin) < 15 ? 'text-red-600' : 'text-emerald-600'}`}>
            {pct(data.overall?.avg_margin, 2)}
          </p>
        </div>
        <div className="bg-white border border-gray-200 rounded-xl p-4">
          <p className="text-xs text-gray-500">صافي قيمة المشتريات</p>
          <p className="text-xl font-bold text-gray-800 mt-1">{fmt(data.overall?.net_value)} <span className="text-sm font-normal text-gray-500">ج.م</span></p>
        </div>
        <div className="bg-white border border-gray-200 rounded-xl p-4">
          <p className="text-xs text-gray-500">عدد السطور</p>
          <p className="text-xl font-bold text-gray-800 mt-1">{fmt(data.overall?.line_count)}</p>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* Histogram */}
        <div data-tour="purchasing-margins-histogram" className="bg-white border border-gray-200 rounded-xl p-5">
          <h3 className="font-semibold text-gray-700 mb-4">توزيع الهامش</h3>
          {(data.histogram || []).map(h => (
            <HistogramBar key={h.range} bucket={h.range} count={h.count} maxCount={maxBucket} />
          ))}
        </div>

        {/* Low margin items */}
        <div data-tour="purchasing-margins-low-items" className="bg-white border border-gray-200 rounded-xl p-5 overflow-y-auto max-h-80">
          <h3 className="font-semibold text-gray-700 mb-3">أدنى هوامش (أصناف) <ColumnOrderReset isCustom={ico.isCustom} reset={ico.reset} className="ms-2 font-normal" /></h3>
          <p className="text-[11px] text-gray-400 mb-2">الترتيب بالعناوين على القائمة المعروضة فقط.</p>
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-gray-200 text-gray-500">
                {heads(ico, biH)}
              </tr>
            </thead>
            <tbody>
              {byItem.map(r => (
                <tr key={r.item_code} className="border-b border-gray-100">
                  {cells(ico, r)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* By Supplier */}
      <div data-tour="purchasing-margins-by-supplier" className="bg-white border border-gray-200 rounded-xl p-5 overflow-x-auto">
        <h3 className="font-semibold text-gray-700 mb-3">الهوامش حسب المورد <ColumnOrderReset isCustom={sco.isCustom} reset={sco.reset} className="ms-2 font-normal" /></h3>
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-gray-200 text-xs text-gray-500">
              {heads(sco, bsH)}
            </tr>
          </thead>
          <tbody>
            {bySupplier.map(r => (
              <tr key={r.supplier_code} className="border-b border-gray-100 hover:bg-gray-50">
                {cells(sco, r)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

// ── Tab: Price Control ────────────────────────────────────────────────────────

function PriceControlTab() {
  const [data, setData]         = useState(null)
  const [loading, setLoading]   = useState(true)
  const [minDrift, setMinDrift] = useState(10)
  const [minPurchases, setMinPurchases] = useState(3)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const res = await procurementIntelApi.priceControl({ min_drift: minDrift, min_purchases: minPurchases })
      setData(res.data)
    } finally {
      setLoading(false)
    }
  }, [minDrift, minPurchases])

  useEffect(() => { load() }, [load])

  const { sorted: driftItems, headerProps: dH } = useSortableRows(data?.items || [], {
    getValue: (it, k) => (k === 'item' ? (it.item_name || it.item_code) : k === 'supplier' ? (it.supplier_name || it.supplier_code) : it[k]),
  })
  const co = useColumnOrder('procurement.margins.price_drift', DRIFT_COLS)

  return (
    <div className="space-y-4">
      {/* Filter bar */}
      <div data-tour="purchasing-margins-price-filters" className="flex flex-wrap gap-3 items-center">
        <label className="text-sm text-gray-600 flex items-center gap-2">
          حد التذبذب المئوي:
          <input
            type="number" step="0.5" min={0} max={100} value={minDrift}
            onChange={e => setMinDrift(Number(e.target.value))}
            className="w-16 border border-gray-300 rounded px-2 py-1 text-sm text-center"
          />
          %
        </label>
        <label className="text-sm text-gray-600 flex items-center gap-2">
          أدنى عدد مشتريات:
          <input
            type="number" min={1} max={50} value={minPurchases}
            onChange={e => setMinPurchases(Number(e.target.value))}
            className="w-16 border border-gray-300 rounded px-2 py-1 text-sm text-center"
          />
        </label>
        <button data-tour="purchasing-margins-price-apply" onClick={load} className="px-3 py-1.5 text-sm bg-brand-600 text-white rounded-lg">
          تطبيق
        </button>
      </div>

      {loading ? (
        <div className="py-12 text-center text-brand-600 animate-pulse">جارٍ التحميل…</div>
      ) : (
        <div data-tour="purchasing-margins-price-table" className="bg-white border border-gray-200 rounded-xl shadow-sm overflow-x-auto">
          <div className="px-4 py-3 border-b border-gray-200">
            <span className="text-sm text-gray-600">
              {(data?.items || []).length} صنف بتذبذب سعر ≥ {minDrift}%
            </span>
            <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} className="ms-3" />
          </div>
          <table className="w-full text-sm">
            <thead className="bg-gray-50">
              <tr className="border-b border-gray-200 text-xs text-gray-500">
                {heads(co, dH)}
              </tr>
            </thead>
            <tbody>
              {(data?.items || []).length === 0 ? (
                <tr><td colSpan={8} className="py-8 text-center text-gray-400">لا توجد نتائج</td></tr>
              ) : driftItems.map(item => (
                <tr key={`${item.supplier_code}-${item.item_code}`} className="border-b border-gray-100 hover:bg-gray-50">
                  {cells(co, item)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

// ── Main Page ─────────────────────────────────────────────────────────────────

export default function ProcurementMarginPage() {
  // forced refresh = POST /procurement/trigger/: Django staff (IsAdminUser) and a purchasing
  // write grant (the matrix the middleware maps /procurement/ to) — UAT D5
  const purchasingWrite = usePermissionAny('purchasing', ['create', 'edit', 'approve', 'assign', 'finalize'])
  const [activeTab, setActiveTab] = useState('margin')
  useHelpTab(activeTab)
  const [days, setDays]           = useState(90)

  const TABS = [
    { key: 'margin',  label: 'تحليل الهوامش' },
    { key: 'price',   label: 'مراقبة الأسعار' },
  ]

  return (
    <div className="p-6 space-y-4 font-cairo" dir="rtl">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold text-gray-900">الهوامش ومراقبة الأسعار</h1>
        {activeTab === 'margin' && (
          <div data-tour="purchasing-margins-period" className="flex items-center gap-2 text-sm">
            <span className="text-gray-600">الفترة:</span>
            {[30, 90, 180, 365].map(d => (
              <button
                key={d}
                onClick={() => setDays(d)}
                className={`px-3 py-1 rounded-lg ${days === d ? 'bg-brand-600 text-white' : 'bg-gray-100 text-gray-700 hover:bg-gray-200'}`}
              >
                {d}ي
              </button>
            ))}
          </div>
        )}
      </div>

      <DataFreshnessBar domains={['purchases']}
        canEdit={purchasingWrite}
        onRefresh={() => procurementIntelApi.triggerEngine({})} />

      {/* Tabs */}
      <div data-tour="purchasing-margins-tabs" className="flex border-b border-gray-200 gap-1">
        {TABS.map(t => (
          <button
            key={t.key}
            onClick={() => setActiveTab(t.key)}
            className={`px-4 py-2 text-sm font-medium rounded-t-lg transition-colors ${
              activeTab === t.key
                ? 'bg-white border border-b-white border-gray-200 text-brand-700 -mb-px'
                : 'text-gray-500 hover:text-gray-700'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {activeTab === 'margin' && <MarginTab days={days} setDays={setDays} />}
      {activeTab === 'price'  && <PriceControlTab />}
    </div>
  )
}
