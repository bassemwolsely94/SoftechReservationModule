/**
 * placePopover — where a floating panel goes next to its anchor, always fully on screen.
 *
 *   placePopover(anchorRect, { width, height }, { width, height }, prefer = 'bottom-start', gap = 4)
 *     → { top, left, placement: 'bottom' | 'top' }
 *
 * RTL app: 'start' = the anchor's right edge (the panel's right edge lines up with it), 'end' = its
 * left edge. Below by default; above when below does not fit and above has more room. Then clamped to
 * an 8 px margin on every side (a panel taller than the window starts at the top margin).
 */
const MARGIN = 8

export function placePopover(anchor, panel, viewport, prefer = 'bottom-start', gap = 4) {
  const [side, align] = String(prefer).split('-')
  const below = viewport.height - anchor.bottom - gap - MARGIN
  const above = anchor.top - gap - MARGIN
  let placement = side === 'top' ? 'top' : 'bottom'
  if (placement === 'bottom' && panel.height > below && above > below) placement = 'top'
  else if (placement === 'top' && panel.height > above && below > above) placement = 'bottom'

  let top = placement === 'bottom' ? anchor.bottom + gap : anchor.top - gap - panel.height
  let left = align === 'end' ? anchor.left : anchor.right - panel.width

  const maxLeft = viewport.width - panel.width - MARGIN
  left = Math.max(MARGIN, Math.min(left, maxLeft))
  const maxTop = viewport.height - panel.height - MARGIN
  top = Math.max(MARGIN, Math.min(top, maxTop))
  return { top, left, placement }
}
