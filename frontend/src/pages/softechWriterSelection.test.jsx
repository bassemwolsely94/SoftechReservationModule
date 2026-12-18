// Table UX wave 2b — the SOFTECH-writer screens (discount alignment, supplier invoices, replication audit)
// on the shared row selection. Same endpoints and payload keys as before; what changes is that only the
// pruned ticks are sent, per-row results keep failed rows ticked with their reason, and a filter change
// clears. Invoices are sent in (invoice date, id) order whatever the tick order. API mocked.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

const fx = vi.hoisted(() => ({ fns: {} }))
vi.mock('../api/client', () => {
  const api = () => new Proxy({}, {
    get: (_t, k) => (...a) => (fx.fns[k] ? fx.fns[k](...a) : Promise.resolve({ data: fx[k] ?? {} })),
  })
  return {
    default: api(), pricingApprovalsApi: api(), invoicesApi: api(), branchesApi: api(), itemsApi: api(),
    gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() },
  }
})
vi.mock('../help/useHelpTab', () => ({ default: () => {} }))
vi.mock('../components/DataFreshnessBar', () => ({ default: () => null }))
vi.mock('../hooks/usePermission', () => ({ useModuleAction: () => true, usePermissionAny: () => true, default: () => true }))

const { gridLayoutApi } = await import('../api/client')
const { default: DiscountAlignmentPage } = await import('./DiscountAlignmentPage')
const { default: InvoicePage } = await import('./InvoicePage')
const { default: ReplicationAuditPanel } = await import('./pricing/ReplicationAuditPanel')

function show(ui) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>)
}
const header = () => screen.getByLabelText('تحديد الكل')

beforeEach(() => {
  fx.fns = {}
  for (const k of Object.keys(fx)) if (k !== 'fns') delete fx[k]
  gridLayoutApi.get.mockImplementation(grid => Promise.resolve({ data: { grid, order: [] } }))
  gridLayoutApi.put.mockResolvedValue({ data: {} })
  gridLayoutApi.reset.mockResolvedValue({})
})
afterEach(cleanup)

