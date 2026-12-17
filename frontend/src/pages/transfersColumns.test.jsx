// Transfers + demand + shortage grids (grid wave 2): default column order (item code before the item
// name where both exist) and a saved per-user order from the server is applied to headers and cells.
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
  const names = ['transfersApi', 'branchesApi', 'demandApi', 'usersApi', 'purchasingApi', 'exportJobsApi',
                 'shortageApi', 'invoicesApi', 'itemsApi']
  return { ...Object.fromEntries(names.map(n => [n, api(n)])),
           gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() } }
})
vi.mock('../components/DataFreshnessBar', () => ({ default: () => null }))
vi.mock('../components/TransferModuleTabs', () => ({ default: () => null }))
vi.mock('../components/ModuleNotificationBell', () => ({ default: () => null }))
vi.mock('../components/CanDo', () => ({ default: ({ children }) => children }))
vi.mock('../hooks/usePermission', () => ({ usePermission: () => true, usePermissionAny: () => true, default: () => true }))
vi.mock('../help/useHelpTab', () => ({ default: () => {} }))
vi.mock('tesseract.js', () => ({ createWorker: vi.fn() }))

const { gridLayoutApi } = await import('../api/client')
const { default: TransfersPage } = await import('./TransfersPage')
const { default: TransfersAnalyticsPage } = await import('./TransfersAnalyticsPage')
const { default: PreparePanel } = await import('../components/transfers/PreparePanel')
const { default: PackPanel } = await import('../components/transfers/PackPanel')
const { default: DemandPage } = await import('./DemandPage')
const { default: DemandRecoveryPage } = await import('./DemandRecoveryPage')
const { default: DemandDashboardPage } = await import('./DemandDashboardPage')
const { default: MarketShortagePage } = await import('./MarketShortagePage')
const { default: ShortagePage } = await import('./ShortagePage')

function show(ui) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>)
}
function colsOf(container, probe) {
  const th = container.querySelector(`th[data-col="${probe}"]`)
  return th ? [...th.closest('tr').querySelectorAll('th')].map(h => h.getAttribute('data-col')) : null
}
const click = text => async () => fireEvent.click(await screen.findByText(text))

const items = [{ id: 1, item: 11, item_name: 'BRUFEN 100 SYR', quantity: '3', approved_quantity: '3' }]

let saved = {}
beforeEach(() => {
  saved = {}
  gridLayoutApi.get.mockImplementation(grid => Promise.resolve({ data: { grid, order: saved[grid] || [] } }))
  gridLayoutApi.put.mockResolvedValue({ data: {} })
  gridLayoutApi.reset.mockResolvedValue({})
  Object.assign(fx, {
    transfersApi: {
      list: [{ id: 1, request_number: 'TR-1', status: 'pending', total_items: 2, created_at: '2026-12-01T10:00:00Z' }],
      analytics: { kpis: {}, top_items: [], branch_flow: [],
                   rejection_by_branch: [{ supplying_branch__name_ar: 'فرع', total: 4, rejected: 1 }] },
      discrepancyReport: { discrepancies: [{ request_id: 1, request_number: 'TR-1', item_name: 'X', received_quantity: 1,
                                             discrepancy: 1, discrepancy_pct: 50, short: true }] },
      prepare: { as_of: 'x', notes: [], lines: [{ item_id: 11, name: 'BRUFEN', quantity: '3', send_stock: 4,
                 receive_stock: 0, receive_rate: 1, in_transit: 0, unit_options: ['pack'], lots: [] }] },
    },
    demandApi: {
      list: { results: [{ id: 1, demand_number: 'D-1', status: 'new', priority: 'normal', total_items: 1 }], count: 1 },
      recoveryQueue: [{ id: 5, demand_id: 1, customer_name: 'C', display_name: 'X', days_waiting: 2, quantity: 1 }],
      dashboard: { kpis: {} },
      reconciliation: { items: [{ item_id: 1, item_name: 'X', confirmed_lost_value: 1, inferred_lost_revenue: 2, coverage_pct: 50 }] },
      purchaseSuggestions: { suggestions: [{ item_id: 1, item__name: 'X', suggested_qty: 1, demand_count: 1, lost_value: 1, network_stock: 0 }] },
      captureLeaderboard: { rows: [{ created_by: 1, name: 'A', branch: 'B', total: 3, fulfillment_rate: 50, captured_value: 10 }] },
    },
    purchasingApi: {
      shortageDeltas: { has_baseline: true, counts: { new: 1, recovering: 0 }, recovering: [], re_entered: [],
                        new: [{ item_id: 1, code: 'C1', name: 'Panadol', tier: 'A', med_type: 'x', lost_monthly: 1,
                                coverage: 0.1, suppression: 0.5, stockout_days: 3 }] },
      shortageConfirmed: { count: 1, items: [{ item_id: 2, code: 'C2', name: 'Brufen', source: 'manual' }] },
      shortageDismissed: { count: 1, reasons: [], items: [{ item_id: 3, code: 'C3', name: 'Cata', reason_label: 'r' }] },
    },
    shortageApi: {
      aggregate: { results: [{ item_name: 'X', item_code: 'C1', total_qty: 2, branches: { 1: 2 }, sources: [] }] },
    },
  })
})
afterEach(cleanup)

