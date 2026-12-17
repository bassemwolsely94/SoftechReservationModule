/**
 * PreparePanel — «تجهيز التحويل»: the inline panel on the transfer detail page (spec §6.3).
 *
 * The SERVER decides everything: who may prepare / approve (tr.can_prepare, tr.can_approve,
 * tr.approve_refusal), which lots are suggested, the live stock and the route. This panel shows
 * those decisions and sends the user's inputs back; it computes no permission and no total.
 *
 * Grid per line: item · qty · lots (batch · expiry (qty)) · sending live stock · receiving
 * stock · receiving sales per month · in transit. Keys: useGridKeyboard (↑↓ move the row).
 */
import { Fragment, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { transfersApi } from '../../api/client'
import SortTh from '../SortTh'
import useSortableRows from '../../hooks/useSortableRows'
import useGridKeyboard from '../../hooks/useGridKeyboard'
import useColumnOrder from '../../hooks/useColumnOrder'
import ColumnOrderReset from '../ColumnOrderReset'
import { fmtExpiry, errText, num, qtyOk } from './transferUi'

const LOT_EDIT_STATUSES = ['draft', 'needs_revision']
const UNIT_AR = { pack: 'علبة', strip: 'شريط' }
const NEXT_STAGE = 'يأتي في المرحلة التالية'
const getValue = (r, k) => r[k]

function LotsCell({ lots }) {
  if (!lots?.length) return <span className="text-gray-300">—</span>
  return (
    <div className="space-y-0.5">
      {lots.map((l, i) => (
        <div key={i} className="text-xs text-gray-700 whitespace-nowrap">
          {l.batch || '—'} · {fmtExpiry(l.expiry)} <span className="font-bold">({Number(l.qty)})</span>
          {l.unit === 'strip' && <span className="text-gray-400"> {UNIT_AR.strip}</span>}
        </div>
      ))}
    </div>
  )
}

function LotsEditor({ line, lots, onChange }) {
  const set = (i, patch) => onChange(lots.map((l, j) => (j === i ? { ...l, ...patch } : l)))
  const add = () => onChange([...lots, {
    expiry: '', storecode: lots[0]?.storecode || '', batch: '', qty: '', unit: 'pack',
  }])
  const cls = 'border border-gray-300 rounded px-1 py-0.5 text-xs'
  return (
    <div className="space-y-1">
      {lots.map((l, i) => (
        <div key={i} className="flex items-center gap-1 flex-wrap">
          <input type="date" value={l.expiry} onChange={e => set(i, { expiry: e.target.value })}
            className={`${cls} w-32`} aria-label="الصلاحية" />
          <input value={l.storecode} onChange={e => set(i, { storecode: e.target.value })}
            className={`${cls} w-14`} placeholder="المخزن" aria-label="المخزن" />
          <input value={l.batch} onChange={e => set(i, { batch: e.target.value })}
            className={`${cls} w-20`} placeholder="التشغيلة" aria-label="التشغيلة" />
          <input type="number" min="0" step="0.001" value={l.qty}
            onChange={e => set(i, { qty: e.target.value })}
            className={`${cls} w-16 text-center`} aria-label="الكمية" />
          {line.unit_options.length > 1 && (
            <select value={l.unit} onChange={e => set(i, { unit: e.target.value })} className={cls}>
              {line.unit_options.map(u => <option key={u} value={u}>{UNIT_AR[u]}</option>)}
            </select>
          )}
          <button type="button" onClick={() => onChange(lots.filter((_, j) => j !== i))}
            className="text-xs text-red-500 px-1" title="حذف التشغيلة">×</button>
        </div>
      ))}
      <button type="button" onClick={add} className="text-xs text-blue-600 hover:underline">+ تشغيلة</button>
    </div>
  )
}

export default function PreparePanel({ tr, onChanged }) {
  const [lotEdits, setLotEdits] = useState({})       // item_id -> lots[] (only edited lines)
  const [qtyEdits, setQtyEdits] = useState({})       // item_id -> approved quantity (string)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [vehicle, setVehicle] = useState('manual')   // 'manual' | 'direct' (direct only when the server offers it)

  const view = useQuery({
    queryKey: ['transfer-prepare', tr.id, tr.status],
    queryFn: () => transfersApi.prepare(tr.id).then(r => r.data),
    staleTime: 15_000,
  })

  const canEditLots = !!tr.can_prepare && LOT_EDIT_STATUSES.includes(tr.status)
  const canApprove = tr.status === 'pending' && !!tr.can_approve

  const rows = useMemo(
    () => (view.data?.lines || []).map(v => ({ ...v, id: v.item_id, qty: num(v.approved_quantity ?? v.quantity) })),
    [view.data],
  )
  const { sorted, headerProps } = useSortableRows(rows, { getValue })
  const kb = useGridKeyboard({ rows: sorted, getKey: r => r.id })

  const lotsOf = r => lotEdits[r.id] ?? r.lots
  const qtyOf = r => qtyEdits[r.id] ?? String(r.approved_quantity ?? r.quantity ?? '')
  const startEdit = r => setLotEdits(p => (p[r.id] ? p : { ...p, [r.id]: r.lots.map(l => ({ ...l })) }))

  async function run(tag, fn, ok) {
    setBusy(tag); setError(''); setInfo('')
    try {
      await fn()
      if (ok) setInfo(ok)
      return true
    } catch (e) {
      setError(errText(e))
      return false
    } finally { setBusy('') }
  }

  const refresh = () => run('refresh', () => view.refetch(), 'تم تحديث الأرصدة')

  async function saveLots() {
    const lines = Object.entries(lotEdits).map(([item_id, lots]) => ({
      item_id: Number(item_id),
      lots: lots.map(l => ({
        expiry: l.expiry, storecode: l.storecode, batch: l.batch || '', qty: l.qty, unit: l.unit || 'pack',
      })),
    }))
    if (!lines.length) return
    const ok = await run('lots', () => transfersApi.saveLots(tr.id, { lines }), 'تم حفظ التشغيلات')
    if (ok) { setLotEdits({}); await view.refetch(); onChanged?.() }
  }

  // Approve sends every line's figure: never before the grid has loaded, never a cleared / invalid input
  const gridReady = !!view.data && !view.isError && rows.length > 0
  const badQty = rows.some(r => !qtyOk(qtyOf(r)))
  const directOk = !!tr.direct_available
  const approveBlocked = !canApprove || !gridReady || badQty || busy === 'approve'

  async function approve() {
    if (approveBlocked) return
    const items = rows.map(r => ({ item_id: r.item_id, approved_quantity: Number(qtyOf(r)) }))
    const ok = await run('approve', () => transfersApi.approve(tr.id, { vehicle: directOk ? vehicle : 'manual', items }))
    if (ok) onChanged?.()
  }

  const down = !!view.data && rows.some(r => r.send_stock == null)
  const th = 'text-right pb-2 px-2 text-xs font-semibold text-gray-400'
  // movable columns: ↑↓ (useGridKeyboard) moves rows only, so the column order changes nothing there
  const cols = [
    { key: 'name', label: 'الصنف', type: 'text', cell: r => <td className="py-2 px-2 font-medium text-gray-800">{r.name}</td> },
    { key: 'qty', label: canApprove ? 'الكمية المعتمدة' : 'الكمية', type: 'number', cell: r => (
      <td className="py-2 px-2">
        {canApprove ? (
          <input type="number" min="0" step="0.001" value={qtyOf(r)}
            onChange={e => setQtyEdits(p => ({ ...p, [r.id]: e.target.value }))}
            className={`w-20 border rounded-lg px-2 py-1 text-center font-bold text-sm ${qtyOk(qtyOf(r)) ? 'border-blue-300' : 'border-red-400'}`}
            aria-label={`الكمية المعتمدة — ${r.name}`} />
        ) : (
          <span className="font-bold">{r.qty ?? '—'}</span>
        )}
        {canApprove && !qtyOk(qtyOf(r)) && (
          <div role="alert" className="text-[11px] text-red-600 mt-0.5">أدخل الكمية</div>
        )}
      </td>) },
    { key: 'lots', label: 'التشغيلة / الصلاحية', cell: r => (
      <td className="py-2 px-2">
        {canEditLots && lotEdits[r.id]
          ? <LotsEditor line={r} lots={lotsOf(r)} onChange={l => setLotEdits(p => ({ ...p, [r.id]: l }))} />
          : <LotsCell lots={r.lots} />}
        {canEditLots && !lotEdits[r.id] && (
          <button type="button" onClick={() => startEdit(r)} className="text-xs text-blue-600 hover:underline">
            تعديل التشغيلات
          </button>
        )}
      </td>) },
    { key: 'send_stock', label: 'رصيد المصدر (لحظي)', type: 'number', cell: r => (
      <td className="py-2 px-2">
        {r.send_stock == null ? <span className="text-amber-600">؟</span> : r.send_stock}
      </td>) },
    { key: 'receive_stock', label: 'رصيد المستلم', type: 'number', cell: r => <td className="py-2 px-2">{r.receive_stock}</td> },
    { key: 'receive_rate', label: 'بيع المستلم/ش', type: 'number', cell: r => <td className="py-2 px-2">{r.receive_rate}</td> },
    { key: 'in_transit', label: 'بالطريق', type: 'number', cell: r => <td className="py-2 px-2">{r.in_transit}</td> },
  ]
  const co = useColumnOrder('transfers.prepare', cols)

  return (
    <div className="card animate-fade-in" data-tour="transfers-prepare-panel">
      <div className="flex items-center gap-2 mb-3 flex-wrap">
        <h2 className="font-bold text-gray-800 text-sm">🧰 تجهيز التحويل</h2>
        {view.data?.route && (
          <span className="text-xs text-gray-500">
            المسار: {view.data.route.mode === 'direct' ? 'مباشر' : 'عبر المركز الرئيسي'}
            {!view.data.route.is_set && <span className="text-amber-600"> · لم يُحدَّد المسار</span>}
          </span>
        )}
        {tr.prepared_by_name && <span className="text-xs text-gray-400">أعدّه: {tr.prepared_by_name}</span>}
        {tr.packed_by_name && <span className="text-xs text-gray-400">جهّزه: {tr.packed_by_name}</span>}
        <button type="button" data-tour="transfers-prepare-refresh" onClick={refresh}
          disabled={busy === 'refresh' || view.isFetching}
          className="ms-auto text-xs px-3 py-1.5 rounded-lg border border-gray-300 text-gray-600 hover:bg-gray-50 disabled:opacity-50">
          ⟳ تحديث الأرصدة
        </button>
      </div>

      {view.isLoading && <div className="text-xs text-gray-400 py-4">جارٍ تحميل الأرصدة…</div>}
      {view.isError && <div className="text-xs text-red-600 py-2">{errText(view.error, 'تعذّر تحميل التجهيز')}</div>}

      {view.data && (
        <>
          <div className="text-xs text-gray-400 mb-2">
            <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} className="float-left" />
            رصيد المصدر حتى {view.data.as_of}
            {(view.data.notes || []).map((n, i) => <span key={i} className="block text-amber-600">{n}</span>)}
            {down && <span className="block text-amber-600">رصيد فرع المصدر غير متاح الآن</span>}
          </div>
          <div className="overflow-x-auto" data-tour="transfers-prepare-grid" {...kb.containerProps}>
            <table className="w-full text-sm" dir="rtl">
              <thead>
                <tr className="border-b border-gray-100">
                  {co.ordered.map(c => (c.type
                    ? <SortTh key={c.key} {...headerProps(c.key, c.type)} className={th}
                              colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
                    : <SortTh key={c.key} className={th} colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>))}
                </tr>
              </thead>
              <tbody>
                {sorted.map(r => {
                  const rp = kb.rowProps(r)
                  return (
                    <tr key={r.id} {...rp} className={`border-b border-gray-50 align-top ${rp.className}`}>
                      {co.ordered.map(c => <Fragment key={c.key}>{c.cell(r)}</Fragment>)}
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          <div className="text-[11px] text-gray-400 mt-1">⌨ ↑↓ تنقل بين الأصناف</div>
        </>
      )}

      {error && <div role="alert" className="mt-3 text-xs bg-red-50 border border-red-200 text-red-700 rounded-lg px-3 py-2">{error}</div>}
      {info && !error && <div className="mt-3 text-xs text-green-700">{info}</div>}
      {!canApprove && tr.status === 'pending' && tr.approve_refusal && (
        <div className="mt-3 text-xs text-gray-500">{tr.approve_refusal}</div>
      )}

      <div className="flex items-center gap-2 flex-wrap mt-4">
        {canEditLots && (
          <button type="button" data-tour="transfers-prepare-lots" onClick={saveLots}
            disabled={!Object.keys(lotEdits).length || busy === 'lots'}
            className="btn-primary text-sm disabled:opacity-50">
            حفظ التشغيلات
          </button>
        )}
        {tr.status === 'pending' && (
          <>
            {directOk && <div role="radiogroup" aria-label="طريقة الإدخال في سوفتك" data-tour="transfers-prepare-vehicle"
              className="flex bg-gray-100 rounded-lg p-0.5 gap-0.5">
              {[['manual', 'يدوي'], ['direct', 'مباشر في سوفتك']].map(([v, label]) => (
                <button key={v} type="button" role="radio" aria-checked={vehicle === v} onClick={() => setVehicle(v)}
                  className={`px-3 py-1.5 rounded-md text-xs font-semibold transition-all ${
                    vehicle === v ? 'bg-white shadow text-gray-900' : 'text-gray-500 hover:text-gray-700'
                  }`}>{label}</button>
              ))}
            </div>}
            <button type="button" data-tour="transfers-prepare-approve" onClick={approve}
              disabled={approveBlocked}
              className="text-sm px-4 py-2 rounded-lg font-semibold bg-blue-600 hover:bg-blue-700 text-white disabled:opacity-40">
              {directOk && vehicle === 'direct' ? 'اعتماد ← كتابة مباشرة في سوفتك' : 'اعتماد ← إدخال يدوي'}
            </button>
            {!directOk && tr.direct_refusal && <span className="text-xs text-gray-600">{tr.direct_refusal}</span>}
            <button type="button" disabled title={NEXT_STAGE}
              className="text-sm px-4 py-2 rounded-lg border border-gray-200 text-gray-400 cursor-not-allowed">
              اعتماد ← الروبوت <span className="text-[10px]">· {NEXT_STAGE}</span>
            </button>
          </>
        )}
      </div>
    </div>
  )
}
