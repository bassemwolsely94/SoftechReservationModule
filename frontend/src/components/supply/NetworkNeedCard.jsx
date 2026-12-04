/**
 * NetworkNeedCard.jsx — «احتياج الشبكة»: under every ISR fulfilment plan, the items that branches which
 * did NOT ask are short of (the network plan, apps/purchasing/network_plan.py), what each gets from the
 * other branches' excess then HQ, and the network's total buy.
 *
 * DISPLAY ONLY. `network` is plan.network from the backend; nothing here is computed except formatting
 * and the sort. An inline panel — no modal. Preview: nothing is sent anywhere.
 *
 * «إنشاء مقترحات للفروع المحتاجة» (optional): `onCreate` asks the backend, which decides everything
 * (permissions, what is skipped), to create HQ→branch supply-request proposals and draft branch transfers.
 * Nothing is sent before approval. The result is listed inline below the button.
 */
import { useState } from 'react'
import { Link } from 'react-router-dom'
import useBranchLabels from '../../hooks/useBranchLabels'
import { q, SortTh, useSort, txt, ROLE_LABELS, btnPrimary } from '../../pages/supply/supplyUi'

const SKIP_LABELS = { exists: 'مقترح بالفعل', excess_changed: 'الفائض تغيّر', no_lines: 'لا أسطر' }

function Stat({ label, value, tone = '', title }) {
  return (
    <div className="rounded border border-line bg-surface px-3 py-1.5" title={title}>
      <div className="text-[11px] text-content/60">{label}</div>
      <div className={`text-base font-semibold ${tone}`}>{value}</div>
    </div>
  )
}

