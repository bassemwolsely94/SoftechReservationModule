// Wave 2a — «كل الإشعارات»: counts-only bulk endpoint on the shared selection (rows are cards, not a table).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

vi.mock('../api/client', () => ({ notificationsApi: { list: vi.fn(), bulk: vi.fn() } }))

const { notificationsApi } = await import('../api/client')
const { default: NotificationsInboxPage } = await import('./NotificationsInboxPage')

const mk = (id, extra = {}) => ({
  id, title: `إشعار ${id}`, body: '', is_read: false, type_icon: '🔔', type_label: 'عام', created_at: '2026-12-17T08:00:00Z', ...extra,
})
const ROWS = [mk(1), mk(2), mk(3)]

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><MemoryRouter><NotificationsInboxPage /></MemoryRouter></QueryClientProvider>)
}
const rowOf = n => screen.getByText(`إشعار ${n}`).closest('[data-tour="general-notifications-row"]')
const box = n => rowOf(n).querySelector('input[type=checkbox]')
const header = () => screen.getByLabelText('تحديد الكل')
const bar = () => screen.getByTestId('notifications-bulk-bar')

beforeEach(() => {
  vi.clearAllMocks()
  notificationsApi.list.mockResolvedValue({ data: ROWS })
})
afterEach(cleanup)

describe('NotificationsInboxPage selection', () => {
  it('real wiring: ▣ some, ☑ all, ☑ click clears; the bar says «n محدد من total»', async () => {
    renderPage()
    await screen.findByText('إشعار 1')
    expect(screen.queryByTestId('notifications-bulk-bar')).toBeNull()
    fireEvent.click(box(1))
    expect(header().indeterminate).toBe(true)
    expect(bar().textContent).toContain('1 محدد من 3')
    fireEvent.click(header())
    expect(header().checked).toBe(true)
    fireEvent.click(header())
    expect(header().checked).toBe(false)
    expect(screen.queryByTestId('notifications-bulk-bar')).toBeNull()
  })

  it('a clean bulk delete sends the same payload; rows stay faded as deleted, unticked', async () => {
    notificationsApi.bulk.mockResolvedValue({ data: { deleted: 3 } })
    renderPage()
    await screen.findByText('إشعار 1')
    fireEvent.click(header())
    fireEvent.click(bar().querySelector('[data-tour="general-notifications-delete"]'))
    await waitFor(() => expect(notificationsApi.bulk).toHaveBeenCalledTimes(1))
    expect(notificationsApi.bulk).toHaveBeenCalledWith({ ids: [1, 2, 3], action: 'delete', minutes: undefined })
    await waitFor(() => expect(rowOf(1).className).toContain('opacity-50'))
    expect(rowOf(1).textContent).toContain('✕ تم الحذف')
    expect(box(1).checked).toBe(false)
    expect(screen.queryByTestId('notifications-bulk-bar')).toBeNull()
  })

  it('snooze and read mark rows with their own result word', async () => {
    notificationsApi.bulk.mockResolvedValue({ data: { snoozed: 1 } })
    renderPage()
    await screen.findByText('إشعار 1')
    fireEvent.click(box(2))
    fireEvent.click(bar().querySelector('[data-tour="general-notifications-snooze"]'))
    await waitFor(() => expect(rowOf(2).textContent).toContain('⏰ مؤجّل'))
    expect(notificationsApi.bulk).toHaveBeenCalledWith({ ids: [2], action: 'snooze', minutes: 60 })
    expect(rowOf(1).className).not.toContain('opacity-50')
  })

  it('a partial result (fewer handled than sent): counts line, everything unticks, nothing is marked acted', async () => {
    notificationsApi.bulk.mockResolvedValue({ data: { updated: 2 } })
    renderPage()
    await screen.findByText('إشعار 1')
    fireEvent.click(header())
    fireEvent.click(bar().querySelector('[data-tour="general-notifications-mark-read"]'))
    const note = await screen.findByTestId('notifications-bulk-result')
    expect(note.textContent).toContain('تم: 2 · تم تخطّي 1')
    expect(rowOf(1).className).not.toContain('opacity-50')
    expect(box(1).checked).toBe(false)
    expect(screen.queryByTestId('notifications-bulk-bar')).toBeNull()
  })

  it('a filter change clears the ticks with the note and shows no actions', async () => {
    renderPage()
    await screen.findByText('إشعار 1')
    fireEvent.click(box(1))
    fireEvent.click(screen.getByText('غير المقروء فقط'))
    const b = await screen.findByTestId('notifications-bulk-bar')
    expect(b.textContent).toContain('تم إلغاء التحديد بعد تغيير الفلتر')
    expect(b.querySelector('button[data-tour="general-notifications-delete"]')).toBeNull()
  })
})
