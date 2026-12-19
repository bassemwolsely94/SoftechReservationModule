/**
 * keepRowVisible(row) — scroll as little as needed so that the whole row can be seen.
 *
 * `scrollIntoView({ block: 'nearest' })` knows the edges of the window and of scroll boxes, but not what
 * sticks over them: a row can be «in view» and still lie behind a page header, the column titles or a
 * selection bar. So after that call this looks at what is really painted at the row's two edges and, when it
 * is something sticky, scrolls that element's own scroller by the overlap. Heights are read from the screen
 * because the bar wraps to more lines on narrow windows.
 *
 * It scrolls at once, not smoothly: the next key may come before an animation ends.
 */
const instant = delta => ({ top: delta, behavior: 'instant' })
const scrolls = el => !['visible', 'clip'].includes(getComputedStyle(el).overflowY)

/** The middle of the part of the row that its scroll boxes let through. */
function visibleMiddle(row) {
  let { left, right } = row.getBoundingClientRect()
  for (let el = row.parentElement; el && el !== document.body; el = el.parentElement) {
    if (!scrolls(el)) continue
    const box = el.getBoundingClientRect()
    left = Math.max(left, box.left)
    right = Math.min(right, box.right)
  }
  return (Math.max(left, 0) + Math.min(right, window.innerWidth)) / 2
}

/** The element stuck to that side (`top` / `bottom`) and painted over the row at this height, if any. */
function stuckAt(side, row, x, y) {
  let found = null
  for (let el = document.elementFromPoint(x, y); el && !el.contains(row) && !row.contains(el); el = el.parentElement) {
    const style = getComputedStyle(el)
    if (style.position === 'sticky' && style[side] !== 'auto') found = el     // the outermost: the whole thead, not one th
  }
  return found
}

function scrollerOf(el) {
  let box = el.parentElement
  while (box && box !== document.body && !scrolls(box)) box = box.parentElement
  return box && box !== document.body ? box : window
}

export default function keepRowVisible(row) {
  if (!row || typeof row.scrollIntoView !== 'function') return
  row.scrollIntoView({ block: 'nearest', behavior: 'instant' })
  if (typeof document.elementFromPoint !== 'function') return      // jsdom has no layout

  // A second round settles what the first one uncovered (a header that only now sticks). The top edge comes
  // last, so a row taller than the free space shows its beginning.
  for (let round = 0; round < 2; round++) {
    const x = visibleMiddle(row)
    const below = stuckAt('bottom', row, x, row.getBoundingClientRect().bottom - 1)
    if (below) scrollerOf(below).scrollBy(instant(row.getBoundingClientRect().bottom - below.getBoundingClientRect().top))
    const above = stuckAt('top', row, x, row.getBoundingClientRect().top + 1)
    if (above) scrollerOf(above).scrollBy(instant(row.getBoundingClientRect().top - above.getBoundingClientRect().bottom))
    if (!below && !above) return
  }
}
