/**
 * RiderLeavePage — «إجازاتي» inside the rider shell (/rider/leave, owner 2026-12-14).
 * A rider files and cancels their OWN leave requests from the phone. Same APIs as the HR screen
 * (/api/hr/leave-*), opened for the rider zone in apps/access/policy.py RIDER_PATHS; the server keeps
 * the hr view / create grants and lists only the rider's own requests.
 */
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { hrApi } from '../api/client'
import useAuthStore from '../store/authStore'
import { DateField } from '../components/HRForm'
import usePermission from '../hooks/usePermission'

const STATUS = {
  draft:     ['مسودة', 'bg-gray-100 text-gray-600'],
  submitted: ['بانتظار الموافقة', 'bg-amber-100 text-amber-800'],
  pending:   ['بانتظار الموافقة', 'bg-amber-100 text-amber-800'],
  approved:  ['موافق عليه', 'bg-green-100 text-green-800'],
  rejected:  ['مرفوض', 'bg-red-100 text-red-700'],
  cancelled: ['ملغى', 'bg-gray-100 text-gray-500'],
}
const CANCELLABLE = new Set(['draft', 'submitted'])   // the server cancels only these (HrService.cancel_leave)
const EMPTY = { leave_type_code: '', start_date: '', end_date: '', return_to_work_date: '', days_requested: '', reason: '' }
const list = d => d?.results || d || []
const day = v => (v ? new Date(v).toLocaleDateString('ar-EG') : '—')

export function errorText(e) {
  const d = e?.response?.data
  if (!d) return 'تعذّر الإرسال — حاول مرة أخرى'
  if (typeof d.detail === 'string') return d.detail
  const first = Object.values(d).flat()[0]
  return typeof first === 'string' ? first : 'تعذّر الإرسال — راجع البيانات'
}

export default function RiderLeavePage() {
  const qc = useQueryClient()
  const { user } = useAuthStore()
  const canFile = usePermission('hr', 'create')
  const [open, setOpen] = useState(false)
  const [form, setForm] = useState(EMPTY)
  const [err, setErr] = useState(null)
  const set = k => v => setForm(f => ({ ...f, [k]: v }))

  const types = useQuery({ queryKey: ['rider', 'leave-types'], queryFn: () => hrApi.leaveTypes({}).then(r => r.data) })
  const balances = useQuery({ queryKey: ['rider', 'leave-balances'], queryFn: () => hrApi.leaveBalances({}).then(r => r.data) })
  const requests = useQuery({ queryKey: ['rider', 'leave-requests'], queryFn: () => hrApi.leaveRequests({}).then(r => r.data) })

  const refresh = () => qc.invalidateQueries({ queryKey: ['rider', 'leave-requests'] })
  const submit = useMutation({
    // always the rider themself: no on-behalf filing from the rider screen
    mutationFn: () => hrApi.submitLeave({ ...form, subject_staff: user?.id, employee_hr_code: user?.hr_code || '' }),
    onSuccess: () => { refresh(); setOpen(false); setForm(EMPTY); setErr(null) },
    onError: e => setErr(errorText(e)),
  })
  const cancel = useMutation({ mutationFn: id => hrApi.cancelLeave(id), onSuccess: refresh })

  const ready = form.leave_type_code && form.start_date && form.end_date && form.days_requested

  return (
    <div className="p-4 space-y-4 max-w-lg mx-auto" data-tour="rider-leave">
      <div className="flex items-center justify-between">
        <h1 className="text-base font-bold text-gray-800">🌴 إجازاتي</h1>
        {canFile && !open && (
          <button data-tour="rider-leave-new" onClick={() => setOpen(true)}
            className="px-4 py-2 bg-brand-600 text-white text-sm rounded-lg">+ طلب إجازة</button>
        )}
      </div>

      {list(balances.data).length > 0 && (
        <div className="flex gap-2 overflow-x-auto" data-tour="rider-leave-balances">
          {list(balances.data).map(b => (
            <div key={b.id} className="bg-white border rounded-xl px-3 py-2 min-w-[120px]">
              <div className="text-[11px] text-gray-500">{b.leave_type_name || '—'}</div>
              <div className="text-lg font-bold text-brand-700">{b.remaining_days ?? '—'}</div>
              <div className="text-[10px] text-gray-400">متبقٍ من {b.entitled_days}</div>
            </div>
          ))}
        </div>
      )}

      {open && (
        <div className="bg-white border rounded-xl p-4 space-y-3" data-tour="rider-leave-form">
          <div>
            <label className="block text-xs text-gray-500 mb-1">نوع الإجازة</label>
            <select value={form.leave_type_code} onChange={e => set('leave_type_code')(e.target.value)}
              className="w-full border rounded-lg px-3 py-2 text-sm">
              <option value="">اختر...</option>
              {list(types.data).map(t => <option key={t.id} value={t.code}>{t.name_ar || t.name}</option>)}
            </select>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <DateField label="من" value={form.start_date} onChange={set('start_date')} required />
            <DateField label="إلى" value={form.end_date} onChange={set('end_date')} required />
            <div>
              <label className="block text-xs text-gray-500 mb-1">عدد الأيام <span className="text-red-500">*</span></label>
              <input type="number" min="0.5" step="0.5" inputMode="decimal" value={form.days_requested}
                onChange={e => set('days_requested')(e.target.value)} className="w-full border rounded-lg px-3 py-2 text-sm" />
            </div>
            <DateField label="العودة للعمل" value={form.return_to_work_date} onChange={set('return_to_work_date')} />
          </div>
          <input value={form.reason} onChange={e => set('reason')(e.target.value)} placeholder="السبب (اختياري)"
            className="w-full border rounded-lg px-3 py-2 text-sm" />
          {err && <p className="text-red-600 text-sm" role="alert">{err}</p>}
          <div className="flex gap-2 justify-end">
            <button onClick={() => { setOpen(false); setErr(null) }} className="px-4 py-2 text-sm text-gray-600">رجوع</button>
            <button data-tour="rider-leave-submit" onClick={() => submit.mutate()} disabled={!ready || submit.isPending}
              className="px-5 py-2 text-sm bg-brand-600 text-white rounded-lg disabled:opacity-50">
              {submit.isPending ? 'جاري...' : 'تقديم الطلب'}
            </button>
          </div>
        </div>
      )}

      <div className="space-y-2" data-tour="rider-leave-list">
        {requests.isLoading ? <p className="text-center text-gray-400 py-6">جاري التحميل...</p>
          : list(requests.data).length === 0 ? <p className="text-center text-gray-400 py-6">لا توجد طلبات إجازة</p>
          : list(requests.data).map(r => {
            const [label, cls] = STATUS[r.status] || [r.status, 'bg-gray-100']
            return (
              <div key={r.id} className="bg-white border rounded-xl p-3 flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <div className="text-sm font-medium">{r.leave_type_name || '—'} · {r.days_requested} يوم</div>
                  <div className="text-xs text-gray-500">{day(r.start_date)} ← {day(r.end_date)}</div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <span className={`px-2 py-0.5 rounded-full text-xs ${cls}`}>{label}</span>
                  {CANCELLABLE.has(r.status) && (
                    <button data-tour="rider-leave-cancel" onClick={() => cancel.mutate(r.id)} disabled={cancel.isPending}
                      className="text-xs text-red-600">إلغاء</button>
                  )}
                </div>
              </div>
            )
          })}
      </div>
    </div>
  )
}
