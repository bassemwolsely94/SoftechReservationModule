// Wave 2a — «مخزون راكد»: tick lines, exclude them with a reason or hold them; a refusal no longer stops the rest.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

vi.mock('../../api/client', () => ({
  purchasingApi: {
    deadStockSummary: vi.fn(), deadStockLines: vi.fn(), deadStockRecomputeStatus: vi.fn(),
    deadStockDecide: vi.fn(), deadStockHold: vi.fn(), deadStockExport: vi.fn(), deadStockRecompute: vi.fn(),
  },
}))
vi.mock('../../components/DataFreshnessBar', () => ({ default: () => null }))
vi.mock('../../components/SavedViewsMenu', () => ({ default: () => null }))
vi.mock('../../hooks/useSavedViews', () => ({ default: () => ({}) }))
vi.mock('../../components/BranchMultiSelect', () => ({ default: () => null }))

const { purchasingApi } = await import('../../api/client')
const { default: DeadStockTab } = await import('./DeadStockTab')

const mkRow = (id, itemId, extra = {}) => ({
  id, item_id: itemId, itemcode: `C${id}`, name: `راكد ${id}`, branch_code: '170', branch_name: 'فرع', qty: 3, value: 100,
  lane: 'stop', lane_label: 'إيقاف', location_label: '', cause_label: 'سبب', targets: [], flags: {}, ...extra,
})
// rows 11 and 12 are the same item in two branches
const ROWS = [mkRow(11, 1), mkRow(12, 1), mkRow(13, 2)]

function renderTab() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><DeadStockTab /></QueryClientProvider>)
}
const rowOf = n => screen.getByText(new RegExp(`راكد ${n}`)).closest('tr')
const box = n => rowOf(n).querySelector('input[type=checkbox]')
const header = () => screen.getByLabelText('تحديد الكل')

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  purchasingApi.deadStockSummary.mockResolvedValue({ data: { reasons: ['ثابت'], lanes: {}, total: {}, branches: [] } })
  purchasingApi.deadStockLines.mockResolvedValue({ data: { lines: ROWS, pages: 1, page: 1, count: 3 } })
  purchasingApi.deadStockDecide.mockResolvedValue({ data: {} })
  purchasingApi.deadStockHold.mockResolvedValue({ data: {} })
})
afterEach(cleanup)

describe('DeadStockTab selection', () => {
  it('real wiring: ▣ some, ☑ all, ☑ click clears; a filter change shows the note and no actions', async () => {
    renderTab()
    await screen.findByText(/راكد 11/)
    fireEvent.click(box(11))
    expect(header().indeterminate).toBe(true)
    expect(screen.getByTestId('dead-stock-bar').textContent).toContain('1 محدد من 3')
    fireEvent.click(header())
    expect(header().checked).toBe(true)
    fireEvent.click(header())
    expect(header().checked).toBe(false)
    expect(screen.queryByTestId('dead-stock-bar')).toBeNull()

    fireEvent.click(box(12))
    fireEvent.change(screen.getByPlaceholderText('بحث بالصنف أو الكود'), { target: { value: 'x' } })
    const bar = await screen.findByTestId('dead-stock-bar')
    expect(bar.textContent).toContain('تم إلغاء التحديد بعد تغيير الفلتر')
    expect(within(bar).queryByText('استبعاد')).toBeNull()
  })

  it('exclude: a refusal does not stop the rest; the refused line stays ticked with its reason, done lines are faded', async () => {
    purchasingApi.deadStockDecide.mockImplementation(({ branch_code, item_id }) => (item_id === 1 && branch_code === '170' && purchasingApi.deadStockDecide.mock.calls.length === 1
      ? Promise.reject({ response: { status: 403, data: { detail: 'ليس لديك صلاحية.' } } })
      : Promise.resolve({ data: {} })))
    renderTab()
    await screen.findByText(/راكد 11/)
    fireEvent.click(header())
    const bar = screen.getByTestId('dead-stock-bar')
    fireEvent.change(bar.querySelector('select'), { target: { value: 'ثابت' } })
    fireEvent.click(within(bar).getByText('استبعاد'))
    await waitFor(() => expect(purchasingApi.deadStockDecide).toHaveBeenCalledTimes(3))   // first refusal did not abort
    expect(purchasingApi.deadStockDecide.mock.calls[0][0]).toEqual({ item_id: 1, branch_code: '170', decision: 'exclude', reason: 'ثابت' })
    await waitFor(() => expect(box(12).checked).toBe(false))
    expect(box(11).checked).toBe(true)
    expect(rowOf(11).textContent).toContain('ليس لديك صلاحية.')
    expect(rowOf(12).className).toContain('opacity-50')
    expect(rowOf(12).textContent).toContain('✓ استُبعد')
    expect(rowOf(11).className).not.toContain('opacity-50')
  })

  it('hold: one call per distinct item, every line of the item is marked held', async () => {
    renderTab()
    await screen.findByText(/راكد 11/)
    fireEvent.click(box(11)); fireEvent.click(box(12))
    fireEvent.click(within(screen.getByTestId('dead-stock-bar')).getByText('احتفاظ استراتيجي'))
    await waitFor(() => expect(purchasingApi.deadStockHold).toHaveBeenCalledTimes(1))
    expect(purchasingApi.deadStockHold).toHaveBeenCalledWith({ item_id: 1, hold: true })
    await waitFor(() => expect(box(11).checked).toBe(false))
    expect(rowOf(11).textContent).toContain('✓ احتفاظ')
    expect(rowOf(12).textContent).toContain('✓ احتفاظ')
  })
})

describe('DeadStockTab pages', () => {
  it('a line excluded on page 1 is not spliced into page 2, and ticks clear on the page change', async () => {
    purchasingApi.deadStockLines.mockImplementation(({ page }) => Promise.resolve({
      data: page === 2 ? { lines: [mkRow(21, 5)], pages: 2, page: 2, count: 4 } : { lines: ROWS, pages: 2, page: 1, count: 4 } }))
    renderTab()
    await screen.findByText(/راكد 11/)
    fireEvent.click(box(11))
    fireEvent.change(screen.getByTestId('dead-stock-bar').querySelector('select'), { target: { value: 'ثابت' } })
    fireEvent.click(within(screen.getByTestId('dead-stock-bar')).getByText('استبعاد'))
    await waitFor(() => expect(rowOf(11).textContent).toContain('✓ استُبعد'))
    fireEvent.click(box(12))
    fireEvent.click(screen.getByText('التالي'))
    await screen.findByText(/راكد 21/)
    expect(screen.queryByText(/راكد 11/)).toBeNull()
    expect(screen.getByTestId('dead-stock-bar').textContent).toContain('تم إلغاء التحديد بعد تغيير الفلتر')
  })
})
