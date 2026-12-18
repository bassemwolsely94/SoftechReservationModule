/**
 * «بائع غير محدد» tab of /crews: per branch, the share of sales recorded on a generic or cashier-station
 * account instead of the real seller; below, the biggest selling accounts. With crews edit, a «حساب عام»
 * tick per code adds / removes it from the generic rule (PUT config, then refetch). A code that is generic
 * because of its SOFTECH group shows ticked and locked. Lowering the share is an operations matter.
 */
import { Fragment, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { crewsApi } from '../../api/client'
import useSortableRows from '../../hooks/useSortableRows'
import useGridKeyboard from '../../hooks/useGridKeyboard'
import SortTh from '../../components/SortTh'
import useColumnOrder from '../../hooks/useColumnOrder'
import ColumnOrderReset from '../../components/ColumnOrderReset'
import { INPUT, TD, TH, errText, fmtInt, fmtMoney, fmtShare, monthStartIso, todayIso } from './util'

const getKey = s => s.code
const sellerValue = (s, k) => (k === 'display' ? (s.name || s.code) : s[k])

// ── Movable columns (grid wave 2): drag a header / Alt+←→; saved per user, «استعادة الترتيب» resets ──
const heads = (co, hp) => co.ordered.map(c => (
  <SortTh key={c.key} {...hp(c.key, c.type)} className={TH} colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>))
const cells = (co, row) => co.ordered.map(c => <Fragment key={c.key}>{c.cell(row)}</Fragment>)

const BRANCH_COLS = [
  { key: 'label', label: 'الفرع', type: 'text', cell: b => <td className={TD}>{b.label}</td> },
  { key: 'invoices', label: 'الفواتير', type: 'number', cell: b => <td className={`${TD} tabular-nums`}>{fmtInt(b.invoices)}</td> },
  { key: 'amount', label: 'المبلغ', type: 'number', cell: b => <td className={`${TD} tabular-nums`}>{fmtMoney(b.amount)}</td> },
  { key: 'unattributed_amount', label: 'بلا بائع محدد', type: 'number', cell: b => <td className={`${TD} tabular-nums`}>{fmtMoney(b.unattributed_amount)}</td> },
  { key: 'share', label: 'النسبة', type: 'number', cell: b => <td className={`${TD} tabular-nums font-semibold`}>{fmtShare(b.share)}</td> },
]

export default function UnattributedSales({ canEdit }) {
  const qc = useQueryClient()
  const [start, setStart] = useState(monthStartIso())
  const [end, setEnd] = useState(todayIso())
  const q = useQuery({
    queryKey: ['crews', 'unattributed', start, end],
    queryFn: () => crewsApi.unattributed({ start, end }).then(r => r.data),
    enabled: !!start && !!end,
  })
  const cfg = useQuery({ queryKey: ['crews', 'generic-config'], queryFn: () => crewsApi.genericConfig().then(r => r.data) })
  const rule = cfg.data?.rule || q.data?.rule || { groups: [], usercodes: [] }
  const groupNames = Object.fromEntries((cfg.data?.groups || []).map(g => [String(g.code), g.name]))
  const viaGroup = s => (rule.groups || []).map(String).includes(String(s.group ?? ''))
  const blank = s => !String(s.code || '').trim()          // a sale with no seller code is always unknown

  const branches = useSortableRows(q.data?.branches || [], { persistKey: 'crews-unattributed-branches' })
  const sellers = useSortableRows(q.data?.sellers || [], { persistKey: 'crews-unattributed-sellers', getValue: sellerValue })

  const setGeneric = useMutation({
    mutationFn: ({ code, on }) => {
      const codes = (rule.usercodes || []).map(String).filter(c => c !== String(code))
      return crewsApi.setGeneric({ groups: rule.groups || [], usercodes: on ? [...codes, String(code)] : codes })
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['crews'] }),
  })
  const canToggle = s => canEdit && !blank(s) && !viaGroup(s) && !setGeneric.isPending && !!cfg.data
  const toggle = s => { if (canToggle(s)) setGeneric.mutate({ code: s.code, on: !s.generic }) }
  const kb = useGridKeyboard({ rows: sellers.sorted, getKey, onToggle: canEdit ? toggle : undefined })
  const bco = useColumnOrder('crews.unattributed.branches', BRANCH_COLS)
  const SELLER_COLS = [
    { key: 'code', label: 'الكود', type: 'text', cell: s => <td className={`${TD} tabular-nums`} dir="ltr">{s.code || '—'}</td> },
    { key: 'display', label: 'الاسم', type: 'text', cell: s => <td className={TD}>{s.name || s.code || '—'}</td> },
    { key: 'group_name', label: 'المجموعة', type: 'text', cell: s => <td className={`${TD} text-xs`}>{s.group_name || s.group || '—'}</td> },
    { key: 'invoices', label: 'الفواتير', type: 'number', cell: s => <td className={`${TD} tabular-nums`}>{fmtInt(s.invoices)}</td> },
    { key: 'amount', label: 'المبلغ', type: 'number', cell: s => <td className={`${TD} tabular-nums`}>{fmtMoney(s.amount)}</td> },
    { key: 'generic', label: 'حساب عام', type: 'text', cell: s => (
      <td className={TD}>
        <label className="flex items-center gap-1 text-xs" title={viaGroup(s) ? 'عام بسبب مجموعته في SOFTECH' : undefined}>
          <input type="checkbox" checked={!!s.generic} disabled={!canToggle(s)} onChange={() => toggle(s)} />
          {blank(s) ? <span className="text-gray-500">بلا كود</span> : viaGroup(s) && <span className="text-gray-500">بالمجموعة</span>}
        </label>
      </td>) },
  ]
  const sco = useColumnOrder('crews.unattributed.sellers', SELLER_COLS)

  return (
    <div className="space-y-4">
      <p className="text-xs text-gray-500">
        المبيعات المسجلة على حساب عام أو حساب جهاز كاشير بدل البائع الحقيقي. خفض النسبة أمر تشغيلي: أن يبيع كل شخص بحسابه.
      </p>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="text-gray-600">من</span>
        <input type="date" className={INPUT} value={start} max={end} onChange={e => setStart(e.target.value)} />
        <span className="text-gray-600">إلى</span>
        <input type="date" className={INPUT} value={end} min={start} onChange={e => setEnd(e.target.value)} />
      </div>
      {q.isLoading && <p className="text-sm text-gray-500">جارٍ التحميل…</p>}
      {q.isError && <p className="text-sm text-red-600">{errText(q.error)}</p>}

      <ColumnOrderReset isCustom={bco.isCustom} reset={bco.reset} />
      <section className="card p-0 overflow-x-auto" data-tour="crews-unattributed-branches">
        <table className="w-full">
          <thead className="bg-gray-50"><tr>
            {heads(bco, branches.headerProps)}
          </tr></thead>
          <tbody className="divide-y divide-gray-100">
            {branches.sorted.map(b => (
              <tr key={b.branch_id}>
                {cells(bco, b)}
              </tr>
            ))}
            {q.data && branches.sorted.length === 0 && <tr><td colSpan={bco.ordered.length} className={`${TD} text-gray-500`}>لا مبيعات في الفترة.</td></tr>}
          </tbody>
        </table>
      </section>

      <section className="space-y-1">
        <h3 className="text-sm font-bold text-gray-800">حسابات البيع (الأكبر بالمبلغ) <ColumnOrderReset isCustom={sco.isCustom} reset={sco.reset} className="ms-2 font-normal" /></h3>
        {(rule.groups || []).length > 0 && (
          <p className="text-xs text-gray-500">
            مجموعات SOFTECH المحسوبة حسابًا عامًا: {rule.groups.map(g => groupNames[String(g)] ? `${g} · ${groupNames[String(g)]}` : g).join('، ')}
          </p>
        )}
        {setGeneric.isError && <p className="text-xs text-red-600">{errText(setGeneric.error)}</p>}
        <div {...kb.containerProps} className={`card p-0 overflow-x-auto ${kb.containerProps.className}`} data-tour="crews-unattributed-sellers">
          <table className="w-full">
            <thead className="bg-gray-50"><tr>
              {heads(sco, sellers.headerProps)}
            </tr></thead>
            <tbody className="divide-y divide-gray-100">
              {sellers.sorted.map(s => (
                <tr key={s.code} {...kb.rowProps(s)}>
                  {cells(sco, s)}
                </tr>
              ))}
              {q.data && sellers.sorted.length === 0 && <tr><td colSpan={sco.ordered.length} className={`${TD} text-gray-500`}>لا حسابات بيع في الفترة.</td></tr>}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}
