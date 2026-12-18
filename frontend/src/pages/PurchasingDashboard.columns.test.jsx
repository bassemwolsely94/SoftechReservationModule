// /purchasing network grid: «كود» then «الصنف» by default, the user's saved order is applied,
// and a column keeps its width when it moves (widths are keyed by column, not position).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

vi.mock('../api/client', () => ({
  purchasingApi: { aggregated: vi.fn(), seasonality: vi.fn(), seasonalityRefresh: vi.fn() },
  gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() },
  branchesApi: {}, syncApi: {}, exportJobsApi: {},
}))
const { purchasingApi, gridLayoutApi } = await import('../api/client')
const { AggregatedTab } = await import('./PurchasingDashboard')

const ROW = {
  id: 1, item_name: 'Panadol 500', item_code: '10001', abc_class: 'A', total_monthly_avg: 12,
  total_current_stock: 30, total_gap: 5, total_monthly_value: 900, std_gross_margin_pct: 20,
  net_margin_pct: 18, cumulative_pct: 3.2, branches_with_sales: 4, branches_with_gap: 1, season_month: 'ديسمبر',
}

function renderGrid() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <AggregatedTab abcFilter="all" search="" ordering="-total_monthly_value" onSort={() => {}} runId={7} />
    </QueryClientProvider>,
  )
}

const heads = () => screen.getAllByRole('columnheader')
const headKeys = () => heads().map(th => th.getAttribute('data-col'))
const head = key => heads().find(th => th.getAttribute('data-col') === key)

beforeEach(() => {
  vi.clearAllMocks()
  purchasingApi.aggregated.mockResolvedValue({ data: { results: [ROW] } })
  purchasingApi.seasonality.mockResolvedValue({ data: null })
  gridLayoutApi.get.mockResolvedValue({ data: { grid: 'purchasing.network', order: [] } })
  gridLayoutApi.put.mockResolvedValue({ data: {} })
  gridLayoutApi.reset.mockResolvedValue({})
})
afterEach(() => cleanup())

describe('PurchasingDashboard network grid columns', () => {
  it('starts with «كود» then «الصنف», cells in the same order', async () => {
    renderGrid()
    await screen.findByText('Panadol 500')
    expect(gridLayoutApi.get).toHaveBeenCalledWith('purchasing.network')
    expect(heads()[0].textContent).toContain('كود')
    expect(heads()[1].textContent).toContain('الصنف')
    const cells = screen.getByText('Panadol 500').closest('tr').querySelectorAll('td')
    expect(cells[0].textContent).toBe('10001')
    expect(cells[1].textContent).toBe('Panadol 500')
    expect(screen.queryByText('استعادة الترتيب')).toBeNull()
  })

  it("applies the user's saved order and offers the reset link", async () => {
    const saved = ['gap', 'stock', 'code', 'name', 'abc', 'avg', 'value', 'gross_margin', 'net_margin',
                   'cum', 'branches', 'season', 'season_note']
    gridLayoutApi.get.mockResolvedValue({ data: { grid: 'purchasing.network', order: saved } })
    renderGrid()
    await screen.findByText('Panadol 500')
    await waitFor(() => expect(headKeys()).toEqual(saved))
    const cells = screen.getByText('Panadol 500').closest('tr').querySelectorAll('td')
    expect(cells[0].textContent).toBe('+5')
    expect(screen.getByText('استعادة الترتيب')).toBeTruthy()
  })

  it('a moved column keeps its own width (Alt+ArrowLeft)', async () => {
    renderGrid()
    await screen.findByText('Panadol 500')
    expect(head('code').style.width).toBe('90px')
    expect(head('name').style.width).toBe('260px')
    fireEvent.keyDown(head('code'), { key: 'ArrowLeft', altKey: true })
    expect(headKeys().slice(0, 2)).toEqual(['name', 'code'])
    expect(head('code').style.width).toBe('90px')
    expect(head('name').style.width).toBe('260px')
    expect(head('code').getAttribute('draggable')).toBe('true')
    expect(screen.getByText('استعادة الترتيب')).toBeTruthy()
  })
  it('the refreshing note sits above the scroll box, and rows carry data-row-key', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const ui = ord => (
      <QueryClientProvider client={qc}>
        <AggregatedTab abcFilter="all" search="" ordering={ord} onSort={() => {}} runId={7} />
      </QueryClientProvider>
    )
    const { rerender } = render(ui('-total_monthly_value'))
    await screen.findByText('Panadol 500')
    expect(screen.getByText('Panadol 500').closest('tr').getAttribute('data-row-key')).toBe('1')
    purchasingApi.aggregated.mockReturnValue(new Promise(() => {}))
    rerender(ui('item__name'))
    const note = await screen.findByText('جارٍ التحديث...')
    const box = screen.getByText('Panadol 500').closest('table').parentElement
    expect(box.contains(note)).toBe(false)
  })
})
