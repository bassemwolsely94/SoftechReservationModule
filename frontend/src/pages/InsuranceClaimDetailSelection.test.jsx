// Wave 2b — insurance claim detail: the six tick lists (main Rx list, billing suggestions, billing board, roster check,
// separation lists, discrepancy) on the shared selection. These writes change claim money totals, so each test pins
// what is SENT (only pruned, visible, ticked rows) and what stays ticked after a partial answer.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

vi.mock('../api/client', () => {
  const base = {}
  const insuranceApi = new Proxy(base, {
    get: (t, k) => {
      if (typeof k !== 'string') return undefined
      if (!(k in t)) t[k] = vi.fn(() => Promise.resolve({ data: {} }))
      return t[k]
    },
  })
  return { insuranceApi, gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() } }
})
vi.mock('../help/useHelpTab', () => ({ default: () => {} }))
vi.mock('../components/ClaimFiscalStatus', () => ({ default: () => null }))

const { insuranceApi, gridLayoutApi } = await import('../api/client')
const { default: Page } = await import('./InsuranceClaimDetailPage')

const rx = (id, extra = {}) => ({
  id, sequence: id, patient_name: `مريض ${id}`, softech_docnumber: `10${id}`, softech_branchcode: '170',
  softech_docdate: '2026-11-01', net_after: '10', gross_before: '12', is_excluded: false, ...extra,
})
const claimOf = (prescriptions, extra = {}) => ({
  id: 7, claim_number: 'C-7', client_name: 'جهة', subclient_name: 'فئة', period_from: '2026-11-01', period_to: '2026-11-30',
  final_rx_count: prescriptions.length, prescriptions, manual_rx: [], billing_groups: [{ id: 5 }], supplements: [],
  final_net_after: 100, ...extra,
})

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={['/insurance/claims/7']}>
        <Routes><Route path="/insurance/claims/:id" element={<Page />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}
const goTab = async (label) => { fireEvent.click(await screen.findByText(label)) }
const rowOf = (text) => screen.getByText(text).closest('tr')
const boxOf = (text) => rowOf(text).querySelector('input[type=checkbox]')
const bar = () => screen.getByTestId('selection-bar')

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  gridLayoutApi.get.mockImplementation(grid => Promise.resolve({ data: { grid, order: [] } }))
  gridLayoutApi.put.mockResolvedValue({ data: {} })
  insuranceApi.nameSuggestions.mockResolvedValue({ data: { rows: [] } })
  insuranceApi.lineEditRuns.mockResolvedValue({ data: [] })
  insuranceApi.dateEditRuns.mockResolvedValue({ data: [] })
})
afterEach(cleanup)

