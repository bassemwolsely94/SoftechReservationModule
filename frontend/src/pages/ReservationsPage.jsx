import { useCallback, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { reservationsApi, branchesApi } from '../api/client'
import { StatusBadge, PriorityBadge, STATUS_OPTIONS, PRIORITY_OPTIONS } from '../components/StatusBadge'
import BranchMultiSelect from '../components/BranchMultiSelect'
import MultiSelectFilter from '../components/MultiSelectFilter'
import DataFreshnessBar from '../components/DataFreshnessBar'
import CancelReasonPicker, { cancelNote, EMPTY_CANCEL } from '../components/CancelReasonPicker'
import useAuthStore from '../store/authStore'
import { format } from 'date-fns'
import { ar } from 'date-fns/locale'
import SortTh from '../components/SortTh'
import useServerSort from '../hooks/useServerSort'
import useColumnOrder from '../hooks/useColumnOrder'
import ColumnOrderReset from '../components/ColumnOrderReset'
import useRowSelection from '../hooks/useRowSelection'
import useActedRows from '../hooks/useActedRows'
import SelectAllBox from '../components/SelectAllBox'
import SelectionBar from '../components/SelectionBar'
import { countsToResult, settleBulk } from '../utils/bulkSettle'

const getKey = r => r.id

const toLatinDigits = s => s ? s.replace(/[٠-٩]/g, d => String.fromCharCode(d.charCodeAt(0) - 0x660)) : s

// ── Status transition graph (mirrors backend _VALID_TRANSITIONS) ──────────────
const VALID_TRANSITIONS = {
  pending:   ['available', 'cancelled', 'expired'],
  available: ['contacted', 'confirmed', 'cancelled', 'expired'],
  contacted: ['confirmed', 'available', 'cancelled', 'expired'],
  confirmed: ['fulfilled', 'cancelled', 'expired'],
  expired:   ['pending'],
  fulfilled: [],
  cancelled: [],
}

const STATUS_LABELS = {
  pending:   'قيد الانتظار',
  available: 'المخزون متاح',
  contacted: 'تم التواصل',
  confirmed: 'مؤكد — قادم',
  fulfilled: 'تم التسليم',
  cancelled: 'ملغي',
  expired:   'منتهي',
}

// Natural forward order — used to prevent showing backward jumps in bulk
const STATUS_ORDER = ['pending', 'available', 'contacted', 'confirmed', 'fulfilled']

// multi-select filter options ({code, name})
const STATUS_FILTER_OPTIONS = STATUS_OPTIONS.map(o => ({ code: o.value, name: o.label }))
const PRIORITY_FILTER_OPTIONS = PRIORITY_OPTIONS.map(o => ({ code: o.value, name: o.label }))
const joinOrUndef = arr => (arr.length ? arr.join(',') : undefined)

function FilterBar({ filters, onChange, branches }) {
  return (
    <div className="card mb-4 flex flex-wrap gap-3 items-center" dir="rtl" data-tour="reservations-list-filters">
      <input
        type="text"
        placeholder="بحث بالاسم أو الرقم..."
        className="input-field w-48"
        value={filters.search}
        onChange={e => onChange({ ...filters, search: e.target.value, page: 1 })}
      />
      <MultiSelectFilter className="w-44" showCode={false} allLabel="كل الحالات"
        options={STATUS_FILTER_OPTIONS} selected={filters.status}
        onChange={v => onChange({ ...filters, status: v, page: 1 })} />
      <MultiSelectFilter className="w-36" showCode={false} allLabel="كل الأولويات"
        options={PRIORITY_FILTER_OPTIONS} selected={filters.priority}
        onChange={v => onChange({ ...filters, priority: v, page: 1 })} />
      <BranchMultiSelect className="w-52" branches={branches || []}
        selected={filters.branch}
        onChange={v => onChange({ ...filters, branch: v, page: 1 })} />
      <button data-tour="reservations-list-clear-filters"
        className="btn-secondary text-sm"
        onClick={() => onChange({ search: '', status: [], priority: [], branch: [], ordering: filters.ordering, page: 1 })}
      >
        مسح الفلاتر
      </button>
    </div>
  )
}

// ── Bulk action toolbar ────────────────────────────────────────────────────────
function BulkActions({ selectedIds, selectedReservations, onAction }) {
  const [bulkStatus, setBulkStatus] = useState('')
  const [bulkCancel, setBulkCancel] = useState(EMPTY_CANCEL)
  const bulkNote = bulkStatus === 'cancelled' ? cancelNote(bulkCancel) : ''
  const [loading, setLoading] = useState(false)

  // Compute which target statuses are valid for at least one selected reservation.
  // Only show forward transitions (by STATUS_ORDER index) + cancelled.
  const validOptions = (() => {
    const reachable = new Set()
    for (const r of selectedReservations) {
      const nexts = VALID_TRANSITIONS[r.status] || []
      nexts.forEach(s => reachable.add(s))
    }
    // Build ordered list: forward steps first (in stage order), then cancelled
    const forward = STATUS_ORDER.filter(s => reachable.has(s))
    const rest = ['cancelled', 'expired'].filter(s => reachable.has(s))
    return [...forward, ...rest].map(s => ({ value: s, label: STATUS_LABELS[s] || s }))
  })()

  // For the chosen target status, how many selected reservations can actually move?
  const previewCounts = (() => {
    if (!bulkStatus) return null
    let willUpdate = 0, willSkip = 0
    for (const r of selectedReservations) {
      const nexts = VALID_TRANSITIONS[r.status] || []
      nexts.includes(bulkStatus) ? willUpdate++ : willSkip++
    }
    return { willUpdate, willSkip }
  })()

  async function handleChangeStatus() {
    if (!bulkStatus) return
    setLoading(true)
    try {
      await onAction('change_status', { status: bulkStatus, note: bulkNote })
      setBulkStatus('')
      setBulkCancel(EMPTY_CANCEL)
    } finally {
      setLoading(false)
    }
  }

  async function handleExport() {
    setLoading(true)
    try {
      const res = await reservationsApi.bulk({ action: 'export', ids: selectedIds })
      const url = URL.createObjectURL(new Blob([res.data], {
        type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
      }))
      const a = document.createElement('a')
      a.href = url
      a.download = 'reservations.xlsx'
      a.click()
      URL.revokeObjectURL(url)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="flex flex-1 flex-wrap items-center gap-3" dir="rtl">
      <div className="flex flex-wrap items-center gap-3 text-sm">

        {/* Change status — only valid forward transitions */}
        <div className="flex items-center gap-2" data-tour="reservations-list-bulk-status">
          <select
            className="input-field text-xs py-1 w-48"
            value={bulkStatus}
            onChange={e => setBulkStatus(e.target.value)}
          >
            <option value="">تغيير الحالة...</option>
            {validOptions.length === 0
              ? <option disabled>لا توجد انتقالات متاحة</option>
              : validOptions.map(o => (
                  <option key={o.value} value={o.value}>{o.label}</option>
                ))
            }
          </select>
          {bulkStatus === 'cancelled' && (
            <div className="w-56"><CancelReasonPicker value={bulkCancel} onChange={setBulkCancel} compact /></div>
          )}
          <button
            disabled={!bulkStatus || loading || (bulkStatus === 'cancelled' && !bulkNote)}
            onClick={handleChangeStatus}
            className="btn-primary text-xs py-1 px-3 disabled:opacity-40"
          >
            {loading ? '...' : 'تطبيق'}
          </button>
        </div>

        <div className="h-4 border-r border-brand-200" />

        {/* Export */}
        <button
          disabled={loading}
          onClick={handleExport}
          data-tour="reservations-list-export"
          className="btn-secondary text-xs py-1 px-3 flex items-center gap-1"
        >
          📥 تصدير Excel
        </button>
      </div>

      {/* Preview: show update/skip counts before confirming */}
      {previewCounts && (
        <div className="flex items-center gap-3 text-xs px-4 py-1.5 rounded-lg bg-amber-50 border border-amber-200 text-amber-800">
          <span>سيتم تحديث <strong>{previewCounts.willUpdate}</strong> حجز</span>
          {previewCounts.willSkip > 0 && (
            <span className="text-amber-600">— سيتم تخطي <strong>{previewCounts.willSkip}</strong> لأن حالتها لا تسمح بهذا الانتقال</span>
          )}
        </div>
      )}
    </div>
  )
}

export default function ReservationsPage() {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const { user } = useAuthStore()
  const [searchParams] = useSearchParams()
  const [bulkMsg, setBulkMsg] = useState('')

  const [filters, setFilters] = useState({
    search: '',
    // multi-select arrays (none = all); ?status=pending (old links) or ?status=pending,available
    status: (searchParams.get('status') || '').split(',').filter(Boolean),
    priority: [],
    branch: [],
    ordering: '',
    page: 1,
  })

  const { data, isLoading, isFetching, isError, refetch } = useQuery({
    queryKey: ['reservations', filters],
    queryFn: () => reservationsApi.list({
      search: filters.search || undefined,
      status: joinOrUndef(filters.status),
      priority: joinOrUndef(filters.priority),
      branch: joinOrUndef(filters.branch),
      ordering: filters.ordering || undefined,
      page: filters.page,
    }).then(r => r.data),
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  })

  const { data: branches } = useQuery({
    queryKey: ['branches'],
    queryFn: () => branchesApi.list().then(r => r.data.results || r.data),
  })

  // every query parameter that changes which rows are listed clears the ticks and the faded rows
  const resetKey = [filters.search, filters.status.join(','), filters.priority.join(','), filters.branch.join(','),
    filters.ordering, filters.page].join('|')
  // a row we just changed stays listed, faded, until the list changes
  const acted = useActedRows({ rows: data?.results, getKey, resetKey })
  const reservations = acted.rows
  const { actedOf } = acted
  const isSelectable = useCallback(r => !actedOf(r.id), [actedOf])
  const sel = useRowSelection({ rows: reservations, getKey, isSelectable, resetKey })
  // paged list → the server sorts every reservation, not just this page
  const { headerProps } = useServerSort(filters.ordering, o => setFilters(f => ({ ...f, ordering: o, page: 1 })), {
    allowed: ['id', 'customer_sort', 'item_sort', 'branch__name', 'status_rank', 'priority_rank', 'follow_up_date', 'created_at'],
  })
  const totalCount = data?.count || 0
  const totalPages = Math.ceil(totalCount / 50)
  // every column but the checkbox opens the reservation (built here: selection + navigation)
  const columns = [
    { key: 'select', pinned: true, th: 'px-3 py-3', td: 'px-3 py-3', noLink: true,
      label: (
        <span data-tour="reservations-list-select">
          <SelectAllBox selection={sel} className="rounded border-gray-300 text-brand-600 focus:ring-brand-500" />
        </span>
      ),
      cell: r => (
        <input
          type="checkbox"
          aria-label="تحديد"
          {...sel.boxProps(r)}
          className="rounded border-gray-300 text-brand-600 focus:ring-brand-500"
        />
      ) },
    { key: 'id', sort: 'number', label: '#', td: 'px-4 py-3 text-gray-400 font-mono text-xs cursor-pointer', cell: r => r.id },
    { key: 'customer_sort', sort: 'text', label: 'العميل', td: 'px-4 py-3 cursor-pointer', cell: r => (<>
      <div className="font-semibold text-gray-800">{r.customer_name || r.contact_name}</div>
      <div className="text-xs text-gray-400">{r.customer_phone || r.contact_phone}</div>
    </>) },
    { key: 'item_sort', sort: 'text', label: 'الصنف', td: 'px-4 py-3 cursor-pointer', cell: r => {
      const primary = { name: r.item_name || r.manual_item_name || '—', code: r.item_softech_id }
      const extras = (r.lines || []).map(l => ({ name: l.item_name, code: l.item_softech_id }))
      const allItems = [primary, ...extras]
      return (
        <div className="space-y-0.5">
          {allItems.map((item, idx) => (
            <div key={idx} className="flex items-start gap-1">
              <span className="text-[10px] font-mono text-gray-400 shrink-0 mt-px">{idx + 1}.</span>
              <div className="min-w-0">
                <div className="text-xs font-medium text-gray-900 leading-snug break-words">{item.name}</div>
                {item.code && <div className="text-[10px] font-mono text-gray-400">كود: {item.code}</div>}
              </div>
            </div>
          ))}
        </div>
      )
    } },
    { key: 'branch__name', sort: 'text', label: 'الفرع', td: 'px-4 py-3 text-gray-600 text-xs cursor-pointer', cell: r => r.branch_name },
    { key: 'status_rank', sort: 'number', label: 'الحالة', td: 'px-4 py-3 cursor-pointer', cell: r => (<>
      <StatusBadge status={r.status} />
      {actedOf(r.id) && <div className="mt-1 text-[11px] font-semibold text-gray-600">✓ {STATUS_LABELS[actedOf(r.id).result] || 'تم التحديث'}</div>}
    </>) },
    { key: 'priority_rank', sort: 'number', label: 'الأولوية', td: 'px-4 py-3 cursor-pointer', cell: r => <PriorityBadge priority={r.priority} /> },
    { key: 'follow_up_date', sort: 'date', label: 'المتابعة', td: 'px-4 py-3 text-xs text-gray-500 cursor-pointer', cell: r => (
      r.follow_up_date
        ? toLatinDigits(format(new Date(r.follow_up_date), 'd MMM', { locale: ar }))
        : '—'
    ) },
    { key: 'created_at', sort: 'date', label: 'تاريخ الإنشاء', td: 'px-4 py-3 text-xs text-gray-400 cursor-pointer',
      cell: r => toLatinDigits(format(new Date(r.created_at), 'd MMM yyyy', { locale: ar })) },
  ]
  const co = useColumnOrder('reservations.list', columns)

  async function handleBulkAction(action, params) {
    setBulkMsg('')
    try {
      const sentKeys = [...sel.selected]
      const res = await reservationsApi.bulk({ action, ids: sentKeys, ...params })
      if (action !== 'export') {
        const d = res.data
        setBulkMsg(
          `✅ تم تحديث ${d.updated} حجز` +
          (d.skipped ? ` — تم تخطي ${d.skipped} بسبب قيود الحالة` : '')
        )
        // counts only: all done when nothing was skipped, otherwise untick all and show the counts
        settleBulk(countsToResult(sentKeys, d), {
          selection: sel, acted, rowOf: id => reservations.find(r => r.id === id),
          doneResult: params?.status || 'updated',
          doneRow: r => (params?.status ? { ...r, status: params.status } : r),
        })
        qc.invalidateQueries({ queryKey: ['reservations'] })
      }
    } catch (e) {
      setBulkMsg('❌ ' + (e.response?.data?.detail || 'حدث خطأ'))
    }
  }

  return (
    <div className="p-6 max-w-7xl mx-auto" dir="rtl">
      {/* Header */}
      <div className="flex items-center justify-between mb-5">
        <div className="flex items-center gap-3">
          <button
            onClick={() => navigate('/reservations')}
            className="text-sm text-gray-500 hover:text-brand-600 transition-colors flex items-center gap-1"
            title="عودة إلى الكانبان"
          >
            ⬛ كانبان
          </button>
          <div>
            <h1 className="text-2xl font-black text-gray-800">الحجوزات — قائمة</h1>
            <p className="text-sm text-gray-500">{totalCount.toLocaleString('en-US')} حجز</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <button onClick={() => navigate('/reservations/new')} className="btn-primary flex items-center gap-2" data-tour="reservations-list-new">
            <span className="text-lg">+</span>
            حجز جديد
          </button>
        </div>
      </div>

      {/* Stock freshness — reservations depend on up-to-date stock availability */}
      <DataFreshnessBar domains={['stock']} canEdit={user?.is_staff || user?.role === 'admin'} />

      <FilterBar filters={filters} onChange={setFilters} branches={branches} />

      {bulkMsg && (
        <div className="mb-3 text-sm px-4 py-2 rounded-lg bg-green-50 border border-green-200 text-green-700">
          {bulkMsg}
        </div>
      )}
      {co.isCustom && <div className="mb-2 text-left"><ColumnOrderReset isCustom={co.isCustom} reset={co.reset} /></div>}

      {/* Table */}
      <div data-tour="reservations-list-table" className={`card p-0 overflow-hidden transition-opacity ${isFetching ? 'opacity-70' : ''}`}>
        {isError ? (
          <div className="p-10 text-center">
            <div className="text-3xl mb-2">⚠️</div>
            <div className="text-red-600 font-medium mb-3">حدث خطأ أثناء تحميل الحجوزات</div>
            <button data-tour="reservations-list-retry" onClick={() => refetch()} className="btn-secondary text-sm">إعادة المحاولة</button>
          </div>
        ) : isLoading ? (
          <div className="p-8 text-center text-gray-400">جارٍ التحميل...</div>
        ) : reservations.length === 0 ? (
          <div className="p-12 text-center">
            <div className="text-4xl mb-3">📋</div>
            <div className="text-gray-500 font-medium">لا توجد حجوزات مطابقة للفلاتر</div>
          </div>
        ) : (
          <table className="w-full text-sm" data-tour="reservations-list-table">
            <thead className="bg-gray-50 border-b border-gray-100">
              <tr>
                {co.ordered.map(c => (
                  <SortTh key={c.key} {...(c.sort ? headerProps(c.key, c.sort) : {})}
                          className={c.th || 'text-right px-4 py-3 font-semibold text-gray-600'}
                          colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-50">
              {reservations.map(r => (
                <tr
                  key={r.id}
                  className={`hover:bg-brand-50 transition-colors duration-100 ${sel.selected.has(r.id) ? 'bg-brand-50' : ''} ${actedOf(r.id) ? 'opacity-50' : ''}`}
                >
                  {co.ordered.map(c => (
                    <td key={c.key} className={c.td}
                        onClick={c.noLink ? e => e.stopPropagation() : () => navigate(`/reservations/${r.id}`)}>
                      {c.cell(r)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        )}

        {/* Pagination */}
        {totalPages > 1 && (
          <div className="flex items-center justify-between px-4 py-3 border-t border-gray-100">
            <span className="text-sm text-gray-500">
              صفحة {filters.page} من {totalPages}
            </span>
            <div className="flex gap-2">
              <button
                disabled={filters.page <= 1}
                onClick={() => setFilters(f => ({ ...f, page: f.page - 1 }))}
                className="btn-secondary text-xs disabled:opacity-40"
              >السابق</button>
              <button
                disabled={filters.page >= totalPages}
                onClick={() => setFilters(f => ({ ...f, page: f.page + 1 }))}
                className="btn-secondary text-xs disabled:opacity-40"
              >التالي</button>
            </div>
          </div>
        )}
      </div>

      {/* Bulk actions: a slim strip under the table, only while rows are ticked */}
      <SelectionBar selection={sel} testId="reservations-bulk-bar">
        <BulkActions
          selectedIds={[...sel.selected]}
          selectedReservations={reservations.filter(r => sel.selected.has(r.id))}
          onAction={handleBulkAction}
        />
      </SelectionBar>
    </div>
  )
}