export default function NetworkNeedCard({ network, onCreate, canCreate = false }) {
  const bl = useBranchLabels()
  const [open, setOpen] = useState(true)
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState(null)
  const [err, setErr] = useState('')
  const create = async () => {
    setBusy(true); setErr('')
    try {
      setResult(await onCreate())
    } catch (e) {
      setErr(e?.response?.data?.detail || 'تعذّر إنشاء المقترحات')
    } finally {
      setBusy(false)
    }
  }
  const t = network?.totals || {}
  // the backend sends only the items a branch that did not ask is short of; totals cover every item
  const items = network?.items || []
  const grid = useSort(items, {
    name: txt(it => it.name), need: it => it.need_unrequested, from_branches: it => it.from_branches,
    from_hq: it => it.from_hq, shortage: it => it.shortage, branches: it => (it.needy || []).length,
  })
  if (!network) return null
  return (
    <section data-tour="purchasing-supply-isr-network" className="rounded-lg border border-line">
      <header className="flex flex-wrap items-center gap-2 px-3 py-2 bg-surface-2">
        <button type="button" onClick={() => setOpen(o => !o)} className="text-sm font-semibold text-content">
          {open ? '▾' : '▸'} احتياج الشبكة
        </button>
        <span className="text-xs text-content/60">للمعاينة — لا يُرسل شيء</span>
      </header>
      {open && (
        <div className="p-3 space-y-3">
          <div className="flex flex-wrap gap-2">
            <Stat label="احتياج غير مطلوب" value={q(t.need_unrequested)}
              title="احتياج الفروع التي لم تطلب، عند شهور التغطية المستهدفة" />
            <Stat label="إجمالي الشراء (الشبكة) — قبل خصم أوامر الشراء المفتوحة" value={q(t.shortage)} tone="text-rose-700" />
            <Stat label="متبقي بالرئيسي" value={q(t.hq_left)} />
          </div>
          {canCreate && onCreate && Number(t.need_unrequested) > 0 && (
            <div className="flex flex-wrap items-center gap-2">
              <button type="button" data-tour="purchasing-supply-isrfill-needy" onClick={create} disabled={busy}
                title="ينشئ طلبات توريد مقترحة من الرئيسي وتحويلات مسودة من الفروع ذات الفائض — لا يُرسل شيء قبل الاعتماد"
                className={btnPrimary}>
                {busy ? 'جاري الإنشاء…' : 'إنشاء مقترحات للفروع المحتاجة'}
              </button>
              {err && <span className="text-sm text-rose-700">{err}</span>}
            </div>
          )}
          {result && <NeedyResult result={result} bl={bl} />}
          {items.length === 0
            ? <p className="text-sm text-content/60">لا يوجد احتياج غير مطلوب.</p>
            : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="text-content/70 text-xs">
                    <tr className="border-b border-line">
                      <SortTh k="name" {...grid} className="px-2 py-2 text-start font-medium">الصنف</SortTh>
                      <SortTh k="branches" {...grid} className="px-2 py-2 text-start font-medium">الفروع المحتاجة (الكمية)</SortTh>
                      <SortTh k="need" {...grid} className="px-2 py-2 font-medium">احتياج غير مطلوب</SortTh>
                      <SortTh k="from_branches" {...grid} className="px-2 py-2 font-medium">من الفروع</SortTh>
                      <SortTh k="from_hq" {...grid} className="px-2 py-2 font-medium">من الرئيسي</SortTh>
                      <SortTh k="shortage" {...grid} className="px-2 py-2 font-medium">إجمالي الشراء</SortTh>
                    </tr>
                  </thead>
                  <tbody>
                    {grid.sorted.map(it => (
                      <tr key={it.code} className="border-b border-line text-center">
                        <td className="px-2 py-1.5 text-start">
                          <span className="font-mono text-xs text-content/60 me-1">{it.code}</span>{it.name}
                        </td>
                        <td className="px-2 py-1.5 text-start text-xs">
                          {(it.needy || []).map(b => {
                            const r = it.rows?.[b] || {}
                            return (
                              <div key={b} title={`${ROLE_LABELS[r.role] || ''}`}>
                                {bl(b)}: <span className="font-semibold">{q(r.plan ?? r.need)}</span>
                              </div>
                            )
                          })}
                        </td>
                        <td className="px-2 py-1.5">{q(it.need_unrequested)}</td>
                        <td className="px-2 py-1.5">{q(it.from_branches)}</td>
                        <td className="px-2 py-1.5">{q(it.from_hq)}</td>
                        <td className={`px-2 py-1.5 font-semibold ${Number(it.shortage) > 0 ? 'text-rose-700' : 'text-emerald-700'}`}>
                          {Number(it.shortage) > 0 ? q(it.shortage) : '✓'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
        </div>
      )}
    </section>
  )
}

function NeedyResult({ result, bl }) {
  const isr = result.isr || []
  const transfers = result.transfers || []
  const skipped = result.skipped || []
  if (!isr.length && !transfers.length && !skipped.length) {
    return <p className="text-sm text-content/60">لم يُنشأ شيء.</p>
  }
  return (
    <div className="rounded border border-line bg-surface px-3 py-2 text-sm space-y-2">
      {isr.length > 0 && (
        <div>
          <div className="font-semibold">طلبات توريد من الرئيسي</div>
          <ul className="text-xs space-y-0.5">
            {isr.map(x => <li key={x.id}>#{x.id} (فرع {bl(x.branch)}، {q(x.line_count)} صنف)</li>)}
          </ul>
        </div>
      )}
      {transfers.length > 0 && (
        <div>
          <div className="font-semibold">تحويلات من الفروع</div>
          <ul className="text-xs space-y-0.5">
            {transfers.map(x => (
              <li key={x.id}>
                <Link to={`/transfers/${x.id}`} className="text-primary underline">{x.request_number}</Link>
                {' '}(من {bl(x.donor)} إلى {bl(x.branch)})
              </li>
            ))}
          </ul>
        </div>
      )}
      {skipped.length > 0 && (
        <div>
          <div className="font-semibold">تم تخطي</div>
          <ul className="text-xs space-y-0.5 text-content/70">
            {skipped.map((x, i) => (
              <li key={i}>
                فرع {bl(x.branch)}{x.donor ? ` (من ${bl(x.donor)})` : ''}:{' '}
                {x.reason === 'route_busy' ? (x.detail || 'المسار مشغول') : (SKIP_LABELS[x.reason] || x.reason)}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}
