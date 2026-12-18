/**
 * StockAuditPage — تدقيق حركات المخزون (doc 32). Route /stock-audit.
 *
 * Findings from the deterministic checks over the SOFTECH stock-movement mirror. The server
 * decides everything (who sees which branch, who may review, thresholds); this page only
 * shows the result and sends the user's choices. Review happens inline — no modals.
 *
 * Tabs: summary · sales (checks 1–3) · adjustments (check 5 + per-user ranking) · settings.
 * C13: «📋 مهمة + جرد» turns a finding (or the ticked ones) into a task for the branch and a count of
 * just its items; closing that count closes the finding. The server picks the owner and enforces it all.
 */
import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { exportJobsApi, stockAuditApi } from '../api/client'
import useExportJob from '../hooks/useExportJob'
import ExportJobStatus from '../components/ExportJobStatus'
import DataFreshnessBar from '../components/DataFreshnessBar'
import DataTable from '../components/DataTable'
import SharedSortTh from '../components/SortTh'
import ColumnOrderReset from '../components/ColumnOrderReset'
import useColumnOrder from '../hooks/useColumnOrder'
import useGridKeyboard from '../hooks/useGridKeyboard'
import useHelpTab from '../help/useHelpTab'
import MultiSelectFilter from '../components/MultiSelectFilter'
import BranchMultiSelect from '../components/BranchMultiSelect'
import DiscountPolicyTab from '../components/stockAudit/DiscountPolicyTab'
import useRowSelection from '../hooks/useRowSelection'
import useActedRows from '../hooks/useActedRows'
import SelectAllBox from '../components/SelectAllBox'
import SelectionBar from '../components/SelectionBar'
import { settleBulk } from '../utils/bulkSettle'

const getKey = r => r.id
// Both bulk endpoints name every refused finding ({id, reason}). If the answer does not add up to the
// ids we sent, we cannot tell which rows went through: report counts only (settleBulk unticks all).
function resultOf(sent, handled, skipped) {
  if (handled.length + skipped.length !== sent.length) {
    return { done: [], failed: [], partial: { ok: handled.length, skipped: sent.length - handled.length } }
  }
  return { done: handled, failed: skipped.map(x => ({ id: x.id, detail: x.reason })) }
}

const TABS = [
  { key: 'summary',     label: '📊 ملخص' },
  { key: 'sales',       label: '🧾 المبيعات والأسعار' },
  { key: 'adjustments', label: '⚖️ تسويات المخزون' },
  { key: 'availability', label: '📦 توافر المخزون' },
  { key: 'returns',     label: '↩️ المرتجعات' },
  { key: 'timing',      label: '🕘 مواعيد الإدخال' },
  { key: 'discount_policy', label: '💸 خصم فوق السياسة (غير معتمد)' },
  { key: 'settings',    label: '⚙️ الإعدادات' },
]
const STATUS = {
  open:      { label: 'مفتوح',        cls: 'bg-amber-50 text-amber-800 border-amber-200' },
  escalated: { label: 'تم التصعيد',   cls: 'bg-red-50 text-red-700 border-red-200' },
  reviewed:  { label: 'تمت المراجعة', cls: 'bg-emerald-50 text-emerald-700 border-emerald-200' },
  dismissed: { label: 'تم التجاهل',   cls: 'bg-gray-100 text-gray-600 border-gray-200' },
}
const SEVERITY = {
  critical: { label: 'حرج',    dot: 'bg-red-500' },
  warning:  { label: 'تنبيه',  dot: 'bg-amber-500' },
  info:     { label: 'معلومة', dot: 'bg-sky-500' },
}
// branch / status / severity / channel are multi-select arrays ([] = all); the server reads comma lists
const STATUS_OPTIONS = Object.entries(STATUS).map(([code, s]) => ({ code, name: s.label }))
const SEVERITY_OPTIONS = Object.entries(SEVERITY).map(([code, s]) => ({ code, name: s.label }))
const csv = v => (Array.isArray(v) ? v.join(',') : v) || undefined
const MOVE_LABEL = { reviewed: '✔ تمت المراجعة', dismissed: 'تجاهل', escalated: '⬆ تصعيد', open: '↺ إعادة فتح' }
const DOC = { '115': 'بيع', '30': 'مرتجع', '10': 'شراء', '50': 'فائض جرد', '150': 'عجز جرد', '160': 'هالك',
              '125': 'صرف لفرع', '25': 'استلام من فرع', '80': 'حجز', '180': 'تسليم حجز' }
const PARAM_LABEL = {
  min_loss_pct: 'أقل نسبة خسارة %', min_loss_egp: 'أقل خسارة (ج.م)',
  critical_loss_pct: 'حرج من نسبة %', critical_loss_egp: 'حرج من قيمة (ج.م)',
  excluded_personcodes: 'عملاء مستبعدون (أكواد)', excluded_channel_buckets: 'قنوات مستبعدة',
  window_min: 'خلال (دقيقة)', cross_doc_min_lines: 'أقل عدد سطور للمستند',
  include_same_document: 'تكرار السطر داخل نفس المستند', doccodes: 'أنواع المستندات',
  ratio: 'نسبة الأعلى للأقل أكبر من', warning_ratio: 'تنبيه من نسبة', min_price_egp: 'تجاهل سعر أقل من (ج.م)',
  count: 'عدد المرات', days: 'خلال (يوم)', single_egp: 'تسوية واحدة من (ج.م)', critical_egp: 'حرج من (ج.م)',
  change_pct: 'تغيّر أكبر من %', warning_pct: 'تنبيه من تغيّر %', lookback_days: 'مقارنة بشراء خلال (يوم)',
  same_supplier_only: 'نفس المورد فقط', excluded_suppliers: 'موردون مستبعدون (أكواد)',
  min_monthly_qty: 'أقل معدل بيع شهري', qty_tolerance: 'سماحية الكمية', hours: 'خلال (ساعة) من الجرد',
  grace_min: 'سماح (دقيقة)', warning_after_min: 'تنبيه بعد (دقيقة) خارج المواعيد',
  excluded_users: 'مستخدمو SOFTECH مستبعدون',
  tolerance_pct: 'سماح (نقطة %)', min_excess_egp: 'أقل زيادة (ج.م)', critical_excess_egp: 'حرج من زيادة (ج.م)',
  excluded_channels: 'قنوات مستبعدة (أكواد)', class_discounts: 'خصم الفئة لكل قناة (قناة:نسبة)',
}

const CODES_HINT = { doccodes: 'فارغ = كل أنواع المستندات', excluded_personcodes: 'مثال: 4785, 4283',
                     excluded_channel_buckets: 'مثال: credit', excluded_suppliers: 'مثال: 4469, 4470',
                     excluded_users: 'مثال: 1509', excluded_channels: 'مثال: 10, 16, 17',
                     class_discounts: 'مثال: 30:12, 11:5' }

