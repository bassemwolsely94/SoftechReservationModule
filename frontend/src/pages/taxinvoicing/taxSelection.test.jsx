// Table UX wave 2b — the ETA / tax screens on the shared row selection. Same client calls and payload keys as
// before (codesSend({ids, confirm}), codesPrepare, codingDecide); what changes is that only the pruned ticks are
// sent, an empty selection never means all, a send is read back from the refetched list, and a filter change clears.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

const fx = vi.hoisted(() => ({ fns: {} }))
vi.mock('../../api/client', () => {
  const api = () => new Proxy({}, {
    get: (_t, k) => (...a) => (fx.fns[k] ? fx.fns[k](...a) : Promise.resolve({ data: fx[k] ?? {} })),
  })
  return {
    taxInvoicingApi: api(), branchesApi: api(), exportJobsApi: api(),
    gridLayoutApi: { get: vi.fn(() => Promise.resolve({ data: { order: [] } })), put: vi.fn(), reset: vi.fn() },
  }
})
vi.mock('../../components/DataFreshnessBar', () => ({ default: () => null }))

const { default: CodesTab, Candidates } = await import('./CodesTab')
const { default: ProductionRequestsPanel } = await import('./ProductionRequestsPanel')
const { default: QueueTab } = await import('./QueueTab')

const ME = { can_create: true, can_edit: true, can_approve: true, can_finalize: true, coding_send_enabled: true,
  code_request_statuses: [{ key: 'prepared', label: 'جاهز' }, { key: 'submitted', label: 'لدى المصلحة' }] }

function show(ui) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>)
}
const rowOf = text => screen.getByText(text).closest('tr')
const boxIn = text => rowOf(text).querySelector('input[type=checkbox]')

beforeEach(() => {
  fx.fns = {}
  for (const k of Object.keys(fx)) if (k !== 'fns') delete fx[k]
  fx.etaStatus = { api_base: 'x', label: 'x', is_production: false }
  fx.codeCandidates = []
  fx.codingProduction = { enabled: true, batch_ok: true, first_request_pending: false, in_flight: 0, ready: { count: 0, itemcodes: [] }, gs1_offers: {} }
})
afterEach(cleanup)

