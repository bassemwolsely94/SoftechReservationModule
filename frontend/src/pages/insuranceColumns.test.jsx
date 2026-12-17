// Insurance + contracts + replacement + chronic data grids (grid wave 3): default column order (item code
// before the item name where both are columns) and a saved per-user order from the server is applied to
// headers and cells. Pinned columns (tick box, row arrows, actions, the expand/name column) keep their slot.
// API mocked.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

const fx = vi.hoisted(() => ({}))
vi.mock('../api/client', () => {
  // plain functions (not vi.fn): restoreMocks must not wipe them between tests; data by method name
  const api = () => new Proxy({}, { get: (_t, k) => () => Promise.resolve({ data: fx[k] ?? {} }) })
  return {
    default: api(), insuranceApi: api(), financeApi: api(), replacementApi: api(), chronicApi: api(), enrichmentApi: api(),
    branchesApi: api(), itemsApi: api(), usersApi: api(), authApi: api(), personalApi: api(), exportJobsApi: api(),
    migrateLegacyTokens: () => {},
    gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() },
  }
})
vi.mock('../components/DataFreshnessBar', () => ({ default: () => null }))
vi.mock('../components/ItemSearchWidget', () => ({ default: () => null }))
vi.mock('../components/InsuranceReceiptResults', () => ({ default: () => null }))
vi.mock('./replacement/WorkflowPanel', () => ({ default: () => null }))
vi.mock('../help/useHelpTab', () => ({ default: () => {} }))
vi.mock('../hooks/usePermission', () => ({ usePermission: () => false, usePermissionAny: () => false, default: () => false }))
vi.mock('../store/authStore', () => {
  const state = { user: null }
  const useAuthStore = sel => (sel ? sel(state) : state)
  useAuthStore.getState = () => state
  return { default: useAuthStore }
})

const { gridLayoutApi } = await import('../api/client')
const { default: InsuranceClaimsPage } = await import('./InsuranceClaimsPage')
const { default: InsuranceItemOverridesPage } = await import('./InsuranceItemOverridesPage')
const { default: InsuranceReportsPage } = await import('./InsuranceReportsPage')
const { default: InsuranceRostersPage } = await import('./InsuranceRostersPage')
const { default: ContractReceivablesPage } = await import('./ContractReceivablesPage')
const { default: ReplacementCaseDetailPage } = await import('./ReplacementCaseDetailPage')
const { default: ChronicClassifierPage } = await import('./ChronicClassifierPage')

function show(ui) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>)
}
function colsOf(container, probe) {
  const th = container.querySelector(`th[data-col="${probe}"]`)
  return th ? [...th.closest('tr').querySelectorAll('th')].map(h => h.getAttribute('data-col')) : null
}
const tab = name => async () => fireEvent.click(await screen.findByRole('button', { name }))
const pickClient = async () => {
  await screen.findByText('جهة 1')
  fireEvent.change(document.querySelector('[data-tour="insurance-rosters-client"]'), { target: { value: '1' } })
}
// the saved order is the reverse of the movable columns; pinned ones stay at their default index
function reversedWithPinned(order, pinned = []) {
  const free = order.filter(k => !pinned.includes(k)).reverse()
  order.forEach((k, i) => { if (pinned.includes(k)) free.splice(i, 0, k) })
  return free
}

const MOTALBA = { claim_id: 1, claim_number: 'M1', client: 'جهة', subclient: 'فئة', period_from: '2026-11-01', period_to: '2026-11-30',
  status: 'draft', rx_count: 2, net: 10, gp: 2, gp_pct: 20, balance: 10, bridge: { final_net: 10 } }

