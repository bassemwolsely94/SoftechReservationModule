/**
 * PicTable — the PIC list (doc 33 §6): one row per PIC, server-side sort and paging.
 * Columns that do not exist for the user (GP) are simply absent from the rows; call
 * columns show «—» when the server returns no value.
 */
import { useState } from 'react'
import useGridKeyboard from '../../hooks/useGridKeyboard'
import useServerSort from '../../hooks/useServerSort'
import useColumnOrder from '../../hooks/useColumnOrder'
import SortTh from '../SortTh'
import ColumnOrderReset from '../ColumnOrderReset'
import { fmt, fmtDate, fmtDateTime, fmtDuration } from './KpiCards'

export const PAGE_SIZE = 50
const getKey = r => r.pic
const SORTABLE = ['name', 'net', 'visits', 'last_purchase', 'days_since_last', 'invoices', 'units', 'basket_net', 'gp']      // the view's `order` whitelist (queries/pics.py)
const BUCKET = { m1: 'شهري', m2: 'كل شهرين', m3: 'كل 3 شهور', m4_6: '4–6 شهور', m7_12: '7–12 شهر', y1plus: 'سنوي+', '': '—' }
const SEGMENT = { vip: 'VIP', loyal: 'مخلص', regular: 'عادي', at_risk: 'في خطر', dormant: 'نائم', new: 'جديد', churned: 'مفقود' }