// ── discount alignment ───────────────────────────────────────────────────────
describe('DiscountAlignmentPage selection', () => {
  const item = (n, extra = {}) => ({
    item_id: n, softech_id: `S${n}`, name: `صنف ${n}`, flags: ['origin_vs_discount'], misaligned: true,
    pharmacy_discp: 20, master_pct: null, suggested_origin_code: `O${n}`, suggested_store_code: null,
    suggested_origin_name: `منشأ ${n}`, ...extra,
  })
  const ROWS = [item(1), item(2), item(3), item(4)]
  const rowOf = text => screen.getByText(text).closest('tr')
  const boxOf = text => rowOf(text).querySelector('input[type=checkbox]')
  const bar = () => screen.getByTestId('alignment-bulk-bar')
  const suggestBtn = () => within(bar()).getByRole('button', { name: /تطبيق المقترح لكل صنف/ })
  const confirmApply = async () => {
    fireEvent.click(suggestBtn())
    const dlg = await screen.findByRole('alertdialog')
    fireEvent.click(within(dlg).getByRole('button', { name: 'تطبيق فى SOFTECH' }))
  }
  beforeEach(() => {
    fx.alignmentScan = { rows: ROWS, stats: { checked: 4, flagged: 4 } }
    fx.alignmentTiers = { origins: [], store_classifs: [] }
  })

  it('the header box ticks every loaded row and the bar says «n محدد من total»', async () => {
    show(<DiscountAlignmentPage />)
    await screen.findByText('صنف 1')
    fireEvent.click(header())
    expect(header().checked).toBe(true)
    expect(bar().textContent).toContain('4 محدد من 4')
  })

  it('maps results by softech_id: ok and unchanged are done, an error stays ticked, an unanswered id counts as failed', async () => {
    const apply = vi.fn(() => Promise.resolve({ data: {
      applied: 2, failed: 1, total: 4,
      results: [
        { softech_id: 'S1', ok: true },
        { softech_id: 'S2', ok: true, unchanged: true },
        { softech_id: 'S3', ok: false, error: 'التصنيف غير موجود' },
        { softech_id: 'NOPE', ok: true },          // maps to no loaded row: never marks anything done
      ],
    } }))
    fx.fns.alignmentApply = apply
    show(<DiscountAlignmentPage />)
    await screen.findByText('صنف 1')
    fireEvent.click(header())
    await confirmApply()
    await waitFor(() => expect(apply).toHaveBeenCalledTimes(1))
    // same payload keys as before: changes[{item_id, origin_code, store_classif}]
    expect(apply.mock.calls[0][0].changes.map(c => c.item_id).sort()).toEqual([1, 2, 3, 4])
    expect(apply.mock.calls[0][0].changes[0]).toHaveProperty('origin_code')
    await screen.findByText('التصنيف غير موجود')
    expect(rowOf('صنف 1').className).toContain('opacity-50')
    expect(rowOf('صنف 2').className).toContain('opacity-50')
    expect(boxOf('صنف 1').checked).toBe(false)
    expect(boxOf('صنف 2').checked).toBe(false)
    expect(boxOf('صنف 3').checked).toBe(true)
    expect(rowOf('صنف 3').className).not.toContain('opacity-50')
    // S4 got no result at all: failed, never done
    expect(boxOf('صنف 4').checked).toBe(true)
    expect(rowOf('صنف 4').textContent).toContain('لم يصل رد من السيرفر')
    expect(rowOf('صنف 4').className).not.toContain('opacity-50')
    expect(bar().textContent).toContain('2 محدد')
  })

  it('«تطبيق على SOFTECH» sends the pruned ticks as item_ids, not a raw set', async () => {
    const apply = vi.fn(() => Promise.resolve({ data: { applied: 1, failed: 0, total: 1, results: [{ softech_id: 'S2', ok: true }] } }))
    fx.fns.alignmentApply = apply
    fx.alignmentTiers = { origins: [{ code: 'O9', name: 'منشأ 9', pct: 20 }], store_classifs: [] }
    show(<DiscountAlignmentPage />)
    await screen.findByText('صنف 1')
    fireEvent.click(boxOf('صنف 2'))
    await waitFor(() => expect(within(bar()).getByText('المنشأ الجديد (اختياري)…')).toBeTruthy())
    fireEvent.change(within(bar()).getAllByRole('combobox')[0], { target: { value: 'O9' } })
    fireEvent.click(within(bar()).getByRole('button', { name: /تطبيق على SOFTECH/ }))
    const dlg = await screen.findByRole('alertdialog')
    expect(dlg.textContent).toContain('تطبيق مُوحَّد على 1 صنف')
    fireEvent.click(within(dlg).getByRole('button', { name: 'تطبيق فى SOFTECH' }))
    await waitFor(() => expect(apply).toHaveBeenCalledTimes(1))
    expect(apply.mock.calls[0][0]).toEqual({ item_ids: [2], origin_code: 'O9', store_classif: undefined })
  })

  it('a filter change clears the ticks and says so', async () => {
    show(<DiscountAlignmentPage />)
    await screen.findByText('صنف 1')
    fireEvent.click(boxOf('صنف 1'))
    expect(bar().textContent).toContain('1 محدد')
    fireEvent.change(screen.getByPlaceholderText('🔍 ابحث باسم الصنف...'), { target: { value: 'ا' } })
    await waitFor(() => expect(bar().textContent).toContain('تم إلغاء التحديد بعد تغيير الفلتر'))
    await screen.findByText('صنف 1')
    expect(boxOf('صنف 1').checked).toBe(false)
  })

  it('the SOFTECH apply buttons are disabled and show ⏳ while the request is in flight', async () => {
    fx.fns.alignmentApply = () => new Promise(() => {})
    show(<DiscountAlignmentPage />)
    await screen.findByText('صنف 1')
    fireEvent.click(header())
    fireEvent.click(suggestBtn())
    const dlg = await screen.findByRole('alertdialog')
    fireEvent.click(within(dlg).getByRole('button', { name: 'تطبيق فى SOFTECH' }))
    const lead = () => bar().querySelector('[data-tour="pricing-alignment-apply-suggested-softech"]')
    await waitFor(() => expect(lead().disabled).toBe(true))
    expect(lead().textContent).toContain('⏳')
    expect(within(bar()).getByRole('button', { name: /جارٍ الكتابة/ }).disabled).toBe(true)
  })

  it('above 1000 ticked both buttons are disabled with «الحد ١٠٠٠ صنف في المرة»', async () => {
    fx.alignmentScan = { rows: Array.from({ length: 1001 }, (_, i) => item(i + 1)), stats: {} }
    show(<DiscountAlignmentPage />)
    await screen.findByText('صنف 1')
    fireEvent.click(header())
    expect(bar().textContent).toContain('الحد ١٠٠٠ صنف في المرة')
    expect(suggestBtn().disabled).toBe(true)
    expect(within(bar()).getByRole('button', { name: /تطبيق على SOFTECH/ }).disabled).toBe(true)
  }, 30000)
})

