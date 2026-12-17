/**
 * ReplacementCasesPage — بدل الروشتة / شراء أدوية العملاء (doc 25, Phase 0).
 *
 * One row per virtual-supplier purchase (the native entitlement), reconstructed read-only
 * from the SOFTECH mirrors. The outstanding split separates balances that probably were paid
 * by a voucher SOFTECH never linked from balances that are genuinely still owed.
 * Display only — every figure is computed by the backend.
 */
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { replacementApi } from '../api/client'
import useBranchLabels from '../hooks/useBranchLabels'
import { Chip, money } from './supply/supplyUi'
import SortTh from '../components/SortTh'
import useServerSort from '../hooks/useServerSort'
import MultiSelectFilter from '../components/MultiSelectFilter'
import ColumnOrderReset from '../components/ColumnOrderReset'
import useColumnOrder from '../hooks/useColumnOrder'

export const STATUS_TONE = {
  entitlement_active: 'amber', settled: 'blue', reconciled: 'emerald', closed: 'gray',
  reversed: 'rose', cancelled: 'gray', unclaimed: 'rose',
}

/** Entry-first adoption per cut-over branch (owner 2026-10-26): purchases from a case entered
 *  first vs «شراء بدون حالة», and who posted the case-less ones. */
function Adoption({ rows, onUnclaimed }) {
  const bl = useBranchLabels()
  if (!rows?.length) return null
  return (
    <div className="bg-white border border-gray-200 rounded-xl p-3 space-y-2" data-tour="replacement-cases-adoption">
      <div className="text-xs text-gray-500">التسجيل أولاً (كل فاتورة شراء على مورد البدل يجب أن تبدأ بحالة هنا)</div>
      {rows.map((a) => (
        <div key={a.branchcode} className="flex flex-wrap items-center gap-2 text-sm">
          <span className="font-medium">{bl(a.branchcode)}</span>
          <span className="text-[11px] text-gray-500">منذ {a.from}</span>
          <Chip tone="emerald">سُجلت أولاً {a.entered_first}</Chip>
          <button onClick={() => onUnclaimed(a.branchcode)}>
            <Chip tone={a.unclaimed ? 'rose' : 'gray'}>بدون حالة {a.unclaimed} · {money(a.unclaimed_value)}</Chip>
          </button>
          <Chip tone="gray">نسبة الالتزام {a.rate == null ? '—' : `${a.rate}%`}</Chip>
          {a.unclaimed_by_user.map((u) => (
            <span key={u.usercode} className="text-[11px] text-gray-600">{u.label}: {u.n}</span>
          ))}
        </div>
      ))}
    </div>
  )
}
export const SEV_TONE = { info: 'blue', warning: 'amber', high: 'rose', critical: 'rose' }
export const SEV_LABEL = { info: 'معلومة', warning: 'تحذير', high: 'مرتفع', critical: 'حرج' }
const SUPPLIERS = [['4472', '25%'], ['4471', '30%'], ['4470', '40%'], ['4469', '50%'], ['3068', 'عام'], ['4069', 'عام 50%']]
const SUPPLIER_OPTIONS = SUPPLIERS.map(([c, l]) => ({ code: c, name: `${c} — ${l}` }))
const STATUS_OPTIONS = [
  { code: 'unclaimed', name: 'شراء بدون حالة' }, { code: 'entitlement_active', name: 'رصيد قائم' },
  { code: 'settled', name: 'مستهلكة (تحتاج مراجعة)' }, { code: 'reconciled', name: 'مطابقة' },
]

function Kpi({ label, value, sub, tone = 'text-gray-900' }) {
  return (
    <div className="bg-white border border-gray-200 rounded-xl px-4 py-3 min-w-[150px] flex-1">
      <div className="text-[11px] text-gray-500">{label}</div>
      <div className={`text-xl font-bold tabular-nums ${tone}`}>{value}</div>
      {sub && <div className="text-[11px] text-gray-500 mt-0.5">{sub}</div>}
    </div>
  )
}

