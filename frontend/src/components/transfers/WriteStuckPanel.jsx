/**
 * WriteStuckPanel — a direct write that did not finish («جارٍ الإدخال» / «تعذّر الإدخال»), or one that cannot go on:
 * a packed direct transfer the writer may not write (switch off / gate refuses), or a refused write back at
 * «معتمد» (R15: «manual» only — the server refuses cancel there). tr.can_resolve_write is the server's flag.
 * Also a packed direct transfer the writer may write but never started on (the pack-time attempt answered
 * busy): tr.can_retry_write alone — «تحقق وأعد المحاولة» runs the same guarded write.
 *
 * Shows the server's write_error, «تحقق وأعد المحاولة» (tr.can_retry_write) and the approver's way out
 * (tr.can_resolve_write): «حوّل إلى إدخال يدوي» / «إلغاء» with an inline reason (no modal). Every
 * decision and refusal is the server's; the retry/resolve calls look the stamped 125 up first.
 */
import { useState } from 'react'
import { transfersApi } from '../../api/client'
import { errText } from './transferUi'
import Preview125 from './Preview125'
import WriteResult from './WriteResult'

export default function WriteStuckPanel({ tr, onChanged, packWrite }) {
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [write, setWrite] = useState(null)   // a failed attempt's outcome (a successful one is lifted to the page)
  const [action, setAction] = useState('')     // '' | 'manual' | 'cancel' — which resolve is awaiting its reason
  const [reason, setReason] = useState('')

  async function run(key, fn) {
    setBusy(key); setError('')
    try {
      const res = await fn()
      const w = res?.data?.write || null
      setWrite(null)
      setAction(''); setReason('')
      onChanged?.(w)
    } catch (e) {
      setError(errText(e))
      if (e?.response?.data?.write) setWrite(e.response.data.write)
    } finally { setBusy('') }
  }

  const retry = () => run('retry', () => transfersApi.retryWrite(tr.id))
  const resolve = () => run('resolve', () => transfersApi.resolveWrite(tr.id, { action, reason: reason.trim() }))
  const reasonOk = reason.trim().length >= 5
  const isApproved = tr.status === 'approved'
  const title = tr.status === 'writing' ? '⏳ الإدخال في سوفتك جارٍ'
    : tr.status === 'write_failed' ? '⚠️ تعذّر الإدخال في سوفتك'
    : isApproved ? 'رُفض الإدخال المباشر — يمكن تحويله إلى الإدخال اليدوي'
    : !tr.can_resolve_write ? 'لم يُدخل إذن الصرف في سوفتك بعد — تحقق وأعد المحاولة'
    : 'الإدخال المباشر غير متاح الآن — يمكن تحويله إلى الإدخال اليدوي'
  // a refused write at «معتمد»: the pack panel already shows the reason and the preview to whoever packs
  const packShows = isApproved && tr.can_pack
  const showError = tr.write_error && tr.write_error !== packWrite?.detail && !packShows

  return (
    <div className="card animate-fade-in" data-tour="transfers-write-panel">
      <h2 className="font-bold text-gray-800 text-sm mb-2">
        {title}
      </h2>
      {showError && (
        <div className="text-xs bg-red-50 border border-red-200 text-red-700 rounded-lg px-3 py-2 mb-2">{tr.write_error}</div>
      )}
      <WriteResult write={write} />
      {error && <div role="alert" className="mt-2 text-xs bg-red-50 border border-red-200 text-red-700 rounded-lg px-3 py-2">{error}</div>}

      <div className="flex items-center gap-2 flex-wrap mt-3">
        {tr.can_retry_write && (
          <button type="button" onClick={retry} disabled={!!busy}
            className="text-sm px-4 py-2 rounded-lg font-semibold bg-teal-600 hover:bg-teal-700 text-white disabled:opacity-50">
            {busy === 'retry' ? 'جارٍ التحقق…' : 'تحقق وأعد المحاولة'}
          </button>
        )}
        {tr.can_resolve_write && (
          <>
            <button type="button" onClick={() => setAction(a => (a === 'manual' ? '' : 'manual'))} disabled={!!busy}
              className="text-sm px-4 py-2 rounded-lg border border-blue-300 text-blue-700 hover:bg-blue-50 disabled:opacity-50">
              حوّل إلى إدخال يدوي
            </button>
            {!isApproved && (
              <button type="button" onClick={() => setAction(a => (a === 'cancel' ? '' : 'cancel'))} disabled={!!busy}
                className="text-sm px-4 py-2 rounded-lg border border-red-300 text-red-700 hover:bg-red-50 disabled:opacity-50">
                إلغاء
              </button>
            )}
          </>
        )}
      </div>

      {action && (
        <div className="flex items-center gap-2 flex-wrap mt-3">
          <input type="text" value={reason} onChange={e => setReason(e.target.value)} maxLength={300}
            placeholder={action === 'cancel' ? 'سبب الإلغاء (٥ أحرف على الأقل)' : 'سبب التحويل إلى الإدخال اليدوي (٥ أحرف على الأقل)'}
            aria-label="السبب"
            className="flex-1 min-w-[16rem] border border-gray-300 rounded-lg px-3 py-1.5 text-sm" />
          <button type="button" onClick={resolve} disabled={!reasonOk || !!busy}
            className="text-sm px-4 py-1.5 rounded-lg font-semibold bg-gray-800 hover:bg-gray-900 text-white disabled:opacity-40">
            {busy === 'resolve' ? 'جارٍ التنفيذ…' : action === 'cancel' ? 'تأكيد الإلغاء' : 'تأكيد التحويل لليدوي'}
          </button>
        </div>
      )}

      {!packShows && <Preview125 tr={tr} />}
    </div>
  )
}
