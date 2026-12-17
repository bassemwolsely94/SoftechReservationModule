// Stock + expiry data grids (grid wave 2): default column order (item code before the item name where both
// are columns) and a saved per-user order from the server is applied to headers and cells. Pinned columns
// (tick box, actions) keep their default slot. API mocked.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

const fx = vi.hoisted(() => ({}))
vi.mock('../api/client', () => {
  // plain functions (not vi.fn): restoreMocks must not wipe them between tests; data by method name
  const api = () => new Proxy({}, { get: (_t, k) => () => Promise.resolve({ data: fx[k] ?? {} }) })
  return {
    default: api(), batchesApi: api(), branchesApi: api(), transfersApi: api(), purchasingApi: api(),
    stockAuditApi: api(), stockCountApi: api(), dailyCountApi: api(), pickZonesApi: api(), exportJobsApi: api(),
    personalApi: api(), supplyApi: api(), itemsApi: api(), usersApi: api(), authApi: api(),
    migrateLegacyTokens: () => {},
    gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() },
  }
})
vi.mock('../components/DataFreshnessBar', () => ({ default: () => null }))
vi.mock('../components/ItemSearchWidget', () => ({ default: () => null }))
vi.mock('../help/useHelpTab', () => ({ default: () => {} }))
vi.mock('../hooks/usePermission', () => ({ usePermission: () => false, usePermissionAny: () => false, default: () => false }))
vi.mock('../store/authStore', () => {
  const state = { user: null }
  const useAuthStore = sel => (sel ? sel(state) : state)
  useAuthStore.getState = () => state
  return { default: useAuthStore }
})

const { gridLayoutApi } = await import('../api/client')
const { default: BatchesPage } = await import('./BatchesPage')
const { default: NearExpiryWorklistTab } = await import('../components/NearExpiryWorklistTab')
const { default: StockAuditPage } = await import('./StockAuditPage')
const { VarianceTab } = await import('./StockCountPage')
const { default: DailyCountTab } = await import('./stockcount/DailyCountTab')
const { default: PickZonesPage } = await import('./PickZonesPage')
const { default: CashOptimizationPage } = await import('./CashOptimizationPage')
const { default: DeadStockTab } = await import('./cash/DeadStockTab')
const { default: CoverTiersTab } = await import('./cash/CoverTiersTab')
const { default: NetworkNeedCard } = await import('../components/supply/NetworkNeedCard')

function show(ui) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>)
}
function colsOf(container, probe) {
  const th = container.querySelector(`th[data-col="${probe}"]`)
  return th ? [...th.closest('tr').querySelectorAll('th')].map(h => h.getAttribute('data-col')) : null
}
const tab = name => async () => fireEvent.click(await screen.findByText(name))
// the saved order is the reverse of the movable columns; pinned ones stay at their default index
function reversedWithPinned(order, pinned = []) {
  const free = order.filter(k => !pinned.includes(k)).reverse()
  order.forEach((k, i) => { if (pinned.includes(k)) free.splice(i, 0, k) })
  return free
}

let saved = {}
beforeEach(() => {
  saved = {}
  gridLayoutApi.get.mockImplementation(grid => Promise.resolve({ data: { grid, order: saved[grid] || [] } }))
  gridLayoutApi.put.mockResolvedValue({ data: {} })
  gridLayoutApi.reset.mockResolvedValue({})
  for (const k of Object.keys(fx)) delete fx[k]
  Object.assign(fx, {
    list: [], savedViews: { results: [] },
    // /batches «قرب الانتهاء» (live stkbalexpiry)
    stockExpirySummary: null, stockExpiryStores: { stores: [] }, stockExpiryRuns: [],
    stockExpiryReport: { items: [{ item_code: 'C1', item_name: 'Panadol', total_qty: 3, value_at_risk: 10, tier: 'high', branches: ['1'] }] },
    // near-expiry worklist
    nearExpiry: { rows: [{ key: 'k1', item_code: 'C1', item_name: 'Panadol', branch_code: '1', expiry_date: '2027-01-01',
                           days_left: 30, qty: 2, rate_month: 1, at_risk_qty: 1, at_risk_value: 5, suggested_action: 'move',
                           suggested_label: 'نقل', safety: [], split: {}, detail: {} }],
                  can_choose: true, branches: [], totals: {}, have_rates: true },
    // /stock-audit
    me: { can_view: true, groups: { sales: ['r1'] }, rules: [{ code: 'r1', name_ar: 'فحص' }], branches: null, channels: [] },
    rules: { branches: [] },
    summary: { rules: [], branches: [] },
    findings: { results: [{ id: 1, rule: { name_ar: 'فحص' }, branch_name: { ar: 'فرع' }, itemcode: 'C1', item_name: 'Panadol',
                            severity: 'high', status: 'open', next_statuses: [], value_egp: 5 }], count: 1, totals: {} },
    // /stock-count
    varianceReport: { items: [{ item_code: 'C1', item_name: 'Panadol', expected_qty: 2, counted_qty: 1, difference: '-1', variance_type: 'deficit' }], summary: {} },
    board: { people: [], differences: [{ pick_id: 1, item_name: 'Panadol', branch_name: 'فرع', counted_by: 'x', expected_qty: 2,
                                          counted_qty: 1, difference: -1, value_egp: 5, status_label: 'مفتوح' }] },
    // /pick-zones
    listZones: [], listRules: [], listOverrides: [{ id: 1, item_softech_id: 'C1', item_name: 'Panadol', zone: 1, tag: '', created_by_name: 'x' }],
    // /cash-optimization
    spikeSummary: {}, spikeMedTypes: { med_types: [] },
    spikeCandidates: { items: [{ item_id: 1, code: 'C1', name: 'Panadol', tier: 'watch', ratio: 3, recent: 9, prior: 3 }] },
    deadStockSummary: { lanes: {}, reasons: [], branches: [] },
    deadStockLines: { lines: [{ id: 1, itemcode: 'C1', name: 'Panadol', lane: 'stop', targets: [], flags: {} }] },
    coverTiersSummary: { tiers: {}, branches: [] },
    coverTiersLines: { lines: [{ item_id: 1, branch_code: '1', itemcode: 'C1', name: 'Panadol', tier: 'A', rate: 1 }] },
  })
})
afterEach(cleanup)