// one entry per column: [header, ordering key, type] in `sort`; the ⚠ column (open exceptions) is sortable too.
// Default order as before; each user may drag their own.
const COLUMNS = [
  { key: 'number', label: 'الحالة', sort: ['number', 'text'], cell: c => <td key="number" className="px-3 py-2 font-mono text-xs whitespace-nowrap">{c.number}</td> },
  { key: 'patient', label: 'المريض', sort: ['patient_name', 'text'], cell: c => (
    <td key="patient" className="px-3 py-2">
      <div className="text-gray-900">{c.patient_name || <span className="text-gray-400">غير معروف</span>}</div>
      <div className="text-[11px] text-gray-500 font-mono">{c.softech_pic}</div>
    </td>) },
  { key: 'branch', label: 'الفرع', sort: ['branch', 'text'], cell: c => <td key="branch" className="px-3 py-2 text-xs whitespace-nowrap">{c.branch_name}</td> },
  { key: 'supplier', label: 'المورد', sort: ['supplier_personcode', 'text'], cell: c => (
    <td key="supplier" className="px-3 py-2 text-xs whitespace-nowrap" title={c.supplier_name}>
      {c.supplier_personcode}
      {c.applied_deduction_pct != null && <span className="text-gray-500"> · خصم {Number(c.applied_deduction_pct).toFixed(1)}%</span>}
    </td>) },
  { key: 'purchase', label: 'فاتورة الشراء', sort: ['purchase_date', 'date'], cell: c => (
    <td key="purchase" className="px-3 py-2 text-xs whitespace-nowrap font-mono">{c.purchase_docnumber} <span className="text-gray-400">{c.purchase_date}</span></td>) },
  { key: 'entitlement', label: 'الرصيد', sort: ['entitlement', 'number'], cell: c => <td key="entitlement" className="px-3 py-2 tabular-nums">{money(c.entitlement)}</td> },
  { key: 'products', label: 'منتجات', sort: ['redeemed_products', 'number'], cell: c => <td key="products" className="px-3 py-2 tabular-nums text-emerald-700">{money(c.redeemed_products)}</td> },
  { key: 'cash', label: 'نقدي', sort: ['redeemed_cash', 'number'], cell: c => <td key="cash" className="px-3 py-2 tabular-nums text-indigo-700">{money(c.redeemed_cash)}</td> },
  { key: 'unclassified', label: 'غير مصنّف', sort: ['redeemed_unclassified', 'number'], cell: c => (
    <td key="unclassified" className="px-3 py-2 tabular-nums text-amber-700">{Number(c.redeemed_unclassified) ? money(c.redeemed_unclassified) : '—'}</td>) },
  { key: 'outstanding', label: 'المتبقي', sort: ['outstanding', 'number'], cell: c => (
    <td key="outstanding" className={`px-3 py-2 tabular-nums font-semibold ${Number(c.outstanding) > 0.01 ? 'text-rose-700' : 'text-gray-400'}`}>{money(c.outstanding)}</td>) },
  { key: 'status', label: 'الوضع', sort: ['status', 'number'], cell: c => <td key="status" className="px-3 py-2"><Chip tone={STATUS_TONE[c.status]}>{c.status_label}</Chip></td> },
  { key: 'confidence', label: 'الثقة', sort: ['link_confidence', 'number'], cell: c => (
    <td key="confidence" className="px-3 py-2 text-xs">{{ high: 'عالية', medium: 'متوسطة', low: 'منخفضة' }[c.link_confidence] || '—'}</td>) },
  { key: 'exceptions', label: '⚠', sort: ['open_exceptions', 'number'], cell: c => (
    <td key="exceptions" className="px-3 py-2">{c.open_exceptions ? <Chip tone={SEV_TONE[c.max_severity]}>{c.open_exceptions}</Chip> : ''}</td>) },
]

