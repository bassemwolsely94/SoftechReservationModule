import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { format } from 'date-fns'
import { ar } from 'date-fns/locale'
import { softechParallelApi } from '../../api/client'
import useAuthStore from '../../store/authStore'
import { SectionTitle, SkeletonCard, EmptyState } from '../../components/ui'

const when = iso => {
  if (!iso) return '—'
  try {
    return format(new Date(iso), 'd MMM yyyy — HH:mm', { locale: ar }).replace(/[٠-٩]/g, d => String.fromCharCode(d.charCodeAt(0) - 0x660))
  } catch { return '—' }
}

const errText = e => e?.response?.data?.detail || 'تعذّر تنفيذ الطلب'

const PARITY_STATUS = {
  ok:        { cls: 'bg-green-100 text-green-700',  label: 'مطابق' },
  different: { cls: 'bg-red-100 text-red-700',      label: 'مختلف' },
  unchecked: { cls: 'bg-gray-100 text-gray-600',    label: 'لم يُفحص' },
}

function GateRow({ g, isAdmin }) {
  const qc = useQueryClient()
  const [opening, setOpening] = useState(false)
  const [reason, setReason] = useState('')
  const [signed, setSigned] = useState(false)
  const [err, setErr] = useState('')
  const firstTime = !g.signed_off_at

  const mut = useMutation({
    mutationFn: body => softechParallelApi.switchGate({ flag: g.flag, branch_code: g.branch_code, ...body }),
    onSuccess: () => {
      setOpening(false); setReason(''); setSigned(false); setErr('')
      qc.invalidateQueries({ queryKey: ['softechGates'] })
    },
    onError: e => setErr(errText(e)),
  })

  const turnOff = () => { setOpening('off'); setErr('') }   // same inline reason field, no modal

  const submit = () => {
    if (!reason.trim()) { setErr('اكتب السبب أولاً'); return }
    if (opening === true && firstTime && !signed) { setErr('أول تشغيل يحتاج اعتماد المالك'); return }
    mut.mutate({ on: opening === true, reason: reason.trim(), owner_signed_off: signed })
  }

  return (
    <>
      <tr className="border-b border-gray-50 align-top">
        <td className="py-2">
          <div className="font-medium text-gray-800 text-xs" dir="ltr">{g.flag}</div>
          <div className="text-xs text-gray-500">{g.protects}</div>
        </td>
        <td className="text-xs text-gray-700">{g.branch_name} <span className="text-gray-400 tabnum">({g.branch_code})</span></td>
        <td className="text-center">
          <span className={`badge ${g.global_on ? 'bg-emerald-50 text-emerald-700' : 'bg-gray-100 text-gray-500'}`}>
            {g.global_on ? 'المفتاح العام شغّال' : 'المفتاح العام مقفول'}
          </span>
        </td>
        <td className="text-center">
          <span className={`badge ${g.is_on ? 'bg-green-100 text-green-700' : 'bg-gray-100 text-gray-600'}`}>
            {g.is_on ? 'مفتوحة' : 'مغلقة'}
          </span>
        </td>
        <td className="text-xs text-gray-500">
          <div>{g.changed_by || '—'} · {when(g.changed_at)}</div>
          {g.reason && <div className="text-gray-400">{g.reason}</div>}
        </td>
        <td className="text-center">
          {g.is_on
            ? <button className="btn-secondary text-xs" onClick={turnOff}>إيقاف</button>
            : isAdmin
              ? <button className="btn-primary text-xs" onClick={() => { setOpening(true); setErr('') }}>تشغيل</button>
              : <span className="text-xs text-gray-400">للمدير فقط</span>}
        </td>
      </tr>
      {opening && (
        <tr className="bg-gray-50 border-b border-gray-100">
          <td colSpan={6} className="py-3 px-3">
            <div className="flex items-center gap-3 flex-wrap">
              <input value={reason} onChange={e => setReason(e.target.value)}
                placeholder={opening === true ? 'سبب التشغيل (مطلوب)' : 'سبب الإيقاف (مطلوب)'}
                className="input text-sm flex-1 min-w-[16rem]" />
              {opening === true && firstTime && (
                <label className="flex items-center gap-2 text-xs text-gray-700">
                  <input type="checkbox" checked={signed} onChange={e => setSigned(e.target.checked)} />
                  اعتماد المالك لأول تشغيل
                </label>
              )}
              <button className="btn-primary text-xs disabled:opacity-50" disabled={mut.isPending} onClick={submit}>
                {opening === true ? 'تأكيد التشغيل' : 'تأكيد الإيقاف'}
              </button>
              <button className="btn-secondary text-xs" onClick={() => { setOpening(false); setErr('') }}>إلغاء</button>
            </div>
            {err && <div className="mt-2 text-xs text-red-600">{err}</div>}
          </td>
        </tr>
      )}
    </>
  )
}

