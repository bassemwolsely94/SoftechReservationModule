/** The selected plan: header (name, status, version, run / approve / revise / lock), the opening balance sheet,
 *  the assumptions, the events, then the results. Every write goes through one queue (one in flight, then a
 *  refetch), as FacilityPanel does. A plan that is not a draft shows every input read-only. The server refuses
 *  anyway; no rule lives here. */
import { useCallback, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { biApi } from '../../api/client'
import useBiAccess from '../../hooks/useBiAccess'
import { Badge, ErrorLine, errText } from './shared'
import PlanOpening from './PlanOpening'
import PlanAssumptions from './PlanAssumptions'
import PlanEvents from './PlanEvents'
import PlanResults from './PlanResults'
import PlanStress from './PlanStress'

const STATUS_TONE = { draft: 'amber', approved: 'green', locked: 'gray' }

/** The calendar years a plan's months fall in (the first plan month is the one after the base month). */
function planYears(plan) {
  const first = plan.base_year * 12 + plan.base_month
  const last = first + plan.horizon_months - 1
  const out = []
  for (let y = Math.floor(first / 12); y <= Math.floor(last / 12); y += 1) out.push(y)
  return out
}

export default function PlanEditor({ id, meta, onOpenPlan }) {
  const qc = useQueryClient()
  const access = useBiAccess()
  const chain = useRef(Promise.resolve())
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [runProblems, setRunProblems] = useState(null)
  const [confirmDelete, setConfirmDelete] = useState(false)

  const q = useQuery({ queryKey: ['bi', 'plan', id], queryFn: () => biApi.plan(id).then(r => r.data) })
  const plan = q.data

  const refetch = useCallback(async () => {
    setRunProblems(null)
    await Promise.all([qc.invalidateQueries({ queryKey: ['bi', 'plan', id] }), qc.invalidateQueries({ queryKey: ['bi', 'plan-results', id] }), qc.invalidateQueries({ queryKey: ['bi', 'plan-stress', id, 'scenarios'] }), qc.invalidateQueries({ queryKey: ['bi', 'plan-stress', id, 'shifts'] }),
      qc.invalidateQueries({ queryKey: ['bi', 'plans'] })])
  }, [qc, id])
  // one write in flight at a time, then a refetch; a refusal goes back to the caller (the cell shows it)
  const mutate = useCallback((fn) => {
    const p = chain.current.catch(() => {}).then(async () => { await fn(); await refetch() })
    chain.current = p
    return p
  }, [refetch])

  if (q.isLoading) return <div className="text-sm text-gray-500">جارٍ التحميل…</div>
  if (q.isError) return <ErrorLine>{errText(q.error, 'تعذّر تحميل الخطة')}</ErrorLine>

  const editable = plan.status === 'draft'
  const years = planYears(plan)

  const action = async (fn, after) => {
    setErr(''); setBusy(true)
    try { const res = await fn(); await after?.(res) } catch (e) { setErr(errText(e)) }
    finally { setBusy(false) }
  }
  const run = () => action(() => biApi.runPlan(id), async (res) => { await refetch(); await qc.invalidateQueries({ queryKey: ['bi', 'plan-stress', id] }); setRunProblems(res.data.problems) })
  const approve = () => action(() => biApi.approvePlan(id), refetch)
  const lock = () => action(() => biApi.lockPlan(id), refetch)
  const revise = () => action(() => biApi.revisePlan(id), async (res) => { await qc.invalidateQueries({ queryKey: ['bi', 'plans'] }); onOpenPlan(res.data.id) })
  const remove = () => action(() => biApi.deletePlan(id), async () => { await qc.invalidateQueries({ queryKey: ['bi', 'plans'] }); onOpenPlan(null) })
  const btn = 'px-4 py-1.5 text-sm rounded-lg disabled:opacity-40'

  return (
    <div className="space-y-6 border-t border-gray-200 pt-5">
      <section className="space-y-2">
        <div className="flex flex-wrap items-center gap-3">
          <h2 className="text-lg font-bold text-gray-900">{plan.name}</h2>
          <Badge tone={STATUS_TONE[plan.status]}>{plan.status_label}</Badge>
          <span className="text-sm text-gray-500">النسخة {plan.version}</span>
          <span className="text-sm text-gray-500">{plan.kind_label}</span>
          <div className="ms-auto flex flex-wrap gap-2">
            {editable && <button data-tour="bi-plan-run" disabled={busy} onClick={run} className={`${btn} bg-brand-600 text-white`}>تشغيل</button>}
            {plan.can_approve && <button disabled={busy} onClick={approve} className={`${btn} bg-green-600 text-white`}>اعتماد</button>}
            {editable && !confirmDelete && <button disabled={busy} onClick={() => setConfirmDelete(true)} className={`${btn} border border-red-200 text-red-700`}>حذف</button>}
            {editable && confirmDelete && (
              <>
                <button disabled={busy} onClick={remove} className={`${btn} bg-red-600 text-white`}>تأكيد الحذف</button>
                <button disabled={busy} onClick={() => setConfirmDelete(false)} className={`${btn} text-gray-500`}>تراجع</button>
              </>
            )}
            {plan.status === 'approved' && <button disabled={busy} onClick={revise} className={`${btn} border border-gray-300`}>نسخة معدلة</button>}
            {plan.status === 'approved' && access.data?.can_manage_grants && <button disabled={busy} onClick={lock} className={`${btn} border border-gray-300`}>قفل</button>}
          </div>
        </div>
        {plan.note && <div className="text-sm text-gray-600">{plan.note}</div>}
        {!editable && <div className="text-sm text-amber-700 bg-amber-50 rounded-lg px-3 py-2">
          الخطة {plan.status_label} — المدخلات للقراءة فقط. لتعديلها أنشئ «نسخة معدلة».</div>}
        <ErrorLine>{err}</ErrorLine>
      </section>
      <PlanOpening plan={plan} editable={editable} onSave={(code, amount) => mutate(() => biApi.saveOpening(id, code, amount))} />
      <PlanAssumptions plan={plan} meta={meta} years={years} editable={editable}
        onSave={(body) => mutate(() => biApi.saveAssumption(id, body))} onDelete={(aid) => mutate(() => biApi.deleteAssumption(id, aid))} />
      <PlanEvents plan={plan} meta={meta} years={years} editable={editable}
        onSave={(body) => mutate(() => biApi.saveEvent(id, body))} onDelete={(eid) => mutate(() => biApi.deleteEvent(id, eid))} />
      <PlanResults id={id} meta={meta} problems={runProblems || plan.problems || []} hasRun={!!plan.last_run_at} />
      {plan.last_run_at && <PlanStress id={id} />}
    </div>
  )
}
