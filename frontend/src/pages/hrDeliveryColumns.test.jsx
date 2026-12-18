// HR + attendance + delivery grids (grid wave 3): default column order (employee / item code before the
// name where both are columns) and a saved per-user order from the server is applied to headers and
// cells. Pinned action columns keep their place. API mocked.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

const fx = vi.hoisted(() => ({}))
vi.mock('../api/client', () => {
  // plain functions (not vi.fn): restoreMocks must not wipe them between tests
  const api = name => new Proxy({}, {
    get: (_t, k) => () => Promise.resolve({ data: fx[name]?.[k] ?? [] }),
  })
  const names = ['hrApi', 'hrAttendanceApi', 'deliveryApi', 'riderPayoutsApi', 'branchesApi', 'exportJobsApi']
  return { ...Object.fromEntries(names.map(n => [n, api(n)])),
           gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() } }
})
vi.mock('../hooks/usePermission', () => ({ usePermission: () => true, usePermissionAny: () => true, default: () => true }))
vi.mock('../help/useHelpTab', () => ({ default: () => {} }))

const { gridLayoutApi } = await import('../api/client')
const { default: HRPage } = await import('./HRPage')
const { default: MonthTab } = await import('./hr-attendance/MonthTab')
const { default: EmployeesTab } = await import('./hr-attendance/EmployeesTab')
const { default: DaysTab } = await import('./hr-attendance/DaysTab')
const { default: DevicesTab } = await import('./hr-attendance/DevicesTab')
const { default: IssuesTab } = await import('./hr-attendance/IssuesTab')
const { default: LgCompareTab } = await import('./hr-attendance/LgCompareTab')
const { default: AccessTab } = await import('./hr-attendance/AccessTab')
const { default: RiderPayoutsTab } = await import('./delivery/RiderPayoutsTab')
const { default: DeliveryAnalyticsPage } = await import('./DeliveryAnalyticsPage')
const { OrderItems } = await import('./DeliveryDashboard')
const { default: StuckOrdersPanel } = await import('../components/delivery/StuckOrdersPanel')

function show(ui) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>)
}
function colsOf(container, probe) {
  const th = container.querySelector(`th[data-col="${probe}"]`)
  return th ? [...th.closest('tr').querySelectorAll('th')].map(h => h.getAttribute('data-col')) : null
}
const click = text => async () => fireEvent.click(await screen.findByText(text))
const noop = () => {}
const view = { can_manage: false, can_admin: false, can_export: false }

let saved = {}
beforeEach(() => {
  saved = {}
  gridLayoutApi.get.mockImplementation(grid => Promise.resolve({ data: { grid, order: saved[grid] || [] } }))
  gridLayoutApi.put.mockResolvedValue({ data: {} })
  gridLayoutApi.reset.mockResolvedValue({})
  const req = { id: 1, staff_name: 'Ali', staff_code: 'E7', status: 'approved', amount: '100' }
  Object.assign(fx, {
    hrApi: {
      leaveRequests: { results: [req] }, overtimeList: { results: [req] }, advanceList: { results: [req] },
      expenseList: { results: [req] }, permitList: { results: [req] },
    },
    hrAttendanceApi: {
      month: { rows: [{ id: 1, hr_number: '7', name_ar: 'Ali' }], lg_enabled: false },
      employees: { rows: [{ id: 1, hr_number: '7', name_ar: 'Ali', machine_names: [], suggestions: [], status: 'active' }] },
      employeeDays: { employee: { id: 1, hr_number: '7', name_ar: 'Ali' },
                      totals: { days_with_punches: 1, worked_hours: 1, days_needing_review: 0 },
                      days: [{ work_date: '2026-12-01', punch_count: 2, worked_minutes: 60, machines: ['M1'], raw: [] }] },
      devices: { rows: [{ id: 1, name: 'M1', is_active: true }], agents: [] },
      issues: { rows: [{ kind: 'unknown_id', user_code: '99', count: 3, machines: [], roster_names: [] }], ignored: [] },
      lgCompare: { enabled: true, official: 'ours', categories: {}, reasons: {},
                   machines: [{ date: '2026-12-01', name: 'M1', matched: 1 }],
                   days: [{ employee_id: 1, hr_number: '7', name_ar: 'Ali', date: '2026-12-01', minutes_diff: 5, reasons: [],
                            ours: { in: null, out: null, minutes: 60 }, lg: { in: null, out: null, minutes: 55 } }] },
      grants: { rows: [{ id: 1, staff: { name: 'Ali' }, level: 'view' }] },
    },
    riderPayoutsApi: { rule: {}, periods: { results: [{ id: 1, branch_label: 'B1', driver_name: 'Rider', total_payout: '10' }] } },
    deliveryApi: {
      driverPerformance: { drivers: [{ driver_id: 1, driver_name: 'Rider', total: 1 }] },
      smallOrders: { rules: {}, totals: { orders: 1, shown: 1, flagged: 1 },
                     by_branch: [{ branch_id: 1, branch_name: 'B1', orders: 1 }],
                     orders: [{ invoice_id: 1, day: '2026-12-01', docnumber: '9', margin: 1 }] },
      getItems: [{ item_code: 'C1', item_name: 'Panadol', quantity: 1, line_total: 10 }],
      stuckOrders: { total: 1, min_age_hours: 24, enabled: false, results: [{ id: 5, age_hours: 30, verdict: 'still_open' }] },
    },
  })
})
afterEach(cleanup)