const fmt = (v, d = 2) => (v == null || v === '' ? '—'
  : Number(v).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d }))
const fmtInt = v => Number(v || 0).toLocaleString('en-US')
const fmtTime = v => (v ? new Date(v).toLocaleString('en-GB', { dateStyle: 'short', timeStyle: 'short' }) : '—')
const isoDay = d => d.toISOString().slice(0, 10)
const daysAgo = n => { const d = new Date(); d.setDate(d.getDate() - n); return isoDay(d) }

function errText(e) {
  return e?.response?.data?.detail || 'حدث خطأ — حاول مرة أخرى'
}

// ── Header: freshness + refresh ───────────────────────────────────────────────

function RefreshButton() {
  const qc = useQueryClient()
  const [msg, setMsg] = useState('')
  const runs = useQuery({ queryKey: ['stock-audit-runs'], queryFn: () => stockAuditApi.runs().then(r => r.data),
                          refetchInterval: q => (q.state.data?.refreshing ? 4000 : false) })
  const busy = runs.data?.refreshing
  const start = useMutation({
    mutationFn: () => stockAuditApi.refresh(),
    onSuccess: () => { setMsg(''); qc.invalidateQueries({ queryKey: ['stock-audit-runs'] }) },
    onError: e => setMsg(errText(e)),
  })
  // when a refresh finishes, reload every stock-audit query (findings, summary, freshness)
  const wasBusy = useRef(false)
  useEffect(() => {
    if (wasBusy.current && !busy) {
      qc.invalidateQueries({ queryKey: ['stock-audit'] })
      qc.invalidateQueries({ queryKey: ['data-freshness'] })
    }
    wasBusy.current = !!busy
  }, [busy, qc])
  return (
    <div className="flex items-center gap-2">
      <button data-tour="stock-audit-main-refresh" onClick={() => start.mutate()} disabled={busy || start.isPending}
        className="px-3 py-1.5 rounded-md bg-primary text-white text-xs font-bold disabled:opacity-50">
        {busy ? '⏳ جارٍ التحديث من SOFTECH…' : '🔄 تحديث الآن'}
      </button>
      {msg && <span className="text-xs text-red-600">{msg}</span>}
    </div>
  )
}

// ── Filters ───────────────────────────────────────────────────────────────────

function Filters({ f, setF, branches, channels = [], showStatus = true }) {
  const set = (k, v) => setF(p => ({ ...p, [k]: v }))
  return (
    <div className="flex flex-wrap items-end gap-2 mb-3 text-sm" data-tour="stock-audit-main-filters">
      <label className="flex flex-col text-xs text-gray-500">من
        <input type="date" value={f.from} onChange={e => set('from', e.target.value)}
          className="mt-0.5 border border-gray-200 rounded-md px-2 py-1 text-sm bg-white" />
      </label>
      <label className="flex flex-col text-xs text-gray-500">إلى
        <input type="date" value={f.to} onChange={e => set('to', e.target.value)}
          className="mt-0.5 border border-gray-200 rounded-md px-2 py-1 text-sm bg-white" />
      </label>
      {branches.length > 1 && (
        <div className="flex flex-col text-xs text-gray-500">الفرع
          <BranchMultiSelect className="mt-0.5 w-44" valueKey="code" selected={f.branch} onChange={v => set('branch', v)}
            branches={branches.map(b => ({ id: b.branchcode, softech_branch_id: b.branchcode, name_ar: b.branch_name?.ar }))} />
        </div>
      )}
      {showStatus && (
        <>
          <div className="flex flex-col text-xs text-gray-500">الحالة
            <MultiSelectFilter className="mt-0.5 w-40" options={STATUS_OPTIONS} selected={f.status}
              onChange={v => set('status', v)} allLabel="الكل" showCode={false} />
          </div>
          <div className="flex flex-col text-xs text-gray-500">الخطورة
            <MultiSelectFilter className="mt-0.5 w-32" options={SEVERITY_OPTIONS} selected={f.severity}
              onChange={v => set('severity', v)} allLabel="الكل" showCode={false} />
          </div>
          {channels.length > 0 && (
            <div className="flex flex-col text-xs text-gray-500" data-tour="stock-audit-main-channel">قناة البيع
              <MultiSelectFilter className="mt-0.5 w-40" options={channels.map(c => ({ code: c.code, name: c.label }))}
                selected={f.channel} onChange={v => set('channel', v)} allLabel="كل القنوات" showCode={false} />
            </div>
          )}
          <label className="flex flex-col text-xs text-gray-500 grow min-w-[180px]">بحث
            <input value={f.q} onChange={e => set('q', e.target.value)} placeholder="كود صنف، اسم، رقم مستند…"
              className="mt-0.5 border border-gray-200 rounded-md px-2 py-1 text-sm bg-white" />
          </label>
        </>
      )}
    </div>
  )
}

// ── Summary tab ───────────────────────────────────────────────────────────────

function SummaryTab({ f, onOpenRule }) {
  const params = { from: f.from, to: f.to, branch: csv(f.branch) }
  const { data, isLoading, error } = useQuery({
    queryKey: ['stock-audit', 'summary', params], queryFn: () => stockAuditApi.summary(params).then(r => r.data) })
  if (isLoading) return <div className="py-12 text-center text-gray-400">جاري التحميل…</div>
  if (error) return <div className="py-12 text-center text-red-600">{errText(error)}</div>
  const rules = data.rules
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4" data-tour="stock-audit-main-cards">
        {rules.map(r => {
          const delta = r.total - r.previous_total
          return (
            <button key={r.code} onClick={() => onOpenRule(r.code)}
              className="text-right bg-white border border-gray-200 rounded-xl p-4 hover:border-primary/50 transition">
              <div className="text-xs text-gray-500">فحص {r.number}</div>
              <div className="font-bold text-gray-900">{r.name_ar}</div>
              <div className="mt-2 flex items-baseline gap-2">
                <span className="text-2xl font-bold text-gray-900">{fmtInt(r.open)}</span>
                <span className="text-xs text-gray-500">مفتوحة</span>
                {r.critical_open > 0 && <span className="text-xs font-bold text-red-600">· {fmtInt(r.critical_open)} حرجة</span>}
              </div>
              <div className="text-xs text-gray-500 mt-1">{fmt(r.value_open)} ج.م · إجمالي الفترة {fmtInt(r.total)}
                <span className={delta > 0 ? 'text-red-600' : 'text-emerald-600'}> ({delta > 0 ? '+' : ''}{fmtInt(delta)} عن الفترة السابقة)</span>
              </div>
            </button>
          )
        })}
      </div>
      <div className="bg-white rounded-xl border border-gray-200" data-tour="stock-audit-main-matrix">
        <MatrixGrid rules={rules} branches={data.branches} onOpenRule={onOpenRule} />
      </div>
    </div>
  )
}

