// Wave 2a — «متابعة المبيعات» list view on the shared selection. bulkAction names each failed task
// ({task_id, error}); the answer is trusted only when processed + errors adds up to what we sent.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

const toastMock = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn() }))

vi.mock('../api/client', () => ({
  followupsApi: {
    dashboard: vi.fn(), list: vi.fn(), grouped: vi.fn(), filterMeta: vi.fn(), bulkAction: vi.fn(),
    createCampaign: vi.fn(),
  },
  branchesApi: { list: vi.fn() },
}))
vi.mock('../components/ui', async orig => ({ ...(await orig()), useToast: () => toastMock }))
vi.mock('../components/ModuleNotificationBell', () => ({ default: () => null }))
vi.mock('../components/BranchMultiSelect', () => ({ default: () => null }))
vi.mock('../components/MultiSelectFilter', () => ({ default: () => null }))
vi.mock('../components/followups/CallListsPanel', () => ({ default: () => null }))
vi.mock('../components/pbx/DialButton', () => ({ default: () => null }))
vi.mock('../components/CanDo', () => ({ default: ({ children }) => children }))
vi.mock('../hooks/useRoles', () => ({ default: () => ({ data: [] }), roleOptions: () => [] }))
vi.mock('../help/useHelpTab', () => ({ default: () => {} }))

const { followupsApi, branchesApi } = await import('../api/client')
const { default: FollowUpsPage } = await import('./FollowUpsPage')

const mk = (id, extra = {}) => ({
  id, status: 'pending', is_pinned: false, priority_score: 0.1, phone_invalid: false,
  customer: { id: id * 10, name: `عميل ${id}`, phone_available: false }, product: { name: `دواء ${id}` }, refill: {},
  ...extra,
})
const ROWS = [mk(1), mk(2), mk(3)]

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><MemoryRouter><FollowUpsPage /></MemoryRouter></QueryClientProvider>)
}
const cardOf = n => screen.getByText(`عميل ${n}`).closest('[class*="rounded-xl"]')
const box = n => cardOf(n).querySelector('input[type=checkbox]')
const header = () => screen.getByLabelText('تحديد الكل')
const bar = () => screen.getByTestId('followups-bulk-bar')

async function openList() {
  renderPage()
  fireEvent.click(await screen.findByText(/قائمة/, { selector: 'button' }))
  await screen.findByText('عميل 1')
}

beforeEach(() => {
  vi.clearAllMocks()
  followupsApi.dashboard.mockResolvedValue({ data: {} })
  followupsApi.filterMeta.mockResolvedValue({ data: {} })
  followupsApi.grouped.mockResolvedValue({ data: [] })
  followupsApi.list.mockResolvedValue({ data: { results: ROWS } })
  followupsApi.bulkAction.mockResolvedValue({ data: { processed: 3, errors: [] } })
  branchesApi.list.mockResolvedValue({ data: [] })
})
afterEach(cleanup)

