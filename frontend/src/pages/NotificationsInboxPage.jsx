/**
 * NotificationsInboxPage.jsx  —  /notifications
 * Full-page notification inbox: filters (category / read-state / search) +
 * bulk actions (mark read · snooze · delete) + "load more" pagination.
 */
import { useCallback, useState, useMemo } from 'react'
import { useQuery, useMutation, useQueryClient, keepPreviousData } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { notificationsApi } from '../api/client'
import { formatDistanceToNow } from 'date-fns'
import { ar } from 'date-fns/locale'
import useRowSelection from '../hooks/useRowSelection'
import useActedRows from '../hooks/useActedRows'
import SelectAllBox from '../components/SelectAllBox'
import SelectionBar from '../components/SelectionBar'
import { countsToResult, settleBulk } from '../utils/bulkSettle'

const getKey = n => n.id
// bulk action → the word we remember, the chip the row shows, and the row after the action
const ACTED = {
  read:   { result: 'read',    chip: '✓ مقروء',    row: n => ({ ...n, is_read: true }) },
  snooze: { result: 'snoozed', chip: '⏰ مؤجّل',    row: n => n },
  delete: { result: 'deleted', chip: '✕ تم الحذف', row: n => n },
}
const CHIP = Object.fromEntries(Object.values(ACTED).map(a => [a.result, a.chip]))
// the endpoint answers with one count: {updated} | {snoozed} | {deleted}
const handled = d => d?.updated ?? d?.snoozed ?? d?.deleted ?? 0

const toLatin = s => s ? String(s).replace(/[٠-٩]/g, d => String.fromCharCode(d.charCodeAt(0) - 0x660)) : s
const timeAgo = d => { try { return toLatin(formatDistanceToNow(new Date(d), { locale: ar, addSuffix: true })) } catch { return '' } }

const CATEGORIES = [
  ['', 'كل الفئات'], ['global', 'عام'], ['reservations', 'الحجوزات'], ['delivery', 'التوصيل'],
  ['transfers', 'التحويلات'], ['demand', 'الطلب الضائع'], ['followups', 'المتابعات'],
  ['monitoring', 'المراقبة'], ['settings', 'النظام'], ['reports', 'التقارير'], ['mentions', 'الإشارات'],
]
const PAGE = 30