// ── A: the main Rx list ──────────────────────────────────────────────────────────────────────
describe('A — main Rx list', () => {
  const RX = [rx(1), rx(2), rx(3)]
  beforeEach(() => { insuranceApi.claimDetail.mockResolvedValue({ data: claimOf(RX) }) })

  it('the header box ticks every visible Rx and the bar carries the count', async () => {
    renderPage()
    await screen.findByText('مريض 1')
    fireEvent.click(screen.getByLabelText('تحديد كل الروشتات الظاهرة'))
    expect(bar().textContent).toContain('3 محدد من 3')
    expect(bar().querySelector('[data-tour="insurance-claim-rx-bulk-exclude"]')).not.toBeNull()
  })

  it('a search that hides ticked rows drops those ticks (nothing hidden is sent)', async () => {
    renderPage()
    await screen.findByText('مريض 1')
    fireEvent.click(screen.getByLabelText('تحديد كل الروشتات الظاهرة'))
    fireEvent.change(document.querySelector('[data-tour="insurance-claim-rx-search"]'), { target: { value: 'مريض 2' } })
    await waitFor(() => expect(screen.queryByText('مريض 1')).toBeNull())
    expect(screen.queryByText(/محدد من/)).toBeNull()
    expect(screen.getByText('تم إلغاء التحديد بعد تغيير الفلتر')).toBeTruthy()
  })

  it('exclude: counts only → the claim is read again; the row still not excluded stays ticked with its reason', async () => {
    insuranceApi.bulkExclude.mockResolvedValue({ data: { excluded: 1, claim_net_after: 90 } })
    insuranceApi.claimDetail
      .mockResolvedValueOnce({ data: claimOf(RX) })
      .mockResolvedValue({ data: claimOf([rx(1, { is_excluded: true }), rx(2), rx(3)]) })
    renderPage()
    await screen.findByText('مريض 1')
    fireEvent.click(boxOf('مريض 1')); fireEvent.click(boxOf('مريض 2'))
    fireEvent.click(bar().querySelector('[data-tour="insurance-claim-rx-bulk-exclude"]'))
    fireEvent.click(await screen.findByText('التالي'))            // the reason ask
    fireEvent.click(await screen.findByText('تأكيد'))             // the confirmInline with the count
    await waitFor(() => expect(insuranceApi.bulkExclude).toHaveBeenCalledWith('7', [1, 2], 'استبعاد جماعى'))
    await screen.findByText('لم يُستبعد')
    expect(boxOf('مريض 2').checked).toBe(true)
    expect(boxOf('مريض 1').checked).toBe(false)
    expect(bar().textContent).toContain('1 محدد')
  })

  it('exclude: if the claim cannot be read again nothing is marked done', async () => {
    insuranceApi.bulkExclude.mockResolvedValue({ data: { excluded: 2, claim_net_after: 80 } })
    insuranceApi.claimDetail
      .mockResolvedValueOnce({ data: claimOf(RX) })
      .mockRejectedValue(new Error('down'))
    renderPage()
    await screen.findByText('مريض 1')
    fireEvent.click(boxOf('مريض 1')); fireEvent.click(boxOf('مريض 2'))
    fireEvent.click(bar().querySelector('[data-tour="insurance-claim-rx-bulk-exclude"]'))
    fireEvent.click(await screen.findByText('التالي'))
    fireEvent.click(await screen.findByText('تأكيد'))
    await waitFor(() => expect(insuranceApi.bulkExclude).toHaveBeenCalled())
    await waitFor(() => expect(screen.getAllByText(/تعذر قراءة الحالة/).length).toBe(2))
    expect(boxOf('مريض 1').checked).toBe(true)
    expect(boxOf('مريض 2').checked).toBe(true)
  })
})

