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
 *   fetchPage resolves to the DRF body { count, next, previous, results } (a plain array = one complete page).
 *   The filters live in queryKey, so a changed filter is a new query and starts at page 1.
 *   A poll (refetchInterval) re-reads every loaded page: the list does not shrink back to page 1.
 *   rows are de-duplicated by getKey (a row that moved between two page loads shows once; first wins) and keep
 *   their identity while the data is unchanged — useRowSelection / useActedRows / useKeepPlace depend on that.
 *   total is the server `count` of the latest page, never the number of loaded rows.
 *
 *   CACHE SHAPE: the cache holds { pages, pageParams }, under pagedKey(queryKey) — not under queryKey. Anything that
 *   setQueryData / getQueryData this list must use pagedKey and the paged shape (see pagedSetRows / pagedMapRows).
 *   Prefix invalidation (invalidateQueries({ queryKey: ['transfers'] })) still matches.
 */
import { useCallback, useMemo } from 'react'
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

export default function usePagedList({ queryKey, fetchPage, pageSize = 50, getKey, ...queryOptions }) {
  const query = useInfiniteQuery({
    ...queryOptions,
    queryKey: pagedKey(queryKey),
    queryFn: ({ pageParam }) => Promise.resolve(fetchPage(pageParam, pageSize)).then(normalise),
    initialPageParam: 1,
    getNextPageParam: (last, all) => (last.next ? all.length + 1 : undefined),
  })

  const { data, hasNextPage, isFetchingNextPage, fetchNextPage } = query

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
  const total = pages && pages.length ? pages[pages.length - 1].count : 0
  const hasMore = !!hasNextPage

  const loadMore = useCallback(() => {
    if (hasNextPage && !isFetchingNextPage) fetchNextPage()
  }, [hasNextPage, isFetchingNextPage, fetchNextPage])

  return { ...query, rows, total, hasMore, loadMore, isLoadingMore: isFetchingNextPage }
}