function GatesTable({ isAdmin }) {
  const { data, isLoading, error } = useQuery({
    queryKey: ['softechGates'],
    queryFn: () => softechParallelApi.gates().then(r => r.data),
  })
  const rows = data?.results || []
  return (
    <div>
      <SectionTitle icon="🚪">بوابات الكتابة لكل فرع</SectionTitle>
      <div className="card overflow-x-auto">
        {isLoading ? <SkeletonCard lines={3} /> : error ? (
          <div className="text-sm text-red-600">{errText(error)}</div>
        ) : !rows.length ? (
          <EmptyState icon={<span className="text-4xl">🚪</span>} title="لا توجد فروع فعّالة"
            sub="تظهر هنا بوابة لكل مفتاح كتابة وفرع فعّال، مغلقة حتى يشغّلها المدير" />
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="text-gray-400 text-xs border-b border-gray-100">
                <th className="text-right py-1.5 font-normal">مفتاح الكتابة</th>
                <th className="text-right font-normal">الفرع</th>
                <th className="text-center font-normal">المفتاح العام</th>
                <th className="text-center font-normal">البوابة</th>
                <th className="text-right font-normal">آخر تغيير</th>
                <th />
              </tr>
            </thead>
            <tbody>{rows.map(g => <GateRow key={`${g.flag}|${g.branch_code}`} g={g} isAdmin={isAdmin} />)}</tbody>
          </table>
        )}
        {data?.next && <div className="text-xs text-gray-400 mt-2">هناك المزيد من البوابات (أول ١٠٠ معروضة).</div>}
      </div>
    </div>
  )
}

function ParityTable() {
  const [status, setStatus] = useState('')
  const { data, isLoading, error } = useQuery({
    queryKey: ['softechParity', status],
    queryFn: () => softechParallelApi.parityCases(status ? { status } : {}).then(r => r.data),
  })
  const rows = data?.results || []
  return (
    <div>
      <SectionTitle icon="🔍">مطابقة ما كتبناه مع SOFTECH</SectionTitle>
      <div className="card space-y-3">
        <div className="flex items-center gap-1 bg-gray-100 rounded-lg p-1 w-fit">
          {[['', 'الكل'], ['different', 'مختلف'], ['unchecked', 'لم يُفحص'], ['ok', 'مطابق']].map(([k, l]) => (
            <button key={k} onClick={() => setStatus(k)}
              className={`px-3 py-1 rounded-md text-xs font-medium transition ${
                status === k ? 'bg-white shadow text-gray-900' : 'text-gray-500 hover:text-gray-700'}`}>{l}</button>
          ))}
        </div>
        {isLoading ? <SkeletonCard lines={3} /> : error ? (
          <div className="text-sm text-red-600">{errText(error)}</div>
        ) : !rows.length ? (
          <div className="text-sm text-gray-500">لا توجد حالات مطابقة.</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="text-gray-400 border-b border-gray-100">
                  <th className="text-right py-1.5 font-normal">سير العمل</th>
                  <th className="text-right font-normal">الفرع</th>
                  <th className="text-center font-normal">الحالة</th>
                  <th className="text-right font-normal">الاختلافات (الجدول · العمود)</th>
                  <th className="text-right font-normal">آخر فحص</th>
                </tr>
              </thead>
              <tbody>
                {rows.map(c => {
                  const st = PARITY_STATUS[c.status] || PARITY_STATUS.unchecked
                  return (
                    <tr key={c.id} className="border-b border-gray-50 align-top">
                      <td className="py-1.5 text-gray-700" dir="ltr">{c.workflow}</td>
                      <td className="tabnum text-gray-600">{c.branch_code}</td>
                      <td className="text-center"><span className={`badge ${st.cls}`}>{st.label}</span></td>
                      <td className="text-gray-600">
                        {c.differences_count ? (
                          <div dir="ltr" className="text-left">
                            {c.differences.map((d, i) => <div key={i}>{d.table} · {d.column || d.kind}</div>)}
                          </div>
                        ) : '—'}
                      </td>
                      <td className="text-gray-500">{when(c.last_checked_at)}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}

export default function WriterGatesTab() {
  const isAdmin = useAuthStore(s => s.user?.role) === 'admin'
  return (
    <div className="page-body space-y-5" data-tour="admin-sync-writer-gates">
      <div className="text-xs text-gray-500">
        كل بوابة مغلقة افتراضياً، والمفتاح العام هو الأصل: لا تعمل البوابة إلا إذا كان المفتاح العام شغّالاً.
      </div>
      <GatesTable isAdmin={isAdmin} />
      <ParityTable />
    </div>
  )
}