// ── B: billing suggestions ───────────────────────────────────────────────────────────────────
describe('B — billing suggestions', () => {
  const sug = (id, group, extra = {}) => ({
    prescription_id: id, sequence: id, patient_name: `اقتراح ${id}`, docnumber: `20${id}`, status: group ? 'full' : 'none',
    suggested_group_id: group, options: [], net_after: '5', ...extra,
  })
  const SUG = {
    groups: [{ id: 5, name: 'فئة أ' }, { id: 6, name: 'فئة ب' }],
    rows: [sug(11, 5), sug(12, 5), sug(13, 6), sug(14, null, { status: 'conflict' })],
    counts: { full: 3, conflict: 1, none: 0 },
  }
  const board = { groups: [{ id: 5, code: '1', name: 'فئة أ', row_count: 0 }], rows: [],
    totals: { unassigned_count: 0, unassigned_net: 0, rows: 0, net: 0, groups_net: 0, balanced: true }, locked: false }
  beforeEach(() => {
    insuranceApi.claimDetail.mockResolvedValue({ data: claimOf([rx(1)]) })
    insuranceApi.billingBoard.mockResolvedValue({ data: board })
    insuranceApi.billingGroupSuggestions.mockResolvedValue({ data: SUG })
  })
  const open = async () => { renderPage(); await goTab('فئات الفوترة (1)'); await screen.findByText('اقتراح 11') }
  const sugBar = () => screen.queryByTestId('billing-suggest-bar')

  it('the header box ticks only the rows that have a target group', async () => {
    await open()
    fireEvent.click(within(document.querySelector('[data-tour="insurance-claim-billing-suggest"]')).getByText('الكل'))
    await screen.findByText('اقتراح 14')
    fireEvent.click(screen.getByLabelText('تحديد كل الاقتراحات الظاهرة'))
    expect(sugBar().textContent).toContain('3 محدد من 3')
    expect(boxOf('اقتراح 14').checked).toBe(false)
    expect(boxOf('اقتراح 14').disabled).toBe(true)
  })

  it('a refused group (409) keeps its rows ticked and says why; the group that worked is done', async () => {
    insuranceApi.assignRxToGroup
      .mockResolvedValueOnce({ data: { updated: 2 } })
      .mockRejectedValueOnce({ response: { status: 409, data: { error: 'روشتة في فئة أخرى' } } })
    await open()
    fireEvent.click(screen.getByLabelText('تحديد كل الاقتراحات الظاهرة'))
    fireEvent.click(sugBar().querySelector('[data-tour="insurance-claim-billing-suggest-assign"]'))
    await waitFor(() => expect(insuranceApi.assignRxToGroup).toHaveBeenCalledTimes(2))
    expect(insuranceApi.assignRxToGroup).toHaveBeenNthCalledWith(1, 5, [11, 12], [], [])
    expect(insuranceApi.assignRxToGroup).toHaveBeenNthCalledWith(2, 6, [13], [], [])
    await screen.findAllByText(/روشتة في فئة أخرى/)
    expect(boxOf('اقتراح 13').checked).toBe(true)
  })

  it('done rows stay in place, faded with a chip, after the re-read drops them (and cannot be ticked again)', async () => {
    insuranceApi.assignRxToGroup.mockResolvedValue({ data: { updated: 2 } })
    insuranceApi.billingGroupSuggestions
      .mockResolvedValueOnce({ data: SUG })
      .mockResolvedValue({ data: { ...SUG, rows: SUG.rows.map(r => (r.prescription_id === 14 ? r : { ...r, status: 'assigned' })) } })
    await open()
    fireEvent.click(screen.getByLabelText('تحديد كل الاقتراحات الظاهرة'))
    fireEvent.click(sugBar().querySelector('[data-tour="insurance-claim-billing-suggest-assign"]'))
    await waitFor(() => expect(insuranceApi.billingGroupSuggestions).toHaveBeenCalledTimes(2))
    await waitFor(() => expect(rowOf('اقتراح 11').className).toContain('opacity-50'))
    expect(within(rowOf('اقتراح 11')).getByText(/خُصّصت/)).toBeTruthy()
    expect(boxOf('اقتراح 11').disabled).toBe(true)
    expect(boxOf('اقتراح 11').checked).toBe(false)
  })

  it('a filter tab change clears the ticks', async () => {
    await open()
    fireEvent.click(screen.getByLabelText('تحديد كل الاقتراحات الظاهرة'))
    fireEvent.click(screen.getByText(/^أكثر من فئة 1/))
    await waitFor(() => expect(screen.queryByText('اقتراح 11')).toBeNull())
    expect(sugBar()?.textContent || '').not.toContain('محدد من')
  })
})

