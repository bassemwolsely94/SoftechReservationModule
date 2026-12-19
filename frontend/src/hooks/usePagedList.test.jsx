// usePagedList — Review Focus 1–3 of the list-cap plan: dedupe across pages, a poll keeps loaded pages,
// a filter change starts at page 1.
import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, renderHook, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import usePagedList, { pagedKey } from './usePagedList'

afterEach(cleanup)

const getKey = r => r.id
const ids = rows => rows.map(r => r.id)
const row = id => ({ id })

// a fake DRF server: `all` rows, `size` per page
function server(all, size) {
  return vi.fn(async (page) => {
    const start = (page - 1) * size
    const results = all().slice(start, start + size)
    return { count: all().length, next: start + size < all().length ? `?page=${page + 1}` : null, previous: null, results }
  })
}

function setup(fetchPage, extra = {}, props = { filter: 'a' }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = ({ children }) => <QueryClientProvider client={qc}>{children}</QueryClientProvider>
  const hook = renderHook(
    p => usePagedList({ queryKey: ['t', p.filter], fetchPage, pageSize: 2, getKey, ...extra }),
    { wrapper, initialProps: props },
  )
  return { qc, ...hook }
}

describe('usePagedList', () => {
  it('loads page 1, reports the server total and offers more', async () => {
    const fetchPage = server(() => [1, 2, 3, 4, 5].map(row), 2)
    const { result } = setup(fetchPage)
    await waitFor(() => expect(result.current.rows).toHaveLength(2))
    expect(result.current.total).toBe(5)
    expect(result.current.hasMore).toBe(true)
    expect(fetchPage).toHaveBeenCalledWith(1, 2)
  })

  it('loadMore appends the next page until nothing is left', async () => {
    const fetchPage = server(() => [1, 2, 3].map(row), 2)
    const { result } = setup(fetchPage)
    await waitFor(() => expect(result.current.rows).toHaveLength(2))
    await act(async () => { result.current.loadMore() })
    await waitFor(() => expect(ids(result.current.rows)).toEqual([1, 2, 3]))
    expect(result.current.hasMore).toBe(false)
  })

  it('Review 1: a row that comes back on both pages shows once, first occurrence wins', async () => {
    const pages = {
      1: { count: 4, next: '?page=2', results: [{ id: 1, v: 'a' }, { id: 2, v: 'a' }] },
      2: { count: 4, next: null, results: [{ id: 2, v: 'b' }, { id: 3, v: 'b' }] },
    }
    const { result } = setup(async p => pages[p])
    await waitFor(() => expect(result.current.rows).toHaveLength(2))
    await act(async () => { result.current.loadMore() })
    await waitFor(() => expect(ids(result.current.rows)).toEqual([1, 2, 3]))
    expect(result.current.rows[1].v).toBe('a')
  })

  it('Review 2: a background refetch keeps the loaded pages loaded', async () => {
    let data = [1, 2, 3, 4, 5].map(row)
    const fetchPage = server(() => data, 2)
    const { result, qc } = setup(fetchPage)
    await waitFor(() => expect(result.current.rows).toHaveLength(2))
    await act(async () => { result.current.loadMore() })
    await waitFor(() => expect(result.current.rows).toHaveLength(4))
    data = [1, 2, 3, 4, 5, 6].map(row)
    await act(async () => { await qc.invalidateQueries({ queryKey: ['t'] }) })
    await waitFor(() => expect(result.current.total).toBe(6))
    expect(ids(result.current.rows)).toEqual([1, 2, 3, 4])   // not shrunk back to page 1
  })

  it('Review 3: a filter change after loading more starts from its first page', async () => {
    const byFilter = { a: [1, 2, 3, 4, 5].map(row), b: [10, 11, 12].map(row) }
    let cur = 'a'
    const fetchPage = vi.fn(async (page) => {
      const all = byFilter[cur]
      const start = (page - 1) * 2
      return { count: all.length, next: start + 2 < all.length ? 'n' : null, results: all.slice(start, start + 2) }
    })
    const { result, rerender } = setup(fetchPage)
    await waitFor(() => expect(result.current.rows).toHaveLength(2))
    await act(async () => { result.current.loadMore() })
    await waitFor(() => expect(result.current.rows).toHaveLength(4))
    cur = 'b'
    rerender({ filter: 'b' })
    await waitFor(() => expect(ids(result.current.rows)).toEqual([10, 11]))
    expect(fetchPage).toHaveBeenLastCalledWith(1, 2)
    expect(result.current.hasMore).toBe(true)
  })

  it('rows keeps its identity while the data is unchanged', async () => {
    const { result, rerender } = setup(server(() => [1, 2].map(row), 2))
    await waitFor(() => expect(result.current.rows).toHaveLength(2))
    const first = result.current.rows
    rerender({ filter: 'a' })
    expect(result.current.rows).toBe(first)
  })

  it('a plain array body (unpaged endpoint) is one complete page', async () => {
    const { result } = setup(async () => [row(1), row(2), row(3)])
    await waitFor(() => expect(result.current.rows).toHaveLength(3))
    expect(result.current.total).toBe(3)
    expect(result.current.hasMore).toBe(false)
  })

  it('pagedKey is what the hook caches under', async () => {
    const { result, qc } = setup(server(() => [1].map(row), 2))
    await waitFor(() => expect(result.current.rows).toHaveLength(1))
    expect(qc.getQueryData(pagedKey(['t', 'a'])).pages).toHaveLength(1)
  })
})
