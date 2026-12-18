// Sales / catalog / offers / crews data grids (grid wave 2): default column order and a saved per-user
// order from the server is applied to headers and cells (pinned tick / action columns stay put). API mocked.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'

const fx = vi.hoisted(() => ({}))
vi.mock('../api/client', () => {
  // plain functions (not vi.fn): restoreMocks must not wipe them between tests
  const api = name => new Proxy({}, { get: (_t, k) => () => Promise.resolve({ data: fx[name]?.[k] ?? {} }) })
  return {
    purchasingApi: api('purchasing'), missedSalesApi: api('missed'), pricingApprovalsApi: api('pricing'),
    crewsApi: api('crews'), itemsApi: api('items'), productsApi: api('products'), enrichmentApi: api('enrichment'),
    chronicApi: api('chronic'), recommendationsApi: api('recs'), customersApi: api('customers'),
    catalogIntelApi: api('catalogIntel'), offersApi: api('offers'),
    gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() },
  }
})
vi.mock('../help/useHelpTab', () => ({ default: () => {} }))
vi.mock('../components/DataFreshnessBar', () => ({ default: () => null }))
vi.mock('../hooks/usePermission', () => ({ useModuleAction: () => true, usePermissionAny: () => true, default: () => true }))

const { gridLayoutApi } = await import('../api/client')
const { default: PhantomSalesPage } = await import('./PhantomSalesPage')
const { default: MissedSalesPage } = await import('./MissedSalesPage')
const { default: DiscountAlignmentPage } = await import('./DiscountAlignmentPage')
const { default: UnattributedSales } = await import('./crews/UnattributedSales')
const { default: ItemIntelPage } = await import('./ItemIntelPage')
const { default: RecommendationsPage } = await import('./RecommendationsPage')
const { default: CatalogIntelligencePage } = await import('./CatalogIntelligencePage')
const { default: OffersPage } = await import('./OffersPage')

function show(ui, path = '/') {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}><Routes><Route path="*" element={ui} /><Route path="/products/:id/intel" element={ui} /></Routes></MemoryRouter>
    </QueryClientProvider>)
}
function colsOf(container, probe) {
  const th = container.querySelector(`th[data-col="${probe}"]`)
  return th ? [...th.closest('tr').querySelectorAll('th')].map(h => h.getAttribute('data-col')) : null
}
const tab = name => async () => fireEvent.click(await screen.findByText(name))
// a reversed saved order: movable keys reversed, pinned keys keep their default index
function reversed(order, pinned = []) {
  const out = order.filter(k => !pinned.includes(k)).reverse()
  order.forEach((k, i) => { if (pinned.includes(k)) out.splice(i, 0, k) })
  return out
}

let saved = {}
beforeEach(() => {
  saved = {}
  gridLayoutApi.get.mockImplementation(grid => Promise.resolve({ data: { grid, order: saved[grid] || [] } }))
  gridLayoutApi.put.mockResolvedValue({ data: {} })
  gridLayoutApi.reset.mockResolvedValue({})
  Object.assign(fx, {
    purchasing: { phantomCandidates: { items: [{ item_id: 1, code: 'C1', name: 'Panadol', buyback_qty: 1, cost: 1 }] },
                  phantomSummary: {}, phantomMedTypes: { med_types: [] } },
    missed: { list: { results: [{ id: 11, status: 'new', item_name: 'بانادول', item_code: '1', qty: 1, value: 10,
                                  seen_at: '2026-11-19T08:00:00Z' }] } },
    pricing: { alignmentScan: { rows: [{ item_id: 1, name: 'Panadol', softech_id: 'C1', flags: [] }], stats: {} },
               alignmentTiers: { origins: [], store_classifs: [] } },
    crews: { unattributed: { branches: [{ branch_id: 1, label: 'B1', share: 0.1 }], sellers: [{ code: '7', name: 'Ali' }],
                             rule: { groups: [], usercodes: [] } },
             genericConfig: { rule: { groups: [], usercodes: [] }, groups: [] } },
    items: { fullIntel: { softech: { name: 'Panadol' }, demand_network: { abc_class: 'A', network_availability_rate_30d: 90 },
                          demand_branches: [{ branch_id: 1, branch_name: 'B1', abc_class: 'A', availability_rate_30d: 90 }] } },
    recs: { fbtList: { results: [{ id: 1, item_a_name: 'A', item_b_name: 'B', confidence: 0.5, lift: 2, score: 1 }], count: 1 } },
    enrichment: { queue: { results: [{ id: 1, item_id: 1, item_name: 'Panadol', item_code: 'C1', completeness_score: 50 }], count: 1 },
                  batches: { results: [] }, report: {} },
    offers: { list: { results: [{ id: 1, name: 'O1', offer_type: 'percent', status: 'active', priority: 1 }] }, targetFields: [] },
  })
})
afterEach(cleanup)

