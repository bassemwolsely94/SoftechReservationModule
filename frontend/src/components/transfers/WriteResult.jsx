/**
 * WriteResult — the direct SOFTECH writer's outcome, in plain words (green / amber / red).
 * `write` = {kind, docnumber, detail} as the server answered it (pack / retry / resolve).
 */
const TONE = {
  written: 'bg-green-50 border-green-200 text-green-800',
  adopted: 'bg-green-50 border-green-200 text-green-800',
  manual:  'bg-green-50 border-green-200 text-green-800',
  cancelled: 'bg-green-50 border-green-200 text-green-800',
  unclear: 'bg-amber-50 border-amber-200 text-amber-800',
  failed:  'bg-red-50 border-red-200 text-red-700',
  refused: 'bg-red-50 border-red-200 text-red-700',
  blocked: 'bg-red-50 border-red-200 text-red-700',
}

export default function WriteResult({ write }) {
  if (!write?.detail) return null
  return (
    <div role="status" data-tour="transfers-write-result"
      className={`text-xs border rounded-lg px-3 py-2 ${TONE[write.kind] || TONE.failed}`}>
      {write.detail}
      {write.docnumber ? <span className="ms-2 font-semibold">رقم الإذن: {write.docnumber}</span> : null}
    </div>
  )
}
