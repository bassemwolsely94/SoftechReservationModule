// /purchasing «🔄 التحويلات المقترحة»: an approved / rejected row stays in place (faded, with its result and
// «تراجع») after the server list drops it; the next pending row becomes active; A / R approve / reject the
// active row; undo goes through the server and shows its refusal on the row.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

vi.mock('../api/client', () => ({
  purchasingApi: {
    transferRecs: vi.fn(), transferRecSummary: vi.fn(), transferRecStatus: vi.fn(),
    transferRecUndo: vi.fn(), filterOptions: vi.fn(),
  },
  gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() },
  branchesApi: { list: vi.fn() }, syncApi: {}, exportJobsApi: {},
}))
const { purchasingApi, gridLayoutApi, branchesApi } = await import('../api/client')
const { TransferRecsTab } = await import('./PurchasingDashboard')

const rec = id => ({
  id, item_name: `Item ${id}`, item_code: `1000${id}`, abc_class: 'A', from_branch_name: 'فرع أ',
  to_branch_name: 'فرع ب', from_stock: 10, to_stock: 0, quantity: 2, estimated_value: 50,
  priority_score: 3 - id / 10, status: 'pending', undo_until: null,
})
const inTenMin = () => new Date(Date.now() + 10 * 60_000).toISOString()

// a tiny in-memory server: the list filters by status, a status change / undo updates it
let server
beforeEach(() => {
  vi.clearAllMocks()
  sessionStorage.clear()
  server = [rec(1), rec(2), rec(3)]
  purchasingApi.transferRecs.mockImplementation(async (params = {}) => {
    const want = params.status ? params.status.split(',') : null
    return { data: { results: server.filter(r => !want || want.includes(r.status)).map(r => ({ ...r })) } }
  })
  purchasingApi.transferRecSummary.mockResolvedValue({ data: { total_recs: 3 } })
  purchasingApi.filterOptions.mockResolvedValue({ data: {} })
  purchasingApi.transferRecStatus.mockImplementation(async (id, { status }) => {
    const r = server.find(x => x.id === id)
    Object.assign(r, { status, undo_until: inTenMin() })
    return { data: { ...r } }
  })
  purchasingApi.transferRecUndo.mockImplementation(async id => {
    const r = server.find(x => x.id === id)
    Object.assign(r, { status: 'pending', undo_until: null })
    return { data: { ...r } }
  })
  branchesApi.list.mockResolvedValue({ data: [] })
  gridLayoutApi.get.mockResolvedValue({ data: { grid: 'purchasing.transfers', order: [] } })
  gridLayoutApi.put.mockResolvedValue({ data: {} })
  gridLayoutApi.reset.mockResolvedValue({})
})
afterEach(() => cleanup())

function renderTab(canReview = true) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <TransferRecsTab canReview={canReview} />
    </QueryClientProvider>,
  )
}

const bodyRows = () => [...document.querySelectorAll('tbody tr[data-row-key]')]
const rowOf = id => document.querySelector(`tbody tr[data-row-key="${id}"]`)
const grid = () => document.querySelector('tbody').closest('[tabindex="0"]')
const press = code => fireEvent.keyDown(grid(), { code })

async function approveFirst() {
  await screen.findByText('Item 1')
  fireEvent.click(within(rowOf(1)).getByText('✓ موافق'))
  await waitFor(() => expect(within(rowOf(1)).getByText('✓ تمت الموافقة')).toBeTruthy())
  // the refetch after the action returns only rows 2 and 3
  await waitFor(() => expect(purchasingApi.transferRecs.mock.calls.length).toBeGreaterThan(1))
  await act(async () => {})
}

