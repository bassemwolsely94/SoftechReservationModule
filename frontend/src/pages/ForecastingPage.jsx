/**
 * ForecastingPage — Sales Forecast Engine Dashboard
 * Covers: trigger forecast run, view run history, accuracy tracking, seasonality
 */
import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { forecastingApi } from '../api/client'
import useHelpTab from '../help/useHelpTab'
import useServerSort from '../hooks/useServerSort'
import SortTh from '../components/SortTh'
import ColumnOrderReset from '../components/ColumnOrderReset'
import useColumnOrder from '../hooks/useColumnOrder'

function KpiCard({ label, value, sub, color = 'text-gray-900' }) {
  return (
    <div className="bg-white rounded-xl border border-gray-200 p-5">
      <p className="text-xs text-gray-500 mb-1">{label}</p>
      <p className={`text-2xl font-bold ${color}`}>{value ?? '—'}</p>
      {sub && <p className="text-xs text-gray-400 mt-1">{sub}</p>}
    </div>
  )
}

const STATUS_COLORS = {
  running:   'bg-blue-100 text-blue-800',
  completed: 'bg-green-100 text-green-800',
  failed:    'bg-red-100 text-red-700',
  partial:   'bg-amber-100 text-amber-800',
}

// movable columns per tab; `sort` = the DRF ordering field (absent = not sortable)
const RUN_COLUMNS = [
  { key: 'started_at', sort: 'started_at', type: 'date', label: 'بدأ في', td: 'px-4 py-3 text-gray-700',
    cell: r => (r.started_at ? new Date(r.started_at).toLocaleString('ar-EG') : '—') },
  { key: 'completed_at', sort: 'completed_at', type: 'date', label: 'انتهى في', td: 'px-4 py-3 text-gray-500',
    cell: r => (r.completed_at ? new Date(r.completed_at).toLocaleString('ar-EG') : r.status === 'running' ? '⏳ جاري...' : '—') },
  { key: 'items_processed', sort: 'items_processed', type: 'number', label: 'الأصناف المعالجة', td: 'px-4 py-3',
    cell: r => r.items_processed ?? '—' },
  { key: 'status', sort: 'status', type: 'text', label: 'الحالة', td: 'px-4 py-3',
    cell: r => (
      <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${STATUS_COLORS[r.status] || 'bg-gray-100 text-gray-600'}`}>
        {r.status}
      </span>
    ) },
  { key: 'triggered_by', sort: 'triggered_by_sort', type: 'text', label: 'بواسطة', td: 'px-4 py-3 text-gray-500',
    cell: r => r.triggered_by_name || r.triggered_by || 'scheduler' },
  { key: 'error', label: 'ملاحظات', td: 'px-4 py-3 text-gray-400 text-xs', cell: r => r.error || '—' },
]
const ACC_COLUMNS = [
  { key: 'item', sort: 'item__name', type: 'text', label: 'الصنف', td: 'px-4 py-3 font-medium', cell: a => a.item_name || a.item || '—' },
  { key: 'forecast_date', sort: 'forecast_date', type: 'date', label: 'الفترة', td: 'px-4 py-3 text-gray-500', cell: a => a.forecast_date || '—' },
  { key: 'forecast_30d', sort: 'forecast_30d', type: 'number', label: 'التنبؤ', td: 'px-4 py-3', cell: a => a.forecast_30d ?? '—' },
  { key: 'actual_30d', sort: 'actual_30d', type: 'number', label: 'الفعلي', td: 'px-4 py-3',
    cell: a => a.actual_30d ?? <span className="text-gray-300">غير مدخل</span> },
  { key: 'mape', sort: 'mape', type: 'number', label: 'MAPE', td: 'px-4 py-3',
    cell: a => (a.mape != null ? (
      <span className={`font-medium ${Number(a.mape) < 15 ? 'text-green-600' : Number(a.mape) < 30 ? 'text-amber-600' : 'text-red-600'}`}>
        {Number(a.mape).toFixed(1)}%
      </span>
    ) : '—') },
  { key: 'mae', sort: 'mae', type: 'number', label: 'MAE', td: 'px-4 py-3', cell: a => (a.mae != null ? Number(a.mae).toFixed(1) : '—') },
]
const SEAS_COLUMNS = [
  { key: 'item', sort: 'item__name', type: 'text', label: 'الصنف / التصنيف', td: 'px-4 py-3 font-medium',
    cell: s => s.item_name || s.category_name || '—' },
  { key: 'month', sort: 'month', type: 'number', label: 'الشهر', td: 'px-4 py-3 text-gray-500', cell: s => s.month },
  { key: 'index_value', sort: 'index_value', type: 'number', label: 'مؤشر الموسمية', td: 'px-4 py-3',
    cell: s => (
      <>
        <span className={`font-semibold ${
          s.index_value > 1.2 ? 'text-green-600' :
          s.index_value < 0.8 ? 'text-red-600' :
          'text-gray-700'
        }`}>
          {s.index_value != null ? Number(s.index_value).toFixed(2) : '—'}
        </span>
        {s.index_value > 1 && <span className="text-xs text-gray-400 mr-1">▲ موسم مرتفع</span>}
        {s.index_value < 1 && <span className="text-xs text-gray-400 mr-1">▼ موسم منخفض</span>}
      </>
    ) },
  { key: 'computed_at', sort: 'computed_at', type: 'date', label: 'آخر تحديث', td: 'px-4 py-3 text-gray-400 text-xs',
    cell: s => (s.computed_at ? new Date(s.computed_at).toLocaleDateString('ar-EG') : '—') },
]
const heads = (co, sort) => co.ordered.map(c => (
  <SortTh key={c.key} {...(c.sort ? sort.headerProps(c.sort, c.type) : {})} colProps={co.colProps(c.key)}
          dropTarget={co.dropTarget} className="px-4 py-3 text-right font-semibold text-gray-600">{c.label}</SortTh>
))
const cells = (co, r) => co.ordered.map(c => <td key={c.key} className={c.td}>{c.cell(r)}</td>)

export default function ForecastingPage() {
  const qc   = useQueryClient()
  const [tab, setTab] = useState('runs')
  // paged lists (DRF page of 50): header clicks send `ordering` so the server sorts every record
  const [runsOrd, setRunsOrd] = useState('')
  const [accOrd, setAccOrd] = useState('')
  const [seasOrd, setSeasOrd] = useState('')
  const runsSort = useServerSort(runsOrd, setRunsOrd, { allowed: ['started_at', 'completed_at', 'items_processed', 'status', 'triggered_by_sort'] })
  const accSort = useServerSort(accOrd, setAccOrd, { allowed: ['item__name', 'forecast_date', 'forecast_30d', 'actual_30d', 'mape', 'mae'] })
  const seasSort = useServerSort(seasOrd, setSeasOrd, { allowed: ['item__name', 'month', 'index_value', 'computed_at'] })
  const runsCo = useColumnOrder('forecasting.runs', RUN_COLUMNS)
  const accCo = useColumnOrder('forecasting.accuracy', ACC_COLUMNS)
  const seasCo = useColumnOrder('forecasting.seasonality', SEAS_COLUMNS)
  useHelpTab(tab)
  const [triggerMsg, setTriggerMsg] = useState(null)

  const { data: runsData, isLoading: runsLoading } = useQuery({
    queryKey: ['forecasting', 'runs', runsOrd],
    queryFn:  () => forecastingApi.runs(runsOrd ? { ordering: runsOrd } : {}).then(r => r.data),
    enabled:  tab === 'runs',
    refetchInterval: tab === 'runs' ? 15_000 : false,
  })

  const { data: accuracyData, isLoading: accLoading } = useQuery({
    queryKey: ['forecasting', 'accuracy', accOrd],
    queryFn:  () => forecastingApi.accuracy(accOrd ? { ordering: accOrd } : {}).then(r => r.data),
    enabled:  tab === 'accuracy',
  })

  const { data: seasonalityData, isLoading: seasonalityLoading } = useQuery({
    queryKey: ['forecasting', 'seasonality', seasOrd],
    queryFn:  () => forecastingApi.seasonality(seasOrd ? { ordering: seasOrd } : {}).then(r => r.data),
    enabled:  tab === 'seasonality',
  })

  const triggerRun = useMutation({
    mutationFn: () => forecastingApi.triggerForecast(),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ['forecasting', 'runs'] })
      setTriggerMsg(res.data?.detail || 'تم بدء تشغيل التنبؤ بنجاح')
      setTimeout(() => setTriggerMsg(null), 5000)
    },
    onError: e => setTriggerMsg('❌ ' + (e.response?.data?.detail || 'خطأ في التشغيل')),
  })

  const computeSeasonality = useMutation({
    mutationFn: () => forecastingApi.computeSeasonality(),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['forecasting', 'seasonality'] }),
  })

  const runs       = runsData?.results       || runsData       || []
  const accuracies = accuracyData?.results   || accuracyData   || []
  const seasonality= seasonalityData?.results|| seasonalityData|| []

  const latestRun   = runs[0]
  const completedRuns = runs.filter(r => r.status === 'completed').length

  return (
    <div className="p-6 max-w-6xl mx-auto" dir="rtl">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">محرك التنبؤ بالمبيعات</h1>
          <p className="text-sm text-gray-500 mt-1">FEFO forecast · موسمية · دقة التنبؤ</p>
        </div>
        <button data-tour="analytics-forecasting-run"
          onClick={() => triggerRun.mutate()}
          disabled={triggerRun.isPending}
          className="px-5 py-2 bg-brand-600 text-white text-sm rounded-lg hover:bg-brand-700 disabled:opacity-50 flex items-center gap-2"
        >
          {triggerRun.isPending ? '⏳ جاري التشغيل...' : '▶ تشغيل التنبؤ الآن'}
        </button>
      </div>

      {triggerMsg && (
        <div className={`mb-4 px-4 py-3 rounded-lg text-sm ${
          triggerMsg.startsWith('❌') ? 'bg-red-50 text-red-700 border border-red-200' : 'bg-green-50 text-green-700 border border-green-200'
        }`}>
          {triggerMsg}
        </div>
      )}

      {/* KPIs */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6" data-tour="analytics-forecasting-kpis">
        <KpiCard label="آخر تشغيل" value={latestRun ? new Date(latestRun.started_at).toLocaleDateString('ar-EG') : '—'} />
        <KpiCard
          label="حالة آخر تشغيل"
          value={latestRun?.status || '—'}
          color={latestRun?.status === 'completed' ? 'text-green-600' : latestRun?.status === 'failed' ? 'text-red-600' : 'text-amber-600'}
        />
        <KpiCard label="التشغيلات المكتملة" value={completedRuns} />
        <KpiCard
          label="متوسط دقة التنبؤ (MAPE)"
          value={accuracies.length ? `${Math.round(accuracies.reduce((s, a) => s + (Number(a.mape) || 0), 0) / accuracies.length)}%` : '—'}
          color="text-brand-600"
        />
      </div>

      {/* Tabs */}
      <div className="flex gap-1 bg-gray-100 rounded-lg p-1 w-fit mb-6" data-tour="analytics-forecasting-tabs">
        {[
          { key: 'runs',        label: '🏃 سجل التشغيلات' },
          { key: 'accuracy',    label: '🎯 دقة التنبؤ'    },
          { key: 'seasonality', label: '📅 مؤشرات الموسمية' },
        ].map(t => (
          <button key={t.key} onClick={() => setTab(t.key)}
            className={`px-4 py-2 rounded-md text-sm font-medium transition ${
              tab === t.key ? 'bg-white shadow text-gray-900' : 'text-gray-500 hover:text-gray-700'
            }`}>
            {t.label}
          </button>
        ))}
      </div>

      {/* Runs tab */}
      {tab === 'runs' && (
        runsLoading ? (
          <div className="text-center py-16 text-gray-400">جاري التحميل...</div>
        ) : runs.length === 0 ? (
          <div className="text-center py-16 text-gray-400">
            <div className="text-4xl mb-3">📊</div>
            <p>لم يتم تشغيل أي تنبؤ بعد</p>
            <button data-tour="analytics-forecasting-run" onClick={() => triggerRun.mutate()} disabled={triggerRun.isPending}
              className="mt-4 px-5 py-2 bg-brand-600 text-white text-sm rounded-lg hover:bg-brand-700 disabled:opacity-50">
              تشغيل أول تنبؤ
            </button>
          </div>
        ) : (
          <>
          <ColumnOrderReset isCustom={runsCo.isCustom} reset={runsCo.reset} className="mb-1" />
          <div className="bg-white rounded-xl border border-gray-200 overflow-hidden" data-tour="analytics-forecasting-runs">
            <table className="w-full text-sm">
              <thead>
                <tr className="bg-gray-50 border-b border-gray-200">{heads(runsCo, runsSort)}</tr>
              </thead>
              <tbody>
                {runs.map(r => (
                  <tr key={r.id} className="border-b border-gray-100 hover:bg-gray-50">{cells(runsCo, r)}</tr>
                ))}
              </tbody>
            </table>
          </div>
          </>
        )
      )}

      {/* Accuracy tab */}
      {tab === 'accuracy' && (
        accLoading ? (
          <div className="text-center py-16 text-gray-400">جاري التحميل...</div>
        ) : accuracies.length === 0 ? (
          <div className="text-center py-16 text-gray-400">لا توجد بيانات دقة بعد</div>
        ) : (
          <>
          <ColumnOrderReset isCustom={accCo.isCustom} reset={accCo.reset} className="mb-1" />
          <div className="bg-white rounded-xl border border-gray-200 overflow-hidden" data-tour="analytics-forecasting-accuracy">
            <table className="w-full text-sm">
              <thead>
                <tr className="bg-gray-50 border-b border-gray-200">{heads(accCo, accSort)}</tr>
              </thead>
              <tbody>
                {accuracies.map(a => (
                  <tr key={a.id} className="border-b border-gray-100 hover:bg-gray-50">{cells(accCo, a)}</tr>
                ))}
              </tbody>
            </table>
          </div>
          </>
        )
      )}

      {/* Seasonality tab */}
      {tab === 'seasonality' && (
        <div>
          <div data-tour="analytics-forecasting-seasonality-recalc" className="flex items-center justify-end gap-3 mb-4">
            <ColumnOrderReset isCustom={seasCo.isCustom} reset={seasCo.reset} />
            {computeSeasonality.isSuccess && (
              <span className="text-xs text-emerald-700">
                ✓ اتحسبت الموسمية لـ {computeSeasonality.data?.data?.items ?? 0} صنف
              </span>
            )}
            {computeSeasonality.isError && (
              <span className="text-xs text-red-600">
                {computeSeasonality.error?.response?.data?.detail || 'فشل حساب المؤشرات الموسمية'}
              </span>
            )}
            <button data-tour="analytics-forecasting-recompute"
              onClick={() => computeSeasonality.mutate()}
              disabled={computeSeasonality.isPending}
              className="px-4 py-2 text-sm border border-brand-600 text-brand-600 rounded-lg hover:bg-brand-50 disabled:opacity-50"
            >
              {computeSeasonality.isPending ? 'جاري الحساب...' : '↺ إعادة حساب الموسمية'}
            </button>
          </div>
          {seasonalityLoading ? (
            <div className="text-center py-16 text-gray-400">جاري التحميل...</div>
          ) : seasonality.length === 0 ? (
            <div className="text-center py-16 text-gray-400">
              <p>لا توجد مؤشرات موسمية بعد</p>
              <button data-tour="analytics-forecasting-recompute" onClick={() => computeSeasonality.mutate()} disabled={computeSeasonality.isPending}
                className="mt-4 px-5 py-2 bg-brand-600 text-white text-sm rounded-lg hover:bg-brand-700 disabled:opacity-50">
                حساب الموسمية
              </button>
            </div>
          ) : (
            <div className="bg-white rounded-xl border border-gray-200 overflow-hidden" data-tour="analytics-forecasting-seasonality">
              <table className="w-full text-sm">
                <thead>
                  <tr className="bg-gray-50 border-b border-gray-200">{heads(seasCo, seasSort)}</tr>
                </thead>
                <tbody>
                  {seasonality.map(s => (
                    <tr key={s.id} className="border-b border-gray-100 hover:bg-gray-50">{cells(seasCo, s)}</tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