// [grid key, render, probe column, default order, after-render step]
const CASES = [
  ['transfers.list', () => <TransfersPage />, 'request_number',
    ['request_number', 'requesting_sort', 'supplying_sort', 'items_count', 'status_rank', 'created_by_sort', 'notes', 'created_at']],
  ['transfers.analytics.rejection', () => <TransfersAnalyticsPage />, 'rejected', ['branch', 'total', 'rejected', 'pct']],
  ['transfers.analytics.discrepancy', () => <TransfersAnalyticsPage />, 'discrepancy',
    ['request_number', 'item_name', 'supplying_branch', 'approved_quantity', 'received_quantity', 'discrepancy', 'completed_at'],
    click('تقرير التباينات')],
  ['transfers.prepare', () => <PreparePanel tr={{ id: 7, status: 'pending', items }} />, 'send_stock',
    ['name', 'qty', 'lots', 'send_stock', 'receive_stock', 'receive_rate', 'in_transit']],
  ['transfers.pack', () => <PackPanel tr={{ id: 7, status: 'approved', items }} />, 'approved', ['name', 'approved', 'packed']],
  ['demand.list', () => <DemandPage />, 'demand_number',
    ['sel', 'demand_number', 'customer_name', 'branch_sort', 'items_count', 'status_rank', 'priority_rank', 'sla_sort', 'assignee_sort']],
  ['demand.recovery', () => <DemandRecoveryPage />, 'customer_name',
    ['customer_name', 'item', 'branch', 'stock', 'value', 'waiting', 'actions']],
  ['demand.dashboard.reconciliation', () => <DemandDashboardPage />, 'coverage_pct',
    ['name', 'confirmed_lost_value', 'inferred_lost_revenue', 'coverage_pct']],
  ['demand.dashboard.suggestions', () => <DemandDashboardPage />, 'suggested_qty',
    ['name', 'suggested_qty', 'demand_count', 'lost_value', 'network_stock']],
  ['demand.dashboard.leaderboard', () => <DemandDashboardPage />, 'fulfillment_rate',
    ['rank', 'name', 'branch', 'total', 'fulfillment_rate', 'captured_value']],
  ['shortage.market.candidates', () => <MarketShortagePage />, 'coverage',
    ['code', 'name', 'tier', 'med_type', 'lost_monthly', 'coverage', 'suppression', 'stockout_days', 'action']],
  ['shortage.market.confirmed', () => <MarketShortagePage />, 'source',
    ['code', 'name', 'med_type', 'lost_monthly', 'source', 'state', 'note', 'action'], click(/^المؤكدة/)],
  ['shortage.market.dismissed', () => <MarketShortagePage />, 'reason_label',
    ['code', 'name', 'reason_label', 'matching', 'note', 'action'], click(/^المستبعدة \(/)],
  ['shortage.aggregate', () => <ShortagePage />, 'total_qty', ['item_name', 'total_qty', 'branches', 'sources', 'status'],
    async () => { fireEvent.click(await screen.findByText('📊 عرض مجمع')); fireEvent.click(await screen.findByText('🔍 تجميع')) }],
]

// pinned columns (checkbox, rank, actions) never move: a saved order moves the rest around them
const PINNED = new Set(['sel', 'rank', 'action', 'actions'])
const reversed = order => {
  const free = order.filter(k => !PINNED.has(k)).reverse()
  return order.map(k => (PINNED.has(k) ? k : free.shift()))
}

describe('transfers / demand / shortage grids — movable columns', () => {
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
})
