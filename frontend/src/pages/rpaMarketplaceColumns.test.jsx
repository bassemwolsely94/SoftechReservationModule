// RPA / marketplace / image grids (grid wave 4): default column order (item code before the item name
// where both exist) and a saved per-user order from the server is applied to headers and cells. API mocked.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

const fx = vi.hoisted(() => ({}))
vi.mock('../api/client', () => {
  // plain functions (not vi.fn): restoreMocks must not wipe them between tests; one fixture bag per api
  const api = name => new Proxy({}, { get: (_t, k) => () => Promise.resolve({ data: fx[name]?.[k] ?? {} }) })
  return {
    rpaApi: api('rpa'), rpaPortalApi: api('portal'), marketplaceApi: api('mp'), branchesApi: api('branches'),
    imageApi: api('image'), gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() },
  }
})
vi.mock('../hooks/usePermission', () => ({ useModuleAction: () => false, usePermissionAny: () => false, default: () => false }))
vi.mock('../components/ItemSearchWidget', () => ({ default: () => null }))

const { gridLayoutApi } = await import('../api/client')
const { default: DevicesTab } = await import('./rpa/DevicesTab')
const { default: JobsTab } = await import('./rpa/JobsTab')
const { default: RecipesTab } = await import('./rpa/RecipesTab')
const { default: DocumentDrawer } = await import('./rpa/DocumentDrawer')
const { default: BasketsTab } = await import('./rpa/portals/BasketsTab')
const { default: BuyListTab } = await import('./rpa/portals/BuyListTab')
const { default: DiscoveryTab } = await import('./rpa/portals/DiscoveryTab')
const { default: RemaindersTab } = await import('./rpa/portals/RemaindersTab')
const { default: ChannelsTab } = await import('./marketplace/ChannelsTab')
const { default: ListingsTab } = await import('./marketplace/ListingsTab')
const { default: OrdersTab } = await import('./marketplace/OrdersTab')
const { default: SettlementTab } = await import('./marketplace/SettlementTab')
const { default: ImageEnrichmentPage } = await import('./ImageEnrichmentPage')

function show(ui) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>)
}
function colsOf(container, probe) {
  const th = container.querySelector(`th[data-col="${probe}"]`)
  return th ? [...th.closest('tr').querySelectorAll('th')].map(h => h.getAttribute('data-col')) : null
}
const tab = name => async () => fireEvent.click(await screen.findByText(name))

let saved = {}
beforeEach(() => {
  saved = {}
  Element.prototype.scrollIntoView = () => {}
  gridLayoutApi.get.mockImplementation(grid => Promise.resolve({ data: { grid, order: saved[grid] || [] } }))
  gridLayoutApi.put.mockResolvedValue({ data: {} })
  gridLayoutApi.reset.mockResolvedValue({})
  Object.assign(fx, {
    rpa: {
      devices: [{ id: 1, label: 'PC-1', staff_name: 'A', last_seen_at: null }],
      jobs: [{ id: 7, status: 'uploaded', filename: 'f.xlsx' }],
      recipes: [{ id: 3, status: 'approved', version: 2, screen_title: 'صرف' }],
      status: { screens: [] },
      document: { id: 9, status: 'done', lines: [{ id: 1, row_no: 1, itemcode: 'C1', item_name: 'Panadol', qty: 2 }], runs: [] },
    },
    portal: {
      baskets: [{ id: 4, job_id: 1, seq: 1, status: 'filled', line_count: 2 }],
      buylists: [{ id: 5, source_kind: 'file', status: 'open', line_count: 1, open_count: 1 }],
      jobs: [{ id: 6, portal_title: 'PO', account_label: 'acc' }],
      discovery: { lines: [{ buyline_id: 1, seq: 1, item_name: 'Panadol', item_code: 'C1', candidates: [] }], missing_codes: 1 },
      remainders: { rows: [{ id: 2, buylist_id: 5, seq: 1, item_name: 'Panadol', needed_qty: 3, remaining_qty: 1 }], suppliers: {} },
      portals: { portals: [] },
    },
    mp: {
      channels: [{ id: 1, name: 'Talabat', is_active: true }],
      stores: [],
      pushLog: { results: [{ id: 1, at: '2026-12-01T10:00:00Z', kind_label: 'stock', ok: true }] },
      listings: { results: [{ id: 1, item_code: 'C1', item_name: 'Panadol', channel_name: 'Talabat' }] },
      orders: { results: [{ id: 1, external_id: 'X1', status: 'new', platform_total: 10 }] },
      settlements: [{ id: 1, channel_name: 'Talabat', file_name: 'p.csv', counts: {} }],
    },
    branches: {},
    image: {
      report: {},
      jobs: [{ id: 1, item_name: 'Panadol', item_code: 'C1', status: 'done', candidates_scored: 3 }],
      insights: { top_sources: [{ brand: 'GSK', source_type: 'web', approved: 1, considered: 2, approval_rate: 50, weight: 1 }] },
    },
  })
})
afterEach(cleanup)