export default function PicTable({ data, order, onOrder, page, onPage, branchName, onExclude }) {
  const [open, setOpen] = useState(null)           // the PIC whose inline «استبعاد» reason field is open
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const submit = async (pic) => {
    setBusy(true); setErr('')
    try { await onExclude(pic, reason.trim()); setOpen(null); setReason('') }
    catch (e) { setErr(e?.response?.data?.detail || 'تعذّر الاستبعاد') }
    finally { setBusy(false) }
  }
  const rows = data?.rows || []
  const count = data?.count || 0
  const pages = Math.max(1, Math.ceil(count / PAGE_SIZE))
  const hasGp = rows.some(r => 'gp' in r)
  const kb = useGridKeyboard({ rows, getKey })

  const { headerProps } = useServerSort(order, onOrder, { allowed: SORTABLE, defaultOrdering: '-net' })
  const c = 'px-2 py-1.5 tabular-nums whitespace-nowrap'
  const H = 'px-2 py-2 whitespace-nowrap'      // sortable header
  const P = 'px-2 py-2'                        // plain header
  const col = (key, label, show, extra = {}) => ({ key, label, th: P, td: c, cell: show, ...extra })
  const sortCol = (key, type, label, show, title) => col(key, label, show, { sort: type, th: H, title })
  // built here: the name cell holds this table's inline «استبعاد» form
  const columns = [
    { ...sortCol('name', 'text', 'العميل', r => (<>
      <div className="font-medium text-gray-800">{r.name || '—'}</div>
      <div className="text-gray-400 tabular-nums">{r.pic}{r.phone ? ` · ${r.phone}` : ''}</div>
      {onExclude && open !== r.pic && (
        <button title="يخرج العميل من كل الأرقام والترتيب (مبيعاته في سطر «عملاء مستبعدون»)؛ ممكن استرجاعه" className="text-xs text-gray-400 hover:text-red-600 hover:underline"
                onClick={() => { setOpen(r.pic); setReason(''); setErr('') }}>استبعاد</button>
      )}
      {onExclude && open === r.pic && (
        <div className="flex items-center gap-1 mt-1">
          <input className="input-field text-xs py-1 w-44" autoFocus maxLength={255} value={reason}
                 placeholder="سبب الاستبعاد (مطلوب)"
                 onChange={e => setReason(e.target.value)}
                 onKeyDown={e => { e.stopPropagation(); if (e.key === 'Enter' && reason.trim()) submit(r.pic); if (e.key === 'Escape') setOpen(null) }} />
          <button className="btn-secondary text-xs py-1" disabled={busy || !reason.trim()} onClick={() => submit(r.pic)}>تأكيد</button>
          <button className="text-xs text-gray-400 hover:underline" onClick={() => setOpen(null)}>إلغاء</button>
        </div>
      )}
      {onExclude && open === r.pic && err && <div className="text-xs text-red-600">{err}</div>}
    </>)), td: 'px-2 py-1.5 min-w-[10rem]' },
    col('last_branch', 'آخر فرع', r => (r.last_branch != null ? branchName(r.last_branch) : '—')),
    col('segment', 'الشريحة', r => SEGMENT[r.segment] || r.segment || '—', { title: 'تصنيف العميل حسب نشاطه (على كل الفروع)' }),
    sortCol('net', 'number', 'صافي', r => fmt(r.net)),
    ...(hasGp ? [sortCol('gp', 'number', 'الربح', r => fmt(r.gp))] : []),
    sortCol('visits', 'number', 'زيارات', r => fmt(r.visits)),
    sortCol('invoices', 'number', 'فواتير', r => fmt(r.invoices)),
    sortCol('units', 'number', 'أصناف', r => fmt(r.units)),
    sortCol('basket_net', 'number', 'سلة', r => fmt(r.basket_net, 2), 'صافي المشتريات ÷ الزيارات'),
    col('categories', 'الفئات', r => (r.categories || []).length, { title: 'عدد الفئات المختلفة اللي اشتراها' }),
    col('channels', 'القنوات', r => (r.channels || []).length, { title: 'عدد القنوات اللي اشترى منها' }),
    col('first_purchase', 'أول شراء', r => fmtDate(r.first_purchase)),
    sortCol('last_purchase', 'date', 'آخر شراء', r => fmtDate(r.last_purchase)),
    sortCol('days_since_last', 'number', 'أيام منذ آخر', r => fmt(r.days_since_last), 'الأيام من آخر شراء لحد نهاية الفترة'),
    col('abc', 'أ/ب/ج', r => `${r.months_a ?? '—'} / ${r.streak_b ?? '—'} / ${BUCKET[r.cycle_bucket] || '—'}`,
        { title: 'أ: شهور الشراء من آخر 12 · ب: أطول تتابع شهري · ج: دورة الشراء (متوسط الأيام بين زياراته، مجمّع في فئات)' }),
    col('overdue', 'متأخر', r => (r.overdue ? <span className="text-red-600 font-bold">متأخر</span> : '—'),
        { title: 'فات على آخر زيارة أكتر من معامل التأخر × دورته المعتادة (محتاج زيارتين على الأقل)' }),
    col('calls_in', 'وارد', r => r.calls_in ?? '—', { title: 'عدد مكالماته الواردة في الفترة' }),
    col('calls_out', 'صادر', r => r.calls_out ?? '—', { title: 'عدد المكالمات الصادرة له في الفترة' }),
    col('missed', 'فائتة', r => r.missed ?? '—', { title: 'واردة منه لم يرد عليها أحد' }),
    col('last_call', 'آخر مكالمة', r => fmtDateTime(r.last_call), { title: 'تاريخ ووقت آخر مكالمة في الفترة' }),
    col('avg_days_between_calls', 'أيام بين المكالمات', r => fmt(r.avg_days_between_calls, 1)),
    col('talk_time', 'مدة الحديث', r => fmtDuration(r.talk_time)),
    col('call_to_purchase', 'مكالمة ← شراء', r => r.call_to_purchase ?? '—'),
  ]
  const co = useColumnOrder('pic.pics', columns)

  return (
    <div className="bg-white rounded-xl border border-gray-200 overflow-hidden" data-tour="pic-analytics-pics-grid">
      <div {...kb.containerProps} className={`overflow-x-auto ${kb.containerProps.className}`}>
        <table className="w-full text-xs">
          <thead className="bg-gray-50 text-gray-500">
            <tr>
              {co.ordered.map(col => (
                <SortTh key={col.key} {...(col.sort ? headerProps(col.key, col.sort) : {})} title={col.title} className={col.th}
                        colProps={co.colProps(col.key)} dropTarget={co.dropTarget}>{col.label}</SortTh>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(r => {
              const rp = kb.rowProps(r)
              return (
                <tr key={r.pic} {...rp} className={`border-t border-gray-100 hover:bg-gray-50 ${rp.className}`}>
                  {co.ordered.map(col => <td key={col.key} className={col.td}>{col.cell(r)}</td>)}
                </tr>
              )
            })}
            {rows.length === 0 && (
              <tr><td colSpan={co.ordered.length} className="px-3 py-6 text-center text-gray-400">لا بيانات</td></tr>
            )}
          </tbody>
        </table>
      </div>
      <div className="flex items-center justify-between px-4 py-2 text-xs text-gray-500 border-t border-gray-100">
        <span className="flex items-center gap-3">
          <span>{fmt(count)} عميل · صفحة {page} من {pages}</span>
          <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
        </span>
        <span className="flex gap-2">
          <button className="btn-secondary text-xs py-1" disabled={page <= 1} onClick={() => onPage(page - 1)}>← السابق</button>
          <button className="btn-secondary text-xs py-1" disabled={page >= pages} onClick={() => onPage(page + 1)}>التالي →</button>
        </span>
      </div>
    </div>
  )
}
