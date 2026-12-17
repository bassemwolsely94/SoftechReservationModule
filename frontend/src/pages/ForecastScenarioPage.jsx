/**
 * ForecastScenarioPage.jsx — /forecast-scenarios  (doc 16, Phase 3)
 * Factor-driven target generation: create a scenario, tune factors, generate
 * Model A / B / avg forecasts per branch, review, then commit to sales targets.
 */
import { useState, useEffect, Fragment } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { forecastApi } from '../api/client'
import useAuthStore from '../store/authStore'
import DataFreshnessBar from '../components/DataFreshnessBar'
import useSortableRows from '../hooks/useSortableRows'
import SortTh from '../components/SortTh'
import ColumnOrderReset from '../components/ColumnOrderReset'
import useColumnOrder from '../hooks/useColumnOrder'
import { ConfirmButton, useConfirm } from '../components/InlineConfirm'

const MONTHS = ['يناير','فبراير','مارس','أبريل','مايو','يونيو','يوليو','أغسطس','سبتمبر','أكتوبر','نوفمبر','ديسمبر']
const MODELS = { a: 'Model A — نمو الهدف', b: 'Model B — مزيج مرجّح', avg: 'المتوسط (A+B)/2' }
const SCOPES = { branch: 'الفروع', salesperson: 'المندوبين', category: 'الفئات' }
const STATUS = {
  draft:     { label: 'مسودة',  cls: 'bg-gray-100 text-gray-600' },
  generated: { label: 'محسوب',  cls: 'bg-blue-100 text-blue-700' },
  committed: { label: 'معتمد',  cls: 'bg-emerald-100 text-emerald-700' },
}
const fmt = n => (Number(n) || 0).toLocaleString('en-US', { maximumFractionDigits: 0 })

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

export default function ForecastScenarioPage() {
  const qc = useQueryClient()
  const { user } = useAuthStore()
  const canEdit = ['admin', 'supervisor', 'purchasing'].includes(user?.role)
  const [selId, setSelId] = useState(null)
  const [showForm, setShowForm] = useState(false)
  const [formMonth, setFormMonth] = useState(null)   // {year, month} preset from the rolling plan

  const { data: scenarios = [], isLoading } = useQuery({
    queryKey: ['forecast-scenarios'],
    queryFn: () => forecastApi.list().then(r => Array.isArray(r.data) ? r.data : (r.data.results || [])),
  })

  return (
    <div className="p-6 max-w-[1400px] mx-auto" dir="rtl">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-5">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">🔮 سيناريوهات التنبؤ بالأهداف</h1>
          <p className="text-sm text-gray-500 mt-0.5">اضبط العوامل، احسب النموذج، ثم اعتمد الأهداف للفروع</p>
        </div>
        {canEdit && (
          <button onClick={() => { setFormMonth(null); setShowForm(s => !s) }} className="btn-primary text-sm" data-tour="analytics-scenarios-new">
            {showForm ? 'إغلاق' : '+ سيناريو جديد'}
          </button>
        )}
      </div>

      <DataFreshnessBar canEdit={canEdit} invalidateKeys={[['forecast-scenario'], ['forecast-results'], ['forecast-references'], ['forecast-plan']]} />

      {showForm && canEdit && (
        <NewScenarioForm key={formMonth ? `${formMonth.year}-${formMonth.month}` : 'new'} preset={formMonth}
          onDone={(id) => { setShowForm(false); setSelId(id); qc.invalidateQueries({ queryKey: ['forecast-scenarios'] }) }} />
      )}

      <PlanPanel canEdit={canEdit} onCreate={(ym) => { setFormMonth(ym); setShowForm(true); window.scrollTo({ top: 0, behavior: 'smooth' }) }} />
      <BacktestPanel canEdit={canEdit} />
      <ReferencesPanel canEdit={canEdit} />
      <ProfitExclusionPanel canEdit={canEdit} />

      <div className="grid md:grid-cols-[280px_1fr] gap-4">
        {/* scenario list */}
        <div className="space-y-2" data-tour="analytics-scenarios-list">
          {isLoading ? <div className="text-gray-400 text-sm py-8 text-center">جارٍ التحميل…</div>
            : scenarios.length === 0 ? <div className="text-gray-400 text-sm py-8 text-center">لا توجد سيناريوهات</div>
            : scenarios.map(s => {
              const st = STATUS[s.status] || {}
              return (
                <button key={s.id} onClick={() => setSelId(s.id)}
                  className={`w-full text-right p-3 rounded-xl border transition ${selId === s.id ? 'border-blue-400 bg-blue-50/40' : 'border-gray-100 bg-white hover:border-gray-200'}`}>
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-gray-800 text-sm">{s.name}</span>
                    <span className={`text-[10px] px-2 py-0.5 rounded-full ${st.cls}`}>{st.label}</span>
                  </div>
                  <div className="text-[11px] text-gray-400 mt-0.5">{MONTHS[s.month - 1]} {s.year} · {SCOPES[s.scope_type] || 'الفروع'} · {MODELS[s.model]}</div>
                </button>
              )
            })}
        </div>

        {/* detail */}
        <div>
          {selId ? <ScenarioDetail id={selId} canEdit={canEdit} onDeleted={() => setSelId(null)} />
            : <div className="text-gray-400 text-sm py-16 text-center border border-dashed border-gray-200 rounded-2xl">اختر سيناريو لعرض التفاصيل</div>}
        </div>
      </div>
    </div>
  )
}

