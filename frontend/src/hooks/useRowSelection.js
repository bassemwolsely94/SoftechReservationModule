/**
 * useRowSelection — ticked rows for bulk actions: tri-state header, Shift ranges, pruning, filter reset.
 *
 *   const sel = useRowSelection({ rows, getKey: r => r.id, isSelectable: r => r.status === 'pending', resetKey: filterSig })
 *   <input type="checkbox" {...sel.headerProps} />                 // ☐ none · ▣ some (indeterminate) · ☑ all
 *   <input type="checkbox" {...sel.boxProps(row)} />               // click toggles; Shift+click ticks a range
 *   useGridKeyboard({ rows, getKey, ...sel.kbProps })              // Space, Ctrl+A, Shift+↑/↓
 *   sel.selected (Set) · sel.count · sel.total · sel.clear() · sel.setOnly(keys) · sel.clearedNote
 *
 *   getKey       must be stable (module-level or useCallback) — it feeds memos, like useActedRows.
 *   isSelectable rows that return false can't be ticked, are skipped by ranges and ignored by the header.
 *   selected     always pruned to keys present in `rows` and selectable, so a vanished row is never sent.
 *   anchor       the last row toggled WITHOUT Shift; a Shift toggle doesn't move it. If it left `rows`,
 *                Shift+click is a plain toggle and the clicked row becomes the anchor.
 *   visibleRows  optional (default `rows`): the rows a client-side view shows, in their shown order. The header box,
 *                selectVisible, Shift ranges and `total` act on these; `rows` still governs pruning, `selected` and
 *                `count`, so ticks on lines the view hides survive. `total` = visible selectable ∪ ticked, so
 *                «count من total» never reads «5 من 3». Needs a stable identity (useMemo) like `rows`.
 *   resetKey     change it (filters, search, page) to clear every tick; if any were ticked `clearedNote`
 *                shows for 4 s.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

const CLEARED_NOTE = 'تم إلغاء التحديد بعد تغيير الفلتر'
const NOTE_MS = 4000
const EMPTY = new Set()
const noop = () => {}
const always = () => true

export default function useRowSelection({ rows, visibleRows, getKey, isSelectable = always, resetKey }) {
  const list = useMemo(() => rows || [], [rows])
  const vis = useMemo(() => visibleRows || list, [visibleRows, list])
  const [state, setState] = useState({ resetKey, keys: EMPTY, anchor: null, note: false })

  // selectable keys in the current row order
  const order = useMemo(() => list.filter(isSelectable).map(getKey), [list, getKey, isSelectable])
  const orderSet = useMemo(() => new Set(order), [order])
  const visOrder = useMemo(() => (visibleRows ? vis.filter(isSelectable).map(getKey) : order), [visibleRows, vis, order, getKey, isSelectable])

  const fresh = state.resetKey === resetKey
  const selected = useMemo(() => {
    if (!fresh) return EMPTY
    const out = new Set()
    state.keys.forEach(k => { if (orderSet.has(k)) out.add(k) })
    return out
  }, [fresh, state.keys, orderSet])

  // what was visibly ticked before this render: rows may change in the same render as resetKey
  const lastCount = useRef(0)
  // resetKey changed: forget the ticks (no effect needed); say so if there were any
  if (!fresh) {
    setState({ resetKey, keys: EMPTY, anchor: null, note: lastCount.current > 0 || state.note })
    lastCount.current = 0
  } else {
    lastCount.current = selected.size
  }

  const note = fresh && state.note
  useEffect(() => {
    if (!note) return undefined
    const t = setTimeout(() => setState(s => (s.resetKey === resetKey ? { ...s, note: false } : s)), NOTE_MS)
    return () => clearTimeout(t)
  }, [note, resetKey])

  // latest rows for the callbacks, so they stay stable between renders
  const live = useRef({ list, vis, getKey, isSelectable })
  live.current = { list, vis, getKey, isSelectable }

  // apply fn(set, order, indexOf) to the pruned selection
  const update = useCallback(fn => setState(s => {
    const { list: l, vis: v, getKey: gk, isSelectable: sel } = live.current
    const ord = l.filter(sel).map(gk)
    const ordSet = new Set(ord)
    const base = new Set()
    if (s.resetKey === resetKey) s.keys.forEach(k => { if (ordSet.has(k)) base.add(k) })
    const anchor = s.resetKey === resetKey ? s.anchor : null
    const visKeys = v.map(gk)
    const next = fn(base, anchor, visKeys, ordSet, visKeys.filter(k => ordSet.has(k)))
    return { resetKey, keys: next.keys, anchor: next.anchor, note: false }
  }), [resetKey])

  // tick/untick every selectable row between two keys, in row order
  const applyRange = (set, allKeys, ordSet, a, b, on) => {
    const i = allKeys.indexOf(a)
    const j = allKeys.indexOf(b)
    const [lo, hi] = i < j ? [i, j] : [j, i]
    for (let n = lo; n <= hi; n++) {
      const k = allKeys[n]
      if (!ordSet.has(k)) continue
      if (on) set.add(k); else set.delete(k)
    }
  }

  const toggle = useCallback((key, { shift = false } = {}) => update((set, anchor, allKeys, ordSet) => {
    if (!ordSet.has(key)) return { keys: set, anchor }
    const on = !set.has(key)
    if (shift && anchor != null && allKeys.includes(anchor)) {
      applyRange(set, allKeys, ordSet, anchor, key, on)
      return { keys: set, anchor }
    }
    if (on) set.add(key); else set.delete(key)
    return { keys: set, anchor: key }
  }), [update])

  const extendTo = useCallback(key => update((set, anchor, allKeys, ordSet) => {
    if (!ordSet.has(key)) return { keys: set, anchor }
    if (anchor != null && allKeys.includes(anchor)) {
      applyRange(set, allKeys, ordSet, anchor, key, true)
      return { keys: set, anchor }
    }
    set.add(key)
    return { keys: set, anchor: key }
  }), [update])

  const selectVisible = useCallback(() => update((set, anchor, _all, _ord, visSel) => {
    if (visSel.length > 0 && visSel.every(k => set.has(k))) {
      visSel.forEach(k => set.delete(k))
      return { keys: set, anchor: null }
    }
    visSel.forEach(k => set.add(k))
    return { keys: set, anchor }
  }), [update])

  const clear = useCallback(() => update(() => ({ keys: new Set(), anchor: null })), [update])

  const setOnly = useCallback(keys => update((_set, _a, _all, ordSet) => {
    const next = new Set()
    for (const k of keys || []) if (ordSet.has(k)) next.add(k)
    return { keys: next, anchor: null }
  }), [update])

  const isSelected = useCallback(key => selected.has(key), [selected])

  const count = selected.size
  // visible selectable rows plus ticks the view hides (equals the selectable rows when visibleRows is omitted)
  const total = visibleRows ? new Set([...visOrder, ...selected]).size : order.length
  const visTicked = visOrder.filter(k => selected.has(k)).length
  const headerState = visTicked === 0 ? 'none' : visTicked === visOrder.length ? 'all' : 'some'

  const headerRef = useCallback(el => { if (el) el.indeterminate = headerState === 'some' }, [headerState])
  const headerProps = {
    checked: headerState === 'all',
    ref: headerRef,
    onChange: selectVisible,
    disabled: visOrder.length === 0,
    'aria-checked': headerState === 'some' ? 'mixed' : headerState === 'all',
  }

  const boxProps = row => {
    const key = getKey(row)
    return {
      checked: selected.has(key),
      disabled: !isSelectable(row),
      onClick: e => toggle(key, { shift: !!e?.shiftKey }),
      onChange: noop,
    }
  }

  const kbProps = {
    onToggle: row => toggle(getKey(row)),
    onSelectAll: selectVisible,
    onExtend: (_from, to) => extendTo(to),
  }

  return {
    selected, count, total, isSelected, toggle, extendTo, selectVisible, clear, setOnly,
    headerState, headerProps, boxProps, kbProps, clearedNote: note ? CLEARED_NOTE : null,
  }
}