describe('TransferRecsTab acted rows', () => {
  it('keeps an approved row in place, faded, with its result and «تراجع», after the refetch drops it', async () => {
    renderTab()
    await approveFirst()
    expect(purchasingApi.transferRecStatus).toHaveBeenCalledWith(1, { status: 'approved', notes: '' })
    expect(bodyRows().map(r => r.getAttribute('data-row-key'))).toEqual(['1', '2', '3'])
    const r1 = rowOf(1)
    expect(r1.className).toContain('opacity-50')
    expect(within(r1).getByText('تراجع')).toBeTruthy()
    expect(within(r1).queryByText('✓ موافق')).toBeNull()
    expect(rowOf(2).className).not.toContain('opacity-50')
  })

  it('makes the next pending row active after the action', async () => {
    renderTab()
    await approveFirst()
    await waitFor(() => expect(rowOf(2).getAttribute('aria-selected')).toBe('true'))
    expect(rowOf(1).getAttribute('aria-selected')).toBeNull()
  })

  it('A approves and R rejects the active row; Enter does nothing', async () => {
    renderTab()
    await approveFirst()
    await waitFor(() => expect(rowOf(2).getAttribute('aria-selected')).toBe('true'))
    press('Enter')
    expect(purchasingApi.transferRecStatus).toHaveBeenCalledTimes(1)
    press('KeyA')
    await waitFor(() => expect(purchasingApi.transferRecStatus).toHaveBeenCalledWith(2, { status: 'approved', notes: '' }))
    await waitFor(() => expect(rowOf(3).getAttribute('aria-selected')).toBe('true'))
    press('KeyR')
    await waitFor(() => expect(purchasingApi.transferRecStatus).toHaveBeenCalledWith(3, { status: 'rejected', notes: '' }))
    await waitFor(() => expect(within(rowOf(3)).getByText('✕ تم الرفض')).toBeTruthy())
    expect(bodyRows().map(r => r.getAttribute('data-row-key'))).toEqual(['1', '2', '3'])
  })

  it('A / R do nothing on a row already acted on, even while the server still returns it pending', async () => {
    // the server list lags: the decided row still comes back «انتظار»
    purchasingApi.transferRecStatus.mockImplementation(async (id, { status }) =>
      ({ data: { ...rec(id), status, undo_until: inTenMin() } }))
    renderTab()
    await screen.findByText('Item 3')
    fireEvent.mouseDown(rowOf(3))
    fireEvent.click(within(rowOf(3)).getByText('✓ موافق'))   // last row: no next pending row, focus stays
    await waitFor(() => expect(within(rowOf(3)).getByText('✓ تمت الموافقة')).toBeTruthy())
    await waitFor(() => expect(purchasingApi.transferRecs.mock.calls.length).toBeGreaterThan(1))
    await act(async () => {})
    expect(rowOf(3).getAttribute('aria-selected')).toBe('true')
    press('KeyR')
    press('KeyA')
    await act(async () => {})
    expect(purchasingApi.transferRecStatus).toHaveBeenCalledTimes(1)
  })

  it('A and R typed in the search box do nothing (RF4)', async () => {
    renderTab()
    await screen.findByText('Item 1')
    const input = screen.getByPlaceholderText('ابحث عن صنف...')
    fireEvent.mouseDown(rowOf(1))
    fireEvent.keyDown(input, { code: 'KeyA' })
    fireEvent.keyDown(input, { code: 'KeyR' })
    await act(async () => {})
    expect(purchasingApi.transferRecStatus).not.toHaveBeenCalled()
  })

  it('«تراجع» undoes on the server and the row shows «انتظار» and its buttons again, in place', async () => {
    renderTab()
    await approveFirst()
    fireEvent.click(within(rowOf(1)).getByText('تراجع'))
    await waitFor(() => expect(purchasingApi.transferRecUndo).toHaveBeenCalledWith(1))
    await waitFor(() => expect(within(rowOf(1)).getByText('✓ موافق')).toBeTruthy())
    const r1 = rowOf(1)
    expect(within(r1).getByText('✕ رفض')).toBeTruthy()
    expect(within(r1).getByText('انتظار')).toBeTruthy()
    expect(r1.className).not.toContain('opacity-50')
    expect(bodyRows()[0]).toBe(r1)
  })

  it('a refused undo shows the server reason on the row and the row stays faded (RF3)', async () => {
    purchasingApi.transferRecUndo.mockRejectedValue({ response: { status: 400, data: { detail: 'انتهت مهلة التراجع' } } })
    renderTab()
    await approveFirst()
    fireEvent.click(within(rowOf(1)).getByText('تراجع'))
    await waitFor(() => expect(within(rowOf(1)).getByText('انتهت مهلة التراجع')).toBeTruthy())
    expect(rowOf(1).className).toContain('opacity-50')
    expect(within(rowOf(1)).getByText('✓ تمت الموافقة')).toBeTruthy()
  })

  it('a status filter change drops the acted rows', async () => {
    renderTab()
    await approveFirst()
    // status filter: «انتظار» → «انتظار» + «مرفوض» (the approved row is not in it)
    fireEvent.click(screen.getAllByRole('button').find(b => b.getAttribute('aria-expanded') !== null && b.textContent.includes('انتظار')))
    fireEvent.click(screen.getByRole('checkbox', { name: 'مرفوض' }))
    await waitFor(() => expect(purchasingApi.transferRecs).toHaveBeenLastCalledWith(expect.objectContaining({ status: 'pending,rejected' }), expect.anything()))
    await waitFor(() => expect(rowOf(1)).toBeNull())
    expect(bodyRows().map(r => r.getAttribute('data-row-key'))).toEqual(['2', '3'])
  })

  it('«تحديث» drops the acted rows and refetches', async () => {
    renderTab()
    await approveFirst()
    const calls = purchasingApi.transferRecs.mock.calls.length
    fireEvent.click(screen.getByText('تحديث'))
    await waitFor(() => expect(rowOf(1)).toBeNull())
    expect(purchasingApi.transferRecs.mock.calls.length).toBeGreaterThan(calls)
  })

  it('without approve permission there are no buttons and A does nothing (RF5)', async () => {
    renderTab(false)
    await screen.findByText('Item 1')
    expect(screen.queryByText('✓ موافق')).toBeNull()
    fireEvent.mouseDown(rowOf(1))
    press('KeyA')
    press('KeyR')
    await act(async () => {})
    expect(purchasingApi.transferRecStatus).not.toHaveBeenCalled()
  })
})

