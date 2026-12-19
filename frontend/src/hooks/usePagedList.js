/**
 * usePagedList — a list read as DRF pages, with the real total and «load more».
 *
 *   const { rows, total, hasMore, loadMore, isLoadingMore, isLoading, isFetching, ... } = usePagedList({
 *     queryKey: ['transfers', filters, ordering],
 *     fetchPage: (page, pageSize) => api.list({ ...params, page, page_size: pageSize }).then(r => r.data),
 *     pageSize: 500,
 *     getKey: r => r.id,                // stable (module-level / useCallback)
 *     refetchInterval, placeholderData, staleTime, enabled, retry, meta …   // passed to useInfiniteQuery
 *   })
 *
 *   fetchPage(page, pageSize, signal) — pass `signal` on to axios ({ signal }) so a replaced refetch stops asking for its
 *   remaining pages. It resolves to the DRF body { count, next, previous, results } (a plain array = one complete page).
 *   The filters live in queryKey, so a changed filter is a new query and starts at page 1.
 *   A poll (refetchInterval) re-reads every loaded page: the list does not shrink back to page 1.
 *   rows are de-duplicated by getKey (a row that moved between two page loads shows once; first wins) and keep
 *   their identity while the data is unchanged — useRowSelection / useActedRows / useKeepPlace depend on that.
 *   total is the server `count` of the latest page, never the number of loaded rows.
 *   hasMore / total / rows all describe the DISPLAYED data (also while a changed filter shows keepPreviousData
 *   placeholder rows); then isLoadingMore is true and loadMore does nothing.
 *   If the last page is in but rows < total (a row moved or was removed between page loads) the loaded pages are
 *   re-read once per (key, page count) — never in a loop. A 404 on a later page re-reads the loaded pages too.
 *
 *   CACHE SHAPE: the cache holds { pages, pageParams }, under pagedKey(queryKey) — not under queryKey. Anything that
 *   setQueryData / getQueryData this list must use pagedKey and the paged shape (see pagedMapRows).
 *   Prefix invalidation (invalidateQueries({ queryKey: ['transfers'] })) still matches.
 */
import { useCallback, useEffect, useMemo, useRef } from 'react'
import { useInfiniteQuery } from '@tanstack/react-query'

export const pagedKey = queryKey => [...queryKey, 'paged']

// array body → one complete page
const normalise = body => {
  if (Array.isArray(body)) return { count: body.length, next: null, previous: null, results: body }
  return { count: body?.count ?? (body?.results || []).length, next: body?.next ?? null, previous: body?.previous ?? null, results: body?.results || [] }
}

// apply fn to every loaded row, keeping the paged shape (optimistic updates + their rollback snapshots)
export function pagedMapRows(data, fn) {
  if (!data || !Array.isArray(data.pages)) return data
  return { ...data, pages: data.pages.map(p => ({ ...p, results: (p.results || []).map(fn) })) }
}

const statusOf = e => e?.response?.status ?? e?.status

export default function usePagedList({ queryKey, fetchPage, pageSize = 50, getKey, ...queryOptions }) {
  const query = useInfiniteQuery({
    ...queryOptions,
    queryKey: pagedKey(queryKey),
    queryFn: ({ pageParam, signal }) => Promise.resolve(fetchPage(pageParam, pageSize, signal)).then(normalise),
    initialPageParam: 1,
    getNextPageParam: (last, all) => (last.next ? all.length + 1 : undefined),
  })

  const { data, isFetchingNextPage, isPlaceholderData, isFetching, fetchNextPage, refetch } = query

  const rows = useMemo(() => {
    const seen = new Set()
    const out = []
    for (const page of data?.pages || []) {
      for (const r of page.results) {
        const k = getKey(r)
        if (seen.has(k)) continue
        seen.add(k)
        out.push(r)
      }
    }
    return out
  }, [data, getKey])

  const pages = data?.pages
  const lastPage = pages && pages.length ? pages[pages.length - 1] : null
  const total = lastPage ? lastPage.count : 0
  // from the displayed pages, not query-core's hasNextPage (that reads the NEW key's state during a placeholder)
  const hasMore = !!lastPage?.next

  // The loaded pages are not one consistent list when (a) their counts disagree — the list changed between two page
  // loads, or «load more» cancelled a running refetch and appended page N of the NEW list after page N-1 of the old
  // one, which silently skips rows — or (b) the last page is in but rows < total. Either way re-read the loaded
  // pages, once per (key, page count) until they agree again: a list that never becomes consistent gets one heal per page
  // count, so a server that keeps changing cannot make this loop. A heal that failed on the network is tried again at
  // the next load-more (the page count changes).
  // (Chosen over «loadMore waits for the refetch»: that cannot see a change between two page loads.)
  const refetched = useRef('')
  const pageCount = pages ? pages.length : 0
  const keySig = JSON.stringify(queryKey)
  const countsDisagree = !!lastPage && pages.some(p => p.count !== lastPage.count)
  useEffect(() => {
    if (queryOptions.enabled === false || isPlaceholderData || isFetching || !lastPage) return
    if (!countsDisagree && (hasMore || rows.length >= total)) {
      refetched.current = ''   // consistent (and settled): a later disagreement may be healed again
      return
    }
    const sig = `${keySig}|${pageCount}`
    if (refetched.current === sig) return
    refetched.current = sig
    refetch()
  }, [queryOptions.enabled, isPlaceholderData, isFetching, lastPage, hasMore, countsDisagree, rows.length, total, keySig, pageCount, refetch])

  const loadMore = useCallback(() => {
    if (!hasMore || isFetchingNextPage || isPlaceholderData) return
    fetchNextPage().then(res => {
      // the next page is gone (rows were removed): re-read the loaded pages rather than leave a dead button
      if (res?.isError && statusOf(res.error) === 404) refetch()
    })
  }, [hasMore, isFetchingNextPage, isPlaceholderData, fetchNextPage, refetch])

  return { ...query, rows, total, hasMore, loadMore, isLoadingMore: isFetchingNextPage || isPlaceholderData }
}
