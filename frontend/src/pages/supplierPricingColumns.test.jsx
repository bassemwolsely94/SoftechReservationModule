// Suppliers / purchasing / pricing / exceptions grids (grid wave 4): default column order (item code
// before the item name where both are columns) and a saved per-user order from the server is applied
// to headers and cells. API mocked.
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
  const names = ['procurementIntelApi', 'financeApi', 'purchasingApi', 'pricingApprovalsApi', 'chequesApi',
                 'branchesApi', 'transitsApi', 'batchesApi', 'supplyApi', 'insightsApi', 'reconciliationApi',
                 'exportJobsApi', 'syncApi', 'itemsApi']
  const http = {
    get: url => Promise.resolve({ data: fx.http?.[url] ?? {} }),
    post: () => Promise.resolve({ data: {} }),
  }
  return { default: http, ...Object.fromEntries(names.map(n => [n, api(n)])),
           gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() } }
})
vi.mock('../components/DataFreshnessBar', () => ({ default: () => null }))
vi.mock('../components/ProcurementFilters', () => ({ useProcurementFilters: () => ({ params: {}, options: {} }) }))
vi.mock('../hooks/usePermission', () => ({ usePermission: () => true, usePermissionAny: () => true, default: () => true }))
vi.mock('../help/useHelpTab', () => ({ default: () => {} }))
vi.mock('../store/authStore', () => {
  const state = { user: { role: 'admin', is_staff: true } }
  const useAuthStore = sel => (typeof sel === 'function' ? sel(state) : state)
  useAuthStore.getState = () => state
  return { default: useAuthStore }
})

const { gridLayoutApi } = await import('../api/client')
const { default: SupplierCategoriesPage } = await import('./SupplierCategoriesPage')
const { default: SupplierPerformancePage } = await import('./SupplierPerformancePage')
const { default: SupplierSegmentationPage } = await import('./SupplierSegmentationPage')
const { default: SupplierTermsPage } = await import('./SupplierTermsPage')
const { default: PurchasingPage } = await import('./PurchasingPage')
const { default: FocAnalysisPage } = await import('./FocAnalysisPage')
const { default: PricingApprovalsPage } = await import('./PricingApprovalsPage')
const { default: SlaPanel } = await import('./pricing/SlaPanel')
const { default: ReplicationAuditPanel } = await import('./pricing/ReplicationAuditPanel')
const { default: InsightsPanel } = await import('./pricing/InsightsPanel')
const { default: ChequePlanningPage } = await import('./ChequePlanningPage')
const { default: InTransitTab } = await import('../components/InTransitTab')
const { default: ReturnWindowTab } = await import('../components/ReturnWindowTab')
const { default: HqExceptionsTab } = await import('../components/HqExceptionsTab')
const { default: ExceptionCenterPage } = await import('./ExceptionCenterPage')
const { default: ReconciliationPage } = await import('./ReconciliationPage')

function show(ui) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>)
}
function colsOf(container, probe) {
  const th = container.querySelector(`th[data-col="${probe}"]`)
  return th ? [...th.closest('tr').querySelectorAll('th')].map(h => h.getAttribute('data-col')) : null
}
const click = text => async () => fireEvent.click(await screen.findByText(text))