describe('TransferRecsTab paging', () => {
  it('shows shown-of-total, loads the next page, keeps an acted row, and asks page 1 at 300', async () => {
    purchasingApi.transferRecs.mockImplementation(async (params = {}) => (params.page === 2
      ? { data: { count: 4, next: null, results: [{ ...rec(4) }] } }
      : { data: { count: 4, next: '?page=2', results: server.filter(r => r.id <= 3).map(r => ({ ...r })) } }))
    renderTab()
    await screen.findByText('Item 1')
    expect(purchasingApi.transferRecs).toHaveBeenCalledWith(expect.objectContaining({ page: 1, page_size: 300 }), expect.anything())
    expect(screen.getByText(/المعروض 3 من 4/)).toBeTruthy()
    fireEvent.click(within(rowOf(1)).getByText('✓ موافق'))
    await waitFor(() => expect(within(rowOf(1)).getByText('✓ تمت الموافقة')).toBeTruthy())
    fireEvent.click(screen.getByRole('button', { name: 'تحميل المزيد' }))
    await screen.findByText('Item 4')
    expect(bodyRows().map(r => r.getAttribute('data-row-key'))).toEqual(['1', '2', '3', '4'])
    expect(rowOf(1).className).toContain('opacity-50')          // the acted row survives loading more
    expect(screen.queryByRole('button', { name: 'تحميل المزيد' })).toBeNull()
  })

  it('shows no «لا توجد توصيات» message before the first page has loaded', async () => {
    let release
    purchasingApi.transferRecs.mockImplementation(() => new Promise(res => { release = () => res({ data: { count: 1, next: null, results: [rec(1)] } }) }))
    renderTab()
    await act(async () => {})
    expect(screen.queryByText(/لا توجد توصيات/)).toBeNull()
    await act(async () => { release() })
    await screen.findByText('Item 1')
  })
})

