// Small helpers shared by the transfer panels (PreparePanel, PackPanel, TransferRoutesPage).

/** «2027-05-31» → «05/2027» */
export function fmtExpiry(iso) {
  if (!iso) return '—'
  const [y, m] = String(iso).split('-')
  return `${m}/${y}`
}

/** The server's Arabic reason (detail), or the first field error, or a fallback. */
export function errText(e, fallback = 'حدث خطأ') {
  const d = e?.response?.data
  if (typeof d === 'string') return d
  if (d?.detail) return d.detail
  if (d && typeof d === 'object') {
    const first = Object.values(d)[0]
    return Array.isArray(first) ? String(first[0]) : String(first)
  }
  return fallback
}

/** A quantity the user typed is usable only when it is a finite number >= 0. A CLEARED input is not 0. */
export const qtyOk = v => String(v ?? '').trim() !== '' && Number.isFinite(Number(v)) && Number(v) >= 0

export const num = v => (v == null || v === '' ? null : Number(v))