// ── code requests ────────────────────────────────────────────────────────────
describe('CodesTab requests selection', () => {
  const req = (id, status, extra = {}) => ({ id, itemcode: `${id}00`, item_code: `EG-${id}`, purpose: 'new', purpose_label: 'جديد',
    code_name: `Code ${id}`, code_name_ar: '', parent_code: '1', status, status_label: status, error: '', eta_status: '',
    environment: 'preprod', sent_at: null, checked_at: null, ...extra })
  const list = rows => ({ summary: { by_status: {}, candidates: 0 }, rows })
  const header = () => screen.getByLabelText('تحديد كل الطلبات')
  const bar = () => screen.getByTestId('codes-bulk-bar')
  const confirmBox = () => screen.getByLabelText(/اكتب عدد المختار/)
  const sendBtn = () => within(bar()).getByRole('button', { name: 'إرسال للمصلحة' })

  it('the header box ticks every sendable request and the bar shows the environment split', async () => {
    fx.codes = list([req(1, 'prepared'), req(2, 'failed'), req(3, 'submitted'), req(4, 'prepared', { environment: 'production' })])
    show(<CodesTab me={ME} />)
    await screen.findByText('EG-1')
    fireEvent.click(header())
    expect(bar().textContent).toContain('3 محدد من 3')
    expect(bar().textContent).toContain('اختبار 2 · إنتاج 1')
    expect(boxIn('EG-3')).toBeNull()      // a submitted request has no box
  })

  it('a mixed test + production selection disables send with the reason', async () => {
    fx.codes = list([req(1, 'prepared'), req(4, 'prepared', { environment: 'production' })])
    show(<CodesTab me={ME} />)
    await screen.findByText('EG-1')
    fireEvent.click(header())
    fireEvent.change(confirmBox(), { target: { value: '2' } })
    expect(sendBtn().disabled).toBe(true)
    expect(bar().textContent).toContain('ابعت اختبار لوحده وإنتاج لوحده')
  })

  it('above 200 ticked the button is disabled with the cap reason and nothing is truncated', async () => {
    fx.codes = list(Array.from({ length: 201 }, (_, i) => req(i + 1, 'prepared')))
    show(<CodesTab me={ME} />)
    await screen.findByText('EG-1')
    fireEvent.click(header())
    fireEvent.change(confirmBox(), { target: { value: '201' } })
    expect(sendBtn().disabled).toBe(true)
    expect(bar().textContent).toContain('الحد ٢٠٠ في المرة')
  })

  it('stop-on-uncertain: the refetch decides — submitted rows are done, the rest stay ticked with the stop reason', async () => {
    const before = list([req(1, 'prepared'), req(2, 'prepared'), req(3, 'prepared')])
    const after = list([req(1, 'submitted'), req(2, 'uncertain'), req(3, 'prepared')])
    let sent = false
    fx.fns.codes = () => Promise.resolve({ data: sent ? after : before })
    fx.fns.codesSend = vi.fn(() => { sent = true; return Promise.resolve({ data: { submitted: 1, failed: 0, uncertain: 1, stopped: 'توقف: رد غير مؤكد', refused: [] } }) })
    show(<CodesTab me={ME} />)
    await screen.findByText('EG-1')
    fireEvent.click(header())
    fireEvent.change(confirmBox(), { target: { value: '3' } })
    fireEvent.click(sendBtn())
    await waitFor(() => expect(fx.fns.codesSend).toHaveBeenCalledWith({ ids: [1, 2, 3], confirm: '3' }))
    await waitFor(() => expect(rowOf('EG-1').className).toContain('opacity-50'))
    expect(rowOf('EG-1').querySelector('input[type=checkbox]')).toBeNull()      // done: no box
    expect(boxIn('EG-3').checked).toBe(true)
    expect(rowOf('EG-3').textContent).toContain('لم يُرسل — توقف: رد غير مؤكد')
    expect(rowOf('EG-3').className).not.toContain('opacity-50')
    expect(bar().textContent).toContain('1 محدد')
  })

  it('a tick that stops being sendable after a refetch leaves the typed prompt and the send at the pruned count', async () => {
    const before = list([req(1, 'prepared'), req(2, 'prepared'), req(3, 'prepared')])
    const after = list([req(1, 'prepared'), req(2, 'prepared'), req(3, 'submitted')])
    let moved = false
    fx.fns.codes = () => Promise.resolve({ data: moved ? after : before })
    fx.fns.codesRefresh = vi.fn(() => { moved = true; return Promise.resolve({ data: { checked: 1, approved: 0, rejected: 0 } }) })
    fx.fns.codesSend = vi.fn(() => Promise.resolve({ data: { submitted: 2, failed: 0, uncertain: 0, stopped: '', refused: [] } }))
    show(<CodesTab me={ME} />)
    await screen.findByText('EG-1')
    fireEvent.click(header())
    expect(bar().textContent).toContain('3 محدد')
    fireEvent.click(screen.getByRole('button', { name: 'تحديث الحالة من المصلحة' }))
    await waitFor(() => expect(screen.getByLabelText('اكتب عدد المختار (2) للتأكيد')).toBeTruthy())
    fireEvent.change(confirmBox(), { target: { value: '2' } })
    fireEvent.click(sendBtn())
    await waitFor(() => expect(fx.fns.codesSend).toHaveBeenCalledTimes(1))
    expect([...fx.fns.codesSend.mock.calls[0][0].ids].sort()).toEqual([1, 2])
  })

  it('a status filter change clears the ticks and the typed count', async () => {
    fx.codes = list([req(1, 'prepared')])
    show(<CodesTab me={ME} />)
    await screen.findByText('EG-1')
    fireEvent.click(header())
    fireEvent.change(confirmBox(), { target: { value: '1' } })
    fireEvent.change(screen.getByLabelText('الحالة'), { target: { value: 'prepared' } })
    await screen.findByText('تم إلغاء التحديد بعد تغيير الفلتر')
    fireEvent.click(header())
    expect(confirmBox().value).toBe('')
  })
})

