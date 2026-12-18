/**
 * useColumnOrder(gridKey, columns) — per-user column order for one grid, saved on the server
 * (/api/personal/grid-layouts/<grid>/, own data only).
 *
 *   const columns = [{ key: 'code', … }, { key: 'name', … }, { key: 'sel', pinned: true }]
 *   const co = useColumnOrder('purchasing.network', columns)
 *   <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
 *   {co.ordered.map(c => <SortTh key={c.key} {...headerProps(c.key)} colProps={co.colProps(c.key)}
 *                                dropTarget={co.dropTarget}>{c.label}</SortTh>)}
 *   …and the cells: co.ordered.map(c => <td key={c.key}>{c.cell(row)}</td>)
 *
 * Drag a header onto another to move it there; Alt+← / Alt+→ moves the focused header one step
 * (RTL: ← = toward the end). Enter / Space stay with the sort button. One PUT 600 ms after the
 * last move (flushed on unmount); `reset()` deletes the saved order. A failed load = default order.
 * Moves go straight into the shared query cache, so two tables on one screen with the same gridKey
 * (one per bucket / per plan) always show the same order.
 * Exports never follow this order — they keep their fixed columns.
 */
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { gridLayoutApi } from '../api/client'
import { mergeOrder, moveKey, shiftKey } from '../utils/columnOrder'

const SAVE_DELAY_MS = 600

export default function useColumnOrder(gridKey, columns) {
  const qc = useQueryClient()
  const queryKey = useMemo(() => ['grid-layout', gridKey], [gridKey])
  const { data: saved } = useQuery({
    queryKey,
    queryFn: () => gridLayoutApi.get(gridKey).then(r => (Array.isArray(r.data?.order) ? r.data.order : [])),
    enabled: !!gridKey,
    staleTime: 60 * 60_000,
    retry: false,
    refetchOnWindowFocus: false,
  })

  // callers usually rebuild `columns` every render: memo on its content (keys + pinned flags)
  const sig = JSON.stringify((columns || []).map(c => [c.key, !!c.pinned]))
  const shape = useMemo(() => JSON.parse(sig).map(([key, pinned]) => ({ key, pinned })), [sig])
  const defaultKeys = useMemo(() => shape.map(c => c.key), [shape])
  const pinnedKeys = useMemo(() => shape.filter(c => c.pinned).map(c => c.key), [shape])

  // `local` shows a move in this table at once; the shared cache carries it to every other table with
  // this gridKey, and whenever the cache changes (here or there) it takes over again
  const [local, setLocal] = useState(null)
  useEffect(() => { setLocal(null) }, [saved])
  const order = useMemo(() => mergeOrder(local ?? (saved && saved.length ? saved : null), shape), [local, saved, shape])
  const orderRef = useRef(order)
  orderRef.current = order

  const byKey = {}
  for (const c of columns || []) byKey[c.key] = c
  const ordered = order.map(k => byKey[k]).filter(Boolean)
  const isCustom = order.join('|') !== defaultKeys.join('|')

  // ── debounced save ──
  const timer = useRef(null)
  const pending = useRef(null)
  const gridRef = useRef(gridKey)
  gridRef.current = gridKey
  const flush = useCallback(() => {
    clearTimeout(timer.current)
    timer.current = null
    const next = pending.current
    pending.current = null
    if (!next || !gridRef.current) return
    Promise.resolve(gridLayoutApi.put(gridRef.current, next)).catch(() => {}) // order still holds this session
  }, [])
  useEffect(() => flush, [flush])

  const apply = useCallback(next => {
    if (next === orderRef.current) return
    orderRef.current = next
    setLocal(next)
    qc.cancelQueries({ queryKey }, { revert: false }) // a load still in flight must not overwrite the move
    qc.setQueryData(queryKey, next) // every table with this gridKey re-renders with it
    pending.current = next
    clearTimeout(timer.current)
    timer.current = setTimeout(flush, SAVE_DELAY_MS)
  }, [flush, qc, queryKey])

  const reset = useCallback(() => {
    clearTimeout(timer.current)
    timer.current = null
    pending.current = null
    setLocal(defaultKeys) // shown at once; the emptied cache takes over right after
    qc.cancelQueries({ queryKey }, { revert: false })
    qc.setQueryData(queryKey, [])
    if (gridKey) Promise.resolve(gridLayoutApi.reset(gridKey)).catch(() => {})
  }, [qc, queryKey, gridKey, defaultKeys])

  // after a keyboard move React re-inserts the header and the browser may drop focus: put it back
  const refocus = useRef(null)
  useLayoutEffect(() => {
    const r = refocus.current
    refocus.current = null
    if (!r?.row) return
    const th = Array.from(r.row.children).find(el => el.getAttribute('data-col') === r.key)
    const target = (r.onButton && th?.querySelector('button')) || th
    if (target && document.activeElement !== target) target.focus()
  }, [order])

  // ── drag + keyboard props for a header ──
  const dragged = useRef(null)
  const [dropTarget, setDropTarget] = useState(null)
  const pinnedSet = useMemo(() => new Set(pinnedKeys), [pinnedKeys])

  const colProps = useCallback(key => {
    if (pinnedSet.has(key) || !defaultKeys.includes(key)) return { 'data-col': key, draggable: false }
    return {
      'data-col': key,
      draggable: true,
      'aria-roledescription': 'عمود قابل للنقل',
      onDragStart: e => {
        dragged.current = key
        if (e?.dataTransfer) {
          e.dataTransfer.effectAllowed = 'move'
          try { e.dataTransfer.setData('text/plain', key) } catch { /* some browsers refuse; the ref is enough */ }
        }
      },
      onDragOver: e => {
        if (!dragged.current || dragged.current === key) return
        e.preventDefault()
        if (e.dataTransfer) e.dataTransfer.dropEffect = 'move'
        setDropTarget(t => (t === key ? t : key))
      },
      onDrop: e => {
        e.preventDefault()
        const from = dragged.current
        dragged.current = null
        setDropTarget(null)
        if (from && from !== key) apply(moveKey(orderRef.current, from, key, pinnedKeys))
      },
      onDragEnd: () => {
        dragged.current = null
        setDropTarget(null)
      },
      onKeyDown: e => {
        if (!e.altKey || (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight')) return
        e.preventDefault() // Alt+← is also the browser's Back
        e.stopPropagation() // and never a keyboard-grid move
        refocus.current = { row: e.currentTarget?.closest?.('tr'), key,
                            onButton: !!e.target?.closest?.('button') }
        apply(shiftKey(orderRef.current, key, e.key === 'ArrowLeft' ? 1 : -1, pinnedKeys))
      },
    }
  }, [apply, defaultKeys, pinnedKeys, pinnedSet])

  return { ordered, colProps, isCustom, reset, dropTarget }
}
