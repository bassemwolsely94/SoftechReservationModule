// Wave 2a — «قائمة عمل قرب الانتهاء» on the shared selection. choose / request-return answer with counts
// only ({created, updated|linked, skipped}): nothing skipped = every sent lot is done (faded with its action),
// otherwise it is partial (everything unticks, nothing is marked).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

vi.mock('../api/client', () => ({
  batchesApi: {
    nearExpiry: vi.fn(), nearExpiryChoose: vi.fn(), nearExpiryRequestReturn: vi.fn(), nearExpiryOutcomes: vi.fn(),
    nearExpiryLinkTransfer: vi.fn(), nearExpiryCheckOutcomes: vi.fn(),
  },
  transfersApi: { create: vi.fn() },
  gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() },
}))
vi.mock('../hooks/useBranchLabels', () => ({ default: () => c => `فرع ${c}` }))
vi.mock('../hooks/useSavedViews', () => ({ default: () => ({ views: [], active: null }) }))
vi.mock('./SavedViewsMenu', () => ({ default: () => null }))
vi.mock('./MultiSelectFilter', () => ({ default: () => null }))
vi.mock('./DataFreshnessBar', () => ({ default: () => null }))

const { batchesApi, gridLayoutApi } = await import('../api/client')
const { default: NearExpiryWorklistTab } = await import('./NearExpiryWorklistTab')

const mk = (n, extra = {}) => ({
  key: `k${n}`, item_name: `صنف ${n}`, item_code: `C${n}`, batch_no: `B${n}`, branch_code: '1', expiry_date: '2027-02-01',
  days_left: 90, qty: 10, rate_month: 1, at_risk_qty: 5, at_risk_value: 50, suggested_action: 'sell_first',
  suggested_label: 'بيع أولاً', split: {}, detail: {}, safety: [], action: null, fridge: false, item_id: n, ...extra,
})
const ROWS = [mk(1), mk(2), mk(3, { suggested_action: 'return', suggested_label: 'مرتجع', detail: { return: { supplier_name: 'مورد', confidence_label: 'عالية', send_by: '2027-01-01' } } })]

const rowOf = n => screen.getByText(`صنف ${n}`).closest('tr')
const box = n => rowOf(n).querySelector('input[type=checkbox]')
const header = () => screen.getByLabelText('تحديد الكل')
const bar = () => screen.getByTestId('near-expiry-bulk-bar')
const pick = sel => bar().querySelector(sel)

async function renderTab() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={qc}><NearExpiryWorklistTab /></QueryClientProvider>)
  await screen.findByText('صنف 1')
}

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  batchesApi.nearExpiry.mockResolvedValue({ data: { rows: ROWS, can_choose: true, have_rates: true, branches: [], totals: {}, settings: {} } })
  batchesApi.nearExpiryChoose.mockResolvedValue({ data: { created: 2, updated: 0, skipped: 0 } })
  batchesApi.nearExpiryRequestReturn.mockResolvedValue({ data: { created: 1, linked: 0, skipped: 0 } })
  gridLayoutApi.get.mockResolvedValue({ data: {} })
  gridLayoutApi.put.mockResolvedValue({})
})
afterEach(cleanup)

describe('NearExpiryWorklistTab selection', () => {
  it('real wiring: ▣ some, ☑ all, ☑ click clears; the bar says «n محدد من total»', async () => {
    await renderTab()
    expect(screen.queryByTestId('near-expiry-bulk-bar')).toBeNull()
    fireEvent.click(box(1))
    expect(header().indeterminate).toBe(true)
    expect(bar().textContent).toContain('1 محدد من 3')
    fireEvent.click(header())
    expect(header().checked).toBe(true)
    fireEvent.click(header())
    expect(header().checked).toBe(false)
    expect(screen.queryByTestId('near-expiry-bulk-bar')).toBeNull()
  })

  it('a clean choose sends the same payload; the lots fade with the chosen action, unticked', async () => {
    await renderTab()
    fireEvent.click(box(1)); fireEvent.click(box(2))
    fireEvent.change(pick('[data-tour="batches-main-near-expiry-bulk"]'), { target: { value: 'sell_first' } })
    fireEvent.click(pick('[data-tour="batches-main-near-expiry-choose"]'))
    await waitFor(() => expect(batchesApi.nearExpiryChoose).toHaveBeenCalledWith({ lots: ['k1', 'k2'], action: 'sell_first', note: '' }))
    await waitFor(() => expect(rowOf(1).className).toContain('opacity-50'))
    expect(rowOf(2).className).toContain('opacity-50')
    expect(rowOf(3).className).not.toContain('opacity-50')
    expect(box(1).checked).toBe(false)
    expect(screen.queryByTestId('near-expiry-bulk-bar')).toBeNull()
    expect(screen.getByText(/سُجّل 2 إجراء جديد/)).toBeTruthy()
  })

  it('a partial answer (skipped > 0) unticks all, marks nothing, and keeps the count line', async () => {
    batchesApi.nearExpiryChoose.mockResolvedValue({ data: { created: 1, updated: 0, skipped: 1 } })
    await renderTab()
    fireEvent.click(box(1)); fireEvent.click(box(2))
    fireEvent.change(pick('[data-tour="batches-main-near-expiry-bulk"]'), { target: { value: 'sell_first' } })
    fireEvent.click(pick('[data-tour="batches-main-near-expiry-choose"]'))
    await waitFor(() => expect(box(1).checked).toBe(false))
    expect(box(2).checked).toBe(false)
    expect(rowOf(1).className).not.toContain('opacity-50')
    expect(screen.getByText(/تُخطّي 1/)).toBeTruthy()
  })

  it('request-return sends the same lots; a clean answer fades them as «return»', async () => {
    await renderTab()
    fireEvent.click(box(3))
    fireEvent.click(pick('[data-tour="batches-main-near-expiry-return"]'))
    await waitFor(() => expect(batchesApi.nearExpiryRequestReturn).toHaveBeenCalledWith(['k3']))
    await waitFor(() => expect(rowOf(3).className).toContain('opacity-50'))
    expect(box(3).checked).toBe(false)
  })

  it('a filter change clears the ticks with the note and shows no actions', async () => {
    await renderTab()
    fireEvent.click(box(1))
    fireEvent.click(screen.getByText(/^مرتجع:/))
    await waitFor(() => expect(bar().textContent).toContain('تم إلغاء التحديد بعد تغيير الفلتر'))
    expect(pick('[data-tour="batches-main-near-expiry-choose"]')).toBeNull()
  })
})