function MatrixGrid({ rules, branches, onOpenRule }) {
  const rows = useMemo(() => branches.map(b => ({
    ...b, name: b.branch_name?.ar || b.branchcode,
    ...Object.fromEntries(rules.map(r => [`r_${r.code}`, b.per_rule[r.code] || 0])),
  })), [branches, rules])
  const columns = useMemo(() => [
    { key: 'name', label: 'الفرع', width: 150, cellClass: 'font-medium text-gray-900' },
    ...rules.map(r => ({
      key: `r_${r.code}`, label: r.name_ar, type: 'integer', width: 120, align: 'center',
      render: (v, b) => (v
        ? <button className="text-primary font-bold hover:underline" onClick={() => onOpenRule(r.code, b.branchcode)}>{fmtInt(v)}</button>
        : <span className="text-gray-300">—</span>),
    })),
    { key: 'open', label: 'المفتوحة', type: 'integer', width: 100, align: 'center', cellClass: 'font-bold', render: v => fmtInt(v) },
    { key: 'value_open', label: 'القيمة (ج.م)', type: 'currency', width: 130, align: 'center', render: v => fmt(v) },
  ], [rules, onOpenRule])
  return (
    <DataTable gridKey="stock_audit.matrix" columns={columns} rows={rows} rowKey={b => b.branchcode} stickyHeader={false}
      defaultSort={{ key: 'value_open', dir: 'desc' }}
      emptyLabel="✅ لا توجد ملاحظات مفتوحة في هذه الفترة" />
  )
}

// ── Findings grid (sales + adjustments tabs) ──────────────────────────────────

const EVIDENCE_COLUMNS = [
  { key: 'docnumber', label: 'المستند', type: 'integer', width: 150, render: (v, l) => `${DOC[l.doccode] || l.doccode} ${v}` },
  { key: 'trans_time', label: 'الوقت', width: 130, render: v => fmtTime(v) },
  { key: 'itemcode', label: 'الصنف', width: 90 },
  { key: 'qty', label: 'الكمية', type: 'number', width: 80, render: v => fmt(v, 2) },
  { key: 'price', label: 'السعر', type: 'number', width: 90, render: v => fmt(v) },
  { key: 'cost', label: 'التكلفة', type: 'number', width: 90, render: v => fmt(v) },
  { key: 'newqty', label: 'الرصيد بعده', type: 'number', width: 100, render: v => fmt(v, 2) },
  { key: 'usercode', label: 'المستخدم', width: 90 },
]

function EvidenceLines({ ev }) {
  const lines = ev?.lines || (ev?.line ? [ev.line] : [])
  if (!lines.length) return null
  return (
    <div className="mt-2 bg-white rounded-lg border border-gray-100">
      <DataTable gridKey="stock_audit.evidence" columns={EVIDENCE_COLUMNS} rows={lines} stickyHeader={false} />
    </div>
  )
}

// C13 — the finding's task + targeted count (server decides owner, scope and the one-open-task rule)
const TASKABLE = new Set(['open', 'escalated'])
const OUTCOME = { match: 'الجرد مطابق', variance: 'الجرد به فروق', cancelled: 'أُلغيت' }

function TaskLine({ finding, canMake, pending, onMake }) {
  const t = finding.task
  if (t && t.status === 'open') {
    return (
      <div className="flex flex-wrap items-center gap-2 text-xs" data-tour="stock-audit-main-task">
        <span className="px-2 py-0.5 rounded-full border border-primary/30 bg-primary/5 text-primary font-bold">📋 مهمة مفتوحة</span>
        <Link to={`/tasks/${t.task_id}`} className="text-primary font-bold hover:underline">{t.task_number}</Link>
        <span className="text-gray-600">{t.assigned_to || 'بدون مسؤول'}</span>
        {t.count_session_id && (
          <Link to={`/stock-count?session=${t.count_session_id}`} className="text-primary hover:underline">جرد #{t.count_session_id}</Link>
        )}
      </div>
    )
  }
  if (!canMake || !TASKABLE.has(finding.status)) {
    return t ? <div className="text-xs text-gray-500">آخر مهمة {t.task_number}: {OUTCOME[t.outcome] || t.outcome}</div> : null
  }
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs" data-tour="stock-audit-main-task">
      <button disabled={pending} onClick={onMake}
        className="px-2.5 py-1 rounded-md text-xs font-bold border border-primary/40 bg-white text-primary disabled:opacity-50">
        📋 مهمة + جرد مستهدف
      </button>
      {t && <span className="text-gray-500">آخر مهمة {t.task_number}: {OUTCOME[t.outcome] || t.outcome}</span>}
    </div>
  )
}

function ReviewBar({ statuses, onMove, pending, compact }) {
  const [note, setNote] = useState('')
  if (!statuses?.length) return null
  return (
    <div className="flex flex-wrap items-center gap-2">
      <input value={note} onChange={e => setNote(e.target.value)} placeholder="ملاحظة (مطلوبة للتجاهل والتصعيد)"
        className="border border-gray-200 rounded-md px-2 py-1 text-xs bg-white min-w-[220px] grow" />
      {statuses.map(s => (
        <button key={s} disabled={pending} onClick={() => onMove(s, note, () => setNote(''))}
          className={`px-2.5 py-1 rounded-md text-xs font-bold border disabled:opacity-50 ${
            s === 'reviewed' ? 'bg-emerald-600 text-white border-emerald-600'
              : s === 'escalated' ? 'bg-white text-red-700 border-red-300'
                : 'bg-white text-gray-700 border-gray-300'}`}>
          {MOVE_LABEL[s]}
        </button>
      ))}
    </div>
  )
}

