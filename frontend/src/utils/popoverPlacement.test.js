import { describe, expect, it } from 'vitest'
import { placePopover } from './popoverPlacement'

const VP = { width: 1200, height: 800 }
const rect = (left, top, width = 80, height = 30) => ({ left, top, width, height, right: left + width, bottom: top + height })

describe('placePopover', () => {
  it('opens below, aligned to the anchor start (RTL: right edges match)', () => {
    const p = placePopover(rect(600, 100), { width: 280, height: 300 }, VP)
    expect(p.placement).toBe('bottom')
    expect(p.top).toBe(134)
    expect(p.left).toBe(680 - 280)
  })

  it('flips above when there is no room below and more room above', () => {
    const p = placePopover(rect(600, 700), { width: 280, height: 300 }, VP)
    expect(p.placement).toBe('top')
    expect(p.top).toBe(700 - 4 - 300)
  })

  it('never runs off the left edge (the /purchasing export menu case)', () => {
    const p = placePopover(rect(40, 100), { width: 280, height: 200 }, VP)
    expect(p.left).toBe(8)
  })

  it('never runs off the right edge', () => {
    const p = placePopover(rect(1150, 100), { width: 280, height: 200 }, VP, 'bottom-end')
    expect(p.left).toBe(1200 - 280 - 8)
  })

  it('a panel taller than the window starts at the top margin', () => {
    const p = placePopover(rect(600, 400), { width: 280, height: 1000 }, VP)
    expect(p.top).toBe(8)
  })

  it('bottom-end aligns the panel to the anchor end (RTL: left edges match)', () => {
    const p = placePopover(rect(600, 100), { width: 280, height: 200 }, VP, 'bottom-end')
    expect(p.left).toBe(600)
  })
})
