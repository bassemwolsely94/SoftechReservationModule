import { describe, it, expect } from 'vitest'
import { renderHook, act } from '@testing-library/react'
import { mergeActed } from '../utils/actedRows'
import useActedRows from './useActedRows'

const getKey = r => String(r.id)
const row = (id, status = 'pending') => ({ id, status })
const keys = rows => rows.map(getKey)

describe('mergeActed', () => {
  it('re-inserts an acted row missing from the server list at its previous index', () => {
    const acted = new Map([['2', { row: row(2, 'approved'), result: 'approved' }]])
    const out = mergeActed(['1', '2', '3'], [row(1), row(3)], acted, getKey)
    expect(keys(out)).toEqual(['1', '2', '3'])
    expect(out[1].status).toBe('approved')
  })

  it('uses the server row when it is present', () => {
    const acted = new Map([['2', { row: row(2, 'approved'), result: 'approved' }]])
    const out = mergeActed(['1', '2'], [row(1), row(2, 'rejected')], acted, getKey)
    expect(out[1].status).toBe('rejected')
  })

  it('keeps several missing acted rows in place', () => {
    const acted = new Map([
      ['1', { row: row(1, 'approved'), result: 'approved' }],
      ['3', { row: row(3, 'rejected'), result: 'rejected' }],
    ])
    expect(keys(mergeActed(['1', '2', '3', '4'], [row(2), row(4)], acted, getKey))).toEqual(['1', '2', '3', '4'])
  })
})

describe('useActedRows', () => {
  const setup = (initial, resetKey = 'a') =>
    renderHook(p => useActedRows({ rows: p.rows, getKey, resetKey: p.resetKey }), {
      initialProps: { rows: initial, resetKey },
    })

  it('keeps an approved row in place after the refetch drops it', () => {
    const { result, rerender } = setup([row(1), row(2), row(3)])
    act(() => result.current.mark('2', 'approved', row(2, 'approved')))
    rerender({ rows: [row(1), row(3)], resetKey: 'a' })
    expect(keys(result.current.rows)).toEqual(['1', '2', '3'])
    expect(result.current.actedOf('2').result).toBe('approved')
  })

  it('reconciles when the server row status differs from the marked one (RF1)', () => {
    const { result, rerender } = setup([row(1), row(2)])
    act(() => result.current.mark('2', 'approved', row(2, 'approved')))
    rerender({ rows: [row(1), row(2, 'rejected')], resetKey: 'a' })
    expect(result.current.rows[1].status).toBe('rejected')
    expect(result.current.actedOf('2')).toBeUndefined()
  })

  it('keeps two marks made before any refetch (RF2)', () => {
    const { result, rerender } = setup([row(1), row(2), row(3)])
    act(() => result.current.mark('1', 'approved', row(1, 'approved')))
    act(() => result.current.mark('2', 'rejected', row(2, 'rejected')))
    rerender({ rows: [row(3)], resetKey: 'a' })
    expect(keys(result.current.rows)).toEqual(['1', '2', '3'])
    expect(result.current.actedOf('1').result).toBe('approved')
    expect(result.current.actedOf('2').result).toBe('rejected')
  })

  it('drops acted rows when resetKey changes', () => {
    const { result, rerender } = setup([row(1), row(2)])
    act(() => result.current.mark('2', 'approved', row(2, 'approved')))
    rerender({ rows: [row(1)], resetKey: 'a' })
    rerender({ rows: [row(1)], resetKey: 'b' })
    expect(keys(result.current.rows)).toEqual(['1'])
    expect(result.current.actedOf('2')).toBeUndefined()
  })

  it('clear() drops acted rows', () => {
    const { result, rerender } = setup([row(1), row(2)])
    act(() => result.current.mark('2', 'approved', row(2, 'approved')))
    rerender({ rows: [row(1)], resetKey: 'a' })
    act(() => result.current.clear())
    expect(keys(result.current.rows)).toEqual(['1'])
  })

  it('unmark(key, row) replaces the row in place, as after an undo', () => {
    const { result, rerender } = setup([row(1), row(2), row(3)])
    act(() => result.current.mark('2', 'approved', row(2, 'approved')))
    rerender({ rows: [row(1), row(3)], resetKey: 'a' })
    act(() => result.current.unmark('2', row(2, 'pending')))
    expect(keys(result.current.rows)).toEqual(['1', '2', '3'])
    expect(result.current.rows[1].status).toBe('pending')
    expect(result.current.actedOf('2')).toBeUndefined()
  })

  it('unmark(key) without a row forgets it', () => {
    const { result, rerender } = setup([row(1), row(2)])
    act(() => result.current.mark('2', 'approved', row(2, 'approved')))
    rerender({ rows: [row(1)], resetKey: 'a' })
    act(() => result.current.unmark('2'))
    expect(keys(result.current.rows)).toEqual(['1'])
  })
})