let saved = {}
beforeEach(() => {
  saved = {}
  gridLayoutApi.get.mockImplementation(grid => Promise.resolve({ data: { grid, order: saved[grid] || [] } }))
  gridLayoutApi.put.mockResolvedValue({ data: {} })
  gridLayoutApi.reset.mockResolvedValue({})
  for (const k of Object.keys(fx)) delete fx[k]
  Object.assign(fx, {
    list: [],
    // /insurance
    claims: { results: [{ id: 1, claim_number: 'M1', client_name: 'جهة', subclient_name: 'فئة', status: 'draft',
                          period_from: '2026-11-01', period_to: '2026-11-30', final_rx_count: 2, final_net_after: 10 }] },
    clients: { results: [{ id: 1, name: 'جهة 1' }] }, subclients: { results: [] }, cacheStats: {},
    // /insurance/item-overrides
    itemOverrides: { results: [{ id: 1, item_code: 'C1', item_name: 'Panadol', mode: 'force', forced_category: 'local', is_active: true }] },
    // /insurance/reports
    portfolio: { motalbas: [MOTALBA], totals: { motalbas: 1, rx_count: 2 }, trend: [],
                 branches: [{ branch: '1', motalbas: 1, rx: 2, net: 10, gp: 2, gp_pct: 20 }],
                 by_branch_claim: [], sellers: [], categories: [], moves: [] },
    // /insurance/rosters
    rosters: { client: { id: 1 }, counts: { members: 1 }, ruled_out: [],
               members: [{ name: 'أحمد', subclient: 'فئة', count: 1, last: '2026-11-01', sources: ['history'], other_companies: [] }] },
    // /finance/receivables
    receivablesSummary: { totals: {}, groups: [{ group_name: 'G', net_receivable: 5, overdue: 0,
                                                 contracts: [{ personcode: 'P1', name: 'x', buckets: { '0-30': 5 } }] }] },
    // /replacement/:id
    get: { id: 1, number: 'R1', status: 'open', origin: 'reconstructed', documents: [], exceptions: [], ledger: [], reconciliation: [],
           items: [{ id: 1, itemcode: 'C1', item_name: 'Panadol', disposition: 'other', disposition_label: 'أخرى', qty_prescribed: 1 }],
           tree: { id: 't', kind: 'case', title: 'R1', children: [] },
           redeemed_products: 0, redeemed_cash: 0, redeemed_unclassified: 0, entitlement: 0, outstanding: 0 },
    // /chronic-classifier
    getItemSummary: {}, listIngredients: [], listTags: [],
    listItems: { results: [{ id: 1, name: 'Panadol', softech_id: 'C1' }], count: 1 },
  })
})
afterEach(cleanup)

const MONEY = ['local_before', 'imported_before', 'tarsia_before', 'gross', 'discount', 'net', 'patient_share', 'cost', 'gp']

// [grid key, render, probe column, default order, pinned keys, after-render step]
const CASES = [
  ['insurance.claims', () => <InsuranceClaimsPage />, 'final_net_after',
    ['sel', 'claim_number', 'client_name', 'subclient_name', 'period_from', 'final_rx_count', 'final_gross_before',
     'final_total_discount', 'final_net_after', 'total_paid', 'balance', 'status', 'actions'], ['sel', 'actions']],
  ['insurance.item_overrides', () => <InsuranceItemOverridesPage />, 'mode',
    ['item_code', 'item_name', 'mode', 'forced_category', 'is_active', 'reason', 'actions'], ['actions']],
  ['insurance.reports.motalbas', () => <InsuranceReportsPage />, 'rx_count',
    ['sel', 'move', 'claim_number', 'client', 'subclient', 'period_from', 'status', 'rx_count', ...MONEY,
     'gp_pct', 'local_gp_pct', 'imported_gp_pct', 'tarsia_gp_pct', 'balance'], ['sel', 'move'], tab('المطالبات')],
  ['insurance.reports.branches', () => <InsuranceReportsPage />, 'patient_share',
    ['branch_label', 'motalbas', 'rx', 'net', 'patient_share', 'revenue', 'cost', 'gp', 'gp_pct'], [], tab('الفروع')],
  ['insurance.rosters', () => <InsuranceRostersPage />, 'group_label',
    ['name', 'subclient', 'group_label', 'count', 'last', 'sources', 'elsewhere'], [], pickClient],
  ['contracts.receivables', () => <ContractReceivablesPage />, 'overdue',
    ['name', 'net_receivable', '0-30', '31-60', '61-90', '91-180', '>180', 'overdue', 'agreed_days', 'measured_days',
     'softech_receivable', 'difference'], ['name']],
  ['replacement.case.items', () => <ReplacementCaseDetailPage />, 'qty_prescribed',
    ['itemcode', 'item_name', 'disposition_label', 'qty_prescribed', 'qty_replaced', 'public_unit_price', 'contract_unit_price',
     'purchase_unit_price', 'applied_deduction_pct', 'eligible_public_value'], [], tab('الأصناف')],
  ['chronic.items', () => <ChronicClassifierPage />, 'ingredient',
    ['softech_id', 'name', 'ingredient', 'classification', 'actions'], ['actions']],
]

const CODE_NAME = [['item_code', 'item_name'], ['itemcode', 'item_name'], ['softech_id', 'name']]

describe('insurance + contracts grids — movable columns', () => {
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

  it('reports totals row: the label follows the first no-sum column, sums stay under their column', async () => {
    saved['insurance.reports.motalbas'] = ['rx_count', 'claim_number', 'client', 'subclient', 'period_from', 'status', ...MONEY,
      'gp_pct', 'local_gp_pct', 'imported_gp_pct', 'tarsia_gp_pct', 'balance']
    const { container } = show(<InsuranceReportsPage />)
    await tab('المطالبات')()
    await waitFor(() => expect(colsOf(container, 'rx_count')?.[2]).toBe('rx_count'))
    const total = [...container.querySelectorAll('tbody tr')].find(tr => tr.textContent.includes('الإجمالى ('))
    const cells = [...total.children]
    expect(cells[2].textContent).toBe('2')                      // rx_count sum moved with its column
    expect(cells[3].getAttribute('colspan')).toBe('5')          // label run: claim_number … status
  })
})
