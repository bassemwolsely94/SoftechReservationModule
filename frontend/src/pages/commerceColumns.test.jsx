// POS / commerce / replacement grids (grid wave 4): default column order (item code before the item
// name where both exist) and a saved per-user order from the server is applied to headers and cells.
// API mocked. POS checkout / cart tables and mobile pages stay fixed and are not covered here.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

const fx = vi.hoisted(() => ({}))
vi.mock('../api/client', () => {
  // plain functions (not vi.fn): restoreMocks must not wipe them between tests
  const api = name => new Proxy({}, {
    get: (_t, k) => (...a) => Promise.resolve({ data: typeof fx[name]?.[k] === 'function' ? fx[name][k](...a) : (fx[name]?.[k] ?? []) }),
  })
  const names = ['commerceApi', 'paymentAuditApi', 'compositionApi', 'replacementApi', 'branchesApi']
  return { ...Object.fromEntries(names.map(n => [n, api(n)])),
           default: { get: (url = '') => Promise.resolve({ data: fx.items?.(url) ?? {} }) },
           gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() } }
})
vi.mock('../help/useHelpTab', () => ({ default: () => {} }))
vi.mock('../hooks/useBranchLabels', () => ({ default: () => b => b }))
vi.mock('../components/ItemSearchWidget', () => ({ default: () => null }))

const { gridLayoutApi } = await import('../api/client')
const { default: CommerceDocumentsPage } = await import('./CommerceDocumentsPage')
const { default: PaymentAuditPage } = await import('./PaymentAuditPage')
const { default: IngredientSearchPage } = await import('./IngredientSearchPage')
const { default: ReplacementCasesPage } = await import('./ReplacementCasesPage')
const { default: WorkflowPanel } = await import('./replacement/WorkflowPanel')
const { default: AdvancedItemSearchModal } = await import('../components/AdvancedItemSearchModal')

function show(ui) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>)
}
function cols(container, probe) {
  const th = container.querySelector(`th[data-col="${probe}"]`)
  return th ? [...th.closest('tr').querySelectorAll('th')].map(h => h.getAttribute('data-col')) : []
}
// wait until the header row holding `probe` starts with `head`
const expectHead = (container, probe, head) =>
  waitFor(() => expect(cols(container, probe).slice(0, head.length)).toEqual(head))
// the cells of the first body row of the table holding `probe`, by their text
function firstRowTexts(container, probe) {
  const table = container.querySelector(`th[data-col="${probe}"]`).closest('table')
  return [...table.querySelector('tbody tr').querySelectorAll('td')].map(td => td.textContent.trim())
}

let saved = {}
beforeEach(() => {
  saved = {}
  gridLayoutApi.get.mockImplementation(grid => Promise.resolve({ data: { grid, order: saved[grid] || [] } }))
  gridLayoutApi.put.mockResolvedValue({ data: {} })
  gridLayoutApi.reset.mockResolvedValue({})
  Object.assign(fx, {
    commerceApi: {
      status: { enabled: true, types: [] },
      documents: [{ id: 1, number: 'QT-1', type_name: 'عرض سعر', recipient_name: 'مستشفى', doc_date: '2026-12-01',
                    status: 'draft', line_count: 2, total: '150' }],
      recipients: [],
    },
    paymentAuditApi: {
      exceptions: [{ id: 1, exception_type: 'x', exception_type_label: 'فرق مبلغ', payment_amount: '50', payment_ref: 'R-9',
                     status: 'open', status_label: 'مفتوح', created_at: '2026-12-01T10:00:00Z' }],
      statements: [],
    },
    compositionApi: {
      searchFacets: { units: [], dosage_forms: [], classes: [] },
      searchMolecules: [],
      search: { count: 1, results: [{ id: 1, item: 5, item_name: 'NORVASC 5', item_softech_id: '777', molecule: 'AMLODIPINE',
                                      strength_value: '5', strength_unit: 'mg', dosage_form: 'TAB', class_name: 'CCB', source: 'approved' }] },
    },
    replacementApi: {
      summary: { totals: {}, outstanding_split: {} },
      list: { count: 1, results: [{ id: 1, number: 'RC-1', patient_name: 'مريض', softech_pic: '123', branch_name: 'فرع',
                                     supplier_personcode: '4472', purchase_docnumber: '55', purchase_date: '2026-12-01',
                                     entitlement: '100', redeemed_products: '0', redeemed_cash: '0', redeemed_unclassified: '0',
                                     outstanding: '100', status: 'entitlement_active', status_label: 'رصيد قائم',
                                     link_confidence: 'high', open_exceptions: 0 }] },
    },
    items: url => (url.includes('filter-options') ? {} : {
      count: 1, results: [{ id: 1, softech_id: '101', name: 'ALPHA ONE', pack_price: '10', unit_price: '1', total_stock: 5 }],
    }),
  })
})
afterEach(cleanup)

