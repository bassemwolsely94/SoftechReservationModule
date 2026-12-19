// usePagedList — Review Focus 1–3 of the list-cap plan: dedupe across pages, a poll keeps loaded pages,
// a filter change starts at page 1.
import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, renderHook, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider, keepPreviousData } from '@tanstack/react-query'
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
    expect(fetchPage).toHaveBeenCalledWith(1, 2, expect.anything())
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
    expect(fetchPage).toHaveBeenLastCalledWith(1, 2, expect.anything())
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

  it('Fix 1: while a changed filter loads over placeholder data, hasMore/total describe the DISPLAYED rows and loadMore is busy', async () => {
    let release
    const fetchPage = vi.fn(() => {
      if (fetchPage.mock.calls.length === 1) {
        return Promise.resolve({ count: 5, next: '?page=2', results: [row(1), row(2)] })
      }
      return new Promise(res => { release = () => res({ count: 1, next: null, results: [row(9)] }) })
    })
    const { result, rerender } = setup(fetchPage, { placeholderData: keepPreviousData })
    await waitFor(() => expect(result.current.rows).toHaveLength(2))
    rerender({ filter: 'b' })
    await waitFor(() => expect(result.current.isPlaceholderData).toBe(true))
    expect(ids(result.current.rows)).toEqual([1, 2])        // still the previous filter's rows
    expect(result.current.total).toBe(5)
    expect(result.current.hasMore).toBe(true)                // from the displayed page, not the empty new key
    expect(result.current.isLoadingMore).toBe(true)          // busy: the button must not fire
    const calls = fetchPage.mock.calls.length
    act(() => { result.current.loadMore() })
    expect(fetchPage.mock.calls.length).toBe(calls)
    await act(async () => { release() })
    await waitFor(() => expect(ids(result.current.rows)).toEqual([9]))
    expect(result.current.hasMore).toBe(false)
    expect(result.current.isLoadingMore).toBe(false)
  })

  it('Fix 3: a missing row (rows < total on the last page) refetches the loaded pages once', async () => {
    let calls = 0
    const fetchPage = vi.fn(async () => {
      calls += 1
      // first round: page 1 says 3 rows exist but only 2 are returned and there is no next page
      return calls === 1
        ? { count: 3, next: null, results: [row(1), row(2)] }
        : { count: 3, next: null, results: [row(1), row(2), row(3)] }
    })
    const { result } = setup(fetchPage)
    await waitFor(() => expect(ids(result.current.rows)).toEqual([1, 2, 3]))
    expect(fetchPage).toHaveBeenCalledTimes(2)
  })

  it('Fix 3: a mismatch that never resolves does not loop', async () => {
    // a real (slow) request, so isFetching visibly toggles between rounds
    const fetchPage = vi.fn(async () => { await new Promise(r => setTimeout(r, 15)); return { count: 9, next: null, results: [row(1), row(2)] } })
    const { result } = setup(fetchPage)
    await waitFor(() => expect(fetchPage.mock.calls.length).toBeGreaterThanOrEqual(2))
    await new Promise(r => setTimeout(r, 300))
    expect(fetchPage).toHaveBeenCalledTimes(2)              // initial + exactly one refetch
    expect(result.current.hasMore).toBe(false)
    expect(result.current.rows).toHaveLength(2)
  })

  it('Fix 4: fetchPage gets the abort signal as its third argument', async () => {
    const fetchPage = vi.fn(async () => ({ count: 1, next: null, results: [row(1)] }))
    setup(fetchPage)
    await waitFor(() => expect(fetchPage).toHaveBeenCalled())
    const sig = fetchPage.mock.calls[0][2]
    expect(sig).toBeTruthy()
    expect(typeof sig.aborted).toBe('boolean')
  })

  it('Fix 5: a 404 on page 2 (rows were removed) refetches the loaded pages instead of leaving a dead button', async () => {
    let data = [1, 2, 3, 4, 5].map(row)
    let gone = false
    const fetchPage = vi.fn(async (page) => {
      if (page === 2 && gone) throw Object.assign(new Error('nf'), { response: { status: 404 } })
      const start = (page - 1) * 2
      return { count: data.length, next: start + 2 < data.length ? 'n' : null, results: data.slice(start, start + 2) }
    })
    const { result } = setup(fetchPage)
    await waitFor(() => expect(result.current.rows).toHaveLength(2))
    gone = true
    data = [1, 2].map(row)                                   // rows removed: page 2 no longer exists
    await act(async () => { result.current.loadMore() })
    await waitFor(() => expect(result.current.total).toBe(2))
    expect(result.current.hasMore).toBe(false)
    expect(result.current.isError).toBe(false)
    expect(ids(result.current.rows)).toEqual([1, 2])
  })

  // item 1 of the whole-branch review: pages read from two versions of the list leave a silent gap
  const delay = ms => new Promise(r => setTimeout(r, ms))
  const liveServer = (all, size) => vi.fn(async (page) => {
    await delay(15)
    const start = (page - 1) * size
    const list = all()
    return { count: list.length, next: start + size < list.length ? 'n' : null, results: list.slice(start, start + size) }
  })

  it('Branch-1: rows leave the list, then «load more» is pressed during the refetch — no row is skipped', async () => {
    let data = [1, 2, 3, 4, 5, 6].map(row)
    const fetchPage = liveServer(() => data, 2)
    const { result, qc } = setup(fetchPage)
    await waitFor(() => expect(result.current.rows).toHaveLength(2))
    data = [3, 4, 5, 6].map(row)                      // rows 1 and 2 left the filter (a bulk action)
    act(() => { qc.invalidateQueries({ queryKey: ['t'] }) })      // the refetch starts…
    act(() => { result.current.loadMore() })                       // …and «load more» cancels it
    await waitFor(() => expect(ids(result.current.rows)).toEqual([3, 4, 5, 6]), { timeout: 3000 })
    expect(result.current.total).toBe(4)
  })

  it('Branch-1: the list changes between two page loads (no refetch) — the counts disagree, so it heals', async () => {
    let data = [1, 2, 3, 4, 5, 6].map(row)
    const fetchPage = liveServer(() => data, 2)
    const { result } = setup(fetchPage)
    await waitFor(() => expect(result.current.rows).toHaveLength(2))
    data = [3, 4, 5, 6].map(row)
    await act(async () => { result.current.loadMore() })
    await waitFor(() => expect(ids(result.current.rows)).toEqual([3, 4, 5, 6]), { timeout: 3000 })
  })

  it('Branch-1: counts that change on every read cause a bounded number of requests', async () => {
    let n = 10
    const fetchPage = vi.fn(async (page) => {
      await delay(10)
      n += 1
      return { count: n, next: page < 3 ? 'n' : null, results: [row(page * 100 + n)] }
    })
    const { result } = setup(fetchPage)
    await waitFor(() => expect(result.current.rows).toHaveLength(1))
    await act(async () => { result.current.loadMore() })
    await waitFor(() => expect(result.current.rows.length).toBeGreaterThan(1))
    await delay(400)
    const settled = fetchPage.mock.calls.length
    await delay(400)
    expect(fetchPage.mock.calls.length).toBe(settled)       // nothing keeps requesting
    expect(settled).toBeLessThanOrEqual(8)
  })

  it('Branch-1: a normal load-more (counts agree) makes no extra requests', async () => {
    const fetchPage = liveServer(() => [1, 2, 3, 4].map(row), 2)
    const { result } = setup(fetchPage)
    await waitFor(() => expect(result.current.rows).toHaveLength(2))
    await act(async () => { result.current.loadMore() })
    await waitFor(() => expect(result.current.rows).toHaveLength(4))
    await delay(200)
    expect(fetchPage).toHaveBeenCalledTimes(2)
  })

  it('Branch-2: a second disagreement at the same page count heals again (the guard clears once the pages agree)', async () => {
    // scripted reads: [count, ids] per call, in order
    const script = [
      [6, [1, 2]],                 // page 1
      [4, [5, 6]],                 // load more: page 2 of a NEW list   → counts 6 vs 4 → heal #1
      [4, [3, 4]], [4, [5, 6]],    // heal #1: consistent
      [5, [3, 4]], [4, [5, 6]],    // poll: the list changed between the two reads  → counts 5 vs 4 → heal #2
      [4, [3, 4]], [4, [5, 6]],    // heal #2: consistent
    ]
    let i = 0
    const fetchPage = vi.fn(async (page) => {
      await delay(10)
      const [count, results] = script[Math.min(i++, script.length - 1)]
      return { count, next: page === 1 ? 'n' : null, results: results.map(row) }
    })
    const { result, qc } = setup(fetchPage)
    await waitFor(() => expect(result.current.rows).toHaveLength(2))
    await act(async () => { result.current.loadMore() })
    await waitFor(() => expect(fetchPage.mock.calls.length).toBe(4), { timeout: 3000 })   // healed once
    await delay(100)
    await act(async () => { await qc.invalidateQueries({ queryKey: ['t'] }) })
    await waitFor(() => expect(fetchPage.mock.calls.length).toBe(8), { timeout: 3000 })   // healed a second time
    await delay(100)
    expect(ids(result.current.rows)).toEqual([3, 4, 5, 6])
    expect(fetchPage.mock.calls.length).toBe(8)
  })
})
