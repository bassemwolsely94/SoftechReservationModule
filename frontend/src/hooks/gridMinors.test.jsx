// Wave-4 deferred minors: repeated tables sharing one grid key stay in step; editable sorted tables
// keep a row in place when its value changes (stableBy).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, renderHook, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

vi.mock('../api/client', () => ({
  gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() },
}))
const { gridLayoutApi } = await import('../api/client')
const { default: useColumnOrder } = await import('./useColumnOrder')
const { default: useSortableRows } = await import('./useSortableRows')

const COLS = [{ key: 'code' }, { key: 'name' }, { key: 'stock' }]

beforeEach(() => {
  vi.clearAllMocks()
  gridLayoutApi.get.mockResolvedValue({ data: { order: [] } })
  gridLayoutApi.put.mockResolvedValue({ data: {} })
  gridLayoutApi.reset.mockResolvedValue({})
})
afterEach(() => cleanup())

describe('two tables with the same grid key on one screen', () => {
  function useTwo() {
    return { a: useColumnOrder('test.shared', COLS), b: useColumnOrder('test.shared', COLS) }
  }
  const wrap = () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const W = ({ children }) => <QueryClientProvider client={qc}>{children}</QueryClientProvider>
    W.displayName = "Wrap"
    return W
  }

  it('a move in one table shows in the other at once', async () => {
    const { result } = renderHook(useTwo, { wrapper: wrap() })
    await waitFor(() => expect(gridLayoutApi.get).toHaveBeenCalled())
    act(() => result.current.a.colProps('code').onKeyDown({ altKey: true, key: 'ArrowLeft', preventDefault() {}, stopPropagation() {}, currentTarget: null, target: null }))
    expect(result.current.a.ordered.map(c => c.key)).toEqual(['name', 'code', 'stock'])
    expect(result.current.b.ordered.map(c => c.key)).toEqual(['name', 'code', 'stock'])
  })

  it('moves in both tables never leave them out of step', async () => {
    const { result } = renderHook(useTwo, { wrapper: wrap() })
    await waitFor(() => expect(gridLayoutApi.get).toHaveBeenCalled())
    const alt = key => ({ altKey: true, key, preventDefault() {}, stopPropagation() {}, currentTarget: null, target: null })
    act(() => result.current.a.colProps('code').onKeyDown(alt('ArrowLeft')))
    act(() => result.current.b.colProps('stock').onKeyDown(alt('ArrowRight')))
    expect(result.current.a.ordered.map(c => c.key)).toEqual(result.current.b.ordered.map(c => c.key))
    act(() => result.current.b.reset())
    expect(result.current.a.ordered.map(c => c.key)).toEqual(['code', 'name', 'stock'])
  })
})

describe('useSortableRows stableBy', () => {
  const rows1 = [{ id: 1, amt: 10 }, { id: 2, amt: 20 }, { id: 3, amt: 30 }]

  it('an edited value does not move its row while the sort stays the same', () => {
    const { result, rerender } = renderHook(({ rows }) => useSortableRows(rows, { stableBy: r => r.id }),
                                            { initialProps: { rows: rows1 } })
    act(() => result.current.toggle('amt', 'number')) // desc: 3,2,1
    expect(result.current.sorted.map(r => r.id)).toEqual([3, 2, 1])
    rerender({ rows: [{ id: 1, amt: 99 }, { id: 2, amt: 20 }, { id: 3, amt: 30 }] })
    expect(result.current.sorted.map(r => r.id)).toEqual([3, 2, 1])
    expect(result.current.sorted[2].amt).toBe(99) // fresh data, old place
  })

  it('changing the sort, or the set of rows, sorts again', () => {
    const { result, rerender } = renderHook(({ rows }) => useSortableRows(rows, { stableBy: r => r.id }),
                                            { initialProps: { rows: rows1 } })
    act(() => result.current.toggle('amt', 'number'))
    rerender({ rows: [{ id: 1, amt: 99 }, { id: 2, amt: 20 }, { id: 3, amt: 30 }] })
    act(() => result.current.toggle('amt', 'number')) // asc now
    expect(result.current.sorted.map(r => r.id)).toEqual([2, 3, 1])
    rerender({ rows: [{ id: 2, amt: 20 }, { id: 3, amt: 30 }, { id: 4, amt: 5 }] })
    expect(result.current.sorted.map(r => r.id)).toEqual([4, 2, 3])
  })

  it('without stableBy an edited value re-sorts as before', () => {
    const { result, rerender } = renderHook(({ rows }) => useSortableRows(rows), { initialProps: { rows: rows1 } })
    act(() => result.current.toggle('amt', 'number'))
    rerender({ rows: [{ id: 1, amt: 99 }, { id: 2, amt: 20 }, { id: 3, amt: 30 }] })
    expect(result.current.sorted.map(r => r.id)).toEqual([1, 3, 2])
  })
})
