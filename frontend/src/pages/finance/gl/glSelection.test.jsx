// Table UX wave 2b — the ledger grids (journal drafts, SOFTECH exceptions) on the shared row selection.
// Journal approve sends ids in (entry_date, id) order whatever the tick order (entry numbers follow it);
// refused entries stay ticked with their reason; a filter change clears. Exceptions show the window the
// redraft will really cover and untick after the job starts. API mocked.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

const fx = vi.hoisted(() => ({ fns: {} }))
vi.mock('../../../api/client', () => {
  const api = () => new Proxy({}, {
    get: (_t, k) => (...a) => (fx.fns[k] ? fx.fns[k](...a) : Promise.resolve({ data: fx[k] ?? {} })),
  })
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
const { default: JournalPage } = await import('./JournalPage')
const { default: ExceptionsTab } = await import('./ExceptionsTab')

function show(ui) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>)
}
const draft = (id, date, extra = {}) => ({
  id, number: null, status: 'draft', entry_date: date, book: 'general', description: `قيد ${id}`, total_debit: '10', ...extra,
})
const rowOf = text => screen.getByText(text).closest('tr')
const boxOf = text => rowOf(text).querySelector('input[type=checkbox]')
const header = () => screen.getByLabelText('تحديد الكل')

beforeEach(() => {
  fx.fns = {}
  for (const k of Object.keys(fx)) if (k !== 'fns') delete fx[k]
  gridLayoutApi.get.mockImplementation(grid => Promise.resolve({ data: { grid, order: [] } }))
  gridLayoutApi.put.mockResolvedValue({ data: {} })
  gridLayoutApi.reset.mockResolvedValue({})
  fx.exceptionsCounts = { total: 0, by_kind: {} }
})
afterEach(cleanup)

describe('JournalPage selection', () => {
  const ROWS = [draft(4, '2026-01-03'), draft(2, '2026-01-03'), draft(5, '2026-01-01')]
  beforeEach(() => {
    fx.entries = { results: ROWS }
    fx.entriesApprove = { results: [], approved: 0, refused: 0 }
  })

  it('the header box ticks every draft and the bar says «n محدد من total»', async () => {
    show(<JournalPage />)
    await screen.findByText('قيد 4')
    fireEvent.click(header())
    expect(header().checked).toBe(true)
    expect(screen.getByTestId('journal-bulk-bar').textContent).toContain('3 محدد من 3')
  })

  it('sends ids in (entry_date, id) order even when ticked in reverse', async () => {
    const approve = vi.fn(() => Promise.resolve({ data: { results: [], approved: 0, refused: 0 } }))
    fx.fns.entriesApprove = approve
    show(<JournalPage />)
    await screen.findByText('قيد 4')
    fireEvent.click(boxOf('قيد 4'))
    fireEvent.click(boxOf('قيد 2'))
    fireEvent.click(boxOf('قيد 5'))
    fireEvent.click(screen.getByRole('button', { name: /اعتماد المحدد/ }))
    await waitFor(() => expect(approve).toHaveBeenCalledTimes(1))
    expect(approve.mock.calls[0][0]).toEqual([5, 2, 4])
  })

  it('a refused entry stays ticked with its reason; an approved one fades with its number', async () => {
    fx.fns.entriesApprove = () => {
      fx.entries = { results: [ROWS[1]] }   // the refetch no longer lists the approved drafts
      return Promise.resolve({ data: {
        results: [{ id: 5, ok: true, number: 'JV-2026-1' }, { id: 2, ok: false, code: 'period_closed', detail: 'الفترة مقفولة' },
          { id: 4, ok: true, number: 'JV-2026-2' }], approved: 2, refused: 1,
      } })
    }
    show(<JournalPage />)
    await screen.findByText('قيد 4')
    fireEvent.click(header())
    fireEvent.click(screen.getByRole('button', { name: /اعتماد المحدد/ }))
    await screen.findByText('الفترة مقفولة')
    expect(boxOf('قيد 2').checked).toBe(true)
    expect(boxOf('قيد 5')).toBeNull()
    expect(rowOf('قيد 5').className).toContain('opacity-50')
    expect(rowOf('قيد 5').textContent).toContain('JV-2026-1')
    expect(screen.getByText(/اعتُمد 2 · رُفض 1/)).toBeTruthy()
    expect(screen.getByTestId('journal-bulk-bar').textContent).toContain('1 محدد')
  })

  it('a response that leaves an id out counts as refused, never as done', async () => {
    fx.fns.entriesApprove = () => Promise.resolve({ data: { results: [{ id: 5, ok: true, number: 'JV-1' }], approved: 1, refused: 0 } })
    show(<JournalPage />)
    await screen.findByText('قيد 4')
    fireEvent.click(header())
    fireEvent.click(screen.getByRole('button', { name: /اعتماد المحدد/ }))
    await waitFor(() => expect(boxOf('قيد 4').checked).toBe(true))
    expect(boxOf('قيد 2').checked).toBe(true)
    expect(boxOf('قيد 5').checked).toBe(false)
  })

  it('a filter change clears the ticks and says so', async () => {
    show(<JournalPage />)
    await screen.findByText('قيد 4')
    fireEvent.click(boxOf('قيد 4'))
    expect(screen.getByTestId('journal-bulk-bar').textContent).toContain('1 محدد')
    fireEvent.change(screen.getByPlaceholderText('كود الحساب'), { target: { value: '1101' } })
    await waitFor(() => expect(screen.getByTestId('journal-bulk-bar').textContent).toContain('تم إلغاء التحديد بعد تغيير الفلتر'))
    await screen.findByText('قيد 4')
    expect(boxOf('قيد 4').checked).toBe(false)
  })

  it('above 500 the approve button is disabled with «الحد ٥٠٠ في المرة»', async () => {
    fx.entries = { results: Array.from({ length: 501 }, (_, i) => draft(i + 1, '2026-01-02')) }
    show(<JournalPage />)
    await screen.findByText('قيد 1')
    fireEvent.click(header())
    const bar = screen.getByTestId('journal-bulk-bar')
    expect(bar.textContent).toContain('الحد ٥٠٠ في المرة')
    expect(within(bar).getByRole('button', { name: /اعتماد المحدد/ }).disabled).toBe(true)
  })
})