// Server-side sort keys (stock_audit/views.py SORTS). Numbers/dates open descending, text ascending.
// Movable columns (grid wave 2): every user may drag their own order; the tick column stays first.
const FINDING_COLUMNS = [
  { key: 'rule', label: 'الفحص', cell: r => (
    <td className="px-2 py-2 whitespace-nowrap">
      <span className="inline-flex items-center gap-1.5">
        <span className={`w-2 h-2 rounded-full ${SEVERITY[r.severity]?.dot}`} title={SEVERITY[r.severity]?.label} />
        {r.rule.name_ar}
      </span>
    </td>) },
  { key: 'branch', label: 'الفرع', cell: r => <td className="px-2 py-2 whitespace-nowrap">{r.branch_name?.ar}</td> },
  { key: 'item', label: 'الصنف', cell: r => (
    <td className="px-2 py-2"><div dir="auto" className="font-medium text-gray-900 truncate max-w-[260px] text-right">{r.item_name || r.itemcode}</div>
      <div className="text-[11px] text-gray-400">{r.itemcode}</div></td>) },
  { key: 'account', label: 'القناة / الحساب', cell: r => (
    <td className="px-2 py-2">{r.sales
      ? <><div className="font-medium text-gray-900 whitespace-nowrap">{r.sales.channel_label || '—'}</div>
          <div dir="auto" className="text-[11px] text-gray-500 truncate max-w-[220px] text-right" title={r.sales.account_name}>
            {r.sales.account_name || r.sales.account_code}</div></>
      : <span className="text-gray-300">—</span>}</td>) },
  { key: 'pic', label: 'العميل (PIC)', sortable: false, cell: r => (
    <td className="px-2 py-2">{r.sales?.pic
      ? <><div dir="auto" className="text-gray-900 truncate max-w-[200px] text-right">{r.sales.pic_name || '—'}</div>
          <div className="text-[11px] text-gray-400">{r.sales.pic}</div></>
      : <span className="text-gray-300">{r.sales ? 'بدون PIC' : '—'}</span>}</td>) },
  { key: 'value', label: 'القيمة (ج.م)', align: 'text-left', firstDesc: true,
    cell: r => <td className="px-2 py-2 text-left font-bold whitespace-nowrap">{fmt(r.value_egp)}</td> },
  { key: 'status', label: 'الحالة', cell: (r, x) => (
    <td className="px-2 py-2 whitespace-nowrap"><span className={`px-2 py-0.5 rounded-full border text-[11px] ${STATUS[r.status]?.cls}`}>{STATUS[r.status]?.label}</span>
      {r.task?.status === 'open' && <span className="ms-1" title={`مهمة ${r.task.task_number} — ${r.task.assigned_to || 'بدون مسؤول'}`}>📋</span>}
      {x?.acted && <div className="text-[11px] font-semibold text-gray-600">✓ {STATUS[x.acted.result]?.label}</div>}</td>) },
  { key: 'doc', label: 'المستند', cell: r => <td className="px-2 py-2 whitespace-nowrap">{DOC[r.doccode] || r.doccode} {r.docnumber}</td> },
  { key: 'date', label: 'الوقت', firstDesc: true, cell: r => <td className="px-2 py-2 whitespace-nowrap">{fmtTime(r.occurred_at)}</td> },
  { key: 'user', label: 'المستخدم', cell: r => <td className="px-2 py-2 whitespace-nowrap">{r.user_name || r.softech_user || '—'}</td> },
]
const FINDING_GRID = [{ key: 'sel', pinned: true }, ...FINDING_COLUMNS]

function SortTh({ col, label, align = 'text-right', firstDesc, sortable = true, sort, onSort, colProps, dropTarget }) {
  const cls = `px-2 py-2 font-semibold whitespace-nowrap ${align}`
  if (!sortable) return <SharedSortTh className={cls} colProps={colProps} dropTarget={dropTarget}>{label}</SharedSortTh>
  const active = sort === col || sort === `-${col}`
  const dir = sort === `-${col}` ? 'desc' : 'asc'
  const next = active ? (dir === 'desc' ? col : `-${col}`) : (firstDesc ? `-${col}` : col)
  return (
    <SharedSortTh active={active} dir={dir} onSort={() => onSort(next)} className={`${cls} hover:bg-gray-100`}
                  colProps={colProps} dropTarget={dropTarget}>{label}</SharedSortTh>
  )
}

