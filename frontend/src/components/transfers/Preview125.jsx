/**
 * Preview125 — «معاينة إذن الصرف»: exactly what the direct writer would put into SOFTECH (doc 125).
 *
 * Collapsed by default; the preview is fetched on first open (one extra click). The server decides
 * everything: cost cells arrive as null for users without the cost permission (shown «—»), and a
 * refusal / unreachable branch server comes back as an Arabic {detail} shown inline.
 */
import { useState } from 'react'
import { transfersApi } from '../../api/client'
import { errText } from './transferUi'

const dash = v => (v == null || v === '' ? '—' : v)

export default function Preview125({ tr }) {
  const [open, setOpen] = useState(false)
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  async function load() {
    setLoading(true); setError('')
    try {
      const r = await transfersApi.preview125(tr.id)
      setData(r.data)
    } catch (e) {
      setData(null)
      setError(errText(e, 'تعذّرت المعاينة'))
    } finally { setLoading(false) }
  }

  function toggle() {
    const next = !open
    setOpen(next)
    if (next && !data && !loading) load()
  }

  const header = data?.header || {}
  const lines = data?.lines || []
  const th = 'text-right pb-1 px-2 text-xs font-semibold text-gray-400'

  return (
    <div className="mt-3 border border-gray-100 rounded-lg" data-tour="transfers-preview-125">
      <button type="button" onClick={toggle} aria-expanded={open}
        className="w-full flex items-center gap-2 px-3 py-2 text-xs font-semibold text-gray-600 hover:bg-gray-50">
        <span>{open ? '▾' : '◂'}</span>
        <span>معاينة إذن الصرف</span>
      </button>
      {open && (
        <div className="px-3 pb-3">
          {loading && <div className="text-xs text-gray-400 py-2">جارٍ التحميل…</div>}
          {error && (
            <div role="alert" className="text-xs bg-red-50 border border-red-200 text-red-700 rounded-lg px-3 py-2 flex items-center gap-2">
              <span>{error}</span>
              <button type="button" onClick={load} className="ms-auto underline">إعادة المحاولة</button>
            </div>
          )}
          {data && (
            <>
              {data.refusal && (
                <div className="text-xs bg-amber-50 border border-amber-200 text-amber-800 rounded-lg px-3 py-2 mb-2">{data.refusal}</div>
              )}
              {data.docnumber_note && <div className="text-[11px] text-gray-500 mb-2">{data.docnumber_note}</div>}
              {Object.keys(header).length > 0 && (
                <dl className="grid grid-cols-2 sm:grid-cols-3 gap-x-4 gap-y-1 text-xs mb-3">
                  {Object.entries(header).map(([k, v]) => (
                    <div key={k} className="flex gap-1">
                      <dt className="text-gray-400">{k}:</dt>
                      <dd className="font-medium text-gray-700">{dash(typeof v === 'object' ? JSON.stringify(v) : v)}</dd>
                    </div>
                  ))}
                </dl>
              )}
              {lines.length > 0 && (
                <div className="overflow-x-auto">
                  <table className="w-full text-xs" dir="rtl">
                    <thead>
                      <tr className="border-b border-gray-100">
                        {Object.keys(lines[0]).map(k => <th key={k} className={th}>{k}</th>)}
                      </tr>
                    </thead>
                    <tbody>
                      {lines.map((l, i) => (
                        <tr key={i} className="border-b border-gray-50">
                          {Object.keys(lines[0]).map(k => (
                            <td key={k} className="py-1 px-2 text-gray-700">{dash(l[k])}</td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </div>
      )}
    </div>
  )
}
