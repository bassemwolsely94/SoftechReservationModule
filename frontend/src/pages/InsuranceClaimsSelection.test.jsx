// Wave 2a — insurance claims list (delete) and the discover/import panel on the shared selection.
// The claims list deletes through the per-row endpoint (a failed claim stays ticked with its reason);
// the import panel maps bulk-import results[] to rows and trusts them only if every sent claim answered once.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

vi.mock('../api/client', () => ({
  insuranceApi: {
    claims: vi.fn(), clients: vi.fn(), subclients: vi.fn(), cacheStats: vi.fn(),
    deleteClaim: vi.fn(), discoverMotalbas: vi.fn(), bulkImport: vi.fn(),
  },
  gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() },
}))
vi.mock('../components/DataFreshnessBar', () => ({ default: () => null }))
vi.mock('../components/InsuranceReceiptResults', () => ({ default: () => null }))
vi.mock('../help/useHelpTab', () => ({ default: () => {} }))

const { insuranceApi, gridLayoutApi } = await import('../api/client')
const { default: InsuranceClaimsPage } = await import('./InsuranceClaimsPage')

const claim = (id, extra = {}) => ({
  id, claim_number: `C-${id}`, client_name: `عميل ${id}`, subclient_name: 'فئة', status: 'draft',
  period_from: '2026-11-01', period_to: '2026-11-30', softech_motalba_no: `90${id}`, final_rx_count: 1, ...extra,
})
const CLAIMS = [claim(1), claim(2), claim(3)]

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><MemoryRouter><InsuranceClaimsPage /></MemoryRouter></QueryClientProvider>)
}
const rowOf = n => screen.getByText(`C-${n}`).closest('tr')
const box = n => rowOf(n).querySelector('input[type=checkbox]')
const header = () => screen.getByLabelText('تحديد الكل')
const bar = () => screen.getByTestId('insurance-claims-bulk-bar')

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  gridLayoutApi.get.mockImplementation(grid => Promise.resolve({ data: { grid, order: [] } }))
  gridLayoutApi.put.mockResolvedValue({ data: {} })
  insuranceApi.claims.mockResolvedValue({ data: { results: CLAIMS } })
  insuranceApi.clients.mockResolvedValue({ data: [] })
  insuranceApi.subclients.mockResolvedValue({ data: [] })
  insuranceApi.cacheStats.mockResolvedValue({ data: null })
  insuranceApi.deleteClaim.mockResolvedValue({})
})
afterEach(cleanup)

describe('InsuranceClaimsPage claims list selection', () => {
  it('the header box ticks every claim, ▣ when some, and the bar carries the count', async () => {
    renderPage()
    await screen.findByText('C-1')
    fireEvent.click(box(1))
    expect(header().indeterminate).toBe(true)
    expect(bar().textContent).toContain('1 محدد من 3')
    fireEvent.click(header())
    expect(header().checked).toBe(true)
    expect(bar().textContent).toContain('3 محدد من 3')
    expect(bar().querySelector('[data-tour="insurance-claims-delete-selected"]')).not.toBeNull()
  })

  it('ticks survive the search filter that hides their rows', async () => {
    renderPage()
    await screen.findByText('C-1')
    fireEvent.click(header())
    fireEvent.change(document.querySelector('[data-tour="insurance-claims-search"]'), { target: { value: 'C-2' } })
    await waitFor(() => expect(screen.queryByText('C-1')).toBeNull())
    expect(bar().textContent).toContain('3 محدد من 3')
  })

  it('delete: a refused claim stays ticked with its reason, deleted ones fade and stay in place', async () => {
    insuranceApi.deleteClaim
      .mockResolvedValueOnce({})
      .mockRejectedValueOnce({ response: { status: 409, data: { detail: 'عليها تحصيل.' } } })
      .mockResolvedValueOnce({})
    insuranceApi.claims.mockResolvedValueOnce({ data: { results: CLAIMS } })
      .mockResolvedValue({ data: { results: [CLAIMS[1]] } })   // the server no longer lists 1 and 3
    renderPage()
    await screen.findByText('C-1')
    fireEvent.click(header())
    fireEvent.click(within(bar()).getByText(/حذف المحدد \(3\)/))
    fireEvent.click(await screen.findByText('حذف نهائياً'))
    await waitFor(() => expect(insuranceApi.deleteClaim).toHaveBeenCalledTimes(3))
    expect(insuranceApi.deleteClaim.mock.calls.map(c => c[0])).toEqual([1, 2, 3])
    await waitFor(() => expect(rowOf(2).textContent).toContain('عليها تحصيل.'))
    expect(rowOf(1).className).toContain('opacity-50')
    expect(rowOf(3).className).toContain('opacity-50')
    expect(rowOf(2).className).not.toContain('opacity-50')
    expect(box(2).checked).toBe(true)
    expect(box(1).checked).toBe(false)
    expect(box(1).disabled).toBe(true)
    expect(bar().textContent).toContain('1 محدد من 1')
  })
})