// ── C: the billing board ─────────────────────────────────────────────────────────────────────
describe('C — billing board', () => {
  const brow = (n, extra = {}) => ({ key: `p${n}`, kind: 'prescription', sequence: n, docnumber: `30${n}`, date: '2026-11-01',
    patient_name: `لوحة ${n}`, relative_degree: '', group_id: null, net_after: '4', ...extra })
  const BOARD = {
    groups: [{ id: 5, code: 'A1', name: 'فئة أ', row_count: 0, gross_before: 0, total_discount: 0, net_after: 0 }],
    rows: [brow(1), brow(2), brow(3)],
    totals: { unassigned_count: 3, unassigned_net: 12, rows: 3, net: 12, groups_net: 0, balanced: true }, locked: false,
  }
  beforeEach(() => {
    insuranceApi.claimDetail.mockResolvedValue({ data: claimOf([rx(1)]) })
    insuranceApi.billingBoard.mockResolvedValue({ data: BOARD })
    insuranceApi.billingGroupSuggestions.mockResolvedValue({ data: { groups: [], rows: [], counts: {} } })
  })
  const open = async () => { renderPage(); await goTab('فئات الفوترة (1)'); await screen.findByText('لوحة 1') }
  const boardBar = () => screen.getByTestId('billing-board-bar')

  it('the header box ticks all shown rows; a 409 keeps them ticked with the conflict panel', async () => {
    insuranceApi.assignRxToGroup.mockRejectedValue({ response: { status: 409, data: { conflicts: [
      { key: 'p2', patient_name: 'لوحة 2', docnumber: '302', group: 'فئة ب' }] } } })
    await open()
    fireEvent.click(screen.getByLabelText('تحديد كل الروشتات الظاهرة'))
    expect(boardBar().textContent).toContain('3 محدد من 3')
    fireEvent.click(within(boardBar()).getByTitle('فئة أ'))
    await screen.findByText(/من المحدد فى فئة أخرى بالفعل/)
    expect(insuranceApi.assignRxToGroup).toHaveBeenCalledWith(5, [1, 2, 3], [], [], false)
    expect(boxOf('لوحة 2').checked).toBe(true)
    expect(screen.getByText(/انقلها أيضاً/)).toBeTruthy()
  })

  it('rows added to a group stay in place, faded with a chip, after the board re-read drops them from the view', async () => {
    insuranceApi.assignRxToGroup.mockResolvedValue({ data: { updated: 3 } })
    insuranceApi.billingBoard
      .mockResolvedValueOnce({ data: BOARD })
      .mockResolvedValue({ data: { ...BOARD, rows: BOARD.rows.map(r => ({ ...r, group_id: 5 })) } })
    await open()
    fireEvent.click(screen.getByLabelText('تحديد كل الروشتات الظاهرة'))
    fireEvent.click(within(boardBar()).getByTitle('فئة أ'))
    await waitFor(() => expect(insuranceApi.billingBoard).toHaveBeenCalledTimes(2))
    await waitFor(() => expect(rowOf('لوحة 1').className).toContain('opacity-50'))
    expect(within(rowOf('لوحة 1')).getByText(/خُصّصت/)).toBeTruthy()
    expect(boxOf('لوحة 1').disabled).toBe(true)
  })

  it('the search box clears the ticks it hides', async () => {
    await open()
    fireEvent.click(screen.getByLabelText('تحديد كل الروشتات الظاهرة'))
    fireEvent.change(screen.getByPlaceholderText(/بحث بالاسم أو الإيصال/), { target: { value: 'لوحة 3' } })
    await waitFor(() => expect(screen.queryByText('لوحة 1')).toBeNull())
    expect(screen.getByText('تم إلغاء التحديد بعد تغيير الفلتر')).toBeTruthy()
  })
})

