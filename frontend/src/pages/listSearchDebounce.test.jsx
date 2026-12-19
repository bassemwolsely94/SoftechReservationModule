// Item 4: the search boxes on the transfers list and the reservations board wait 350 ms after the last key before
// asking the server; typing shows at once; «مسح الفلاتر» empties the box with no late search arriving.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

vi.mock('../api/client', () => ({
  transfersApi: { list: vi.fn() },
  reservationsApi: { list: vi.fn(), changeStatus: vi.fn() },
  branchesApi: { list: vi.fn() },
}))
vi.mock('../components/DataFreshnessBar', () => ({ default: () => null }))
vi.mock('../components/TransferModuleTabs', () => ({ default: () => null }))
vi.mock('../components/BranchSelect', () => ({ default: () => null }))
vi.mock('../components/BranchMultiSelect', () => ({ default: () => null }))
vi.mock('../components/MultiSelectFilter', () => ({ default: () => null }))
vi.mock('../components/CanDo', () => ({ default: ({ children }) => children }))
vi.mock('../components/ui', () => ({ notify: { error: vi.fn(), success: vi.fn() } }))
vi.mock('../store/authStore', () => ({ default: () => ({ user: { id: 1, role: 'admin', branch_id: 1 } }) }))
vi.mock('../utils/branchAccess', () => ({ canPickAnyBranch: () => true }))

const { transfersApi, reservationsApi, branchesApi } = await import('../api/client')
const { default: TransfersPage } = await import('./TransfersPage')
const { default: ReservationsKanban } = await import('./ReservationsKanban')

const wrap = ui => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter>{ui}</MemoryRouter>
  </QueryClientProvider>)
const flush = async (ms = 0) => { await act(async () => { await vi.advanceTimersByTimeAsync(ms) }) }
const searchesSent = api => api.list.mock.calls.map(c => c[0].search).filter(Boolean)

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  vi.clearAllMocks()
  branchesApi.list.mockResolvedValue({ data: [] })
  transfersApi.list.mockResolvedValue({ data: { count: 1, next: null, results: [{ id: 1, request_number: 'TR-1', status: 'pending', total_items: 1, created_at: '2026-12-01T10:00:00Z' }] } })
  reservationsApi.list.mockResolvedValue({ data: { count: 0, next: null, results: [] } })
})
afterEach(() => { cleanup(); vi.useRealTimers() })

describe('transfers list search', () => {
  it('shows typing at once, asks the server once 350 ms after the last key', async () => {
    wrap(<TransfersPage />)
    await flush(10)
    const box = screen.getByPlaceholderText(/بحث برقم الطلب/)
    fireEvent.change(box, { target: { value: 'TR-12' } })
    expect(box.value).toBe('TR-12')
    await flush(300)
    expect(searchesSent(transfersApi)).toEqual([])
    await flush(100)
    expect(searchesSent(transfersApi)).toEqual(['TR-12'])
  })

  it('«مسح الفلاتر» empties the box at once and the text typed after the last search never arrives late', async () => {
    wrap(<TransfersPage />)
    await flush(10)
    const box = screen.getByPlaceholderText(/بحث برقم الطلب/)
    fireEvent.change(box, { target: { value: 'abc' } })
    await flush(400)                                   // 'abc' is committed → the clear button shows
    fireEvent.change(box, { target: { value: 'abcd' } })   // typed, not yet sent
    fireEvent.click(screen.getByText(/مسح الفلاتر/))
    expect(box.value).toBe('')
    await flush(1000)
    expect(searchesSent(transfersApi)).toEqual(['abc'])
    expect(box.value).toBe('')
  })
})

describe('reservations board search', () => {
  it('shows typing at once, asks the server once 350 ms after the last key', async () => {
    wrap(<ReservationsKanban />)
    await flush(10)
    const box = screen.getByLabelText('بحث في الحجوزات')
    fireEvent.change(box, { target: { value: 'amox' } })
    expect(box.value).toBe('amox')
    await flush(300)
    expect(searchesSent(reservationsApi)).toEqual([])
    await flush(100)
    expect(searchesSent(reservationsApi)).toEqual(['amox'])
  })
})
