/**
 * RemaindersTab — الباقي: lines of open buy lists a supplier was tried for and did not fully give.
 * Keys (useGridKeyboard): ↑↓ move · Enter = pick the next suggested supplier not tried yet.
 * The pick is the same server call as on the buy list (locked lines are refused there).
 */
import { useCallback, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { rpaPortalApi } from '../../../api/client'
import useGridKeyboard from '../../../hooks/useGridKeyboard'
import useSortableRows from '../../../hooks/useSortableRows'
import useHelpTab from '../../../help/useHelpTab'
import SortTh from '../../../components/SortTh'
import ColumnOrderReset from '../../../components/ColumnOrderReset'
import useColumnOrder from '../../../hooks/useColumnOrder'
import { asList, errText, supplierText } from './shared.jsx'

// the server names the next supplier to try (best-ranked, not tried yet)
const nextSupplier = r => r.next_supplier || ''

export default function RemaindersTab() {
  useHelpTab('remainders')
  const qc = useQueryClient()
  const [err, setErr] = useState('')
  const q = useQuery({ queryKey: ['rpa-portal', 'remainders'], queryFn: () => rpaPortalApi.remainders().then(r => r.data) })
  const rows = useMemo(() => asList(q.data?.rows), [q.data])
  const suppliers = q.data?.suppliers || {}
  const { sorted, headerProps } = useSortableRows(rows, { persistKey: 'portal-remainders',
    getValue: (r, k) => (k === 'next' ? nextSupplier(r) : r[k]) })
  const pick = useMutation({
    mutationFn: ({ r, supplier }) => rpaPortalApi.pick(r.buylist_id, r.id, supplier),
    onSuccess: () => { setErr(''); qc.invalidateQueries({ queryKey: ['rpa-portal'] }) },
    onError: e => setErr(errText(e)),
  })
  const onConfirm = useCallback(r => { const s = nextSupplier(r); if (s) pick.mutate({ r, supplier: s }) }, [pick])
  const kb = useGridKeyboard({ rows: sorted, getKey: r => r.id, onConfirm })
  const columns = [
    { key: 'buylist_id', label: 'القائمة', sort: ['buylist_id', 'number'], th: 'p-2 text-start', td: 'p-2 tabular-nums',
      cell: r => `#${r.buylist_id} · ${r.seq}` },
    { key: 'item_name', label: 'الصنف', sort: ['item_name'], th: 'p-2 text-start', td: 'p-2',
      cell: r => <>{r.item_name} <span className="text-xs text-muted" dir="ltr">{r.item_code}</span></> },
    { key: 'needed_qty', label: 'المطلوب', sort: ['needed_qty', 'number'], th: 'p-2 text-end', td: 'p-2 text-end tabular-nums', cell: r => r.needed_qty },
    { key: 'remaining_qty', label: 'الباقي', sort: ['remaining_qty', 'number'], th: 'p-2 text-end', td: 'p-2 text-end tabular-nums',
      cell: r => r.remaining_qty },
    { key: 'tried', label: 'جُرِّب', th: 'p-2 text-start', td: 'p-2 text-xs text-muted', cell: r => (r.tried || []).map((t, i) => (
      <div key={i} className={t.may_have_ordered ? 'text-amber-700 dark:text-amber-300' : ''}>
        {supplierText(suppliers, t.supplier)}: {t.may_have_ordered
          ? <>سلة أُلغيت وربما طُلبت {t.portal_ref && <span dir="ltr">#{t.portal_ref}</span>} — راجع الموقع قبل اختيار مورد</>
          : t.accepted}
      </div>
    )) },
    { key: 'next', label: 'المورد التالي', sort: ['next'], th: 'p-2 text-start', td: 'p-2', cell: r => {
      const nxt = nextSupplier(r)
      return (<>
        {nxt ? (
          <button type="button" className="btn-secondary text-xs" disabled={pick.isPending}
                  onClick={() => pick.mutate({ r, supplier: nxt })}>{supplierText(suppliers, nxt)}</button>
        ) : <span className="text-xs text-muted">{r.may_have_ordered ? 'راجع الموقع ثم اختره من القائمة' : 'اختره من القائمة'}</span>}
        {r.chosen_supplier && <span className="text-xs text-muted ms-1">(المختار: {supplierText(suppliers, r.chosen_supplier)})</span>}
      </>)
    } },
  ]
  const co = useColumnOrder('rpa.portals.remainders', columns)

  return (
    <div className="space-y-2">
      {err && <div className="text-sm text-red-600">{err}</div>}
      <div data-tour="rpa-portals-remainders" className="card p-0 overflow-x-auto" {...kb.containerProps}>
        <table className="w-full text-sm">
          <thead><tr className="text-muted border-b border-line">
            {co.ordered.map(c => (
              <SortTh key={c.key} {...(c.sort ? headerProps(...c.sort) : {})} className={c.th}
                      colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
            ))}
          </tr></thead>
          <tbody>
            {sorted.map(r => {
              const rp = kb.rowProps(r)
              return (
                <tr key={r.id} {...rp} className={`border-b border-line ${rp.className}`}>
                  {co.ordered.map(c => <td key={c.key} className={c.td}>{c.cell(r)}</td>)}
                </tr>
              )
            })}
            {q.isLoading && <tr><td colSpan={co.ordered.length} className="p-6 text-center text-muted">جارٍ التحميل…</td></tr>}
            {q.isError && <tr><td colSpan={co.ordered.length} className="p-6 text-center text-red-600">تعذّر تحميل الباقي.</td></tr>}
            {!q.isLoading && !q.isError && !rows.length && <tr><td colSpan={co.ordered.length} className="p-6 text-center text-muted">لا يوجد باقٍ.</td></tr>}
          </tbody>
        </table>
      </div>
      <div className="text-xs text-faint flex flex-wrap gap-3">
        <span>⌨ ↑↓ تنقل · Enter اختيار المورد التالي · اضغط على عنوان العمود للترتيب</span>
        <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
      </div>
    </div>
  )
}
