// ListCount — «المعروض 500 من 1,240» + «تحميل المزيد». Honest count for a list read in pages (usePagedList).
// Renders nothing when the total is 0. Never pass a count of loaded rows as `total`.
// Keyboard: while busy the button stays focusable (aria-disabled + a guarded click); when it goes away while it had
// focus, focus moves to the count line (tabIndex -1, no scroll) unless the user had already moved on.
import { useEffect, useRef } from 'react'

const n = v => Number(v || 0).toLocaleString('en-US')

export default function ListCount({ shown, total, hasMore, onMore, busy = false, className = '' }) {
  const lineRef = useRef(null)
  const btnRef = useRef(null)
  const hadFocus = useRef(false)
  const showButton = !!total && hasMore

  useEffect(() => {
    const onDown = e => { if (e.target !== btnRef.current) hadFocus.current = false }
    document.addEventListener('pointerdown', onDown, true)
    return () => document.removeEventListener('pointerdown', onDown, true)
  }, [])

  // the button went away: if it held focus, hand focus to the count line instead of letting it fall to the page
  const wasShown = useRef(showButton)
  useEffect(() => {
    if (wasShown.current && !showButton && hadFocus.current) {
      const a = document.activeElement
      if (!a || a === document.body) lineRef.current?.focus({ preventScroll: true })
      hadFocus.current = false
    }
    wasShown.current = showButton
  }, [showButton])

  if (!total) return null
  return (
    <div ref={lineRef} tabIndex={-1} className={`flex items-center gap-3 text-xs text-gray-500 outline-none ${className}`} data-testid="list-count">
      <span>{hasMore || shown < total ? `المعروض ${n(shown)} من ${n(total)}` : `الإجمالي ${n(total)}`}</span>
      {hasMore && (
        <button ref={btnRef} type="button" className="btn-secondary text-xs" aria-disabled={busy ? 'true' : undefined}
          onFocus={() => { hadFocus.current = true }}
          onBlur={e => { if (e.relatedTarget) hadFocus.current = false }}
          onClick={() => { if (!busy) onMore?.() }}>
          {busy ? 'جارٍ التحميل…' : 'تحميل المزيد'}
        </button>
      )}
    </div>
  )
}
