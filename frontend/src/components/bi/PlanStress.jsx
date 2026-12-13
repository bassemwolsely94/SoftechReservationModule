/** «اختبارات الضغط» — low / base / high side by side, the two editable shift rows under them, then the sweep and the
 *  grid (each loaded only on request). The server runs the engine and decides everything; this only shows numbers.
 *  Shifts are editable only while the server says so (`editable`). Nothing is stored by a stress test. */
import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { biApi } from '../../api/client'
import { ErrorLine, errText, money, monthLabel } from './shared'
import PlanSweep from './PlanSweep'
import PlanGrid from './PlanGrid'

const SCENARIO_LABELS = { low: 'منخفض', base: 'أساسي', high: 'مرتفع' }
const RATIO_LABELS = { dscr: 'DSCR', debt_ebitda: 'دين / EBITDA', utilisation: 'نسبة الاستخدام' }
const UNIT_LABELS = { days: 'يوم', pct: '%', points: 'نقطة' }
const NOT_CHECKED = 'التعهدات غير مفحوصة — شغّل الخطة من جديد'

function valueMonth(m, digits) {
  if (!m) return '—'
  return <><b className="tabular-nums">{digits ? Number(m.value).toFixed(digits) : money(m.value)}</b> <span className="text-xs text-gray-500">{monthLabel(m.month)}</span></>
}

function covenantCell(b) {
  if (!b.covenants_checked) return <span className="text-gray-500">{NOT_CHECKED}</span>
  const c = b.covenant
  if (!c) return '—'
  return <span className="text-red-700">{monthLabel(c.month)} · {c.facility} · {RATIO_LABELS[c.ratio] || c.ratio} {money(c.value)} (الحد {money(c.limit)})</span>
}

function ScenarioTable({ rows, years }) {
  const th = 'px-3 py-2 text-start font-semibold'
  const td = 'px-3 py-2 border-t border-gray-100 align-top'
  return (
    <div className="overflow-x-auto bg-white rounded-xl border border-gray-200">
      <table className="w-full text-sm">
        <thead className="bg-gray-50 text-gray-600"><tr><th className={th}>البند</th>
          {rows.map(r => <th key={r.scenario} className={th}>{SCENARIO_LABELS[r.scenario]}</th>)}</tr></thead>
        <tbody>
          {years.map(y => (
            <tr key={y}><td className={td}>صافي الربح {y}</td>
              {rows.map(r => <td key={r.scenario} className={`${td} tabular-nums`}>{money(r.years[y]?.net_profit)}</td>)}</tr>
          ))}
          <tr><td className={td}>النقدية الختامية</td>{rows.map(r => <td key={r.scenario} className={`${td} tabular-nums`}>{money(r.metrics.closing_cash)}</td>)}</tr>
          <tr><td className={td}>أدنى نقدية</td>{rows.map(r => <td key={r.scenario} className={td}>{valueMonth(r.metrics.min_cash)}</td>)}</tr>
          <tr><td className={td}>أدنى DSCR</td>{rows.map(r => <td key={r.scenario} className={td}>{valueMonth(r.metrics.min_dscr, 2)}</td>)}</tr>
          <tr><td className={td}>أول شهر بلا تغطية (EBITDA ≤ 0)</td>{rows.map(r => <td key={r.scenario} className={td}>{r.metrics.no_cover_month ? <span className="text-red-700">{monthLabel(r.metrics.no_cover_month)}</span> : '—'}</td>)}</tr>
          <tr><td className={td}>أول شهر نقدية سالبة</td>{rows.map(r => <td key={r.scenario} className={td}>{r.breaks.cash ? <span className="text-red-700">{monthLabel(r.breaks.cash)}</span> : '—'}</td>)}</tr>
          <tr><td className={td}>أول إخلال بتعهد</td>{rows.map(r => <td key={r.scenario} className={td}>{covenantCell(r.breaks)}</td>)}</tr>
        </tbody>
      </table>
    </div>
  )
}