describe('FollowUpsPage list selection', () => {
  it('real wiring: ▣ some, ☑ all, ☑ click clears; the bar says «n محدد من total»', async () => {
    await openList()
    expect(screen.queryByTestId('followups-bulk-bar')).toBeNull()
    fireEvent.click(box(1))
    expect(header().indeterminate).toBe(true)
    expect(bar().textContent).toContain('1 محدد من 3')
    fireEvent.click(header())
    expect(header().checked).toBe(true)
    fireEvent.click(header())
    expect(header().checked).toBe(false)
    expect(screen.queryByTestId('followups-bulk-bar')).toBeNull()
  })

  it('a clean bulk action sends the same payload; the cards end faded, unticked', async () => {
    await openList()
    fireEvent.click(header())
    fireEvent.click(bar().querySelectorAll('[data-tour="followups-tasks-bulk-status"]')[0])
    await waitFor(() => expect(followupsApi.bulkAction).toHaveBeenCalledWith([1, 2, 3], 'mark_called', { note: '' }))
    await waitFor(() => expect(cardOf(1).className).toContain('opacity-50'))
    expect(box(1).checked).toBe(false)
    expect(screen.queryByTestId('followups-bulk-bar')).toBeNull()
  })

  it('a failed task stays ticked with its reason; the others fade; the count line stays', async () => {
    followupsApi.bulkAction.mockResolvedValue({ data: { processed: 2, errors: [{ task_id: 2, error: 'لا يمكن' }] } })
    await openList()
    fireEvent.click(header())
    fireEvent.click(bar().querySelectorAll('[data-tour="followups-tasks-bulk-status"]')[1])
    await waitFor(() => expect(cardOf(1).className).toContain('opacity-50'))
    expect(cardOf(2).className).not.toContain('opacity-50')
    expect(box(2).checked).toBe(true)
    expect(screen.getByText('لا يمكن')).toBeTruthy()
    expect(toastMock.warning).toHaveBeenCalledWith('تم 2 · فشل 1')
    expect(bar().textContent).toContain('1 محدد من 1')
  })

  it('an answer that does not add up falls back to counts only: unticks all, marks nothing', async () => {
    followupsApi.bulkAction.mockResolvedValue({ data: { processed: 1, errors: [{ task_id: 2, error: 'لا يمكن' }] } })
    await openList()
    fireEvent.click(header())
    fireEvent.click(bar().querySelectorAll('[data-tour="followups-tasks-bulk-status"]')[1])
    await waitFor(() => expect(box(1).checked).toBe(false))
    expect(box(2).checked).toBe(false)
    expect(cardOf(1).className).not.toContain('opacity-50')
    expect(screen.queryByText('لا يمكن')).toBeNull()
    expect(toastMock.warning).toHaveBeenCalledWith('تم 1 · فشل 1')
  })

  it('pin marks nothing acted: done tasks just untick', async () => {
    await openList()
    fireEvent.click(box(1))
    fireEvent.click(bar().querySelectorAll('[data-tour="followups-tasks-bulk-status"]')[3])
    await waitFor(() => expect(followupsApi.bulkAction).toHaveBeenCalledWith([1], 'pin', { note: '' }))
    await waitFor(() => expect(box(1).checked).toBe(false))
    expect(cardOf(1).className).not.toContain('opacity-50')
  })

  it('apply preset leaves the done rows faded in place', async () => {
    await openList()
    followupsApi.bulkAction.mockResolvedValue({ data: { processed: 1, errors: [] } })
    fireEvent.click(box(1))
    fireEvent.click(bar().querySelector('[data-tour="followups-tasks-bulk-preset"]'))
    fireEvent.click(await screen.findByText('✅ أكّد الحضور للفرع'))
    await waitFor(() => expect(followupsApi.bulkAction).toHaveBeenCalledWith([1], 'apply_preset', { preset_id: 'confirmed_visit', note: '' }))
    await waitFor(() => expect(cardOf(1).className).toContain('opacity-50'))
  })

  it('a status-tab change clears the ticks with the note and shows no actions', async () => {
    await openList()
    fireEvent.click(box(1))
    fireEvent.click(screen.getByText(/^مكتمل/, { selector: 'button' }))
    await waitFor(() => expect(bar().textContent).toContain('تم إلغاء التحديد بعد تغيير الفلتر'))
    const b = bar()
    expect(b.querySelector('[data-tour="followups-tasks-bulk-status"]')).toBeNull()
  })
})

describe('FollowUpsPage list paging', () => {
  it('says how many exist, loads more without clearing the ticks', async () => {
    followupsApi.list.mockImplementation(async (params) => (params.page === 2
      ? { data: { count: 4, next: null, results: [mk(4)] } }
      : { data: { count: 4, next: '?page=2', results: ROWS } }))
    await openList()
    expect(followupsApi.list).toHaveBeenCalledWith(expect.objectContaining({ page: 1, page_size: 100 }), expect.anything())
    expect(screen.getByText(/المعروض 3 من 4/)).toBeTruthy()
    fireEvent.click(box(1))
    fireEvent.click(screen.getByRole('button', { name: 'تحميل المزيد' }))
    await screen.findByText('عميل 4')
    expect(box(1).checked).toBe(true)
    expect(bar().textContent).toContain('1 محدد من 4')
    expect(screen.queryByRole('button', { name: 'تحميل المزيد' })).toBeNull()
  })

  it('Fix 6: while more rows exist the select-all box is worded «تحديد المعروض», ticks loaded rows only, and loading more keeps them', async () => {
    followupsApi.list.mockImplementation(async (params) => (params.page === 2
      ? { data: { count: 4, next: null, results: [mk(4)] } }
      : { data: { count: 4, next: '?page=2', results: ROWS } }))
    await openList()
    expect(screen.queryByLabelText('تحديد الكل')).toBeNull()
    fireEvent.click(screen.getByLabelText('تحديد المعروض'))
    expect([1, 2, 3].map(n => box(n).checked)).toEqual([true, true, true])
    expect(bar().textContent).toContain('3 محدد من 3 معروض (الإجمالي 4)')
    fireEvent.click(screen.getByRole('button', { name: 'تحميل المزيد' }))
    await screen.findByText('عميل 4')
    expect([1, 2, 3].map(n => box(n).checked)).toEqual([true, true, true])
    expect(box(4).checked).toBe(false)
    expect(bar().textContent).toContain('3 محدد من 4')
    expect(bar().textContent).not.toContain('معروض')
    expect(screen.getByLabelText('تحديد الكل')).toBeTruthy()
  })
})