// ── E and F: separation ──────────────────────────────────────────────────────────────────────
describe('E — roster check', () => {
  const rrow = (n, extra = {}) => ({ kind: 'prescription', prescription_id: n, sequence: n, patient_name: `اسم ${n}`, category: 'wrong',
    confidence: 'full', where: [{ label: 'جهة ز', scope: 'company', count: 2, matched_name: `اسم ${n}` }], here_count: 1,
    docnumber: `40${n}`, docdate: '2026-11-01', branch: '170', group_label: '', gross_before: '5', net_after: '4', ...extra })
  const ROSTER = { unit: { client: 'جهة', subclient: '' }, counts: { wrong: 3, shared: 0, sister: 0, new: 0, known: 0 }, wrong_net: 12,
    roster_names: 10, rows: [rrow(1), rrow(2), rrow(3)] }
  beforeEach(() => {
    insuranceApi.rosterCheck.mockResolvedValue({ data: ROSTER })
    insuranceApi.rosterDecision.mockResolvedValue({ data: { updated: 3 } })
    insuranceApi.claimDetail.mockResolvedValue({ data: claimOf([rx(1), rx(2), rx(3)]) })
  })
  const open = async () => { renderPage(); await goTab('فصل الأسماء'); await screen.findByText('اسم 1') }

  it('the header box ticks all; exclude reads the claim again and a row still not excluded stays ticked', async () => {
    insuranceApi.bulkExclude.mockResolvedValue({ data: { excluded: 1, claim_net_after: 90 } })
    insuranceApi.claimDetail
      .mockResolvedValueOnce({ data: claimOf([rx(1), rx(2), rx(3)]) })
      .mockResolvedValue({ data: claimOf([rx(1, { is_excluded: true }), rx(2), rx(3)]) })
    await open()
    fireEvent.click(screen.getByLabelText('تحديد كل الصفوف الظاهرة'))
    expect(bar().textContent).toContain('3 محدد من 3')
    fireEvent.click(bar().querySelector('[data-tour="insurance-claim-roster-exclude"]'))
    fireEvent.click(await screen.findByText('تأكيد'))
    await waitFor(() => expect(insuranceApi.bulkExclude).toHaveBeenCalledWith('7', [1, 2, 3], 'تخصيص خاطئ ← جهة ز'))
    expect(insuranceApi.rosterDecision).toHaveBeenCalled()
    await screen.findAllByText('لم يُستبعد')
    expect(boxOf('اسم 1').checked).toBe(false)
    expect(boxOf('اسم 2').checked).toBe(true)
    expect(boxOf('اسم 3').checked).toBe(true)
  })

  it('excluded rows stay in place, faded with a chip, after the roster re-read drops them', async () => {
    insuranceApi.bulkExclude.mockResolvedValue({ data: { excluded: 3, claim_net_after: 70 } })
    insuranceApi.claimDetail
      .mockResolvedValueOnce({ data: claimOf([rx(1), rx(2), rx(3)]) })
      .mockResolvedValue({ data: claimOf([rx(1, { is_excluded: true }), rx(2, { is_excluded: true }), rx(3, { is_excluded: true })]) })
    insuranceApi.rosterCheck.mockResolvedValueOnce({ data: ROSTER }).mockResolvedValue({ data: { ...ROSTER, rows: [] } })
    await open()
    fireEvent.click(screen.getByLabelText('تحديد كل الصفوف الظاهرة'))
    fireEvent.click(bar().querySelector('[data-tour="insurance-claim-roster-exclude"]'))
    fireEvent.click(await screen.findByText('تأكيد'))
    await waitFor(() => expect(insuranceApi.rosterCheck).toHaveBeenCalledTimes(2))
    await waitFor(() => expect(rowOf('اسم 1').className).toContain('opacity-50'))
    expect(within(rowOf('اسم 1')).getByText(/استُبعدت/)).toBeTruthy()
    expect(boxOf('اسم 1').disabled).toBe(true)
  })

  it('«يتبع هذه الجهة» rows stay in place with their chip when the re-read drops the known rows', async () => {
    insuranceApi.rosterCheck.mockResolvedValueOnce({ data: ROSTER }).mockResolvedValue({ data: { ...ROSTER, rows: [] } })
    await open()
    fireEvent.click(boxOf('اسم 1'))
    fireEvent.click(bar().querySelector('[data-tour="insurance-claim-roster-member"]'))
    await waitFor(() => expect(insuranceApi.rosterCheck).toHaveBeenCalledTimes(2))
    await waitFor(() => expect(rowOf('اسم 1').className).toContain('opacity-50'))
    expect(within(rowOf('اسم 1')).getByText(/يتبع الجهة/)).toBeTruthy()
  })

  it('a decision call that fails keeps every sent row ticked with the error', async () => {
    insuranceApi.rosterDecision.mockRejectedValue({ response: { status: 500, data: { error: 'تعذّر' } } })
    await open()
    fireEvent.click(boxOf('اسم 1')); fireEvent.click(boxOf('اسم 2'))
    fireEvent.click(bar().querySelector('[data-tour="insurance-claim-roster-member"]'))
    await waitFor(() => expect(insuranceApi.rosterDecision).toHaveBeenCalledWith('7',
      { prescription_ids: [1, 2], manual_rx_ids: [], verdict: 'member', target: null }))
    await waitFor(() => expect(screen.getAllByText('تعذّر').length).toBeGreaterThan(1))
    expect(boxOf('اسم 1').checked).toBe(true)
    expect(boxOf('اسم 2').checked).toBe(true)
  })

  it('changing the category filter clears the ticks', async () => {
    await open()
    fireEvent.click(screen.getByLabelText('تحديد كل الصفوف الظاهرة'))
    fireEvent.click(within(document.querySelector('[data-tour="insurance-claim-roster-filters"]')).getByText(/^مُفوتر لجهة أخرى أيضاً/))
    await screen.findByText('تم إلغاء التحديد بعد تغيير الفلتر')
  })
})

