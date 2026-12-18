/**
 * EGS item-code requests to ETA (doc 36 §coding). Display only: the server builds each request, sends it
 * behind its switches and permission, and moves the item's coding only from ETA's answer.
 */
import { useCallback, useMemo, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { taxInvoicingApi } from '../../api/client'
import useRowSelection from '../../hooks/useRowSelection'
import useActedRows from '../../hooks/useActedRows'
import SelectionBar from '../../components/SelectionBar'
import SelectAllBox from '../../components/SelectAllBox'
import { settleBulk } from '../../utils/bulkSettle'
import { MAX_SEND, MIXED_ENV, OVER_CAP, envSplit, readBack, settlePrepare } from './codeSelection'
import { ActionMsg, Badge, Btn, Failed, Field, fmtInt, fmtTime, Grid, INPUT, Loading, Notice, Section, useAction, useDisplayedRows } from './ui'

const TONE = {
  prepared: 'bg-gray-100 text-gray-700 border-gray-200',
  sending: 'bg-amber-50 text-amber-800 border-amber-200',
  submitted: 'bg-sky-50 text-sky-700 border-sky-200',
  approved: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  rejected: 'bg-red-50 text-red-700 border-red-200',
  failed: 'bg-red-50 text-red-700 border-red-200',
  uncertain: 'bg-amber-50 text-amber-800 border-amber-300',
  cancelled: 'bg-gray-100 text-gray-500 border-gray-200',
}

const getId = r => r.id
const SENDABLE = ['prepared', 'failed']

/**
 * Ticks for a list whose action only drafts requests (nothing goes to ETA): the shared selection, the rows the
 * user already prepared kept faded in place, and each skipped row's reason under it.
 */
function usePrepareSelection(serverRows, resetKey, enabled) {
  const acted = useActedRows({ rows: serverRows, getKey: getId, resetKey })
  const { actedOf } = acted
  const rows = useMemo(() => acted.rows.map(r => (actedOf(r.id) ? { ...r, _done: true } : r)), [acted.rows, actedOf])
  const isSelectable = useCallback(r => enabled && !r._done, [enabled])
  // ranges follow the order the grid shows after a header sort
  const [visibleRows, onSorted] = useDisplayedRows(rows)
  const sel = useRowSelection({ rows, visibleRows, getKey: getId, isSelectable, resetKey })
  const [failedBy, setFailedBy] = useState({ key: '', map: {} })
  const failures = failedBy.key === resetKey ? failedBy.map : {}
  // the prepare answer: skipped[] names rows by itemcode; created rows are done
  const settle = (sentIds, resp) => {
    const sentRows = sentIds.map(id => rows.find(r => r.id === id) || { id, itemcode: '' })
    const result = settlePrepare(sentRows, resp)
    const map = settleBulk(result, { selection: sel, acted, rowOf: id => ({ ...rows.find(r => r.id === id), _done: true }), doneResult: 'prepared' })
    setFailedBy({ key: resetKey, map })
  }
  return { sel, rows, actedOf, failures, settle, onSorted }
}

/** The tick column's cells: the box, then the faded «✓» and a failed row's reason go under the item code. */
const rowNote = (r, { actedOf, failures }, done) => (
  <>
    {actedOf(r.id) && <div className="text-[11px] text-emerald-700">{done}</div>}
    {failures[r.id] && <div className="text-[11px] text-amber-700">{failures[r.id]}</div>}
  </>
)
const rowClass = (sel, actedOf) => r => `${actedOf(r.id) ? 'opacity-50' : ''} ${sel.isSelected(r.id) ? 'bg-primary/5' : ''}`

export function EtaConnection({ me }) {
  const q = useQuery({ queryKey: ['tax-invoicing', 'eta-status'], queryFn: () => taxInvoicingApi.etaStatus().then(r => r.data) })
  const act = useAction()
  if (q.isLoading) return <Loading />
  if (q.error) return <Failed error={q.error} />
  const s = q.data
  return (
    <Section title="منظومة المصلحة" data-tour="tax-invoicing-main-eta-connection"
      hint="أي منظومة يتصل بها هذا السيرفر. التجريبية أولاً؛ الفعلية تحتاج موافقة المالك."
      actions={me.can_finalize && (
        <Btn disabled={act.pending || !s.api_base} data-tour="tax-invoicing-main-eta-check-login"
          onClick={() => act.run(() => taxInvoicingApi.etaCheckLogin(), d => d.detail)}>اختبار الدخول</Btn>
      )}>
      <div className="flex flex-wrap gap-2 text-xs">
        <Badge tone={s.is_production ? 'bg-red-50 text-red-700 border-red-200' : 'bg-sky-50 text-sky-700 border-sky-200'}>
          {s.api_base ? s.label : 'غير محددة'}
        </Badge>
        {s.is_production && <Badge>{s.production_allowed ? 'الإرسال للفعلية مسموح' : 'الإرسال للفعلية موقوف'}</Badge>}
        <Badge>{s.erp_client_configured ? 'بيانات دخول النظام موجودة' : 'بيانات دخول النظام ناقصة'}</Badge>
        <Badge>{s.invoice_submit_enabled ? 'إرسال الفواتير مفتوح' : 'إرسال الفواتير مغلق'}</Badge>
        <Badge>{s.receipt_submit_enabled ? 'إرسال الإيصالات مفتوح' : 'إرسال الإيصالات مغلق'}</Badge>
        <Badge>{s.coding_send_enabled ? 'طلب الأكواد مفتوح' : 'طلب الأكواد مغلق'}</Badge>
      </div>
      {s.api_base && <div className="text-[11px] text-gray-400 mt-2 font-mono" dir="ltr">{s.api_base}</div>}
      <div className="mt-2"><ActionMsg msg={act.msg} /></div>
    </Section>
  )
}

/** Pick a GPC brick from the loaded list: type a code or part of a name; bricks we already use come first. */
export function GpcPicker({ value, onChange }) {
  const [q, setQ] = useState('')
  const list = useQuery({
    queryKey: ['tax-invoicing', 'gpc', q],
    queryFn: () => taxInvoicingApi.codeGpc({ q }).then(r => r.data),
  })
  const rows = list.data?.rows || []
  return (
    <Field label="فئة GPC للمختار (اختياري)" hint={list.data && !list.data.loaded ? 'قائمة GPC لم تُحمّل بعد' : 'فارغ = فئة الصنف أو المقترحة'}>
      <input className={`${INPUT} w-64`} list="tax-gpc-bricks" value={value || q} aria-label="فئة GPC"
        placeholder="كود أو اسم الفئة"
        onChange={e => {
          const v = e.target.value
          const code = v.match(/^\d{8}/)?.[0]
          if (code && rows.some(r => r.code === code)) { onChange(code); setQ('') } else { onChange(''); setQ(v) }
        }} />
      <datalist id="tax-gpc-bricks">
        {rows.map(r => <option key={r.code} value={`${r.code} ${r.name_ar || r.name_en}`}>{r.used ? `مستخدم ${r.used}` : ''}</option>)}
      </datalist>
    </Field>
  )
}

export function Candidates({ me }) {
  const summary = useQuery({ queryKey: ['tax-invoicing', 'codes', ''], queryFn: () => taxInvoicingApi.codes({ status: '' }).then(r => r.data) })
  const newInCatalog = summary.data?.summary?.catalog_without_profile || 0
  const [q, setQ] = useState('')
  const [gpc, setGpc] = useState('')
  const [useSuggested, setUseSuggested] = useState(true)
  const act = useAction()
  const list = useQuery({ queryKey: ['tax-invoicing', 'code-candidates', q], queryFn: () => taxInvoicingApi.codeCandidates({ q }).then(r => r.data) })
  const serverRows = useMemo(() => list.data || [], [list.data])
  // a new search shows other items: the ticks and the faded rows go with the old list
  const pick = usePrepareSelection(serverRows, `candidates|${q}`, !!me.can_edit)
  const { sel } = pick
  const BASIS = { family: 'العائلة', category: 'التصنيف', type: 'النوع' }
  const columns = [
    { key: 'pick', label: me.can_edit ? <SelectAllBox selection={sel} label="تحديد كل الأصناف" /> : '', sortable: false, render: r => (me.can_edit
      ? <input type="checkbox" {...sel.boxProps(r)} aria-label={`اختيار ${r.itemcode}`} /> : null) },
    { key: 'itemcode', label: 'الكود', className: 'whitespace-nowrap', render: r => <>{r.itemcode}{rowNote(r, pick, '✓ جُهّز')}</> },
    { key: 'item_name', label: 'الاسم الإنجليزي', render: r => r.item_name || '—', className: 'max-w-[220px] truncate' },
    { key: 'item_name_ar', label: 'الاسم العربي', render: r => r.item_name_ar || '—', className: 'max-w-[200px] truncate' },
    { key: 'gpc_code', label: 'فئة GPC', render: r => (r.gpc_code ? <span title={r.gpc_name}>{r.gpc_code}</span> : '—') },
    { key: 'suggested', label: 'الفئة المقترحة', value: r => r.suggested?.code || '', render: r => (r.suggested
      ? <span title={`${r.suggested.name} — ${r.suggested.share}% من أصناف ${BASIS[r.suggested.basis]} «${r.suggested.basis_value}»`}>
          <span dir="ltr" className="font-mono">{r.suggested.code}</span> <span className="text-xs text-gray-500">{r.suggested.name}</span>
        </span>
      : '—'), className: 'max-w-[240px] truncate' },
    { key: 'coding_status', label: 'الترميز', value: r => r.coding_status_label, render: r => <Badge>{r.coding_status_label}</Badge> },
  ]
  const prepare = () => {
    const ids = [...sel.selected]
    act.run(() => taxInvoicingApi.codesPrepare({ ids, parent_code: gpc, use_suggested: useSuggested }),
      d => `جُهّز ${fmtInt(d.created.length)} طلب${d.skipped.length ? ` — تُرك ${fmtInt(d.skipped.length)}: ${d.skipped.slice(0, 3).map(s => `${s.itemcode} (${s.why})`).join('، ')}` : ''}`,
      d => pick.settle(ids, d))
  }
  return (
    <Section title="أصناف تحتاج كوداً" hint="بلا كود، أو رفضت المصلحة كودها السابق، ولا يوجد لها طلب مفتوح."
      actions={me.can_edit && (
        <>
          {newInCatalog > 0 && (
            <Btn disabled={act.pending} data-tour="tax-invoicing-main-codes-add-catalog"
              onClick={() => act.run(() => taxInvoicingApi.codesAddFromCatalog(), d => `أُضيف ${fmtInt(d.added)} صنف من الكتالوج`)}>
              إضافة أصناف الكتالوج الجديدة ({fmtInt(newInCatalog)})
            </Btn>
          )}
          <GpcPicker value={gpc} onChange={setGpc} />
          <label className="flex items-center gap-1 text-xs text-gray-600" data-tour="tax-invoicing-main-codes-suggested">
            <input type="checkbox" checked={useSuggested} onChange={e => setUseSuggested(e.target.checked)} />
            الفئة المقترحة لما ليس له فئة
          </label>
        </>
      )}>
      <div className="mb-2"><input className={`${INPUT} w-64`} placeholder="بحث بالكود أو الاسم" value={q} onChange={e => setQ(e.target.value)} /></div>
      {list.isLoading ? <Loading /> : list.error ? <Failed error={list.error} /> : (
        <Grid columns={columns} rows={pick.rows} onOpen={r => sel.toggle(r.id)} {...sel.kbProps} onSorted={pick.onSorted} rowClass={rowClass(sel, pick.actedOf)}
          empty="✅ لا توجد أصناف تحتاج كوداً" />
      )}
      {me.can_edit && (
        <SelectionBar selection={sel} testId="candidates-bulk-bar">
          <Btn variant="primary" disabled={!sel.count || sel.count > MAX_SEND || act.pending} data-tour="tax-invoicing-main-codes-prepare" onClick={prepare}>
            تجهيز طلبات ({fmtInt(sel.count)})
          </Btn>
          {sel.count > MAX_SEND && <span role="note" className="text-xs text-amber-700">{OVER_CAP}</span>}
        </SelectionBar>
      )}
      <div className="mt-2"><ActionMsg msg={act.msg} /></div>
    </Section>
  )
}

/** Uncoded items whose barcode is a valid GS1 code: ask ETA to let us use the manufacturer's code. */
export function Gs1Candidates({ me }) {
  const act = useAction()
  const list = useQuery({ queryKey: ['tax-invoicing', 'code-candidates', 'gs1'], queryFn: () => taxInvoicingApi.codeCandidates({ kind: 'gs1' }).then(r => r.data) })
  const serverRows = useMemo(() => list.data || [], [list.data])
  const pick = usePrepareSelection(serverRows, 'gs1', !!me.can_edit)
  const { sel } = pick
  const prepare = () => {
    const ids = [...sel.selected]
    act.run(() => taxInvoicingApi.codesPrepare({ ids, kind: 'gs1' }),
      d => `جُهّز ${fmtInt(d.created.length)} طلب استخدام GS1${d.skipped.length ? ` — تُرك ${fmtInt(d.skipped.length)}` : ''}`,
      d => pick.settle(ids, d))
  }
  return (
    <Section title="أصناف لها باركود GS1" data-tour="tax-invoicing-main-codes-gs1"
      hint="باركود المصنع موجود غالباً لدى المصلحة من GS1 مصر؛ نطلب استخدامه بدل كود EGS جديد. إن لم تجده المصلحة يُرفض الطلب ويبقى كود EGS.">
      {list.isLoading ? <Loading /> : list.error ? <Failed error={list.error} /> : (
        <Grid rows={pick.rows} onOpen={r => sel.toggle(r.id)} {...sel.kbProps} onSorted={pick.onSorted} rowClass={rowClass(sel, pick.actedOf)}
          empty="لا توجد أصناف غير مرمزة بباركود GS1 صحيح" columns={[
          { key: 'pick', label: me.can_edit ? <SelectAllBox selection={sel} label="تحديد كل أصناف GS1" /> : '', sortable: false, render: r => (me.can_edit
            ? <input type="checkbox" {...sel.boxProps(r)} aria-label={`اختيار ${r.itemcode}`} /> : null) },
          { key: 'itemcode', label: 'الكود', className: 'whitespace-nowrap', render: r => <>{r.itemcode}{rowNote(r, pick, '✓ جُهّز')}</> },
          { key: 'barcode', label: 'الباركود', render: r => <span dir="ltr" className="font-mono text-xs">{r.barcode}</span> },
          { key: 'item_name', label: 'الاسم', className: 'max-w-[260px] truncate' },
        ]} />
      )}
      {me.can_edit && (
        <SelectionBar selection={sel} testId="gs1-bulk-bar">
          <Btn variant="primary" disabled={!sel.count || sel.count > MAX_SEND || act.pending} onClick={prepare}>
            تجهيز طلبات GS1 ({fmtInt(sel.count)})
          </Btn>
          {sel.count > MAX_SEND && <span role="note" className="text-xs text-amber-700">{OVER_CAP}</span>}
        </SelectionBar>
      )}
      <div className="mt-2"><ActionMsg msg={act.msg} /></div>
    </Section>
  )
}

/**
 * Does ETA hold each mapped item's code, in the system this server talks to? Reads only. In a test system,
 * our real codes it lacks can be registered there as-is ("mirror"), so test documents can carry them.
 */
export function CodeCheck({ me, summary }) {
  const act = useAction()
  const env = summary.environment || {}
  const testSystem = env.api_base && !env.is_production
  const checks = summary.checks || {}
  const mirror = useQuery({
    queryKey: ['tax-invoicing', 'code-candidates', 'mirror'],
    queryFn: () => taxInvoicingApi.codeCandidates({ kind: 'mirror' }).then(r => r.data),
    enabled: !!testSystem,
  })
  const mirrorRows = useMemo(() => mirror.data || [], [mirror.data])
  const pick = usePrepareSelection(mirrorRows, 'mirror', !!me.can_edit)
  const { sel } = pick
  const prepareMirror = () => {
    const ids = [...sel.selected]
    act.run(() => taxInvoicingApi.codesPrepare({ ids, kind: 'mirror' }),
      d => `جُهّز ${fmtInt(d.created.length)} طلب تسجيل${d.skipped.length ? ` — تُرك ${fmtInt(d.skipped.length)}` : ''}`,
      d => pick.settle(ids, d))
  }
  return (
    <Section title="فحص الأكواد لدى المصلحة" data-tour="tax-invoicing-main-codes-check"
      hint={`في ${env.label || 'المنظومة الحالية'}: موجود ${fmtInt(checks.found)} · غير مفعل ${fmtInt(checks.inactive)} · غير موجود ${fmtInt(checks.not_found)} · لم يُفحص ${fmtInt(checks.unchecked)}`}
      actions={me.can_edit && (
        <Btn disabled={act.pending || !env.api_base} data-tour="tax-invoicing-main-codes-check-run"
          onClick={() => act.run(() => taxInvoicingApi.codesCheck({}), d => d.detail || d.error
            || `فُحص ${fmtInt(d.checked)} كود: موجود ${fmtInt(d.found)} · غير مفعل ${fmtInt(d.inactive)} · غير موجود ${fmtInt(d.not_found)}`)}>
          فحص الأكواد التالية (100)
        </Btn>
      )}>
      <p className="text-xs text-gray-500 mb-2">
        الكود غير الموجود أو غير المفعل في المنظومة الحالية يوقف بنوده فيها. الفحص لا يغير ترميز الصنف.
      </p>
      {testSystem && mirrorRows.length > 0 && (
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-bold text-gray-700">أكوادنا الحالية غير الموجودة في المنظومة التجريبية</span>
          </div>
          <Grid rows={pick.rows} onOpen={r => sel.toggle(r.id)} {...sel.kbProps} onSorted={pick.onSorted} rowClass={rowClass(sel, pick.actedOf)} columns={[
            { key: 'pick', label: me.can_edit ? <SelectAllBox selection={sel} label="تحديد كل الأكواد" /> : '', sortable: false, render: r => (me.can_edit
              ? <input type="checkbox" {...sel.boxProps(r)} aria-label={`اختيار ${r.itemcode}`} /> : null) },
            { key: 'itemcode', label: 'الكود', className: 'whitespace-nowrap', render: r => <>{r.itemcode}{rowNote(r, pick, '✓ جُهّز')}</> },
            { key: 'eta_code', label: 'كود المصلحة', render: r => <span dir="ltr" className="font-mono text-xs">{r.eta_code}</span> },
            { key: 'item_name', label: 'الاسم', className: 'max-w-[240px] truncate' },
            { key: 'gpc_code', label: 'GPC', render: r => r.gpc_code || '—' },
          ]} />
          {me.can_edit && (
            <SelectionBar selection={sel} testId="mirror-bulk-bar">
              <Btn variant="primary" disabled={!sel.count || sel.count > MAX_SEND || act.pending} data-tour="tax-invoicing-main-codes-mirror" onClick={prepareMirror}>
                تجهيز تسجيلها ({fmtInt(sel.count)})
              </Btn>
              {sel.count > MAX_SEND && <span role="note" className="text-xs text-amber-700">{OVER_CAP}</span>}
            </SelectionBar>
          )}
        </div>
      )}
      <div className="mt-2"><ActionMsg msg={act.msg} /></div>
    </Section>
  )
}

function EditRequest({ row }) {
  const [f, setF] = useState({ parent_code: row.parent_code, code_name: row.code_name, code_name_ar: row.code_name_ar,
    description: row.description, description_ar: row.description_ar })
  const [reason, setReason] = useState('')
  const act = useAction()
  const set = k => e => setF(v => ({ ...v, [k]: e.target.value }))
  return (
    <div className="space-y-2">
      <div className="grid grid-cols-1 md:grid-cols-5 gap-2">
        <Field label="GPC"><input className={INPUT} value={f.parent_code} onChange={set('parent_code')} dir="ltr" /></Field>
        <Field label="الاسم الإنجليزي"><input className={INPUT} value={f.code_name} onChange={set('code_name')} dir="ltr" /></Field>
        <Field label="الاسم العربي"><input className={INPUT} value={f.code_name_ar} onChange={set('code_name_ar')} /></Field>
        <Field label="وصف إنجليزي"><input className={INPUT} value={f.description} onChange={set('description')} dir="ltr" /></Field>
        <Field label="وصف عربي"><input className={INPUT} value={f.description_ar} onChange={set('description_ar')} /></Field>
      </div>
      <div className="flex flex-wrap items-end gap-2">
        <Btn variant="primary" disabled={act.pending} onClick={() => act.run(() => taxInvoicingApi.codeUpdate(row.id, f), 'تم الحفظ')}>حفظ</Btn>
        <Field label="سبب الإلغاء"><input className={`${INPUT} w-56`} value={reason} onChange={e => setReason(e.target.value)} /></Field>
        <Btn variant="danger" disabled={act.pending || !reason.trim()}
          onClick={() => act.run(() => taxInvoicingApi.codeCancel(row.id, reason), 'أُلغي الطلب')}>إلغاء الطلب</Btn>
      </div>
      <ActionMsg msg={act.msg} />
    </div>
  )
}

const requestsKey = status => ['tax-invoicing', 'codes', status]
const fetchRequests = status => taxInvoicingApi.codes({ status }).then(r => r.data)
const selectableRequest = r => SENDABLE.includes(r.status) && !r._done

function Requests({ me }) {
  const qc = useQueryClient()
  const [status, setStatus] = useState('')
  const [typedRaw, setTypedRaw] = useState({ key: '', v: '' })
  const [failedBy, setFailedBy] = useState({ key: '', map: {} })
  const [open, setOpen] = useState(null)
  const act = useAction()
  const list = useQuery({ queryKey: requestsKey(status), queryFn: () => fetchRequests(status) })
  const serverRows = useMemo(() => list.data?.rows || [], [list.data])
  // the status filter shows other requests: ticks, typed count, faded rows and reasons go with the old list
  const resetKey = `requests|${status}`
  const acted = useActedRows({ rows: serverRows, getKey: getId, resetKey })
  const { actedOf } = acted
  const rows = useMemo(() => acted.rows.map(r => (actedOf(r.id) ? { ...r, _done: true } : r)), [acted.rows, actedOf])
  const canSend = !!me.can_finalize
  const isSelectable = useCallback(r => canSend && selectableRequest(r), [canSend])
  const [visibleRows, onSorted] = useDisplayedRows(rows)
  const sel = useRowSelection({ rows, visibleRows, getKey: getId, isSelectable, resetKey })
  const typed = typedRaw.key === resetKey ? typedRaw.v : ''
  const setTyped = v => setTypedRaw({ key: resetKey, v })
  const failures = failedBy.key === resetKey ? failedBy.map : {}
  const split = envSplit(rows, sel.selected)
  if (list.isLoading) return <Loading />
  if (list.error) return <Failed error={list.error} />
  const { summary } = list.data
  const sendable = rows.filter(selectableRequest)
  // reasons that disable the button; the server re-checks all of them
  const sendBlock = (() => {
    if (sel.count > MAX_SEND) return OVER_CAP
    if (split.test > 0 && split.production > 0) return MIXED_ENV
    return ''
  })()
  const typedOk = typed.trim() === String(sel.count)
  const send = () => {
    const ids = [...sel.selected]
    act.run(() => taxInvoicingApi.codesSend({ ids, confirm: typed }),
      d => `أُرسل ${fmtInt(d.submitted)} · لم يُقبل ${fmtInt(d.failed)} · غير مؤكد ${fmtInt(d.uncertain)}${d.stopped ? ` — ${d.stopped}` : ''}`,
      d => { setTyped(''); afterSend(ids, d) })
  }
  // the answer is counts only: read the list again and let each row's own status say what happened
  const afterSend = async (ids, d) => {
    const { result, fresh } = await readBack({ sent: ids, resp: d, fetchRows: async () =>
      (await qc.fetchQuery({ queryKey: requestsKey(status), queryFn: () => fetchRequests(status), staleTime: 0 })).rows })
    const map = settleBulk(result, { selection: sel, acted, rowOf: id => fresh.find(r => r.id === id), doneResult: 'sent' })
    setFailedBy({ key: resetKey, map })
  }
  const columns = [
    { key: 'pick', label: canSend ? <SelectAllBox selection={sel} label="تحديد كل الطلبات" /> : '', sortable: false, render: r => (canSend && SENDABLE.includes(r.status)
      ? <input type="checkbox" {...sel.boxProps(r)} aria-label={`اختيار ${r.item_code}`} /> : null) },
    { key: 'itemcode', label: 'صنف SOFTECH', className: 'whitespace-nowrap' },
    { key: 'item_code', label: 'كود المصلحة', className: 'font-mono text-xs whitespace-nowrap', render: r => <span dir="ltr">{r.item_code}</span> },
    { key: 'purpose', label: 'النوع', value: r => r.purpose_label, render: r => (r.purpose === 'mirror' ? <Badge>تسجيل كود قائم</Badge> : r.purpose === 'gs1' ? <Badge>GS1</Badge> : 'جديد') },
    { key: 'code_name', label: 'الاسم', render: r => r.code_name_ar || r.code_name, className: 'max-w-[220px] truncate' },
    { key: 'parent_code', label: 'GPC' },
    { key: 'status', label: 'الحالة', value: r => r.status_label, render: r => <Badge tone={TONE[r.status]}>{r.status_label}</Badge> },
    { key: 'error', label: 'ملاحظة', className: 'max-w-[260px] text-xs text-gray-500', render: r => (
      <>
        {r.error || r.eta_status || '—'}
        {actedOf(r.id) && <div className="text-[11px] text-emerald-700">✓ أُرسل</div>}
        {failures[r.id] && <div className="text-[11px] text-amber-700">{failures[r.id]}</div>}
      </>
    ) },
    { key: 'sent_at', label: 'أُرسل', type: 'date', render: r => (r.sent_at ? `${fmtTime(r.sent_at)} · ${r.sent_by}` : '—') },
    { key: 'checked_at', label: 'آخر استعلام', type: 'date', render: r => fmtTime(r.checked_at) },
  ]
  const counts = summary.by_status || {}
  return (
    <Section title="طلبات الأكواد" data-tour="tax-invoicing-main-codes-requests"
      hint={`${fmtInt(summary.candidates)} صنف ينتظر طلباً · لدى المصلحة ${fmtInt(counts.submitted || 0)} · معتمد ${fmtInt(counts.approved || 0)} · مرفوض ${fmtInt(counts.rejected || 0)} · غير مؤكد ${fmtInt(counts.uncertain || 0)}`}
      actions={(
        <>
          <select className={INPUT} value={status} onChange={e => setStatus(e.target.value)} aria-label="الحالة">
            <option value="">كل الحالات</option>
            {(me.code_request_statuses || []).map(s => <option key={s.key} value={s.key}>{s.label}</option>)}
          </select>
          {me.can_edit && (
            <Btn disabled={act.pending} data-tour="tax-invoicing-main-codes-refresh"
              onClick={() => act.run(() => taxInvoicingApi.codesRefresh({}), d => d.detail || `تم الاستعلام عن ${fmtInt(d.checked)} طلب — اعتُمد ${fmtInt(d.approved)} ورُفض ${fmtInt(d.rejected)}`)}>
              تحديث الحالة من المصلحة
            </Btn>
          )}
        </>
      )}>
      {canSend && sendable.length > 0 && !me.coding_send_enabled && (
        <div className="mb-3"><Notice tone="gray">🔕 طلب الأكواد من المصلحة مغلق (TAX_ETA_CODING_ENABLED).</Notice></div>
      )}
      <Grid columns={columns} rows={rows} openKey={open}
        onOpen={r => setOpen(o => (o === r.id || r.status !== 'prepared' || !me.can_edit ? null : r.id))}
        {...sel.kbProps} onSorted={onSorted} rowClass={r => `${actedOf(r.id) ? 'opacity-50' : ''} ${sel.isSelected(r.id) ? 'bg-primary/5' : ''}`}
        renderOpen={r => <EditRequest row={r} />} empty="لا توجد طلبات" />
      {canSend && (
        <SelectionBar selection={sel} testId="codes-bulk-bar">
          <div className="flex flex-wrap items-end gap-2" data-tour="tax-invoicing-main-codes-send">
            <span className="text-xs text-gray-600">اختبار {fmtInt(split.test)} · إنتاج {fmtInt(split.production)}</span>
            <Field label={`اكتب عدد المختار (${sel.count}) للتأكيد`}>
              <input className={`${INPUT} w-20`} value={typed} onChange={e => setTyped(e.target.value)} inputMode="numeric" />
            </Field>
            <Btn variant="primary" disabled={!sel.count || !me.coding_send_enabled || act.pending || !!sendBlock || !typedOk}
              title={sendBlock || (typedOk ? '' : `اكتب عدد المختار (${sel.count}) للتأكيد`)} onClick={send}>
              إرسال للمصلحة
            </Btn>
            {sendBlock && <span role="note" className="text-xs text-amber-700">{sendBlock}</span>}
          </div>
        </SelectionBar>
      )}
      <div className="mt-2"><ActionMsg msg={act.msg} /></div>
    </Section>
  )
}

function CheckSection({ me }) {
  const list = useQuery({ queryKey: ['tax-invoicing', 'codes', ''], queryFn: () => taxInvoicingApi.codes({ status: '' }).then(r => r.data) })
  if (list.isLoading) return <Loading />
  if (list.error) return <Failed error={list.error} />
  return <CodeCheck me={me} summary={list.data.summary} />
}

export default function CodesTab({ me }) {
  return (
    <div className="space-y-3">
      <p className="text-xs text-gray-500">
        الصنف بلا كود معتمد يوقف كل مستند هو عليه. هنا نطلب من المصلحة تسجيل كودنا الداخلي (EG-رقم التسجيل-كود الصنف)،
        ثم نتابع الطلب حتى تعتمده المصلحة أو ترفضه. حالة ترميز الصنف تتغير من رد المصلحة فقط.
      </p>
      <EtaConnection me={me} />
      <CheckSection me={me} />
      <Requests me={me} />
      <Candidates me={me} />
      <Gs1Candidates me={me} />
    </div>
  )
}