// ── supplier invoices ────────────────────────────────────────────────────────
describe('InvoicePage selection', () => {
  const inv = (id, date, extra = {}) => ({
    id, status: 'confirmed', supplier_name: `مورد ${id}`, branch_name: 'فرع', invoice_number: `N${id}`,
    invoice_date: date, created_at: '2026-12-01T10:00:00Z', line_count: 3, confirmed_count: 3, attention_count: 0, ...extra,
  })
  const LIST = [inv(4, '2026-02-01'), inv(2, '2026-02-01'), inv(5, '2026-01-01'), inv(9, '2026-03-01', { status: 'finalized' })]
  const cardOf = text => screen.getByText(text).closest('[data-tour="invoices-main-card"]')
  const boxOf = text => cardOf(text).querySelector('input[type=checkbox]')
  const bar = () => screen.getByTestId('invoices-bulk-bar')
  const typed = () => bar().querySelector('[data-tour="invoices-main-batch-confirm-count"]')
  const pushBtn = () => within(bar()).getByRole('button', { name: /ترحيل المحدد/ })
  beforeEach(() => {
    fx.list = { results: LIST }
  })

  it('the header box ticks the pushable cards only', async () => {
    show(<InvoicePage />)
    await screen.findByText('مورد 4')
    expect(boxOf('مورد 9')).toBeNull()
    fireEvent.click(header())
    expect(header().checked).toBe(true)
    expect(bar().textContent).toContain('3 محدد من 3')
  })

  it('sends ids in (invoice date, id) order whatever the tick order, with the typed count', async () => {
    const push = vi.fn(() => Promise.resolve({ data: { total: 3, succeeded: 3, failed: 0, results: [] } }))
    fx.fns.pushBatch = push
    show(<InvoicePage />)
    await screen.findByText('مورد 4')
    fireEvent.click(boxOf('مورد 4'))
    fireEvent.click(boxOf('مورد 2'))
    fireEvent.click(boxOf('مورد 5'))
    fireEvent.change(typed(), { target: { value: '3' } })
    fireEvent.click(pushBtn())
    await waitFor(() => expect(push).toHaveBeenCalledTimes(1))
    expect(push.mock.calls[0][0]).toEqual([5, 2, 4])
    expect(push.mock.calls[0][1]).toEqual({ confirm_count: '3' })
  })

  it('the typed count is checked against the pruned count after a filter change', async () => {
    show(<InvoicePage />)
    await screen.findByText('مورد 4')
    fireEvent.click(header())
    fireEvent.change(typed(), { target: { value: '3' } })
    expect(pushBtn().disabled).toBe(false)
    // a filter change drops every tick (hidden invoices are never sent or counted)
    fireEvent.click(screen.getByText('✓ نظيفة'))
    await waitFor(() => expect(bar().textContent).toContain('تم إلغاء التحديد بعد تغيير الفلتر'))
    await screen.findByText('مورد 4')
    fireEvent.click(boxOf('مورد 4'))
    expect(bar().textContent).toContain('1 محدد من 3')
    // the old typed «3» no longer matches the one ticked invoice
    expect(pushBtn().disabled).toBe(true)
    fireEvent.change(typed(), { target: { value: '1' } })
    expect(pushBtn().disabled).toBe(false)
  })

  it('a dry-run answer (writer off) is not done: the card stays ticked, not faded, with the preview reason', async () => {
    fx.fns.pushBatch = () => Promise.resolve({ data: { total: 1, succeeded: 1, failed: 0, results: [
      { id: 4, ok: true, mode: 'dry_run', wrote_to_softech: false, supplier: 'مورد 4' },
    ] } })
    show(<InvoicePage />)
    await screen.findByText('مورد 4')
    fireEvent.click(boxOf('مورد 4'))
    fireEvent.change(typed(), { target: { value: '1' } })
    fireEvent.click(pushBtn())
    await screen.findByText('نتيجة ترحيل الدفعة')
    expect(boxOf('مورد 4').checked).toBe(true)
    expect(cardOf('مورد 4').textContent).toContain('معاينة (الترحيل غير مُفعّل)')
    expect(cardOf('مورد 4').textContent).not.toContain('اترحّلت')
    expect(cardOf('مورد 4').className).not.toContain('opacity-50')
  })

  it('a re-tick after a filter reset needs a fresh typed count', async () => {
    show(<InvoicePage />)
    await screen.findByText('مورد 4')
    fireEvent.click(boxOf('مورد 4'))
    fireEvent.change(typed(), { target: { value: '1' } })
    expect(pushBtn().disabled).toBe(false)
    fireEvent.click(screen.getByText('✓ نظيفة'))
    await waitFor(() => expect(bar().textContent).toContain('تم إلغاء التحديد بعد تغيير الفلتر'))
    await screen.findByText('مورد 4')
    fireEvent.click(boxOf('مورد 4'))
    expect(typed().value).toBe('')
    expect(pushBtn().disabled).toBe(true)
  })

  it('a failed invoice stays ticked with its reason; a pushed one fades; the result modal still shows', async () => {
    fx.fns.pushBatch = () => {
      fx.list = { results: [inv(4, '2026-02-01'), inv(2, '2026-02-01', { status: 'push_failed' }), inv(9, '2026-03-01', { status: 'finalized' })] }
      return Promise.resolve({ data: { total: 3, succeeded: 1, failed: 2, results: [
        { id: 5, ok: true, supplier: 'مورد 5', docnumber: 77 },
        { id: 2, ok: false, error: 'مكرّرة على SOFTECH', supplier: 'مورد 2' },
        // id 4 is missing from the answer: failed, never done
      ] } })
    }
    show(<InvoicePage />)
    await screen.findByText('مورد 4')
    fireEvent.click(header())
    fireEvent.change(typed(), { target: { value: '3' } })
    fireEvent.click(pushBtn())
    await screen.findByText('نتيجة ترحيل الدفعة')
    expect(screen.getAllByText('مكرّرة على SOFTECH').length).toBeGreaterThan(0)
    expect(boxOf('مورد 2').checked).toBe(true)
    expect(boxOf('مورد 4').checked).toBe(true)
    expect(cardOf('مورد 2').textContent).toContain('مكرّرة على SOFTECH')
    expect(cardOf('مورد 4').textContent).toContain('لم يصل رد من السيرفر')
    expect(bar().textContent).toContain('2 محدد')
  })
})