export default function NotificationsInboxPage() {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [category, setCategory] = useState('')
  const [unreadOnly, setUnreadOnly] = useState(false)
  const [search, setSearch] = useState('')
  const [limit, setLimit] = useState(PAGE)
  const [busy, setBusy] = useState(false)
  const [partial, setPartial] = useState(null)

  const params = useMemo(() => {
    const p = { limit, offset: 0 }
    if (category) p.category = category
    if (unreadOnly) p.unread_only = 'true'
    if (search.trim()) p.search = search.trim()
    return p
  }, [category, unreadOnly, search, limit])

  const { data: serverItems, isFetching } = useQuery({
    queryKey: ['inbox', params],
    queryFn: () => notificationsApi.list(params).then(r => Array.isArray(r.data) ? r.data : []),
    placeholderData: keepPreviousData,
  })

  // filters clear the ticks and the faded rows; "load more" keeps both
  const resetKey = `${category}|${unreadOnly}|${search.trim()}`
  const acted = useActedRows({ rows: serverItems, getKey, resetKey })
  const items = acted.rows
  const { actedOf } = acted
  const isSelectable = useCallback(n => !actedOf(n.id), [actedOf])
  const sel = useRowSelection({ rows: items, getKey, isSelectable, resetKey })
  const [lastKey, setLastKey] = useState(resetKey)
  if (lastKey !== resetKey) { setLastKey(resetKey); setPartial(null) }

  // opening one notification marks it read; it must not touch the ticks
  const bulk = useMutation({
    mutationFn: (body) => notificationsApi.bulk(body),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['inbox'] }),
  })

  async function runBulk(action, minutes) {
    const sentKeys = [...sel.selected]
    if (!sentKeys.length || busy) return
    setBusy(true)
    setPartial(null)
    try {
      const { data } = await notificationsApi.bulk({ ids: sentKeys, action, minutes })
      // counts only: all done when every sent id was handled, otherwise untick all and show the counts
      const result = countsToResult(sentKeys, { ok: handled(data), skipped: Math.max(0, sentKeys.length - handled(data)) })
      const a = ACTED[action]
      settleBulk(result, {
        selection: sel, acted, rowOf: id => items.find(n => n.id === id),
        doneResult: a.result, doneRow: a.row,
      })
      if (result.partial) setPartial(result.partial)
      qc.invalidateQueries({ queryKey: ['inbox'] })
    } catch {
      setPartial({ error: true })
    } finally { setBusy(false) }
  }

  function openNotif(n) {
    if (!n.is_read) bulk.mutate({ ids: [n.id], action: 'read' })
    if (n.reservation) navigate(`/reservations/${n.reservation}`)
    else if (n.transfer_request_id_ref) navigate(`/transfers/${n.transfer_request_id_ref}`)
    else if (n.demand_id_ref) navigate(`/demands/${n.demand_id_ref}`)
  }

  return (
    <div className="p-6 max-w-4xl mx-auto" dir="rtl">
      <div className="flex items-center justify-between mb-4">
        <h1 className="text-2xl font-bold text-gray-900">📥 كل الإشعارات</h1>
        <span className="text-sm text-gray-400">{items.length}{items.length >= limit ? '+' : ''} إشعار</span>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-2 mb-3">
        <select value={category} onChange={e => { setCategory(e.target.value); setLimit(PAGE) }} data-tour="general-notifications-category"
          className="text-sm border border-gray-200 rounded-lg px-3 py-2 bg-white">
          {CATEGORIES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
        <input value={search} onChange={e => { setSearch(e.target.value); setLimit(PAGE) }}
          placeholder="بحث…" data-tour="general-notifications-search" className="text-sm border border-gray-200 rounded-lg px-3 py-2 flex-1 min-w-[160px]" />
        <button data-tour="general-notifications-unread-only" onClick={() => { setUnreadOnly(u => !u); setLimit(PAGE) }}
          className={`text-sm rounded-lg px-3 py-2 border font-medium ${unreadOnly ? 'bg-brand-600 text-white border-brand-600' : 'bg-white text-gray-600 border-gray-200'}`}>
          غير المقروء فقط
        </button>
      </div>

      {partial && (
        <div role="status" data-testid="notifications-bulk-result" className="mb-3 rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm text-amber-700">
          {partial.error ? 'تعذّر تنفيذ الإجراء' : `تم: ${partial.ok} · تم تخطّي ${partial.skipped}`}
        </div>
      )}

      {/* List */}
      <div className="bg-white rounded-2xl border border-gray-100 overflow-hidden" data-tour="general-notifications-list">
        <div className="flex items-center gap-2 px-4 py-2 border-b border-gray-100 bg-gray-50">
          <span data-tour="general-notifications-select-all"><SelectAllBox selection={sel} className="accent-brand-600" /></span>
          <span className="text-xs text-gray-400">تحديد الكل</span>
        </div>
        {items.length === 0 ? (
          <div className="py-16 text-center text-gray-400 text-sm">{isFetching ? 'جارٍ التحميل…' : 'لا توجد إشعارات'}</div>
        ) : items.map(n => (
          <div key={n.id} data-tour="general-notifications-row" className={`flex items-start gap-3 px-4 py-3 border-b border-gray-50 last:border-0 ${!n.is_read ? 'bg-blue-50/40' : ''} ${actedOf(n.id) ? 'opacity-50' : ''}`}>
            <input type="checkbox" aria-label="تحديد" {...sel.boxProps(n)} className="mt-1 accent-brand-600" />
            <span className="text-lg leading-none mt-0.5">{n.type_icon}</span>
            <div className="flex-1 min-w-0 cursor-pointer" onClick={() => openNotif(n)}>
              <div className={`text-sm ${n.is_read ? 'text-gray-700' : 'font-semibold text-gray-900'}`}>{n.title}</div>
              {n.body && <div className="text-xs text-gray-500 mt-0.5 line-clamp-2">{n.body}</div>}
              <div className="text-[11px] text-gray-400 mt-1">{n.time_ago || timeAgo(n.created_at)} · {n.type_label}</div>
              {actedOf(n.id) && <div className="text-[11px] font-semibold text-gray-600 mt-0.5">{CHIP[actedOf(n.id).result]}</div>}
            </div>
            {!n.is_read && <span className="w-2 h-2 rounded-full bg-blue-500 mt-1.5 shrink-0" />}
          </div>
        ))}
      </div>

      <SelectionBar selection={sel} testId="notifications-bulk-bar">
        <div className="flex flex-1 items-center gap-2" data-tour="general-notifications-bulk">
          <button data-tour="general-notifications-mark-read" disabled={busy} onClick={() => runBulk('read')} className="text-xs bg-white border border-gray-200 rounded-lg px-3 py-1.5 hover:bg-gray-50">تعليم كمقروء</button>
          <button data-tour="general-notifications-snooze" disabled={busy} onClick={() => runBulk('snooze', 60)} className="text-xs bg-white border border-gray-200 rounded-lg px-3 py-1.5 hover:bg-amber-50">تأجيل ساعة</button>
          <button data-tour="general-notifications-delete" disabled={busy} onClick={() => runBulk('delete')} className="text-xs bg-white border border-red-200 text-red-600 rounded-lg px-3 py-1.5 hover:bg-red-50">حذف</button>
        </div>
      </SelectionBar>

      {items.length >= limit && (
        <div className="text-center mt-4">
          <button data-tour="general-notifications-load-more" onClick={() => setLimit(l => l + PAGE)} disabled={isFetching}
            className="text-sm border border-gray-200 rounded-xl px-5 py-2 hover:bg-gray-50 disabled:opacity-50">
            {isFetching ? 'جارٍ التحميل…' : 'تحميل المزيد'}
          </button>
        </div>
      )}
    </div>
  )
}
