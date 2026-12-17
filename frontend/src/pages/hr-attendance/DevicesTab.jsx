/**
 * DevicesTab — the fingerprint machines and the collection programs (agents) that read them:
 * clock drift, last contact, last run, and «collect now» with a progress bar (machines finished
 * out of machines assigned). IP/port and agent controls are for the admin only.
 *
 * An agent's secret is shown ONCE, right after it is issued, held in this component's memory only
 * (never in browser storage) and gone when dismissed or when the page is left.
 */
import { Fragment, useCallback, useEffect, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { hrAttendanceApi } from '../../api/client'
import BranchSelect from '../../components/BranchSelect'
import ProgressBar from '../../components/ProgressBar'
import SortTh from '../../components/SortTh'
import ColumnOrderReset from '../../components/ColumnOrderReset'
import useColumnOrder from '../../hooks/useColumnOrder'
import useSortableRows from '../../hooks/useSortableRows'
import { BTN, Empty, Field, Notice, TH, changedFields, errText, inputCls, stamp, useBranchList } from './shared'

const KEYS = ['name', 'location_label', 'branch_name', 'last_contact_at', 'last_drift_seconds']
const DRIFT_WARN = 300
const COLLECT_WAIT_MS = 10 * 60 * 1000     // browser-side timeout only; never compared with server times

const getValue = (r, key) => r[key]
const STATUS_AR = { success: 'نجح', failed: 'فشل' }

// machines grid: each user may drag the columns; the admin-only columns exist only for the admin
const DEVICE_COLUMNS = [
  { key: 'name', type: 'text', label: 'الماكينة', cell: d => (
    <td key="name" className="px-3 py-2 font-medium">{d.name}
      {!d.is_active && <span className="ms-1 text-xs text-gray-400">متوقفة</span>}
      {d.model_name && <div className="text-xs text-gray-400">{d.model_name}</div>}</td>) },
  { key: 'location_label', type: 'text', label: 'المكان', cell: d => <td key="location_label" className="px-3 py-2 text-gray-600">{d.location_label || '—'}</td> },
  { key: 'branch_name', type: 'text', label: 'الفرع', cell: d => <td key="branch_name" className="px-3 py-2 text-gray-600">{d.branch_name || '—'}</td> },
  { key: 'last_contact_at', type: 'date', label: 'آخر اتصال', cell: d => (
    <td key="last_contact_at" className="px-3 py-2 text-gray-600">{stamp(d.last_contact_at)}
      {d.last_status && <div className="text-xs text-gray-400">{STATUS_AR[d.last_status] || d.last_status}</div>}</td>) },
  { key: 'last_drift_seconds', type: 'number', label: 'فرق الساعة',
    cell: d => <td key="last_drift_seconds" className="px-3 py-2 tabular-nums"><Drift s={d.last_drift_seconds} /></td> },
  { key: 'last_run', label: 'آخر تجميع', cell: (d, admin) => <td key="last_run" className="px-3 py-2"><RunCell run={d.last_run} admin={admin} /></td> },
]
const ADMIN_COLUMNS = [
  { key: 'address', label: 'العنوان',
    cell: d => <td key="address" className="px-3 py-2 tabular-nums text-xs" dir="ltr">{d.ip ? `${d.ip}:${d.port}` : '—'}</td> },
  { key: 'agent_name', label: 'البرنامج', cell: d => <td key="agent_name" className="px-3 py-2 text-gray-600 text-xs">{d.agent_name || '—'}</td> },
  { key: 'edit', pinned: true, label: '' },
]

const AGENT_COLUMNS = [
  { key: 'name', type: 'text', label: 'البرنامج', cell: a => <td key="name" className="px-3 py-2 font-medium">{a.name}</td> },
  { key: 'last_seen_at', type: 'date', label: 'آخر اتصال', cell: a => <td key="last_seen_at" className="px-3 py-2 text-gray-600">{stamp(a.last_seen_at)}</td> },
  { key: 'devices', label: 'الماكينات', cell: a => <td key="devices" className="px-3 py-2 text-gray-600">{a.devices.join('، ') || '—'}</td> },
  { key: 'status', type: 'text', label: 'الحالة',
    cell: a => <td key="status" className="px-3 py-2 text-xs">{a.revoked_at ? <span className="text-gray-400">ملغى</span> : 'يعمل'}</td> },
  { key: 'revoke', pinned: true, label: '' },
]
const agentValue = (a, key) => (key === 'status' ? (a.revoked_at ? 'ملغى' : 'يعمل') : a[key])

/** One header row from a column order; a column without `type` is not sortable. */
function OrderedHead({ co, headerProps }) {
  return co.ordered.map(c => (
    <SortTh key={c.key} className={TH} {...(c.type ? headerProps(c.key, c.type) : {})}
            colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
  ))
}

function Drift({ s }) {
  if (s == null) return <span className="text-gray-400">—</span>
  const mins = Math.round(Math.abs(s) / 60)
  return Math.abs(s) > DRIFT_WARN
    ? <span className="text-amber-700 font-bold">{mins} دقيقة</span>
    : <span className="text-gray-600">{Math.abs(s) < 60 ? 'مضبوطة' : `${mins} دقيقة`}</span>
}

function RunCell({ run, admin }) {
  if (!run) return <span className="text-gray-400">—</span>
  return (
    <div className="text-xs">
      <span className={run.status === 'failed' ? 'text-red-600 font-bold' : 'text-gray-700'}>
        {run.status === 'failed' ? 'فشلت' : 'نجحت'}</span>
      <span className="text-gray-500"> · {stamp(run.started_at)}</span>
      <div className="text-gray-500">قرأت {run.records_read}{run.new_count != null ? ` · جديد ${run.new_count}` : ''}
        {run.spool_waiting ? ` · بانتظار الإرسال ${run.spool_waiting}` : ''}</div>
      {admin && run.status === 'failed' && run.error && <div className="text-red-600">{run.error}</div>}
    </div>
  )
}

/**
 * «تجميع الآن». Progress uses only what the server stamps: each program (agent) has
 * `collect_requested_at`, set by the request and cleared by the server when the program reports the
 * collect finished. A machine counts as finished when its program's request is cleared. (A run's own
 * started_at comes from the program's PC, so it is not used.) The browser clock only times out the wait.
 */
function CollectNow({ rows, agents, onStart, onEnd }) {
  const [since, setSince] = useState(null)
  const [, tick] = useState(0)
  const qc = useQueryClient()
  const assigned = rows.filter(r => r.is_active && r.agent)
  const pending = new Set((agents || []).filter(a => a.collect_requested_at).map(a => a.id))
  const finished = since == null ? 0 : assigned.filter(r => !pending.has(r.agent)).length
  const waiting = since != null && finished < assigned.length && Date.now() - since < COLLECT_WAIT_MS
  const start = useMutation({
    mutationFn: async () => {
      await hrAttendanceApi.collectNow()
      await qc.refetchQueries({ queryKey: ['hr-attendance', 'devices'] })    // see the request before judging progress
    },
    onSuccess: () => { setSince(Date.now()); onStart() },
  })
  useEffect(() => {
    if (since == null) return undefined
    if (!waiting) { onEnd(); return undefined }
    const t = setInterval(() => tick(n => n + 1), 5000)     // re-check the timeout between refetches
    return () => clearInterval(t)
  }, [since, waiting, onEnd])
  const timedOut = since != null && !waiting && finished < assigned.length
  return (
    <div className="mb-3" data-tour="hr-attendance-collect">
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" disabled={start.isPending || waiting} onClick={() => start.mutate()}
          className={`${BTN} bg-primary text-white py-1.5`}>
          {waiting ? '⏳ جارٍ التجميع…' : '🔄 تجميع الآن'}</button>
        <span className="text-xs text-gray-500">يبدأ التجميع عند أول اتصال لبرنامج التجميع، وقد يستغرق دقائق.</span>
        <Notice>{start.isError ? errText(start.error) : ''}</Notice>
        {timedOut && <span className="text-xs text-amber-700">لم ينتهِ التجميع خلال 10 دقائق — تأكد أن برنامج التجميع يعمل.</span>}
      </div>
      {since != null && (
        <ProgressBar className="mt-2 max-w-md" pct={assigned.length ? (finished / assigned.length) * 100 : 0}
          label="تجميع البصمات" message={`${finished} من ${assigned.length} ماكينة`} since={waiting ? since : undefined} />
      )}
    </div>
  )
}

const DEVICE_FIELDS = ['name', 'ip', 'port', 'model_name', 'location_label', 'branch', 'agent', 'is_active']
const DEVICE_NULLABLE = ['branch', 'agent']

/** Inline machine edit (admin). Only changed fields are sent; the server validates. */
function DeviceEdit({ d, agents, onClose }) {
  const qc = useQueryClient()
  const branches = useBranchList()
  const [f, setF] = useState(() => Object.fromEntries(DEVICE_FIELDS.map(k => [k, d[k] ?? ''])))
  const set = (k, v) => setF(p => ({ ...p, [k]: v }))
  const save = useMutation({
    mutationFn: data => hrAttendanceApi.editDevice(d.id, data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['hr-attendance'] }); onClose() },
  })
  const diff = changedFields(f, d, DEVICE_NULLABLE)
  const text = (k, label, type = 'text') => (
    <Field label={label}>
      <input type={type} value={f[k]} onChange={e => set(k, e.target.value)} className={inputCls}
        dir={k === 'ip' || k === 'port' ? 'ltr' : undefined} />
    </Field>
  )
  return (
    <div data-tour="hr-attendance-device-edit">
      <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
        {text('name', 'اسم الماكينة')}
        {text('ip', 'عنوان IP')}
        {text('port', 'المنفذ', 'number')}
        {text('model_name', 'الطراز')}
        {text('location_label', 'المكان')}
        <Field label="الفرع">
          <BranchSelect size="sm" value={f.branch} branches={branches} allLabel="بدون فرع"
            onChange={v => set('branch', v)} />
        </Field>
        <Field label="برنامج التجميع">
          <select value={f.agent} onChange={e => set('agent', e.target.value)} className={inputCls}>
            <option value="">بدون</option>
            {(agents || []).map(a => <option key={a.id} value={a.id}>{a.name}</option>)}
          </select>
        </Field>
        <label className="flex items-center gap-2 text-xs text-gray-700 mt-4">
          <input type="checkbox" checked={!!f.is_active} onChange={e => set('is_active', e.target.checked)} />
          الماكينة فعّالة
        </label>
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
        <button type="button" disabled={save.isPending || !Object.keys(diff).length || !String(f.name).trim()}
          onClick={() => save.mutate(diff)} className={`${BTN} bg-primary text-white`}>حفظ</button>
        <button type="button" onClick={onClose} className="px-2 py-1 rounded-md text-gray-500 hover:bg-gray-100">إلغاء</button>
        <Notice>{save.isError ? errText(save.error) : ''}</Notice>
      </div>
    </div>
  )
}