const LEAVE = ['code_sort', 'staff_sort', 'leave_type__name_ar', 'start_date', 'end_date', 'days_requested', 'status_rank']
const DRIVERS = ['name', 'total', 'delivered', 'failed', 'success_rate', 'avg_mins', 'cash_collected']
// [grid key, render, probe column, default movable order, pinned columns at the end, after-render step]
const CASES = [
  ['hr.leave', () => <HRPage />, 'code_sort', LEAVE, ['actions']],
  ['hr.permits', () => <HRPage />, 'type_sort',
    ['code_sort', 'staff_sort', 'type_sort', 'date', 'time_from', 'destination', 'status_rank'], ['actions'], click('📝 الأذونات')],
  ['hr.overtime', () => <HRPage />, 'hours', ['code_sort', 'staff_sort', 'date', 'hours', 'status_rank'], ['actions'], click('⏱️ الإضافي')],
  ['hr.advances', () => <HRPage />, 'repayment_date', ['staff_sort', 'amount', 'repayment_date', 'reason', 'status_rank'], ['actions'],
    click('💵 السلف')],
  ['hr.expenses', () => <HRPage />, 'category_sort', ['staff_sort', 'amount', 'category_sort', 'description', 'status_rank'], ['actions'],
    click('🧾 المصروفات')],
  ['attendance.month', () => <MonthTab month="2026-12" setMonth={noop} access={view} onOpen={noop} />, 'hr_number',
    ['hr_number', 'name_ar', 'department', 'days_with_punches', 'worked_hours', 'expected_hours', 'days_needing_review', 'days_no_punches'], []],
  ['attendance.employees', () => <EmployeesTab access={view} onOpenDays={noop} />, 'hr_number',
    ['hr_number', 'name_ar', 'department', 'branch', 'status', 'login'], ['actions']],
  ['attendance.days', () => <DaysTab employeeId={1} month="2026-12" setMonth={noop} employees={[]} onPick={noop} />, 'work_date',
    ['work_date', 'first_in', 'last_out', 'worked_minutes', 'punch_count', 'machines', 'notes'], []],
  ['attendance.devices', () => <DevicesTab access={view} />, 'last_drift_seconds',
    ['name', 'location_label', 'branch_name', 'last_contact_at', 'last_drift_seconds', 'last_run'], []],
  ['attendance.issues.unknown', () => <IssuesTab access={view} />, 'user_code',
    ['user_code', 'count', 'last_punch', 'machines', 'roster_names'], ['actions']],
  ['attendance.lg.machines', () => <LgCompareTab month="2026-12" setMonth={noop} access={view} onOpenDays={noop} />, 'matched',
    ['date', 'name', 'matched', 'lg_manual', 'missing_from_pull', 'not_yet_in_lg', 'missing_in_lg'], []],
  ['attendance.lg.days', () => <LgCompareTab month="2026-12" setMonth={noop} access={view} onOpenDays={noop} />, 'hr_number',
    ['hr_number', 'name_ar', 'date', 'ours_span', 'ours_minutes', 'lg_span', 'lg_minutes', 'minutes_diff', 'reason'], []],
  ['attendance.access', () => <AccessTab />, 'granted_by', ['staff', 'level', 'granted_at', 'granted_by'], ['action']],
  ['delivery.payouts.periods', () => <RiderPayoutsTab />, 'driver_name',
    ['branch_label', 'driver_name', 'days_count', 'rides_count', 'deliveries_count', 'rides_amount', 'minimum_topup',
     'adjustments_total', 'total_payout', 'is_finalized'], []],
  ['delivery.analytics.drivers', () => <DeliveryAnalyticsPage />, 'cash_collected', DRIVERS, []],
  ['delivery.analytics.small.branches', () => <DeliveryAnalyticsPage />, 'feeless_unexplained',
    ['branch_name', 'orders', 'small', 'below_rider', 'feeless', 'feeless_unexplained', 'fees'], [], click('💸 طلبات صغيرة وبدون رسوم')],
  ['delivery.analytics.small.orders', () => <DeliveryAnalyticsPage />, 'docnumber',
    ['day', 'branch_name', 'docnumber', 'customer', 'goods', 'fee', 'margin', 'why'], [], click('💸 طلبات صغيرة وبدون رسوم')],
  ['delivery.order.items', () => <OrderItems orderId={1} />, 'item_code',
    ['item_code', 'item_name', 'quantity', 'sale_price', 'discount_pct', 'trans_price', 'line_total'], []],
  ['delivery.stuck', () => <StuckOrdersPanel onOpen={noop} />, 'age_hours',
    ['id', 'branch_name', 'customer_name', 'status_label', 'age_hours', 'verdict'], [],
    async () => fireEvent.click(await screen.findByText(/طلبات مفتوحة أقدم من/))],
]