export default function ReplacementCasesPage() {
  const nav = useNavigate()
  // supplier + status are multi-select (arrays, [] = all); sent as one comma list
  const [f, setF] = useState({ q: '', branch: '', supplier: [], status: [], open_balance: '', has_exceptions: '',
                               exception_type: '', page: 1 })
  const set = (k, v) => setF((s) => ({ ...s, [k]: v, page: k === 'page' ? v : 1 }))
  const params = Object.fromEntries(Object.entries(f)
    .map(([k, v]) => [k, Array.isArray(v) ? v.join(',') : v])
    .filter(([, v]) => v !== '' && v !== null))
  const { page, ...filterOnly } = params

  const summary = useQuery({ queryKey: ['replacement-summary', filterOnly],
                             queryFn: () => replacementApi.summary(filterOnly).then((r) => r.data) })
  // paged list → the server sorts every case (not just this page); the summary tiles ignore the sort
  const [ordering, setOrdering] = useState('')
  const { headerProps } = useServerSort(ordering, (o) => { setOrdering(o); setF((x) => ({ ...x, page: 1 })) }, {
    allowed: COLUMNS.map((c) => c.sort[0]),
  })
  const co = useColumnOrder('replacement.cases', COLUMNS)
  const listParams = ordering ? { ...params, ordering } : params
  const list = useQuery({ queryKey: ['replacement-list', listParams], placeholderData: keepPreviousData,
                          queryFn: () => replacementApi.list(listParams).then((r) => r.data) })
  const s = summary.data
  const t = s?.totals || {}
  const split = s?.outstanding_split || {}
  const rows = list.data?.results || []
  const pages = Math.max(1, Math.ceil((list.data?.count || 0) / 50))

  return (
    <div className="p-4 space-y-4" dir="rtl">
      <div className="flex items-baseline justify-between gap-3 flex-wrap">
        <div>
          <h1 className="text-xl font-bold text-gray-900">🔁 بدل الروشتة وشراء أدوية العملاء</h1>
          <p className="text-xs text-gray-500">
            كل حالة = فاتورة شراء من مورد شركات/مورد عام (الرصيد) + فاتورة التعاقد + سندات الصرف + فواتير المنتجات.
            الحالة تُسجَّل هنا أولاً ثم تُنفَّذ المستندات؛ المطابقة مع SOFTECH تتحقق منها يومياً.
          </p>
        </div>
        <button onClick={() => nav('/replacement/new')} data-tour="replacement-cases-new" className="px-4 py-2 rounded-lg bg-blue-600 text-white text-sm">➕ حالة جديدة</button>
        {s?.last_run && (
          <span className="text-[11px] text-gray-500">
            آخر إعادة بناء: {String(s.last_run.finished_at || s.last_run.started_at).slice(0, 16).replace('T', ' ')}
            {' · '}{s.last_run.counts?.invoices ?? 0} فاتورة
          </span>
        )}
      </div>

      <div className="flex gap-3 flex-wrap" data-tour="replacement-cases-kpis">
        <Kpi label="عدد الحالات" value={t.n ?? '—'} sub={`قيمة الأرصدة ${money(t.entitlement)}`} />
        <Kpi label="صُرف منتجات" value={money(t.redeemed_products)} tone="text-emerald-700" />
        <Kpi label="صُرف نقداً" value={money(t.redeemed_cash)} tone="text-indigo-700" />
        <Kpi label="صرف غير مصنّف" value={money(t.redeemed_unclassified)} tone="text-amber-700"
             sub="سندات تحتاج تأكيد فواتير المنتجات" />
        <Kpi label="رصيد قائم فعلاً" value={money(split.genuinely_open)} tone="text-rose-700"
             sub={`${split.open_cases ?? 0} حالة برصيد`} />
        <Kpi label="قائم — يُحتمل سداده بسند غير مربوط" value={money(split.likely_paid_unlinked)} tone="text-sky-700"
             sub="انظر «سداد الموردين»" />
      </div>

      <Adoption rows={s?.adoption} onUnclaimed={(b) => setF((x) => ({ ...x, branch: b, status: ['unclaimed'], page: 1 }))} />

      {!!s?.exceptions?.length && (
        <div className="flex gap-2 flex-wrap items-center" data-tour="replacement-cases-exceptions">
          <span className="text-xs text-gray-500">الاستثناءات المفتوحة:</span>
          {s.exceptions.map((e) => (
            <button key={`${e.exception_type}-${e.severity}`} onClick={() => set('exception_type',
              f.exception_type === e.exception_type ? '' : e.exception_type)}>
              <Chip tone={f.exception_type === e.exception_type ? 'violet' : SEV_TONE[e.severity]}>
                {e.label} · {e.n}
              </Chip>
            </button>
          ))}
        </div>
      )}

      <div className="flex gap-2 flex-wrap items-center bg-white border border-gray-200 rounded-xl p-3" data-tour="replacement-cases-filters">
        <input value={f.q} onChange={(e) => set('q', e.target.value)} placeholder="بحث: رقم حالة، PIC، اسم، موبايل، أي رقم مستند، كود صنف…"
               className="border border-gray-300 rounded-lg px-3 py-1.5 text-sm flex-1 min-w-[260px]" />
        <input value={f.branch} onChange={(e) => set('branch', e.target.value)} placeholder="فرع"
               className="border border-gray-300 rounded-lg px-2 py-1.5 text-sm w-20" />
        <MultiSelectFilter dataTour="replacement-cases-supplier" options={SUPPLIER_OPTIONS} selected={f.supplier}
                           onChange={(v) => set('supplier', v)} allLabel="كل الموردين" showCode={false} className="w-[160px]" />
        <MultiSelectFilter dataTour="replacement-cases-status" options={STATUS_OPTIONS} selected={f.status}
                           onChange={(v) => set('status', v)} allLabel="كل الحالات" showCode={false}
                           className="w-[180px]" menuClassName="min-w-[220px]" />
        <label data-tour="replacement-cases-open-balance" className="text-xs flex items-center gap-1">
          <input type="checkbox" checked={f.open_balance === '1'} onChange={(e) => set('open_balance', e.target.checked ? '1' : '')} />
          برصيد فقط
        </label>
        <label data-tour="replacement-cases-with-exceptions" className="text-xs flex items-center gap-1">
          <input type="checkbox" checked={f.has_exceptions === '1'} onChange={(e) => set('has_exceptions', e.target.checked ? '1' : '')} />
          باستثناءات فقط
        </label>
      </div>

      {co.isCustom && <div className="text-left"><ColumnOrderReset isCustom={co.isCustom} reset={co.reset} /></div>}
      <div className="bg-white border border-gray-200 rounded-xl overflow-x-auto" data-tour="replacement-cases-table">
        <table className="w-full text-sm">
          <thead className="bg-gray-50 text-[11px] text-gray-500">
            <tr>
              {co.ordered.map((c) => (
                <SortTh key={c.key} {...headerProps(...c.sort)} className="px-3 py-2 text-right font-medium whitespace-nowrap"
                        colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
              ))}
            </tr>
          </thead>
          <tbody>
            {list.isLoading && <tr><td colSpan={co.ordered.length} className="p-6 text-center text-gray-400">جارٍ التحميل…</td></tr>}
            {!list.isLoading && !rows.length && (
              <tr><td colSpan={co.ordered.length} className="p-6 text-center text-gray-400">لا توجد حالات — شغّل إعادة البناء أو غيّر الفلاتر.</td></tr>
            )}
            {rows.map((c) => (
              <tr key={c.id} onClick={() => nav(`/replacement/${c.id}`)}
                  className="border-t border-gray-100 hover:bg-gray-50 cursor-pointer">
                {co.ordered.map((col) => col.cell(c))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="flex items-center gap-2 justify-center text-sm" data-tour="replacement-cases-pager">
        <button disabled={f.page <= 1} onClick={() => set('page', f.page - 1)} className="px-3 py-1 border rounded-lg disabled:opacity-40">السابق</button>
        <span className="text-gray-600">صفحة {f.page} من {pages} · {list.data?.count ?? 0} حالة</span>
        <button disabled={f.page >= pages} onClick={() => set('page', f.page + 1)} className="px-3 py-1 border rounded-lg disabled:opacity-40">التالي</button>
      </div>
    </div>
  )
}