let saved = {}
beforeEach(() => {
  saved = {}
  gridLayoutApi.get.mockImplementation(grid => Promise.resolve({ data: { grid, order: saved[grid] || [] } }))
  gridLayoutApi.put.mockResolvedValue({ data: {} })
  gridLayoutApi.reset.mockResolvedValue({})
  for (const k of Object.keys(fx)) delete fx[k]
  Object.assign(fx, {
    procurementIntelApi: {
      listCategories: [{ id: 1, code: 'LOCAL', name_ar: 'محلي', color: 'blue', sort_order: 1, supplier_count: 3, rule_count: 1, is_active: true }],
      listRules: [], personCodes: {},
      listSuppliers: { results: [{ supplier_code: 'S1', supplier_name: 'Sup', total_score: 70, value_30d: 5 }] },
      segmentsSummary: { categories: [] },
      listSegments: [{ id: 1, supplier_code: 'S1', supplier_name: 'Sup', supplier_category: 'LOCAL', purchase_value_365d: 1000 }],
      focAnalysis: {}, expiryReturns: {},
      taxBurden: { by_supplier: [{ supplier_code: 'S1', supplier_name: 'Sup', total_value: 1000, total_vat: 140, tax_rate_pct: 14 }] },
    },
    financeApi: {
      supplierTerms: { suppliers: [], terms: [], coverage: {} },
      supplierTermsEarlyPay: { open: [{ invoice_id: 1, personcode: 'P1', supplier: 'Sup', categories: ['local'], open_amount: 100,
                                        deadline: '2026-12-20', docdate: '2026-12-01', branchcode: '01' }] },
    },
    purchasingApi: {
      dashboard: { flagged_list: [{ id: 7, item_name: 'Panadol', softech_id: '1001', branch_name: 'B', qty: 2, days_since: 30 }],
                   recommended: [{ item_id: 1, item_name: 'Panadol', softech_id: '1001', request_count: 3, total_qty: 4, accept_rate: 80 }] },
    },
    pricingApprovalsApi: {
      list: [{ id: 1, item_name: 'Panadol', item_softech_id: '1001', status: 'pending', requested_at: '2026-12-01T10:00:00Z',
               old_values: {}, new_values: {} }],
      sla: { requests: [{ id: 1, item_name: 'Panadol', item_softech_id: '1001', age_hours: 2, new_values: { price: 5 } }], buckets: {} },
      scans: [{ id: 3, days_window: 7, items_checked: 10, items_ok: 9, items_with_gaps: 1, started_at: '2026-12-01T10:00:00Z' }],
      whoChangedWhat: {}, discountImpact: { changes: [{ request_id: 1, item_name: 'Panadol', item_softech_id: '1001', changed: {},
                                                         before: { qty: 10, days: 5 }, after: { qty: 12, days: 5 }, qty_lift_pct: 20 }] },
      policyGet: {},
    },
    chequesApi: {
      treasury: {}, plans: [{ id: 5, title: 'Plan A', payee_name: 'Payee', total_amount: 1000, cheque_count: 1, status: 'active' }],
      planDetail: { id: 5, title: 'Plan A', payee_name: 'Payee', status: 'active', cheque_count: 1, cleared_count: 0,
                    instalments: [{ id: 9, instalment_no: 1, due_date: '2027-01-01', amount: 1000, status: 'pending' }] },
    },
    transitsApi: {
      dashboard: {}, list: [{ id: 1, erp_doc_number: '125-1', priority: 'green', days_in_transit: 2, item_count: 3, doc_value: 10,
                              transit_status: 'in_transit' }],
    },
    batchesApi: {
      returnWindow: { suppliers: {}, lines: [{ key: 'k1', item_code: '1001', item_name: 'Panadol', state: 'open', qty: 1, value: 5 }] },
      returnWindowPolicies: { policies: [] },
    },
    insightsApi: { exceptions: { items: [{ key: 'a', rank: 1, title: 'Returns', egp: 500, source_label: 'R', sources: [] }], totals: {} } },
    reconciliationApi: {
      dashboard: {}, candidates: { results: [] }, supplierOptions: [],
      unpaid: { totals: null, suppliers: [{ personcode: 'P1', supplier: 'Sup', softech_balance: 10 }],
                rows: [{ invoice_id: 1, personcode: 'P1', supplier: 'Sup', docnumber: '7' }], row_count: 1 },
    },
    http: {
      '/pos-orders/exceptions/': { buckets: [{ key: 'push_failed', label: 'فشل', count: 1, value_at_risk: 5,
                                               orders: [{ id: 11, branch: '01', doc_value: 5 }] }] },
    },
  })
})
afterEach(cleanup)

