// «إجازاتي» on the rider screen (owner 2026-12-14): a rider files their own leave, sees status, cancels a pending one.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

vi.mock('../api/client', () => ({
  hrApi: { leaveTypes: vi.fn(), leaveBalances: vi.fn(), leaveRequests: vi.fn(), submitLeave: vi.fn(), cancelLeave: vi.fn() },
}))
vi.mock('../store/authStore', () => ({ default: () => ({ user: { id: 7, hr_code: 'HR7', role: 'delivery' } }) }))
const perm = { create: true }
vi.mock('../hooks/usePermission', () => ({ default: (_m, a) => !!perm[a] }))

const { hrApi } = await import('../api/client')
const { default: RiderLeavePage, errorText } = await import('./RiderLeavePage')

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><MemoryRouter><RiderLeavePage /></MemoryRouter></QueryClientProvider>)
}

beforeEach(() => {
  vi.clearAllMocks()
  perm.create = true
  hrApi.leaveTypes.mockResolvedValue({ data: [{ id: 1, code: 'annual', name_ar: 'اعتيادي' }] })
  hrApi.leaveBalances.mockResolvedValue({ data: [] })
  hrApi.leaveRequests.mockResolvedValue({ data: { results: [
    { id: 31, status: 'submitted', leave_type_name: 'اعتيادي', days_requested: 2, start_date: '2026-12-20', end_date: '2026-12-21' },
    { id: 32, status: 'approved', leave_type_name: 'عارضة', days_requested: 1, start_date: '2026-11-02', end_date: '2026-11-02' },
  ] } })
  hrApi.submitLeave.mockResolvedValue({ data: {} })
  hrApi.cancelLeave.mockResolvedValue({ data: {} })
})
afterEach(cleanup)

describe('RiderLeavePage', () => {
  it('files the rider\'s own request (never on behalf of someone else)', async () => {
    renderPage()
    fireEvent.click(await screen.findByText('+ طلب إجازة'))
    const submit = screen.getByText('تقديم الطلب')
    expect(submit.disabled).toBe(true)
    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'annual' } })
    const [from, to] = document.querySelectorAll('input[type="date"]')
    fireEvent.change(from, { target: { value: '2026-12-28' } })
    fireEvent.change(to, { target: { value: '2026-12-29' } })
    fireEvent.change(document.querySelector('input[type="number"]'), { target: { value: '2' } })
    expect(submit.disabled).toBe(false)
    fireEvent.click(submit)
    await waitFor(() => expect(hrApi.submitLeave).toHaveBeenCalledTimes(1))
    expect(hrApi.submitLeave.mock.calls[0][0]).toMatchObject({
      leave_type_code: 'annual', start_date: '2026-12-28', end_date: '2026-12-29', days_requested: '2',
      subject_staff: 7, employee_hr_code: 'HR7',
    })
    expect(hrApi.submitLeave.mock.calls[0][0].approver_ids).toBeUndefined()
  })

  it('offers cancel only on a request still awaiting approval', async () => {
    renderPage()
    await screen.findByText('بانتظار الموافقة')
    const cancels = screen.getAllByText('إلغاء')
    expect(cancels).toHaveLength(1)
    fireEvent.click(cancels[0])
    await waitFor(() => expect(hrApi.cancelLeave).toHaveBeenCalledWith(31))
  })

  it('hides the new-request button without hr create', async () => {
    perm.create = false
    renderPage()
    await screen.findByText('بانتظار الموافقة')
    expect(screen.queryByText('+ طلب إجازة')).toBeNull()
  })

  it('shows the server message, or a plain one', () => {
    expect(errorText({ response: { data: { detail: 'رصيد غير كافٍ' } } })).toBe('رصيد غير كافٍ')
    expect(errorText({ response: { data: { end_date: ['تاريخ غير صالح'] } } })).toBe('تاريخ غير صالح')
    expect(errorText({})).toBe('تعذّر الإرسال — حاول مرة أخرى')
  })
})
