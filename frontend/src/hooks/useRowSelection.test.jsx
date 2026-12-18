import { describe, it, expect, afterEach, vi } from 'vitest'
import { renderHook, render, act, cleanup } from '@testing-library/react'
import useRowSelection from './useRowSelection'

afterEach(() => { cleanup(); vi.useRealTimers() })

const ROWS = [{ id: 1 }, { id: 2, locked: true }, { id: 3 }, { id: 4 }]
const getKey = r => r.id
const isSelectable = r => !r.locked
const NOTE = 'تم إلغاء التحديد بعد تغيير الفلتر'

const setup = (rows = ROWS, resetKey = 'a') =>
  renderHook(p => useRowSelection({ rows: p.rows, getKey, isSelectable, resetKey: p.resetKey }), {
    initialProps: { rows, resetKey },
  })
const ids = r => [...r.current.selected].sort()

describe('useRowSelection', () => {
  it('toggle ticks a row and the header goes to some', () => {
    const { result } = setup()
    act(() => result.current.toggle(1))
    expect(result.current.count).toBe(1)
    expect(result.current.isSelected(1)).toBe(true)
    expect(result.current.headerState).toBe('some')
  })

  it('selectVisible ticks every selectable row, then clears', () => {
    const { result } = setup()
    act(() => result.current.selectVisible())
    expect(ids(result)).toEqual([1, 3, 4])
    expect(result.current.headerState).toBe('all')
    expect(result.current.total).toBe(3)
    act(() => result.current.selectVisible())
    expect(result.current.count).toBe(0)
    expect(result.current.headerState).toBe('none')
  })

  it('shift range skips non-selectable rows; anchor stays; target is the clicked row new state', () => {
    const { result } = setup()
    act(() => result.current.toggle(1))
    act(() => result.current.toggle(4, { shift: true }))
    expect(ids(result)).toEqual([1, 3, 4])
    act(() => result.current.toggle(3, { shift: true }))
    expect(ids(result)).toEqual([4])
  })

  it('a refetch that drops a ticked row drops it from selected and count', () => {
    const { result, rerender } = setup()
    act(() => result.current.selectVisible())
    rerender({ rows: ROWS.filter(r => r.id !== 3), resetKey: 'a' })
    expect(ids(result)).toEqual([1, 4])
    expect(result.current.count).toBe(2)
    expect(result.current.total).toBe(2)
  })

  it('shift-click after the anchor row left falls back to a single toggle and re-anchors', () => {
    const { result, rerender } = setup()
    act(() => result.current.toggle(1))
    rerender({ rows: ROWS.filter(r => r.id !== 1), resetKey: 'a' })
    act(() => result.current.toggle(4, { shift: true }))
    expect(ids(result)).toEqual([4])
    act(() => result.current.toggle(4))             // plain toggle off, anchor = 4
    act(() => result.current.toggle(3, { shift: true }))
    expect(ids(result)).toEqual([3, 4])             // anchor 4 .. 3, target = ticked
  })

  it('a resetKey change clears ticks, shows the note for 4 s', () => {
    vi.useFakeTimers()
    const { result, rerender } = setup()
    act(() => result.current.toggle(1))
    rerender({ rows: ROWS, resetKey: 'b' })
    expect(result.current.count).toBe(0)
    expect(ids(result)).toEqual([])
    expect(result.current.clearedNote).toBe(NOTE)
    act(() => { vi.advanceTimersByTime(4000) })
    expect(result.current.clearedNote).toBeNull()
  })

  it('two resetKey changes in a row (filter + page reset) keep the note', () => {
    vi.useFakeTimers()
    const { result, rerender } = setup()
    act(() => result.current.toggle(1))
    rerender({ rows: ROWS, resetKey: 'b' })
    rerender({ rows: ROWS, resetKey: 'c' })
    expect(result.current.clearedNote).toBe(NOTE)
    act(() => { vi.advanceTimersByTime(4000) })
    expect(result.current.clearedNote).toBeNull()
  })

  it('the note shows when rows swap to [] in the same render as the resetKey change', () => {
    const { result, rerender } = setup()
    act(() => result.current.toggle(1))
    rerender({ rows: [], resetKey: 'b' })
    expect(result.current.count).toBe(0)
    expect(result.current.clearedNote).toBe(NOTE)
  })

  it('a resetKey change with nothing ticked shows no note', () => {
    const { result, rerender } = setup()
    rerender({ rows: ROWS, resetKey: 'b' })
    expect(result.current.clearedNote).toBeNull()
  })

  it('ticks survive a refetch with a new rows array and a load-more', () => {
    const { result, rerender } = setup()
    act(() => result.current.toggle(1))
    rerender({ rows: [...ROWS, { id: 5 }], resetKey: 'a' })
    expect(ids(result)).toEqual([1])
    expect(result.current.total).toBe(4)
  })

  it('setOnly replaces the selection (unknown and locked keys ignored)', () => {
    const { result } = setup()
    act(() => result.current.toggle(1))
    act(() => result.current.setOnly([3, 2, 99]))
    expect(ids(result)).toEqual([3])
  })

  it('a locked row cannot be toggled', () => {
    const { result } = setup()
    act(() => result.current.toggle(2))
    expect(result.current.count).toBe(0)
  })

  it('header box: indeterminate on the DOM for some, aria-checked mixed, onChange ticks then clears', () => {
    function Probe() {
      const sel = useRowSelection({ rows: ROWS, getKey, isSelectable, resetKey: 'a' })
      Probe.sel = sel
      return <input type="checkbox" data-testid="h" {...sel.headerProps} />
    }
    const { getByTestId } = render(<Probe />)
    const box = getByTestId('h')
    expect(box.indeterminate).toBe(false)
    act(() => Probe.sel.toggle(1))
    expect(box.indeterminate).toBe(true)
    expect(box.getAttribute('aria-checked')).toBe('mixed')
    act(() => Probe.sel.headerProps.onChange())
    expect(Probe.sel.headerState).toBe('all')
    expect(box.indeterminate).toBe(false)
    expect(box.checked).toBe(true)
    act(() => Probe.sel.headerProps.onChange())
    expect(Probe.sel.count).toBe(0)
  })

  it('header is disabled with no selectable rows and ignores locked rows for the all state', () => {
    const { result } = setup([{ id: 2, locked: true }])
    expect(result.current.headerProps.disabled).toBe(true)
    expect(result.current.headerState).toBe('none')
    const b = setup()
    act(() => b.result.current.selectVisible())
    expect(b.result.current.headerState).toBe('all')   // locked row 2 not counted
  })

  it('extendTo ticks anchor..key; with no anchor ticks just the key', () => {
    const { result } = setup()
    act(() => result.current.toggle(1))
    act(() => result.current.extendTo(4))
    expect(ids(result)).toEqual([1, 3, 4])
    const b = setup()
    act(() => b.result.current.extendTo(3))
    expect(ids(b.result)).toEqual([3])
    act(() => b.result.current.extendTo(4))
    expect(ids(b.result)).toEqual([3, 4])
  })

  it('boxProps and kbProps wire to toggle / selectVisible / extendTo', () => {
    const { result } = setup()
    act(() => result.current.boxProps(ROWS[0]).onClick({ shiftKey: false }))
    expect(ids(result)).toEqual([1])
    expect(result.current.boxProps(ROWS[0]).checked).toBe(true)
    expect(result.current.boxProps(ROWS[1]).disabled).toBe(true)
    act(() => result.current.boxProps(ROWS[3]).onClick({ shiftKey: true }))
    expect(ids(result)).toEqual([1, 3, 4])
    act(() => result.current.clear())
    act(() => result.current.kbProps.onToggle(ROWS[2]))
    expect(ids(result)).toEqual([3])
    act(() => result.current.kbProps.onExtend(3, 4))
    expect(ids(result)).toEqual([3, 4])
    act(() => result.current.kbProps.onSelectAll())
    expect(ids(result)).toEqual([1, 3, 4])
  })
})

