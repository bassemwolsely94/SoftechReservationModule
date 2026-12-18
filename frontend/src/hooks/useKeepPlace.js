/**
 * useKeepPlace({ containerRef, rows, getKey, resetKey, persistKey }) → { resetNote }
 *
 *   const boxRef = useRef(null)           // the same ref the scroll container (and useGridKeyboard) uses
 *   const { resetNote } = useKeepPlace({ containerRef: boxRef, rows, getKey: r => r.id,
 *                                        resetKey: JSON.stringify([sort, filters]), persistKey: 'purchasing.transfers' })
 *   <div ref={boxRef}> … <tr data-row-key={r.id}> … </div>
 *   {resetNote && <span>{resetNote}</span>}
 *
 * - A refresh (new `rows`) keeps the row you were looking at at the same height on screen: the first
 *   visible row is the anchor; if it is gone, the nearest surviving row below (then above) takes over.
 * - A `resetKey` change (sort / filter) deliberately goes to the top and shows a short note for 3 s.
 * - With `persistKey` the place ({key, offset}) is saved in sessionStorage per resetKey and restored
 *   once when the rows first render (coming back to the screen).
 * Rows must carry `data-row-key={key}`.
 */
import { useEffect, useLayoutEffect, useRef, useState } from 'react'

const RESET_NOTE = 'تم الرجوع لأول القائمة'
const NOTE_MS = 3000
const SAVE_THROTTLE_MS = 250

const cssEsc = k => (typeof CSS !== 'undefined' && CSS.escape ? CSS.escape(k) : String(k).replace(/["\\]/g, '\\$&'))
const findRow = (box, key) => box.querySelector(`[data-row-key="${cssEsc(key)}"]`)

// first row whose bottom is below the container top → { key, offset (row top − container top) }
function readAnchor(box) {
  if (!box) return null
  const top = box.getBoundingClientRect().top
  for (const el of box.querySelectorAll('[data-row-key]')) {
    const r = el.getBoundingClientRect()
    if (r.bottom > top) return { key: el.getAttribute('data-row-key'), offset: r.top - top }
  }
  return null
}

export default function useKeepPlace({ containerRef, rows, getKey, resetKey, persistKey }) {
  const [resetNote, setResetNote] = useState(null)
  const committedRows = useRef(null)   // rows of the last commit
  const prevKeys = useRef([])          // their keys, in order
  const snapshot = useRef(null)        // anchor read from the DOM before the new rows commit
  const lastReset = useRef(resetKey)
  const restored = useRef(false)
  const pendingReset = useRef(false)   // resetKey changed but the re-sorted rows have not arrived yet
  const noteTimer = useRef(null)
  const saveTimer = useRef(null)
  const pendingSave = useRef(null)
  const storageKey = persistKey ? `place:${persistKey}:${resetKey}` : null
  const storageKeyRef = useRef(storageKey)
  storageKeyRef.current = storageKey

  // render phase: the DOM still shows the previous commit, so read the anchor now (idempotent)
  if (rows !== committedRows.current) snapshot.current = readAnchor(containerRef?.current)

  useLayoutEffect(() => {
    const box = containerRef?.current
    const keys = (rows || []).map(getKey).map(String)
    const resetNow = lastReset.current !== resetKey
    lastReset.current = resetKey

    if (box) {
      if (resetNow) {
        box.scrollTop = 0
        pendingReset.current = rows === committedRows.current // old rows still shown: top again when new ones land
        restored.current = true // a new sort/filter never restores an old place
        clearTimeout(noteTimer.current)
        setResetNote(RESET_NOTE)
        noteTimer.current = setTimeout(() => setResetNote(null), NOTE_MS)
      } else if (pendingReset.current && rows !== committedRows.current) {
        pendingReset.current = false
        box.scrollTop = 0
      } else if (!restored.current && keys.length && storageKey) {
        restored.current = true
        let saved = null
        try { saved = JSON.parse(sessionStorage.getItem(storageKey)) } catch { /* ignore */ }
        const el = saved && findRow(box, saved.key)
        if (el) box.scrollTop += el.getBoundingClientRect().top - box.getBoundingClientRect().top - saved.offset
      } else if (snapshot.current && committedRows.current !== null) {
        const { key, offset } = snapshot.current
        const old = prevKeys.current
        const i = old.indexOf(key)
        const alive = new Set(keys)
        let target = null
        if (alive.has(key)) target = key
        else if (i >= 0) {
          for (let d = 1; d < old.length && !target; d++) {
            if (alive.has(old[i + d])) target = old[i + d]
            else if (i - d >= 0 && alive.has(old[i - d])) target = old[i - d]
          }
        }
        const el = target && findRow(box, target)
        if (el) {
          const delta = el.getBoundingClientRect().top - box.getBoundingClientRect().top - offset
          if (delta) box.scrollTop += delta
        }
      }
    }
    committedRows.current = rows
    prevKeys.current = keys
    snapshot.current = null
    // eslint-disable-next-line react-hooks/exhaustive-deps -- runs when the rows / resetKey change only
  }, [rows, resetKey])

  // persist the place on scroll (leading + trailing throttle)
  useEffect(() => {
    const box = containerRef?.current
    if (!box || !persistKey) return undefined
    const write = () => {
      const p = pendingSave.current
      pendingSave.current = null
      if (p) {
        try { sessionStorage.setItem(p.k, JSON.stringify(p.v)) } catch { /* private mode / quota */ }
      }
    }
    const onScroll = () => {
      const a = readAnchor(box)
      if (!a || !storageKeyRef.current) return
      pendingSave.current = { k: storageKeyRef.current, v: a }
      if (saveTimer.current) return
      write()
      saveTimer.current = setTimeout(() => { saveTimer.current = null; write() }, SAVE_THROTTLE_MS)
    }
    box.addEventListener('scroll', onScroll, { passive: true })
    return () => {
      box.removeEventListener('scroll', onScroll)
      clearTimeout(saveTimer.current)
      saveTimer.current = null
      write()
    }
  }, [containerRef, persistKey, rows && rows.length > 0]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => () => clearTimeout(noteTimer.current), [])

  return { resetNote }
}