function BacktestPanel({ canEdit }) {
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const { data: runs = [] } = useQuery({
    queryKey: ['backtests'],
    queryFn: () => forecastApi.backtestList().then(r => Array.isArray(r.data) ? r.data : (r.data.results || [])),
  })
  const latest = runs[0]
  const run = useMutation({
    mutationFn: () => forecastApi.backtestRun({ months_back: 12 }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['backtests'] }),
  })

  // group results by metric → {a, b}
  const byMetric = {}
  for (const r of (latest?.results || [])) {
    byMetric[r.metric] = byMetric[r.metric] || { label: r.metric_label }
    byMetric[r.metric][r.model] = r
  }
  const metricRows = Object.entries(byMetric).map(([m, row]) => ({
    m, row, label: row.label, a_wape: row.a?.wape, b_wape: row.b?.wape,
    winner: row.a?.is_winner ? 'A' : (row.b?.is_winner ? 'B' : null),
    bias: row.a?.is_winner ? row.a?.bias : (row.b?.is_winner ? row.b?.bias : null),
  }))
  const { sorted: sortedMetrics, headerProps: btHp } = useSortableRows(metricRows)
  const btCo = useColumnOrder('forecast.scenarios.backtest', BACKTEST_COLUMNS)

  return (
    <div data-tour="analytics-scenarios-backtest" className="bg-white rounded-2xl border border-gray-100 p-4 mb-4">
      <div className="flex items-center justify-between">
        <button onClick={() => setOpen(o => !o)} className="text-sm font-bold text-gray-800 flex items-center gap-2">
          <span>{open ? '▾' : '▸'}</span> 🏁 دقة النماذج (اختبار رجعي على التاريخ)
          {latest && <span className="text-[11px] text-gray-400 font-normal">— {latest.n_months} شهر</span>}
        </button>
        {canEdit && (
          <button data-tour="analytics-scenarios-backtest" onClick={() => run.mutate()} disabled={run.isPending}
            className="text-xs px-3 py-1.5 rounded-lg bg-gray-100 hover:bg-gray-200 disabled:opacity-40">
            {run.isPending ? 'جارٍ الاختبار…' : 'تشغيل اختبار جديد'}
          </button>
        )}
      </div>

      {open && (
        latest ? (
          <div className="mt-3 overflow-x-auto">
            <ColumnOrderReset isCustom={btCo.isCustom} reset={btCo.reset} />
            <table className="w-full text-xs">
              <thead>
                <tr className="text-gray-400 border-b border-gray-100">
                  {btCo.ordered.map(c => (
                    <SortTh key={c.key} {...btHp(c.key, c.type)} className={c.th}
                            colProps={btCo.colProps(c.key)} dropTarget={btCo.dropTarget}>{c.label}</SortTh>
                  ))}
                </tr>
              </thead>
              <tbody>
                {sortedMetrics.map(({ m, row }) => {
                  const win = row.a?.is_winner ? 'a' : (row.b?.is_winner ? 'b' : null)
                  const winner = win ? row[win] : null
                  return (
                    <tr key={m} className="border-b border-gray-50">
                      {btCo.ordered.map(c => c.cell(row, win, winner))}
                    </tr>
                  )
                })}
              </tbody>
            </table>
            <p className="text-[11px] text-gray-400 mt-2">
              WAPE = متوسط الخطأ المطلق الموزون (أقل = أفضل). الفائز يعيد إنتاج التاريخ بأعلى دقة — استخدمه عند إنشاء السيناريو.
            </p>
            <HorizonAccuracy data={latest.horizon_accuracy} labels={Object.fromEntries(Object.entries(byMetric).map(([m, r]) => [m, r.label]))} />
          </div>
        ) : (
          <p className="text-xs text-gray-400 mt-2">لا يوجد اختبار بعد — شغّل اختباراً لمقارنة النموذجين على بيانات الأشهر السابقة.</p>
        )
      )}
    </div>
  )
}

// backtest metric columns (movable); each cell renders its own <td> (classes depend on the winner)
const BACKTEST_COLUMNS = [
  { key: 'label', type: 'text', label: 'المؤشر', th: 'text-right py-1',
    cell: row => <td key="label" className="py-1.5 font-medium text-gray-700">{row.label}</td> },
  { key: 'a_wape', type: 'number', label: 'A — WAPE%', th: 'text-center',
    cell: (row, win) => <td key="a_wape" className={`text-center tabular-nums ${win === 'a' ? 'font-bold text-emerald-600' : 'text-gray-500'}`}>{row.a?.wape ?? '—'}</td> },
  { key: 'b_wape', type: 'number', label: 'B — WAPE%', th: 'text-center',
    cell: (row, win) => <td key="b_wape" className={`text-center tabular-nums ${win === 'b' ? 'font-bold text-emerald-600' : 'text-gray-500'}`}>{row.b?.wape ?? '—'}</td> },
  { key: 'winner', type: 'text', label: 'الأفضل', th: 'text-center',
    cell: (row, win) => <td key="winner" className="text-center font-bold text-emerald-700">{win ? `Model ${win.toUpperCase()}` : '—'}</td> },
  { key: 'bias', type: 'number', label: 'الانحياز (الفائز)', th: 'text-center',
    cell: (row, win, winner) => <td key="bias" className="text-center tabular-nums text-gray-500">{winner ? `${winner.bias}%` : '—'}</td> },
]

const REF_LABELS = { cash_delivery: 'نقدى+توصيل', credit: 'آجل', gross_profit: 'ربحية', customer_count: 'عملاء', beauty: 'تجميل', call_count: 'مكالمات', pic_count: 'عملاء (PIC)' }
// Sortable, movable result columns (field → header). scope_label = the scope name (its header follows the
// scenario's scope). `td` / `cell` = a member row, `chainTd` / `chainCell` = the read-only total row.
const RCOLS = [
  { key: 'scope_label', label: '', th: 'text-right px-3',
    td: 'py-1.5 px-3 font-medium text-gray-700', cell: r => r.scope_label,
    chainTd: 'py-2 px-3 text-gray-900', chainCell: () => 'الإجمالى' },
  { key: 'base_value', label: 'الأساس (العام السابق)', th: 'text-center',
    td: 'text-center tabular-nums text-gray-500', cell: r => fmt(r.base_value),
    chainTd: 'text-center tabular-nums text-gray-600', chainCell: c => fmt(c.base_value) },
  { key: 'lm_value', label: 'الشهر السابق', th: 'text-center',
    td: 'text-center tabular-nums text-gray-500', cell: r => <>{fmt(r.lm_value)}{r.lm_projected && <EstChip />}</>,
    chainTd: 'text-center tabular-nums text-gray-600', chainCell: c => <>{fmt(c.lm_value)}{c.lm_projected && <EstChip />}</> },
  { key: 'pm_value', label: 'قبل السابق', th: 'text-center',
    td: 'text-center tabular-nums text-gray-500', cell: r => <>{fmt(r.pm_value)}{r.pm_projected && <EstChip />}</>,
    chainTd: 'text-center tabular-nums text-gray-600', chainCell: c => <>{fmt(c.pm_value)}{c.pm_projected && <EstChip />}</> },
  { key: 'model_a', label: 'Model A', th: 'text-center',
    td: 'text-center tabular-nums', cell: r => fmt(r.model_a),
    chainTd: 'text-center tabular-nums', chainCell: c => fmt(c.model_a) },
  { key: 'model_b', label: 'Model B', th: 'text-center',
    td: 'text-center tabular-nums', cell: r => fmt(r.model_b),
    chainTd: 'text-center tabular-nums', chainCell: c => fmt(c.model_b) },
  { key: 'forecast_value', label: 'التنبؤ', th: 'text-center',
    td: 'text-center tabular-nums font-semibold text-blue-700',
    cell: r => <>
      {fmt(r.forecast_value)}
      {r.season_index && <span className="mr-1 text-[9px] text-indigo-500" title="مؤشر الموسمية المستخدم لهذا الشهر">×{Number(r.season_index).toFixed(3)}</span>}
    </>,
    chainTd: 'text-center tabular-nums text-blue-700', chainCell: c => fmt(c.forecast_value) },
  { key: 'target_value', label: 'الهدف', th: 'text-center',
    td: 'text-center tabular-nums font-bold text-emerald-700', cell: r => fmt(r.target_value),
    chainTd: 'text-center tabular-nums text-emerald-700', chainCell: c => fmt(c.target_value) },
]

