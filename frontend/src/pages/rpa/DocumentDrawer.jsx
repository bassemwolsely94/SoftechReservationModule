/**
 * DocumentDrawer — one RPA document: its lines (match status / message / warning), the runs with
 * their step list and screenshots, and — only when the document `needs_person` — the resolve
 * form: one reason box and three decisions (retry / saved in SOFTECH / cancel the document).
 * A side panel (not a modal); everything is inline (rule 11). The server decides who may
 * resolve and checks SOFTECH before a retry or a "saved"; this only calls the API.
 */
import { useEffect, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { rpaApi } from '../../api/client'
import useSortableRows from '../../hooks/useSortableRows'
import SortTh from '../../components/SortTh'
import ColumnOrderReset from '../../components/ColumnOrderReset'
import useColumnOrder from '../../hooks/useColumnOrder'
import { Badge, DOC_STATUS, LINE_STATUS, OUTCOME, asList, errText, fmtTime } from './shared.jsx'

// the three decisions the server accepts (dispatch.DECISIONS)
const DECISIONS = [
  { key: 'retry', label: 'إعادة المحاولة', cls: 'btn-primary', hint: 'يعود المستند للروبوت؛ يرفضها الخادم لو وجد المستند في SOFTECH.' },
  { key: 'posted', label: 'تم الحفظ في SOFTECH', cls: 'btn-secondary', hint: 'الخادم يبحث عنه في SOFTECH ويسجل رقمه.' },
  { key: 'cancelled', label: 'إلغاء المستند', cls: 'btn-secondary', hint: 'لن يكتبه الروبوت.' },
]

const lineValue = (r, k) => (k === 'status' ? (LINE_STATUS[r.status]?.label || r.status) : r[k])

// the document's own row number stays first, then كود الصنف and the item name side by side
const LINE_COLUMNS = [
  { key: 'row_no', label: '#', sort: ['row_no', 'number'], th: 'p-2 text-start', td: () => 'p-2 tabular-nums', cell: l => l.row_no },
  { key: 'itemcode', label: 'كود الصنف', sort: ['itemcode'], th: 'p-2 text-start', td: () => 'p-2 font-mono', ltr: true,
    cell: l => l.itemcode || '—' },
  { key: 'item_name', label: 'الصنف', sort: ['item_name'], th: 'p-2 text-start', td: () => 'p-2', cell: l => l.item_name || l.item?.name || '—' },
  { key: 'qty', label: 'الكمية', sort: ['qty', 'number'], th: 'p-2 text-end', td: () => 'p-2 text-end tabular-nums', cell: l => l.qty ?? '—' },
  { key: 'expiry', label: 'الصلاحية', sort: ['expiry', 'date'], th: 'p-2 text-start', td: () => 'p-2 tabular-nums', cell: l => l.expiry || '—' },
  { key: 'status', label: 'المطابقة', sort: ['status'], th: 'p-2 text-start', td: l => `p-2 ${LINE_STATUS[l.status]?.cls || ''}`,
    cell: l => LINE_STATUS[l.status]?.label || l.status },
  { key: 'message', label: 'الرسالة', sort: ['message'], th: 'p-2 text-start', td: () => 'p-2 text-muted', cell: l => l.message || '' },
  { key: 'warning', label: 'تحذير', sort: ['warning'], th: 'p-2 text-start', td: () => 'p-2 text-amber-700 dark:text-amber-300',
    cell: l => l.warning || '' },
]

function Lines({ lines }) {
  const { sorted, headerProps } = useSortableRows(lines, { getValue: lineValue, persistKey: 'rpa-lines' })
  const co = useColumnOrder('rpa.document.lines', LINE_COLUMNS)
  if (!lines.length) return <div className="text-sm text-muted">لا توجد أسطر.</div>
  return (
    <div className="overflow-x-auto">
      <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
      <table className="w-full text-sm">
        <thead>
          <tr className="text-muted border-b border-line">
            {co.ordered.map(c => (
              <SortTh key={c.key} {...headerProps(...c.sort)} className={c.th}
                      colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
            ))}
          </tr>
        </thead>
        <tbody>
          {sorted.map(l => (
            <tr key={l.id ?? l.row_no} className="border-b border-line align-top">
              {co.ordered.map(c => <td key={c.key} className={c.td(l)} dir={c.ltr ? 'ltr' : undefined}>{c.cell(l)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Run({ run }) {
  const steps = Array.isArray(run.steps) ? run.steps : []
  const shots = run.screenshots || run.shots || []
  return (
    <div className="rounded-lg border border-line p-3 space-y-2">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="font-semibold">تشغيل #{run.id}</span>
        <span className="text-muted">{run.mode === 'live' ? 'حقيقي' : 'تجربة'}</span>
        <span>{OUTCOME[run.outcome] ?? run.outcome}</span>
        <span className="text-xs text-muted">{fmtTime(run.started_at)}</span>
        {run.device_label && <span className="text-xs text-muted">· {run.device_label}</span>}
      </div>
      {steps.length > 0 && (
        <ol className="list-decimal ps-5 text-xs space-y-0.5 text-muted">
          {steps.map((s, i) => (
            <li key={i}>
              {typeof s === 'string' ? s : `${s.i ?? i + 1}. ${s.label || '—'}`}
              {typeof s === 'object' && s.ok === false && <span className="text-red-600"> — فشلت</span>}
              {typeof s === 'object' && s.note ? <span> — {s.note}</span> : null}
            </li>
          ))}
        </ol>
      )}
      {shots.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {shots.map((s, i) => {
            const url = typeof s === 'string' ? s : (s.url || s.image)
            if (!url) return null
            return (
              <a key={s.id ?? i} href={url} target="_blank" rel="noreferrer" title={`خطوة ${s.step_index ?? i + 1}`}>
                <img src={url} alt={`لقطة الشاشة — خطوة ${s.step_index ?? i + 1}`}
                     className="h-20 w-32 object-cover rounded border border-line" loading="lazy" />
              </a>
            )
          })}
        </div>
      )}
    </div>
  )
}

export default function DocumentDrawer({ documentId, onClose }) {
  const qc = useQueryClient()
  const [reason, setReason] = useState('')
  const [err, setErr] = useState('')
  const rootRef = useRef(null)
  const reasonRef = useRef(null)
  const q = useQuery({
    queryKey: ['rpa', 'document', documentId],
    queryFn: () => rpaApi.document(documentId).then(r => r.data),
  })
  const doc = q.data
  const lines = useMemo(() => asList(doc?.lines), [doc])
  const runs = useMemo(() => asList(doc?.runs), [doc])
  const needsPerson = doc?.status === 'needs_person'

  // opening a document: bring the drawer into view; a needs_person one puts the cursor in the reason box
  useEffect(() => {
    if (!doc) return
    if (needsPerson && reasonRef.current) reasonRef.current.focus({ preventScroll: true })
    rootRef.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [documentId, !!doc, needsPerson]) // eslint-disable-line react-hooks/exhaustive-deps -- once per opened document

  const resolve = useMutation({
    mutationFn: decision => rpaApi.resolve(documentId, decision, reason.trim()),
    onSuccess: () => {
      setReason(''); setErr('')
      qc.invalidateQueries({ queryKey: ['rpa'] })
    },
    onError: e => setErr(errText(e)),
  })

  return (
    <aside ref={rootRef} className="card p-4 space-y-4" aria-label="تفاصيل المستند">
      <div className="flex items-center gap-2">
        <h2 className="font-bold">مستند {doc?.reference || `#${documentId}`}</h2>
        {doc && <Badge map={DOC_STATUS} value={doc.status} />}
        {doc?.softech_docnumber ? <span className="text-xs text-muted">رقم SOFTECH: {doc.softech_docnumber}</span> : null}
        <button type="button" className="btn-ghost ms-auto text-sm" onClick={onClose}>إغلاق</button>
      </div>

      {q.isLoading && <div className="text-muted text-sm">جارٍ التحميل…</div>}
      {q.isError && <div className="text-red-600 text-sm">تعذّر تحميل المستند.</div>}

      {doc && doc.status === 'needs_person' && (
        <div data-tour="rpa-main-resolve" className="rounded-lg border border-red-500/30 bg-red-500/5 p-3 space-y-2">
          <div className="text-sm font-semibold">يحتاج مراجعة</div>
          {doc.needs_person_reason && <div className="text-sm">{doc.needs_person_reason}</div>}
          <label className="label" htmlFor="rpa-resolve-reason">سبب الحسم (مطلوب)</label>
          <input id="rpa-resolve-reason" ref={reasonRef} className="input-field w-full" value={reason} maxLength={250}
                 onChange={e => setReason(e.target.value)}
                 placeholder="مثال: راجعت SOFTECH ولا يوجد مستند محفوظ" />
          <div className="flex flex-wrap items-center gap-2" role="group" aria-label="قرار الحسم">
            {DECISIONS.map(d => (
              <button key={d.key} type="button" className={`${d.cls} text-sm`} title={d.hint}
                      disabled={!reason.trim() || resolve.isPending} onClick={() => resolve.mutate(d.key)}>
                {resolve.isPending && resolve.variables === d.key ? 'جارٍ الحفظ…' : d.label}
              </button>
            ))}
            {err && <span className="text-xs text-red-600">{err}</span>}
          </div>
          <div className="text-xs text-muted">
            {DECISIONS.map(d => `«${d.label}»: ${d.hint}`).join(' · ')}
          </div>
        </div>
      )}

      {doc && (
        <>
          <section className="space-y-2">
            <h3 className="text-sm font-semibold">الأسطر ({lines.length})</h3>
            <Lines lines={lines} />
          </section>
          <section className="space-y-2">
            <h3 className="text-sm font-semibold">التشغيلات ({runs.length})</h3>
            {runs.length === 0 && <div className="text-sm text-muted">لم يبدأ أي تشغيل بعد.</div>}
            {runs.map(r => <Run key={r.id} run={r} />)}
          </section>
        </>
      )}
    </aside>
  )
}
