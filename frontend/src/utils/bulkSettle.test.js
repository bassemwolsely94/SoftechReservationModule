import { describe, it, expect, vi } from 'vitest'
import { settleBulk, countsToResult } from './bulkSettle'

const sel = () => ({ setOnly: vi.fn(), clear: vi.fn() })

describe('settleBulk', () => {
  it('keeps failed ticked, marks done rows, returns reasons by key', () => {
    const selection = sel()
    const acted = { mark: vi.fn() }
    const rows = { 1: { id: 1 }, 3: { id: 3 } }
    const out = settleBulk({ done: [1, 3], failed: [{ id: 2, detail: 'x' }] }, {
      selection, acted, rowOf: k => rows[k], doneResult: 'approved', doneRow: r => ({ ...r, status: 'approved' }),
    })
    expect(selection.setOnly).toHaveBeenCalledWith([2])
    expect(acted.mark).toHaveBeenCalledTimes(2)
    expect(acted.mark).toHaveBeenCalledWith(1, 'approved', { id: 1, status: 'approved' })
    expect(acted.mark).toHaveBeenCalledWith(3, 'approved', { id: 3, status: 'approved' })
    expect(out).toEqual({ 2: 'x' })
  })
  it('works without acted and without doneRow', () => {
    const selection = sel()
    const acted = { mark: vi.fn() }
    settleBulk({ done: [1], failed: [] }, { selection, acted, rowOf: () => undefined, doneResult: 'ok' })
    expect(acted.mark).toHaveBeenCalledWith(1, 'ok', undefined)
    settleBulk({ done: [1], failed: [] }, { selection, acted: null, rowOf: () => ({}), doneResult: 'ok' })
    expect(selection.setOnly).toHaveBeenLastCalledWith([])
  })
  it('counts-only partial result clears ticks and marks nothing', () => {
    const selection = sel()
    const acted = { mark: vi.fn() }
    const res = countsToResult([1, 2, 3], { ok: 2, skipped: 1 })
    expect(res.partial).toEqual({ ok: 2, skipped: 1 })
    expect(settleBulk(res, { selection, acted, rowOf: () => ({}), doneResult: 'x' })).toEqual({})
    expect(selection.clear).toHaveBeenCalled()
    expect(acted.mark).not.toHaveBeenCalled()
  })
})

describe('countsToResult', () => {
  it('all sent keys done when nothing skipped or failed', () => {
    expect(countsToResult([1, 2], { ok: 2 })).toEqual({ done: [1, 2], failed: [] })
  })
  it('falls back to done/updated and folds failed into skipped', () => {
    expect(countsToResult([1, 2, 3], { updated: 1, skipped: 1, failed: 1 }).partial).toEqual({ ok: 1, skipped: 2 })
    expect(countsToResult([1], { done: 0, failed: 1 }).partial).toEqual({ ok: 0, skipped: 1 })
  })
})
