// Wave 2a — the «مبيعات بدون فحص مباشر» panel: tick open gaps, close them with one note, selection pieces shared.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

vi.mock('../api/client', () => ({
  default: { get: vi.fn(), post: vi.fn() },
  branchesApi: { listAll: vi.fn() },
}))
vi.mock('../components/WhatsAppShareButton', () => ({ default: () => null }))
vi.mock('../components/ui', () => ({ confirmBar: vi.fn(), notify: vi.fn() }))

const api = (await import('../api/client')).default
const { LiveCheckGapsPanel } = await import('./ExceptionCenterPage')

const GAPS = [
  { id: 1, order_id: 101, status: 'open', status_display: 'مفتوح', kind: 'discount', kind_display: 'خصم', discount_given: 5, doc_value: 50 },
  { id: 2, order_id: 102, status: 'open', status_display: 'مفتوح', kind: 'discount', kind_display: 'خصم', discount_given: 6, doc_value: 60 },
  { id: 3, order_id: 103, status: 'reviewed', status_display: 'تمت', kind: 'discount', kind_display: 'خصم', discount_given: 7, doc_value: 70 },
]

function renderPanel(branchIds = []) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const ui = ids => (<QueryClientProvider client={qc}><LiveCheckGapsPanel branchIds={ids} /></QueryClientProvider>)
  const r = render(ui(branchIds))
  return { ...r, setBranches: ids => r.rerender(ui(ids)) }
}

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  api.get.mockResolvedValue({ data: { count: 3, results: GAPS, recovery_enabled: true } })
  api.post.mockResolvedValue({ data: {} })
})
afterEach(cleanup)

describe('LiveCheckGapsPanel selection', () => {
  it('real wiring: ▣ some, ☑ all open rows (a reviewed row is ignored), ☑ click clears; a filter change shows the note', async () => {
    const { setBranches } = renderPanel()
    await screen.findByText('POS-101')
    const boxes = () => screen.getAllByLabelText('تحديد')
    expect(boxes()[2].disabled).toBe(true)
    fireEvent.click(boxes()[0])
    const header = screen.getByLabelText('تحديد الكل')
    expect(header.indeterminate).toBe(true)
    expect(screen.getByTestId('live-gaps-bulk-bar').textContent).toContain('1 محدد من 2')
    fireEvent.click(header)
    expect(header.checked).toBe(true)
    fireEvent.click(header)
    expect(header.checked).toBe(false)
    expect(screen.queryByTestId('live-gaps-bulk-bar')).toBeNull()

    fireEvent.click(boxes()[1])
    setBranches([7])
    const bar = await screen.findByTestId('live-gaps-bulk-bar')
    expect(bar.textContent).toContain('تم إلغاء التحديد بعد تغيير الفلتر')
    expect(bar.querySelector('input')).toBeNull()
  })

  it('reviews every ticked gap with the note; a refused one stays ticked with its reason, a done one is faded', async () => {
    api.post.mockImplementation(url => (url.includes('/2/')
      ? Promise.reject({ response: { status: 409, data: { detail: 'أُغلق من مشرف آخر.' } } })
      : Promise.resolve({ data: {} })))
    renderPanel()
    await screen.findByText('POS-101')
    fireEvent.click(screen.getByLabelText('تحديد الكل'))
    const bar = screen.getByTestId('live-gaps-bulk-bar')
    fireEvent.change(bar.querySelector('input'), { target: { value: 'تمت المراجعة' } })
    fireEvent.click(screen.getByText('تمت مراجعة المحدد (2)'))
    await screen.findByTestId('live-gaps-bulk-result')
    expect(api.post.mock.calls.map(c => c[0])).toEqual([
      '/pos-orders/live-check-gaps/1/review/', '/pos-orders/live-check-gaps/2/review/'])
    expect(api.post.mock.calls[0][1]).toEqual({ note: 'تمت المراجعة' })
    const rowOf = t => screen.getByText(t).closest('tr')
    expect(rowOf('POS-101').className).toContain('opacity-50')
    expect(rowOf('POS-101').textContent).toContain('✓ تمت المراجعة')
    expect(rowOf('POS-101').querySelector('input[type=checkbox]').checked).toBe(false)
    expect(rowOf('POS-102').querySelector('input[type=checkbox]').checked).toBe(true)
    expect(rowOf('POS-102').textContent).toContain('أُغلق من مشرف آخر.')
    expect(screen.getAllByText('أُغلق من مشرف آخر.')).toHaveLength(1)
    await waitFor(() => expect(screen.getByTestId('live-gaps-bulk-bar').textContent).toContain('1 محدد من 1'))
  })
})
