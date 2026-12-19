/**
 * useGridKeyboard — one keyboard flow for every review grid where rows are ticked,
 * approved and matched (supplier availability, WhatsApp branch requests, supplier
 * invoices, shortage lists, insurance line review…):
 *
 *   ↑ / ↓ (or K / J)  move the active row          Home / End  first / last row
 *   Space             tick / untick the row        Ctrl+A      tick all visible rows
 *   Enter             approve / confirm the row    M           open the match picker
 *   Esc               close the picker / leave the grid
 *
 * Keys use `event.code`, so they work on the Arabic keyboard layout too (M = «ة»). They
 * act only while focus is inside the grid and never while typing in an input, select or
 * textarea. The grid container gets `tabIndex=0`, so clicking a row or tabbing in enables
 * the keys. Handlers are optional — a grid without an "approve" simply ignores Enter.
 *
 * `keyActions: { KeyA: row => … }` adds screen-specific letter keys for the active row (no
 * Ctrl / Meta / Alt, never while typing). Built-in keys win: J, K, Ctrl+A, and M when
 * `onOpen` is given keep their meaning — an action runs only for codes not built in.
 * `focusRow(key)` makes that row active and focuses the grid (e.g. after an action, to move
 * on to the next row).
 *
 *   const kb = useGridKeyboard({ rows, getKey: r => r.id, onToggle, onConfirm, onOpen, onSelectAll })
 *   <div {...kb.containerProps}> … <tr {...kb.rowProps(r)}> …
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import keepRowVisible from '../utils/keepRowVisible'

const TYPING = new Set(['INPUT', 'TEXTAREA', 'SELECT'])

export const ACTIVE_ROW = '[&>td]:shadow-[inset_0_2px_0_rgb(var(--c-brand-600)),inset_0_-2px_0_rgb(var(--c-brand-600))]'
const ACTIVE_BLOCK = 'ring-2 ring-inset ring-primary/60'      // rows built from <div>s

export default function useGridKeyboard({
  rows, getKey, onToggle, onConfirm, onOpen, onClose, onSelectAll, keyActions, enabled = true,
  advanceOnConfirm = false,      // Enter confirms and moves to the next row (review flow)
  onExtend,                      // Shift+↑/↓ moved the row: onExtend(fromKey, toKey) → a range
}) {
  const [active, setActive] = useState(null)
  const containerRef = useRef(null)
  const rowRefs = useRef(new Map())
  const idx = rows.findIndex(r => getKey(r) === active)

  // keep the active row visible while moving, clear of sticky headers and bars. A click only gets the browser's own
  // gentle scroll: the row must not jump away between the press and the release.
  const byMouse = useRef(false)
  useEffect(() => {
    const el = active != null ? rowRefs.current.get(active) : null
    if (!byMouse.current) keepRowVisible(el)
    else if (typeof el?.scrollIntoView === 'function') el.scrollIntoView({ block: 'nearest' })
    byMouse.current = false
  }, [active])
  // the first tick opens the selection bar, which may land on the row
  const recheck = useCallback(() => requestAnimationFrame(() => keepRowVisible(rowRefs.current.get(active))), [active])

  // the active row disappeared (filter / search changed) → fall back to the nearest one
  useEffect(() => {
    if (active != null && idx < 0) setActive(null)
  }, [active, idx])

  const move = useCallback((to) => {
    if (!rows.length) return
    const n = Math.max(0, Math.min(rows.length - 1, to))
    setActive(getKey(rows[n]))
  }, [rows, getKey])

  const focusRow = useCallback((k) => {
    const r = rows.find(x => String(getKey(x)) === String(k))
    if (!r) return
    setActive(getKey(r))
    containerRef.current?.focus({ preventScroll: true })
  }, [rows, getKey])

  const onKeyDown = useCallback((e) => {
    if (!enabled || e.defaultPrevented) return
    const t = e.target
    // typing somewhere → leave the keys alone (a ticked checkbox / a button still counts
    // as "in the grid", so the flow continues after a mouse click on them)
    const clickable = t?.tagName === 'INPUT' && ['checkbox', 'radio', 'button'].includes(t.type)
    if (t && ((TYPING.has(t.tagName) && !clickable) || t.isContentEditable)) return
    const row = idx >= 0 ? rows[idx] : null
    const code = e.code
    const handled = () => { e.preventDefault(); e.stopPropagation() }
    // Shift+↑/↓ also extends the selection: only when the row really moved, never from "no
    // active row" (that press just activates row 0)
    const step = (delta, extend) => {
      handled(); move(idx < 0 ? 0 : idx + delta)
      if (extend && e.shiftKey && onExtend && row) {
        const to = Math.max(0, Math.min(rows.length - 1, idx + delta))
        if (to !== idx) onExtend(getKey(row), getKey(rows[to]))
      }
    }
    if (code === 'ArrowDown' || (code === 'KeyJ' && !e.ctrlKey && !e.metaKey)) step(1, code === 'ArrowDown')
    else if (code === 'ArrowUp' || (code === 'KeyK' && !e.ctrlKey && !e.metaKey)) step(-1, code === 'ArrowUp')
    else if (code === 'Home') { handled(); move(0) }
    else if (code === 'End') { handled(); move(rows.length - 1) }
    else if (code === 'KeyA' && (e.ctrlKey || e.metaKey) && onSelectAll) { handled(); onSelectAll(); recheck() }
    else if (code === 'Space' && row && onToggle) { handled(); onToggle(row); recheck() }
    else if ((code === 'Enter' || code === 'NumpadEnter') && row && onConfirm) {
      handled()
      onConfirm(row)
      if (advanceOnConfirm) move(idx + 1)
    }
    else if (code === 'KeyM' && !e.ctrlKey && !e.metaKey && row && onOpen) { handled(); onOpen(row) }
    else if (code === 'Escape') {
      if (onClose) { handled(); onClose(row) } else containerRef.current?.blur()
    }
    else if (row && keyActions && !e.ctrlKey && !e.metaKey && !e.altKey
             && Object.prototype.hasOwnProperty.call(keyActions, code)) {
      handled(); keyActions[code](row)
    }
  }, [enabled, idx, rows, getKey, move, onToggle, onConfirm, onOpen, onClose, onSelectAll, keyActions, advanceOnConfirm, onExtend, recheck])

  const rowProps = useCallback((r, { block = false } = {}) => {
    const key = getKey(r)
    const on = key === active
    return {
      ref: (el) => { if (el) rowRefs.current.set(key, el); else rowRefs.current.delete(key) },
      'data-kb-active': on ? 'true' : undefined,
      'aria-selected': on || undefined,
      onMouseDown: () => { byMouse.current = key !== active; setActive(key) },
      // a frame drawn on the cells (outline on <tr> isn't reliable), so it stacks with the
      // row's own state colour instead of replacing it
      className: on ? (block ? ACTIVE_BLOCK : ACTIVE_ROW) : '',
    }
  }, [active, getKey])

  return {
    active, setActive, focusRow, rowProps,
    containerProps: { ref: containerRef, tabIndex: 0, onKeyDown,
                      className: 'focus:outline-none focus-visible:ring-1 focus-visible:ring-primary/40' },
  }
}

/** The one-line hint shown under a keyboard-enabled grid. */
export const GRID_KEYS_HINT = '⌨ ↑↓ تنقل · مسافة تحديد · Enter تأكيد · M مطابقة · Ctrl+A تحديد الكل'
