// General-ledger data grids (grid wave 3): default column order (account / party code before its name where
// both are columns) and a saved per-user order from the server applied to headers and cells. Pinned columns
// (tick box, actions, the import preview's debit / credit pair) keep their default slot. API mocked.
// Statements (trial balance, account statement, sub-ledger balances, financial statements) stay fixed.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

const fx = vi.hoisted(() => ({}))
vi.mock('../../../api/client', () => {
  // plain functions (not vi.fn): restoreMocks must not wipe them between tests; data by method name
  const api = () => new Proxy({}, { get: (_t, k) => () => Promise.resolve({ data: fx[k] ?? {} }) })
  return {
    default: api(), glApi: api(), branchesApi: api(), personalApi: api(), usersApi: api(), authApi: api(),
    migrateLegacyTokens: () => {},
    gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() },
  }
})
vi.mock('../../../components/DataFreshnessBar', () => ({ default: () => null }))
vi.mock('../../../help/useHelpTab', () => ({ default: () => {} }))
vi.mock('../../../hooks/usePermission', () => {
  const all = { view: true, create: true, edit: true, approve: true, export: true }
  return { usePermissions: () => all, usePermission: () => true, usePermissionAny: () => true, default: () => true }
})
vi.mock('../../../store/authStore', () => {
  const state = { user: null }
  const useAuthStore = sel => (sel ? sel(state) : state)
  useAuthStore.getState = () => state
  return { default: useAuthStore }
})

const { gridLayoutApi } = await import('../../../api/client')
const { default: GLAccountsPage } = await import('./GLAccountsPage')
const { default: GLPartiesPage } = await import('./GLPartiesPage')
const { default: JournalPage } = await import('./JournalPage')
const { default: ExceptionsTab } = await import('./ExceptionsTab')
const { default: MixedPatternsPanel } = await import('./MixedPatternsPanel')
const { default: PostingRulesPage } = await import('./PostingRulesPage')
const { default: SourcePanel } = await import('./SourcePanel')
const { default: SoftechComparePage } = await import('./SoftechComparePage')
const { default: SubledgersPage } = await import('./SubledgersPage')
const { default: PeriodClosePage } = await import('./PeriodClosePage')

function show(ui, url = '/') {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><MemoryRouter initialEntries={[url]}>{ui}</MemoryRouter></QueryClientProvider>)
}
function colsOf(container, probe) {
  const th = container.querySelector(`th[data-col="${probe}"]`)
  return th ? [...th.closest('tr').querySelectorAll('th')].map(h => h.getAttribute('data-col')) : null
}
// first body row that is a data row (group / kind label rows span the whole table)
const dataRow = (table) => [...table.querySelectorAll('tbody tr')].find(tr => tr.children.length > 1)
const click = name => async () => fireEvent.click(await screen.findByText(name))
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
    list: { results: [] },
    // /finance/coa
    groups: [{ id: 1, name: 'النقدية', section: 'balance_sheet', order: 1 }],
    accounts: [{ code: '1101', name: 'الخزينة', group: { id: 1, name: 'النقدية' }, nature: 'debit', is_active: true, party_type: 'none' }],
    trialBalance: { rows: [{ code: '1101', balance: '5.00' }, { code: '1', balance: '5.00' }] },
    // /finance/parties
    parties: { results: [{ id: 1, code: 'S1', name: 'مورد', party_type: 'supplier', status: 'proposed', softech_personcode: '9', softech_name: 'X' }] },
    // /finance/journal
    entries: { results: [{ id: 1, number: 'J-1', status: 'draft', entry_date: '2026-01-02', book: 'general', description: 'قيد', total_debit: '10' }] },
    exceptionsCounts: { total: 0, by_kind: {} },
    exceptions: { results: [{ id: 7, kind: 'no_rule', source_date: '2026-01-02', message: 'لا قاعدة',
                              doc: { source_type: 'credit_sales', branch_code: '1', amounts: { value: '5' }, attrs: { docnumber: 'D1' } } }] },
    mixedPatterns: { results: [{ pattern: 'p1', book: 'cash', manual_accounts: ['1101'], softech_accounts: [], debit: '9', count: 2,
                                 date_from: '2026-01-01', date_to: '2026-01-31', samples: ['s'] }] },
    // /finance/rules
    rules: [{ id: 1, code: 'R1', source_type: 'credit_sales', version: 1, conditions: {}, lines: [], granularity: 'document',
              effective_from: '2026-01-01', is_active: true }],
    // entry source panel
    entrySource: { docs: [{ id: 1, source_key: 'K1', doc_date: '2026-01-02', branch_code: '1', amounts: { value: '1' }, attrs: {}, version: 1, status: 'drafted' }] },
    // /finance/softech-compare
    periods: [{ id: 1, year: 2026, month: 1, label: 'يناير 2026', status: 'closed' }],
    period: { id: 1, year: 2026, month: 1, label: 'يناير 2026', status: 'closed' },
    compare: { lines: [{ id: 1, check_key: 'sales', check_label: 'المبيعات', branch_name: 'فرع', ledger_amount: '1', softech_amount: '1', difference: '0' }] },
    // /finance/subledgers (suppliers vs سداد)
    subledger: { rows: [], totals: { is_total: true } },
    suppliersVsAp: { rows: [{ party_code: 'S1', name: 'مورد', gl_balance: '1', ap_balance: '1', difference: '0', reason: '' }] },
    // /finance/close?tab=stock
    closingStock: { snapshot: { total: '1', excluded_total: '0', read_at: '2026-02-01' },
                    stores: [{ store_code: '10', store_name: 'مخزن', branch_label: 'فرع', included: true, rows: 3, value: '1' }] },
    closingStockStores: [],
  })
})
afterEach(cleanup)

