// Call-center + CRM + reservations grids (grid wave 3): default column order and a saved per-user
// order from the server applied to headers and cells. API mocked.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

const fx = vi.hoisted(() => ({}))
vi.mock('../api/client', () => {
  // plain functions (not vi.fn): restoreMocks must not wipe them between tests
  const api = name => new Proxy({}, {
    get: (_t, k) => (k === 'cases' ? api(`${name}.cases`) : () => Promise.resolve({ data: fx[name]?.[k] ?? [] })),
  })
  const names = ['picAnalyticsApi', 'callCenterApi', 'customersApi', 'reservationsApi', 'branchesApi', 'auditApi',
                 'pbxApi']
  return { ...Object.fromEntries(names.map(n => [n, api(n)])), refreshSession: () => Promise.resolve(),
           gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() } }
})
vi.mock('../store/authStore', () => {
  const state = { user: { id: 1, role: 'admin', is_staff: true } }
  const useAuthStore = sel => (typeof sel === 'function' ? sel(state) : state)
  useAuthStore.getState = () => state
  return { default: useAuthStore }
})
vi.mock('../components/DataFreshnessBar', () => ({ default: () => null }))
vi.mock('../components/Layout', () => ({ NAV_GROUPS: [] }))
vi.mock('../components/pbx/PbxConfigTab', () => ({ default: () => null, PbxStatusBadge: () => null }))
vi.mock('../hooks/usePermission', () => ({ usePermission: () => true, usePermissionAny: () => true, default: () => true }))
vi.mock('../help/useHelpTab', () => ({ default: () => {} }))

class FakeSocket { close() {} send() {} }
vi.stubGlobal('WebSocket', FakeSocket)

const { gridLayoutApi } = await import('../api/client')
const { default: GroupTable } = await import('../components/pic-analytics/GroupTable')
const { default: PicTable } = await import('../components/pic-analytics/PicTable')
const { default: CallCenterTab } = await import('../components/pic-analytics/CallCenterTab')
const { default: RetentionPanel } = await import('../components/pic-analytics/RetentionPanel')
const { default: MissedTab } = await import('../components/pic-analytics/MissedTab')
const { default: NumbersTab } = await import('../components/pic-analytics/NumbersTab')
const { default: CallCenterAnalyticsPage } = await import('./CallCenterAnalyticsPage')
const { default: CustomersPage } = await import('./CustomersPage')
const { default: PbxLivePage } = await import('./PbxLivePage')
const { default: ReservationsPage } = await import('./ReservationsPage')
const { default: ReservationsAnalyticsPage } = await import('./ReservationsAnalyticsPage')
const { default: ScreenUsageTab } = await import('../components/ScreenUsageTab')

function show(ui) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>)
}
function colsOf(container, probe) {
  const th = container.querySelector(`th[data-col="${probe}"]`)
  return th ? [...th.closest('tr').querySelectorAll('th')].map(h => h.getAttribute('data-col')) : null
}
const click = text => async () => fireEvent.click(await screen.findByText(text))

const params = { date_from: '2026-12-01', date_to: '2026-12-15' }
const group = { rows: [{ key: 1, label: 'فرع 1', distinct_pics: 3, net: 100 }], total: { label: 'الإجمالي', net: 100 } }
const pics = { count: 1, rows: [{ pic: 'P1', name: 'عميل', phone: '010****12', net: 10 }] }
const reservation = { id: 9, customer_name: 'عميل', customer_phone: '010****12', item_name: 'BRUFEN', item_softech_id: 'C1',
                      branch_name: 'فرع', status: 'pending', priority: 'normal', created_at: '2026-12-01T10:00:00Z' }

let saved = {}
beforeEach(() => {
  saved = {}
  gridLayoutApi.get.mockImplementation(grid => Promise.resolve({ data: { grid, order: saved[grid] || [] } }))
  gridLayoutApi.put.mockResolvedValue({ data: {} })
  gridLayoutApi.reset.mockResolvedValue({})
  Object.assign(fx, {
    picAnalyticsApi: {
      missed: { thresholds: { purchase_days: 7 } },
      missedRows: { count: 1, rows: [{ call_id: 1, call_at: '2026-12-01T10:00:00Z', customer_number: '010****12' }] },
      unanswered: { rows: [{ agent_ext: '101', staff_name: 'أ', attempts: 3 }] },
      numbers: { count: 1, rows: [{ number_id: 5, number: '010****34', kind: 'mobile' }] },
      conversions: { rows: [{ pic: 'P2', customer_name: 'ب', number: '010****56' }],
                     by_agent: [{ agent_ext: '101', label: 'أ', became_pic: 1 }], by_branch: [] },
      labels: { count: 1, rows: [{ label_id: 3, number: '010****78', label: 'staff' }] },
    },
    callCenterApi: {
      list: { results: [{ id: 1, caller_name: 'متصل', phone_number: '010****12', status: 'answered', purpose: 'inquiry' }] },
      dashboard: {},
    },
    'callCenterApi.cases': { list: { results: [{ id: 2, case_number: 'CS-1', customer_name: 'ع', status: 'open', priority: 'high' }] } },
    customersApi: { list: { count: 1, results: [{ id: 4, name: 'عميل', phone: '010****12', softech_id: 'S1' }] } },
    pbxApi: { sessions: [{ id: 1, unique_id: 'abcdef123456', caller_number: '010****12', state: 'ended' }], live: [] },
    reservationsApi: { list: { count: 1, results: [reservation] },
                       analytics: { by_channel: [{ channel: 'pickup', total: 4, fulfilled: 2, rate: 50 }] } },
    branchesApi: { list: [] },
    auditApi: { usage: { rows: [{ route: '/pos', visits: 4, users: 2 }] } },
  })
})
afterEach(cleanup)

