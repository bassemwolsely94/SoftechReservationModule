/**
 * Shared bits of the owner BI screen (/bi). Display only: figures arrive from the API as strings
 * (Decimal) and are shown as-is with thousands separators — the browser never adds them up.
 */
import { useState } from 'react'

export const MONTHS_AR = ['يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو', 'يوليو', 'أغسطس', 'سبتمبر', 'أكتوبر', 'نوفمبر', 'ديسمبر']

export const METRIC_LABELS = { net_profit: 'صافي الربح (الأفق كله)', closing_cash: 'النقدية الختامية', min_cash: 'أدنى نقدية', min_dscr: 'أدنى DSCR' }

/** [2027, 3] -> "مارس 2027". */
export const monthLabel = (m) => (m ? `${MONTHS_AR[m[1] - 1]} ${m[0]}` : '—')

/** "1234567.5" -> "1,234,567.5"; whole numbers show no decimals, null/'' -> "—". */
export function money(v) {
  if (v === null || v === undefined || v === '') return '—'
  const n = Number(v)
  if (Number.isNaN(n)) return String(v)
  return n.toLocaleString('en-US', { maximumFractionDigits: 2 })
}

/** The server's Arabic message, else a plain fallback (status first: DRF's own 401/403 text is English). */
export function errText(e, fallback = 'تعذّر الحفظ — حاول مرة أخرى.') {
  const status = e?.response?.status
  if (status === 401) return 'انتهت الجلسة — سجّل الدخول مرة أخرى.'
  if (status === 403) return 'ليس لديك صلاحية لهذا الإجراء'
  const d = e?.response?.data
  if (typeof d?.detail === 'string') return d.detail
  if (typeof d === 'string' && d.length < 200) return d
  if (d && typeof d === 'object') {
    const first = Object.values(d).flat().find(x => typeof x === 'string')
    if (first) return first
  }
  return fallback
}

/** A list response is either a bare array or {rows: [...]} / {results: [...]}. */
export const asRows = (d) => (Array.isArray(d) ? d : d?.rows || d?.results || [])

export function yearOptions(count = 9) {
  const y = new Date().getFullYear()
  return Array.from({ length: count }, (_, i) => y - i)
}

export function saveBlob(res, filename) {
  const url = URL.createObjectURL(new Blob([res.data]))
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}

export function YearSelect({ value, onChange, count, label = 'السنة' }) {
  return (
    <label className="flex items-center gap-2 text-sm text-gray-600">
      {label}
      <select value={value} onChange={e => onChange(Number(e.target.value))}
        className="border border-gray-300 rounded-lg px-2 py-1.5 text-sm bg-white">
        {yearOptions(count).map(y => <option key={y} value={y}>{y}</option>)}
      </select>
    </label>
  )
}

export function ErrorLine({ children }) {
  if (!children) return null
  return <div className="text-sm text-red-600 mt-1" role="alert">{children}</div>
}

export function Badge({ tone = 'gray', children }) {
  const tones = {
    gray: 'bg-gray-100 text-gray-600', green: 'bg-green-100 text-green-700',
    amber: 'bg-amber-100 text-amber-700', red: 'bg-red-100 text-red-700',
  }
  return <span className={`inline-block text-xs px-2 py-0.5 rounded-full ${tones[tone]}`}>{children}</span>
}

/** A number or text cell that saves on blur / Enter (no modal, no save button). `onSave(value)` is async;
 *  a refusal shows under the cell and the input goes back to the saved value. */
export function InlineInput({ value, onSave, type = 'text', placeholder, className = '', disabled, tour }) {
  const [draft, setDraft] = useState(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const shown = draft ?? (value ?? '')

  const commit = async () => {
    if (draft === null || String(draft) === String(value ?? '')) { setDraft(null); return }
    setBusy(true); setErr('')
    try { await onSave(draft); setDraft(null) }
    catch (e) { setErr(errText(e)); setDraft(null) }
    finally { setBusy(false) }
  }
  return (
    <div>
      <input
        data-tour={tour}
        type={type}
        value={shown}
        disabled={disabled || busy}
        placeholder={placeholder}
        onChange={e => setDraft(e.target.value)}
        onBlur={commit}
        onKeyDown={e => { if (e.key === 'Enter') e.currentTarget.blur(); if (e.key === 'Escape') setDraft(null) }}
        className={`border border-gray-200 rounded px-2 py-1 text-sm w-full disabled:bg-gray-50 ${className}`}
      />
      <ErrorLine>{err}</ErrorLine>
    </div>
  )
}

export function NoAccess({ text = 'ليس لديك صلاحية لهذه الشاشة. تواصل مع المدير لمنحك الوصول.' }) {
  return (
    <div className="p-10 text-center text-gray-500" dir="rtl">
      <div className="text-4xl mb-3">🔒</div>
      <div className="text-base">{text}</div>
    </div>
  )
}

const MISSING_TIP = 'لا يوجد مصدر لهذا الرقم — لا يُقدَّر'
const NM_TIP = 'المقام صفر أو سالب — النسبة غير ذات معنى'

export function Missing({ tip = MISSING_TIP, children = '—' }) {
  return <span title={tip} className="text-gray-400 cursor-help">{children}</span>
}

function ratioParts(cell) {
  if (cell && typeof cell === 'object') return { value: cell.value, reason: cell.reason }
  return { value: cell ?? null, reason: cell ? null : 'missing' }
}

/** A bank-ratio cell: the value, «—» when missing, «غير ذي معنى» for a zero/negative denominator; red when a covenant is breached. */
export function RatioCell({ cell, breaches = [] }) {
  const { value, reason } = ratioParts(cell)
  const breached = breaches.length > 0
  const tip = breaches.map(b => `${b.facility}: الحد ${money(b.limit)} — القيمة الدقيقة ${b.value}`).join('\n')
  if (value === null || value === undefined) {
    return reason === 'n/m'
      ? <Missing tip={NM_TIP}>غير ذي معنى</Missing>
      : <Missing />
  }
  return (
    <span title={breached ? `تجاوز الحد:\n${tip}` : undefined}
      className={breached ? 'text-red-700 bg-red-50 font-semibold rounded px-1 cursor-help' : ''}>
      <span className="tabular-nums">{money(value)}</span>
    </span>
  )
}
