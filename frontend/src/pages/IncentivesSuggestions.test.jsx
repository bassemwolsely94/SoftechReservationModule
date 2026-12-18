// Wave 2b — incentives «اقتراحات»: the shared selection. importRuleItems answers with counts only and
// has no per-item failure, so a clean add fades every sent row and unticks it; an error keeps the ticks.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

vi.mock('../api/client', () => ({
  incentivesApi: { suggestItems: vi.fn(), listRules: vi.fn(), importRuleItems: vi.fn() },
  usersApi: {},
  gridLayoutApi: { get: vi.fn(() => Promise.resolve({ data: { order: [] } })), save: vi.fn(), reset: vi.fn() },
}))
vi.mock('../help/useHelpTab', () => ({ default: () => {} }))
vi.mock('../components/DataFreshnessBar', () => ({ default: () => null }))

const { incentivesApi } = await import('../api/client')
const { SuggestionsTab } = await import('./IncentivesPage')

const it_ = n => ({ item_code: `C${n}`, item_name: `صنف ${n}`, tags: ['near_expiry'], expiry_days: 20 })
const ITEMS = [it_(1), it_(2), it_(3)]
const PROGRAM = { id: 5, name: 'برنامج' }

async function open() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={qc}><SuggestionsTab selectedProgram={PROGRAM} /></QueryClientProvider>)
  fireEvent.click(screen.getByText('تحليل وعرض'))
  await screen.findByText('صنف 1')
}
const rowOf = n => screen.getByText(`صنف ${n}`).closest('tr')
const box = n => rowOf(n).querySelector('input[type=checkbox]')
const header = () => screen.getByLabelText('تحديد الكل')

beforeEach(() => {
  vi.clearAllMocks()
  incentivesApi.suggestItems.mockResolvedValue({ data: { items: ITEMS, count: 3 } })
  incentivesApi.listRules.mockResolvedValue({ data: [{ id: 9, rule_name: 'قاعدة' }] })
  incentivesApi.importRuleItems.mockResolvedValue({ data: { created: 3, updated: 0, deleted: 0, total: 3 } })
})
afterEach(cleanup)

describe('IncentivesPage suggestions selection', () => {
  it('the header box ticks every row and the bar says «n محدد من total»', async () => {
    await open()
    expect(screen.queryByTestId('incentives-suggest-bar')).toBeNull()
    fireEvent.click(header())
    expect(box(1).checked && box(2).checked && box(3).checked).toBe(true)
    expect(screen.getByTestId('incentives-suggest-bar').textContent).toContain('3 محدد من 3')
  })

  it('a clean add sends the same payload, fades the rows and unticks them', async () => {
    await open()
    fireEvent.click(header())
    await waitFor(() => expect(screen.getByText('إضافة 3 للقاعدة')).toBeTruthy())
    fireEvent.click(screen.getByText('إضافة 3 للقاعدة'))
    await waitFor(() => expect(incentivesApi.importRuleItems).toHaveBeenCalledWith('9', {
      items: ITEMS.map(i => ({ item_code: i.item_code, item_name: i.item_name })), mode: 'append',
    }))
    await waitFor(() => expect(rowOf(1).className).toContain('opacity-50'))
    expect(box(1).checked).toBe(false)
    expect(box(1).disabled).toBe(true)
    expect(screen.queryByTestId('incentives-suggest-bar')).toBeNull()
  })

  it('a failed add keeps the ticks and shows the reason', async () => {
    incentivesApi.importRuleItems.mockRejectedValue({ response: { data: { detail: 'ممنوع' } } })
    await open()
    fireEvent.click(box(2))
    await waitFor(() => expect(screen.getByText('إضافة 1 للقاعدة')).toBeTruthy())
    fireEvent.click(screen.getByText('إضافة 1 للقاعدة'))
    await screen.findByText(/ممنوع/)
    expect(box(2).checked).toBe(true)
    expect(rowOf(2).className).not.toContain('opacity-50')
  })

  it('a new «تحليل وعرض» is a new list: ticks clear', async () => {
    await open()
    fireEvent.click(box(1))
    fireEvent.click(screen.getByText('تحليل وعرض'))
    await waitFor(() => expect(screen.getByTestId('incentives-suggest-bar').textContent).toContain('تم إلغاء التحديد بعد تغيير الفلتر'))
    expect(box(1).checked).toBe(false)
    expect(screen.queryByText(/إضافة \d/)).toBeNull()
  })

  it('the bar sits after the table and no overflow-hidden ancestor clips its sticky', async () => {
    await open()
    fireEvent.click(box(1))
    const bar = screen.getByTestId('incentives-suggest-bar')
    expect(rowOf(1).compareDocumentPosition(bar) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(bar.closest('.overflow-hidden')).toBeNull()
  })

  it('a partial answer (skipped > 0) unticks all and marks nothing', async () => {
    incentivesApi.importRuleItems.mockResolvedValue({ data: { created: 1, updated: 0, skipped: 2, total: 1 } })
    await open()
    fireEvent.click(header())
    await waitFor(() => expect(screen.getByText('إضافة 3 للقاعدة')).toBeTruthy())
    fireEvent.click(screen.getByText('إضافة 3 للقاعدة'))
    await waitFor(() => expect(box(1).checked).toBe(false))
    expect(rowOf(1).className).not.toContain('opacity-50')
  })
})
