/** «الرصيد الافتتاحي» — the plan's opening balance sheet: the lines the server lists, each tagged رسمي / مدخل, and the
 *  balance line (the server's totals and difference) in red until the sheet balances. Nothing is added up here. */
import { InlineInput, Badge, money } from './shared'

const SIDES = [['asset', 'الأصول'], ['liability', 'الخصوم'], ['equity', 'الملكية']]
const SOURCE_AR = { official: 'رسمي', entered: 'مدخل' }

export default function PlanOpening({ plan, editable, onSave }) {
  const st = plan.opening_status
  return (
    <section className="space-y-2" data-tour="bi-plan-opening">
      <h3 className="text-base font-semibold text-gray-800">الرصيد الافتتاحي</h3>
      <div className="grid md:grid-cols-3 gap-3">
        {SIDES.map(([side, title]) => (
          <div key={side} className="bg-white rounded-xl border border-gray-200 p-3">
            <div className="text-sm font-semibold text-gray-700 mb-1">{title}</div>
            <table className="w-full text-sm"><tbody>
              {plan.opening.filter(l => l.side === side).map(l => (
                <tr key={l.code} className="border-t border-gray-100">
                  <td className="py-1 pe-2">{l.label_ar}
                    {l.source && <span className="ms-1"><Badge tone={l.source === 'official' ? 'green' : 'amber'}>{SOURCE_AR[l.source] || l.source}</Badge></span>}
                  </td>
                  <td className="py-1 w-36">
                    {editable
                      ? <InlineInput type="number" value={l.amount ?? ''} placeholder="—" className="text-end"
                          onSave={(v) => onSave(l.code, String(v).trim() === '' ? null : v)} />
                      : <span className="tabular-nums">{money(l.amount)}</span>}
                  </td>
                </tr>
              ))}
            </tbody></table>
          </div>
        ))}
      </div>
      {st && (
        <div className={`rounded-lg px-3 py-2 text-sm flex flex-wrap gap-x-6 gap-y-1 ${st.balanced ? 'bg-green-50 text-green-800' : 'bg-red-50 text-red-700'}`} role="status">
          <span>الأصول: <b className="tabular-nums">{money(st.assets)}</b></span>
          <span>الخصوم: <b className="tabular-nums">{money(st.liabilities)}</b></span>
          <span>الملكية: <b className="tabular-nums">{money(st.equity)}</b></span>
          <span>الفرق: <b className="tabular-nums">{money(st.difference)}</b></span>
          <span>{st.balanced ? 'الميزانية متوازنة' : st.missing?.length ? `غير متوازنة — بنود ناقصة (${st.missing.length})` : 'غير متوازنة'}</span>
        </div>
      )}
    </section>
  )
}