describe('F — separation lists', () => {
  const m = (n, extra = {}) => ({ prescription_id: n, sequence: n, patient_name: `فصل ${n}`, matched_name: `قائمة ${n}`, match_type: 'full',
    reviewed: false, docnumber: `50${n}`, docdate: '2026-11-01', branch: '170', national_id: '', list_label: 'ل', gross_before: '5',
    net_after: '4', is_excluded: false, ...extra })
  const MATCHES = { lists: [{ id: 1, label: 'قائمة', name_count: 3 }], match_count: 3, checked_names: 9, reviewed_count: 0,
    matches: [m(1), m(2), m(3)] }
  beforeEach(() => {
    insuranceApi.rosterCheck.mockResolvedValue({ data: { unit: { client: 'جهة', subclient: '' }, counts: { wrong: 0, shared: 0, sister: 0, new: 0, known: 0 },
      wrong_net: 0, roster_names: 0, rows: [] } })
    insuranceApi.separationMatches.mockResolvedValue({ data: MATCHES })
    insuranceApi.claimDetail.mockResolvedValue({ data: claimOf([rx(1), rx(2), rx(3)]) })
  })
  const open = async () => { renderPage(); await goTab('فصل الأسماء'); fireEvent.click(await screen.findByText('قوائم الفصل')); await screen.findByText('فصل 1') }

  it('exclude with a partial result: the row still not excluded stays ticked, others untick', async () => {
    insuranceApi.bulkExclude.mockResolvedValue({ data: { excluded: 2, claim_net_after: 80 } })
    insuranceApi.claimDetail
      .mockResolvedValueOnce({ data: claimOf([rx(1), rx(2), rx(3)]) })
      .mockResolvedValue({ data: claimOf([rx(1, { is_excluded: true }), rx(2, { is_excluded: true }), rx(3)]) })
    await open()
    fireEvent.click(screen.getByLabelText('تحديد كل المطابقات الظاهرة'))
    expect(bar().textContent).toContain('3 محدد من 3')
    fireEvent.click(bar().querySelector('[data-tour="insurance-claim-separation-exclude"]'))
    fireEvent.click(await screen.findByText('تأكيد'))
    await waitFor(() => expect(insuranceApi.bulkExclude).toHaveBeenCalledWith('7', [1, 2, 3], 'فصل — قائمة الأسماء'))
    await screen.findByText('لم يُستبعد')
    expect(boxOf('فصل 3').checked).toBe(true)
    expect(boxOf('فصل 1').checked).toBe(false)
  })

  it('«تعليم المحدد كمُراجَع» unticks the rows on success and keeps them ticked with the reason on error', async () => {
    insuranceApi.markReviewed.mockResolvedValueOnce({ data: { updated: 2, reviewed: true } })
    await open()
    fireEvent.click(boxOf('فصل 1')); fireEvent.click(boxOf('فصل 2'))
    fireEvent.click(bar().querySelector('[data-tour="insurance-claim-separation-mark-reviewed"]'))
    await waitFor(() => expect(insuranceApi.markReviewed).toHaveBeenCalledWith('7', [1, 2], true))
    await waitFor(() => expect(boxOf('فصل 1').checked).toBe(false))
    expect(boxOf('فصل 2').checked).toBe(false)
    insuranceApi.markReviewed.mockRejectedValueOnce({ response: { status: 500, data: { error: 'تعذّر الحفظ' } } })
    fireEvent.click(boxOf('فصل 3'))
    fireEvent.click(bar().querySelector('[data-tour="insurance-claim-separation-mark-reviewed"]'))
    await waitFor(() => expect(screen.getAllByText('تعذّر الحفظ').length).toBeGreaterThan(1))
    expect(boxOf('فصل 3').checked).toBe(true)
  })

  it('the list picker clears the ticks', async () => {
    await open()
    fireEvent.click(screen.getByLabelText('تحديد كل المطابقات الظاهرة'))
    fireEvent.change(screen.getByDisplayValue('كل القوائم المُفعَّلة'), { target: { value: '1' } })
    await screen.findByText('تم إلغاء التحديد بعد تغيير الفلتر')
  })
})

