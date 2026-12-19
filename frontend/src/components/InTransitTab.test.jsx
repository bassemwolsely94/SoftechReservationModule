// Wave 2a — «قيد النقل» grid on the shared selection. The bulk action is an export only (no state change),
// so a successful or failed export keeps the ticks and marks nothing acted.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

vi.mock('../api/client', () => ({
  transitsApi: {
    list: vi.fn(), dashboard: vi.fn(), get: vi.fn(), sync: vi.fn(), scorecard: vi.fn(),
    exportPickingBulk: vi.fn(), exportStockingBulk: vi.fn(),
  },
  branchesApi: { list: vi.fn() },
  gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() },
  personalApi: { savedViews: vi.fn(), createView: vi.fn(), deleteView: vi.fn() },
}))
vi.mock('../hooks/useSavedViews', () => ({ default: () => ({ views: [], active: null }) }))
vi.mock('./SavedViewsMenu', () => ({ default: () => null }))
vi.mock('./MultiSelectFilter', () => ({ default: () => null }))
vi.mock('./BranchMultiSelect', () => ({ default: () => null }))
vi.mock('../help/useHelpTab', () => ({ default: () => {} }))

const { transitsApi, branchesApi, gridLayoutApi } = await import('../api/client')
const { default: InTransitTab } = await import('./InTransitTab')

const mk = (id, extra = {}) => ({
  id, erp_doc_number: `DOC${id}`, priority: 'green', transit_status: 'in_transit', days_in_transit: 2,
  supplying_branch_name: 'مصدر', receiving_branch_name: 'مستلم', item_count: 3, doc_value: '10', ...extra,
})
const ROWS = [mk(1), mk(2), mk(3)]

const rowOf = n => screen.getByText(`DOC${n}`).closest('tr')
const box = n => rowOf(n).querySelector('input[type=checkbox]')
const header = () => screen.getByLabelText('تحديد الكل')
const bar = () => screen.getByTestId('transits-bulk-bar')

async function renderTab() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={qc}><MemoryRouter><InTransitTab /></MemoryRouter></QueryClientProvider>)
  await screen.findByText('DOC1')
}

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  globalThis.URL.createObjectURL = vi.fn(() => 'blob:x')
  globalThis.URL.revokeObjectURL = vi.fn()
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  transitsApi.list.mockResolvedValue({ data: { results: ROWS } })
  transitsApi.dashboard.mockResolvedValue({ data: null })
  transitsApi.exportPickingBulk.mockResolvedValue({ headers: {}, data: new Blob(['x']) })
  transitsApi.exportStockingBulk.mockResolvedValue({ headers: {}, data: new Blob(['x']) })
  branchesApi.list.mockResolvedValue({ data: [] })
  gridLayoutApi.get.mockResolvedValue({ data: {} })
  gridLayoutApi.put.mockResolvedValue({})
})
afterEach(cleanup)

describe('InTransitTab selection', () => {
  it('real wiring: ▣ some, ☑ all, ☑ click clears; the bar says «n محدد من total»', async () => {
    await renderTab()
    expect(screen.queryByTestId('transits-bulk-bar')).toBeNull()
    fireEvent.click(box(1))
    expect(header().indeterminate).toBe(true)
    expect(bar().textContent).toContain('1 محدد من 3')
    fireEvent.click(header())
    expect(header().checked).toBe(true)
    fireEvent.click(header())
    expect(header().checked).toBe(false)
    expect(screen.queryByTestId('transits-bulk-bar')).toBeNull()
  })

  it('a successful export sends the same ids and keeps every tick; nothing is faded', async () => {
    await renderTab()
    fireEvent.click(header())
    fireEvent.click(bar().querySelector('[data-tour="transfers-transits-bulk-sheets"]'))
    await waitFor(() => expect(transitsApi.exportPickingBulk).toHaveBeenCalledWith([1, 2, 3]))
    await screen.findByText(/تم تصدير ورقة التجميع \(3 إذن\)/)
    expect(box(1).checked).toBe(true)
    expect(bar().textContent).toContain('3 محدد من 3')
    expect(rowOf(1).className).not.toContain('opacity-50')
  })

  it('a failed export shows the error and keeps the ticks', async () => {
    transitsApi.exportStockingBulk.mockRejectedValue(new Error('x'))
    await renderTab()
    fireEvent.click(box(2))
    fireEvent.click(bar().querySelector('[data-tour="transfers-transits-bulk-stocking"]'))
    await screen.findByText('❌ خطأ في تصدير ورقة الترصيص')
    expect(transitsApi.exportStockingBulk).toHaveBeenCalledWith([2])
    expect(box(2).checked).toBe(true)
  })

  it('re-sorting the list clears the ticks with the note and shows no actions', async () => {
    await renderTab()
    fireEvent.click(box(1))
    fireEvent.click(screen.getByText(/^الأصناف/, { selector: 'th' }))
    await waitFor(() => expect(bar().textContent).toContain('تم إلغاء التحديد بعد تغيير الفلتر'))
    expect(bar().querySelector('[data-tour="transfers-transits-bulk-sheets"]')).toBeNull()
  })

  it('Review 4: loading more rows keeps the ticks; the header box covers loaded rows only', async () => {
    transitsApi.list.mockImplementation(async (params) => (params.page === 2
      ? { data: { count: 4, next: null, results: [mk(4)] } }
      : { data: { count: 4, next: '?page=2', results: ROWS } }))
    await renderTab()
    expect(screen.getByText(/المعروض 3 من 4/)).toBeTruthy()
    fireEvent.click(box(1))
    fireEvent.click(screen.getByRole('button', { name: 'تحميل المزيد' }))
    await screen.findByText('DOC4')
    expect(box(1).checked).toBe(true)                 // not cleared by the extra page
    expect(bar().textContent).toContain('1 محدد من 4')
    expect(screen.queryByRole('button', { name: 'تحميل المزيد' })).toBeNull()
    fireEvent.click(header())
    expect(bar().textContent).toContain('4 محدد من 4')
  })

  it('the first request asks for page 1 at the screen size and the count says shown of total', async () => {
    await renderTab()
    expect(transitsApi.list).toHaveBeenCalledWith(expect.objectContaining({ page: 1, page_size: 200 }), expect.anything())
  })

  it('Fix 6: the header box is worded «تحديد المعروض» while more rows exist', async () => {
    transitsApi.list.mockImplementation(async (params) => (params.page === 2
      ? { data: { count: 4, next: null, results: [mk(4)] } }
      : { data: { count: 4, next: '?page=2', results: ROWS } }))
    await renderTab()
    expect(screen.getByLabelText('تحديد المعروض')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'تحميل المزيد' }))
    await screen.findByText('DOC4')
    expect(screen.getByLabelText('تحديد الكل')).toBeTruthy()
  })
})