// [grid key, render, probe column, default order, pinned keys, after-render step, url]
const CASES = [
  ['gl.accounts', () => <GLAccountsPage />, 'nature',
    ['code', 'name', 'group', 'nature', 'statement_line', 'party_type', 'is_active', 'balance', 'actions'], ['actions'], click('قائمة')],
  ['gl.parties', () => <GLPartiesPage />, 'proposal_basis',
    ['code', 'name', 'party_type', 'softech_name', 'proposal_basis', 'status', 'actions'], ['actions']],
  ['gl.journal', () => <JournalPage />, 'book',
    ['sel', 'number', 'entry_date', 'book', 'branch_name', 'description', 'total', 'status', 'created_by_name'], ['sel']],
  ['gl.exceptions', () => <ExceptionsTab filters={{}} perms={{ create: true, edit: true, approve: true }} onRunStarted={() => {}} />, '_source',
    ['sel', '_date', '_branch', '_source', '_ref', '_amount', 'message', 'open'], ['sel', 'open']],
  ['gl.exceptions.mixed_patterns', () => <MixedPatternsPanel canCreate />, 'count',
    ['_book', '_manual', '_softech', 'count', '_debit', 'date_from', 'samples'], []],
  ['gl.rules', () => <PostingRulesPage />, 'version',
    ['source_type', 'code', 'version', '_cond', '_lines', 'granularity', 'effective_from', 'is_active'], []],
  ['gl.entry_source', () => <SourcePanel entryId={5} />, '_branch',
    ['source_key', 'doc_date', '_branch', '_amounts', 'attrs', 'version', 'status'], [], click('مصدر القيد (مستندات SOFTECH)')],
  ['gl.softech_compare', () => <SoftechComparePage />, 'ledger_amount',
    ['check_label', 'who', 'ledger_amount', 'softech_amount', 'difference', 'state'], [], null, '/?period=1'],
  ['gl.subledger.suppliers_vs_ap', () => <SubledgersPage />, 'gl_balance',
    ['party_code', 'name', 'gl_balance', 'ap_balance', 'difference', 'reason'], [], click('مقارنة بسداد الموردين')],
  ['gl.close.months', () => <PeriodClosePage />, 'status',
    ['month', 'status', 'closed_by_name', 'closed_at', 'closing_stock_total'], []],
  ['gl.close.stores', () => <PeriodClosePage />, 'branch_label',
    ['store_code', 'store_name', 'branch_label', 'included', 'rows', 'value', 'snapshot_date'], [], null, '/?tab=stock'],
]

const CODE_NAME = [['code', 'name'], ['party_code', 'name'], ['store_code', 'store_name']]

describe('general-ledger grids — movable columns', () => {
  it.each(CASES)('%s: default order', async (grid, ui, probe, order, _pinned, step, url) => {
    const { container } = show(ui(), url)
    if (step) await step()
    await waitFor(() => expect(colsOf(container, probe)).toEqual(order))
    expect(gridLayoutApi.get).toHaveBeenCalledWith(grid)
    for (const [code, name] of CODE_NAME) {
      if (order.includes(code) && order.includes(name)) expect(order.indexOf(name)).toBe(order.indexOf(code) + 1)
    }
  })

  it.each(CASES)('%s: a saved order is applied (cells follow)', async (grid, ui, probe, order, pinned, step, url) => {
    const want = reversedWithPinned(order, pinned)
    saved[grid] = want.filter(k => !pinned.includes(k))
    const { container } = show(ui(), url)
    if (step) await step()
    await waitFor(() => expect(colsOf(container, probe)).toEqual(want))
    const row = dataRow(container.querySelector(`th[data-col="${probe}"]`).closest('table'))
    expect(row.children.length).toBe(order.length)
    expect(container.textContent).toContain('استعادة الترتيب')
  })

  it('gl.accounts: cells follow the saved order and a tree group row still spans every column', async () => {
    saved['gl.accounts'] = ['balance', 'name', 'code', 'group', 'nature', 'statement_line', 'party_type', 'is_active']
    const { container } = show(<GLAccountsPage />)
    await waitFor(() => expect(colsOf(container, 'code')?.slice(0, 3)).toEqual(['balance', 'name', 'code']))
    const rows = [...container.querySelectorAll('tbody tr')]
    const group = rows[0]
    const span = [...group.children].reduce((n, td) => n + Number(td.getAttribute('colspan') || 1), 0)
    expect(span).toBe(9)
    // the group's balance sits under «الرصيد» (now first), its name across the rest
    expect(group.children[0].textContent).toContain('5.00')
    const acct = rows[1]
    expect(acct.children[1].textContent).toContain('الخزينة')
    expect(acct.children[2].textContent).toBe('1101')
  })

  it('gl.accounts: the inline edit row keeps one save cell across balance + actions in the default order', async () => {
    const { container } = show(<GLAccountsPage />)
    fireEvent.click(await screen.findByText('قائمة'))
    fireEvent.click(await screen.findByText('تعديل'))
    const save = await screen.findByText('حفظ')
    const td = save.closest('td')
    expect(td.getAttribute('colspan')).toBe('2')
    expect(td.closest('tr').children.length).toBe(8)
    expect(container.querySelector('th[data-col="actions"]').getAttribute('draggable')).toBe('false')
  })

  it('the trial balance (an accounting statement) stays a fixed table', async () => {
    const { default: TrialBalancePage } = await import('./TrialBalancePage')
    fx.trialBalance = { rows: [{ code: '1101', name: 'الخزينة', group: 'النقدية', opening_debit: '1' }], totals: { balanced: true } }
    const { container } = show(<TrialBalancePage />)
    await screen.findByText('الخزينة')
    expect(container.querySelector('th[data-col]')).toBeNull()
  })
})
