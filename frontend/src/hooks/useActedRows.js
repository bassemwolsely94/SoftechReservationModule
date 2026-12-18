/**
 * useActedRows — a row the user acted on stays visible, in its place, after the server list drops it.
 *
 *   const acted = useActedRows({ rows: serverRows, getKey: r => String(r.id), resetKey: filterSig })
 *   acted.mark(id, 'approved', { ...row, status: 'approved' })   // after the action succeeds
 *   acted.unmark(id, restoredRow)                                // after an undo (omit the row to forget it)
 *   acted.actedOf(id)  → { result, row } | undefined             // for the row's acted styling
 *   {acted.rows.map(…)}                                          // server rows + acted rows in place
 *
 *   result    a string the screen chooses ('approved' | 'rejected' …)
 *   row       the row as it looks after the action; its `status` is compared with the server row's:
 *             once the server returns the row in a status that is neither this one nor the one it had when
 *             marked, the server's row wins and the acted mark is dropped (RF1).
 *   resetKey  change it (filters, page, search) to forget every acted row; clear() does the same.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { mergeActed } from '../utils/actedRows'

const EMPTY = new Map()

export default function useActedRows({ rows, getKey, resetKey }) {
  const [state, setState] = useState({ resetKey, map: EMPTY })
  const acted = state.resetKey === resetKey ? state.map : EMPTY
  const prev = useRef({ resetKey, keys: [] })
  const serverRows = useMemo(() => rows || [], [rows])
  const serverRef = useRef(serverRows)
  serverRef.current = serverRows

  const merged = useMemo(
    () => mergeActed(prev.current.resetKey === resetKey ? prev.current.keys : [], serverRows, acted, getKey),
    [serverRows, acted, getKey, resetKey],
  )

  useEffect(() => {
    prev.current = { resetKey, keys: merged.map(getKey) }
  }, [merged, getKey, resetKey])

  // RF1: the server now has the row in another state than the one we marked, so the server wins.
  useEffect(() => {
    if (acted.size === 0) return
    const byKey = new Map(serverRows.map(r => [getKey(r), r]))
    let drop = null
    acted.forEach((entry, key) => {
      const server = byKey.get(key)
      if (!server) return
      // A server row still in the state it had when we marked it is just not refetched yet: keep the mark.
      const changed = server.status !== entry.row?.status && server.status !== entry.baseStatus
      if (entry.result === undefined || changed) (drop ||= []).push(key)
    })
    if (drop) {
      setState(s => {
        const map = new Map(s.resetKey === resetKey ? s.map : EMPTY)
        drop.forEach(k => map.delete(k))
        return { resetKey, map }
      })
    }
  }, [serverRows, acted, getKey, resetKey])

  const update = useCallback(fn => setState(s => {
    const map = new Map(s.resetKey === resetKey ? s.map : EMPTY)
    fn(map)
    return { resetKey, map }
  }), [resetKey])

  const mark = useCallback((key, result, row) => {
    const baseStatus = serverRef.current.find(r => getKey(r) === key)?.status
    update(m => m.set(key, { row, result, baseStatus }))
  }, [update, getKey])
  const unmark = useCallback((key, row) => update(m => {
    if (row) m.set(key, { row, result: undefined })
    else m.delete(key)
  }), [update])
  const clear = useCallback(() => setState({ resetKey, map: EMPTY }), [resetKey])
  const actedOf = useCallback(key => {
    const e = acted.get(key)
    return e && e.result !== undefined ? { result: e.result, row: e.row } : undefined
  }, [acted])

  return { rows: merged, mark, unmark, actedOf, clear }
}
