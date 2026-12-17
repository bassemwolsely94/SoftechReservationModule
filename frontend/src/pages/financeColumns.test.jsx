// Tax invoicing + finance dashboards + vouchers grids (grid wave 3): default column order (item code before
// the item name where both exist) and a saved per-user order from the server is applied to headers and cells.
// API mocked.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

const fx = vi.hoisted(() => ({}))
vi.mock('../api/client', () => {
  // plain functions (not vi.fn): restoreMocks must not wipe them between tests
  const api = name => new Proxy({}, {
    get: (_t, k) => () => Promise.resolve({ data: fx[name]?.[k] ?? [] }),
  })
  const names = ['taxInvoicingApi', 'branchesApi', 'exportJobsApi', 'financeApi', 'biApi', 'vouchersApi',
                 'customersApi', 'couponsApi']
  return { ...Object.fromEntries(names.map(n => [n, api(n)])),
           default: { get: () => Promise.resolve({ data: [] }) },
           gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() } }
})
vi.mock('../components/DataFreshnessBar', () => ({ default: () => null }))
vi.mock('../components/RefreshButton', () => ({ default: () => null }))
vi.mock('../components/CanDo', () => ({ default: ({ children }) => children }))
vi.mock('../hooks/usePermission', () => ({ usePermission: () => true, usePermissionAny: () => true, default: () => true }))
vi.mock('../help/useHelpTab', () => ({ default: () => {} }))
vi.mock('./taxinvoicing/ProductionRequestsPanel', () => ({ default: () => null }))
vi.mock('./taxinvoicing/EgsSheetPanel', () => ({ default: () => null }))

const { gridLayoutApi } = await import('../api/client')
const { default: QueueTab, EtaHolds } = await import('./taxinvoicing/QueueTab')
const { default: HistoryTab } = await import('./taxinvoicing/HistoryTab')
const { default: ReconSection } = await import('./taxinvoicing/ReconSection')
const { default: FinanceDashboardPage } = await import('./FinanceDashboardPage')
const { default: ExpenseAnalyticsPage } = await import('./ExpenseAnalyticsPage')
const { default: DebtCashTab } = await import('../components/bi/DebtCashTab')
const { default: VouchersPage } = await import('./VouchersPage')
const { default: GiftCouponsTab } = await import('./vouchers/GiftCouponsTab')

function show(ui) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>)
}
function colsOf(container, probe) {
  const th = container.querySelector(`th[data-col="${probe}"]`)
  return th ? [...th.closest('tr').querySelectorAll('th')].map(h => h.getAttribute('data-col')) : null
}
const click = text => async () => fireEvent.click(await screen.findByText(text))
const me = { can_approve: true, can_edit: true }

let saved = {}
beforeEach(() => {
  saved = {}
  gridLayoutApi.get.mockImplementation(grid => Promise.resolve({ data: { grid, order: saved[grid] || [] } }))
  gridLayoutApi.put.mockResolvedValue({ data: {} })
  gridLayoutApi.reset.mockResolvedValue({})
  Object.assign(fx, {
    taxInvoicingApi: {
      codingQueue: { count: 1, total_value: 10, page: 1, pages: 1,
                     rows: [{ itemcode: 'I1', name: 'Panadol', value: 10, docs: 2, last_day: '2026-12-01', sources: {},
                              premark: 'code', vat_rate: 0 }] },
      etaHolds: { counts: {}, in_sheet_not_on_eta: [],
                  on_eta_not_in_sheet: [{ code_type: 'EGS', item_code: 'EG-1', code_name: 'X', itemcode: 'I1', status: 'active' }] },
      historyDocuments: { count: 1, page: 1, pages: 1, total_amount: 5,
                          rows: [{ id: 1, issued_at: '2026-12-01T10:00:00Z', doc_type: 'i', internal_id: 'A1', direction: 'sent',
                                   issuer_name: 'Us', receiver_name: 'Them', status: 'valid', total_amount: 5 }] },
      reconSummary: { last_run_at: null, devices: [], channels: [],
                      rows: [{ branch: '170', month: '2026-11', matched: 3, softech_total: 9, eta_total: 9 }] },
    },
    financeApi: {
      dashboard: { branch_snapshots: [{ id: 1, branch_name: 'فرع', net_revenue: 10, gross_profit: 3, gross_margin_pct: 30,
                                        net_profit: 2, is_complete: true }], monthly_trend: [] },
      expenseBreakdown: { by_category: [] },
      expenses: { count: 1, results: [{ id: 1, expense_date: '2026-12-01', category: 'rent', description: 'd', amount: 100 }] },
    },
    biApi: {
      facilities: [{ id: 1, lender: 'Bank', code: 'F1', kind: 'overdraft', limit: 100, latest_drawn_balance: null,
                     rate_type: 'fixed', fixed_rate: 20, status: 'active' }],
    },
    vouchersApi: {
      list: [{ id: 1, code: 'V1', title: 'T', voucher_category: 'x', voucher_type: 'fixed', times_used: 0, max_uses: 1,
               valid_from: '2026-12-01', status: 'active' }],
    },
    couponsApi: {
      overview: { no_serial_30d: [], customers: { active_over: 1, active_excess: 1 }, stages: {}, batches_pending: 0 },
      customers: { since: '2026-01-01', active_over: 1, active_excess: 1,
                   rows: [{ pic: 'P1', name: 'C', issued: 1, redeemed: 2, excess: 1, last: '2026-12-01' }] },
    },
  })
})
afterEach(cleanup)