const REPORTED = [
  { subclient_id: 7, motalbano: 101, status: 'not_imported', configured: true, client_name_short: 'ألف', rxcount: 2 },
  { subclient_id: 7, motalbano: 102, status: 'not_imported', configured: true, client_name_short: 'باء', rxcount: 3 },
  { subclient_id: 7, motalbano: 103, status: 'imported', configured: true, client_name_short: 'جيم', existing_claim: { claim_number: 'C-9' } },
  { subclient_id: 8, motalbano: 104, status: 'not_imported', configured: false, client_name_short: 'دال' },
]

async function openDiscover() {
  insuranceApi.discoverMotalbas.mockResolvedValue({ data: { results: REPORTED } })
  renderPage()
  await screen.findByText('C-1')
  fireEvent.click(document.querySelector('[data-tour="insurance-claims-discover"]'))
  const dates = document.querySelectorAll('input[type=date]')
  // the panel's own two date inputs come last
  fireEvent.change(dates[dates.length - 2], { target: { value: '2026-11-01' } })
  fireEvent.change(dates[dates.length - 1], { target: { value: '2026-11-30' } })
  fireEvent.click(screen.getByText('🔍 بحث في سوفتك'))
  await screen.findByText('#101')
}
const dRow = n => screen.getByText(`#${n}`).closest('tr')
const dBox = n => dRow(n).querySelector('input[type=checkbox]')
const dBar = () => screen.getByTestId('insurance-import-bar')

describe('InsuranceClaimsPage discover / import selection', () => {
  it('«تحديد الكل غير المستورد» and the header box tick only the importable rows', async () => {
    await openDiscover()
    expect(dBox(103)).toBeNull()
    expect(dBox(104)).toBeNull()
    fireEvent.click(screen.getByText('تحديد الكل غير المستورد'))
    expect(dBox(101).checked).toBe(true)
    expect(dBox(102).checked).toBe(true)
    expect(dBar().textContent).toContain('2 محدد من 2')
    fireEvent.click(screen.getByText('إلغاء تحديد الكل'))
    expect(screen.queryByTestId('insurance-import-bar')).toBeNull()
    fireEvent.click(screen.getByLabelText('تحديد الكل غير المستورد'))
    expect(dBar().textContent).toContain('2 محدد من 2')
  })

  it('import: an imported row fades, a refused row stays ticked with its reason; the payload is unchanged', async () => {
    insuranceApi.bulkImport.mockResolvedValue({ data: { results: [
      { motalbano: 101, status: 'imported', claim_number: 'C-10', rx_count: 2 },
      { motalbano: 102, status: 'error', error: 'الفئة غير موجودة' },
    ] } })
    await openDiscover()
    fireEvent.click(screen.getByText('تحديد الكل غير المستورد'))
    fireEvent.click(within(dBar()).getByText(/استيراد 2 مطالبة/))
    await waitFor(() => expect(insuranceApi.bulkImport).toHaveBeenCalledWith([
      { subclient_id: 7, motalbano: 101 }, { subclient_id: 7, motalbano: 102 },
    ]))
    await waitFor(() => expect(dRow(102).textContent).toContain('الفئة غير موجودة'))
    expect(dRow(101).className).toContain('opacity-50')
    expect(dBox(101)).toBeNull()
    expect(dRow(102).className).not.toContain('opacity-50')
    expect(dBox(102).checked).toBe(true)
    expect(dBar().textContent).toContain('1 محدد من 1')
    expect(screen.getByText(/✗ مطالبة 102/)).toBeTruthy()   // the import log stays
  })

  it('results that do not add up are not trusted: counts only, every tick cleared, nothing marked failed', async () => {
    insuranceApi.bulkImport.mockResolvedValue({ data: { results: [
      { motalbano: 101, status: 'imported', claim_number: 'C-10', rx_count: 2 },
    ] } })   // 102 never answered
    await openDiscover()
    fireEvent.click(screen.getByText('تحديد الكل غير المستورد'))
    fireEvent.click(within(dBar()).getByText(/استيراد 2 مطالبة/))
    await waitFor(() => expect(insuranceApi.bulkImport).toHaveBeenCalled())
    await waitFor(() => expect(screen.queryByTestId('insurance-import-bar')).toBeNull())
    expect(dBox(102).checked).toBe(false)
    expect(dRow(102).className).not.toContain('opacity-50')
    expect(screen.getByTestId('insurance-import-counts').textContent).toContain('استُورد 1')
  })
})