// ── prepare lists ────────────────────────────────────────────────────────────
describe('Candidates (prepare list) selection', () => {
  const cand = (id, itemcode) => ({ id, itemcode, item_name: `Cand ${itemcode}`, item_name_ar: '', gpc_code: '', suggested: null,
    coding_status_label: 'بلا كود' })
  it('maps skipped itemcodes back to rows: created rows are done, a skipped one stays ticked with its reason', async () => {
    fx.codes = { summary: {}, rows: [] }
    fx.codeCandidates = [cand(1, 'A1'), cand(2, 'A2'), cand(3, 'A3')]
    fx.fns.codesPrepare = vi.fn(() => Promise.resolve({ data: { created: [11, 12], skipped: [{ itemcode: 'A2', why: 'يوجد طلب مفتوح لهذا الصنف' }] } }))
    show(<Candidates me={ME} />)
    await screen.findByText('Cand A1')
    fireEvent.click(screen.getByLabelText('تحديد كل الأصناف'))
    fireEvent.click(screen.getByRole('button', { name: /تجهيز طلبات/ }))
    await waitFor(() => expect(fx.fns.codesPrepare).toHaveBeenCalledWith({ ids: [1, 2, 3], parent_code: '', use_suggested: true }))
    await screen.findByText('يوجد طلب مفتوح لهذا الصنف', { selector: 'div' })
    expect(boxIn('Cand A2').checked).toBe(true)
    expect(rowOf('Cand A1').className).toContain('opacity-50')
    expect(boxIn('Cand A1').checked).toBe(false)
  })

  it('above 200 ticked the prepare button is disabled with the cap reason', async () => {
    fx.codes = { summary: {}, rows: [] }
    fx.codeCandidates = Array.from({ length: 201 }, (_, i) => cand(i + 1, `A${i + 1}`))
    show(<Candidates me={ME} />)
    await screen.findByText('Cand A1')
    fireEvent.click(screen.getByLabelText('تحديد كل الأصناف'))
    expect(within(screen.getByTestId('candidates-bulk-bar')).getByRole('button', { name: /تجهيز طلبات/ }).disabled).toBe(true)
    expect(screen.getByTestId('candidates-bulk-bar').textContent).toContain('الحد ٢٠٠ في المرة')
  })

  describe('after a header sort, ranges follow the displayed order', () => {
    // server order 3,1,4,2; sorted by الكود ascending the screen shows 1,2,3,4
    const setup = async () => {
      fx.codes = { summary: {}, rows: [] }
      fx.codeCandidates = [cand(3, 'C3'), cand(1, 'C1'), cand(4, 'C4'), cand(2, 'C2')]
      show(<Candidates me={ME} />)
      await screen.findByText('Cand C1')
      fireEvent.click(screen.getByText('الكود').closest('button'))
      await waitFor(() => expect(screen.getAllByRole('row').slice(1).map(r => r.textContent.match(/Cand (C\d)/)[1])).toEqual(['C1', 'C2', 'C3', 'C4']))
    }
    const ticked = () => ['C1', 'C2', 'C3', 'C4'].filter(c => boxIn(`Cand ${c}`).checked)

    it('Shift+click ticks only the rows between the two on screen', async () => {
      await setup()
      fireEvent.click(boxIn('Cand C1'))
      fireEvent.click(boxIn('Cand C2'), { shiftKey: true })
      expect(ticked()).toEqual(['C1', 'C2'])
    })

    it('Shift+↓ extends by one displayed row', async () => {
      await setup()
      fireEvent.mouseDown(screen.getByText('Cand C1'))
      fireEvent.click(boxIn('Cand C1'))
      fireEvent.keyDown(screen.getAllByRole('row')[1].closest('div'), { code: 'ArrowDown', key: 'ArrowDown', shiftKey: true })
      expect(ticked()).toEqual(['C1', 'C2'])
    })
  })

  it('a search change clears the ticks', async () => {
    fx.codes = { summary: {}, rows: [] }
    fx.codeCandidates = [cand(1, 'A1')]
    show(<Candidates me={ME} />)
    await screen.findByText('Cand A1')
    fireEvent.click(screen.getByLabelText('تحديد كل الأصناف'))
    fireEvent.change(screen.getByPlaceholderText('بحث بالكود أو الاسم'), { target: { value: 'A' } })
    await screen.findByText('تم إلغاء التحديد بعد تغيير الفلتر')
  })
})