function Agents() {
  const qc = useQueryClient()
  const [name, setName] = useState('')
  const [secret, setSecret] = useState(null)       // { name, value } — memory only
  const [copied, setCopied] = useState(false)
  const list = useQuery({ queryKey: ['hr-attendance', 'agents'], queryFn: () => hrAttendanceApi.agents().then(r => r.data.rows) })
  const refresh = () => qc.invalidateQueries({ queryKey: ['hr-attendance'] })
  const issue = useMutation({
    mutationFn: () => hrAttendanceApi.issueAgent(name.trim()),
    onSuccess: res => { setSecret({ name: res.data.name, value: res.data.secret }); setCopied(false); setName(''); refresh() },
  })
  const revoke = useMutation({ mutationFn: id => hrAttendanceApi.revokeAgent(id), onSuccess: refresh })
  const copy = async () => {
    try { await navigator.clipboard.writeText(secret.value); setCopied(true) } catch { setCopied(false) }
  }
  const rows = list.data || []
  const { sorted, headerProps } = useSortableRows(rows, { getValue: agentValue })
  const co = useColumnOrder('attendance.agents', AGENT_COLUMNS)
  return (
    <div className="mt-6" data-tour="hr-attendance-agents">
      <h2 className="text-sm font-bold text-gray-800 mb-2">برامج التجميع (للمدير فقط)</h2>
      {secret && (
        <div className="mb-3 rounded-lg border-2 border-amber-400 bg-amber-50 p-3" role="alert" data-tour="hr-attendance-agent-secret">
          <div className="font-bold text-amber-900 text-sm">السر الخاص بـ «{secret.name}» — يظهر مرة واحدة فقط</div>
          <p className="text-xs text-amber-800 mt-1">انسخه الآن وضعه في إعدادات البرنامج. لن يُعرض مرة أخرى ولا يُحفظ في المتصفح؛ لو ضاع أصدر برنامجاً جديداً وألغِ هذا.</p>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <code dir="ltr" className="flex-1 min-w-[16rem] break-all bg-white border border-amber-300 rounded px-2 py-1 text-xs select-all">{secret.value}</code>
            <button type="button" onClick={copy} className={`${BTN} bg-amber-600 text-white`}>{copied ? 'تم النسخ' : 'نسخ'}</button>
            <button type="button" onClick={() => setSecret(null)} className={`${BTN} bg-white border border-amber-300`}>نسخته — إخفاء</button>
          </div>
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2 mb-2 text-xs">
        <input value={name} onChange={e => setName(e.target.value)} placeholder="اسم البرنامج الجديد" maxLength={120}
          className="border border-gray-200 rounded-md px-2 py-1 bg-white" />
        <button type="button" disabled={issue.isPending || !name.trim()} onClick={() => issue.mutate()}
          className={`${BTN} bg-white border border-gray-200 hover:bg-gray-50`}>إصدار سر جديد</button>
        <Notice>{issue.isError ? errText(issue.error) : ''}{revoke.isError ? errText(revoke.error) : ''}</Notice>
        <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} className="ms-auto" />
      </div>
      <div className="bg-white rounded-xl border border-gray-200 overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="bg-gray-50 border-b border-gray-200 text-gray-600 text-xs">
              <OrderedHead co={co} headerProps={headerProps} />
            </tr>
          </thead>
          <tbody>
            {sorted.map(a => (
              <tr key={a.id} className="border-b border-gray-100">
                {co.ordered.map(c => c.key !== 'revoke' ? c.cell(a) : (
                  <td key="revoke" className="px-3 py-2">
                    {!a.revoked_at && (
                      <button type="button" disabled={revoke.isPending} onClick={() => revoke.mutate(a.id)}
                        className={`${BTN} bg-white border border-red-200 text-red-700 hover:bg-red-50`}>إلغاء</button>
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        {!rows.length && !list.isLoading && <Empty>لا توجد برامج تجميع بعد</Empty>}
      </div>
    </div>
  )
}

export default function DevicesTab({ access }) {
  const [collecting, setCollecting] = useState(false)
  const [editing, setEditing] = useState(null)
  const { data, isLoading, error } = useQuery({
    queryKey: ['hr-attendance', 'devices'],
    queryFn: () => hrAttendanceApi.devices().then(r => r.data),
    refetchInterval: collecting ? 4000 : 60000,
  })
  const rows = useMemo(() => data?.rows || [], [data])
  const { sorted, headerProps } = useSortableRows(rows, {
    defaultSort: { key: 'name', dir: 'asc', type: 'text' }, getValue, persistKey: 'hr-attendance-devices', keys: KEYS })
  const admin = access.can_admin
  const stopCollecting = useCallback(() => setCollecting(false), [])
  const co = useColumnOrder('attendance.devices', admin ? [...DEVICE_COLUMNS, ...ADMIN_COLUMNS] : DEVICE_COLUMNS)

  return (
    <div>
      {access.can_manage && (
        <CollectNow rows={rows} agents={data?.agents} onStart={() => setCollecting(true)} onEnd={stopCollecting} />
      )}
      {co.isCustom && <div className="flex justify-end mb-1"><ColumnOrderReset isCustom={co.isCustom} reset={co.reset} /></div>}
      <div data-tour="hr-attendance-devices-grid" className="bg-white rounded-xl border border-gray-200 overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="bg-gray-50 border-b border-gray-200 text-gray-600 text-xs">
              <OrderedHead co={co} headerProps={headerProps} />
            </tr>
          </thead>
          <tbody>
            {sorted.map(d => (
              <Fragment key={d.id}>
              <tr className={`border-b border-gray-100 align-top ${d.is_active ? '' : 'opacity-50'}`}>
                {co.ordered.map(c => c.key !== 'edit' ? c.cell(d, admin) : (
                  <td key="edit" className="px-3 py-2">
                    <button type="button" onClick={() => setEditing(editing === d.id ? null : d.id)}
                      className={`${BTN} bg-white border border-gray-200 hover:bg-gray-50`}>تعديل…</button>
                  </td>
                ))}
              </tr>
              {admin && editing === d.id && (
                <tr className="bg-gray-50/70 border-b border-gray-100">
                  <td colSpan={co.ordered.length} className="px-3 py-3">
                    <DeviceEdit d={d} agents={data?.agents} onClose={() => setEditing(null)} />
                  </td>
                </tr>
              )}
              </Fragment>
            ))}
          </tbody>
        </table>
        {isLoading && <Empty>جاري التحميل…</Empty>}
        {error && <div className="py-10 text-center text-sm text-red-600">{errText(error)}</div>}
        {!isLoading && !error && rows.length === 0 && <Empty>لا توجد ماكينات مسجّلة</Empty>}
      </div>
      {admin && <Agents />}
    </div>
  )
}
