/**
 * Popover — the one floating panel every dropdown uses (owner 2026-12-17).
 *
 *   const ref = useRef(null)
 *   <button ref={ref} onClick={() => setOpen(o => !o)}>تصدير</button>
 *   <Popover open={open} anchorRef={ref} onClose={() => setOpen(false)} className="w-72 p-3">…</Popover>
 *
 * Drawn in a portal on document.body with position: fixed, so no sticky header, scrolling box or
 * grid can paint over it or clip it. Placed by utils/popoverPlacement (below, or above when there is
 * no room; always fully on screen) and re-placed on scroll / resize. Closes on Escape and on a press
 * outside both the panel and its anchor; Escape returns focus to the anchor.
 */
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { placePopover } from '../utils/popoverPlacement'

export default function Popover({ open, anchorRef, onClose, placement = 'bottom-start', className = '',
                                  role = 'dialog', ariaLabel, children, ...rest }) {
  const panelRef = useRef(null)
  const [pos, setPos] = useState(null)

  const place = useCallback(() => {
    const a = anchorRef?.current, p = panelRef.current
    if (!a || !p) return
    const r = a.getBoundingClientRect()
    setPos(placePopover(r, { width: p.offsetWidth, height: p.offsetHeight },
                        { width: window.innerWidth, height: window.innerHeight }, placement))
  }, [anchorRef, placement])

  useLayoutEffect(() => { if (open) place(); else setPos(null) }, [open, place])

  // opened from a button (not typing in a box): move focus into the panel so Tab walks its items;
  // a suggestion list under an input leaves focus in the input
  useEffect(() => {
    if (!open) return
    const active = document.activeElement
    if (active && (active.tagName === 'INPUT' || active.tagName === 'TEXTAREA' || active.isContentEditable)) return
    const first = panelRef.current?.querySelector(
      'input:not([disabled]), button:not([disabled]), [href], select, textarea, [tabindex]:not([tabindex="-1"])')
    first?.focus({ preventScroll: true })
  }, [open])

  useEffect(() => {
    if (!open) return undefined
    const onDown = (e) => {
      if (panelRef.current?.contains(e.target) || anchorRef?.current?.contains(e.target)) return
      // a press inside another floating panel (a menu opened from inside this one) keeps this open
      if (e.target?.closest?.('[data-popover]')) return
      onClose?.()
    }
    const onKey = (e) => {
      if (e.key !== 'Escape') return
      onClose?.()
      anchorRef?.current?.focus?.()
    }
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(place) : null
    if (ro && panelRef.current) ro.observe(panelRef.current)
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    window.addEventListener('resize', place)
    window.addEventListener('scroll', place, true)
    return () => {
      ro?.disconnect()
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
      window.removeEventListener('resize', place)
      window.removeEventListener('scroll', place, true)
    }
  }, [open, onClose, anchorRef, place])

  if (!open) return null
  return createPortal(
    <div ref={panelRef} role={role} aria-label={ariaLabel} dir="rtl" data-popover=""
         className={`fixed z-[60] bg-white rounded-xl shadow-xl border border-gray-200 overflow-y-auto ${className}`}
         style={{ top: pos?.top ?? -9999, left: pos?.left ?? -9999, maxHeight: 'calc(100vh - 16px)',
                  visibility: pos ? 'visible' : 'hidden' }}
         {...rest}>
      {children}
    </div>,
    document.body,
  )
}