function ReferencesPanel({ canEdit }) {
  const qc = useQueryClient()
  const { confirm: confirmInline, ui: confirmUi } = useConfirm()
  const [open, setOpen] = useState(false)
  const [infl, setInfl] = useState('')
  const [rg, setRg] = useState('')
  const { data: refs = {} } = useQuery({
    queryKey: ['forecast-references'],
    queryFn: () => forecastApi.references().then(r => r.data),
  })
  const recompute = useMutation({
    mutationFn: () => forecastApi.computeReferences({
      inflation: infl !== '' ? Number(infl) : undefined,
      real_growth: rg !== '' ? Number(rg) : undefined,
    }),
    onSuccess: () => { setInfl(''); setRg(''); qc.invalidateQueries({ queryKey: ['forecast-references'] }) },
  })
  const setMode = useMutation({
    mutationFn: (mode) => forecastApi.computeReferences({ seasonality_mode: mode }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['forecast-references'] }); qc.invalidateQueries({ queryKey: ['forecast-plan'] }) },
  })
  const branchSeas = refs.branch_seasonality?.cash_delivery || {}
  const metrics = Object.keys(refs.growth_goal || {})
  const pct = v => v == null ? '—' : `${(Number(v) * 100).toFixed(1)}%`
  // seasonality for the running month + the next 5 (rolls forward with the calendar)
  const now = new Date()
  const ahead = Array.from({ length: 6 }, (_, k) => (now.getMonth() + k) % 12 + 1)
  const hist = refs.history
  const refRows = metrics.map(m => ({
    m, label: REF_LABELS[m] || m, yoy: refs.historical_yoy?.[m], bench: refs.benchmark?.[m],
    goal: refs.growth_goal?.[m],
    ...Object.fromEntries(ahead.map(mo => [`season_${mo}`, refs.seasonality?.[m]?.[String(mo)]])),
  }))
  const { sorted: sortedRefs, headerProps: refHp } = useSortableRows(refRows)
  return (
    <div className="bg-white rounded-2xl border border-gray-100 p-4 mb-4">
      {confirmUi}
      <button data-tour="analytics-scenarios-references" onClick={() => setOpen(o => !o)} className="text-sm font-bold text-gray-800 flex items-center gap-2">
        <span>{open ? '▾' : '▸'}</span> 📐 القيم المرجعية (موسمية · نمو مرجعي · تضخم)
        {refs.as_of && <span className="text-[11px] text-gray-400 font-normal">— محدّثة {refs.as_of} · تضخم {pct(refs.inflation_annual)}/سنة</span>}
      </button>
      {open && (
        <div className="mt-3">
          {metrics.length === 0 ? (
            <p className="text-xs text-gray-400">لا توجد قيم محسوبة — اضغط «إعادة الحساب».</p>
          ) : (
            <table className="w-full text-xs">
              <thead>
                <tr className="text-gray-400 border-b border-gray-100">
                  <SortTh {...refHp('label', 'text')} className="text-right py-1">المؤشر</SortTh>
                  <SortTh {...refHp('yoy', 'number')} className="text-center">النمو التاريخى YoY</SortTh>
                  <SortTh {...refHp('bench', 'number')} className="text-center">النمو المرجعى (B)</SortTh>
                  <SortTh {...refHp('goal', 'number')} className="text-center">هدف النمو (الخطة)</SortTh>
                  {ahead.map((mo, k) => (
                    <SortTh key={mo} {...refHp(`season_${mo}`, 'number')} className={`text-center ${k === 1 ? 'text-gray-600' : ''}`}>موسمية {MONTHS[mo - 1]}</SortTh>
                  ))}
                </tr>
              </thead>
              <tbody>
                {sortedRefs.map(({ m }) => (
                  <tr key={m} className="border-b border-gray-50">
                    <td className="py-1.5 font-medium text-gray-700">{REF_LABELS[m] || m}</td>
                    <td className="text-center tabular-nums text-gray-500">{pct(refs.historical_yoy?.[m])}</td>
                    <td className="text-center tabular-nums text-blue-700">{pct(refs.benchmark?.[m])}</td>
                    <td className="text-center tabular-nums font-semibold text-emerald-700">{pct(refs.growth_goal?.[m])}</td>
                    {ahead.map((mo, k) => (
                      <td key={mo} className={`text-center tabular-nums ${k === 1 ? 'font-semibold text-gray-700' : 'text-gray-500'}`}>
                        {refs.seasonality?.[m]?.[String(mo)] ?? '—'}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <div data-tour="analytics-scenarios-seasonality-mode" className="flex flex-wrap items-center gap-2 mt-3 text-[11px] text-gray-600">
            <span className="font-bold">الموسمية الافتراضية (السيناريوهات الجديدة + الخطة المتجددة):</span>
            {canEdit ? (
              <select className="input-field !w-auto !py-1 text-[11px]" value={refs.engine_seasonality_mode || 'none'}
                      disabled={setMode.isPending}
                      onChange={async e => { const v = e.target.value; if (await confirmInline('تغيير طريقة تطبيق الموسمية على كل التوقعات الجديدة؟', { confirmLabel: 'تغيير' })) setMode.mutate(v) }}>
                {Object.entries(SEASON_MODES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            ) : <span>{SEASON_MODES[refs.engine_seasonality_mode || 'none']}</span>}
            <span className="text-gray-400">اختر ما يفوز في «الدقة حسب المدى». موسمية كل فرع = نمطه الخاص بوزن تاريخه (كامل عند 36 شهراً) والباقى من نمط السلسلة — الفرع الجديد يبدأ بنمط السلسلة.</span>
          </div>
          {Object.keys(branchSeas).length > 0 && (
            <div className="text-[10px] text-gray-400 mt-1">
              وزن النمط الخاص (نقدى+توصيل): {Object.entries(branchSeas).map(([c, v]) => `${c}: ${Math.round(v.weight * 100)}% (${v.months} شهر)`).join(' · ')}
            </div>
          )}
          <p className="text-[10px] text-gray-400 mt-2">
            الموسمية والنمو التاريخى محسوبان من {hist ? <>بيانات {hist.months} شهراً ({hist.from} → {hist.to})</> : 'البيانات التاريخية'}
            ، وتُحدَّث تلقائياً عند اكتمال كل شهر. التضخم خارجى (CAPMAS) — حدّثه شهرياً.
            طبّق هذه القيم على سيناريو بزر «📐 تطبيق المرجعية».
          </p>
          {canEdit && (
            <div className="flex flex-wrap items-end gap-2 mt-2">
              <label className="text-[11px] text-gray-500">تضخم سنوى (مثال 0.145)
                <input className="input-field !w-28 mt-0.5" type="number" step="0.001" value={infl} onChange={e => setInfl(e.target.value)} placeholder={refs.inflation_annual ?? ''} />
              </label>
              <label className="text-[11px] text-gray-500">نمو حقيقى مستهدف (مثال 0.15)
                <input className="input-field !w-28 mt-0.5" type="number" step="0.01" value={rg} onChange={e => setRg(e.target.value)} placeholder={refs.real_growth ?? ''} />
              </label>
              <button data-tour="analytics-scenarios-references-recompute" onClick={() => recompute.mutate()} disabled={recompute.isPending}
                      className="btn-primary text-xs !py-2 disabled:opacity-40">
                {recompute.isPending ? '…' : 'إعادة الحساب / تحديث التضخم'}
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

function ProfitExclusionPanel({ canEdit }) {
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const [code, setCode] = useState('')
  const [note, setNote] = useState('')
  const [err, setErr] = useState('')
  const { data: rows = [] } = useQuery({
    queryKey: ['profit-exclusions'],
    queryFn: () => forecastApi.profitExclusions().then(r => Array.isArray(r.data) ? r.data : (r.data.results || [])),
  })
  const { sorted: sortedEx, headerProps: exHp } = useSortableRows(rows)
  const inval = () => qc.invalidateQueries({ queryKey: ['profit-exclusions'] })
  const add = useMutation({
    mutationFn: () => forecastApi.profitExclusionAdd({ code: code.trim(), note: note.trim() }),
    onSuccess: () => { setCode(''); setNote(''); setErr(''); inval() },
    onError: (e) => setErr(e?.response?.data?.code || e?.response?.data?.detail || 'تعذّرت الإضافة'),
  })
  const toggle = useMutation({ mutationFn: ({ id, active }) => forecastApi.profitExclusionSet(id, { active }), onSuccess: inval })
  const del = useMutation({ mutationFn: (id) => forecastApi.profitExclusionDel(id), onSuccess: inval })
  const exCo = useColumnOrder('forecast.scenarios.exclusions', [
    { key: 'item_code', type: 'text', label: 'الكود', th: 'text-right py-1', td: 'py-1.5 font-mono text-gray-600', cell: x => x.item_code },
    { key: 'item_name', type: 'text', label: 'الصنف', th: 'text-right', td: 'font-medium text-gray-700', cell: x => x.item_name },
    { key: 'medicine_type', type: 'text', label: 'النوع', th: 'text-center', td: 'text-center text-gray-400', cell: x => x.medicine_type },
    { key: 'note', type: 'text', label: 'السبب', th: 'text-right', td: 'text-gray-500', cell: x => x.note },
    { key: 'active', type: 'number', label: 'نشط', th: 'text-center', td: 'text-center',
      cell: x => (
        <input type="checkbox" checked={x.active} disabled={!canEdit}
          onChange={e => toggle.mutate({ id: x.id, active: e.target.checked })} />
      ) },
    canEdit && { key: 'delete', pinned: true, label: 'حذف', th: 'text-center', td: 'text-center',
      cell: x => (
        <ConfirmButton data-tour="analytics-scenarios-exclusion-delete" onConfirm={() => del.mutate(x.id)} confirmLabel="حذف؟"
          armedClassName="text-[10px] font-bold px-1.5 py-0.5 rounded bg-red-600 text-white"
          className="text-gray-300 hover:text-red-500">✕</ConfirmButton>
      ) },
  ].filter(Boolean))

  return (
    <div className="bg-white rounded-2xl border border-gray-100 p-4 mb-4">
      <button data-tour="analytics-scenarios-exclusions" onClick={() => setOpen(o => !o)} className="text-sm font-bold text-gray-800 flex items-center gap-2">
        <span>{open ? '▾' : '▸'}</span> 🧮 استثناءات معامل الربحية
        <span className="text-[11px] text-gray-400 font-normal">— أصناف تُستبعد من حساب الربحية ({rows.length})</span>
      </button>
      {open && (
        <div className="mt-3">
          <ColumnOrderReset isCustom={exCo.isCustom} reset={exCo.reset} />
          <table className="w-full text-xs">
            <thead>
              <tr className="text-gray-400 border-b border-gray-100">
                {exCo.ordered.map(c => (
                  <SortTh key={c.key} {...(c.type ? exHp(c.key, c.type) : {})} className={c.th}
                          colProps={exCo.colProps(c.key)} dropTarget={exCo.dropTarget}>{c.label}</SortTh>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 && <tr><td colSpan={exCo.ordered.length} className="text-center text-gray-400 py-3">لا توجد استثناءات</td></tr>}
              {sortedEx.map(x => (
                <tr key={x.id} className="border-b border-gray-50">
                  {exCo.ordered.map(c => <td key={c.key} className={c.td}>{c.cell(x)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
          {canEdit && (
            <div className="flex flex-wrap items-center gap-2 mt-3">
              <input className="input-field !w-28" placeholder="كود الصنف" value={code} onChange={e => setCode(e.target.value)} />
              <input className="input-field !w-64" placeholder="السبب (اختياري)" value={note} onChange={e => setNote(e.target.value)} />
              <button data-tour="analytics-scenarios-exclusion-add" onClick={() => add.mutate()} disabled={!code.trim() || add.isPending}
                className="btn-primary text-xs !py-2 disabled:opacity-40">{add.isPending ? '…' : '+ إضافة'}</button>
              {err && <span className="text-[11px] text-red-600">{err}</span>}
            </div>
          )}
          <p className="text-[10px] text-gray-400 mt-2">
            يُطبَّق فوراً على الحسابات الفورية؛ ويظهر في لوحة المؤشرات والتنبؤ بعد إعادة بناء المجاميع (build_kpi_rollups). لا يؤثر على المبيعات — الربحية فقط.
          </p>
        </div>
      )}
    </div>
  )
}

function horizonText(year, month) {
  const now = new Date()
  const d = (year * 12 + month) - (now.getFullYear() * 12 + now.getMonth() + 1)
  if (d < 0) return 'شهر سابق — مفيد لمقارنة الأرقام بالمحقق فعلاً.'
  if (d === 0) return 'الشهر الجارى — الشهر السابق مكتمل، والجارى يُقدَّر من المحقق حتى الآن.'
  if (d === 1) return 'الشهر القادم — الشهر الجارى (الشهر السابق للهدف) يُقدَّر ويُعلَّم «متوقع».'
  return `بعد ${d} أشهر — الأشهر بين الآن والهدف تُتوقَّع شهراً بشهر وتُعلَّم «متوقع» (الحد الأقصى 6 أشهر).`
}

function defaultTargetMonth() {
  // from the 20th the next month is the one being planned
  const d = new Date()
  if (d.getDate() >= 20) d.setMonth(d.getMonth() + 1, 1)
  return { year: d.getFullYear(), month: d.getMonth() + 1 }
}

function NewScenarioForm({ onDone, preset }) {
  const ym = preset || defaultTargetMonth()
  const { data: refs = {} } = useQuery({ queryKey: ['forecast-references'], queryFn: () => forecastApi.references().then(r => r.data) })
  const [f, setF] = useState({ name: `${MONTHS[ym.month - 1]} ${ym.year}`, year: ym.year, month: ym.month, scope_type: 'branch', model: 'b', seasonality_mode: null })
  const [err, setErr] = useState('')
  const season = f.seasonality_mode ?? refs.engine_seasonality_mode ?? 'none'
  const create = useMutation({
    mutationFn: () => forecastApi.create({ ...f, seasonality_mode: season }),
    onSuccess: (r) => onDone(r.data.id),
    onError: (e) => setErr(Object.values(e?.response?.data || {}).flat().join(' — ') || 'تعذّر الإنشاء'),
  })
  const set = (k, v) => setF(s => ({ ...s, [k]: v }))
  return (
    <div className="bg-white rounded-2xl border border-gray-100 p-4 mb-4 grid gap-2 md:grid-cols-6">
      <input className="input-field" placeholder="اسم السيناريو" value={f.name} onChange={e => set('name', e.target.value)} />
      <select className="input-field" value={f.scope_type} onChange={e => set('scope_type', e.target.value)}>
        {Object.entries(SCOPES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </select>
      <select className="input-field" value={f.month} onChange={e => set('month', +e.target.value)}>
        {MONTHS.map((m, i) => <option key={i} value={i + 1}>{m}</option>)}
      </select>
      <input className="input-field" type="number" value={f.year} onChange={e => set('year', +e.target.value)} />
      <select className="input-field" value={f.model} onChange={e => set('model', e.target.value)}>
        {Object.entries(MODELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </select>
      <select className="input-field" value={season} onChange={e => set('seasonality_mode', e.target.value)} title="الموسمية المستخدمة فى هذا السيناريو">
        {Object.entries(SEASON_MODES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </select>
      <div className="md:col-span-6 text-[11px] text-gray-400">
        {horizonText(f.year, f.month)}
      </div>
      <button data-tour="analytics-scenarios-create" onClick={() => create.mutate()} disabled={!f.name || create.isPending}
        className="btn-primary text-sm md:col-span-6 disabled:opacity-40">
        {create.isPending ? 'جارٍ الإنشاء…' : 'إنشاء'}
      </button>
      {err && <div className="md:col-span-6 text-[11px] text-red-600">{err}</div>}
    </div>
  )
}

function ScenarioDetail({ id, canEdit, onDeleted }) {
  const qc = useQueryClient()
  const inval = () => qc.invalidateQueries({ queryKey: ['forecast-scenarios'] })
  const { data: sc } = useQuery({ queryKey: ['forecast-scenario', id], queryFn: () => forecastApi.get(id).then(r => r.data) })
  const { data: results = [], refetch: refetchResults } = useQuery({
    queryKey: ['forecast-results', id],
    queryFn: () => forecastApi.results(id).then(r => r.data),
    enabled: !!sc && sc.status !== 'draft',
  })
  const applyRefs = useMutation({ mutationFn: () => forecastApi.applyReferences(id), onSuccess: () => qc.invalidateQueries({ queryKey: ['forecast-scenario', id] }) })
  const gen = useMutation({ mutationFn: () => forecastApi.generate(id), onSuccess: () => { qc.invalidateQueries({ queryKey: ['forecast-scenario', id] }); refetchResults(); inval() } })
  const commit = useMutation({ mutationFn: () => forecastApi.commit(id), onSuccess: () => { qc.invalidateQueries({ queryKey: ['forecast-scenario', id] }); inval() } })
  const del = useMutation({ mutationFn: () => forecastApi.remove(id), onSuccess: () => { onDeleted(); inval() } })
  const saveKnobs = useMutation({ mutationFn: (data) => forecastApi.update(id, data) })
  const saveFactors = useMutation({ mutationFn: (rows) => forecastApi.factors(id, rows) })

  // Lifted, editable form state — resynced whenever the scenario changes (after
  // apply-references / generate), so the UI always reflects the current factors.
  const [knobs, setKnobs] = useState(null)
  const [factorRows, setFactorRows] = useState([])
  const [recalcBusy, setRecalcBusy] = useState(false)
  const [rSort, setRSort] = useState({ field: 'target_value', dir: 'desc' })
  const rOnSort = (field) => setRSort(s => s.field === field ? { field, dir: s.dir === 'desc' ? 'asc' : 'desc' } : { field, dir: 'desc' })
  const rCo = useColumnOrder('forecast.scenarios.results', RCOLS)
  useEffect(() => {
    if (!sc) return
    setKnobs({ model: sc.model, incentive_threshold: sc.incentive_threshold,
               benchmark_growth: sc.benchmark_growth, inflation: sc.inflation,
               promotion_lift: sc.promotion_lift, seasonality_mode: sc.seasonality_mode })
    setFactorRows((sc.factors || []).map(f => ({ ...f })))
  }, [sc?.id, sc?.generated_at, sc?.model, sc?.inflation, sc?.seasonality_mode, JSON.stringify(sc?.factors)])

  // "احسب التنبؤ" — PERSIST the current edits (knobs + factors) then generate,
  // so changing a factor or the model is always reflected in the numbers.
  async function recalc() {
    setRecalcBusy(true)
    try {
      if (canEdit && knobs) await saveKnobs.mutateAsync(knobs)
      if (canEdit && factorRows.length) await saveFactors.mutateAsync(factorRows)
      await gen.mutateAsync()
    } finally { setRecalcBusy(false) }
  }

  if (!sc) return <div className="text-gray-400 text-sm py-8 text-center">جارٍ التحميل…</div>

  // group results per KPI → branch rows (sorted) + chain total row
  const metrics = [...new Set(results.map(r => r.metric))]
  const byMetric = metrics.map(m => ({
    metric: m,
    label: results.find(r => r.metric === m)?.metric_label || m,
    members: results.filter(r => r.metric === m && r.scope_key !== 'chain').sort((a, b) => {
      const f = rSort.field
      if (f === 'scope_label') {
        const r = String(a[f] || '').localeCompare(String(b[f] || ''), 'ar')
        return rSort.dir === 'asc' ? r : -r
      }
      const av = Number(a[f] || 0), bv = Number(b[f] || 0)
      return rSort.dir === 'asc' ? av - bv : bv - av
    }),
    chain: results.find(r => r.metric === m && r.scope_key === 'chain'),
  }))

  return (
    <div className="space-y-4">
      <div className="bg-white rounded-2xl border border-gray-100 p-4">
        <div className="flex items-center justify-between mb-3">
          <div>
            <div className="font-bold text-gray-900">{sc.name}</div>
            <div className="text-[11px] text-gray-500 mt-0.5" data-tour="analytics-scenarios-month">
              <span className="font-bold text-blue-700">{MONTHS[sc.month - 1]} {sc.year}</span> · {SCOPES[sc.scope_type] || 'الفروع'} · {sc.seasonality_label}
              <span className="text-gray-400"> — {horizonText(sc.year, sc.month)}</span>
            </div>
          </div>
          {canEdit && <ConfirmButton data-tour="analytics-scenarios-delete" onConfirm={() => del.mutate()} confirmLabel="تأكيد حذف السيناريو؟" armedClassName="text-sm font-bold px-2 py-0.5 rounded bg-red-600 text-white" className="text-gray-300 hover:text-red-500 text-sm">حذف</ConfirmButton>}
        </div>

        {sc.signals_changed_at && (
          <div data-tour="analytics-scenarios-stale" className="mb-3 text-xs rounded-lg px-3 py-2 border bg-amber-50 text-amber-800 border-amber-200 flex flex-wrap items-center gap-2">
            <span>⚠ بيانات الأشهر المرجعية لهذا السيناريو تحدّثت بعد حسابه ({new Date(sc.signals_changed_at).toLocaleString('ar-EG')}) — الأرقام المعروضة قديمة.</span>
            {canEdit && (
              <button onClick={recalc} disabled={recalcBusy} className="mr-auto px-2.5 py-1 rounded-md bg-amber-600 text-white text-[11px] font-bold disabled:opacity-50">
                {recalcBusy ? 'جارٍ الحساب…' : '⚙️ أعد الحساب الآن'}
              </button>
            )}
          </div>
        )}

        {/* global knobs */}
        <GlobalKnobs value={knobs} onChange={setKnobs} canEdit={canEdit} />

        {/* per-metric factors */}
        <FactorTable rows={factorRows} onChange={setFactorRows} canEdit={canEdit}
          season={knobs?.seasonality_mode && knobs.seasonality_mode !== 'none' ? sc.target_season : null} month={sc.month} />

        {canEdit && (
          <div data-tour="analytics-scenarios-actions" className="flex gap-2 mt-4 flex-wrap items-center">
            <button data-tour="analytics-scenarios-apply-references" onClick={() => applyRefs.mutate()} disabled={applyRefs.isPending}
                    title="تطبيق القيم المرجعية (الموسمية + النمو المرجعي + التضخم) على عوامل هذا السيناريو"
                    className="text-sm px-4 py-2 rounded-lg bg-indigo-600 text-white hover:bg-indigo-700 disabled:opacity-40">
              {applyRefs.isPending ? '…' : `📐 تطبيق المرجعية (${MONTHS[sc.month - 1]} ${sc.year})`}
            </button>
            <button data-tour="analytics-scenarios-calculate" onClick={recalc} disabled={recalcBusy} className="btn-primary text-sm disabled:opacity-40">
              {recalcBusy ? 'جارٍ الحساب…' : '⚙️ حفظ واحسب التنبؤ'}
            </button>
            {sc.status !== 'draft' && (
              <ConfirmButton data-tour="analytics-scenarios-approve" onConfirm={() => commit.mutate()} disabled={commit.isPending}
                confirmLabel="اعتماد الأهداف للفروع؟ اضغط ثانية"
                className="text-sm px-4 py-2 rounded-lg bg-emerald-600 text-white hover:bg-emerald-700 disabled:opacity-40">
                {commit.isPending ? 'جارٍ الاعتماد…' : '✅ اعتماد الأهداف'}
              </ConfirmButton>
            )}
            {sc.status === 'committed' && <span className="text-xs text-emerald-600 self-center">تم اعتماد الأهداف — تظهر في لوحة المؤشرات</span>}
          </div>
        )}
      </div>

      {/* results — per KPI: branch rows then total */}
      {sc.status !== 'draft' && results.length > 0 && (
        <div className="bg-white rounded-2xl border border-gray-100 p-4" data-tour="analytics-scenarios-results">
          <div className="flex items-center justify-between mb-1">
            <div className="font-bold text-gray-800 text-sm">
              النتائج حسب {SCOPES[sc.scope_type] || 'الفروع'} ثم الإجمالى
            </div>
            <div className="flex items-center gap-3">
              <ColumnOrderReset isCustom={rCo.isCustom} reset={rCo.reset} />
              <ExportScenarioButton id={id} year={sc.year} month={sc.month} />
            </div>
          </div>
          <p className="text-[11px] text-gray-400 mb-3">
            الهدف = التنبؤ ÷ حد الحافز ({sc.incentive_threshold}) — لكل مؤشر: الفروع ثم الإجمالى.
            {results.some(r => r.lm_projected || r.pm_projected) && <> «متوقع» = شهر لم يكتمل بعد، قيمته تقدير (الشهر الجاري أو شهر قادم) — أعد الحساب بعد اكتماله.</>}
          </p>
          <div className="space-y-5">
            {byMetric.map(({ metric, label, members, chain }) => (
              <div key={metric} className="overflow-x-auto">
                <div className="text-sm font-bold text-gray-800 bg-gray-50 rounded-t-lg px-3 py-1.5 border border-gray-100">{label}</div>
                <table className="w-full text-xs border-x border-b border-gray-100">
                  <thead>
                    <tr className="text-gray-400 bg-gray-50/50 select-none">
                      {rCo.ordered.map(c => (
                        <SortTh key={c.key} onClick={() => rOnSort(c.key)}
                          className={`py-1.5 cursor-pointer hover:text-gray-700 ${c.th}`}
                          colProps={rCo.colProps(c.key)} dropTarget={rCo.dropTarget}>
                          {c.key === 'scope_label' ? (SCOPES[sc.scope_type] || 'الفرع') : c.label}
                          {rSort.field === c.key ? (rSort.dir === 'asc' ? ' ▲' : ' ▼') : ''}
                        </SortTh>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {members.map(r => (
                      <tr key={r.id} className="border-t border-gray-50 hover:bg-gray-50/40">
                        {rCo.ordered.map(c => <td key={c.key} className={c.td}>{c.cell(r)}</td>)}
                      </tr>
                    ))}
                    {chain && (
                      <tr className="border-t-2 border-gray-200 bg-emerald-50/40 font-bold">
                        {rCo.ordered.map(c => <td key={c.key} className={c.chainTd}>{c.chainCell(chain)}</td>)}
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

function ExportScenarioButton({ id, year, month }) {
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  async function run() {
    setBusy(true); setErr('')
    try {
      await downloadExport(() => forecastApi.exportScenario(id),
        `forecast_${year}_${String(month).padStart(2, '0')}.xlsx`)
    } catch (e) { setErr(e?.message || 'تعذّر التصدير') } finally { setBusy(false) }
  }
  return (
    <div className="flex items-center gap-2">
      {err && <span className="text-[11px] text-red-600">{err}</span>}
      <button data-tour="analytics-scenarios-export" onClick={run} disabled={busy}
        className="text-xs px-3 py-1.5 rounded-lg bg-gray-100 hover:bg-gray-200 disabled:opacity-40">
        {busy ? '… جارٍ' : '⬇️ تصدير إكسل'}
      </button>
    </div>
  )
}

function GlobalKnobs({ value, onChange, canEdit }) {
  if (!value) return null
  const set = (k, x) => onChange({ ...value, [k]: x })
  const Field = ({ k, label, step = '0.01' }) => (
    <label className="text-xs text-gray-500">{label}
      <input type="number" step={step} disabled={!canEdit} className="input-field mt-0.5"
        value={value[k] ?? ''} onChange={e => set(k, e.target.value)} />
    </label>
  )
  return (
    <div className="grid grid-cols-2 md:grid-cols-6 gap-2 mb-3 pb-3 border-b border-gray-50" data-tour="analytics-scenarios-knobs">
      <label className="text-xs text-gray-500">النموذج
        <select disabled={!canEdit} className="input-field mt-0.5" value={value.model} onChange={e => set('model', e.target.value)}>
          {Object.entries(MODELS).map(([k, x]) => <option key={k} value={k}>{x}</option>)}
        </select>
      </label>
      <Field k="incentive_threshold" label="حد الحافز (÷)" />
      <Field k="benchmark_growth" label="نمو مرجعي عام" />
      <Field k="inflation" label="التضخم (شهري)" />
      <Field k="promotion_lift" label="رفع العروض" />
      <label className="text-xs text-gray-500" data-tour="analytics-scenarios-season">الموسمية
        <select disabled={!canEdit} className="input-field mt-0.5" value={value.seasonality_mode || 'none'} onChange={e => set('seasonality_mode', e.target.value)}>
          {Object.entries(SEASON_MODES).map(([k, x]) => <option key={k} value={k}>{x}</option>)}
        </select>
      </label>
    </div>
  )
}

const FACTOR_COLS = [
  ['growth_goal', 'هدف النمو (A)'], ['benchmark', 'نمو مرجعي (B)'],
  ['w_lm', 'وزن الشهر السابق'], ['w_pm', 'وزن قبل السابق'],
  ['w_yoy', 'وزن العام السابق'], ['seasonality_index', 'تعديل يدوى (×)'],
]

function FactorTable({ rows, onChange, canEdit, season, month }) {
  const upd = (i, k, val) => onChange(rows.map((r, j) => j === i ? { ...r, [k]: val } : r))
  return (
    <div className="overflow-x-auto" data-tour="analytics-scenarios-factors">
      <table className="w-full text-xs">
        <thead>
          <tr className="text-gray-400 border-b border-gray-100">
            <th className="text-right py-1">المؤشر</th>
            {FACTOR_COLS.map(([k, label]) => <th key={k} className="text-center px-1">{label}</th>)}
            {season && <th className="text-center px-1 text-indigo-500">موسمية {MONTHS[month - 1]} (السلسلة)</th>}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={r.metric} className="border-b border-gray-50">
              <td className="py-1 font-medium text-gray-700">{r.metric_label || REF_LABELS[r.metric] || r.metric}</td>
              {FACTOR_COLS.map(([k]) => (
                <td key={k} className="px-1">
                  <input type="number" step="0.01" disabled={!canEdit}
                    className="w-20 text-center border border-gray-200 rounded px-1 py-0.5"
                    value={r[k] ?? ''} onChange={e => upd(i, k, e.target.value === '' ? null : e.target.value)} />
                </td>
              ))}
              {season && <td className="text-center tabular-nums text-indigo-600">{season[r.metric] ?? '—'}</td>}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="text-[10px] text-gray-400 mt-1">
        A: هدف النمو · B: النمو المرجعي + أوزان الأشهر (يُفضّل مجموعها 1.0). الموسمية تُختار من «الموسمية» أعلاه (والفروع تأخذ نمطها الخاص فى «موسمية كل فرع»)؛ «تعديل يدوى» مُضاعِف إضافى اختيارى (1 = بدون). اضغط «حفظ واحسب التنبؤ» لتطبيق أى تعديل.
      </p>
    </div>
  )
}

function EstChip() {
  return <span className="mr-1 text-[9px] px-1 py-0.5 rounded bg-amber-100 text-amber-700 align-middle" title="شهر لم يكتمل بعد — القيمة تقدير">متوقع</span>
}

const SEASON_MODES = { none: 'بدون موسمية', chain: 'موسمية السلسلة', branch: 'موسمية كل فرع' }

const H_BRANCH_VARIANTS = [
  ['br_b', 'بدون موسمية'],
  ['br_chain', 'موسمية السلسلة'],
  ['br_branch', 'موسمية كل فرع'],
]

const H_VARIANTS = [
  ['b', 'B بدون موسمية'],
  ['b_season', 'B × الموسمية (عند تطبيق المرجعية)'],
  ['b_deseason', 'B بموسمية مصحّحة'],
]

function HorizonAccuracy({ data, labels }) {
  const metrics = Object.keys(data || {})
  if (!metrics.length) return null
  const hasBranch = metrics.some(m => data[m]?.br_b)
  return (
    <div className="mt-4" data-tour="analytics-scenarios-horizon">
      <div className="text-xs font-bold text-gray-700 mb-1">الدقة حسب المدى — WAPE% للتنبؤ قبل الشهر بـ 1 / 2 / 3 أشهر (الإجمالى)</div>
      <HorizonTable data={data} metrics={metrics} labels={labels} variants={H_VARIANTS} />
      {hasBranch && <>
        <div className="text-xs font-bold text-gray-700 mt-3 mb-1">على مستوى الفروع (مجموع أخطاء الفروع — مستوى الأهداف)</div>
        <HorizonTable data={data} metrics={metrics.filter(m => data[m]?.br_b)} labels={labels} variants={H_BRANCH_VARIANTS} />
      </>}
      <p className="text-[10px] text-gray-400 mt-1">
        كل تنبؤ يستخدم فقط البيانات المتاحة وقتها (الأشهر بين آخر شهر مكتمل والشهر المستهدف تُتوقَّع بنفس النموذج).
        اختر وضع الموسمية الذى يفوز هنا من «📐 القيم المرجعية» — ومع تاريخ قصير «بدون موسمية» هو الأدق غالباً.
      </p>
    </div>
  )
}

function HorizonTable({ data, metrics, labels, variants }) {
  const H_VARIANTS = variants
  return (
      <table className="w-full text-xs">
        <thead>
          <tr className="text-gray-400 border-b border-gray-100">
            <th className="text-right py-1">المؤشر</th>
            {H_VARIANTS.map(([k, l]) => <th key={k} className="text-center">{l}</th>)}
          </tr>
        </thead>
        <tbody>
          {metrics.map(m => {
            const row = data[m] || {}
            const h1 = H_VARIANTS.map(([k]) => row[k]?.['1']?.wape).filter(v => v != null)
            const best = h1.length ? Math.min(...h1) : null
            return (
              <tr key={m} className="border-b border-gray-50">
                <td className="py-1.5 font-medium text-gray-700">{labels[m] || REF_LABELS[m] || m}</td>
                {H_VARIANTS.map(([k]) => {
                  const v = row[k] || {}
                  const isBest = best != null && v['1']?.wape === best
                  return (
                    <td key={k} className={`text-center tabular-nums ${isBest ? 'font-bold text-emerald-600' : 'text-gray-500'}`}>
                      {['1', '2', '3'].map(h => v[h]?.wape ?? '—').join(' / ')}
                    </td>
                  )
                })}
              </tr>
            )
          })}
        </tbody>
      </table>
  )
}

function PlanPanel({ canEdit, onCreate }) {
  const [open, setOpen] = useState(true)
  const [expanded, setExpanded] = useState(null)
  const { data: plan, isLoading } = useQuery({
    queryKey: ['forecast-plan'],
    queryFn: () => forecastApi.plan().then(r => r.data),
    staleTime: 5 * 60 * 1000,
  })
  const months = plan?.months || []
  const pctCls = v => v == null ? 'text-gray-300' : v >= 0 ? 'text-emerald-600' : 'text-red-500'
  return (
    <div data-tour="analytics-scenarios-plan" className="bg-white rounded-2xl border border-gray-100 p-4 mb-4">
      <button onClick={() => setOpen(o => !o)} className="text-sm font-bold text-gray-800 flex items-center gap-2">
        <span>{open ? '▾' : '▸'}</span> 📅 الخطة المتجددة (الشهر الجارى + {Math.max(months.length - 1, 0)} أشهر قادمة)
        <span className="text-[11px] text-gray-400 font-normal">— توقع تلقائى، ليس أهدافاً</span>
      </button>
      {open && (
        isLoading ? <div className="text-xs text-gray-400 py-4">جارٍ الحساب…</div> : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="text-gray-400 border-b border-gray-100">
                  <th className="text-right py-1">المؤشر</th>
                  {months.map(m => (
                    <th key={`${m.year}-${m.month}`} className="text-center py-1 whitespace-nowrap">
                      <div className={m.running ? 'text-gray-700' : ''}>{MONTHS[m.month - 1]} {m.year}{m.running ? ' (جارٍ)' : ''}</div>
                      {canEdit && !m.running && (
                        <button data-tour="analytics-scenarios-plan-create" onClick={() => onCreate({ year: m.year, month: m.month })}
                          className="mt-0.5 text-[10px] text-blue-600 hover:underline">+ سيناريو</button>
                      )}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {(plan?.metrics || []).map(r => (
                  <Fragment key={r.metric}>
                    <tr className="border-b border-gray-50 hover:bg-gray-50/40 cursor-pointer"
                        onClick={() => setExpanded(e => e === r.metric ? null : r.metric)}>
                      <td className="py-1.5 font-medium text-gray-700">{expanded === r.metric ? '▾' : '▸'} {r.label}</td>
                      {r.chain.map((v, i) => (
                        <td key={i} className="text-center tabular-nums">
                          <div className={`font-semibold ${months[i]?.running ? 'text-gray-600' : 'text-blue-700'}`}>{fmt(v)}</div>
                          <div className={`text-[10px] ${pctCls(r.yoy[i])}`} title={`نفس الشهر العام السابق: ${fmt(r.last_year[i])}`}>
                            {r.yoy[i] == null ? '—' : `${r.yoy[i] > 0 ? '+' : ''}${r.yoy[i]}%`}
                          </div>
                        </td>
                      ))}
                    </tr>
                    {expanded === r.metric && r.branches.map(b => (
                      <tr key={`${r.metric}-${b.key}`} className="bg-gray-50/40 text-gray-500">
                        <td className="py-1 pr-5">{b.label}</td>
                        {b.values.map((v, i) => <td key={i} className="text-center tabular-nums">{fmt(v)}</td>)}
                      </tr>
                    ))}
                  </Fragment>
                ))}
              </tbody>
            </table>
            <p className="text-[10px] text-gray-400 mt-2">
              الشهر الجارى = المحقق حتى الآن محسوباً لشهر كامل، ممزوجاً بالتوقع بنسبة الأيام الباقية. الأشهر القادمة = Model B (الشهر السابق وقبل السابق ونفس الشهر العام الماضى × النمو المرجعى)، وكل شهر يُبنى على توقع الشهر الذى قبله — والموسمية حسب الوضع المختار فى «📐 القيم المرجعية».
              النسبة تحت الرقم = مقارنة بنفس الشهر العام الماضى. للأهداف: «+ سيناريو» للشهر المطلوب.
            </p>
          </div>
        )
      )}
    </div>
  )
}
