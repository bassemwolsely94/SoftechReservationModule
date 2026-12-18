// Wave 2a — «صندوق الإتاحة» review grid on the shared selection. confirm-matches answers with a count
// ({confirmed}); equal to what we sent = done, otherwise partial (counts only, everything unticks).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

const fx = vi.hoisted(() => ({ availConfirm: null }))
vi.mock('../../api/client', () => {
  const supplyApi = new Proxy({}, {
    get: (_t, k) => (k === 'availConfirm' ? (...a) => fx.availConfirm(...a) : () => Promise.resolve({ data: fx[k] ?? {} })),
  })
  return { supplyApi, gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() } }
})
vi.mock('./AvailabilityControls', () => ({ FreshnessBar: () => null, LockBar: () => null, ScopeBar: () => null }))
vi.mock('./OrderPanel', () => ({ default: ({ lines }) => <div data-testid="order-lines">{lines.map(l => l.key).join(',')}</div> }))
vi.mock('../../components/ItemSearchWidget', () => ({ default: () => null }))
vi.mock('../../components/DataFreshnessBar', () => ({ default: () => null }))

const { gridLayoutApi } = await import('../../api/client')
const { default: AvailabilityInboxTab } = await import('./AvailabilityInboxTab')

const line = (id, extra = {}) => ({
  line_id: id, group_id: id, raw_text: `سطر ${id}`, item_id: id + 10, item_name: `صنف ${id}`, item_softech_id: `C${id}`,
  state: 'buy', flags: [], trust: 90, is_confirmed: false, suggested_buy: 3, required: 3, ...extra,
})
const LINES = [line(1), line(2), line(3, { item_id: null, state: 'needs_match', suggested_buy: 0 }), line(4, { state: 'not_needed', suggested_buy: 0 })]

const rowOf = n => screen.getByText(`سطر ${n}`).closest('tr')
const box = n => rowOf(n).querySelector('input[type=checkbox]')
const header = () => screen.getByLabelText('تحديد الكل')
const bar = () => screen.getByTestId('avail-selection-bar')

async function openBatch() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={qc}><MemoryRouter><AvailabilityInboxTab /></MemoryRouter></QueryClientProvider>)
  fireEvent.click(await screen.findByText('SupX'))
  await screen.findByText('سطر 1')
}

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  Object.assign(fx, {
    availList: [{ id: 7, supplier_display: 'SupX' }], availGet: { id: 7, supplier_display: 'SupX' },
    availAnalysis: { summary: { total: 4 }, scope: { all: true }, locked: false, lines: LINES },
    availConfirm: vi.fn().mockResolvedValue({ data: { confirmed: 2 } }),
  })
  gridLayoutApi.get.mockResolvedValue({ data: {} })
  gridLayoutApi.put.mockResolvedValue({ data: {} })
})
afterEach(cleanup)

describe('AvailabilityInboxTab selection', () => {
  it('header box ticks the matched rows only (▣ some, ☑ all, ☑ click clears); an unmatched row cannot be ticked', async () => {
    await openBatch()
    expect(screen.queryByTestId('avail-selection-bar')).toBeNull()
    expect(box(3).disabled).toBe(true)
    fireEvent.click(box(1))
    expect(header().indeterminate).toBe(true)
    expect(bar().textContent).toContain('1 محدد من 3')
    fireEvent.click(header())
    expect(header().checked).toBe(true)
    expect(bar().textContent).toContain('3 محدد من 3')
    fireEvent.click(header())
    expect(header().checked).toBe(false)
    expect(screen.queryByTestId('avail-selection-bar')).toBeNull()
  })

  it('«تحديد المطلوب فقط» ticks exactly the rows that need buying', async () => {
    await openBatch()
    fireEvent.click(box(4))
    fireEvent.click(screen.getByText('تحديد المطلوب فقط'))
    expect(box(1).checked).toBe(true)
    expect(box(2).checked).toBe(true)
    expect(box(4).checked).toBe(false)
    expect(bar().textContent).toContain('2 محدد من 3')
  })

  it('confirm-picked sends the same ids; a full count keeps the ticks and shows the count', async () => {
    await openBatch()
    fireEvent.click(box(1)); fireEvent.click(box(2))
    fireEvent.click(screen.getByText(/تأكيد المحدد/))
    await waitFor(() => expect(fx.availConfirm).toHaveBeenCalledWith(7, [1, 2]))
    await screen.findByText(/أُكّد 2 سطر محدد/)
    expect(box(1).checked).toBe(true)
    expect(box(2).checked).toBe(true)
    expect(bar().textContent).toContain('2 محدد من 3')
  })

  it('a short count keeps the ticks too, and the line says how many of how many', async () => {
    fx.availConfirm = vi.fn().mockResolvedValue({ data: { confirmed: 1 } })
    await openBatch()
    fireEvent.click(box(1)); fireEvent.click(box(2))
    fireEvent.click(screen.getByText(/تأكيد المحدد/))
    await screen.findByText(/أُكّد 1 من 2/)
    expect(box(1).checked).toBe(true)
    expect(box(2).checked).toBe(true)
  })

  it('the order panel gets the ticked lines', async () => {
    await openBatch()
    fireEvent.click(box(2))
    fireEvent.click(screen.getByText(/بناء طلب الشراء/))
    expect(screen.getByTestId('order-lines').textContent).toBe('2')
  })

  const chip = name => fireEvent.click(screen.getByText(new RegExp(`^${name}`), { selector: 'button *, button' }))

  it('ticks survive switching the filter view: tick under one, tick more under another, the order gets both', async () => {
    await openBatch()
    chip('مطلوب شراؤه')
    fireEvent.click(box(1))
    chip('غير مطلوب')
    fireEvent.click(box(4))
    chip('الكل')
    expect(box(1).checked).toBe(true)
    expect(box(4).checked).toBe(true)
    expect(bar().textContent).toContain('2 محدد من 3')
    fireEvent.click(screen.getByText(/بناء طلب الشراء/))
    expect(screen.getByTestId('order-lines').textContent).toBe('1,4')
  })

  it('«تحديد المطلوب فقط» under a narrowed view ticks every required line in the batch', async () => {
    await openBatch()
    chip('غير مطلوب')
    fireEvent.click(screen.getByText('تحديد المطلوب فقط'))
    chip('الكل')
    expect(box(1).checked).toBe(true)
    expect(box(2).checked).toBe(true)
    expect(box(4).checked).toBe(false)
  })

  it('the header box ticks only the visible lines', async () => {
    await openBatch()
    chip('مطلوب شراؤه')
    fireEvent.click(header())
    chip('الكل')
    expect(box(1).checked).toBe(true)
    expect(box(2).checked).toBe(true)
    expect(box(4).checked).toBe(false)
  })

  it('a search keeps the ticks', async () => {
    await openBatch()
    fireEvent.click(box(1))
    fireEvent.change(screen.getByPlaceholderText('بحث…'), { target: { value: 'سطر 2' } })
    fireEvent.change(screen.getByPlaceholderText('بحث…'), { target: { value: '' } })
    expect(box(1).checked).toBe(true)
  })
})