// ── I: discrepancy ───────────────────────────────────────────────────────────────────────────
describe('I — discrepancy', () => {
  const line = (n, extra = {}) => ({ line_id: n, prescription_id: 1, sequence: n, docnumber: `60${n}`, branchcode: '170', itemcode: `C${n}`,
    item_name: `صنف ${n}`, quantity: 1, frozen_unit_price: 10, current_unit_price: 12, price_delta: 2, frozen_category_label: 'محلى',
    current_category_label: 'محلى', frozen_category: 'local', current_category: 'local', frozen_net: 8, current_net: 9, net_delta: 1, ...extra })
  const DATA = {
    summary: { changed_lines: 3, total_lines: 9, category_changes: 0, price_changes: 3, discount_delta: 0, net_delta: 3, items_not_found: 0 },
    lines: [line(1), line(2), line(3)], category_moves: [], softech_reconciliation: { can_check: false },
  }
  const applied = (extra = {}) => ({ data: { lines_updated: 3, prescriptions_updated: 1, net_before: 10, net_after: 13, net_delta: 3, skipped_count: 0, skipped: [], ...extra } })
  beforeEach(() => {
    insuranceApi.claimDetail.mockResolvedValue({ data: claimOf([rx(1)]) })
    insuranceApi.discrepancy.mockResolvedValue({ data: DATA })
    insuranceApi.applyHistory.mockResolvedValue({ data: [] })
    insuranceApi.overridesPreview.mockResolvedValue({ data: { affected_lines: 0 } })
    insuranceApi.reviewItems.mockResolvedValue({ data: { items: [] } })
  })
  const open = async () => { renderPage(); await goTab('فحص الفروقات'); await screen.findByText('صنف 1') }
  const selectedBtn = () => document.querySelector('[data-tour="insurance-claim-discrepancy-apply-catalog"]')
  const allBtn = () => document.querySelector('[data-tour="insurance-claim-discrepancy-apply-all"]')
  const rowBox = (n) => screen.getByText(typeof n === "number" ? `صنف ${n}` : n).closest("tr").querySelector("input[type=checkbox]")

  it('with nothing ticked only the explicit all-button can act', async () => {
    insuranceApi.applyCurrentMaster.mockResolvedValue(applied())
    insuranceApi.discrepancy.mockResolvedValueOnce({ data: DATA }).mockResolvedValue({ data: { ...DATA, lines: [], summary: { ...DATA.summary, changed_lines: 0 } } })
    await open()
    expect(selectedBtn().textContent).toBe('تطبيق على المحدد (0)')
    expect(selectedBtn().disabled).toBe(true)
    expect(allBtn().textContent).toBe('تطبيق على كل البنود المتغيّرة (3)')
    fireEvent.click(allBtn())
    fireEvent.click(await screen.findByText('تأكيد'))
    await waitFor(() => expect(insuranceApi.applyCurrentMaster).toHaveBeenCalledWith('7', { apply_price: true, apply_category: true, all: true }))
  })

  it('ticked lines send line_ids; a skipped line stays ticked with its error, the rest are done', async () => {
    insuranceApi.applyCurrentMaster.mockResolvedValue(applied({ lines_updated: 2, skipped_count: 1, skipped: [{ line_id: 2, itemcode: 'C2', error: 'بيانات ناقصة' }] }))
    insuranceApi.discrepancy.mockResolvedValueOnce({ data: DATA })
      .mockResolvedValue({ data: { ...DATA, lines: [line(2)], summary: { ...DATA.summary, changed_lines: 1 } } })
    await open()
    fireEvent.click(screen.getByLabelText('تحديد كل البنود الظاهرة'))
    expect(selectedBtn().textContent).toBe('تطبيق على المحدد (3)')
    fireEvent.click(selectedBtn())
    fireEvent.click(await screen.findByText('تأكيد'))
    await waitFor(() => expect(insuranceApi.applyCurrentMaster).toHaveBeenCalledWith('7', { apply_price: true, apply_category: true, line_ids: [1, 2, 3] }))
    await screen.findAllByText(/بيانات ناقصة/)
    expect(rowBox(2).checked).toBe(true)
    // the fixed lines left the drift list but stay in place, faded, with a chip
    expect(screen.getByText('صنف 1').closest('tr').className).toContain('opacity-50')
    expect(within(screen.getByText('صنف 1').closest('tr')).getByText(/طُبِّق/)).toBeTruthy()
    expect(rowBox(1).disabled).toBe(true)
  })

  it('Shift+click ticks a range in the order shown after a header sort', async () => {
    const named = { ...DATA, lines: [line(1, { item_name: 'جيم' }), line(2, { item_name: 'ألف' }), line(3, { item_name: 'باء' })] }
    insuranceApi.discrepancy.mockResolvedValue({ data: named })
    renderPage(); await goTab('فحص الفروقات'); await screen.findByText('جيم')
    fireEvent.click(screen.getByText('الصنف'))                       // shown: ألف, باء, جيم
    fireEvent.click(rowBox('ألف'))
    fireEvent.click(rowBox('جيم'), { shiftKey: true })
    expect(rowBox('باء').checked).toBe(true)                          // between them on screen, though not in data order
    expect(selectedBtn().textContent).toBe('تطبيق على المحدد (3)')
  })

  it('all-button: if the list cannot be re-read afterwards a line says so', async () => {
    insuranceApi.applyCurrentMaster.mockResolvedValue(applied())
    insuranceApi.discrepancy.mockResolvedValueOnce({ data: DATA }).mockRejectedValue(new Error('down'))
    await open()
    fireEvent.click(allBtn())
    fireEvent.click(await screen.findByText('تأكيد'))
    await screen.findByText(/تم التطبيق لكن تعذر تحديث القائمة/)
  })

  it('a ticked line that is neither skipped nor fixed counts as failed, never done', async () => {
    insuranceApi.applyCurrentMaster.mockResolvedValue(applied({ lines_updated: 1 }))
    insuranceApi.discrepancy.mockResolvedValueOnce({ data: DATA })
      .mockResolvedValue({ data: { ...DATA, lines: [line(1), line(2)], summary: { ...DATA.summary, changed_lines: 2 } } })
    await open()
    fireEvent.click(rowBox(1)); fireEvent.click(rowBox(2)); fireEvent.click(rowBox(3))
    fireEvent.click(selectedBtn())
    fireEvent.click(await screen.findByText('تأكيد'))
    await waitFor(() => expect(insuranceApi.applyCurrentMaster).toHaveBeenCalled())
    await waitFor(() => expect(screen.getAllByText('لم يُحدَّث').length).toBe(2))
    expect(rowBox(1).checked).toBe(true)
    expect(rowBox(2).checked).toBe(true)
  })
})
