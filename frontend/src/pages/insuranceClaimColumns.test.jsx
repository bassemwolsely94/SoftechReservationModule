// Insurance claim detail grids (grid wave 3): default column order (item code before the item name
// where both exist) and a saved per-user order from the server is applied to headers AND cells.
// Only the order moves — the money cells keep their exact format. API mocked.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

const fx = vi.hoisted(() => ({}))
vi.mock('../api/client', () => {
  // plain functions (not vi.fn): restoreMocks must not wipe them between tests
  const insuranceApi = new Proxy({}, { get: (_t, k) => () => Promise.resolve({ data: fx[k] ?? {} }) })
  return { insuranceApi, gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() } }
})
vi.mock('../components/ClaimFiscalStatus', () => ({ default: () => null }))
vi.mock('../components/ItemSearchWidget', () => ({ default: () => null }))
vi.mock('../help/useHelpTab', () => ({ default: () => {} }))

const { gridLayoutApi } = await import('../api/client')
const { default: InsuranceClaimDetailPage } = await import('./InsuranceClaimDetailPage')

function show() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><MemoryRouter><InsuranceClaimDetailPage /></MemoryRouter></QueryClientProvider>)
}
function colsOf(container, probe) {
  const th = container.querySelector(`th[data-col="${probe}"]`)
  return th ? [...th.closest('tr').querySelectorAll('th')].map(h => h.getAttribute('data-col')) : null
}
// text of the first body row's cells, in on-screen order
function firstRow(container, probe) {
  const table = container.querySelector(`th[data-col="${probe}"]`).closest('table')
  return [...table.querySelector('tbody tr').children].map(td => td.textContent.trim())
}
const tab = name => async () => fireEvent.click(await screen.findByRole('button', { name }))

let saved = {}
beforeEach(() => {
  saved = {}
  gridLayoutApi.get.mockImplementation(grid => Promise.resolve({ data: { grid, order: saved[grid] || [] } }))
  gridLayoutApi.put.mockResolvedValue({ data: {} })
  gridLayoutApi.reset.mockResolvedValue({})
  Object.assign(fx, {
    claimDetail: {
      id: 1, claim_number: 'C-1', client_name: 'X', subclient_name: 'Y', final_rx_count: 1,
      applied_local_disc_pct: 17, applied_imported_disc_pct: 6, applied_tarsia_disc_pct: 0,
      prescriptions: [{ id: 5, sequence: 7, softech_docdate: '2026-12-01', softech_docnumber: '9001',
        softech_branchcode: '150', patient_name: 'AHMED', local_before: 10, imported_before: 0,
        tarsia_before: 0, gross_before: 10, net_after: 8.3 }],
      manual_rx: [], supplements: [], billing_groups: [], payments: [], deductions: [],
    },
    lineEditRuns: [], dateEditRuns: [],
    nameSuggestions: { rows: [{ rx_id: 5, type: 'complete', suggestion: 'AHMED ALI', current_name: 'AHMED',
      date: '2026-12-01', docnumber: '9001', sequence: 7, count: 2 }] },
    claimItems: { item_count: 1, rates: { local: 17, imported: 6, tarsia: 0 },
      items: [{ item_code: 'I1', item_name: 'PANADOL', gross: 5, net: 4.15, discount: 0.85, discount_pct: 17,
        category: 'local', category_label: 'محلى', line_count: 1 }] },
    flaggedLines: { count: 1, pending_count: 1, value_count: 1,
      lines: [{ line_id: 1, prescription_id: 5, flags: ['value'], itemcode: 'I1', item_name: 'PANADOL',
        patient_name: 'AHMED', sequence: 7, docnumber: '9001', quantity: 1, line_total: 5, net_amount: 4.15 }] },
  })
})
afterEach(cleanup)

// [grid key, probe column, default order, open tab, a saved order (pinned columns stay at their slot),
//  [cell index, expected text] pairs checked in the first body row under the saved order]
const CASES = [
  ['insurance.claim.prescriptions', 'sequence',
    ['sel', 'sequence', 'softech_docdate', 'softech_docnumber', 'softech_branchcode', 'patient_name',
     'local_before', 'imported_before', 'tarsia_before', 'gross_before', 'net_after', 'flags', 'actions'],
    null,
    ['sel', 'net_after', 'patient_name', 'sequence', 'softech_docdate', 'softech_docnumber', 'softech_branchcode',
     'local_before', 'imported_before', 'tarsia_before', 'gross_before', 'flags', 'actions'],
    [[1, '8.30'], [3, '7']]],
  ['insurance.claim.items', 'item_code',
    ['row', 'item_code', 'item_name', 'origin', 'contract_classif', 'basic_discount', 'line_count', 'gross',
     'discount_pct', 'discount', 'net', 'category', 'assign'],
    'أصناف المطالبة',
    ['row', 'net', 'item_name', 'item_code', 'origin', 'contract_classif', 'basic_discount', 'line_count', 'gross',
     'discount_pct', 'discount', 'category', 'assign'],
    [[0, '1'], [1, '4.15'], [2, 'PANADOL'], [3, 'I1']]],
  ['insurance.claim.revision', 'itemcode',
    ['flags', 'itemcode', 'item_name', 'patient_name', 'sequence', 'docnumber', 'branchcode', 'docdate',
     'quantity', 'line_total', 'net_amount', 'approval', 'note'],
    'مراجعة الفروق',
    ['net_amount', 'item_name', 'flags', 'itemcode', 'patient_name', 'sequence', 'docnumber', 'branchcode', 'docdate',
     'quantity', 'line_total', 'approval', 'note'],
    [[0, '4.15'], [1, 'PANADOL'], [3, 'I1']]],
  ['insurance.claim.name_review', 'current_name',
    ['sel', 'sequence', 'date', 'docnumber', 'current_name', 'type', 'suggestion', 'count', 'actions'],
    'مراجعة الأسماء',
    ['sel', 'suggestion', 'current_name', 'sequence', 'date', 'docnumber', 'type', 'count', 'actions'],
    [[1, 'AHMED ALI'], [2, 'AHMED']]],
]

describe('insurance claim detail grids — movable columns', () => {
  it.each(CASES)('%s: default order', async (grid, probe, order, tabName) => {
    const { container } = show()
    if (tabName) await tab(tabName)()
    await waitFor(() => expect(colsOf(container, probe)).toEqual(order))
    expect(gridLayoutApi.get).toHaveBeenCalledWith(grid)
    const code = order.includes('item_code') ? 'item_code' : order.includes('itemcode') ? 'itemcode' : null
    if (code) expect(order.indexOf('item_name')).toBe(order.indexOf(code) + 1)
  })

  it.each(CASES)('%s: a saved order moves headers and cells together', async (grid, probe, _order, tabName, expected, cells) => {
    saved[grid] = expected   // pinned keys in a saved list are ignored: they keep their default slot
    const { container } = show()
    if (tabName) await tab(tabName)()
    await waitFor(() => expect(colsOf(container, probe)).toEqual(expected))
    const row = firstRow(container, probe)
    expect(row).toHaveLength(expected.length)
    for (const [i, text] of cells) expect(row[i]).toContain(text)
  })
})
