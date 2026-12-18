/** «الصلاحيات» — who may open /bi (named grants on top of the role lock). Only for those who manage grants. */
import { Fragment, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { biApi, usersApi } from '../../api/client'
import SortTh from '../SortTh'
import ColumnOrderReset from '../ColumnOrderReset'
import useColumnOrder from '../../hooks/useColumnOrder'
import useSortableRows from '../../hooks/useSortableRows'
import { Badge, ErrorLine, asRows, errText } from './shared'

const fmtDate = (d) => (d ? String(d).slice(0, 10) : '—')

const TH = 'px-3 py-2 text-start'
// each user may drag their own order (grid bi.access); the action column stays last
const COLUMNS = [
  { key: 'staff_name', label: 'الموظف', sort: 'text', cell: g => <td className="px-3 py-1.5">{g.staff_name}</td> },
  { key: 'note', label: 'السبب', sort: 'text', cell: g => <td className="px-3 py-1.5">{g.note || '—'}</td> },
  { key: 'granted_by', label: 'منحه', sort: 'text', cell: g => <td className="px-3 py-1.5">{g.granted_by || '—'}</td> },
  { key: 'granted_at', label: 'التاريخ', sort: 'date', cell: g => <td className="px-3 py-1.5 tabular-nums">{fmtDate(g.granted_at)}</td> },
  { key: 'status', label: 'الحالة', sort: 'text', cell: g => (
    <td className="px-3 py-1.5">
      {g.revoked_at
        ? <Badge tone="gray">سُحب {fmtDate(g.revoked_at)}</Badge>
        : <Badge tone="green">فعّال</Badge>}
    </td>) },
  { key: 'actions', label: '', th: 'px-3 py-2', pinned: true, cell: (g, revoke) => (
    <td className="px-3 py-1.5">
      {!g.revoked_at && <button onClick={() => revoke(g)} className="text-red-600 text-xs hover:underline">سحب</button>}
    </td>) },
]
const sortValue = (g, k) => (k === 'status' ? (g.revoked_at ? 'سُحب' : 'فعّال') : g[k])

export default function AccessTab() {
  const qc = useQueryClient()
  const [staff, setStaff] = useState('')
  const [note, setNote] = useState('')
  const [err, setErr] = useState('')

  const grants = useQuery({ queryKey: ['bi', 'grants'], queryFn: () => biApi.grants().then(r => asRows(r.data)) })
  const users = useQuery({
    queryKey: ['bi', 'staff'], staleTime: 300000,
    queryFn: () => usersApi.list({ page_size: 500, is_active: true }).then(r => asRows(r.data)),
  })
  const active = new Set((grants.data || []).filter(g => !g.revoked_at).map(g => g.staff_id))
  const candidates = (users.data || []).filter(u => !active.has(u.id))
  const refresh = () => qc.invalidateQueries({ queryKey: ['bi', 'grants'] })
  const co = useColumnOrder('bi.access', COLUMNS)
  const grid = useSortableRows(grants.data || [], { getValue: sortValue })

  const grant = async () => {
    setErr('')
    try { await biApi.grant({ staff_id: Number(staff), note }); setStaff(''); setNote(''); refresh() }
    catch (e) { setErr(errText(e)) }
  }
  const revoke = async (g) => {
    setErr('')
    try { await biApi.revoke(g.id); refresh() }
    catch (e) { setErr(errText(e)) }
  }

  return (
    <div className="space-y-4">
      <p className="text-sm text-gray-600">
        الدخول إلى ذكاء الأعمال يحتاج صلاحية الدور وإذناً مسمّى باسم الشخص. الإذن يُسحب في أي وقت ويبقى في السجل.
      </p>
      <div className="bg-white rounded-xl border border-gray-200 p-3 flex flex-wrap items-end gap-2" data-tour="bi-access-new">
        <label className="text-xs text-gray-500">الموظف
          <select value={staff} onChange={e => setStaff(e.target.value)}
            className="block border border-gray-300 rounded px-2 py-1.5 text-sm bg-white min-w-48">
            <option value="">اختر…</option>
            {candidates.map(u => <option key={u.id} value={u.id}>{u.full_name || u.username}</option>)}
          </select>
        </label>
        <label className="text-xs text-gray-500 flex-1 min-w-48">سبب المنح
          <input value={note} onChange={e => setNote(e.target.value)}
            className="block border border-gray-300 rounded px-2 py-1.5 text-sm w-full" />
        </label>
        <button onClick={grant} disabled={!staff}
          className="px-4 py-1.5 text-sm rounded-lg bg-brand-600 text-white disabled:opacity-40">منح الوصول</button>
      </div>
      <ErrorLine>{err}</ErrorLine>
      {grants.isError && <ErrorLine>{errText(grants.error, 'تعذّر التحميل')}</ErrorLine>}

      <div className="flex justify-end"><ColumnOrderReset isCustom={co.isCustom} reset={co.reset} /></div>
      <div className="overflow-x-auto bg-white rounded-xl border border-gray-200">
        <table className="min-w-full text-sm">
          <thead className="bg-gray-50 text-gray-600">
            <tr>
              {co.ordered.map(c => (
                <SortTh key={c.key} {...(c.sort ? grid.headerProps(c.key, c.sort) : {})} className={c.th || TH}
                  colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
              ))}
            </tr>
          </thead>
          <tbody>
            {grid.sorted.map(g => (
              <tr key={g.id} className="border-t border-gray-100">
                {co.ordered.map(c => <Fragment key={c.key}>{c.cell(g, revoke)}</Fragment>)}
              </tr>
            ))}
            {grants.data?.length === 0 && (
              <tr><td colSpan={co.ordered.length} className="px-3 py-6 text-center text-gray-400">لا توجد أذونات بعد.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