// [grid key, render, probe column, default order, after-render step]
const CASES = [
  ['purchasing.categories', () => <SupplierCategoriesPage />, 'code',
    ['sort_order', 'name_ar', 'code', 'supplier_count', 'rule_count', 'status', 'actions']],
  ['purchasing.suppliers', () => <SupplierPerformancePage />, 'total_score',
    ['supplier', 'total_score', 'value_30d', 'net_purchase_value', 'avg_margin_pct', 'return_pct', 'invoice_count',
     'distinct_items', 'last_purchase_date']],
  ['purchasing.segments', () => <SupplierSegmentationPage />, 'supplier_code',
    ['supplier_code', 'supplier_name', 'supplier_category', 'ptcode', 'ptclassifcode', 'purchase_value_365d',
     'invoice_count_365d', 'foc_rate_pct', 'return_pct', 'manual_override', 'action']],
  ['finance.supplier_terms.early', () => <SupplierTermsPage />, 'open_amount',
    ['supplier', 'docdate', 'categories', 'open_amount', 'deadline', 'due_date', 'days_gained', 'discount_pct',
     'discount_value', 'annualised_return_pct'], click('فرص الدفع المبكر')],
  ['purchasing.dashboard.recommended', () => <PurchasingPage />, 'request_count',
    ['softech_id', 'item_name', 'request_count', 'total_qty', 'accept_rate']],
  ['purchasing.dashboard.flagged', () => <PurchasingPage />, 'days_since',
    ['id', 'item_name', 'branch_name', 'qty', 'days_since']],
  ['purchasing.foc.tax_suppliers', () => <FocAnalysisPage />, 'total_vat',
    ['supplier', 'total_value', 'total_vat', 'tax_rate_pct'], click('🧾 العبء الضريبي')],
  ['pricing.approvals', () => <PricingApprovalsPage />, 'requested_at',
    ['idx', 'item__name', 'changes', 'requested_by__first_name', 'requested_at', 'status', 'action']],
  ['pricing.approvals.sla', () => <SlaPanel />, 'age_hours', ['age_hours', 'item_name', 'new', 'requested_by', 'action']],
  ['pricing.replication.scans', () => <ReplicationAuditPanel />, 'items_checked',
    ['id', 'days_window', 'items_checked', 'items_ok', 'items_with_gaps', 'branches_down', 'started_at']],
  ['pricing.insights.discount_impact', () => <InsightsPanel />, 'per_before',
    ['item_name', 'changed', 'per_before', 'per_after', 'qty_lift_pct', 'maturity']],
  ['finance.cheques.instalments', () => <ChequePlanningPage />, 'due_date',
    ['instalment_no', 'due_date', 'amount', 'cheque_number', 'status', 'edit'], click('Plan A')],
  ['transfers.transits', () => <InTransitTab />, 'issue_date',
    ['check', 'doc_number_num', 'priority_rank', 'supply_sort', 'recv_sort', 'issue_date', 'days_in_transit', 'item_count',
     'doc_value', 'transit_status', 'cancellation_available']],
  ['batches.return_window', () => <ReturnWindowTab />, 'batch_no',
    ['sel', 'item', 'loc', 'batch_no', 'expiry_date', 'qty', 'value', 'closes', 'state_label', 'supplier', 'history', 'answer']],
  ['insights.hq_exceptions', () => <HqExceptionsTab />, 'egp',
    ['rank', 'title', 'egp', 'branch_name', 'source_label', 'owner_label', 'since', 'open']],
  ['pos.exceptions.orders', () => <ExceptionCenterPage />, 'age_min',
    ['id', 'branch', 'customer', 'doc_value', 'age_min', 'detail', 'action']],
  ['finance.reconciliation.unpaid.suppliers', () => <ReconciliationPage />, 'softech_balance',
    ['supplier', 'softech_balance', 'invoices', 'matched', 'under_review', 'unpaid_uncovered', 'open_returns', 'net_payable'],
    click('غير المسددة (للمالية)')],
  ['finance.reconciliation.unpaid.invoices', () => <ReconciliationPage />, 'paid_in_softech',
    ['supplier', 'branchcode', 'docnumber', 'supplier_docnumber', 'docdate', 'user', 'doc_value', 'paid_in_softech', 'matched',
     'remaining_calc', 'under_review', 'unpaid_uncovered', 'status', 'comments', 'items'], click('غير المسددة (للمالية)')],
]

// pinned columns (checkbox / action) keep their place: the saved order moves only the movable ones
const PINNED = new Set(['actions', 'action', 'idx', 'sel', 'check', 'edit', 'maturity', 'open', 'answer', 'items'])
const savedOrder = order => {
  const movable = order.filter(k => !PINNED.has(k)).reverse()
  let i = 0
  return order.map(k => (PINNED.has(k) ? k : movable[i++]))
}

describe('supplier / pricing / exceptions grids — movable columns', () => {
  it.each(CASES)('%s: default order', async (grid, ui, probe, order, step) => {
    const { container } = show(ui())
    if (step) await step()
    await waitFor(() => expect(colsOf(container, probe)).toEqual(order))
    expect(gridLayoutApi.get).toHaveBeenCalledWith(grid)
    for (const [code, name] of [['softech_id', 'item_name'], ['supplier_code', 'supplier_name']]) {
      if (order.includes(code) && order.includes(name)) expect(order.indexOf(name)).toBe(order.indexOf(code) + 1)
    }
  })

  it.each(CASES)('%s: a saved order is applied (cells follow)', async (grid, ui, probe, order, step) => {
    const want = savedOrder(order)
    saved[grid] = want
    const { container } = show(ui())
    if (step) await step()
    await waitFor(() => expect(colsOf(container, probe)).toEqual(want))
    const row = container.querySelector(`th[data-col="${probe}"]`).closest('table').querySelector('tbody tr')
    expect(row.children.length).toBe(order.length)
    expect(container.textContent).toContain('استعادة الترتيب')
  })
})
