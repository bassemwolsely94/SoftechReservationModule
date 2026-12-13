/** The results of a plan: the current problems first (blocking ones in red), then the year tabs and, for the chosen
 *  year, the income statement (with a branch picker), cash flow, short balance sheet and bank ratios by month, a
 *  break-even line per year, the defaults used and the notes. The cash and balance blocks can be locked by the engine;
 *  a calm box then says why. A 404 on the results means "no run yet" — a normal state, not an error. */
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { biApi } from '../../api/client'
import { ErrorLine, errText, money } from './shared'
import { IncomeTable, SeriesTable, RatiosTable, CASH_FLOW_ROWS, BALANCE_ROWS } from './PlanTables'

function Problems({ problems }) {
  if (!problems.length) return null
  return (
    <div className="space-y-1">
      {problems.map((p, i) => (
        <div key={`${p.code}-${i}`} role={p.level === 'blocks_all' ? 'alert' : 'status'}
          className={`text-sm rounded-lg px-3 py-2 ${p.level === 'blocks_all' ? 'bg-red-50 text-red-700' : 'bg-amber-50 text-amber-800'}`}>{p.text}</div>
      ))}
    </div>
  )
}

function LockedBox({ title }) {
  return (
    <div className="bg-gray-50 border border-gray-200 rounded-xl px-4 py-3 text-sm text-gray-600">
      <div className="font-semibold text-gray-700">{title}</div>
      <div>مقفل حتى تكتمل الميزانية الافتتاحية والأيام — راجع الملاحظات أعلى النتائج</div>
    </div>
  )
}

export default function PlanResults({ id, meta, problems, hasRun }) {
  const [year, setYear] = useState(null)
  const [unit, setUnit] = useState('total')
  const q = useQuery({
    queryKey: ['bi', 'plan-results', id], retry: false, enabled: hasRun,   // no run yet = no request, so no 404
    queryFn: () => biApi.planResults(id).then(r => r.data).catch(e => { if (e?.response?.status === 404) return null; throw e }),
  })
  const run = q.data
  const res = run?.results
  const yearKeys = res ? Object.keys(res.years) : []
  const y = yearKeys.includes(year) ? year : yearKeys[0]
  const idx = res ? res.months.map((m, i) => (String(m[0]) === y ? i : -1)).filter(i => i >= 0) : []
  const unitName = (k) => k === 'total' ? 'الإجمالي' : k === 'company' ? 'مستوى الشركة'
    : k.startsWith('new:') ? (res?.unit_labels?.[k] || `فرع جديد ${Number(k.slice(4)) + 1}`) : (meta.branches.find(b => String(b.id) === k)?.name || `فرع ${k}`)
  const units = res ? ['total', 'company', ...Object.keys(res.pl.branches)] : []
  const block = res ? (unit === 'total' ? res.pl.total : unit === 'company' ? res.pl.company : res.pl.branches[unit]) : null

  return (
    <section className="space-y-3" data-tour="bi-plan-results">
      <h3 className="text-base font-semibold text-gray-800">النتائج</h3>
      <Problems problems={problems} />
      {q.isLoading && <div className="text-sm text-gray-500">جارٍ التحميل…</div>}
      {q.isError && <ErrorLine>{errText(q.error, 'تعذّر تحميل النتائج')}</ErrorLine>}
      {!hasRun && <div className="text-sm text-gray-500">لم تُشغَّل هذه الخطة بعد — اضغط «تشغيل».</div>}
      {run && !run.is_current && <div className="text-sm text-amber-800 bg-amber-50 rounded-lg px-3 py-2">تغيّرت المدخلات — شغّل الخطة لتحديث النتائج</div>}
      {res && (
        <>
          <div className="text-xs text-gray-500">آخر تشغيل: {new Date(run.ran_at).toLocaleString('ar-EG', { dateStyle: 'short', timeStyle: 'short', numberingSystem: 'latn' })}{run.ran_by ? ` — ${run.ran_by}` : ''}</div>
          <div data-tour="bi-plan-years" className="flex flex-wrap gap-1">
            {yearKeys.map(k => (
              <button key={k} onClick={() => setYear(k)}
                className={`px-3 py-1 text-sm rounded-lg ${k === y ? 'bg-brand-600 text-white' : 'text-gray-600 hover:bg-gray-100'}`}>
                {k}{res.partial_years.includes(k) ? ' (جزئية)' : ''}</button>
            ))}
          </div>
          <label className="flex items-center gap-2 text-sm text-gray-600">قائمة الدخل لـ
            <select value={unit} onChange={e => setUnit(e.target.value)} className="border border-gray-300 rounded-lg px-2 py-1.5 text-sm bg-white">
              {units.map(k => <option key={k} value={k}>{unitName(k)}</option>)}</select></label>
          <IncomeTable block={block} months={res.months} idx={idx} yearTotals={unit === 'total' ? res.years[y] : null} />
          {res.cash_flow ? <SeriesTable title="التدفق النقدي" rows={CASH_FLOW_ROWS} block={res.cash_flow} months={res.months} idx={idx}
            hint="(−) يُطرح من النقدية · (+) يُضاف إليها" />
            : <LockedBox title="التدفق النقدي" />}
          {res.balance ? <SeriesTable title="الميزانية المختصرة" rows={BALANCE_ROWS} block={res.balance} months={res.months} idx={idx} />
            : <LockedBox title="الميزانية المختصرة" />}
          {res.ratios ? <RatiosTable ratios={res.ratios} months={res.months} idx={idx} />
            : <LockedBox title="النسب البنكية" />}
          <div className="bg-white rounded-xl border border-gray-200 px-3 py-2 text-sm space-y-1">
            {Object.entries(res.break_even).map(([k, v]) => (
              <div key={k}>نقطة التعادل {k}: {v === null ? <span className="text-gray-400">غير متاحة (لا مبيعات أو لا مجمل ربح)</span>
                : <b className="tabular-nums">{money(v)}</b>}</div>
            ))}
          </div>
          {res.defaults_used.length > 0 && (
            <div className="text-sm text-gray-600">
              <div className="font-semibold text-gray-700">افتراضات لم تُكتب فاستُخدمت القيمة الافتراضية</div>
              <ul className="list-disc ps-5">{res.defaults_used.map(d => <li key={`${d.key}-${d.line}`}>{d.text}{d.line_label ? ` (${d.line_label})` : ''}</li>)}</ul>
            </div>
          )}
          {(res.notes || []).length > 0 && (
            <div className="text-sm text-gray-600">
              <div className="font-semibold text-gray-700">ملاحظات</div>
              <ul className="list-disc ps-5">{res.notes.map(n => <li key={n}>{n}</li>)}</ul>
            </div>
          )}
        </>
      )}
    </section>
  )
}
