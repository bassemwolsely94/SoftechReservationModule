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
  // item name from the transfer's own items, by SOFTECH item code (fallback: the code itself)
  const nameByCode = {}
  ;(tr.items || []).forEach(i => { if (i.item_softech_id != null) nameByCode[String(i.item_softech_id)] = i.item_name })
  const th = 'text-right pb-1 px-2 text-xs font-semibold text-gray-400'
  const date = v => (v == null || v === '' ? '—' : String(v).slice(0, 10))
  const COLS = [
    ['الصنف', l => nameByCode[String(l.itemcode)] || dash(l.itemcode)],
    ['الكمية', l => dash(l.transqty)],
    ['الصلاحية', l => date(l.itemexpirydate)],
    ['التشغيلة', l => dash(l.item_partno)],
    ['من مخزن', l => dash(l.storecode)],
    ['إلى مخزن', l => dash(l.storecode2)],
    ['التكلفة', l => dash(l.transprice)],
    ['الإجمالي', l => dash(l.transprice_total)],
  ]
  const [raw, setRaw] = useState(false)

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
                <div className="text-xs bg-red-50 border border-red-200 text-red-700 rounded-lg px-3 py-2 mb-2">{data.refusal}</div>
              )}
              {Object.keys(header).length > 0 && (
                <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-1 text-xs mb-3">
                  <div className="flex gap-1"><dt className="text-gray-400">من:</dt>
                    <dd className="font-medium text-gray-700">فرع {dash(header.branchcode)} / مخزن {dash(header.storecode)}</dd></div>
                  <div className="flex gap-1"><dt className="text-gray-400">إلى:</dt>
                    <dd className="font-medium text-gray-700">فرع {dash(header.cust_branch_code)} / مخزن {dash(header.cust_branch_store)}</dd></div>
                  <div className="flex gap-1"><dt className="text-gray-400">رقم الإذن:</dt>
                    <dd className="font-medium text-gray-700">{dash(data.docnumber_note)}</dd></div>
                  <div className="flex gap-1"><dt className="text-gray-400">مفتاح الإدخال:</dt>
                    <dd className="font-medium text-gray-700">{dash(header.vf2)}</dd></div>
                </dl>
              )}
              {lines.length > 0 && (
                <div className="overflow-x-auto">
                  <table className="w-full text-xs" dir="rtl">
                    <thead>
                      <tr className="border-b border-gray-100">
                        {COLS.map(([h]) => <th key={h} className={th}>{h}</th>)}
                      </tr>
                    </thead>
                    <tbody>
                      {lines.map((l, i) => (
                        <tr key={i} className="border-b border-gray-50">
                          {COLS.map(([h, f]) => <td key={h} className="py-1 px-2 text-gray-700">{f(l)}</td>)}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              <button type="button" onClick={() => setRaw(r => !r)} aria-expanded={raw}
                className="mt-2 text-[11px] text-gray-400 hover:text-gray-600">
                {raw ? '▾' : '◂'} تفاصيل فنية
              </button>
              {raw && (
                <pre dir="ltr" className="mt-1 text-[10px] text-gray-500 bg-gray-50 rounded-lg p-2 overflow-x-auto max-h-64">
                  {JSON.stringify({ header, lines }, null, 1)}
                </pre>
              )}
            </>
          )}
        </div>
      )}
    </div>
  )
}
