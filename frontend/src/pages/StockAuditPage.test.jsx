// Wave 2a — «تدقيق حركات المخزون» findings grid on the shared selection. Both bulk endpoints answer
// with per-finding skip reasons, so a refused finding stays ticked with its reason.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

vi.mock('../api/client', () => ({
  stockAuditApi: {
    me: vi.fn(), summary: vi.fn(), findings: vi.fn(), bulkReview: vi.fn(), bulkTask: vi.fn(), runs: vi.fn(),
    rules: vi.fn(), review: vi.fn(), makeTask: vi.fn(),
  },
  exportJobsApi: { start: vi.fn() },
  gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() },
}))
vi.mock('../help/useHelpTab', () => ({ default: () => {} }))
vi.mock('../components/DataFreshnessBar', () => ({ default: () => null }))
vi.mock('../components/BranchMultiSelect', () => ({ default: () => null }))
vi.mock('../components/stockAudit/DiscountPolicyTab', () => ({ default: () => null }))

const { stockAuditApi, gridLayoutApi } = await import('../api/client')
const { default: StockAuditPage } = await import('./StockAuditPage')

const mk = (id, extra = {}) => ({
  id, rule: { name_ar: 'فحص' }, severity: 'warning', branch_name: { ar: 'فرع' }, item_name: `صنف ${id}`, itemcode: `C${id}`,
  value_egp: 10, status: 'open', next_statuses: ['reviewed', 'dismissed'], task: null, doccode: '115', docnumber: id,
  occurred_at: '2026-12-17T08:00:00Z', message_ar: 'م', evidence: {}, ...extra,
})
const ROWS = [mk(1), mk(2), mk(3)]

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><MemoryRouter><StockAuditPage /></MemoryRouter></QueryClientProvider>)
}
const rowOf = n => screen.getByText(`صنف ${n}`).closest('tr')
const box = n => rowOf(n).querySelector('input[type=checkbox]')
const header = () => screen.getByLabelText('تحديد الكل')
const bar = () => screen.getByTestId('stock-audit-bulk-bar')

async function openSales() {
  renderPage()
  fireEvent.click(await screen.findByText('🧾 المبيعات والأسعار'))
  await screen.findByText('صنف 1')
}

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  stockAuditApi.me.mockResolvedValue({ data: { can_view: true, can_review: true, can_export: false, groups: { sales: ['r1'] }, rules: [{ code: 'r1', name_ar: 'فحص', number: 1 }], branches: null, channels: [] } })
  stockAuditApi.summary.mockResolvedValue({ data: { rules: [], branches: [] } })
  stockAuditApi.rules.mockResolvedValue({ data: { branches: [] } })
  stockAuditApi.runs.mockResolvedValue({ data: {} })
  stockAuditApi.findings.mockResolvedValue({ data: { results: ROWS, count: 3, totals: { value: 30 }, next: null, previous: null } })
  stockAuditApi.bulkReview.mockResolvedValue({ data: { done: 3, skipped: [] } })
  stockAuditApi.bulkTask.mockResolvedValue({ data: { created: [], existing: [], skipped: [] } })
  gridLayoutApi.get.mockResolvedValue({ data: {} })
  gridLayoutApi.put.mockResolvedValue({})
})
afterEach(cleanup)

