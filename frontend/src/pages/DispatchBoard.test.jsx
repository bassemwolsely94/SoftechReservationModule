// Wave 2a — «لوحة التوزيع»: the order cards get a header box on the shared selection. A route takes every
// ticked order at once, so a successful create-route unticks everything and marks nothing acted.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

vi.mock('../api/client', () => ({
  deliveryApi: { list: vi.fn(), listDrivers: vi.fn(), listRoutes: vi.fn(), createRoute: vi.fn(), dispatchRoute: vi.fn() },
}))
vi.mock('../hooks/usePermission', () => ({ useModuleAction: () => true, usePermission: () => true }))

const { deliveryApi } = await import('../api/client')
const { default: DispatchBoard } = await import('./DispatchBoard')

const mk = (id, extra = {}) => ({
  id, status: 'ready', customer_name: `عميل ${id}`, total_with_fees: 100, delivery_area: 'منطقة', payment_method: 'cash', ...extra,
})

const cardOf = n => screen.getByText(new RegExp(`عميل ${n} ·`)).closest('label')
const box = n => cardOf(n).querySelector('input[type=checkbox]')
const header = () => screen.getByLabelText('تحديد الكل')

async function renderBoard() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={qc}><DispatchBoard /></QueryClientProvider>)
  await screen.findByText(/عميل 1 ·/)
  return qc
}

beforeEach(() => {
  vi.clearAllMocks()
  deliveryApi.list.mockResolvedValue({ data: [mk(1), mk(2), mk(3)] })
  deliveryApi.listDrivers.mockResolvedValue({ data: [{ id: 9, full_name: 'سائق', today_order_count: 0 }] })
  deliveryApi.listRoutes.mockResolvedValue({ data: [] })
  deliveryApi.createRoute.mockResolvedValue({ data: {} })
})
afterEach(cleanup)

describe('DispatchBoard selection', () => {
  it('the header box ticks every order (▣ some, ☑ all, ☑ click clears) and the count follows', async () => {
    await renderBoard()
    fireEvent.click(box(1))
    expect(header().indeterminate).toBe(true)
    expect(screen.getByText('1 محدد')).toBeTruthy()
    fireEvent.click(header())
    expect(header().checked).toBe(true)
    expect(screen.getByText('3 محدد')).toBeTruthy()
    fireEvent.click(header())
    expect(header().checked).toBe(false)
  })

  it('create-route sends the same payload; every tick goes, the driver resets, no card is faded', async () => {
    await renderBoard()
    fireEvent.click(header())
    fireEvent.change(document.querySelector('[data-tour="delivery-dispatch-driver"]'), { target: { value: '9' } })
    fireEvent.click(document.querySelector('[data-tour="delivery-dispatch-create"]'))
    await waitFor(() => expect(deliveryApi.createRoute).toHaveBeenCalledWith({ driver_id: '9', order_ids: [1, 2, 3] }))
    await waitFor(() => expect(box(1).checked).toBe(false))
    expect(box(3).checked).toBe(false)
    expect(document.querySelector('[data-tour="delivery-dispatch-driver"]').value).toBe('')
    expect(cardOf(1).className).not.toContain('opacity-50')
  })

  it('a failed create-route keeps the ticks', async () => {
    deliveryApi.createRoute.mockRejectedValue({ response: { status: 400, data: { detail: 'x' } } })
    await renderBoard()
    fireEvent.click(box(2))
    fireEvent.change(document.querySelector('[data-tour="delivery-dispatch-driver"]'), { target: { value: '9' } })
    fireEvent.click(document.querySelector('[data-tour="delivery-dispatch-create"]'))
    await screen.findByRole('alert')
    expect(box(2).checked).toBe(true)
  })

  it('an order that left the list (another dispatcher took it) is not sent', async () => {
    const qc = await renderBoard()
    fireEvent.click(header())
    deliveryApi.list.mockResolvedValue({ data: [mk(1), mk(3)] })
    await qc.invalidateQueries({ queryKey: ['dispatch-ready'] })
    await waitFor(() => expect(screen.getByText('2 محدد')).toBeTruthy())
    fireEvent.change(document.querySelector('[data-tour="delivery-dispatch-driver"]'), { target: { value: '9' } })
    fireEvent.click(document.querySelector('[data-tour="delivery-dispatch-create"]'))
    await waitFor(() => expect(deliveryApi.createRoute).toHaveBeenCalledWith({ driver_id: '9', order_ids: [1, 3] }))
  })
})