// ── production requests ──────────────────────────────────────────────────────
describe('ProductionRequestsPanel selection', () => {
  const req = (id, itemcode, status, extra = {}) => ({ id, itemcode, item_code: `EG-1-${itemcode}`, purpose: 'new', purpose_label: 'كود جديد',
    code_name: `Item ${itemcode}`, code_name_ar: '', status, status_label: status, eta_status: '', environment: 'production',
    error: '', prepared_at: `2026-11-17T10:0${id}:00Z`, sent_at: null, ...extra })
  const bar = () => screen.getByTestId('production-bulk-bar')

  it('with nothing ticked «أرسل المحدد» is disabled — an empty selection never means all', async () => {
    fx.codes = { summary: {}, rows: [req(1, '900', 'prepared'), req(2, '901', 'prepared')] }
    fx.fns.codesSend = vi.fn()
    show(<ProductionRequestsPanel me={ME} />)
    await screen.findByText('Item 901')
    const pick = screen.getByRole('button', { name: 'أرسل المحدد (0)' })
    expect(pick.disabled).toBe(true)
    fireEvent.change(screen.getByLabelText('اكتب عدد الطلبات للتأكيد'), { target: { value: '2' } })
    expect(screen.getByRole('button', { name: 'أرسل المحدد (0)' }).disabled).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: 'أرسل المحدد (0)' }))
    expect(fx.fns.codesSend).not.toHaveBeenCalled()
  })

  it('«أرسل كل الجاهز» only ticks the sendable rows; the send then needs the typed count', async () => {
    fx.codes = { summary: {}, rows: [req(1, '900', 'prepared'), req(2, '901', 'failed'), req(3, '902', 'submitted')] }
    fx.fns.codesSend = vi.fn(() => Promise.resolve({ data: { submitted: 0, failed: 0, uncertain: 0, stopped: '', refused: [] } }))
    show(<ProductionRequestsPanel me={ME} />)
    await screen.findByText('Item 901')
    fireEvent.click(screen.getByRole('button', { name: 'أرسل كل الجاهز (2)' }))
    expect(fx.fns.codesSend).not.toHaveBeenCalled()
    expect(bar().textContent).toContain('2 محدد من 2')
    expect(screen.getByRole('button', { name: 'أرسل المحدد (2)' }).disabled).toBe(true)     // typed count still missing
    fireEvent.change(screen.getByLabelText('اكتب عدد الطلبات للتأكيد'), { target: { value: '2' } })
    fireEvent.click(screen.getByRole('button', { name: 'أرسل المحدد (2)' }))
    await waitFor(() => expect(fx.fns.codesSend).toHaveBeenCalledTimes(1))
    const body = fx.fns.codesSend.mock.calls[0][0]
    expect([...body.ids].sort()).toEqual([1, 2])        // the ticked, sendable rows only (the server orders them by id)
    expect(body.confirm).toBe('2')
  })

  it('after a send the refetch decides: submitted is done, a refused request keeps its reason and stays ticked', async () => {
    const before = [req(1, '900', 'prepared'), req(2, '901', 'prepared')]
    const after = [req(1, '900', 'submitted'), req(2, '901', 'prepared')]
    let sent = false
    fx.fns.codes = () => Promise.resolve({ data: { summary: {}, rows: sent ? after : before } })
    fx.fns.codesSend = vi.fn(() => { sent = true; return Promise.resolve({ data: { submitted: 1, failed: 0, uncertain: 0, stopped: '', refused: [{ id: 2, why: 'لا يمكن الوصول' }] } }) })
    show(<ProductionRequestsPanel me={ME} />)
    await screen.findByText('Item 901')
    fireEvent.click(screen.getByRole('button', { name: 'أرسل كل الجاهز (2)' }))
    fireEvent.change(screen.getByLabelText('اكتب عدد الطلبات للتأكيد'), { target: { value: '2' } })
    fireEvent.click(screen.getByRole('button', { name: 'أرسل المحدد (2)' }))
    await waitFor(() => expect(rowOf('Item 900').className).toContain('opacity-50'))
    expect(boxIn('Item 901').checked).toBe(true)
    expect(rowOf('Item 901').textContent).toContain('لا يمكن الوصول')
    expect(within(screen.getByTestId('production-refused')).getByText('901: لا يمكن الوصول')).toBeTruthy()
    expect(bar().textContent).toContain('1 محدد')
  })
})