describe('StockAuditPage findings selection', () => {
  it('real wiring: ▣ some, ☑ all, ☑ click clears; the bar says «n محدد من total»', async () => {
    await openSales()
    expect(screen.queryByTestId('stock-audit-bulk-bar')).toBeNull()
    fireEvent.click(box(1))
    expect(header().indeterminate).toBe(true)
    expect(bar().textContent).toContain('1 محدد من 3')
    fireEvent.click(header())
    expect(header().checked).toBe(true)
    fireEvent.click(header())
    expect(header().checked).toBe(false)
    expect(screen.queryByTestId('stock-audit-bulk-bar')).toBeNull()
  })

  it('a clean bulk review sends the same payload; the rows end faded with the new status, unticked', async () => {
    await openSales()
    fireEvent.click(header())
    fireEvent.click(screen.getByText('✔ تمت المراجعة'))
    await waitFor(() => expect(stockAuditApi.bulkReview).toHaveBeenCalledWith({ ids: [1, 2, 3], status: 'reviewed', note: '' }))
    await waitFor(() => expect(rowOf(1).className).toContain('opacity-50'))
    expect(rowOf(1).textContent).toContain('✓ تمت المراجعة')
    expect(box(1).checked).toBe(false)
    expect(screen.queryByTestId('stock-audit-bulk-bar')).toBeNull()
  })

  it('a refused finding stays ticked with its reason; the others fade', async () => {
    stockAuditApi.bulkReview.mockResolvedValue({ data: { done: 2, skipped: [{ id: 2, reason: 'الملاحظة ليست مفتوحة' }] } })
    await openSales()
    fireEvent.click(header())
    fireEvent.click(screen.getByText('✔ تمت المراجعة'))
    await waitFor(() => expect(rowOf(1).className).toContain('opacity-50'))
    expect(rowOf(2).className).not.toContain('opacity-50')
    expect(box(2).checked).toBe(true)
    expect(screen.getByText('الملاحظة ليست مفتوحة', { selector: 'td' })).toBeTruthy()
    expect(bar().textContent).toContain('1 محدد من 1')
  })

  it('bulk task: done findings untick, a refused one stays ticked with its reason', async () => {
    stockAuditApi.bulkTask.mockResolvedValue({ data: { created: [{ finding: 1 }], existing: [{ finding: 3 }], skipped: [{ id: 2, reason: 'لا يوجد صنف للجرد' }] } })
    await openSales()
    fireEvent.click(header())
    fireEvent.click(bar().querySelector('[data-tour="stock-audit-main-bulk-task"]'))
    await waitFor(() => expect(stockAuditApi.bulkTask).toHaveBeenCalledWith([1, 2, 3]))
    await waitFor(() => expect(box(1).checked).toBe(false))
    expect(box(2).checked).toBe(true)
    expect(screen.getByText('لا يوجد صنف للجرد', { selector: 'td' })).toBeTruthy()
  })

  it('a filter change clears the ticks with the note and shows no actions', async () => {
    await openSales()
    fireEvent.click(box(1))
    fireEvent.change(screen.getByPlaceholderText(/كود صنف/), { target: { value: 'x' } })
    const b = await screen.findByTestId('stock-audit-bulk-bar')
    expect(b.textContent).toContain('تم إلغاء التحديد بعد تغيير الفلتر')
    expect(screen.queryByText('✔ تمت المراجعة')).toBeNull()
  })

  it('paging clears the ticks with the note', async () => {
    stockAuditApi.findings.mockResolvedValue({ data: { results: ROWS, count: 120, totals: { value: 30 }, next: 'x', previous: null } })
    await openSales()
    fireEvent.click(box(1))
    fireEvent.click(screen.getByText('التالي'))
    const b = await screen.findByTestId('stock-audit-bulk-bar')
    expect(b.textContent).toContain('تم إلغاء التحديد بعد تغيير الفلتر')
  })

  it('review: the server counted fewer than sent (a finding vanished) -> counts only, all untick, nothing faded', async () => {
    stockAuditApi.bulkReview.mockResolvedValue({ data: { done: 2, skipped: [] } })
    await openSales()
    fireEvent.click(header())
    fireEvent.click(screen.getByText('✔ تمت المراجعة'))
    await waitFor(() => expect(stockAuditApi.bulkReview).toHaveBeenCalled())
    await waitFor(() => expect(screen.queryByTestId('stock-audit-bulk-bar')).toBeNull())
    expect(box(1).checked).toBe(false)
    expect(box(3).checked).toBe(false)
    expect(rowOf(1).className).not.toContain('opacity-50')
    expect(rowOf(3).className).not.toContain('opacity-50')
  })

  it('bulk task: an answer that does not add up -> all untick, nothing marked', async () => {
    stockAuditApi.bulkTask.mockResolvedValue({ data: { created: [{ finding: 1 }], existing: [], skipped: [] } })
    await openSales()
    fireEvent.click(header())
    fireEvent.click(screen.getByText('📋 مهمة + جرد للمحددة'))
    await waitFor(() => expect(stockAuditApi.bulkTask).toHaveBeenCalled())
    await waitFor(() => expect(screen.queryByTestId('stock-audit-bulk-bar')).toBeNull())
    expect(box(1).checked).toBe(false)
    expect(box(2).checked).toBe(false)
    expect(rowOf(1).className).not.toContain('opacity-50')
  })
})