describe('useRowSelection visibleRows', () => {
  const ALL = [{ id: 1 }, { id: 2 }, { id: 3 }, { id: 4 }, { id: 5 }]
  const setupVis = (visible) =>
    renderHook(p => useRowSelection({ rows: ALL, visibleRows: p.visible, getKey, resetKey: 'a' }), {
      initialProps: { visible },
    })

  it('a tick on a row the view hides stays in selected and count', () => {
    const { result, rerender } = setupVis([{ id: 1 }, { id: 2 }])
    act(() => result.current.toggle(1))
    rerender({ visible: [{ id: 3 }, { id: 4 }] })
    act(() => result.current.toggle(3))
    expect(ids(result)).toEqual([1, 3])
    expect(result.current.count).toBe(2)
    expect(result.current.total).toBe(3)   // visible 3,4 plus the hidden tick 1
  })

  it('selectVisible ticks only the visible rows and toggles off only them', () => {
    const { result } = setupVis([{ id: 2 }, { id: 3 }])
    act(() => result.current.toggle(5))
    act(() => result.current.selectVisible())
    expect(ids(result)).toEqual([2, 3, 5])
    expect(result.current.headerState).toBe('all')
    act(() => result.current.selectVisible())
    expect(ids(result)).toEqual([5])
    expect(result.current.headerState).toBe('none')
  })

  it('a shift range follows the visibleRows order', () => {
    const { result } = setupVis([{ id: 5 }, { id: 1 }, { id: 3 }, { id: 2 }])
    act(() => result.current.toggle(5))
    act(() => result.current.toggle(3, { shift: true }))
    expect(ids(result)).toEqual([1, 3, 5])
  })

  it('omitting visibleRows behaves as before', () => {
    const { result } = setup()
    act(() => result.current.selectVisible())
    expect(ids(result)).toEqual([1, 3, 4])
    expect(result.current.total).toBe(3)
  })
})