describe('ExceptionsTab selection', () => {
  const ex = (id, kind, date, type = 'credit_sales') => ({
    id, kind, source_date: date, message: `سبب ${id}`,
    doc: { source_type: type, doc_date: date, branch_code: '1', amounts: { value: '5' }, attrs: { docnumber: `D${id}` } },
  })
  const EXC = [ex(1, 'no_rule', '2026-01-09'), ex(2, 'no_rule', '2026-01-02', 'cash_purchases'), ex(3, 'mixed_manual_entry', '2026-01-05')]
  const tab = (onRunStarted = () => {}) => (
    <ExceptionsTab filters={{}} perms={{ create: true, edit: true, approve: true }} onRunStarted={onRunStarted} />
  )
  beforeEach(() => {
    fx.exceptions = { results: EXC }
    fx.exceptionsCounts = { total: 3, by_kind: { no_rule: 2, mixed_manual_entry: 1 } }
  })

  it('the header box ticks the redraftable rows only', async () => {
    show(tab())
    await screen.findByText('سبب 1')
    expect(boxOf('سبب 3').disabled).toBe(true)
    fireEvent.click(header())
    expect(screen.getByTestId('exceptions-bulk-bar').textContent).toContain('2 محدد من 2')
  })

  it('the bar shows the window and source types that will really be redrafted', async () => {
    show(tab())
    await screen.findByText('سبب 1')
    fireEvent.click(boxOf('سبب 1'))
    expect(screen.getByTestId('exceptions-bulk-bar').textContent).toContain('إعادة ترحيل الفترة 2026-01-09 → 2026-01-09')
    fireEvent.click(boxOf('سبب 2'))
    const text = screen.getByTestId('exceptions-bulk-bar').textContent
    expect(text).toContain('إعادة ترحيل الفترة 2026-01-02 → 2026-01-09')
    expect(text).toContain('كل مستندات الفترة دي هتتعاد، مش المحدد بس')
  })

  it('after the job starts every tick clears and the ids sent are the ticked ones', async () => {
    const redraft = vi.fn(() => Promise.resolve({ data: { run_id: 9 } }))
    fx.fns.exceptionsRedraft = redraft
    const started = vi.fn()
    show(tab(started))
    await screen.findByText('سبب 1')
    fireEvent.click(header())
    fireEvent.click(screen.getByRole('button', { name: /إعادة الترحيل/ }))
    await waitFor(() => expect(started).toHaveBeenCalledWith(9))
    expect(redraft.mock.calls[0][0].slice().sort()).toEqual([1, 2])
    await waitFor(() => expect(screen.queryByTestId('exceptions-bulk-bar')).toBeNull())
    expect(boxOf('سبب 1').checked).toBe(false)
  })

  it('a filter change (kind pill) clears the ticks and says so', async () => {
    show(tab())
    await screen.findByText('سبب 1')
    fireEvent.click(boxOf('سبب 1'))
    fireEvent.click(screen.getByText(/لا توجد قاعدة · 2/))
    await waitFor(() => expect(screen.getByTestId('exceptions-bulk-bar').textContent).toContain('تم إلغاء التحديد بعد تغيير الفلتر'))
  })
})
