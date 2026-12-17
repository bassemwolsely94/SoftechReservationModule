/**
 * GLAccountsPage.jsx — «دليل الحسابات»
 * Route: /finance/coa
 *
 * Finance's own 4-digit chart of accounts (replaces SOFTECH's unused template).
 * Group tree ↔ flat list, server-side wildcard search, balance to date from the
 * trial balance. Import (dry-run preview → confirm) and inline edit need ledger.edit.
 */
import { Fragment, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { glApi } from '../../../api/client'
import { usePermissions } from '../../../hooks/usePermission'
import useSortableRows from '../../../hooks/useSortableRows'
import SortTh from '../../../components/SortTh'
import ColumnOrderReset from '../../../components/ColumnOrderReset'
import useColumnOrder from '../../../hooks/useColumnOrder'
import MultiSelectFilter from '../../../components/MultiSelectFilter'
import { SkeletonTable, EmptyState } from '../../../components/ui'
import {
  OPENING_DATE, money, errOf, listOf, todayIso, NATURE, SECTION,
  inputCls, btnPrimary, btnPlain, ErrorBox,
} from './glUi'

const PARTY = { none: '—', supplier: 'مورد', customer: 'عميل', employee: 'موظف', partner: 'شريك' }
const SECTION_ORDER = ['balance_sheet', 'trading', 'pl']

const groupOf = (a) => (a.group && typeof a.group === 'object' ? a.group : { id: a.group, name: a.group_name || '' })

function getValue(row, key) {
  if (key === 'group') return groupOf(row).name
  if (key === 'balance') return row._balance
  return row[key]
}

/** Trial-balance rows → {code: signed balance string} (server `balance`; totals row skipped). */
function balanceIndex(data) {
  const rows = Array.isArray(data) ? data : (data?.rows || [])
  return Object.fromEntries(rows.filter(r => r.code && !r.is_total).map(r => [String(r.code), r.balance]))
}

/** "-12.50" → "12.50": the side (Dr / Cr) is shown next to the figure. */
const unsigned = (v) => String(v ?? '0').replace(/^-/, '')

function useDebounced(v, ms = 300) {
  const [d, setD] = useState(v)
  useEffect(() => { const t = setTimeout(() => setD(v), ms); return () => clearTimeout(t) }, [v, ms])
  return d
}

// ── Import: dry-run preview, then confirm ─────────────────────────────────────
function ImportBox({ onDone }) {
  const fileRef = useRef(null)
  const [file, setFile] = useState(null)
  const [preview, setPreview] = useState(null)
  const [err, setErr] = useState('')
  const run = useMutation({
    mutationFn: ({ dry }) => glApi.accountsImport(file, dry).then(r => ({ dry, data: r.data })),
    onSuccess: ({ dry, data }) => {
      setErr('')
      if (dry) setPreview(data)
      else { setPreview(null); setFile(null); if (fileRef.current) fileRef.current.value = ''; onDone(data) }
    },
    onError: (e) => setErr(errOf(e, 'تعذّر قراءة الملف')),
  })
  const unknown = preview?.unknown_groups || []
  const warnings = preview?.warnings || []
  return (
    <div className="bg-white border border-gray-200 rounded-xl p-3 space-y-2" data-tour="finance-gl-accounts-import">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="font-medium text-gray-700">استيراد من ميزان المراجعة (Excel)</span>
        <input ref={fileRef} type="file" accept=".xlsx" className="text-xs"
               onChange={e => { setFile(e.target.files?.[0] || null); setPreview(null); setErr('') }} />
        <button type="button" className={btnPlain} disabled={!file || run.isPending}
                onClick={() => run.mutate({ dry: true })}>معاينة</button>
        {preview && (
          <button type="button" className={btnPrimary} disabled={run.isPending}
                  onClick={() => run.mutate({ dry: false })}>تأكيد الاستيراد</button>
        )}
      </div>
      {preview && (
        <div className="text-sm text-gray-700">
          جديد: <b>{preview.created ?? 0}</b> · تحديث: <b>{preview.updated ?? 0}</b>
          {unknown.length > 0 && (
            <span className="text-amber-700"> · مجموعات غير معروفة لن تُستورد: {unknown.join('، ')}</span>
          )}
          {warnings.length > 0 && (
            <ul className="mt-1 text-xs text-amber-700 list-disc ps-5 space-y-0.5">
              {warnings.map((w, i) => <li key={i}>{w}</li>)}
            </ul>
          )}
        </div>
      )}
      <ErrorBox>{err}</ErrorBox>
    </div>
  )
}

// ── Columns (default: code, then the account name; each user may drag their own order) ──
const CELL = 'px-3 py-1.5'
const TH_R = 'text-right px-3 py-2'
// view(a, ctx) / edit(a, form, set) return the <td>; the actions column stays last
const COLUMNS = [
  { key: 'code', label: 'الكود', sort: ['code', 'text'], th: TH_R,
    view: (a) => <td className={`${CELL} font-mono`}>{a.code}</td>,
    edit: (a) => <td className={`${CELL} font-mono`}>{a.code}</td> },
  { key: 'name', label: 'اسم الحساب', sort: ['name'], th: TH_R,
    view: (a) => (
      <td className={CELL}>
        {a.name}
        {a.is_system && <span className="ms-1 text-[10px] text-blue-600">(نظام)</span>}
        {a.is_posting === false && <span className="ms-1 text-[10px] text-gray-500">(تجميعي)</span>}
      </td>),
    edit: (a, form, set) => <td className={CELL}><input className={`${inputCls} w-full`} value={form.name} onChange={set('name')} /></td> },
  { key: 'group', label: 'المجموعة', sort: ['group'], th: TH_R,
    view: (a) => <td className={CELL}>{groupOf(a).name}</td>,
    edit: (a) => <td className={CELL}>{groupOf(a).name}</td> },
  { key: 'nature', label: 'الطبيعة', sort: ['nature'], th: TH_R,
    view: (a) => <td className={CELL}>{NATURE[a.nature] || a.nature}</td>,
    edit: (a) => <td className={CELL}>{NATURE[a.nature] || a.nature}</td> },
  { key: 'statement_line', label: 'بند القائمة', sort: ['statement_line'], th: TH_R,
    view: (a) => <td className={`${CELL} text-xs font-mono text-gray-500`}>{a.statement_line || '—'}</td>,
    edit: (a, form, set) => <td className={CELL}><input className={`${inputCls} w-28`} value={form.statement_line} onChange={set('statement_line')} /></td> },
  { key: 'party_type', label: 'الطرف', sort: ['party_type'], th: TH_R,
    view: (a) => (
      <td className={`${CELL} text-xs`}>
        {PARTY[a.party_type || 'none']}{a.requires_branch && <span className="block text-gray-500">يتطلب فرعاً</span>}
      </td>),
    edit: (a, form, set) => (
      <td className={CELL}>
        <select className={inputCls} value={form.party_type} onChange={set('party_type')}>
          {Object.entries(PARTY).map(([k, l]) => <option key={k} value={k}>{k === 'none' ? 'بدون' : l}</option>)}
        </select>
        <label className="block text-xs mt-1"><input type="checkbox" checked={form.requires_branch} onChange={set('requires_branch')} /> يتطلب فرعاً</label>
      </td>) },
  { key: 'is_active', label: 'نشط', sort: ['is_active'], th: TH_R,
    view: (a) => <td className={CELL}>{a.is_active ? '✓' : '✗'}</td>,
    edit: (a, form, set) => <td className={CELL}><input type="checkbox" checked={form.is_active} onChange={set('is_active')} /></td> },
  { key: 'balance', label: 'الرصيد حتى اليوم', sort: ['balance', 'number'], th: 'text-left px-3 py-2',
    view: (a, { onStatement }) => {
      const bal = a._balance
      return (
        <td className={`${CELL} text-left font-mono tabular-nums ${bal < 0 ? 'text-red-600' : ''}`} dir="ltr">
          {bal === undefined ? '—' : (
            <button type="button" className="hover:underline" onClick={() => onStatement(a.code)} title="كشف حساب">
              {money(unsigned(a._balanceText))} {bal === 0 ? '' : bal > 0 ? 'Dr' : 'Cr'}
            </button>
          )}
        </td>
      )
    },
    edit: () => <td className={CELL} /> },
  { key: 'actions', label: '', pinned: true, th: 'px-3 py-2',
    view: (a, { canEdit, onEdit }) => (
      <td className={CELL}>
        {canEdit && <button type="button" className="text-xs text-green-700 hover:underline" onClick={onEdit}>تعديل</button>}
      </td>) },
]

// ── One account row (view or inline edit) ─────────────────────────────────────
function AccountRow({ a, cols, canEdit, editing, onEdit, onCancel, onStatement }) {
  const qc = useQueryClient()
  const [form, setForm] = useState(null)
  const [err, setErr] = useState('')
  useEffect(() => {
    if (editing) setForm({
      name: a.name || '', statement_line: a.statement_line || '', is_active: !!a.is_active,
      requires_branch: !!a.requires_branch, party_type: a.party_type || 'none',
    })
  }, [editing])   // eslint-disable-line react-hooks/exhaustive-deps -- a refetch must not wipe what is being typed
  const save = useMutation({
    mutationFn: () => glApi.accountUpdate(a.code, form),
    onSuccess: () => { setErr(''); qc.invalidateQueries({ queryKey: ['gl', 'accounts'] }); onCancel() },
    onError: (e) => setErr(errOf(e, 'تعذّر الحفظ')),
  })
  if (editing && form) {
    const set = (k) => (e) => setForm(f => ({ ...f, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value }))
    const buttons = (span) => (
      <td key="actions" className={CELL} colSpan={span}>
        <div className="flex gap-1">
          <button type="button" className={btnPrimary} disabled={save.isPending} onClick={() => save.mutate()}>حفظ</button>
          <button type="button" className={btnPlain} onClick={onCancel}>إلغاء</button>
        </div>
        {err && <div className="text-xs text-red-600 mt-1">{err}</div>}
      </td>
    )
    const cells = []
    cols.forEach((c, i) => {
      if (c.key === 'actions') { if (cols[i - 1]?.key !== 'balance') cells.push(buttons(1)); return }
      // balance right before the actions: one cell for both (the save / cancel buttons)
      if (c.key === 'balance' && cols[i + 1]?.key === 'actions') { cells.push(buttons(2)); return }
      cells.push(<Fragment key={c.key}>{c.edit(a, form, set)}</Fragment>)
    })
    return <tr className="bg-green-50/40">{cells}</tr>
  }
  const ctx = { canEdit, onEdit, onStatement }
  return (
    <tr className={`border-t border-gray-100 hover:bg-gray-50 ${a.is_active ? '' : 'text-gray-400'}`}>
      {cols.map(c => <Fragment key={c.key}>{c.view(a, ctx)}</Fragment>)}
    </tr>
  )
}

/** A group's header row in the tree: its name across the columns, its balance under «الرصيد». */
function groupHeadCells(cols, label, balance) {
  const b = cols.findIndex(c => c.key === 'balance')
  const before = b < 0 ? cols.length : b
  const after = b < 0 ? 0 : cols.length - b - 1
  const head = <td className="px-3 py-2 font-bold text-gray-800" colSpan={before || after}>{label}</td>
  return (
    <>
      {before > 0 && head}
      {b >= 0 && balance}
      {after > 0 && (before > 0 ? <td colSpan={after} /> : head)}
    </>
  )
}

export default function GLAccountsPage() {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const perms = usePermissions('ledger')
  const [view, setView] = useState('tree')
  const [q, setQ] = useState('')
  const [group, setGroup] = useState([])     // multi-select group ids (none ticked = all)
  const [active, setActive] = useState('true')
  const [editing, setEditing] = useState(null)
  const [collapsed, setCollapsed] = useState({})
  const [importMsg, setImportMsg] = useState('')
  const dq = useDebounced(q)

  const groupsQ = useQuery({
    queryKey: ['gl', 'groups'],
    queryFn: () => glApi.groups().then(r => listOf(r.data)),
  })
  const accountsQ = useQuery({
    queryKey: ['gl', 'accounts', dq, group, active],
    queryFn: () => glApi.accounts({ q: dq || undefined, group: group.length ? group.join(',') : undefined, active: active || undefined, page_size: 2000 })
      .then(r => listOf(r.data)),
    placeholderData: (prev) => prev,
  })
  // balance to date = closing column of the trial balance from the opening date to today
  const today = todayIso()
  const tbQ = useQuery({
    queryKey: ['gl', 'tb-balances', today],
    queryFn: () => glApi.trialBalance({ from: OPENING_DATE, to: today, by: 'account' }).then(r => r.data),
    staleTime: 60 * 1000,
  })
  // group totals: the trial balance by group (the server sums; the page never adds amounts)
  const tbGroupQ = useQuery({
    queryKey: ['gl', 'tb-group-balances', today],
    queryFn: () => glApi.trialBalance({ from: OPENING_DATE, to: today, by: 'group' }).then(r => r.data),
    staleTime: 60 * 1000,
  })
  const balanceByCode = useMemo(() => balanceIndex(tbQ.data), [tbQ.data])
  const balanceByGroup = useMemo(() => balanceIndex(tbGroupQ.data), [tbGroupQ.data])

  const rows = useMemo(() => (accountsQ.data || []).map(a => ({
    ...a,
    _balance: tbQ.data ? Number(balanceByCode[String(a.code)] ?? 0) : undefined,   // sorting / sign only
    _balanceText: balanceByCode[String(a.code)] ?? '0.00',                       // server figure, shown as is
  })), [accountsQ.data, balanceByCode, tbQ.data])
  const { sorted, headerProps } = useSortableRows(rows, {
    getValue, persistKey: 'gl-accounts', defaultSort: { key: 'code', dir: 'asc', type: 'text' },
  })

  // tree: groups in section/order, each holding its (sorted) accounts
  const tree = useMemo(() => {
    const groups = groupsQ.data || []
    const meta = Object.fromEntries(groups.map(g => [String(g.id), g]))
    const buckets = new Map()
    for (const a of sorted) {
      const g = groupOf(a)
      const key = String(g.id ?? g.name)
      if (!buckets.has(key)) buckets.set(key, { group: { ...g, ...(meta[key] || {}) }, accounts: [] })
      buckets.get(key).accounts.push(a)
    }
    const rank = (g) => [SECTION_ORDER.indexOf(g.section), g.order ?? 0]
    return [...buckets.values()].sort((x, y) => {
      const [s1, o1] = rank(x.group); const [s2, o2] = rank(y.group)
      return s1 - s2 || o1 - o2 || String(x.group.name).localeCompare(String(y.group.name), 'ar')
    })
  }, [sorted, groupsQ.data])

  const co = useColumnOrder('gl.accounts', COLUMNS)
  const toStatement = (code) => navigate(`/finance/ledger?code=${encodeURIComponent(code)}`)
  const rowFor = (a) => (
    <AccountRow key={a.code} a={a} cols={co.ordered} canEdit={!!perms.edit} editing={editing === a.code}
                onEdit={() => setEditing(a.code)} onCancel={() => setEditing(null)} onStatement={toStatement} />
  )

  return (
    <div className="space-y-4" dir="rtl" data-tour="finance-coa-view">
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex rounded-lg border border-gray-300 overflow-hidden text-sm">
          {[['tree', 'شجرة'], ['flat', 'قائمة']].map(([k, l]) => (
            <button key={k} type="button" onClick={() => setView(k)}
                    className={`px-3 py-1.5 ${view === k ? 'bg-green-600 text-white' : 'bg-white text-gray-600 hover:bg-gray-50'}`}>{l}</button>
          ))}
        </div>
        <input className={`${inputCls} w-64`} placeholder="بحث بالكود أو الاسم (* أو % للبدل)" value={q}
               onChange={e => setQ(e.target.value)} />
        <MultiSelectFilter className="w-[180px]" showCode={false} allLabel="كل المجموعات" menuClassName="min-w-[240px]"
          options={(groupsQ.data || []).map(g => ({ code: g.id, name: g.name }))} selected={group} onChange={setGroup} />
        <select className={inputCls} value={active} onChange={e => setActive(e.target.value)}>
          <option value="true">النشطة</option>
          <option value="false">الموقوفة</option>
          <option value="">الكل</option>
        </select>
        <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} className="ms-auto" />
        <span className={`text-xs text-gray-500 ${co.isCustom ? '' : 'ms-auto'}`}>
          {accountsQ.data ? `${accountsQ.data.length} حساب` : ''} · الرصيد حتى {today}
        </span>
      </div>

      {perms.edit && <ImportBox onDone={(r) => {
        setImportMsg(`تم الاستيراد: ${r?.created ?? 0} جديد، ${r?.updated ?? 0} تحديث`)
        qc.invalidateQueries({ queryKey: ['gl'] })
      }} />}
      {importMsg && <div className="text-sm text-green-700">{importMsg}</div>}

      <ErrorBox>{accountsQ.isError ? errOf(accountsQ.error, 'تعذّر تحميل دليل الحسابات') : ''}</ErrorBox>
      {tbQ.isError && <div className="text-xs text-amber-700">تعذّر حساب الأرصدة: {errOf(tbQ.error)}</div>}

      <div className="bg-white rounded-xl border border-gray-200 overflow-x-auto" data-tour="finance-gl-accounts-tree">
        {accountsQ.isLoading ? <SkeletonTable rows={8} cols={7} /> : accountsQ.isError ? null : !sorted.length ? (
          <EmptyState title="لا توجد حسابات" sub={perms.edit ? 'استورد دليل الحسابات من ميزان المراجعة' : 'لم يُستورد دليل الحسابات بعد'} />
        ) : (
          <table className="w-full text-sm">
            <thead className="bg-gray-50 text-gray-600 text-xs">
              <tr>
                {co.ordered.map(c => (
                  <SortTh key={c.key} {...(c.sort ? headerProps(...c.sort) : {})} className={c.th}
                          colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
                ))}
              </tr>
            </thead>
            <tbody>
              {view === 'flat' ? sorted.map(rowFor) : tree.map(({ group: g, accounts }) => {
                const key = String(g.id ?? g.name)
                const closed = !!collapsed[key]
                const gbText = balanceByGroup[String(g.id)] ?? '0.00'
                const gb = Number(gbText)
                return (
                  <Fragment key={key}>
                    <tr className="bg-gray-50 border-t border-gray-200 cursor-pointer select-none"
                        onClick={() => setCollapsed(c => ({ ...c, [key]: !c[key] }))}>
                      {groupHeadCells(co.ordered, (
                        <>
                          <span className="inline-block w-4 text-gray-400">{closed ? '◂' : '▾'}</span>
                          {g.name}
                          <span className="ms-2 text-xs font-normal text-gray-500">
                            {SECTION[g.section] || ''} · {accounts.length} حساب
                          </span>
                        </>
                      ), (
                        <td className="px-3 py-2 text-left font-mono tabular-nums font-bold" dir="ltr">
                          {tbGroupQ.data ? `${money(unsigned(gbText))} ${gb === 0 ? '' : gb > 0 ? 'Dr' : 'Cr'}` : ''}
                        </td>
                      ))}
                    </tr>
                    {!closed && accounts.map(rowFor)}
                  </Fragment>
                )
              })}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}
