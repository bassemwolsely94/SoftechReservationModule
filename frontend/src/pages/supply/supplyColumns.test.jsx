// /supply data grids (grid wave 1): each table's default column order (code before the item name where
// both exist) and a saved per-user order from the server is applied (headers and cells). API mocked.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

const fx = vi.hoisted(() => ({}))
vi.mock('../../api/client', () => {
  // plain functions (not vi.fn): restoreMocks must not wipe them between tests
  const api = () => new Proxy({}, { get: (_t, k) => () => Promise.resolve({ data: fx[k] ?? {} }) })
  return {
    supplyApi: api(), exportJobsApi: api(), branchesApi: api(), purchasingApi: api(), syncApi: api(), kpiApi: api(),
    gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() },
  }
})
vi.mock('./AvailabilityControls', () => ({ FreshnessBar: () => null, LockBar: () => null, ScopeBar: () => null }))
vi.mock('../../components/DataFreshnessBar', () => ({ default: () => null }))

const { gridLayoutApi } = await import('../../api/client')
const { default: BoughtDearerTab } = await import('./BoughtDearerTab')
const { default: MissingBonusTab } = await import('./MissingBonusTab')
const { default: OutHereTab } = await import('./OutHereTab')
const { default: ReceiptCheckTab } = await import('./ReceiptCheckTab')
const { default: SupplierCodeReport } = await import('./SupplierCodeReport')
const { default: PurchasePricesTab } = await import('./PurchasePricesTab')
const { default: SupplierComparisonTab } = await import('./SupplierComparisonTab')
const { default: SupplyCasesTab } = await import('./SupplyCasesTab')
const { default: BranchRequestsTab } = await import('./BranchRequestsTab')
const { default: IsrFulfilmentTab, PlanView } = await import('./IsrFulfilmentTab')
const { default: AvailabilityInboxTab } = await import('./AvailabilityInboxTab')
const { default: SupplyPage } = await import('../SupplyPage')

function show(ui, url = '/') {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><MemoryRouter initialEntries={[url]}>{ui}</MemoryRouter></QueryClientProvider>)
}
// column keys of the header row holding a header with data-col=`probe`
function colsOf(container, probe) {
  const th = container.querySelector(`th[data-col="${probe}"]`)
  return th ? [...th.closest('tr').querySelectorAll('th')].map(h => h.getAttribute('data-col')) : null
}
const label = (container, key) => container.querySelector(`th[data-col="${key}"]`)?.textContent.replace(/[⋮↕↑↓]/g, '').trim()

const PLAN = {
  plan_label: 'المخطط', coverage: 1, fill_coverage: 1.5, basis: 'min', fallback: {}, returns: {}, network: null,
  totals: { items: 1, no_sales_network: 0, no_sales_seed: 0 },
  isrs: [{ isr: '9', branch: '1', totals: { items: 1 }, from_by_donor: {}, lines: [], value: 0 }],
}

let saved = {}
beforeEach(() => {
  saved = {}
  localStorage.clear()
  gridLayoutApi.get.mockImplementation(grid => Promise.resolve({ data: { grid, order: saved[grid] || [] } }))
  gridLayoutApi.put.mockResolvedValue({ data: {} })
  gridLayoutApi.reset.mockResolvedValue({})
  Object.assign(fx, {
    boughtDearer: { lines: [{ doc_number: 1, code: 'C1', date: '2026-11-02', name: 'Panadol', supplier_name: 'S' }],
                    totals: { lines: 1, lines_checked: 1, egp_above: 5 }, by_supplier: [], by_buyer: [] },
    missingBonus: { rows: [{ id: 1, item_code: 'C1', item_name: 'Panadol', refs: [], missing_value: 2 }], branches: [] },
    outHere: { rows: [{ branch_code: '1', item_id: 1, item_name: 'Panadol', sources: [], value: 3 }], branches: [] },
    receipts: { rows: [{ id: 1, status: 'open', item_name: 'Panadol', value: 1 }], accept_reasons: ['x'] },
    supplierCodeReport: { totals: { agrees: 0, conflicts: 0 }, mirror: { empty: true },
                          suppliers: [{ vendor_id: 1, supplier: 'S' }], conflicts: [] },
    purchasePrices: { items: [{ item_id: 1, code: 'C1', name: 'Panadol', suppliers: [], state: 'best' }],
                      suppliers: [], totals: { items: 1, cheaper: 0, best: 1, saving_month: 0, lines: 1 } },
    comparison: { suppliers: [{ key: 's1', name: 'S1', tier_label: 'موزع', items: 1 }], warehouses: [], summary: {},
                  rows: [{ item_id: 1, item_code: 'C1', item_name: 'Panadol', flags: [], cells: [], state: 'buy' }] },
    casesSummary: {}, cases: { results: [{ id: 1, item_name: 'Panadol', status: 'detected', days_open: 1 }], count: 1 },
    brList: { results: [{ id: 3, branch: '1', status: 'draft', items: 1 }], branches: [] },
    isrFulfilmentRecent: { results: [{ isr: '9', branch: '1', for_branch: '1', lines: 1, qty: 1, value: 1 }] },
    availList: [{ id: 7, supplier_display: 'SupX' }], availGet: { id: 7 },
    availAnalysis: { summary: { total: 1 }, scope: { all: true },
                     lines: [{ line_id: 1, group_id: 1, raw_text: 'pan', item_id: 5, item_name: 'Panadol', state: 'buy', flags: [], trust: 90 }] },
    distPlan: { plan: { id: 1, status: 'built', documents: [], totals: {}, inputs: {},
                        moves: [{ id: 1, status: 'planned', wave: 1, itemcode: 'C1', item_name: 'Panadol', rank: 1, category: 'x' }] } },
  })
})
afterEach(cleanup)

