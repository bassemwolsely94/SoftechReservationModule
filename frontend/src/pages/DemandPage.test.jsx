// Wave 2a — «طلبات العملاء والطلب الضائع»: counts-only bulk endpoint on the shared selection.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

const toastMock = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn() }))

vi.mock('../api/client', () => ({
  demandApi: { list: vi.fn(), bulkAction: vi.fn(), dashboard: vi.fn() },
  branchesApi: { list: vi.fn() },
  usersApi: { list: vi.fn() },
  gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() },
}))
vi.mock('../hooks/usePermission', () => ({ usePermission: () => true }))
vi.mock('../components/BranchMultiSelect', () => ({ default: () => null }))
vi.mock('../components/ModuleNotificationBell', () => ({ default: () => null }))
vi.mock('../components/ui', async orig => ({ ...(await orig()), useToast: () => toastMock }))

const { demandApi, branchesApi, usersApi, gridLayoutApi } = await import('../api/client')
const { default: DemandPage } = await import('./DemandPage')

const mk = (id, extra = {}) => ({
  id, demand_number: `D-${id}`, customer_name: `عميل ${id}`, phone: '0100', branch_name: 'فرع', total_items: 1,
  status: 'new', priority: 'normal', sla_breached: false, created_at: '2026-12-17T08:00:00Z', ...extra,
})
const ROWS = [mk(1), mk(2), mk(3)]

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><MemoryRouter><DemandPage /></MemoryRouter></QueryClientProvider>)
}
const rowOf = n => screen.getByText(`D-${n}`).closest('tr')
const box = n => rowOf(n).querySelector('input[type=checkbox]')
const header = () => screen.getByLabelText('تحديد الكل')

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  demandApi.list.mockResolvedValue({ data: { results: ROWS } })
  demandApi.dashboard.mockResolvedValue({ data: { kpis: {} } })
  demandApi.bulkAction.mockResolvedValue({ data: { ok: 3, skipped: 0 } })
  branchesApi.list.mockResolvedValue({ data: [] })
  usersApi.list.mockResolvedValue({ data: [] })
  gridLayoutApi.get.mockResolvedValue({ data: {} })
  gridLayoutApi.put.mockResolvedValue({})
})
afterEach(cleanup)

describe('DemandPage selection', () => {
  it('header box ticks all rows: ▣ some, ☑ all, ☑ click clears; the bar says «n محدد من total»', async () => {
    renderPage()
    await screen.findByText('D-1')
    expect(screen.queryByTestId('demand-bulk-bar')).toBeNull()
    fireEvent.click(box(1))
    expect(header().indeterminate).toBe(true)
    expect(screen.getByTestId('demand-bulk-bar').textContent).toContain('1 محدد من 3')
    fireEvent.click(header())
    expect(header().checked).toBe(true)
    expect(screen.getByTestId('demand-bulk-bar').textContent).toContain('3 محدد من 3')
    fireEvent.click(header())
    expect(header().checked).toBe(false)
    expect(screen.queryByTestId('demand-bulk-bar')).toBeNull()
  })

  it('a clean bulk cancel sends the same payload; every row ends faded with its result, nothing ticked', async () => {
    renderPage()
    await screen.findByText('D-1')
    fireEvent.click(header())
    const bar = screen.getByTestId('demand-bulk-bar')
    fireEvent.click(bar.querySelector('[data-tour="demand-list-bulk-cancel"]'))
    fireEvent.click(bar.querySelector('[data-tour="demand-list-bulk-cancel"]'))
    await waitFor(() => expect(demandApi.bulkAction).toHaveBeenCalledTimes(1))
    expect(demandApi.bulkAction).toHaveBeenCalledWith({ ids: [1, 2, 3], action: 'cancel', assigned_to: undefined })
    await waitFor(() => expect(rowOf(1).className).toContain('opacity-50'))
    expect(rowOf(1).textContent).toContain('✕ أُلغي')
    expect(box(1).checked).toBe(false)
    expect(screen.queryByTestId('demand-bulk-bar')).toBeNull()
  })

  it('a partial result (skipped > 0): counts toast, everything unticks, nothing is marked acted', async () => {
    demandApi.bulkAction.mockResolvedValue({ data: { ok: 2, skipped: 1 } })
    renderPage()
    await screen.findByText('D-1')
    fireEvent.click(header())
    fireEvent.click(screen.getByTestId('demand-bulk-bar').querySelector('[data-tour="demand-list-bulk-send-purchasing"]'))
    await waitFor(() => expect(toastMock.warning).toHaveBeenCalled())
    expect(toastMock.warning.mock.calls[0][0]).toContain('تم: 2 · تم تخطّي 1')
    expect(rowOf(1).className).not.toContain('opacity-50')
    expect(box(1).checked).toBe(false)
    expect(box(2).checked).toBe(false)
    expect(screen.queryByTestId('demand-bulk-bar')).toBeNull()
  })

  it('a filter change clears the ticks with the note and shows no actions', async () => {
    renderPage()
    await screen.findByText('D-1')
    fireEvent.click(box(1))
    fireEvent.click(screen.getByRole('button', { name: 'جديد' }))
    const bar = await screen.findByTestId('demand-bulk-bar')
    expect(bar.textContent).toContain('تم إلغاء التحديد بعد تغيير الفلتر')
    expect(bar.querySelector('select')).toBeNull()
  })
})
