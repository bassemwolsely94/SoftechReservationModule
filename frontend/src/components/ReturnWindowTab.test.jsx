// Wave 2a — «تقويم المرتجع»: tick lines to request or answer them, shared selection pieces.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

vi.mock('../api/client', () => ({
  batchesApi: {
    returnWindow: vi.fn(), returnWindowRequest: vi.fn(), returnWindowAnswer: vi.fn(),
    returnWindowPolicies: vi.fn(),
  },
  supplyApi: {},
}))
vi.mock('./DataFreshnessBar', () => ({ default: () => null }))
vi.mock('./SavedViewsMenu', () => ({ default: () => null }))
vi.mock('../hooks/useSavedViews', () => ({ default: () => ({}) }))
vi.mock('../hooks/useBranchLabels', () => ({ default: () => (c => String(c)) }))

const { batchesApi } = await import('../api/client')
const { default: ReturnWindowTab } = await import('./ReturnWindowTab')

const mk = (n, extra = {}) => ({
  key: `L${n}`, item_name: `صنف ${n}`, item_code: String(n), branch_code: '170', store_code: '1', location: 'shelf',
  batch_no: `B${n}`, expiry_date: '2027-03-01', qty: 5, value: 100, state: 'open', state_label: 'داخل النافذة',
  confidence: 'exact', confidence_label: 'مؤكد', supplier_code: 'S1', supplier_name: 'مورد', record: null, ...extra,
})
const draft = n => mk(n, { record: { id: 900 + n, status: 'draft', answer: '' } })
const LINES = [mk(1), mk(2), draft(3), draft(4)]

function renderTab() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><ReturnWindowTab /></QueryClientProvider>)
}
const box = n => screen.getByText(`صنف ${n}`).closest('tr').querySelector('input[type=checkbox]')

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  batchesApi.returnWindow.mockResolvedValue({ data: { lines: LINES, can_request: true, suppliers: {} } })
  batchesApi.returnWindowPolicies.mockResolvedValue({ data: { policies: [] } })
  batchesApi.returnWindowRequest.mockResolvedValue({ data: { detail: 'تم' } })
  batchesApi.returnWindowAnswer.mockResolvedValue({ data: {} })
})
afterEach(cleanup)

describe('ReturnWindowTab selection', () => {
  it('real wiring: ▣ some, ☑ all tickable lines, ☑ click clears; a month change shows the note and no actions', async () => {
    renderTab()
    await screen.findByText('صنف 1')
    fireEvent.click(box(1))
    const header = screen.getByLabelText('تحديد الكل')
    expect(header.indeterminate).toBe(true)
    expect(screen.getByTestId('return-selection-bar').textContent).toContain('1 محدد من 4')
    fireEvent.click(header)
    expect(header.checked).toBe(true)
    fireEvent.click(header)
    expect(header.checked).toBe(false)
    expect(screen.queryByTestId('return-selection-bar')).toBeNull()

    fireEvent.click(box(1))
    fireEvent.change(document.querySelector('input[type=month]'), { target: { value: '2027-01' } })
    const bar = await screen.findByTestId('return-selection-bar')
    expect(bar.textContent).toContain('تم إلغاء التحديد بعد تغيير الفلتر')
    expect(screen.queryByText(/طلب مرتجع/)).toBeNull()
  })

  it('a request is one call: sent lines untick and show «طُلب» faded', async () => {
    renderTab()
    await screen.findByText('صنف 1')
    fireEvent.click(box(1)); fireEvent.click(box(2))
    fireEvent.click(screen.getByText('طلب مرتجع (2)'))
    await waitFor(() => expect(batchesApi.returnWindowRequest).toHaveBeenCalledTimes(1))
    expect(batchesApi.returnWindowRequest.mock.calls[0][0].map(r => r.item_code)).toEqual(['1', '2'])
    await waitFor(() => expect(box(1).checked).toBe(false))
    expect(screen.getByText('صنف 1').closest('tr').className).toContain('opacity-50')
    expect(screen.getByText('صنف 1').closest('tr').textContent).toContain('✓ طُلب')
    expect(box(2).checked).toBe(false)
  })

  it('bulk answer: a refused line stays ticked with its reason, an answered line is faded', async () => {
    batchesApi.returnWindowAnswer.mockImplementation(id => (id === 904
      ? Promise.reject({ response: { status: 409, data: { detail: 'الطلب مغلق.' } } })
      : Promise.resolve({ data: {} })))
    renderTab()
    await screen.findByText('صنف 3')
    fireEvent.click(box(3)); fireEvent.click(box(4))
    fireEvent.click(within(screen.getByTestId('return-bulk-answer')).getByText('مقبول'))
    await screen.findByTestId('return-bulk-result')
    expect(batchesApi.returnWindowAnswer.mock.calls).toEqual([[903, { answer: 'accepted' }], [904, { answer: 'accepted' }]])
    expect(screen.getByText('صنف 3').closest('tr').className).toContain('opacity-50')
    expect(screen.getByText('صنف 3').closest('tr').textContent).toContain('✓ سُجّل الرد')
    expect(box(3).checked).toBe(false)
    expect(box(4).checked).toBe(true)
    expect(screen.getByText('صنف 4').closest('tr').textContent).toContain('الطلب مغلق.')
    expect(screen.getAllByText('الطلب مغلق.')).toHaveLength(1)
    expect(screen.getByText('صنف 4').closest('tr').className).not.toContain('opacity-50')
  })
})
