// Procurement data grids (grid wave 1): default column order (item code before the item name where both
// exist) and a saved per-user order from the server is applied to headers and cells. API mocked.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

const fx = vi.hoisted(() => ({}))
vi.mock('../api/client', () => {
  // plain functions (not vi.fn): restoreMocks must not wipe them between tests
  const api = () => new Proxy({}, { get: (_t, k) => () => Promise.resolve({ data: fx[k] ?? {} }) })
  return { procurementIntelApi: api(), gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() } }
})
vi.mock('../components/DataFreshnessBar', () => ({ default: () => null }))
vi.mock('../components/ProcurementFilters', () => ({ useProcurementFilters: () => ({ params: {} }) }))
vi.mock('../hooks/usePermission', () => ({ usePermissionAny: () => false, default: () => false }))

const { gridLayoutApi } = await import('../api/client')
const { default: ProcurementMarginPage } = await import('./ProcurementMarginPage')
const { default: ProcurementOptimizationPage } = await import('./ProcurementOptimizationPage')
const { default: ProcurementHistoryPage } = await import('./ProcurementHistoryPage')
const { default: ProcurementDashboard } = await import('./ProcurementDashboard')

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
  gridLayoutApi.get.mockImplementation(grid => Promise.resolve({ data: { grid, order: saved[grid] || [] } }))
  gridLayoutApi.put.mockResolvedValue({ data: {} })
  gridLayoutApi.reset.mockResolvedValue({})
  Object.assign(fx, {
    margins: { overall: {}, histogram: [], by_item: [{ item_code: 'C1', avg_margin: 5, net_value: 1 }],
               by_supplier: [{ supplier_code: 'S1', avg_margin: 5, net_value: 1, item_count: 1 }] },
    priceControl: { items: [{ item_code: 'C1', supplier_code: 'S1', price_drift_pct: 12 }] },
    optimization: { top_suppliers: [], avoid_suppliers: [], price_saving_items: [{ item_code: 'C1', saving_pct: 3 }] },
    listMappings: { results: [{ item_code: 'C1', supplier_code: 'S1', confidence_score: 80 }] },
    history: { results: [{ id: 1, item_code: 'C1', item_name: 'Panadol', doc_date: '2026-11-01' }] },
    historySummary: {},
    dashboard: { top_suppliers: [{ supplier_code: 'S1', supplier_name: 'Sup', total_score: 70 }] },
    overview: { monthly_trend: [] },
  })
})
afterEach(cleanup)

// [grid key, render, probe column, default order, after-render step]
const CASES = [
  ['procurement.margins.low_items', () => <ProcurementMarginPage />, 'item_code', ['item_code', 'avg_margin', 'net_value']],
  ['procurement.margins.by_supplier', () => <ProcurementMarginPage />, 'supplier_code', ['supplier_code', 'avg_margin', 'net_value', 'item_count']],
  ['procurement.margins.price_drift', () => <ProcurementMarginPage />, 'min_price',
    ['item', 'supplier', 'min_price', 'max_price', 'avg_price', 'last_price', 'price_drift_pct', 'purchase_count'], tab('مراقبة الأسعار')],
  ['procurement.optimization.savings', () => <ProcurementOptimizationPage />, 'saving_pct',
    ['item', 'supplier_count', 'min_price', 'max_price', 'saving_pct']],
  ['procurement.optimization.mapping', () => <ProcurementOptimizationPage />, 'confidence_score',
    ['item', 'supplier', 'confidence_score', 'is_primary', 'purchase_count', 'avg_price', 'price_drift_pct', 'last_purchase_date'],
    tab('🔗 خريطة المورد-صنف')],
  ['procurement.history', () => <ProcurementHistoryPage />, 'doc_date',
    ['item_code', 'item_name', 'doc_date', 'doc_number', 'branch_code', 'supplier_code', 'supplier_category', 'is_return',
     'net_qty', 'bonus_qty', 'unit_price', 'effective_cost', 'net_value', 'margin_pct', 'vat_value', 'is_foc', 'return_type']],
  ['procurement.dashboard.top_suppliers', () => <ProcurementDashboard />, 'total_score',
    ['supplier_name', 'total_score', 'value_30d', 'avg_margin_pct', 'return_pct', 'distinct_items']],
]

describe('procurement grids — movable columns', () => {
  it.each(CASES)('%s: default order', async (grid, ui, probe, order, step) => {
    const { container } = show(ui())
    if (step) await step()
    await waitFor(() => expect(colsOf(container, probe)).toEqual(order))
    expect(gridLayoutApi.get).toHaveBeenCalledWith(grid)
    if (order.includes('item_code') && order.includes('item_name')) {
      expect(order.indexOf('item_name')).toBe(order.indexOf('item_code') + 1)
    }
  })

  it.each(CASES)('%s: a saved order is applied (cells follow)', async (grid, ui, probe, order, step) => {
    saved[grid] = [...order].reverse()
    const { container } = show(ui())
    if (step) await step()
    await waitFor(() => expect(colsOf(container, probe)).toEqual([...order].reverse()))
    const row = container.querySelector(`th[data-col="${probe}"]`).closest('table').querySelector('tbody tr')
    expect(row.children.length).toBe(order.length)
    expect(container.textContent).toContain('استعادة الترتيب')
  })
})
