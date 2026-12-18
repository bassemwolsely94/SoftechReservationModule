/**
 * useFillHeight(ref, { gap = 16, min = 280, deps = [] }) → { height }
 *
 *   const boxRef = useRef(null)
 *   const { height } = useFillHeight(boxRef)
 *   <div ref={boxRef} style={{ height, overflow: 'auto' }}>…table…</div>
 *
 * Gives the element the viewport height that is left below its top edge (minus `gap`), never less
 * than `min`, so the table is the only thing that scrolls. Recalculated on window resize and when
 * `deps` change (e.g. a filter bar that wraps to a second line).
 */
import { useCallback, useLayoutEffect, useState } from 'react'

export default function useFillHeight(ref, { gap = 16, min = 280, deps = [] } = {}) {
  const [height, setHeight] = useState(min)

  const measure = useCallback(() => {
    const el = ref?.current
    if (!el) return
    const top = el.getBoundingClientRect().top
    setHeight(Math.max(min, Math.round(window.innerHeight - top - gap)))
  }, [ref, gap, min])

  useLayoutEffect(measure, [measure, ...deps])
  useLayoutEffect(() => {
    window.addEventListener('resize', measure)
    return () => window.removeEventListener('resize', measure)
  }, [measure])

  return { height }
}
