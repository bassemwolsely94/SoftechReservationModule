import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { render, act, cleanup } from '@testing-library/react'
import useKeepPlace from './useKeepPlace'
import useFillHeight from './useFillHeight'

const ROW_H = 30
const TOP = 100
const NOTE = 'تم الرجوع لأول القائمة'
let latest

// jsdom has no layout: container top is 100, rows are 30 px high and move with scrollTop
function Harness({ rows, resetKey = 'a', persistKey }) {
  const holder = Harness.ref || (Harness.ref = { current: null })
  latest = useKeepPlace({ containerRef: holder, rows, getKey: r => r, resetKey, persistKey })
  return (
    <div
      data-testid="box"
      ref={el => {
        holder.current = el
        if (el) el.getBoundingClientRect = () => ({ top: TOP, bottom: TOP + 400, height: 400 })
      }}
    >
      {rows.map(k => (
        <div
          key={k}
          data-row-key={k}
          ref={el => {
            if (!el) return
            el.getBoundingClientRect = () => {
              const box = holder.current
              const idx = Array.from(box.children).indexOf(el)
              const top = TOP + idx * ROW_H - box.scrollTop
              return { top, bottom: top + ROW_H, height: ROW_H }
            }
          }}
        >
          {k}
        </div>
      ))}
    </div>
  )
}

const ten = ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J']

beforeEach(() => {
  Harness.ref = null
  sessionStorage.clear()
})
afterEach(() => { cleanup(); vi.useRealTimers() })

describe('useKeepPlace', () => {
  it('keeps the anchor row at the same offset when a row above it is removed', () => {
    const { getByTestId, rerender } = render(<Harness rows={ten} />)
    const box = getByTestId('box')
    box.scrollTop = 100 // D is the first visible row, 10 px above the top
    rerender(<Harness rows={ten.filter(k => k !== 'A')} />)
    expect(box.scrollTop).toBe(70)
  })

  it('uses the nearest surviving row when the anchor is gone', () => {
    const { getByTestId, rerender } = render(<Harness rows={ten} />)
    const box = getByTestId('box')
    box.scrollTop = 100 // anchor D, offset -10
    rerender(<Harness rows={ten.filter(k => k !== 'D')} />)
    // E now sits where D was: no scroll change needed
    expect(box.scrollTop).toBe(100)
    // E is now the anchor; removing it too leaves F sitting where E was
    rerender(<Harness rows={ten.filter(k => !['D', 'E'].includes(k))} />)
    expect(box.scrollTop).toBe(100)
    // a row removed above the surviving anchor still shifts it by one row
    rerender(<Harness rows={ten.filter(k => !['A', 'D', 'E'].includes(k))} />)
    expect(box.scrollTop).toBe(70)
  })

  it('goes to the top on a resetKey change and shows the note for 3 s', () => {
    vi.useFakeTimers()
    const { getByTestId, rerender } = render(<Harness rows={ten} resetKey="a" />)
    const box = getByTestId('box')
    box.scrollTop = 120
    rerender(<Harness rows={ten} resetKey="b" />)
    expect(box.scrollTop).toBe(0)
    expect(latest.resetNote).toBe(NOTE)
    act(() => { vi.advanceTimersByTime(3100) })
    expect(latest.resetNote).toBeNull()
  })

  it('lands at the top when the re-sorted rows arrive after resetKey changed', () => {
    const { getByTestId, rerender } = render(<Harness rows={ten} resetKey="a" />)
    const box = getByTestId('box')
    box.scrollTop = 120
    rerender(<Harness rows={ten} resetKey="b" />) // old rows still shown (keepPreviousData)
    expect(box.scrollTop).toBe(0)
    rerender(<Harness rows={[...ten.slice(1), 'A']} resetKey="b" />) // A moved to the end
    expect(box.scrollTop).toBe(0)
  })

  it('restores the place after unmount + remount when persistKey is given', () => {
    const first = render(<Harness rows={ten} persistKey="t1" />)
    const box = first.getByTestId('box')
    box.scrollTop = 120 // E is the first visible row, exactly at the top
    act(() => { box.dispatchEvent(new Event('scroll')) })
    first.unmount()
    Harness.ref = null
    const second = render(<Harness rows={ten} persistKey="t1" />)
    expect(second.getByTestId('box').scrollTop).toBe(120)
  })
})

describe('useFillHeight', () => {
  function Fill() {
    const holder = Fill.ref || (Fill.ref = { current: null })
    const { height } = useFillHeight(holder, { gap: 16, min: 280 })
    return (
      <div
        data-testid="f"
        style={{ height }}
        ref={el => {
          holder.current = el
          if (el) el.getBoundingClientRect = () => ({ top: Fill.top })
        }}
      />
    )
  }
  it('fills the viewport below the table top and recalculates on resize', () => {
    Fill.ref = null
    Fill.top = 300
    window.innerHeight = 900
    const { getByTestId } = render(<Fill />)
    expect(getByTestId('f').style.height).toBe('584px')
    window.innerHeight = 1000
    act(() => { window.dispatchEvent(new Event('resize')) })
    expect(getByTestId('f').style.height).toBe('684px')
  })
  it('never goes below min', () => {
    Fill.ref = null
    Fill.top = 800
    window.innerHeight = 900
    const { getByTestId } = render(<Fill />)
    expect(getByTestId('f').style.height).toBe('280px')
  })
})