const ITEM_INTEL = ['/products/:id/intel', '/products/C1/intel']
// [grid key, render, probe column, default order, pinned keys, after-render step, path]
const CASES = [
  ['sales.phantom', () => <PhantomSalesPage />, 'phantom_ratio',
    ['code', 'name', 'phantom_ratio', 'order_pct', 'sold_qty', 'buyback_qty', 'genuine_need', 'value', 'status', 'action'], ['action']],
  ['sales.missed', () => <MissedSalesPage />, 'qty',
    ['tick', 'seen_at', 'customer__name', 'item_name', 'qty', 'value', 'branch__name', 'cart', 'action'], ['tick', 'action']],
  ['sales.discount_alignment', () => <DiscountAlignmentPage />, 'supplier_name',
    ['sel', 'name', 'supplier_name', 'origin_name', 'pharmacy_discp', 'origin_pct', 'store_pct', 'target', 'flags'], ['sel']],
  ['crews.unattributed.branches', () => <UnattributedSales canEdit={false} />, 'unattributed_amount',
    ['label', 'invoices', 'amount', 'unattributed_amount', 'share'], []],
  ['crews.unattributed.sellers', () => <UnattributedSales canEdit={false} />, 'group_name',
    ['code', 'display', 'group_name', 'invoices', 'amount', 'generic'], []],
  ['catalog.item_intel.branch_demand', () => <ItemIntelPage />, 'safety_stock',
    ['branch_name', 'abc_class', 'current_stock', 'safety_stock', 'monthly_avg', 'gap', 'coverage_months',
     'availability_rate_30d', 'lost_revenue_30d', 'stock_status'], [], tab(/مؤشرات الطلب/), ITEM_INTEL[1]],
  ['catalog.recommendations.fbt', () => <RecommendationsPage />, 'lift',
    ['item_a__name', 'item_b__name', 'confidence', 'lift', 'support', 'co_occurrences', 'score'], []],
  ['catalog.intelligence.fbt', () => <CatalogIntelligencePage />, 'co_occurrences',
    ['item_a__name', 'item_b__name', 'co_occurrences', 'confidence', 'lift', 'score'], [], tab('🧩 يُشترى معه عادةً')],
  ['catalog.intelligence.enrichment_queue', () => <CatalogIntelligencePage />, 'completeness_score',
    ['item__name', 'completeness_score', 'pending_count_ann', 'is_published', 'actions'], ['actions'], tab('🤖 إثراء الكتالوج')],
  ['offers.list', () => <OffersPage />, 'priority',
    ['name', 'offer_type', 'status', 'priority', 'authorization_source', 'items', 'edit'], ['edit']],
]

describe('sales grids — movable columns', () => {
  it.each(CASES)('%s: default order', async (grid, ui, probe, order, _pinned, step, path) => {
    const { container } = show(ui(), path)
    if (step) await step()
    await waitFor(() => expect(colsOf(container, probe)).toEqual(order))
    expect(gridLayoutApi.get).toHaveBeenCalledWith(grid)
    if (order.includes('code') && order.includes('name')) {
      expect(order.indexOf('name')).toBe(order.indexOf('code') + 1)
    }
  })

  it.each(CASES)('%s: a saved order is applied (cells follow)', async (grid, ui, probe, order, pinned, step, path) => {
    const want = reversed(order, pinned)
    saved[grid] = want
    const { container } = show(ui(), path)
    if (step) await step()
    await waitFor(() => expect(colsOf(container, probe)).toEqual(want))
    const row = container.querySelector(`th[data-col="${probe}"]`).closest('table').querySelector('tbody tr')
    expect(row.children.length).toBe(order.length)
    expect(container.textContent).toContain('استعادة الترتيب')
  })
})