function FindingsGrid({ f, rules, access }) {
  const qc = useQueryClient()
  const [page, setPage] = useState(1)
  const [failedBy, setFailedBy] = useState({ key: null, map: {} })
  const [open, setOpen] = useState(null)
  const [msg, setMsg] = useState('')
  const params = { from: f.from, to: f.to, branch: csv(f.branch), status: csv(f.status),
                   severity: csv(f.severity), channel: csv(f.channel),
                   q: f.q || undefined, rule: rules.join(','),
                   sort: f.sort, page }
  const filterKey = [f.from, f.to, csv(f.branch), csv(f.status), csv(f.severity), csv(f.channel), f.q, f.sort, rules.join(',')].join('|')
  useEffect(() => { setPage(1) }, [filterKey])
  // every query parameter that changes which findings are listed clears the ticks and the faded rows
  const resetKey = `${filterKey}|${page}`
  const { data, isLoading, error } = useQuery({
    queryKey: ['stock-audit', 'findings', params], queryFn: () => stockAuditApi.findings(params).then(r => r.data),
    placeholderData: prev => prev })
  // a finding we just moved stays listed, faded, until the list changes
  const acted = useActedRows({ rows: data?.results, getKey, resetKey })
  const rows = acted.rows
  const { actedOf } = acted
  const canReview = !!access.can_review
  const isSelectable = useCallback(r => canReview && !actedOf(r.id), [canReview, actedOf])
  const sel = useRowSelection({ rows, getKey, isSelectable, resetKey })
  const failures = failedBy.key === resetKey ? failedBy.map : {}
  const refresh = () => qc.invalidateQueries({ queryKey: ['stock-audit'] })

  const one = useMutation({
    mutationFn: ({ id, status, note }) => stockAuditApi.review(id, { status, note }),
    onSuccess: () => { setMsg(''); refresh() }, onError: e => setMsg(errText(e)) })
  const bulk = useMutation({
    mutationFn: d => stockAuditApi.bulkReview(d),
    onSuccess: (r, vars) => {
      const s = r.data.skipped.length
      setMsg(s ? `تم ${r.data.done} — وتُرك ${s}: ${r.data.skipped[0].reason}` : '')
      const skippedIds = new Set(r.data.skipped.map(x => x.id))
      const handled = vars.ids.filter(id => !skippedIds.has(id))
      // a finding that vanished is in neither list: trust the per-row answer only if the server's own count agrees
      const result = r.data.done === handled.length
        ? resultOf(vars.ids, handled, r.data.skipped)
        : { done: [], failed: [], partial: { ok: r.data.done, skipped: vars.ids.length - r.data.done } }
      const map = settleBulk(result, {
        selection: sel, acted, rowOf: id => rows.find(x => x.id === id),
        doneResult: vars.status, doneRow: x => ({ ...x, status: vars.status, next_statuses: [] }),
      })
      setFailedBy({ key: resetKey, map })
      refresh()
    },
    onError: e => setMsg(errText(e)) })
  const makeTask = useMutation({
    mutationFn: id => stockAuditApi.makeTask(id),
    onSuccess: () => { setMsg(''); refresh() }, onError: e => setMsg(errText(e)) })
  const bulkTask = useMutation({
    mutationFn: ids => stockAuditApi.bulkTask(ids),
    onSuccess: (r, ids) => {
      const { created, existing, skipped } = r.data
      setMsg(`📋 ${created.length} مهمة جديدة${existing.length ? ` · ${existing.length} لها مهمة بالفعل` : ''}`
        + (skipped.length ? ` · تُرك ${skipped.length}: ${skipped[0].reason}` : ''))
      // a task changes no finding status, so nothing is marked acted: done rows untick, refused ones stay
      const handled = [...created, ...existing].map(x => x.finding)
      const map = settleBulk(resultOf(ids, handled, skipped), { selection: sel })
      setFailedBy({ key: resetKey, map })
      refresh()
    },
    onError: e => setMsg(errText(e)) })

  const kb = useGridKeyboard({
    rows, getKey, ...sel.kbProps,
    onConfirm: r => setOpen(o => (o === r.id ? null : r.id)),
  })
  const co = useColumnOrder('stock_audit.findings', FINDING_GRID)
  const pickedRows = rows.filter(r => sel.selected.has(r.id))
  const bulkMoves = pickedRows.length
    ? [...pickedRows.map(r => new Set(r.next_statuses)).reduce((a, b) => new Set([...a].filter(x => b.has(x))))]
    : []

  // Stage 4: the file is built as a background job (start → progress → download), same name as before
  const exp = useExportJob({
    storageKey: 'export-job:stock-audit',
    start: () => { const { page: _p, ...q } = params; return exportJobsApi.start('/stock-audit/findings/export/', q) },
    fileName: () => `stock-audit-${f.from}-${f.to}.xlsx`,
  })
  const download = () => { setMsg(''); exp.run() }

  return (
    <div>
      <div className="flex flex-wrap items-center gap-2 mb-2 text-xs text-gray-500">
        <span>{fmtInt(data?.count)} ملاحظة · {fmt(data?.totals?.value)} ج.م</span>
        <span className="text-gray-400">· اضغط عنوان أي عمود للترتيب</span>
        <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
        {access.can_export && (
          <button data-tour="stock-audit-main-export" onClick={download}
            disabled={exp.busy}
            className="ms-auto px-2.5 py-1 rounded-md border border-gray-300 bg-white text-gray-700 font-bold disabled:opacity-50">
            {exp.busy ? '… جارٍ تجهيز الملف' : '⬇️ تصدير Excel'}</button>
        )}
      </div>
      <div className="flex justify-end mb-2"><ExportJobStatus exp={exp} /></div>
      {msg && <div className="mb-2 text-xs text-red-600">{msg}</div>}
      <div {...kb.containerProps} data-tour="stock-audit-main-grid"
        className={`bg-white rounded-xl border border-gray-200 overflow-x-auto ${kb.containerProps.className}`}>
        <table className="w-full text-sm">
          <thead>
            <tr className="bg-gray-50 border-b border-gray-200 text-gray-600 text-xs">
              {co.ordered.map(c => (c.key === 'sel'
                ? <th key="sel" className="px-2 py-2 w-8" {...co.colProps('sel')}>{canReview && <SelectAllBox selection={sel} />}</th>
                : <SortTh key={c.key} col={c.key} label={c.label} align={c.align} firstDesc={c.firstDesc} sortable={c.sortable}
                    sort={f.sort} onSort={f.setSort} colProps={co.colProps(c.key)} dropTarget={co.dropTarget} />))}
            </tr>
          </thead>
          <tbody>
            {isLoading && <tr><td colSpan={co.ordered.length} className="py-10 text-center text-gray-400">جاري التحميل…</td></tr>}
            {error && <tr><td colSpan={co.ordered.length} className="py-10 text-center text-red-600">{errText(error)}</td></tr>}
            {!isLoading && !error && rows.length === 0 && (
              <tr><td colSpan={co.ordered.length} className="py-10 text-center text-gray-400">✅ لا توجد ملاحظات بهذه الفلاتر</td></tr>
            )}
            {rows.map(r => {
              const rp = kb.rowProps(r)
              return [
                <tr key={r.id} {...rp} onClick={() => setOpen(o => (o === r.id ? null : r.id))}
                  className={`border-b border-gray-100 cursor-pointer hover:bg-gray-50 ${actedOf(r.id) ? 'opacity-50' : ''} ${rp.className}`}>
                  {co.ordered.map(c => (c.key === 'sel'
                    ? <td key="sel" className="px-2 py-2" onClick={e => e.stopPropagation()}>
                        {canReview && <input type="checkbox" aria-label="تحديد" {...sel.boxProps(r)} />}
                      </td>
                    : <Fragment key={c.key}>{c.cell(r, { acted: actedOf(r.id) })}</Fragment>))}
                </tr>,
                failures[r.id] && (
                  <tr key={`${r.id}-f`}><td></td><td colSpan={co.ordered.length - 1} className="px-2 pb-1 text-[11px] text-amber-700">{failures[r.id]}</td></tr>
                ),
                open === r.id && (
                  <tr key={`${r.id}-d`} className="bg-gray-50/60 border-b border-gray-100">
                    <td></td>
                    <td colSpan={co.ordered.length - 1} className="px-2 py-3">
                      <div className="text-sm text-gray-800">{r.message_ar}</div>
                      <EvidenceLines ev={r.evidence} />
                      {r.review_note && <pre className="mt-2 text-xs text-gray-600 whitespace-pre-wrap font-sans">{r.review_note}</pre>}
                      <div className="mt-2"><TaskLine finding={r} canMake={access.can_review} pending={makeTask.isPending}
                        onMake={() => makeTask.mutate(r.id)} /></div>
                      {access.can_review && (
                        <div className="mt-2" data-tour="stock-audit-main-review"><ReviewBar statuses={r.next_statuses} pending={one.isPending}
                          onMove={(s, note, done) => one.mutate({ id: r.id, status: s, note }, { onSuccess: done })} /></div>
                      )}
                    </td>
                  </tr>
                ),
              ]
            })}
          </tbody>
        </table>
      </div>
      <SelectionBar selection={sel} testId="stock-audit-bulk-bar">
        <div className="flex flex-1 flex-wrap items-center gap-2" data-tour="stock-audit-main-bulk">
          <div className="grow"><ReviewBar compact statuses={bulkMoves} pending={bulk.isPending}
            onMove={(s, note, done) => bulk.mutate({ ids: pickedRows.map(r => r.id), status: s, note }, { onSuccess: done })} /></div>
          {pickedRows.some(r => TASKABLE.has(r.status) && r.task?.status !== 'open') && (
            <button data-tour="stock-audit-main-bulk-task" disabled={bulkTask.isPending}
              onClick={() => bulkTask.mutate(pickedRows.map(r => r.id))}
              className="px-2.5 py-1 rounded-md text-xs font-bold border border-primary/40 bg-white text-primary disabled:opacity-50">
              📋 مهمة + جرد للمحددة
            </button>
          )}
        </div>
      </SelectionBar>
      {data && (data.next || data.previous) && (
        <div className="flex justify-center gap-2 mt-3 text-xs">
          <button disabled={!data.previous} onClick={() => setPage(p => p - 1)} className="px-3 py-1 border rounded-md disabled:opacity-40">السابق</button>
          <span className="py-1 text-gray-500">صفحة {page}</span>
          <button disabled={!data.next} onClick={() => setPage(p => p + 1)} className="px-3 py-1 border rounded-md disabled:opacity-40">التالي</button>
        </div>
      )}
    </div>
  )
}

