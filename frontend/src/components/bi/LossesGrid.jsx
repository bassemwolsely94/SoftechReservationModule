/** «مجمل الربح بعد خسائر المخزون» — under the actuals grid (system view): the stock movements no profit figure
 *  contains (coupon / expense issues, count differences, write-offs, supplier returns), per month.
 *  Every figure and total comes ready from GET /api/bi/losses/; a month the server cannot trust is blank. */
import { useQuery } from '@tanstack/react-query'
import { biApi } from '../../api/client'
import { MONTHS_AR, ErrorLine, errText, money } from './shared'

export default function LossesGrid({ year, branch }) {
  const params = { year, ...(branch ? { branch } : {}) }
  const q = useQuery({ queryKey: ['bi', 'losses', params], queryFn: () => biApi.losses(params).then(r => r.data) })
  const d = q.data

  if (q.isError) return <ErrorLine>{errText(q.error, 'تعذّر تحميل خسائر المخزون')}</ErrorLine>
  if (!d) return null
  const books = d.book_months || []

  return (
    <section className="space-y-2" data-tour="bi-losses-grid">
      <h3 className="text-sm font-semibold text-gray-700">مجمل الربح بعد خسائر المخزون</h3>
      {d.shown_months.length === 0 ? (
        <div className="text-sm text-gray-500">
          {d.company_level_branch
            ? 'أرقام المركز الرئيسي محفوظة على مستوى الشركة — اختر «كل الشركة».'
            : 'لا توجد أشهر محسوبة لهذه السنة.'}
        </div>
      ) : (
        <div className="overflow-x-auto bg-white rounded-xl border border-gray-200">
          <table className="min-w-full text-sm">
            <thead className="bg-gray-50 text-gray-600">
              <tr>
                <th className="text-start px-3 py-2 sticky start-0 bg-gray-50">البند</th>
                {d.months.map(m => <th key={m} className="px-3 py-2 text-end whitespace-nowrap">{MONTHS_AR[m - 1]}</th>)}
                <th className="px-3 py-2 text-end">الإجمالي</th>
              </tr>
            </thead>
            <tbody>
              {d.rows.map(r => (
                <tr key={r.code} className={`border-t border-gray-100 ${r.is_total ? 'font-bold bg-gray-50' : ''}`}>
                  <td className="px-3 py-1.5 sticky start-0 bg-inherit whitespace-nowrap">{r.label}</td>
                  {r.values.map((v, i) => <td key={i} className="px-3 py-1.5 text-end tabular-nums">{money(v)}</td>)}
                  <td className="px-3 py-1.5 text-end tabular-nums">{money(r.total)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="text-xs text-gray-500 space-y-1">
        {d.through && <p>السالب خسارة والموجب مكسب. الإجمالي للأشهر المعروضة فقط، محسوب حتى {d.through}. لا يغيّر أي رقم في الجدول فوق.</p>}
        {d.expired_on_books !== null && (
          <p>منتهي الصلاحية ولسه على الدفاتر: {money(d.expired_on_books)} ({MONTHS_AR[d.expired_month - 1]}) — رصيد بحد أدنى، غير مخصوم.</p>
        )}
        {books.length > 0 && (
          <p>أشهر مقفلة من الدفاتر ({books.map(m => MONTHS_AR[m - 1]).join('، ')}): تكلفتها تشمل هذه الخسائر بالفعل، فلا تُخصم مرة ثانية.</p>
        )}
      </div>
    </section>
  )
}
