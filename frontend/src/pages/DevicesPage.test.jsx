// Wave 2a — «الأجهزة»: pending devices on the shared selection; bulk approve is counts-only.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

vi.mock('../api/client', () => ({
  accessApi: {
    devices: vi.fn(), bulkApproveDevices: vi.fn(), approveDevice: vi.fn(), blockDevice: vi.fn(),
    retireDevice: vi.fn(), updateDevice: vi.fn(),
  },
  branchesApi: { listAll: vi.fn() },
  gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() },
}))
vi.mock('../help/useHelpTab', () => ({ default: () => {} }))
vi.mock('../components/BranchMultiSelect', () => ({ default: () => null }))

const { accessApi, branchesApi, gridLayoutApi } = await import('../api/client')
const { default: DevicesPage } = await import('./DevicesPage')

const mk = (id, status = 'pending', extra = {}) => ({
  id, name: `جهاز ${id}`, kind: 'branch_pc', branch: null, status, status_label: status === 'pending' ? 'بانتظار الاعتماد' : 'معتمد',
  users: [], first_seen: null, last_seen: null, ...extra,
})
const ROWS = [mk(1), mk(2), mk(3), mk(4, 'approved')]

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><DevicesPage /></QueryClientProvider>)
}
const rowOf = n => screen.getByDisplayValue(`جهاز ${n}`).closest('tr')
const box = n => rowOf(n).querySelector('input[type=checkbox]')
const header = () => screen.getByLabelText('تحديد الكل')
const bar = () => screen.getByTestId('devices-bulk-bar')

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  accessApi.devices.mockResolvedValue({ data: ROWS })
  accessApi.bulkApproveDevices.mockResolvedValue({ data: { approved: 3, skipped: 0 } })
  branchesApi.listAll.mockResolvedValue({ data: [] })
  gridLayoutApi.get.mockResolvedValue({ data: {} })
  gridLayoutApi.put.mockResolvedValue({})
})
afterEach(cleanup)

describe('DevicesPage selection', () => {
  it('header box ticks only pending rows: ▣ some, ☑ all pending, ☑ click clears', async () => {
    renderPage()
    await screen.findByDisplayValue('جهاز 1')
    expect(screen.queryByTestId('devices-bulk-bar')).toBeNull()
    fireEvent.click(box(1))
    expect(header().indeterminate).toBe(true)
    expect(bar().textContent).toContain('1 محدد من 3')
    fireEvent.click(header())
    expect(header().checked).toBe(true)
    expect(bar().textContent).toContain('3 محدد من 3')
    fireEvent.click(header())
    expect(header().checked).toBe(false)
    expect(screen.queryByTestId('devices-bulk-bar')).toBeNull()
  })

  it('a clean bulk approve sends the same ids; the rows stay faded as approved, unticked', async () => {
    renderPage()
    await screen.findByDisplayValue('جهاز 1')
    fireEvent.click(header())
    fireEvent.click(screen.getByText(/اعتماد المحدد/))
    await waitFor(() => expect(accessApi.bulkApproveDevices).toHaveBeenCalledWith([1, 2, 3]))
    await waitFor(() => expect(rowOf(1).className).toContain('opacity-50'))
    expect(rowOf(1).textContent).toContain('✓ تم الاعتماد')
    expect(box(1).checked).toBe(false)
    expect(box(1).disabled).toBe(true)
    expect(screen.queryByTestId('devices-bulk-bar')).toBeNull()
    expect(screen.getByText('تم اعتماد 3 جهاز')).toBeTruthy()
  })

  it('a partial result (skipped > 0): counts line, everything unticks, nothing is marked acted', async () => {
    accessApi.bulkApproveDevices.mockResolvedValue({ data: { approved: 2, skipped: 1 } })
    renderPage()
    await screen.findByDisplayValue('جهاز 1')
    fireEvent.click(header())
    fireEvent.click(screen.getByText(/اعتماد المحدد/))
    await screen.findByText('تم اعتماد 2 جهاز · تخطّي 1')
    expect(rowOf(1).className).not.toContain('opacity-50')
    expect(box(1).checked).toBe(false)
    expect(screen.queryByTestId('devices-bulk-bar')).toBeNull()
  })

  it('a filter change clears the ticks with the note and a bulk action sends nothing', async () => {
    renderPage()
    await screen.findByDisplayValue('جهاز 1')
    fireEvent.click(box(1))
    fireEvent.change(screen.getByPlaceholderText(/بحث/), { target: { value: 'x' } })
    const b = await screen.findByTestId('devices-bulk-bar')
    expect(b.textContent).toContain('تم إلغاء التحديد بعد تغيير الفلتر')
    expect(screen.queryByText(/اعتماد المحدد/)).toBeNull()
    expect(accessApi.bulkApproveDevices).not.toHaveBeenCalled()
  })

  it('the header box is not inside a sort button: a click ticks all pending and sorts nothing', async () => {
    renderPage()
    await screen.findByDisplayValue('جهاز 1')
    expect(header().closest('button')).toBeNull()
    fireEvent.click(header())
    const th = header().closest('th')
    expect(th.getAttribute('aria-sort')).toBeNull()
    expect(bar().textContent).toContain('3 محدد من 3')
  })
})