function RuleChips({ codes, value, onChange, meta }) {
  if (codes.length < 2) return null
  return (
    <div className="flex flex-wrap gap-1 mb-3" data-tour="stock-audit-main-rules">
      {[{ code: '', name_ar: 'كل الفحوص' }, ...codes.map(c => meta[c])].map(r => (
        <button key={r.code} onClick={() => onChange(r.code)}
          className={`px-3 py-1 rounded-full text-xs border ${value === r.code ? 'bg-primary text-white border-primary' : 'bg-white text-gray-600 border-gray-200'}`}>
          {r.number ? `${r.number}. ` : ''}{r.name_ar}
        </button>
      ))}
    </div>
  )
}

function UserRanking({ f }) {
  const params = { from: f.from, to: f.to, branch: csv(f.branch) }
  const { data } = useQuery({ queryKey: ['stock-audit', 'by-user', params], queryFn: () => stockAuditApi.byUser(params).then(r => r.data) })
  const rows = useMemo(() => (data?.rows || []).map(r => ({
    ...r, user: r.user_name || r.usercode || '', branch: r.branch_name?.ar || r.branchcode,
    surplus: r.by_doccode['50'] || 0, shortage: r.by_doccode['150'] || 0, damaged: r.by_doccode['160'] || 0,
  })), [data])
  return (
    <div className="mt-6" data-tour="stock-audit-main-ranking">
      <h3 className="font-bold text-gray-900 mb-2">التسويات حسب المستخدم <span className="text-xs font-normal text-gray-500">(كل التسويات في الفترة، بدون حد)</span></h3>
      <div className="bg-white rounded-xl border border-gray-200">
        <DataTable gridKey="stock_audit.ranking" columns={RANKING_COLUMNS} rows={rows} rowKey={r => `${r.branchcode}-${r.usercode}`}
          stickyHeader={false} defaultSort={{ key: 'value_egp', dir: 'desc' }} emptyLabel="لا توجد تسويات في الفترة" />
      </div>
    </div>
  )
}

const RANKING_COLUMNS = [
  { key: 'user', label: 'المستخدم', width: 200,
    render: (v, r) => <>{v || '—'} <span className="text-[11px] text-gray-400">{r.usercode}</span></> },
  { key: 'branch', label: 'الفرع', width: 150 },
  { key: 'count', label: 'عدد التسويات', type: 'integer', width: 110, align: 'center', render: v => fmtInt(v) },
  { key: 'surplus', label: 'فائض', type: 'integer', width: 80, align: 'center', render: v => fmtInt(v) },
  { key: 'shortage', label: 'عجز', type: 'integer', width: 80, align: 'center', render: v => fmtInt(v) },
  { key: 'damaged', label: 'هالك', type: 'integer', width: 80, align: 'center', render: v => fmtInt(v) },
  { key: 'value_egp', label: 'القيمة بالتكلفة (ج.م)', type: 'currency', width: 160, align: 'left', cellClass: 'font-bold', render: v => fmt(v) },
  { key: 'open_findings', label: 'ملاحظات مفتوحة', type: 'integer', width: 120, align: 'center', render: v => (v ? fmtInt(v) : '—') },
]

// ── Settings tab ──────────────────────────────────────────────────────────────

function ParamInput({ name, spec, value, onChange, disabled, placeholder }) {
  if (spec.type === 'bool') {
    return (
      <select disabled={disabled} value={value === undefined ? '' : String(value)}
        onChange={e => onChange(e.target.value === '' ? undefined : e.target.value === 'true')}
        className="border border-gray-200 rounded-md px-2 py-1 text-sm bg-white w-full">
        {placeholder !== undefined && <option value="">كالعام ({placeholder ? 'مفعّل' : 'متوقف'})</option>}
        <option value="false">متوقف</option><option value="true">مفعّل</option>
      </select>
    )
  }
  if (spec.type === 'codes') {
    return (
      <input disabled={disabled} value={value === undefined ? '' : (value || []).join(', ')}
        placeholder={placeholder !== undefined ? `كالعام: ${(placeholder || []).join(', ') || (name === 'doccodes' ? 'كل الأنواع' : 'لا شيء')}`
          : (CODES_HINT[name] || '')}
        onChange={e => onChange(e.target.value.trim() === '' && placeholder !== undefined ? undefined
          : e.target.value.split(',').map(x => x.trim()).filter(Boolean))}
        className="border border-gray-200 rounded-md px-2 py-1 text-sm bg-white w-full" />
    )
  }
  return (
    <input type="number" disabled={disabled} min={spec.min} max={spec.max}
      step={name.includes('ratio') ? 0.05 : name.includes('pct') ? 1 : name.includes('egp') ? 50 : 1}
      value={value === undefined ? '' : value} placeholder={placeholder !== undefined ? `كالعام: ${placeholder}` : ''}
      onChange={e => onChange(e.target.value === '' ? undefined : Number(e.target.value))}
      className="border border-gray-200 rounded-md px-2 py-1 text-sm bg-white w-full" />
  )
}

