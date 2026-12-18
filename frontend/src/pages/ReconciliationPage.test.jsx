// Wave 2a — «التسوية» exceptions grid (15b) on the shared selection. decideExceptions answers with counts
// only ({changed, unchanged, missing}), so a clean run fades every row and a partial one just unticks.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

vi.mock('../api/client', () => ({
  reconciliationApi: {
    dashboard: vi.fn(), exceptions: vi.fn(), decideExceptions: vi.fn(), supplierOptions: vi.fn(), invoiceLines: vi.fn(),
  },
}))
vi.mock('../help/useHelpTab', () => ({ default: () => {} }))
vi.mock('../components/DataFreshnessBar', () => ({ default: () => null }))

const { reconciliationApi } = await import('../api/client')
const { default: ReconciliationPage } = await import('./ReconciliationPage')

const mk = (id, extra = {}) => ({
  id, exception_type: 'anomaly', exception_type_display: 'شذوذ', severity: 'warning', severity_display: 'تحذير',
  party_code: `P${id}`, party_name: `مورد ${id}`, detail: `تفصيل ${id}`, status: 'open', ...extra,
})
const ROWS = [mk(1), mk(2), mk(3)]

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={['/?tab=exceptions']}><ReconciliationPage /></MemoryRouter>
    </QueryClientProvider>,
  )
}
const rowOf = n => screen.getByText(`تفصيل ${n}`).closest('div[class*="rounded-lg"]')
const box = n => rowOf(n).querySelector('input[type=checkbox]')
const header = () => screen.getByLabelText('تحديد الكل')
const bar = () => screen.getByTestId('recon-exception-bar')

beforeEach(() => {
  vi.clearAllMocks()
  reconciliationApi.dashboard.mockResolvedValue({ data: {} })
  reconciliationApi.supplierOptions.mockResolvedValue({ data: [] })
  reconciliationApi.exceptions.mockResolvedValue({ data: { results: ROWS, count: 3 } })
  reconciliationApi.decideExceptions.mockResolvedValue({ data: { changed: 3, unchanged: 0, missing: [] } })
})
afterEach(cleanup)

describe('ReconciliationPage exceptions selection', () => {
  it('real wiring: ▣ some, ☑ all, ☑ click clears; the bar says «n محدد من total»', async () => {
    renderPage()
    await screen.findByText('تفصيل 1')
    expect(screen.queryByTestId('recon-exception-bar')).toBeNull()
    fireEvent.click(box(1))
    expect(header().indeterminate).toBe(true)
    expect(bar().textContent).toContain('1 محدد من 3')
    fireEvent.click(header())
    expect(header().checked).toBe(true)
    fireEvent.click(header())
    expect(header().checked).toBe(false)
    expect(screen.queryByTestId('recon-exception-bar')).toBeNull()
  })

  it('a clean decision sends the same payload (with the note); rows end faded, unticked, result line shown', async () => {
    renderPage()
    await screen.findByText('تفصيل 1')
    fireEvent.click(header())
    fireEvent.change(screen.getByLabelText('ملاحظة القرار'), { target: { value: ' سبب ' } })
    fireEvent.click(screen.getByText('🔍 قيد التحقيق'))
    await waitFor(() => expect(reconciliationApi.decideExceptions)
      .toHaveBeenCalledWith({ ids: [1, 2, 3], action: 'investigating', note: 'سبب' }))
    await waitFor(() => expect(rowOf(1).className).toContain('opacity-50'))
    expect(box(1).checked).toBe(false)
    expect(screen.queryByTestId('recon-exception-bar')).toBeNull()
    expect(screen.getByTestId('recon-exception-result').textContent).toContain('تم: 3')
  })

  it('a partial answer (unchanged > 0) unticks all, marks nothing, and still shows the counts', async () => {
    reconciliationApi.decideExceptions.mockResolvedValue({ data: { changed: 2, unchanged: 1, missing: [] } })
    renderPage()
    await screen.findByText('تفصيل 1')
    fireEvent.click(header())
    fireEvent.click(screen.getByText('🔍 قيد التحقيق'))
    await waitFor(() => expect(screen.getByTestId('recon-exception-result').textContent).toContain('بدون تغيير 1'))
    expect(box(1).checked).toBe(false)
    expect(rowOf(1).className).not.toContain('opacity-50')
    expect(screen.queryByTestId('recon-exception-bar')).toBeNull()
  })

  it('a status change clears the ticks with the note and shows no actions', async () => {
    renderPage()
    await screen.findByText('تفصيل 1')
    fireEvent.click(box(1))
    fireEvent.click(screen.getByText('قيد التحقيق', { selector: 'button' }))
    await waitFor(() => expect(bar().textContent).toContain('تم إلغاء التحديد بعد تغيير الفلتر'))
    expect(screen.queryByText('✅ تم الحل')).toBeNull()
  })

  it('paging clears the ticks with the note', async () => {
    reconciliationApi.exceptions.mockResolvedValue({ data: { results: ROWS, count: 120 } })
    renderPage()
    await screen.findByText('تفصيل 1')
    fireEvent.click(box(1))
    fireEvent.click(screen.getByText('التالي'))
    await waitFor(() => expect(bar().textContent).toContain('تم إلغاء التحديد بعد تغيير الفلتر'))
  })
})