// ── replication audit ────────────────────────────────────────────────────────
describe('ReplicationAuditPanel selection', () => {
  const gap = (id, item, branch, extra = {}) => ({
    id, item_softech_id: item, item_name: `صنف ${item}`, branch_code: branch, branch_name: `فرع ${branch}`,
    source_channel: 'direct', source_display: 'تعديل مباشر', source_user: 'u', diff_summary: { itemname: 1 },
    status: 'stale', hq_itemlastupdate: null, branch_itemlastupdate: null, ...extra,
  })
  const GAPS = [gap(1, 'A', '2'), gap(2, 'A', '3'), gap(3, 'B', '2'), gap(4, 'C', '2', { status: 'repaired' })]
  const bar = () => screen.getByTestId('replication-bulk-bar')
  const rowOfGap = g => screen.getAllByText(`فرع ${g}`)[0].closest('tr')
  const boxOfRow = tr => tr.querySelector('input[type=checkbox]')
  const open = async () => {
    show(<ReplicationAuditPanel />)
    fireEvent.click(await screen.findByText('#7'))
    await screen.findByText('صنف B')
  }
  const resync = () => within(bar()).getByRole('button', { name: /إعادة المزامنة المحددة/ })
  beforeEach(() => {
    fx.scans = [{ id: 7, days_window: 30, items_checked: 10, items_ok: 7, items_with_gaps: 3, branches_down: [], started_at: null }]
    fx.scanDetail = { id: 7, gaps: GAPS }
  })

  it('the header box ticks the unrepaired gaps and the bar counts gaps and distinct items', async () => {
    await open()
    expect(screen.getByText('صنف C').closest('tr').querySelector('input[type=checkbox]')).toBeNull()
    fireEvent.click(header())
    expect(bar().textContent).toContain('3 محدد من 3')
    expect(bar().textContent).toContain('3 فجوة · 2 صنف (الإصلاح بيتعمل للصنف في كل الفروع)')
  })

  it('two gaps of one item share one result; a mixed answer keeps the failed item\'s gaps ticked', async () => {
    const repair = vi.fn(() => Promise.resolve({ data: {
      items_repaired_attempted: 2, gaps_confirmed_repaired: 0,
      detail: { A: { restamped: true, pushed: {} }, B: { restamped: false, pushed: {}, error: 'repaired_recently' } },
    } }))
    fx.fns.repair = repair
    await open()
    fireEvent.click(header())
    fireEvent.click(resync())
    await waitFor(() => expect(repair).toHaveBeenCalledTimes(1))
    expect(repair.mock.calls[0][0].mode).toBe('restamp')
    expect([...repair.mock.calls[0][0].gap_ids].sort()).toEqual([1, 2, 3])
    await screen.findByText(/اتعمل له إصلاح من قريب/)
    // both gaps of item A are done (faded, unticked); the gap of B stays ticked
    const [a1, a2] = screen.getAllByText('صنف A').map(el => el.closest('tr'))
    expect(a1.className).toContain('opacity-50')
    expect(a2.className).toContain('opacity-50')
    expect(boxOfRow(a1)).toBeNull()   // a done gap can no longer be ticked
    const b = screen.getByText('صنف B').closest('tr')
    expect(boxOfRow(b).checked).toBe(true)
    expect(b.className).not.toContain('opacity-50')
    expect(bar().textContent).toContain('1 محدد')
  })

  it('an item the server did not answer for counts as failed, never done', async () => {
    fx.fns.repair = () => Promise.resolve({ data: { items_repaired_attempted: 1, gaps_confirmed_repaired: 0, detail: { A: { restamped: true } } } })
    await open()
    fireEvent.click(header())
    fireEvent.click(resync())
    await screen.findByText('لم يصل رد من السيرفر')
    expect(boxOfRow(screen.getByText('صنف B').closest('tr')).checked).toBe(true)
  })

  it('the all-gaps button names the unrepaired gaps of the scan, asks first, and keeps its payload', async () => {
    const repair = vi.fn(() => Promise.resolve({ data: { items_repaired_attempted: 2, gaps_confirmed_repaired: 0, detail: {} } }))
    fx.fns.repair = repair
    await open()
    const btn = screen.getByRole('button', { name: 'إعادة مزامنة كل فجوات الفحص (3)' })
    fireEvent.click(btn)
    const dlg = await screen.findByRole('alertdialog')
    expect(dlg.textContent).toContain('3')
    expect(repair).not.toHaveBeenCalled()
    fireEvent.click(within(dlg).getByRole('button', { name: 'إعادة المزامنة' }))
    await waitFor(() => expect(repair).toHaveBeenCalledTimes(1))
    expect(repair.mock.calls[0][0]).toEqual({ scan_id: 7, mode: 'restamp' })
  })

  it('a filter change clears the ticks and says so', async () => {
    await open()
    fireEvent.click(boxOfRow(screen.getByText('صنف B').closest('tr')))
    expect(bar().textContent).toContain('1 محدد')
    fireEvent.click(screen.getByText('كل المصادر'))
    fireEvent.click(await screen.findByText('وحدة الموافقات'))
    await waitFor(() => expect(bar().textContent).toContain('تم إلغاء التحديد بعد تغيير الفلتر'))
  })
})