function ShiftRow({ id, scenario, values, keys, editable, onSaved }) {
  const [draft, setDraft] = useState({})
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const shown = (k) => draft[k] ?? values[k] ?? '0'
  const save = async () => {
    setErr(''); setBusy(true)
    try {
      await biApi.savePlanShifts(id, { scenario, values: Object.fromEntries(keys.map(k => [k.key, shown(k.key)])) })
      setDraft({}); await onSaved()
    } catch (e) { setErr(errText(e)) } finally { setBusy(false) }
  }
  return (
    <div className="space-y-1">
      <div className="flex flex-wrap items-end gap-2">
        <span className="text-sm font-medium text-gray-700 w-16">{SCENARIO_LABELS[scenario]}</span>
        {keys.map(k => (
          <label key={k.key} className="text-xs text-gray-500">{k.label} ({UNIT_LABELS[k.unit] || ''})
            <input type="number" step="any" value={shown(k.key)} disabled={!editable || busy} onChange={e => setDraft(d => ({ ...d, [k.key]: e.target.value }))}
              className="block w-20 border border-gray-300 rounded px-2 py-1 text-sm bg-white disabled:bg-gray-50 tabular-nums" /></label>
        ))}
        {editable && <button disabled={busy} onClick={save} className="px-3 py-1.5 text-sm rounded-lg bg-brand-600 text-white disabled:opacity-40">حفظ</button>}
      </div>
      <ErrorLine>{err}</ErrorLine>
    </div>
  )
}

export default function PlanStress({ id }) {
  const qc = useQueryClient()
  const sc = useQuery({ queryKey: ['bi', 'plan-stress', id, 'scenarios'], retry: false, queryFn: () => biApi.planStressScenarios(id).then(r => r.data) })
  const sh = useQuery({ queryKey: ['bi', 'plan-stress', id, 'shifts'], retry: false, queryFn: () => biApi.planShifts(id).then(r => r.data) })
  const keys = sh.data?.keys || []
  // a shift save changes only the scenarios (sweep and grid use no shifts); a plan run refreshes all, in PlanEditor
  const refresh = () => qc.invalidateQueries({ queryKey: ['bi', 'plan-stress', id, 'scenarios'] })
  const data = sc.data
  const years = data ? Object.keys(data.rows[0]?.years || {}) : []
  const notes = data ? [...new Set(data.rows.flatMap(r => r.notes || []))] : []

  return (
    <section className="space-y-3" data-tour="bi-plan-stress">
      <h3 className="text-base font-semibold text-gray-800">اختبارات الضغط</h3>
      {data && !data.is_current && <div className="text-sm text-amber-800 bg-amber-50 rounded-lg px-3 py-2">تغيّرت المدخلات — شغّل الخطة لتحديث النتائج</div>}
      {sc.isLoading && <div className="text-sm text-gray-500">جارٍ التحميل…</div>}
      {sc.isError && <ErrorLine>{errText(sc.error, 'تعذّر تحميل اختبارات الضغط')}</ErrorLine>}
      {data && (
        <>
          <h4 className="text-sm font-semibold text-gray-700">منخفض / أساسي / مرتفع</h4>
          <ScenarioTable rows={data.rows} years={years} />
          {notes.length > 0 && <ul className="list-disc ps-5 text-sm text-gray-600">{notes.map(n => <li key={n}>{n}</li>)}</ul>}
        </>
      )}
      {sh.isError && <ErrorLine>{errText(sh.error, 'تعذّر تحميل الإزاحات')}</ErrorLine>}
      {sh.data && (
        <div className="space-y-2">
          <div className="text-sm font-semibold text-gray-700">إزاحات المنخفض والمرتفع</div>
          {!sh.data.editable && <div className="text-xs text-gray-500">للقراءة فقط — الخطة ليست مسودة.</div>}
          {['low', 'high'].map(s => (
            <ShiftRow key={`${s}-${JSON.stringify(sh.data[s])}`} id={id} scenario={s} values={sh.data[s]} keys={keys} editable={sh.data.editable} onSaved={refresh} />
          ))}
        </div>
      )}
      {data && keys.length > 0 && (
        <>
          <PlanSweep id={id} keys={keys} metrics={data.metrics_available} />
          <PlanGrid id={id} keys={keys} metrics={data.metrics_available} />
        </>
      )}
    </section>
  )
}