describe('HR + delivery grids — movable columns', () => {
  it.each(CASES)('%s: default order', async (grid, ui, probe, order, pinned, step) => {
    const { container } = show(ui())
    if (step) await step()
    await waitFor(() => expect(colsOf(container, probe)).toEqual([...order, ...pinned]))
    expect(gridLayoutApi.get).toHaveBeenCalledWith(grid)
    // employee / item code comes right before the name where both are columns
    for (const [code, name] of [['code_sort', 'staff_sort'], ['hr_number', 'name_ar'], ['item_code', 'item_name']]) {
      if (order.includes(code) && order.includes(name)) expect(order.indexOf(name)).toBe(order.indexOf(code) + 1)
    }
  })

  it.each(CASES)('%s: a saved order is applied (cells follow)', async (grid, ui, probe, order, pinned, step) => {
    saved[grid] = [...order].reverse()
    const { container } = show(ui())
    if (step) await step()
    const want = [...[...order].reverse(), ...pinned]
    await waitFor(() => expect(colsOf(container, probe)).toEqual(want))
    const row = container.querySelector(`th[data-col="${probe}"]`).closest('table').querySelector('tbody tr')
    expect(row.children.length).toBe(want.length)
    expect(container.textContent).toContain('استعادة الترتيب')
  })
})

describe('order items footer', () => {
  it('keeps the total under «الإجمالي» when that column moves', async () => {
    saved['delivery.order.items'] = ['line_total', 'item_code', 'item_name', 'quantity', 'sale_price', 'discount_pct', 'trans_price']
    const { container } = show(<OrderItems orderId={1} />)
    await waitFor(() => expect(colsOf(container, 'line_total')?.[0]).toBe('line_total'))
    const foot = container.querySelector('tfoot tr').children
    expect(foot[0].textContent).toContain('10.00')
    expect(foot[1].getAttribute('colspan')).toBe('6')
    expect(foot[1].textContent).toContain('1 صنف')
  })
})