// [grid key, render, probe column, default order, after-render step]
const CASES = [
  ['pic.groups.branches', () => <GroupTable data={group} firstLabel="الفرع" />, 'net',
    ['label', 'distinct_pics', 'new', 'returning', 'reactivated', 'visits', 'net', 'basket_net', 'units_per_visit', 'lines_per_visit']],
  ['pic.pics', () => <PicTable data={pics} order="" onOrder={() => {}} page={1} onPage={() => {}} branchName={() => ''} />, 'net',
    ['name', 'last_branch', 'segment', 'net', 'visits', 'invoices', 'units', 'basket_net', 'categories', 'channels',
     'first_purchase', 'last_purchase', 'days_since_last', 'abc', 'overdue', 'calls_in', 'calls_out', 'missed', 'last_call',
     'avg_days_between_calls', 'talk_time', 'call_to_purchase']],
  ['pic.call_center', () => <CallCenterTab data={{ rows: [{ agent_ext: '101', staff_name: 'أ' }] }} />, 'calls_in',
    ['name', 'agent_ext', 'calls_in', 'calls_out', 'answered', 'talk_seconds', 'pics_reached', 'call_to_purchase_pct',
     'call_to_purchase_same_day_pct', 'new_pics_sold', 'unanswered_out', 'avg_attempts_to_reach', 'not_reached']],
  ['pic.overdue', () => <RetentionPanel data={{}} overdue={{ count: 1, rows: [{ pic: 'P1', name: 'ع', phone: '010****12' }] }}
                                       overduePage={1} onOverduePage={() => {}} />, 'days_overdue',
    ['name', 'last_visit', 'cycle_days', 'days_overdue', 'lifetime_net']],
  ['pic.missed', () => <MissedTab params={params} ready />, 'segment',
    ['call_at', 'number', 'customer_name', 'segment', 'lifetime_net', 'last_purchase', 'bought', 'returned_at', 'action']],
  ['pic.unanswered', () => <MissedTab params={params} ready />, 'attempts',
    ['name', 'attempts', 'unanswered', 'reached_numbers', 'not_reached', 'avg_attempts_to_reach']],
  ['pic.numbers', () => <NumbersTab params={params} ready />, 'kind',
    ['number', 'kind', 'calls_in', 'calls_out', 'answered', 'missed', 'first_call', 'last_call', 'last_agent', 'talk_seconds', 'action']],
  ['pic.numbers.conversions', () => <NumbersTab params={params} ready />, 'bought',
    ['name', 'number', 'first_call', 'created_at', 'bought']],
  ['pic.numbers.labelled', () => <NumbersTab params={params} ready />, 'created_by',
    ['number', 'label', 'note', 'created_by', 'created_at', 'action']],
  ['callcenter.calls', () => <CallCenterAnalyticsPage />, 'caller_name',
    ['caller_name', 'called_at', 'purpose', 'status', 'duration_seconds', 'handled_by_name_key', 'ai_sentiment', 'quality_score', 'score'],
    click('📞 سجل المكالمات')],
  ['callcenter.cases', () => <CallCenterAnalyticsPage />, 'case_number',
    ['case_number', 'customer__name', 'title', 'category', 'priority_rank', 'status', 'assigned_to_name_key', 'created_at'],
    click('📋 لوحة الحالات')],
  ['customers.list', () => <CustomersPage />, 'phone',
    ['name', 'phone', 'segment', 'churn_score', 'last_visit_date', 'preferred_branch__name_ar']],
  ['pbx.recent_calls', () => <PbxLivePage />, 'caller_number',
    ['id6', 'caller_number', 'customer_name', 'queue_name', 'agent_name', 'state', 'wait_seconds', 'talk_seconds', 'started_at']],
  ['reservations.list', () => <ReservationsPage />, 'item_sort',
    ['select', 'id', 'customer_sort', 'item_sort', 'branch__name', 'status_rank', 'priority_rank', 'follow_up_date', 'created_at']],
  ['reservations.analytics.channels', () => <ReservationsAnalyticsPage />, 'fulfilled', ['name', 'total', 'fulfilled', 'rate']],
  ['admin.screen_usage.screens', () => <ScreenUsageTab />, 'visits', ['route', 'visits', 'users']],
]

// pinned columns (checkbox, actions) never move: a saved order moves the rest around them
const PINNED = new Set(['select', 'action', 'score'])
const reversed = order => {
  const free = order.filter(k => !PINNED.has(k)).reverse()
  return order.map(k => (PINNED.has(k) ? k : free.shift()))
}

describe('call-center / CRM / reservations grids — movable columns', () => {
  it.each(CASES)('%s: default order', async (grid, ui, probe, order, step) => {
    const { container } = show(ui())
    if (step) await step()
    await waitFor(() => expect(colsOf(container, probe)).toEqual(order))
    expect(gridLayoutApi.get).toHaveBeenCalledWith(grid)
  })

  it.each(CASES)('%s: a saved order is applied (cells follow)', async (grid, ui, probe, order, step) => {
    saved[grid] = reversed(order)
    const { container } = show(ui())
    if (step) await step()
    await waitFor(() => expect(colsOf(container, probe)).toEqual(reversed(order)))
    const row = container.querySelector(`th[data-col="${probe}"]`).closest('table').querySelector('tbody tr')
    expect(row.children.length).toBe(order.length)
    expect(container.textContent).toContain('استعادة الترتيب')
  })

  it('the masked phone text is shown as the server sent it', async () => {
    saved['customers.list'] = reversed(CASES.find(c => c[0] === 'customers.list')[3])
    show(<CustomersPage />)
    expect(await screen.findAllByText('010****12')).not.toHaveLength(0)
  })
})