// ── coding queue ─────────────────────────────────────────────────────────────
describe('QueueTab selection', () => {
  const qrow = (itemcode, value, extra = {}) => ({ id: Number(itemcode), itemcode, name: `Item ${itemcode}`, name_ar: '', value, docs: 3,
    last_day: '2026-11-14', premark: 'code', premark_reason: 'official', note: '', sources: {}, vat_rate: '0', vat_flagged: false,
    vat_why: 'catalog', eta_last_status: '', decision: null, decided_by: '', decided_at: null, brick: '10000673', brick_name: 'أدوية',
    brick_source: 'medicine', brick_confidence: '', brick_reason: '', brick_second: '', brick_second_name: '', own_brick: '',
    own_brick_name: '', brick_confirmed: false, ...extra })
  const rows = [qrow('900', '5000.00'), qrow('901', '1200.00', { premark: 'keep_out' }), qrow('902', '300.00')]
  const bar = () => screen.getByTestId('queue-bulk-bar')
  beforeEach(() => {
    fx.codingQueue = { count: 3, page: 1, pages: 1, total_value: '6500.00', catalog_without_profile: false, rows }
    fx.etaHolds = { on_eta_not_in_sheet: [], in_sheet_not_on_eta: [], counts: {} }
  })

  it('the header box ticks every undecided row on the page', async () => {
    show(<QueueTab me={ME} />)
    await screen.findByText('Item 900')
    fireEvent.click(screen.getAllByLabelText('تحديد الكل')[0])
    expect(bar().textContent).toContain('3 محدد من 3')
  })

  it('C on the focused row with nothing ticked still decides that row', async () => {
    fx.fns.codingDecide = vi.fn(() => Promise.resolve({ data: { decided: ['900'], skipped: [] } }))
    show(<QueueTab me={ME} />)
    fireEvent.mouseDown(await screen.findByText('Item 900'))
    fireEvent.keyDown(screen.getByTestId('coding-queue-grid'), { code: 'KeyC', key: 'c' })
    await waitFor(() => expect(fx.fns.codingDecide).toHaveBeenCalledWith({ itemcodes: ['900'], decision: 'code', vat_rate: '0', brick: '10000673' }))
  })

  it('a skipped row stays ticked with its reason, a decided one fades; an unanswered tick counts as failed', async () => {
    fx.fns.codingDecide = vi.fn(() => Promise.resolve({ data: { decided: ['900'], skipped: [{ itemcode: '901', why: 'للصنف قرار سابق' }] } }))
    show(<QueueTab me={ME} />)
    await screen.findByText('Item 900')
    fireEvent.click(screen.getAllByLabelText('تحديد الكل')[0])
    fireEvent.click(within(bar()).getByRole('button', { name: 'استبعد' }))
    await waitFor(() => expect(fx.fns.codingDecide).toHaveBeenCalledWith({ itemcodes: ['900', '901', '902'], decision: 'keep_out' }))
    await screen.findByText('للصنف قرار سابق', { selector: 'div' })
    expect(rowOf('Item 900').className).toContain('opacity-50')
    expect(boxIn('Item 901').checked).toBe(true)
    expect(boxIn('Item 902').checked).toBe(true)
    expect(rowOf('Item 902').textContent).toContain('لم يصل رد من السيرفر')
  })

  it('a focused-row action that is skipped does not leave a sticky tick: the next K acts on the row moved to', async () => {
    let n = 0
    fx.fns.codingDecide = vi.fn(() => Promise.resolve({ data: n++ === 0
      ? { decided: [], skipped: [{ itemcode: '900', why: 'للصنف قرار سابق' }] } : { decided: ['901'], skipped: [] } }))
    show(<QueueTab me={ME} />)
    fireEvent.mouseDown(await screen.findByText('Item 900'))
    const grid = screen.getByTestId('coding-queue-grid')
    fireEvent.keyDown(grid, { code: 'KeyC', key: 'c' })
    await screen.findByText('للصنف قرار سابق', { selector: 'div' })
    expect(boxIn('Item 900').checked).toBe(false)
    fireEvent.mouseDown(screen.getByText('Item 901'))
    fireEvent.keyDown(grid, { code: 'KeyK', key: 'k' })
    await waitFor(() => expect(fx.fns.codingDecide).toHaveBeenCalledTimes(2))
    expect(fx.fns.codingDecide.mock.calls[1][0]).toEqual({ itemcodes: ['901'], decision: 'keep_out' })
  })

  it('a filter change clears the ticks', async () => {
    show(<QueueTab me={ME} />)
    await screen.findByText('Item 900')
    fireEvent.click(screen.getAllByLabelText('تحديد الكل')[0])
    fireEvent.change(screen.getByLabelText('المقترح'), { target: { value: 'code' } })
    await screen.findByText('تم إلغاء التحديد بعد تغيير الفلتر')
  })
})
