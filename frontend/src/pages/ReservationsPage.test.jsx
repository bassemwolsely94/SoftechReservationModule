// Wave 2a — «الحجوزات — قائمة»: counts-only bulk endpoint on the shared selection, per page.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

vi.mock('../api/client', () => ({
  reservationsApi: { list: vi.fn(), bulk: vi.fn() },
  branchesApi: { list: vi.fn() },
  gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() },
}))
vi.mock('../components/BranchMultiSelect', () => ({ default: () => null }))
vi.mock('../components/DataFreshnessBar', () => ({ default: () => null }))

const { reservationsApi, branchesApi, gridLayoutApi } = await import('../api/client')
const { default: ReservationsPage } = await import('./ReservationsPage')

const mk = (id, extra = {}) => ({
  id, customer_name: `عميل ${id}`, customer_phone: '0100', item_name: `صنف ${id}`, branch_name: 'فرع',
  status: 'pending', priority: 'normal', created_at: '2026-12-17T08:00:00Z', lines: [], ...extra,
})
const ROWS = [mk(1), mk(2), mk(3)]

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><MemoryRouter><ReservationsPage /></MemoryRouter></QueryClientProvider>)
}
const rowOf = n => screen.getByText(`عميل ${n}`).closest('tr')
const box = n => rowOf(n).querySelector('input[type=checkbox]')
const header = () => screen.getByLabelText('تحديد الكل')
const bar = () => screen.getByTestId('reservations-bulk-bar')
const pickStatus = value => fireEvent.change(bar().querySelector('select'), { target: { value } })

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  reservationsApi.list.mockResolvedValue({ data: { results: ROWS, count: 3 } })
  reservationsApi.bulk.mockResolvedValue({ data: { updated: 3, skipped: 0 } })
  branchesApi.list.mockResolvedValue({ data: [] })
  gridLayoutApi.get.mockResolvedValue({ data: {} })
  gridLayoutApi.put.mockResolvedValue({})
})
afterEach(cleanup)

describe('ReservationsPage selection', () => {
  it('real wiring: ▣ some, ☑ all, ☑ click clears; the bar says «n محدد من total»', async () => {
    renderPage()
    await screen.findByText('عميل 1')
    expect(screen.queryByTestId('reservations-bulk-bar')).toBeNull()
    fireEvent.click(box(1))
    expect(header().indeterminate).toBe(true)
    expect(bar().textContent).toContain('1 محدد من 3')
    fireEvent.click(header())
    expect(header().checked).toBe(true)
    fireEvent.click(header())
    expect(header().checked).toBe(false)
    expect(screen.queryByTestId('reservations-bulk-bar')).toBeNull()
  })

  it('a clean bulk status change sends the same payload; rows end faded with the new status, unticked', async () => {
    renderPage()
    await screen.findByText('عميل 1')
    fireEvent.click(header())
    pickStatus('available')
    fireEvent.click(screen.getByText('تطبيق'))
    await waitFor(() => expect(reservationsApi.bulk).toHaveBeenCalledTimes(1))
    expect(reservationsApi.bulk).toHaveBeenCalledWith({ action: 'change_status', ids: [1, 2, 3], status: 'available', note: '' })
    await waitFor(() => expect(rowOf(1).className).toContain('opacity-50'))
    expect(rowOf(1).textContent).toContain('✓ المخزون متاح')
    expect(box(1).checked).toBe(false)
    expect(screen.queryByTestId('reservations-bulk-bar')).toBeNull()
    expect(screen.getByText(/تم تحديث 3 حجز/)).toBeTruthy()
  })

  it('a partial result (skipped > 0): counts line, everything unticks, nothing is marked acted', async () => {
    reservationsApi.bulk.mockResolvedValue({ data: { updated: 2, skipped: 1 } })
    renderPage()
    await screen.findByText('عميل 1')
    fireEvent.click(header())
    pickStatus('available')
    fireEvent.click(screen.getByText('تطبيق'))
    await screen.findByText(/تم تخطي 1/)
    expect(screen.getByText(/تم تحديث 2 حجز/)).toBeTruthy()
    expect(rowOf(1).className).not.toContain('opacity-50')
    expect(box(1).checked).toBe(false)
    expect(screen.queryByTestId('reservations-bulk-bar')).toBeNull()
  })

  it('export is not a state change: the ticks stay and nothing is faded', async () => {
    URL.createObjectURL = vi.fn(() => 'blob:x')
    URL.revokeObjectURL = vi.fn()
    reservationsApi.bulk.mockResolvedValue({ data: new Blob(['x']) })
    renderPage()
    await screen.findByText('عميل 1')
    fireEvent.click(box(1))
    fireEvent.click(box(2))
    fireEvent.click(bar().querySelector('[data-tour="reservations-list-export"]'))
    await waitFor(() => expect(reservationsApi.bulk).toHaveBeenCalledWith({ action: 'export', ids: [1, 2] }))
    await waitFor(() => expect(URL.revokeObjectURL).toHaveBeenCalled())
    expect(box(1).checked).toBe(true)
    expect(box(2).checked).toBe(true)
    expect(rowOf(1).className).not.toContain('opacity-50')
  })

  it('paging clears the ticks with the note and shows no actions', async () => {
    reservationsApi.list.mockResolvedValue({ data: { results: ROWS, count: 120 } })
    renderPage()
    await screen.findByText('عميل 1')
    fireEvent.click(box(1))
    fireEvent.click(screen.getByText('التالي'))
    await waitFor(() => expect(reservationsApi.list).toHaveBeenCalledTimes(2))
    const b = await screen.findByTestId('reservations-bulk-bar')
    expect(b.textContent).toContain('تم إلغاء التحديد بعد تغيير الفلتر')
    expect(b.querySelector('select')).toBeNull()
  })
})
