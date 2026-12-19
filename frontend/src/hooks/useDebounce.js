/**
 * useDebounce(value, delay = 350) — the value, delayed (moved here from ProductCatalogPage, same behaviour).
 *
 * useDebouncedInput(value, onCommit, delay = 350) → [text, setText, reset] — a search box that sends its text to the
 * screen's filter state `delay` ms after the last key:
 *   text      what the box shows — typing shows at once.
 *   onCommit  receives the settled text (pass a stable function: a setState or a useCallback).
 *   value     the committed filter value. If it changes from outside (a saved view, «مسح الفلاتر»), the box follows.
 *   reset(v)  empty (or set) the box now and drop anything typed but not yet sent, so no late search arrives after a
 *             clear. Call it wherever the screen clears its filters.
 */
import { useCallback, useEffect, useRef, useState } from 'react'

export default function useDebounce(value, delay = 350) {
  const [debounced, setDebounced] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setDebounced(value), delay)
    return () => clearTimeout(t)
  }, [value, delay])
  return debounced
}

export function useDebouncedInput(value, onCommit, delay = 350) {
  const [text, setText] = useState(value)
  const sent = useRef(value)          // the last value this box and the committed filter agreed on

  useEffect(() => {
    if (value !== sent.current) { sent.current = value; setText(value) }
  }, [value])

  useEffect(() => {
    if (text === sent.current) return undefined
    const t = setTimeout(() => { sent.current = text; onCommit(text) }, delay)
    return () => clearTimeout(t)
  }, [text, delay, onCommit])

  const reset = useCallback((v = '') => { sent.current = v; setText(v) }, [])
  return [text, setText, reset]
}