describe('commerce documents grid', () => {
  it('default order, then a saved order moves headers and cells; «فتح» stays pinned', async () => {
    let { container } = show(<CommerceDocumentsPage />)
    await expectHead(container, 'number', ['number', 'type', 'recipient', 'date', 'status', 'lines', 'total', 'open'])
    cleanup()
    saved['commerce.documents'] = ['total', 'number', 'type', 'recipient', 'date', 'status', 'lines']
    ;({ container } = show(<CommerceDocumentsPage />))
    await expectHead(container, 'number', ['total', 'number'])
    const cells = firstRowTexts(container, 'number')
    expect(cells[0]).toBe('150.00')
    expect(cells[1]).toBe('QT-1')
    expect(cells.at(-1)).toBe('فتح ←')
    expect(await screen.findByText('استعادة الترتيب')).toBeTruthy()
  })
})

describe('payment audit exceptions grid', () => {
  it('saved order applies; the action column stays last', async () => {
    saved['finance.payment-audit.exceptions'] = ['ref', 'type', 'amount', 'status', 'date']
    const { container } = show(<PaymentAuditPage />)
    await expectHead(container, 'type', ['ref', 'type', 'amount', 'status', 'date', 'action'])
    expect(firstRowTexts(container, 'type').slice(0, 2)).toEqual(['R-9', 'فرق مبلغ'])
  })
})

describe('ingredient search grid', () => {
  it('default order, then a saved order', async () => {
    let { container } = show(<IngredientSearchPage />)
    fireEvent.change(screen.getByPlaceholderText(/AMLODIPINE/), { target: { value: 'amlo' } })
    await expectHead(container, 'item', ['item', 'molecule', 'strength', 'form', 'class', 'source'])
    cleanup()
    saved['chronic.ingredient-search'] = ['molecule', 'item', 'strength', 'form', 'class', 'source']
    ;({ container } = show(<IngredientSearchPage />))
    fireEvent.change(screen.getByPlaceholderText(/AMLODIPINE/), { target: { value: 'amlo' } })
    await screen.findByText('NORVASC 5')
    await expectHead(container, 'item', ['molecule', 'item'])
    expect(firstRowTexts(container, 'item')[0]).toBe('AMLODIPINE')
  })
})

describe('replacement cases grid', () => {
  it('default order, then a saved order', async () => {
    let { container } = show(<ReplacementCasesPage />)
    await expectHead(container, 'number', ['number', 'patient', 'branch'])
    expect(cols(container, 'number')).toHaveLength(13)
    cleanup()
    saved['replacement.cases'] = ['outstanding', 'number', 'patient', 'branch', 'supplier', 'purchase', 'entitlement',
                                   'products', 'cash', 'unclassified', 'status', 'confidence', 'exceptions']
    ;({ container } = show(<ReplacementCasesPage />))
    await screen.findByText('RC-1')
    await expectHead(container, 'number', ['outstanding', 'number'])
    expect(firstRowTexts(container, 'number')[1]).toBe('RC-1')
  })
})

describe('replacement entitlement lines (case workspace)', () => {
  const c = { id: 1, status: 'approved', version: 1, workflow: { live: true, can: {} },
              current_calc: { rule_label: 'r', lines: [{ itemcode: 'A1', name: 'ITEM A', qty: '2', public_price: '10', eligible: '20',
                                                        deduction_pct: '25', unit_net: '7.5', entitlement: '15' }] } }
  it('saved order applies to headers and cells', async () => {
    saved['replacement.case.calc-lines'] = ['entitlement', 'name', 'qty', 'public_price', 'eligible', 'deduction_pct', 'unit_net']
    const { container } = show(<WorkflowPanel c={c} />)
    await expectHead(container, 'name', ['entitlement', 'name', 'qty'])
    expect(firstRowTexts(container, 'name')[1]).toBe('ITEM A')
  })
})

describe('advanced item search results', () => {
  it('كود before الاسم by default; a saved order keeps «#» and «اختر» pinned', async () => {
    let { container } = show(<AdvancedItemSearchModal onSelect={vi.fn()} onClose={vi.fn()} />)
    fireEvent.click(screen.getByText('بحث'))
    await expectHead(container, 'code', ['n', 'code', 'name'])
    expect(cols(container, 'code').at(-1)).toBe('pick')
    cleanup()
    saved['items.advanced-search'] = ['name', 'code', 'sci', 'barcode', 'category', 'pack_price', 'unit_price', 'stock',
                                        'fmi', 'fridge', 'supplier', 'producer']
    ;({ container } = show(<AdvancedItemSearchModal onSelect={vi.fn()} onClose={vi.fn()} />))
    fireEvent.click(screen.getByText('بحث'))
    await screen.findByText('ALPHA ONE')
    await expectHead(container, 'code', ['n', 'name', 'code'])
    expect(firstRowTexts(container, 'code')[2]).toBe('101')
  })
})
