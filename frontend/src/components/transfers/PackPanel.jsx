/**
 * PackPanel — the packing step after approval, at the sending branch (spec §6.3).
 *
 * Shown only when the server says tr.can_pack (status, role/branch and the two-person rule are
 * the server's). Every line is listed; a quantity may only go DOWN from the approved figure — the
 * input is capped for calm UX, the server (POST /pack/) is the authority and its Arabic refusal
 * is shown inline. Keys: useGridKeyboard (↑↓ rows; Enter resets the row to the approved figure).
 * A refused direct write comes back to «معتمد» (R15): its reason (tr.write_error, plain Arabic from the server)
 * shows at the top, unless the page is already showing the same text as this pack click's result.
 */
import { Fragment, useMemo, useState } from 'react'
import { transfersApi } from '../../api/client'
import SortTh from '../SortTh'
import useSortableRows from '../../hooks/useSortableRows'
import useGridKeyboard from '../../hooks/useGridKeyboard'
import useColumnOrder from '../../hooks/useColumnOrder'
import ColumnOrderReset from '../ColumnOrderReset'
import { errText, qtyOk } from './transferUi'
import Preview125 from './Preview125'

const getValue = (r, k) => r[k]

export default function PackPanel({ tr, onChanged, packWrite }) {
  const [qtys, setQtys] = useState({})   // line id -> packed quantity (string)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const rows = useMemo(() => (tr.items || []).map(l => ({
    id: l.id,
    item: l.item,
    name: l.item_name,
    approved: Number(l.approved_quantity ?? l.quantity),
  })), [tr.items])

  const { sorted, headerProps } = useSortableRows(rows, { getValue })
  const kb = useGridKeyboard({
    rows: sorted,
    getKey: r => r.id,
    onConfirm: r => setQtys(p => ({ ...p, [r.id]: String(r.approved) })),
  })

  const writeError = tr.vehicle === 'direct' ? (tr.write_error || '').trim() : ''
  const showWriteError = !!writeError && writeError !== packWrite?.detail
  const qtyOf = r => qtys[r.id] ?? String(r.approved)
  const th = 'text-right pb-2 px-2 text-xs font-semibold text-gray-400'
  // movable columns: ↑↓ / Enter (useGridKeyboard) work on rows, never on a column position
  const cols = [
    { key: 'name', label: 'الصنف', type: 'text', cell: r => <td className="py-2 px-2 font-medium text-gray-800">{r.name}</td> },
    { key: 'approved', label: 'المعتمد', type: 'number', cell: r => <td className="py-2 px-2 text-blue-700 font-bold">{r.approved}</td> },
    { key: 'packed', label: 'المُجهَّز', cell: r => {
      const lowered = Number(qtyOf(r)) < r.approved
      return (
        <td className="py-2 px-2">
          <input type="number" min="0" max={r.approved} step="0.001" value={qtyOf(r)}
            data-tour="transfers-pack-qty"
            onChange={e => setQtys(p => ({ ...p, [r.id]: e.target.value }))}
            className={`w-24 border rounded-lg px-2 py-1 text-center font-bold text-sm ${lowered ? 'border-orange-400 text-orange-700' : 'border-gray-300'}`}
            aria-label={`الكمية المُجهَّزة — ${r.name}`} />
          {!qtyOk(qtyOf(r)) && <div role="alert" className="text-[11px] text-red-600 mt-0.5">أدخل الكمية</div>}
        </td>
      )
    } },
  ]
  const co = useColumnOrder('transfers.pack', cols)

  // Pack sends every line: a cleared / invalid input is NOT 0 (that would close the line as «nothing sent»)
  const badQty = rows.some(r => !qtyOk(qtyOf(r)))
  const blocked = busy || rows.length === 0 || badQty

  async function done() {
    if (blocked) return
    setBusy(true); setError('')
    try {
      const res = await transfersApi.pack(tr.id, {
        lines: rows.map(r => ({ item_id: r.item, packed_quantity: Number(qtyOf(r)) })),
      })
      // the direct writer's outcome (null for the manual vehicle); the page shows it after this panel unmounts
      onChanged?.(res?.data?.write || null)
    } catch (e) {
      setError(errText(e))
    } finally { setBusy(false) }
  }

  return (
    <div className="card animate-fade-in" data-tour="transfers-pack-panel">
      <div className="flex items-center gap-2 mb-3">
        <h2 className="font-bold text-gray-800 text-sm">📦 تجهيز الشحنة</h2>
        <span className="text-xs text-gray-400">الكمية تنزل فقط — لا تزيد عن المعتمد</span>
        {tr.prepared_by_name && <span className="text-xs text-gray-400">أعدّه: {tr.prepared_by_name}</span>}
        <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} className="ms-auto" />
      </div>
      {showWriteError && (
        <div role="status" data-tour="transfers-pack-write-error"
          className="text-xs bg-red-50 border border-red-200 text-red-700 rounded-lg px-3 py-2 mb-3">
          رُفض الإدخال المباشر: {writeError}
        </div>
      )}
      <div className="overflow-x-auto" data-tour="transfers-pack-grid" {...kb.containerProps}>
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
                <tr key={r.id} {...rp} className={`border-b border-gray-50 ${rp.className}`}>
                  {co.ordered.map(c => <Fragment key={c.key}>{c.cell(r)}</Fragment>)}
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <div className="text-[11px] text-gray-400 mt-1">⌨ ↑↓ تنقل · Enter يعيد الكمية للمعتمد</div>
      {tr.vehicle === 'direct' && <Preview125 tr={tr} />}
      {error && <div role="alert" className="mt-3 text-xs bg-red-50 border border-red-200 text-red-700 rounded-lg px-3 py-2">{error}</div>}
      <div className="mt-4">
        <button type="button" data-tour="transfers-pack-done" onClick={done} disabled={blocked}
          className="text-sm px-4 py-2 rounded-lg font-semibold bg-teal-600 hover:bg-teal-700 text-white disabled:opacity-50">
          ✓ تم التجهيز
        </button>
      </div>
    </div>
  )
}
