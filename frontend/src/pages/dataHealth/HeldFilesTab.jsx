/**
 * Held files tab (الملفات المحجوزة) of /data-health — admin only (the server refuses everyone else).
 * Files the rules moved out of the media folder wait here before the final purge. A row never carries a
 * path or a hash. A thumbnail shows only when the server says `has_thumbnail` (item images only; never a
 * prescription). Restore asks for an inline confirmation, not a modal.
 */
import { cloneElement, Fragment, useEffect, useState } from 'react'
import useColumnOrder from '../../hooks/useColumnOrder'
import ColumnOrderReset from '../../components/ColumnOrderReset'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { dataHealthApi } from '../../api/client'
import useSortableRows from '../../hooks/useSortableRows'
import SortTh from '../../components/SortTh'
import { TD, TH, errText, fmtBytes, fmtDate } from './format'

function Thumbnail({ id }) {
  const [url, setUrl] = useState(null)
  useEffect(() => {
    let objectUrl = null
    let alive = true
    dataHealthApi.thumbnail(id)
      .then(({ data }) => {
        if (!alive) return
        objectUrl = URL.createObjectURL(data)
        setUrl(objectUrl)
      })
      .catch(() => {})
    return () => {
      alive = false
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [id])
  if (!url) return <div className="w-12 h-12 rounded bg-gray-100" />
  return <img src={url} alt="" className="w-12 h-12 rounded object-cover border border-gray-200" />
}

function stateOf(r) {
  if (r.purged_at) return { label: 'حُذف نهائيًا', cls: 'text-gray-500' }
  if (r.restored_at) return { label: 'مسترجع', cls: 'text-emerald-700' }
  return { label: 'محجوز', cls: 'text-gray-800' }
}

const heldValue = (r, key) => (key === 'state' ? stateOf(r).label : r[key])

function RestoreCell({ row }) {
  const qc = useQueryClient()
  const [confirming, setConfirming] = useState(false)
  const restore = useMutation({
    mutationFn: () => dataHealthApi.restore(row.id),
    onSuccess: () => { setConfirming(false); qc.invalidateQueries({ queryKey: ['data-health'] }) },
  })
  if (!row.can_restore) return <span className="text-xs text-gray-400">—</span>
  if (!confirming) {
    return (
      <button type="button" className="btn-secondary !text-xs !px-2 !py-1" data-tour="data-health-main-restore"
              onClick={() => setConfirming(true)}>
        استرجاع
      </button>
    )
  }
  return (
    <div className="flex flex-wrap items-center gap-1">
      <span className="text-xs text-gray-600">يرجع الملف لمكانه؟</span>
      <button type="button" className="btn-primary !text-xs !px-2 !py-1" disabled={restore.isPending}
              onClick={() => restore.mutate()}>
        {restore.isPending ? '…' : 'نعم، استرجع'}
      </button>
      <button type="button" className="btn-ghost !text-xs !px-2 !py-1" disabled={restore.isPending}
              onClick={() => { setConfirming(false); restore.reset() }}>
        إلغاء
      </button>
      {restore.isError && <span className="text-xs text-red-600 w-full">{errText(restore.error)}</span>}
    </div>
  )
}

export default function HeldFilesTab() {
  const [state, setState] = useState('held')
  const q = useQuery({
    queryKey: ['data-health', 'held', state],
    queryFn: () => dataHealthApi.held(state).then(r => r.data),
  })
  const rows = q.data?.rows || []
  const { sorted, headerProps: h } = useSortableRows(rows, { getValue: heldValue, persistKey: 'data-health-held' })

  const co = useColumnOrder('data_health.held', [{ key: 'thumb', pinned: true }, { key: 'rule_label_ar' }, { key: 'record_type_ar' }, { key: 'size' }, { key: 'moved_at' }, { key: 'purge_after' }, { key: 'deleted_by' }, { key: 'state' }, { key: 'restore', pinned: true }])
  const heads = {
    thumb: <SortTh className={TH}><span className="sr-only">صورة</span></SortTh>,
    rule_label_ar: <SortTh {...h('rule_label_ar', 'text')} className={TH}>القاعدة</SortTh>,
    record_type_ar: <SortTh {...h('record_type_ar', 'text')} className={TH}>السجل</SortTh>,
    size: <SortTh {...h('size', 'number')} className={TH}>الحجم</SortTh>,
    moved_at: <SortTh {...h('moved_at', 'date')} className={TH}>تاريخ الحجز</SortTh>,
    purge_after: <SortTh {...h('purge_after', 'date')} className={TH}>يُحذف نهائيًا بعد</SortTh>,
    deleted_by: <SortTh {...h('deleted_by', 'text')} className={TH}>حذفه</SortTh>,
    state: <SortTh {...h('state', 'text')} className={TH}>الحالة</SortTh>,
    restore: <SortTh className={TH}><span className="sr-only">إجراء</span></SortTh>,
  }
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex gap-1 bg-gray-100 rounded-lg p-1">
          {[['held', 'المحجوزة الآن'], ['all', 'الكل (مع المسترجع والمحذوف)']].map(([k, label]) => (
            <button key={k} type="button" onClick={() => setState(k)}
                    className={`px-3 py-1 rounded-md text-xs ${state === k ? 'bg-white shadow text-brand-700 font-semibold' : 'text-gray-600'}`}>
              {label}
            </button>
          ))}
        </div>
        {q.data && (
          <span className="text-xs text-gray-500">
            {q.data.total > rows.length ? `يظهر أحدث ${rows.length} من ${q.data.total}` : `${q.data.total} ملف`}
          </span>
        )}
      </div>
      <p className="text-xs text-gray-500">الصور المصغّرة لصور الأصناف فقط؛ لا تظهر أبدًا لصور الروشتات أو المحادثات.
        {' '}<ColumnOrderReset isCustom={co.isCustom} reset={co.reset} /></p>

      {q.isLoading && <p className="text-sm text-gray-500">جارٍ التحميل…</p>}
      {q.isError && <p className="text-sm text-red-600">{errText(q.error)}</p>}
      {q.data && !rows.length && <p className="card p-3 text-sm text-gray-500">لا توجد ملفات محجوزة.</p>}
      {rows.length > 0 && (
        <div className="card p-0 overflow-x-auto" data-tour="data-health-main-held">
          <table className="w-full">
            <thead className="bg-gray-50"><tr>
              {co.ordered.map(c => cloneElement(heads[c.key], { key: c.key, colProps: co.colProps(c.key), dropTarget: co.dropTarget }))}
            </tr></thead>
            <tbody className="divide-y divide-gray-100">
              {sorted.map(r => {
                const st = stateOf(r)
                const cells = {
                  thumb: (
                    <td className={TD}>{r.has_thumbnail ? <Thumbnail id={r.id} /> : null}</td>
                  ),
                  rule_label_ar: (
                    <td className={TD}>{r.rule_label_ar}</td>
                  ),
                  record_type_ar: (
                    <td className={TD}>{r.record_type_ar || '—'}{r.record_id ? <span className="text-xs text-gray-400 ms-1">#{r.record_id}</span> : null}</td>
                  ),
                  size: (
                    <td className={`${TD} tabular-nums`} dir="ltr">{fmtBytes(r.size)}</td>
                  ),
                  moved_at: (
                    <td className={TD}>{fmtDate(r.moved_at)}</td>
                  ),
                  purge_after: (
                    <td className={TD}>{fmtDate(r.purge_after)}</td>
                  ),
                  deleted_by: (
                    <td className={TD}>{r.deleted_by || <span className="text-gray-400">{r.staff_hold ? 'غير معروف' : 'القاعدة'}</span>}</td>
                  ),
                  state: (
                    <td className={`${TD} ${st.cls}`}>{st.label}</td>
                  ),
                  restore: (
                    <td className={TD}><RestoreCell row={r} /></td>
                  ),
                }
                return (
                  <tr key={r.id}>
                    {co.ordered.map(c => <Fragment key={c.key}>{cells[c.key]}</Fragment>)}
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
