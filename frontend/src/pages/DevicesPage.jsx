/**
 * DevicesPage.jsx — الأجهزة (admin only, security N2)
 *
 * The device registry: every browser/PC a user signed in from. New devices arrive «بانتظار الاعتماد»;
 * the admin approves (one by one or a whole branch at once), blocks (with a reason, typed inline —
 * no modal) or retires them. Blocked / retired devices lose their sessions server-side.
 * Name, kind and branch are edited in the row itself.
 *
 * Keys (useGridKeyboard): ↑↓ move · Space select · Enter approve the focused row · M edit the device · Ctrl+A select all (pending).
 * The grid stays mounted while the list refetches (the refetch state shows in the header).
 */
import { Fragment, useCallback, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { accessApi, branchesApi } from '../api/client'
import useGridKeyboard from '../hooks/useGridKeyboard'
import useSortableRows from '../hooks/useSortableRows'
import SortTh from '../components/SortTh'
import useColumnOrder from '../hooks/useColumnOrder'
import ColumnOrderReset from '../components/ColumnOrderReset'
import useHelpTab from '../help/useHelpTab'
import MultiSelectFilter from '../components/MultiSelectFilter'
import BranchMultiSelect from '../components/BranchMultiSelect'
import useRowSelection from '../hooks/useRowSelection'
import useActedRows from '../hooks/useActedRows'
import SelectAllBox from '../components/SelectAllBox'
import SelectionBar from '../components/SelectionBar'
import { countsToResult, settleBulk } from '../utils/bulkSettle'

const getKey = r => r.id

const KINDS = [
  { value: 'branch_pc', label: 'جهاز فرع' },
  { value: 'personal_laptop', label: 'لابتوب شخصي' },
  { value: 'phone', label: 'موبايل' },
  { value: 'rider_phone', label: 'موبايل طيار' },
  { value: 'kiosk', label: 'كشك' },
]
const KIND_OPTIONS = KINDS.map(k => ({ code: k.value, name: k.label }))   // kind filter (multi-select)
const TABS = [
  { key: 'pending', label: 'بانتظار الاعتماد', match: s => s === 'pending' },
  { key: 'approved', label: 'المعتمدة', match: s => s === 'approved' },
  { key: 'closed', label: 'المحظورة والمتقاعدة', match: s => s === 'blocked' || s === 'retired' },
]
const STATUS_TONE = {
  pending: 'bg-amber-500/10 text-amber-700 dark:text-amber-300',
  approved: 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-300',
  blocked: 'bg-red-500/10 text-red-700 dark:text-red-300',
  retired: 'bg-surface-2 text-muted',
}
const HINT = '⌨ ↑↓ تنقل · مسافة تحديد · Enter اعتماد الصف · M تعديل الجهاز · Ctrl+A تحديد الكل'

function errText(e) {
  const d = e?.response?.data
  if (!d) return 'تعذّر تنفيذ الطلب'
  if (typeof d === 'string') return d
  if (d.error) return d.error
  return Object.values(d).flat().join(' · ') || 'تعذّر تنفيذ الطلب'
}
const fmt = v => (v ? new Date(v).toLocaleString('en-GB', { dateStyle: 'short', timeStyle: 'short' }) : '—')

export default function DevicesPage() {
  const qc = useQueryClient()
  const [tab, setTab] = useState('pending')
  useHelpTab(tab)
  const [branch, setBranch] = useState([])     // branch ids, multi-select (none = all)
  const [kind, setKind] = useState([])         // device kinds, multi-select (none = all)
  const [q, setQ] = useState('')
  const [retireArm, setRetireArm] = useState(null)   // device id waiting for the second click on تقاعد
  const [notes, setNotes] = useState({})            // device id -> block reason being typed
  const [errors, setErrors] = useState({})          // device id -> message
  const [banner, setBanner] = useState('')

  const params = useMemo(() => {
    const p = {}
    if (branch.length) p.branch = branch.join(',')
    if (kind.length) p.kind = kind.join(',')
    if (q.trim()) p.q = q.trim()
    return p
  }, [branch, kind, q])

  const list = useQuery({
    queryKey: ['access-devices', params],
    queryFn: () => accessApi.devices(params).then(r => r.data),
    placeholderData: prev => prev,              // keep the rows on screen while refetching
  })
  const bq = useQuery({ queryKey: ['branches-all'], queryFn: () => branchesApi.listAll().then(r => r.data), staleTime: 10 * 60 * 1000 })
  const all = useMemo(() => (Array.isArray(list.data) ? list.data : (list.data?.results || [])), [list.data])
  const branches = useMemo(() => (Array.isArray(bq.data) ? bq.data : (bq.data?.results || [])), [bq.data])

  const counts = useMemo(() => Object.fromEntries(TABS.map(t => [t.key, all.filter(d => t.match(d.status)).length])), [all])
  const cur = TABS.find(t => t.key === tab)
  const filtered = useMemo(() => all.filter(d => cur.match(d.status)), [all, cur])
  const branchName = useMemo(() => Object.fromEntries(branches.map(b => [b.id, b.name_ar || b.name])), [branches])
  const kindLabel = useMemo(() => Object.fromEntries(KINDS.map(k => [k.value, k.label])), [])
  const getSortValue = useCallback((r, k) => (
    k === 'kind' ? (kindLabel[r.kind] || r.kind)
      : k === 'branch' ? (r.branch == null ? null : branchName[r.branch])
        : k === 'users' ? r.users?.[0]?.name
          : k === 'network' ? (r.last_network_label || r.last_ip)
            : r[k]
  ), [kindLabel, branchName])
  const { sorted, headerProps } = useSortableRows(filtered, { getValue: getSortValue })

  // everything that changes which devices are listed clears the ticks and the faded rows
  const resetKey = `${tab}|${branch.join(',')}|${kind.join(',')}|${q.trim()}`
  // a device we just approved stays listed, faded, until the filter or tab changes
  const acted = useActedRows({ rows: sorted, getKey, resetKey })
  const rows = acted.rows
  const { actedOf } = acted
  const isSelectable = useCallback(r => r.status === 'pending' && !actedOf(r.id), [actedOf])
  const sel = useRowSelection({ rows, getKey, isSelectable, resetKey })

  const refresh = useCallback(() => {
    qc.invalidateQueries({ queryKey: ['access-devices'] })
    qc.invalidateQueries({ queryKey: ['access-whoami'] })
  }, [qc])
  const setErr = (id, msg) => setErrors(e => ({ ...e, [id]: msg }))

  const act = useMutation({
    mutationFn: ({ id, kind: k, note }) => (
      k === 'approve' ? accessApi.approveDevice(id)
        : k === 'block' ? accessApi.blockDevice(id, note)
          : accessApi.retireDevice(id)
    ),
    onSuccess: (_r, v) => {
      setErr(v.id, '')
      setNotes(n => ({ ...n, [v.id]: '' }))
      refresh()
    },
    onError: (e, v) => setErr(v.id, errText(e)),
  })
  const bulk = useMutation({
    mutationFn: ids => accessApi.bulkApproveDevices(ids).then(r => r.data),
    onSuccess: (r, ids) => {
      setBanner(`تم اعتماد ${r.approved} جهاز${r.skipped ? ` · تخطّي ${r.skipped}` : ''}`)
      // counts only: all approved when nothing was skipped, otherwise untick all and keep the counts line
      settleBulk(countsToResult(ids, { ok: r.approved, skipped: r.skipped }), {
        selection: sel, acted, rowOf: id => rows.find(d => d.id === id),
        doneResult: 'approved', doneRow: d => ({ ...d, status: 'approved', status_label: 'معتمد' }),
      })
      refresh()
    },
    onError: e => setBanner(errText(e)),
  })
  const edit = useMutation({
    mutationFn: ({ id, data }) => accessApi.updateDevice(id, data),
    onSuccess: (_r, v) => { setErr(v.id, ''); refresh() },
    onError: (e, v) => { setErr(v.id, errText(e)); refresh() },
  })

  // M: jump into the focused row's inline editor (its name field)
  const editRow = useCallback(r => {
    document.querySelector(`[data-device-name="${r.id}"]`)?.focus()
  }, [])
  const armRetire = useCallback(id => {
    setRetireArm(id)
    setTimeout(() => setRetireArm(a => (a === id ? null : a)), 4000)
  }, [])
  // Enter approves PENDING rows only (a blocked device is re-approved with its visible button) and is
  // ignored when focus sits on a button, so Enter there presses that button instead.
  const approveRow = useCallback(r => {
    if (document.activeElement?.tagName === 'BUTTON') return
    if (r.status === 'pending') act.mutate({ id: r.id, kind: 'approve' })
  }, [act])

  const kb = useGridKeyboard({
    rows, getKey, ...sel.kbProps, onConfirm: approveRow, onOpen: editRow,
  })

  // movable columns (the checkbox and the action buttons stay put); cells are the same inline editors
  const columns = [
    { key: 'sel', pinned: true, th: 'p-2 w-8', label: <SelectAllBox selection={sel} className="accent-brand-600" />, cell: r => (
      <td className="p-2">
        {r.status === 'pending' && (
          <input type="checkbox" className="accent-brand-600" aria-label="تحديد" {...sel.boxProps(r)} />
        )}
      </td>) },
    { key: 'name', label: 'الجهاز', th: 'p-2 text-start',
      cell: r => {
        const editable = r.status !== 'retired'
        return (
          <td className="p-2">
            <div className="flex items-center gap-1">
              <input className="input w-44" key={`n${r.id}-${r.name}`} data-device-name={r.id} defaultValue={r.name} disabled={!editable}
                     aria-label="اسم الجهاز"
                     onBlur={e => { const v = e.target.value.trim(); if (v && v !== r.name) edit.mutate({ id: r.id, data: { name: v } }) }} />
            </div>
            <span className={`inline-block mt-1 text-xs rounded px-1.5 py-0.5 ${STATUS_TONE[r.status]}`}>{r.status_label}</span>
            {actedOf(r.id) && <span className="text-xs font-semibold text-muted ms-2">✓ تم الاعتماد</span>}
            {r.status_note && <span className="text-xs text-muted ms-2">{r.status_note}</span>}
          </td>)
      } },
    { key: 'kind', label: 'النوع', th: 'p-2 text-start',
      cell: r => {
        const editable = r.status !== 'retired'
        return (
          <td className="p-2">
            <select className="input" value={r.kind} disabled={!editable}
                    onChange={e => edit.mutate({ id: r.id, data: { kind: e.target.value } })}>
              {KINDS.map(k => <option key={k.value} value={k.value}>{k.label}</option>)}
            </select>
          </td>)
      } },
    { key: 'branch', label: 'الفرع', th: 'p-2 text-start',
      cell: r => {
        const editable = r.status !== 'retired'
        return (
          <td className="p-2">
            <select className="input" value={r.branch ?? ''} disabled={!editable}
                    onChange={e => edit.mutate({ id: r.id, data: { branch: e.target.value === '' ? null : Number(e.target.value) } })}>
              <option value="">— بدون فرع —</option>
              {branches.map(b => <option key={b.id} value={b.id}>{b.name_ar || b.name}</option>)}
            </select>
          </td>)
      } },
    { key: 'users', label: 'المستخدمون', th: 'p-2 text-start', cell: r => (
      <td className="p-2">
        {r.users?.length ? r.users.map(u => (
          <div key={u.id} className="whitespace-nowrap">
            {u.name}{u.mfa_remembered && <span title="التحقق بخطوتين محفوظ"> 🔐</span>}
          </div>
        )) : <span className="text-muted">—</span>}
      </td>) },
    { key: 'network', label: 'الشبكة / IP', th: 'p-2 text-start', cell: r => (
      <td className="p-2">
        <div>{r.last_network_label || '—'}</div>
        <div className="font-mono text-xs text-muted" dir="ltr">{r.last_ip || ''}</div>
      </td>) },
    { key: 'first_seen', label: 'أول ظهور', type: 'date', th: 'p-2 text-start', cell: r => (
      <td className="p-2 whitespace-nowrap">{fmt(r.first_seen)}</td>) },
    { key: 'last_seen', label: 'آخر ظهور', type: 'date', th: 'p-2 text-start', cell: r => (
      <td className="p-2 whitespace-nowrap">{fmt(r.last_seen)}</td>) },
    { key: 'actions', pinned: true, th: 'p-2',
      cell: r => {
        const editable = r.status !== 'retired'
        const canBlock = r.status === 'pending' || r.status === 'approved'
        return (
          <td className="p-2 text-end">
            <div className="flex items-center gap-1 justify-end flex-wrap">
              {(r.status === 'pending' || r.status === 'blocked') && (
                <button className="btn-primary text-xs px-3 py-1" disabled={act.isPending}
                        onClick={() => act.mutate({ id: r.id, kind: 'approve' })}>اعتماد</button>
              )}
              {canBlock && (
                <>
                  <input className="input w-36 text-xs" placeholder="سبب الحظر" aria-label="سبب الحظر" value={notes[r.id] || ''}
                         onChange={e => setNotes(n => ({ ...n, [r.id]: e.target.value }))}
                         onKeyDown={e => { if (e.key === 'Enter') act.mutate({ id: r.id, kind: 'block', note: notes[r.id] || '' }) }} />
                  <button data-tour="admin-devices-block" className="text-xs text-red-600 font-semibold px-2" disabled={act.isPending}
                          onClick={() => act.mutate({ id: r.id, kind: 'block', note: notes[r.id] || '' })}>حظر</button>
                </>
              )}
              {editable && (
                retireArm === r.id ? (
                  <button className="text-xs text-red-600 font-semibold px-2" disabled={act.isPending}
                          onClick={() => { setRetireArm(null); act.mutate({ id: r.id, kind: 'retire' }) }}>تأكيد التقاعد؟</button>
                ) : (
                  <button className="text-xs text-muted px-2" disabled={act.isPending}
                          onClick={() => armRetire(r.id)}>تقاعد</button>
                )
              )}
            </div>
          </td>)
      } },
  ]
  const co = useColumnOrder('admin.devices', columns)

  const pickedPending = [...sel.selected]

  function switchTab(k) { setTab(k); setBanner('') }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div>
          <h1 className="text-xl font-bold">💻 الأجهزة</h1>
          <p className="text-sm text-muted">كل جهاز دخل منه موظف. اعتمد أجهزة الفروع، واحظر أو تقاعد أي جهاز مش مطلوب — الحظر يقطع جلساته فوراً.</p>
        </div>
        <div className="flex items-center gap-2">
          {list.isFetching && <span className="text-xs text-muted">جارٍ التحديث…</span>}
          <button className="btn-secondary text-sm" onClick={refresh} title="تحديث">⟳ تحديث</button>
        </div>
      </div>

      <div data-tour="admin-devices-tabs" className="flex flex-wrap gap-1 border-b border-line">
        {TABS.map(t => (
          <button key={t.key} onClick={() => switchTab(t.key)}
                  className={`px-3 py-2 text-sm -mb-px border-b-2 ${tab === t.key ? 'border-brand-600 text-brand-600 font-semibold' : 'border-transparent text-muted'}`}>
            {t.label} <span className="text-xs">({counts[t.key]})</span>
          </button>
        ))}
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <input className="input" placeholder="بحث: اسم، مستخدم، IP…" value={q} onChange={e => setQ(e.target.value)} />
        <BranchMultiSelect branches={branches} selected={branch} onChange={setBranch} />
        <MultiSelectFilter className="w-[160px]" showCode={false} allLabel="كل الأنواع"
          options={KIND_OPTIONS} selected={kind} onChange={setKind} />
        {banner && <span className="text-sm text-muted">{banner}</span>}
        <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
      </div>

      <div data-tour="admin-devices-table" className="card p-0 overflow-x-auto" {...kb.containerProps}>
        <table className="w-full text-sm">
          <thead>
            <tr className="text-muted border-b border-line">
              {co.ordered.map(c => (
                <SortTh key={c.key} {...(c.label && c.key !== 'sel' ? headerProps(c.key, c.type) : {})} className={c.th}
                        colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>))}
            </tr>
          </thead>
          <tbody>
            {rows.map(r => {
              const rp = kb.rowProps(r)
              return (
                <RowFragment key={r.id}>
                  <tr {...rp} className={`border-b border-line align-top ${rp.className} ${r.status === 'retired' ? 'opacity-60' : ''} ${actedOf(r.id) ? 'opacity-50' : ''}`}>
                    {co.ordered.map(c => <Fragment key={c.key}>{c.cell(r)}</Fragment>)}
                  </tr>
                  {errors[r.id] && (
                    <tr><td colSpan={co.ordered.length} className="px-3 pb-2 text-xs text-red-600">{errors[r.id]}</td></tr>
                  )}
                </RowFragment>
              )
            })}
            {!rows.length && !list.isLoading && (
              <tr><td colSpan={co.ordered.length} className="p-6 text-center text-muted">
                {tab === 'pending' ? 'لا توجد أجهزة بانتظار الاعتماد.' : 'لا توجد أجهزة هنا.'}
              </td></tr>
            )}
          </tbody>
        </table>
      </div>
      <SelectionBar selection={sel} testId="devices-bulk-bar">
        <button data-tour="admin-devices-approve" className="btn-primary text-sm"
                disabled={!pickedPending.length || bulk.isPending}
                onClick={() => bulk.mutate(pickedPending)}>
          ✓ اعتماد المحدد ({pickedPending.length})
        </button>
      </SelectionBar>
      <div className="text-xs text-faint">{HINT}</div>
    </div>
  )
}

// A keyed fragment around a row and its optional error row.
function RowFragment({ children }) { return <>{children}</> }
