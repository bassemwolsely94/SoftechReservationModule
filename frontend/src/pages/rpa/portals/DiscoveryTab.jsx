/**
 * DiscoveryTab — الأكواد: items without a supplier code on the site, with the robot's candidates.
 * Keys (useGridKeyboard): ↑↓ move · Enter = confirm this candidate · M = none of these (the item's
 * line goes back to the buyer). The server checks the edit right, code conflicts and learning.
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
import { asList, errText } from './shared.jsx'

export default function DiscoveryTab() {
  useHelpTab('discovery')
  const qc = useQueryClient()
  const [jobId, setJobId] = useState('')
  const [err, setErr] = useState('')
  const jobsQ = useQuery({ queryKey: ['rpa-portal', 'jobs', 'approved'],
                           queryFn: () => rpaPortalApi.jobs({ status: 'approved' }).then(r => r.data) })
  const jobs = asList(jobsQ.data)
  const q = useQuery({ queryKey: ['rpa-portal', 'discovery', jobId], enabled: !!jobId,
                       queryFn: () => rpaPortalApi.discovery(jobId).then(r => r.data), refetchInterval: 20000 })
  const d = q.data
  // one row per candidate; an item with no candidate still gets a row (so M works on it)
  const rows = useMemo(() => asList(d?.lines).flatMap(ln => (ln.candidates?.length
    ? ln.candidates.map(c => ({ key: `c${c.availability_line_id}`, ...ln, cand: c }))
    : [{ key: `b${ln.buyline_id}`, ...ln, cand: null }])), [d])
  const { sorted, headerProps } = useSortableRows(rows, { persistKey: 'portal-discovery',
    getValue: (r, k) => (k.startsWith('cand.') ? r.cand?.[k.slice(5)] : r[k]) })
  const after = () => { setErr(''); qc.invalidateQueries({ queryKey: ['rpa-portal'] }) }
  const confirm = useMutation({ mutationFn: id => rpaPortalApi.confirmCode(id), onSuccess: after, onError: e => setErr(errText(e)) })
  const none = useMutation({ mutationFn: id => rpaPortalApi.noneOfThese(id), onSuccess: after, onError: e => setErr(errText(e)) })
  const onConfirm = useCallback(r => { if (r.cand && !r.cand.code_conflict) confirm.mutate(r.cand.availability_line_id) }, [confirm])
  const onNone = useCallback(r => none.mutate(r.buyline_id), [none])
  const kb = useGridKeyboard({ rows: sorted, getKey: r => r.key, onConfirm, onOpen: onNone })
  const columns = [
    { key: 'seq', label: '#', sort: ['seq', 'number'], th: 'p-2 text-start', td: 'p-2 tabular-nums', cell: r => r.seq },
    { key: 'item_name', label: 'الصنف عندنا', sort: ['item_name'], th: 'p-2 text-start', td: 'p-2',
      cell: r => <>{r.item_name} <span className="text-xs text-muted" dir="ltr">{r.item_code}</span></> },
    { key: 'cand_name', label: 'المرشح في الموقع', sort: ['cand.name'], th: 'p-2 text-start', td: 'p-2',
      cell: r => (r.cand ? r.cand.name : <span className="text-muted">لا مرشحين</span>) },
    { key: 'cand_sku', label: 'كود المورد', sort: ['cand.sku'], th: 'p-2 text-start', td: 'p-2', ltr: true, cell: r => r.cand?.sku || '—' },
    { key: 'cand_price', label: 'السعر', sort: ['cand.price', 'number'], th: 'p-2 text-end', td: 'p-2 text-end tabular-nums',
      cell: r => r.cand?.price ?? '—' },
    { key: 'actions', label: '', pinned: true, th: 'p-2', td: 'p-2 whitespace-nowrap', cell: r => (<>
      {r.cand?.out_of_stock && <span className="text-xs me-1 rounded px-1.5 py-0.5 bg-amber-500/10 text-amber-700 dark:text-amber-300">غير متاح</span>}
      {r.cand?.code_conflict && <span className="text-xs me-1 rounded px-1.5 py-0.5 bg-amber-500/10 text-amber-700 dark:text-amber-300">كود مستخدم</span>}
      {r.cand?.learn_failed && <span className="text-xs me-1 rounded px-1.5 py-0.5 bg-amber-500/10 text-amber-700 dark:text-amber-300">لم يُحفظ الكود</span>}
      {r.cand && !r.cand.code_conflict && (
        <button type="button" className="btn-primary text-xs" disabled={confirm.isPending}
                onClick={() => confirm.mutate(r.cand.availability_line_id)}>هذا هو</button>
      )}
      <button type="button" className="btn-ghost text-xs ms-1" disabled={none.isPending}
              onClick={() => none.mutate(r.buyline_id)}>لا شيء منها</button>
    </>) },
  ]
  const co = useColumnOrder('rpa.portals.discovery', columns)

  return (
    <div className="space-y-3">
      <div className="card p-3 flex flex-wrap items-center gap-3 text-sm">
        <label htmlFor="pd-job">المهمة</label>
        <select id="pd-job" className="input-field text-sm" value={jobId} onChange={e => setJobId(e.target.value)}>
          <option value="">اختر مهمة معتمدة</option>
          {jobs.map(j => <option key={j.id} value={j.id}>#{j.id} · {j.portal_title} · {j.account_label}</option>)}
        </select>
        {d && <span className="text-muted">أصناف بلا كود: {d.missing_codes}</span>}
        {d?.reading && <span className="text-muted">الروبوت يبحث الآن…</span>}
        {d?.needs_person && (
          <span className="text-xs rounded px-1.5 py-0.5 bg-red-500/10 text-red-700 dark:text-red-300">
            تحتاج موظف — فشلت القراءة {d.failed_reads} مرات وتوقف الروبوت عن المحاولة
          </span>
        )}
        <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
        {err && <span className="text-xs text-red-600 ms-auto">{err}</span>}
      </div>
      <div data-tour="rpa-portals-discovery" className="card p-0 overflow-x-auto" {...kb.containerProps}>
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
                <tr key={r.key} {...rp} className={`border-b border-line ${rp.className}`}>
                  {co.ordered.map(c => <td key={c.key} className={c.td} dir={c.ltr ? 'ltr' : undefined}>{c.cell(r)}</td>)}
                </tr>
              )
            })}
            {!jobId && <tr><td colSpan={co.ordered.length} className="p-6 text-center text-muted">اختر مهمة لترى أصنافها بلا كود.</td></tr>}
            {jobId && q.isLoading && <tr><td colSpan={co.ordered.length} className="p-6 text-center text-muted">جارٍ التحميل…</td></tr>}
            {jobId && q.isError && <tr><td colSpan={co.ordered.length} className="p-6 text-center text-red-600">تعذّر التحميل.</td></tr>}
            {jobId && d && !rows.length && <tr><td colSpan={co.ordered.length} className="p-6 text-center text-muted">كل الأصناف لها كود.</td></tr>}
          </tbody>
        </table>
      </div>
      <div className="text-xs text-faint">⌨ ↑↓ تنقل · Enter تأكيد المرشح · M لا شيء منها · اضغط على عنوان العمود للترتيب</div>
    </div>
  )
}