const pickJob = async () => {
  await screen.findByText(/#6 · PO/)
  fireEvent.change(document.getElementById('pd-job'), { target: { value: '6' } })
}

// [grid key, render, probe column, default order, after-render step]
const CASES = [
  ['rpa.devices', () => <DevicesTab token="" setToken={() => {}} />, 'label', ['label', 'staff_name', 'last_seen_at', 'state', 'actions']],
  ['rpa.jobs', () => <JobsTab />, 'created_at', ['id', 'created_at', 'screen', 'branch', 'target_branch', 'filename', 'status', 'dry_run']],
  ['rpa.recipes', () => <RecipesTab />, 'version',
    ['screen_title', 'version', 'status', 'source_filename', 'created_by_name', 'edited_by_name', 'approved_by_name', 'approved_at', 'actions']],
  ['rpa.document.lines', () => <DocumentDrawer documentId={9} onClose={() => {}} />, 'itemcode',
    ['row_no', 'itemcode', 'item_name', 'qty', 'expiry', 'status', 'message', 'warning']],
  ['rpa.portals.baskets', () => <BasketsTab />, 'account_label',
    ['id', 'job_id', 'account_label', 'status', 'line_count', 'portal_ref', 'needs_person_reason']],
  ['rpa.portals.buylists', () => <BuyListTab />, 'source_kind',
    ['id', 'created_at', 'source_kind', 'created_by_name', 'line_count', 'open_count', 'status']],
  ['rpa.portals.discovery', () => <DiscoveryTab />, 'cand_name',
    ['seq', 'item_name', 'cand_name', 'cand_sku', 'cand_price', 'actions'], pickJob],
  ['rpa.portals.remainders', () => <RemaindersTab />, 'needed_qty',
    ['buylist_id', 'item_name', 'needed_qty', 'remaining_qty', 'tried', 'next']],
  ['marketplace.channels.push_log', () => <ChannelsTab canEdit={false} />, 'kind', ['at', 'kind', 'branch', 'lines', 'ok']],
  ['marketplace.listings', () => <ListingsTab canCreate={false} canApprove={false} />, 'code',
    ['code', 'item', 'channel', 'problem', 'qty', 'price', 'fridge', 'approved', 'approved_at']],
  ['marketplace.orders', () => <OrdersTab canCreate={false} />, 'external_id',
    ['created_at', 'external_id', 'channel', 'branch', 'customer_name', 'platform_total', 'status']],
  ['marketplace.settlement.batches', () => <SettlementTab canEdit={false} />, 'file_name',
    ['uploaded_at', 'channel_name', 'period_from', 'file_name', 'matched', 'unmatched', 'amount_mismatch', 'not_in_file']],
  ['catalog.images.history', () => <ImageEnrichmentPage />, 'status',
    ['id', 'item__name', 'status', 'candidates_scored', 'best_score', 'duration', 'triggered_by__first_name'], tab('📋 السجل')],
  ['catalog.images.insights', () => <ImageEnrichmentPage />, 'source_type',
    ['brand', 'source_type', 'approved', 'considered', 'approval_rate', 'avg_quality_score', 'weight'], tab('🧠 نتائج التعلم')],
]

const CODE_NAME = [['itemcode', 'item_name'], ['code', 'item']]

describe('rpa / marketplace / image grids — movable columns', () => {
  it.each(CASES)('%s: default order', async (grid, ui, probe, order, step) => {
    const { container } = show(ui())
    if (step) await step()
    await waitFor(() => expect(colsOf(container, probe)).toEqual(order))
    expect(gridLayoutApi.get).toHaveBeenCalledWith(grid)
    for (const [code, name] of CODE_NAME) {
      if (order.includes(code) && order.includes(name)) expect(order.indexOf(name)).toBe(order.indexOf(code) + 1)
    }
  })

  it.each(CASES)('%s: a saved order is applied (cells follow)', async (grid, ui, probe, order, step) => {
    saved[grid] = [...order].reverse()
    const { container } = show(ui())
    if (step) await step()
    await waitFor(() => expect(colsOf(container, probe)).toEqual(expectedSaved(order)))
    const firstRow = () => container.querySelector(`th[data-col="${probe}"]`).closest('table').querySelector('tbody tr')
    await waitFor(() => expect(firstRow().children.length).toBe(order.length)) // past the loading row
    expect(container.textContent).toContain('استعادة الترتيب')
  })
})

// pinned (action) columns hold their place; everything else follows the saved order
const PINNED = new Set(['actions', 'dry_run'])
function expectedSaved(order) {
  const free = [...order].reverse().filter(k => !PINNED.has(k))
  return order.map(k => (PINNED.has(k) ? k : free.shift()))
}
