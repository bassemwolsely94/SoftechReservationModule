// Wave 2b — «المقترحات» keeps its own cross-page tick Map (by design); it gets the shared bar's look,
// fresh row snapshots on every refetch, and write/reverse buttons that are disabled with nothing to send.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

vi.mock('../api/client', () => ({
  reconciliationApi: {
    dashboard: vi.fn(), candidates: vi.fn(), selectionAction: vi.fn(), bulkWrite: vi.fn(), supplierOptions: vi.fn(),
  },
}))
vi.mock('../help/useHelpTab', () => ({ default: () => {} }))
vi.mock('../components/DataFreshnessBar', () => ({ default: () => null }))

const { reconciliationApi } = await import('../api/client')
const { default: ReconciliationPage } = await import('./ReconciliationPage')

const cand = (id, status = 'proposed') => ({
  id, status, confidence_class: 'high', confidence_score: 95, proposed_amount: '100', party_code: `P${id}`,
  party_name: `مورد ${id}`, invoice_detail: { branchcode: 1, docnumber: id }, payment_detail: { branchcode: 1, cheqsno: id },
  allocation: { id: id + 1000 },
})
let page1

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={['/']}><ReconciliationPage /></MemoryRouter>
    </QueryClientProvider>,
  )
}
const boxes = () => [...document.querySelectorAll('[data-tour="finance-reconciliation-row"] input[type=checkbox]')]
const bar = () => screen.getByTestId('recon-candidates-bar')

beforeEach(() => {
  vi.clearAllMocks()
  page1 = [cand(1, 'approved'), cand(2, 'proposed')]
  reconciliationApi.dashboard.mockResolvedValue({ data: {} })
  reconciliationApi.supplierOptions.mockResolvedValue({ data: [] })
  reconciliationApi.candidates.mockImplementation(async p => ({
    data: p.page === 2 ? { results: [cand(60, 'proposed')], count: 120 } : { results: page1, count: 120 },
  }))
})
afterEach(cleanup)

describe('ReconciliationPage candidates selection bar', () => {
  it('uses the shared bar look and counts ticks that sit on other pages', async () => {
    renderPage()
    await screen.findByText(/مورد 1/)
    fireEvent.click(boxes()[0])
    expect(bar().textContent).toContain('1 محدد')
    expect(bar().textContent).not.toContain('صفحات تانية')
    fireEvent.click(screen.getAllByText('التالي')[0])
    await screen.findByText(/مورد 60/)
    expect(bar().textContent).toContain('1 محدد (منها 1 في صفحات تانية)')
    expect(bar().textContent).toContain('إلغاء التحديد')
  })

  it('a refetch refreshes the snapshot of a ticked row: nAppr follows the new status', async () => {
    renderPage()
    await screen.findByText(/مورد 1/)
    fireEvent.click(boxes()[0])
    expect(screen.getByText('🖊 كتابة المحدد في SOFTECH (1)')).toBeTruthy()
    fireEvent.click(screen.getAllByText('التالي')[0])
    await screen.findByText(/مورد 60/)
    page1 = [cand(1, 'written'), cand(2, 'proposed')]       // written elsewhere meanwhile
    fireEvent.click(screen.getAllByText('السابق')[0])
    await waitFor(() => expect(screen.getByText('🖊 كتابة المحدد في SOFTECH (0)')).toBeTruthy())
    expect(screen.getByText('↩ عكس المحدد من SOFTECH (1)')).toBeTruthy()
  })

  it('the write button is disabled with zero approved ticks and never calls the server', async () => {
    renderPage()
    await screen.findByText(/مورد 2/)
    fireEvent.click(boxes()[1])                              // a proposed row only
    const write = screen.getByText('🖊 كتابة المحدد في SOFTECH (0)')
    expect(write.disabled).toBe(true)
    expect(screen.getByText('↩ عكس المحدد من SOFTECH (0)').disabled).toBe(true)
  })

  it('run() itself refuses an empty id list: a forced click on the disabled write button sends nothing', async () => {
    renderPage()
    await screen.findByText(/مورد 2/)
    fireEvent.click(boxes()[1])
    const write = screen.getByText('🖊 كتابة المحدد في SOFTECH (0)')
    write.disabled = false                                   // bypass the disabled attribute to reach run()
    fireEvent.click(write)
    fireEvent.click(write)                                   // would be the confirming second click
    expect(reconciliationApi.bulkWrite).not.toHaveBeenCalled()
    expect(reconciliationApi.selectionAction).not.toHaveBeenCalled()
  })

  it('the bar sits after the list so its sticky-bottom works', async () => {
    renderPage()
    await screen.findByText(/مورد 1/)
    fireEvent.click(boxes()[0])
    const rowEl = document.querySelector('[data-tour="finance-reconciliation-row"]')
    expect(rowEl.compareDocumentPosition(bar()) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('write keeps the double-click confirm and sends the approved ids only', async () => {
    reconciliationApi.bulkWrite.mockResolvedValue({ data: { written: 1, already_present: 0, skipped: 0, skipped_ids: [], reasons: {}, remaining: 0 } })
    renderPage()
    await screen.findByText(/مورد 1/)
    fireEvent.click(boxes()[0]); fireEvent.click(boxes()[1])
    fireEvent.click(screen.getByText('🖊 كتابة المحدد في SOFTECH (1)'))
    expect(reconciliationApi.bulkWrite).not.toHaveBeenCalled()
    fireEvent.click(screen.getByText(/اضغط مرة أخرى للتأكيد/))
    await waitFor(() => expect(reconciliationApi.bulkWrite).toHaveBeenCalledWith({ candidate_ids: [1], skip_ids: [] }))
  })

  it('the bar is not boxed in a wrapper that holds only the bar (a sticky bar cannot leave its parent)', async () => {
    renderPage()
    await screen.findByText(/مورد 1/)
    fireEvent.click(boxes()[0])
    let parent = bar().parentElement
    while (parent && parent.className.split(' ').includes('contents')) parent = parent.parentElement
    // the real parent is the tab root, which also holds the list rows
    expect(parent.contains(document.querySelector('[data-tour="finance-reconciliation-row"]'))).toBe(true)
  })
})
