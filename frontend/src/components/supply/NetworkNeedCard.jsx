/**
 * NetworkNeedCard.jsx — «احتياج الشبكة»: under every ISR fulfilment plan, the items that branches which
 * did NOT ask are short of (the network plan, apps/purchasing/network_plan.py), what each gets from the
 * other branches' excess then HQ, and the network's total buy.
 *
 * DISPLAY ONLY. `network` is plan.network from the backend; nothing here is computed except formatting
 * and the sort. An inline panel — no modal. Preview: nothing is sent anywhere.
 */
import { useState } from 'react'
import useBranchLabels from '../../hooks/useBranchLabels'
import { q, SortTh, useSort, txt } from '../../pages/supply/supplyUi'

const ROLE_LABELS = { requester: 'طالب', needy: 'محتاج', donor: 'مانح', none: '—', excluded: 'رصيد غير متاح — مستبعد' }

function Stat({ label, value, tone = '', title }) {
  return (
    <div className="rounded border border-line bg-surface px-3 py-1.5" title={title}>
      <div className="text-[11px] text-content/60">{label}</div>
      <div className={`text-base font-semibold ${tone}`}>{value}</div>
    </div>
  )
}

export default function NetworkNeedCard({ network }) {
  const bl = useBranchLabels()
  const [open, setOpen] = useState(true)
  const t = network?.totals || {}
  // only items with need from branches that did not ask (the table's point); the backend sends all
  const items = (network?.items || []).filter(it => Number(it.need_unrequested) > 0)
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