function RuleCard({ rule, branches, canEdit }) {
  const qc = useQueryClient()
  const [params, setParams] = useState(rule.params)
  const [enabled, setEnabled] = useState(rule.enabled)
  const [branch, setBranch] = useState('')
  const [ov, setOv] = useState({})
  const [msg, setMsg] = useState('')
  const saved = () => { setMsg('✔ تم الحفظ'); qc.invalidateQueries({ queryKey: ['stock-audit'] }) }
  const save = useMutation({ mutationFn: () => stockAuditApi.updateRule(rule.code, { enabled, params }),
                             onSuccess: saved, onError: e => setMsg(errText(e)) })
  const existing = rule.overrides.find(o => o.branchcode === branch)
  const saveOv = useMutation({
    mutationFn: () => {
      const clean = Object.fromEntries(Object.entries(ov.params || {}).filter(([, v]) => v !== undefined))
      return stockAuditApi.setOverride(rule.code, branch, { params: clean, enabled: ov.enabled ?? null })
    }, onSuccess: saved, onError: e => setMsg(errText(e)) })
  const pickBranch = code => {
    setBranch(code)
    const o = rule.overrides.find(x => x.branchcode === code)
    setOv({ params: { ...(o?.params || {}) }, enabled: o?.enabled ?? null })
  }
  return (
    <div className="bg-white border border-gray-200 rounded-xl p-4">
      <div className="flex items-center gap-2 mb-3">
        <span className="font-bold text-gray-900">{rule.number}. {rule.name_ar}</span>
        <label className="ms-auto flex items-center gap-1 text-xs text-gray-600">
          <input type="checkbox" disabled={!canEdit} checked={enabled} onChange={e => setEnabled(e.target.checked)} /> مفعّل
        </label>
      </div>
      <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
        {Object.entries(rule.schema).map(([k, spec]) => (
          <label key={k} className="text-xs text-gray-500">{PARAM_LABEL[k] || k}
            <ParamInput name={k} spec={spec} value={params[k]} disabled={!canEdit}
              onChange={v => setParams(p => ({ ...p, [k]: v ?? rule.defaults[k] }))} />
          </label>
        ))}
      </div>
      {canEdit && (
        <div className="mt-3 flex items-center gap-2">
          <button data-tour="stock-audit-main-save" onClick={() => save.mutate()} disabled={save.isPending}
            className="px-3 py-1.5 rounded-md bg-primary text-white text-xs font-bold disabled:opacity-50">حفظ الحدود العامة</button>
          {msg && <span className="text-xs text-gray-600">{msg}</span>}
        </div>
      )}
      <div className="mt-4 pt-3 border-t border-gray-100">
        <div className="text-xs font-bold text-gray-700 mb-2">حدود خاصة بفرع
          {rule.overrides.length > 0 && <span className="font-normal text-gray-500"> — مضبوطة لـ: {rule.overrides.map(o => o.branch_name?.ar || o.branchcode).join('، ')}</span>}
        </div>
        <div className="flex flex-wrap items-end gap-2">
          <select value={branch} onChange={e => pickBranch(e.target.value)}
            className="border border-gray-200 rounded-md px-2 py-1 text-sm bg-white">
            <option value="">اختر فرعاً…</option>
            {branches.map(b => <option key={b.branchcode} value={b.branchcode}>{b.branch_name?.ar || b.branchcode}</option>)}
          </select>
          {branch && (
            <label className="text-xs text-gray-500">الفحص في هذا الفرع
              <select disabled={!canEdit} value={ov.enabled === null || ov.enabled === undefined ? '' : String(ov.enabled)}
                onChange={e => setOv(o => ({ ...o, enabled: e.target.value === '' ? null : e.target.value === 'true' }))}
                className="block border border-gray-200 rounded-md px-2 py-1 text-sm bg-white">
                <option value="">كالعام</option><option value="true">مفعّل</option><option value="false">متوقف</option>
              </select>
            </label>
          )}
        </div>
        {branch && (
          <>
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3 mt-2">
              {Object.entries(rule.schema).map(([k, spec]) => (
                <label key={k} className="text-xs text-gray-500">{PARAM_LABEL[k] || k}
                  <ParamInput name={k} spec={spec} value={ov.params?.[k]} disabled={!canEdit} placeholder={rule.params[k]}
                    onChange={v => setOv(o => ({ ...o, params: { ...o.params, [k]: v } }))} />
                </label>
              ))}
            </div>
            {canEdit && (
              <div className="mt-2 flex gap-2">
                <button data-tour="stock-audit-main-branch-save" onClick={() => saveOv.mutate()} disabled={saveOv.isPending}
                  className="px-3 py-1.5 rounded-md border border-primary text-primary text-xs font-bold disabled:opacity-50">حفظ حدود الفرع</button>
                {existing && (
                  <button data-tour="stock-audit-main-branch-reset" onClick={() => stockAuditApi.clearOverride(rule.code, branch).then(() => { pickBranch(''); saved() })}
                    className="px-3 py-1.5 rounded-md border border-gray-300 text-gray-600 text-xs">رجوع للحدود العامة</button>
                )}
              </div>
            )}
          </>
        )}
      </div>
    </div>
  )
}

function AccessPanel() {
  const qc = useQueryClient()
  const [q, setQ] = useState('')
  const [msg, setMsg] = useState('')
  const grants = useQuery({ queryKey: ['stock-audit', 'access'], queryFn: () => stockAuditApi.access().then(r => r.data.rows) })
  const cands = useQuery({ queryKey: ['stock-audit', 'cands', q], enabled: q.trim().length >= 2,
                           queryFn: () => stockAuditApi.candidates(q.trim()).then(r => r.data.rows) })
  const done = () => { setMsg(''); qc.invalidateQueries({ queryKey: ['stock-audit'] }) }
  const grant = useMutation({ mutationFn: id => stockAuditApi.grant({ staff_id: id }), onSuccess: done, onError: e => setMsg(errText(e)) })
  const revoke = useMutation({ mutationFn: id => stockAuditApi.revoke(id), onSuccess: done, onError: e => setMsg(errText(e)) })
  const active = (grants.data || []).filter(g => !g.revoked_at)
  return (
    <div className="bg-white border border-gray-200 rounded-xl p-4" data-tour="stock-audit-main-access">
      <div className="font-bold text-gray-900">مديرو الفروع المسموح لهم</div>
      <p className="text-xs text-gray-500 mb-3">يرى مدير الفرع ملاحظات فرعه فقط ويراجعها ويصدّرها، ولا يغيّر الحدود. الإدارة والمشرفون والجودة يرون كل الفروع بصلاحية دورهم.</p>
      <div className="mb-3 rounded-lg border border-gray-100">
        <DataTable gridKey="stock_audit.manager_access" rows={active} rowKey={g => g.id} stickyHeader={false}
          defaultSort={{ key: 'staff_name', dir: 'asc' }} emptyLabel="لا يوجد مديرو فروع بعد."
          columns={[
            { key: 'staff_name', label: 'الموظف', width: 200, cellClass: 'font-medium' },
            { key: 'branch', label: 'الفرع', width: 150 },
            { key: 'granted_at', label: 'منذ', width: 140, render: v => fmtTime(v) },
            { key: 'granted_by', label: 'بواسطة', width: 150 },
            { key: 'id', label: '', width: 120, sortable: false, render: (id) => (
              <button data-tour="stock-audit-main-access-revoke" onClick={() => revoke.mutate(id)}
                className="px-2 py-0.5 rounded-md border border-gray-300 text-xs text-gray-600">سحب الصلاحية</button>) },
          ]} />
      </div>
      <input value={q} onChange={e => setQ(e.target.value)} placeholder="ابحث عن موظف بالاسم أو الكود…"
        className="border border-gray-200 rounded-md px-2 py-1 text-sm bg-white w-full max-w-sm" />
      <div className="mt-2 space-y-1">
        {(cands.data || []).map(c => (
          <div key={c.id} className="flex items-center gap-2 text-sm">
            <span>{c.name}</span><span className="text-xs text-gray-500">{c.branch}</span>
            {c.granted ? <span className="ms-auto text-xs text-emerald-700">✔ لديه الصلاحية</span>
              : <button data-tour="stock-audit-main-access-grant" onClick={() => grant.mutate(c.id)} className="ms-auto px-2 py-0.5 rounded-md bg-primary text-white text-xs font-bold">منح الصلاحية</button>}
          </div>
        ))}
      </div>
      {msg && <div className="mt-2 text-xs text-red-600">{msg}</div>}
    </div>
  )
}