const NETWORK = { totals: {}, items: [{ code: 'C1', name: 'Panadol', needy: [], need_unrequested: 1, shortage: 0 }] }

// [grid key, render, probe column, default order, pinned keys, after-render step]
const CASES = [
  ['batches.live_expiry', () => <BatchesPage />, 'total_qty',
    ['item_code', 'item_name', 'total_qty', 'unit_cost', 'value_at_risk', 'earliest_expiry', 'days_to_expiry', 'batch_count',
     'medicine_type', 'origin', 'branches', 'action'], ['action']],
  ['expiry.near_expiry', () => <NearExpiryWorklistTab />, 'qty',
    ['sel', 'item', 'branch_code', 'expiry_date', 'qty', 'rate_month', 'at_risk_qty', 'at_risk_value', 'suggested', 'detail', 'chosen'], ['sel']],
  ['stock_audit.findings', () => <StockAuditPage />, 'value',
    ['sel', 'rule', 'branch', 'item', 'account', 'pic', 'value', 'status', 'doc', 'date', 'user'], ['sel'], tab('🧾 المبيعات والأسعار')],
  ['stock_count.variance', () => <VarianceTab session={{ id: 1, status: 'variance_ready' }} onRefresh={() => {}} />, 'expected_qty',
    ['item_code', 'item_name', 'expected_qty', 'counted_qty', 'difference', 'variance_type', 'erp_doccode', 'moved_qty',
     'net_difference', 'net_value'], []],
  ['stock_count.daily.diffs', () => <DailyCountTab />, 'counted_by',
    ['item_name', 'branch_name', 'counted_by', 'expected_qty', 'counted_qty', 'difference', 'value_egp', 'status_label'], []],
  ['pick_zones.overrides', () => <PickZonesPage />, 'created_by_name',
    ['item_softech_id', 'item_name', 'zone', 'tag', 'created_by_name'], [], tab('🏷️ تخصيصات الأصناف')],
  ['cash.spikes', () => <CashOptimizationPage />, 'ratio',
    ['tierRank', 'code', 'name', 'ratio', 'recent', 'prior', 'stock', 'order', 'capped_qty', 'avoided_value', 'action'], ['action']],
  ['cash.dead_stock', () => <DeadStockTab />, 'qty',
    ['sel', 'name', 'branch_name', 'qty', 'value', 'last_sale_date', 'oldest_arrival_date', 'network_rate', 'lane_label',
     'cause_label', 'details'], ['sel']],
  ['cash.cover_tiers.lines', () => <CoverTiersTab />, 'rate',
    ['itemcode', 'name', 'branch_name', 'tier', 'rate', 'stock', 'transit', 'cover_months', 'target_months', 'need_qty', 'cost',
     'need_value', 'excess_value'], []],
  ['supply.network_need', () => <NetworkNeedCard network={NETWORK} />, 'need',
    ['name', 'branches', 'need', 'from_branches', 'from_hq', 'shortage'], []],
]

const CODE_NAME = [['item_code', 'item_name'], ['itemcode', 'name'], ['code', 'name'], ['item_softech_id', 'item_name']]

describe('stock + expiry grids — movable columns', () => {
  it.each(CASES)('%s: default order', async (grid, ui, probe, order, _pinned, step) => {
    const { container } = show(ui())
    if (step) await step()
    await waitFor(() => expect(colsOf(container, probe)).toEqual(order))
    expect(gridLayoutApi.get).toHaveBeenCalledWith(grid)
    for (const [code, name] of CODE_NAME) {
      if (order.includes(code) && order.includes(name)) expect(order.indexOf(name)).toBe(order.indexOf(code) + 1)
    }
  })

  it.each(CASES)('%s: a saved order is applied (cells follow)', async (grid, ui, probe, order, pinned, step) => {
    const want = reversedWithPinned(order, pinned)
    saved[grid] = want.filter(k => !pinned.includes(k))
    const { container } = show(ui())
    if (step) await step()
    await waitFor(() => expect(colsOf(container, probe)).toEqual(want))
    const row = container.querySelector(`th[data-col="${probe}"]`).closest('table').querySelector('tbody tr')
    expect(row.children.length).toBe(order.length)
    expect(container.textContent).toContain('استعادة الترتيب')
  })
})
