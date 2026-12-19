// Reservations board on usePagedList: the count + «load more» sit in one place, column counts say they are
// counts of the loaded cards, and the optimistic status move writes (and rolls back) the paged cache shape.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

vi.mock('../api/client', () => ({
  reservationsApi: { list: vi.fn(), changeStatus: vi.fn() },
  branchesApi: { list: vi.fn() },
}))
vi.mock('../components/BranchMultiSelect', () => ({ default: () => null }))
vi.mock('../components/MultiSelectFilter', () => ({ default: () => null }))
vi.mock('../components/ui', () => ({ notify: { error: vi.fn(), success: vi.fn() } }))
vi.mock('../store/authStore', () => ({
  default: () => ({ user: { id: 1, role: 'admin', branch_id: 1 } }),
}))
vi.mock('../utils/branchAccess', () => ({ canPickAnyBranch: () => true }))
vi.mock('../components/CanDo', () => ({ default: ({ children }) => children }))

const { reservationsApi, branchesApi } = await import('../api/client')
const { default: ReservationsKanban } = await import('./ReservationsKanban')
const { pagedKey } = await import('../hooks/usePagedList')
const { default: QueryErrorStrip } = await import('../components/QueryErrorStrip')

const mk = (id, status = 'pending') => ({ id, status, priority: 'normal', item_name: `ITEM${id}`, branch_id: 1, created_at: '2026-12-01T10:00:00Z' })

function renderBoard() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  const utils = render(<QueryClientProvider client={qc}><MemoryRouter><ReservationsKanban /></MemoryRouter></QueryClientProvider>)
  return { qc, ...utils }
}

beforeEach(() => {
  vi.clearAllMocks()
  branchesApi.list.mockResolvedValue({ data: [] })
  reservationsApi.list.mockImplementation(async (params) => (params.page === 2
    ? { data: { count: 3, next: null, results: [mk(3)] } }
    : { data: { count: 3, next: '?page=2', results: [mk(1), mk(2)] } }))
})
afterEach(cleanup)

describe('ReservationsKanban paging', () => {
  it('asks for page 1 at 500, says shown of total once, and loads more into the same board', async () => {
    renderBoard()
    await screen.findByText('ITEM1')
    expect(reservationsApi.list).toHaveBeenCalledWith(expect.objectContaining({ page: 1, page_size: 500 }), expect.anything())
    expect(screen.getAllByRole('button', { name: 'تحميل المزيد' })).toHaveLength(1)   // one place, not per column
    expect(screen.getByText(/المعروض 2 من 3/)).toBeTruthy()
    // column badges are counts of the loaded cards, not totals
    expect(screen.getAllByText('2 من المعروض').length).toBeGreaterThan(0)
    fireEvent.click(screen.getByRole('button', { name: 'تحميل المزيد' }))
    await screen.findByText('ITEM3')
    expect(screen.queryByRole('button', { name: 'تحميل المزيد' })).toBeNull()
    expect(screen.queryByText(/من المعروض/)).toBeNull()
  })

  it('a failed status change rolls the paged cache back, still in {pages, pageParams} shape', async () => {
    let rejectChange
    reservationsApi.changeStatus.mockImplementation(() => new Promise((_, rej) => { rejectChange = rej }))
    const { qc, container } = renderBoard()
    await screen.findByText('ITEM1')
    const key = qc.getQueryCache().findAll().map(q => q.queryKey).find(k => k[0] === 'reservations-kanban')
    const before = qc.getQueryData(key)
    expect(Array.isArray(before.pages)).toBe(true)
    expect(key).toEqual(pagedKey(key.slice(0, -1)))

    // fire the mutation through the card's first available transition button
    const btn = container.querySelector('[data-tour="reservations-board-columns"] button')
    expect(btn).toBeTruthy()
    fireEvent.click(btn)
    await waitFor(() => expect(reservationsApi.changeStatus).toHaveBeenCalled())
    const [id, newStatus] = reservationsApi.changeStatus.mock.calls[0]
    const moved = qc.getQueryData(key).pages.flatMap(p => p.results).find(r => r.id === id)
    expect(moved.status).toBe(newStatus)            // optimistic, paged shape intact
    expect(Array.isArray(qc.getQueryData(key).pages)).toBe(true)

    rejectChange({ response: { data: { detail: 'x' } } })
    await waitFor(() => {
      const back = qc.getQueryData(key).pages.flatMap(p => p.results).find(r => r.id === id)
      expect(back.status).not.toBe(newStatus)
    })
    expect(Array.isArray(qc.getQueryData(key).pages)).toBe(true)
  })

  it('Fix 2: a failed load-more keeps the loaded cards; the error strip reports it; no error panel', async () => {
    reservationsApi.list.mockImplementation(async (params) => {
      if (params.page === 2) throw Object.assign(new Error('boom'), { isAxiosError: true, response: { status: 500, data: {} } })
      return { data: { count: 3, next: '?page=2', results: [mk(1), mk(2)] } }
    })
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
    render(<QueryClientProvider client={qc}><MemoryRouter><QueryErrorStrip /><ReservationsKanban /></MemoryRouter></QueryClientProvider>)
    await screen.findByText('ITEM1')
    fireEvent.click(screen.getByRole('button', { name: 'تحميل المزيد' }))
    await waitFor(() => expect(screen.getByRole('alert')).toBeTruthy())   // the strip says the refresh failed
    expect(screen.getByText('ITEM1')).toBeTruthy()
    expect(screen.getByText('ITEM2')).toBeTruthy()
    expect(screen.queryByText('حدث خطأ أثناء تحميل الحجوزات.')).toBeNull()
  })
})