function SettingsTab({ access }) {
  const { data, isLoading, error } = useQuery({ queryKey: ['stock-audit', 'rules'], queryFn: () => stockAuditApi.rules().then(r => r.data) })
  if (isLoading) return <div className="py-12 text-center text-gray-400">جاري التحميل…</div>
  if (error) return <div className="py-12 text-center text-red-600">{errText(error)}</div>
  return (
    <div className="space-y-3" data-tour="stock-audit-main-thresholds">
      {!data.can_edit && <div className="text-xs text-gray-500">عرض فقط — تعديل الحدود للمدير والجودة.</div>}
      {data.rules.map(r => <RuleCard key={`${r.code}-${r.updated_at}`} rule={r} branches={data.branches} canEdit={data.can_edit} />)}
      {access.can_manage_access && <AccessPanel />}
    </div>
  )
}

// ── Page ──────────────────────────────────────────────────────────────────────

export default function StockAuditPage() {
  const [tab, setTab] = useState('summary')
  useHelpTab(tab)
  const [rule, setRule] = useState({})
  const [filters, setFilters] = useState({ from: daysAgo(29), to: isoDay(new Date()), branch: [],
                                           status: ['open', 'escalated'], severity: [], channel: [], q: '', sort: '-date' })
  const me = useQuery({ queryKey: ['stock-audit', 'me'], queryFn: () => stockAuditApi.me().then(r => r.data) })
  const rulesMeta = useMemo(() => Object.fromEntries((me.data?.rules || []).map(r => [r.code, r])), [me.data])
  const summaryBranches = useQuery({
    queryKey: ['stock-audit', 'branches'], enabled: !!me.data?.can_view,
    queryFn: () => stockAuditApi.rules().then(r => r.data.branches) })
  const branches = (summaryBranches.data || []).filter(b => !me.data?.branches || me.data.branches.includes(b.branchcode))

  if (me.isLoading) return <div className="p-6 text-gray-400" dir="rtl">جاري التحميل…</div>
  if (!me.data?.can_view) {
    return (
      <div className="p-6 max-w-3xl mx-auto text-center" dir="rtl">
        <div className="text-4xl mb-2">🔒</div>
        <p className="text-gray-600">هذه الشاشة للإدارة والجودة ومديري الفروع المسموح لهم فقط.</p>
      </div>
    )
  }
  const access = me.data
  const f = { ...filters, setSort: s => setFilters(p => ({ ...p, sort: s })) }
  const openRule = (code, branchcode) => {
    const group = Object.entries(access.groups).find(([, codes]) => codes.includes(code))?.[0] || 'sales'
    setRule(r => ({ ...r, [group]: code }))
    if (branchcode) setFilters(p => ({ ...p, branch: [branchcode] }))
    setTab(group)
  }
  const groupRules = g => (rule[g] ? [rule[g]] : access.groups[g])

  return (
    <div className="p-4 md:p-6 max-w-7xl mx-auto" dir="rtl">
      <div className="flex flex-wrap items-start gap-3 mb-3">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">تدقيق حركات المخزون</h1>
          <p className="text-sm text-gray-500 mt-1">فحوص ثابتة على حركات SOFTECH: الأسعار والتكلفة، المستندات المكررة، التسويات، النفاد المتكرر، المرتجعات، ومواعيد الإدخال.
            {access.branch_manager && <span className="text-primary"> · فروعك فقط</span>}</p>
        </div>
        {access.can_refresh && <div className="ms-auto"><RefreshButton /></div>}
      </div>
      <DataFreshnessBar domains={['stock_audit']} />
      <div className="flex flex-wrap gap-1 bg-gray-100 rounded-lg p-1 w-fit mb-4" data-tour="stock-audit-main-tabs">
        {TABS.map(t => (
          <button key={t.key} onClick={() => setTab(t.key)}
            className={`px-4 py-2 rounded-md text-sm font-medium transition ${tab === t.key ? 'bg-white shadow text-gray-900' : 'text-gray-500 hover:text-gray-700'}`}>
            {t.label}
          </button>
        ))}
      </div>
      {tab !== 'settings' && <Filters f={filters} setF={setFilters} branches={branches} channels={me.data?.channels}
                                                showStatus={tab !== 'summary' && tab !== 'discount_policy'} />}
      {tab === 'summary' && <SummaryTab f={filters} onOpenRule={openRule} />}
      {access.groups[tab] && (
        <>
          {tab === 'timing' && (
            <div className="mb-3 text-xs text-gray-600 bg-white border border-gray-200 rounded-lg px-3 py-2" data-tour="stock-audit-main-hours">
              مواعيد عمل كل فرع تُضبط من <Link to="/settings" className="text-primary font-bold hover:underline">الإعدادات ← الفروع</Link>. الفروع التي تعمل 24 ساعة أو بلا مواعيد لا تُفحص.
            </div>
          )}
          {tab === 'availability' && (
            <div className="mb-3 text-xs text-gray-600 bg-white border border-gray-200 rounded-lg px-3 py-2" data-tour="stock-audit-main-overstock">
              الفائض والتغطية الزائدة (الفحص 7) في <Link to="/inventory" className="text-primary font-bold hover:underline">لوحة المخزون ← تبويب «📦 الفائض»</Link>.
            </div>
          )}
          <RuleChips codes={access.groups[tab]} value={rule[tab] || ''} meta={rulesMeta}
            onChange={c => setRule(r => ({ ...r, [tab]: c }))} />
          <FindingsGrid key={tab} f={f} rules={groupRules(tab)} access={access} />
          {tab === 'adjustments' && <UserRanking f={filters} />}
        </>
      )}
      {tab === 'discount_policy' && <DiscountPolicyTab f={filters} />}
      {tab === 'settings' && <SettingsTab access={access} />}
    </div>
  )
}