const openBatch = async () => fireEvent.click(await screen.findByText('SupX'))

// [grid key, render, probe column, default order, pinned keys, after-render step]
const CASES = [
  ['supply.dearer', () => <BoughtDearerTab />, 'code', ['code', 'name', 'date', 'buyer', 'supplier', 'disc', 'cheaper', 'gap', 'units', 'egp']],
  ['supply.bonus', () => <MissingBonusTab />, 'date', ['date', 'supplier', 'doc', 'item', 'paid', 'missing', 'refs', 'value']],
  ['supply.outhere', () => <OutHereTab />, 'branch', ['branch', 'item', 'abc', 'rate', 'need', 'qty', 'from', 'value']],
  ['supply.receipts', () => <ReceiptCheckTab />, 'date', ['date', 'supplier', 'doc', 'item', 'qty', 'value', 'flag', 'cover', 'age', 'decision'], ['decision']],
  ['supply.inbox.code_report', () => <SupplierCodeReport onClose={() => {}} />, 'supplier',
    ['supplier', 'lines', 'with_code', 'matched', 'by_mapping', 'by_mirror', 'ambiguous', 'unknown', 'newly_matchable', 'conflicts', 'by_barcode', 'mirror_codes']],
  ['supply.prices', () => <PurchasePricesTab />, 'producer',
    ['code', 'name', 'producer', 'price', 'rate', 'n', 'paid', 'last', 'best', 'gap', 'saving', 'state']],
  ['supply.compare', () => <SupplierComparisonTab />, 'rate', ['item', 'rate', 'stock', 'transit', 'need', 'decision', 'sup:s1'], ['item']],
  ['supply.cases', () => <SupplyCasesTab />, 'branch', ['item', 'branch', 'status', 'required', 'buy', 'internal', 'waiting', 'stock', 'days']],
  ['supply.wa.requests', () => <BranchRequestsTab />, 'group', ['id', 'branch', 'group', 'status', 'items', 'confirmed', 'review', 'by', 'at']],
  ['supply.isrfill.recent', () => <IsrFulfilmentTab />, 'isr', ['sel', 'isr', 'branch', 'date', 'lines', 'qty', 'value', 'user', 'status'], ['sel']],
  ['supply.isrfill.plan', () => <PlanView plan={PLAN} setPlan={() => {}} isrText="" />, 'requested',
    ['isr', 'branch', 'items', 'requested', 'recommended', 'planned', 'from_branches', 'from_hq', 'shortage', 'full_branches', 'full_all', 'over_ceiling', 'value_branches', 'value_shortage']],
  ['supply.inbox.review', () => <AvailabilityInboxTab />, 'raw_text',
    ['sel', 'raw_text', 'item_name', 'trust', 'approvals', 'supplier_qty', 'price', 'offer_effective_cost', 'required', 'current_stock', 'internal_cover', 'suggested_buy', 'flags'],
    ['sel'], openBatch],
  ['supply.dist.moves', () => <SupplyPage />, 'category', ['itemcode', 'item_name', 'rank', 'category', 'from', 'to', 'qty', 'value', 'status'], [], null, '/?tab=dist'],
]

describe('/supply grids — movable columns', () => {
  it.each(CASES)('%s: default order', async (grid, ui, probe, order, _pinned, step, url) => {
    const { container } = show(ui(), url)
    if (step) await step()
    await waitFor(() => expect(colsOf(container, probe)).toEqual(order))
    expect(gridLayoutApi.get).toHaveBeenCalledWith(grid)
    const code = order.find(k => k === 'code' || k === 'itemcode')
    const name = order.find(k => k === 'name' || k === 'item_name')
    if (code && name) {
      expect(order.indexOf(name)).toBe(order.indexOf(code) + 1)
      expect(label(container, code)).toBe('الكود')
    }
  })

  it.each(CASES)('%s: a saved order is applied (cells follow)', async (grid, ui, probe, order, pinned = [], step, url) => {
    const movable = order.filter(k => !pinned.includes(k)).reverse()
    saved[grid] = [...movable]
    const want = order.map(k => (pinned.includes(k) ? k : movable.shift()))   // pinned keep their place
    const { container } = show(ui(), url)
    if (step) await step()
    await waitFor(() => expect(colsOf(container, probe)).toEqual(want))
    const row = container.querySelector(`th[data-col="${probe}"]`).closest('table').querySelector('tbody tr')
    if (row) expect(row.children.length).toBe(want.length)
    expect(container.textContent).toContain('استعادة الترتيب')
  })
})
