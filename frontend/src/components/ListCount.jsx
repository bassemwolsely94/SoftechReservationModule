// ListCount — «المعروض 500 من 1,240» + «تحميل المزيد». Honest count for a list read in pages (usePagedList).
// Renders nothing when the total is 0. Never pass a count of loaded rows as `total`.
const n = v => Number(v || 0).toLocaleString('en-US')

export default function ListCount({ shown, total, hasMore, onMore, busy = false, className = '' }) {
  if (!total) return null
  return (
    <div className={`flex items-center gap-3 text-xs text-gray-500 ${className}`} data-testid="list-count">
      <span>{hasMore || shown < total ? `المعروض ${n(shown)} من ${n(total)}` : `الإجمالي ${n(total)}`}</span>
      {hasMore && (
        <button type="button" className="btn-secondary text-xs" disabled={busy} onClick={() => { if (!busy) onMore?.() }}>
          {busy ? 'جارٍ التحميل…' : 'تحميل المزيد'}
        </button>
      )}
    </div>
  )
}