// [grid key, render, probe column, default order, after-render step]
const CASES = [
  ['tax.queue', () => <QueueTab me={me} />, 'value',
    ['sel', 'item', 'value', 'last_day', 'sources', 'premark', 'vat', 'brick', 'decision']],
  ['tax.eta_holds', () => <EtaHolds />, 'item_code', ['code_type', 'item_code', 'code_name', 'itemcode', 'status'],
    click(/^عرض ما لدى المصلحة/)],
  ['tax.history.documents', () => <HistoryTab me={me} />, 'internal_id',
    ['issued_at', 'doc_type', 'internal_id', 'direction', 'issuer_name', 'receiver_name', 'status', 'total_amount']],
  ['tax.recon.summary', () => <ReconSection system="production" me={me} />, 'month',
    ['branch', 'month', 'matched', 'amount_differs', 'missing_at_eta', 'eta_only', 'not_valid', 'duplicate', 'by_invoice',
     'softech_total', 'eta_total']],
  ['finance.dashboard.branches', () => <FinanceDashboardPage />, 'net_revenue',
    ['branch_name', 'net_revenue', 'gross_profit', 'gross_margin_pct', 'net_profit', 'is_complete']],
  ['finance.expenses', () => <ExpenseAnalyticsPage />, 'amount',
    ['expense_date', 'category', 'sub_category', 'description', 'cost_center', 'branch', 'amount']],
  ['bi.debt.facilities', () => <DebtCashTab />, 'limit', ['lender', 'kind', 'limit', 'latest_drawn_balance', 'rate', 'status']],
  ['vouchers.list', () => <VouchersPage />, 'title',
    ['code', 'title', 'voucher_category', 'voucher_type', 'times_used', 'valid_from', 'status', 'actions']],
  ['vouchers.gift.customers', () => <GiftCouponsTab />, 'excess', ['pic', 'name', 'issued', 'redeemed', 'excess', 'last']],
]

// pinned columns (checkbox, decision, actions) never move: a saved order moves the rest around them
const PINNED = new Set(['sel', 'decision', 'actions'])
const reversed = order => {
  const free = order.filter(k => !PINNED.has(k)).reverse()
  return order.map(k => (PINNED.has(k) ? k : free.shift()))
}

describe('tax / finance / vouchers grids — movable columns', () => {
  it.each(CASES)('%s: default order', async (grid, ui, probe, order, step) => {
    const { container } = show(ui())
    if (step) await step()
    await waitFor(() => expect(colsOf(container, probe)).toEqual(order))
    expect(gridLayoutApi.get).toHaveBeenCalledWith(grid)
    if (order.includes('code') && order.includes('name')) {
      expect(order.indexOf('name')).toBe(order.indexOf('code') + 1)
    }
  })

  it.each(CASES)('%s: a saved order is applied (cells follow)', async (grid, ui, probe, order, step) => {
    saved[grid] = reversed(order)
    const { container } = show(ui())
    if (step) await step()
    await waitFor(() => expect(colsOf(container, probe)).toEqual(reversed(order)))
    const row = container.querySelector(`th[data-col="${probe}"]`).closest('table').querySelector('tbody tr')
    expect(row.children.length).toBe(order.length)
    expect(container.textContent).toContain('استعادة الترتيب')
  })

  it('the queue rows follow the saved order (value cell moves with its header)', async () => {
    saved['tax.queue'] = reversed(CASES[0][3])
    const { container } = show(<QueueTab me={me} />)
    await waitFor(() => expect(colsOf(container, 'value')).toEqual(reversed(CASES[0][3])))
    const heads = colsOf(container, 'value')
    const cells = [...container.querySelector('tbody tr').children]
    expect(cells[heads.indexOf('value')].textContent).toContain('10.00')
    expect(cells[heads.indexOf('item')].textContent).toContain('Panadol')
  })
})
