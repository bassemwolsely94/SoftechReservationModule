// Sales tools / forecast / incentives grids (grid wave 4): default column order (item code before the item
// name where both are columns) and a saved per-user order from the server is applied to headers and cells.
// Pinned columns (tick box, actions) keep their default slot. API mocked.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

const fx = vi.hoisted(() => ({}))
vi.mock('../api/client', () => {
  // plain functions (not vi.fn): restoreMocks must not wipe them between tests; data by method name
  const api = () => new Proxy({}, { get: (_t, k) => () => Promise.resolve({ data: fx[k] ?? {} }) })
  return {
    default: api(), referralApi: api(), refillRemindersApi: api(), counsellingApi: api(), forecastingApi: api(),
    forecastApi: api(), incentivesApi: api(), usersApi: api(), gamificationApi: api(), branchesApi: api(),
    followupsApi: api(), authApi: api(), personalApi: api(),
    migrateLegacyTokens: () => {},
    gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() },
  }
})
vi.mock('../components/DataFreshnessBar', () => ({ default: () => null }))
vi.mock('../components/ItemSearchWidget', () => ({ default: () => null }))
vi.mock('../help/useHelpTab', () => ({ default: () => {} }))
vi.mock('../hooks/useRoles', () => ({ default: () => ({ roles: [], roleLabelT: () => 'دور' }) }))
vi.mock('../hooks/usePermission', () => ({
  usePermission: () => false, usePermissionAny: () => false, usePermissions: () => ({}), default: () => false,
}))
vi.mock('../store/authStore', () => {
  const state = { user: null }
  const useAuthStore = sel => (sel ? sel(state) : state)
  useAuthStore.getState = () => state
  return { default: useAuthStore }
})

const { gridLayoutApi } = await import('../api/client')
const { default: ReferralStatsPage } = await import('./ReferralStatsPage')
const { default: ReferralPage } = await import('./ReferralPage')
const { default: RefillRemindersPage } = await import('./RefillRemindersPage')
const { default: CounsellingPage } = await import('./CounsellingPage')
const { default: ForecastingPage } = await import('./ForecastingPage')
const { default: ForecastScenarioPage } = await import('./ForecastScenarioPage')
const { LeaderboardTable } = await import('./GamificationPage')
const { default: IncentivesPage } = await import('./IncentivesPage')

function show(ui) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>)
}
function colsOf(container, probe) {
  const th = container.querySelector(`th[data-col="${probe}"]`)
  return th ? [...th.closest('tr').querySelectorAll('th')].map(h => h.getAttribute('data-col')) : null
}
const click = text => async () => fireEvent.click(await screen.findByText(text))
const steps = (...fns) => async () => { for (const f of fns) await f() }
// the saved order is the reverse of the movable columns; pinned ones stay at their default index
function reversedWithPinned(order, pinned = []) {
  const free = order.filter(k => !pinned.includes(k)).reverse()
  order.forEach((k, i) => { if (pinned.includes(k)) free.splice(i, 0, k) })
  return free
}
const t = (ar) => ar

let saved = {}
beforeEach(() => {
  saved = {}
  gridLayoutApi.get.mockImplementation(grid => Promise.resolve({ data: { grid, order: saved[grid] || [] } }))
  gridLayoutApi.put.mockResolvedValue({ data: {} })
  gridLayoutApi.reset.mockResolvedValue({})
  for (const k of Object.keys(fx)) delete fx[k]
  Object.assign(fx, {
    // /referral-stats (api.get)
    get: { results: [{ doctor_name: 'د. سامي', doctor_code: 'D1', orders: 2, total_net: 50, patients: 1, last_referral: '2026-12-01' }], summary: {} },
    // /referral
    leads: { results: [{ id: 1, lead_name: 'أحمد', lead_phone: '010***', referrer_name: 'منى', status: 'pending', fraud_score: 0, created_at: '2026-12-01T10:00:00Z' }] },
    // /refill-reminders
    overview: { send_enabled: false, can_run: false, sent: 1, reply_rate: 0, by_choice: {}, by_status: {}, reservations: 0, opt_outs: 0,
                rows: [{ id: 1, customer: 'سعاد', item: 'Panadol', phone: '010***', branch: 'فرع', due_date: '2026-12-20', status: 'sent',
                         status_label: 'أُرسل', reply_label: '', reservation_id: null, sent_at: null }] },
    preview: { to_send: [], skipped: {}, skip_labels: {} },
    // /counselling
    status: { content: true },
    needs: { results: [{ item_id: 1, name: 'Panadol', softech_id: 'C1', sold: 9 }] },
    // /forecasting
    runs: { results: [{ id: 1, started_at: '2026-12-01T10:00:00Z', completed_at: null, items_processed: 3, status: 'completed', triggered_by_name: 'x', error: '' }] },
    // /forecast-scenarios
    list: [], plan: { months: [], metrics: [] }, references: {},
    backtestList: [{ n_months: 12, horizon_accuracy: {}, results: [
      { metric: 'cash', metric_label: 'نقدى', model: 'a', wape: 5, is_winner: true, bias: 1 },
      { metric: 'cash', metric_label: 'نقدى', model: 'b', wape: 7, is_winner: false, bias: 2 }] }],
    profitExclusions: [{ id: 1, item_code: 'C1', item_name: 'Panadol', medicine_type: 'دواء', note: '', active: true }],
    // /incentives
    listPrograms: [],
    suggestItems: { count: 1, items: [{ item_code: 'C1', item_name: 'Panadol', tags: ['near_expiry'], expiry_days: 20, expiry_qty: 3,
                                        monthly_avg: 1, margin_pct: 10, pack_price: 50 }] },
    nearExpiryStock: { items: [{ itemcode: 'C1', item_name: 'Panadol', itemqty: 2, batchno: 'B1', itemexpirydate: '2027-01-01',
                                 days_remaining: 30, expiry_bucket: '0-30', storecode: '1' }],
                       summary_by_store: [], summary_by_bucket: [], total_items: 1, total_batches: 1, total_qty: 2 },
  })
})
afterEach(cleanup)

const BOARD = [{ staff_id: 1, rank: 1, name: 'منى', role: 'pharmacist', branch: 'فرع', level: null, net: 10, lost: 0, streak: 2 }]

// [grid key, render, probe column, default order, pinned keys, after-render step]
const CASES = [
  ['analytics.referral_stats', () => <ReferralStatsPage />, 'orders',
    ['doctor_name', 'doctor_code', 'orders', 'total_net', 'patients', 'last_referral'], []],
  ['loyalty.referral.leads', () => <ReferralPage />, 'status',
    ['lead', 'referrer', 'status', 'fraud', 'created', 'actions'], ['actions']],
  ['followups.refill_reminders.log', () => <RefillRemindersPage />, 'branch',
    ['customer', 'phone', 'branch', 'due_date', 'status_label', 'reply_label', 'reservation_id', 'sent_at'], []],
  ['counselling.needs', () => <CounsellingPage />, 'sold', ['softech_id', 'name', 'sold'], []],
  ['forecasting.runs', () => <ForecastingPage />, 'status',
    ['started_at', 'completed_at', 'items_processed', 'status', 'triggered_by', 'error'], []],
  ['forecast.scenarios.exclusions', () => <ForecastScenarioPage />, 'note',
    ['item_code', 'item_name', 'medicine_type', 'note', 'active'], [], click('🧮 استثناءات معامل الربحية')],
  ['forecast.scenarios.backtest', () => <ForecastScenarioPage />, 'a_wape',
    ['label', 'a_wape', 'b_wape', 'winner', 'bias'], [], click('🏁 دقة النماذج (اختبار رجعي على التاريخ)')],
  ['gamification.leaderboard', () => <LeaderboardTable rows={BOARD} meId={1} t={t} lang="ar" gridKey="gamification.leaderboard" />, 'net',
    ['rank', 'name', 'branch', 'level', 'net', 'lost', 'streak'], []],
  ['incentives.suggestions', () => <IncentivesPage />, 'tags',
    ['sel', 'item_name', 'tags', 'expiry_days', 'expiry_qty', 'monthly_avg', 'margin_pct', 'pack_price'], ['sel'],
    steps(click('🧠 اقتراحات ذكية'), click('تحليل وعرض'))],
  ['incentives.near_expiry.stock', () => <IncentivesPage />, 'itemqty',
    ['itemcode', 'item_name', 'itemqty', 'batchno', 'itemexpirydate', 'days_remaining', 'storecode'], [],
    steps(click('⏰ قريب الصلاحية'), async () => fireEvent.click(document.querySelector('[data-tour="incentives-programs-near-expiry-stock"]')))],
]

const CODE_NAME = [['itemcode', 'item_name'], ['softech_id', 'name'], ['item_code', 'item_name']]

describe('sales tools / forecast / incentives grids — movable columns', () => {
  it.each(CASES)('%s: default order', async (grid, ui, probe, order, _pinned, step) => {
    const { container } = show(ui())
    if (step) await step()
    await waitFor(() => expect(colsOf(container, probe)).toEqual(order))
    expect(gridLayoutApi.get).toHaveBeenCalledWith(grid)
    for (const [code, name] of CODE_NAME) {
      if (order.includes(code) && order.includes(name)) expect(order.indexOf(name)).toBe(order.indexOf(code) + 1)
    }
  })

  it.each(CASES)('%s: a saved order is applied (cells follow)', async (grid, ui, probe, order, pinned, step) => {
    const want = reversedWithPinned(order, pinned)
    saved[grid] = want.filter(k => !pinned.includes(k))
    const { container } = show(ui())
    if (step) await step()
    await waitFor(() => expect(colsOf(container, probe)).toEqual(want))
    const table = container.querySelector(`th[data-col="${probe}"]`).closest('table')
    await waitFor(() => expect(table.querySelector('tbody tr').children.length).toBe(order.length)) // data row, not «loading»
    expect(container.textContent).toContain('استعادة الترتيب')
  })

  it('compact leaderboards (reports, mobile) stay fixed', () => {
    const { container } = show(<LeaderboardTable rows={BOARD} t={t} lang="ar" compact />)
    expect(container.querySelector('th[data-col]')).toBeNull()
    expect(gridLayoutApi.get).not.toHaveBeenCalled()
  })
})

describe('forecast scenario results header (wave-4 minor)', () => {
  it('each header is a sort button the keyboard can reach; it sorts the branch rows', async () => {
    const keep = { list: fx.list, get: fx.get, results: fx.results }
    fx.list = [{ id: 7, name: 'سيناريو ديسمبر', status: 'generated', month: 12, year: 2026, scope_type: 'branch', model: 'a' }]
    fx.get = { id: 7, name: 'سيناريو ديسمبر', status: 'generated', month: 12, year: 2026, scope_type: 'branch', model: 'a',
               incentive_threshold: 1, benchmark_growth: 0, inflation: 0 }
    fx.results = [
      { metric: 'cash', metric_label: 'نقدى', scope_key: 'b1', scope_label: 'فرع ب', base_value: 10, target_value: 10 },
      { metric: 'cash', metric_label: 'نقدى', scope_key: 'b2', scope_label: 'فرع أ', base_value: 30, target_value: 30 },
      { metric: 'cash', metric_label: 'نقدى', scope_key: 'chain', scope_label: '', base_value: 40, target_value: 40 }]
    try {
      const { container } = show(<ForecastScenarioPage />)
      fireEvent.click(await screen.findByText('سيناريو ديسمبر'))
      const th = await waitFor(() => {
        const el = container.querySelector('th[data-col="base_value"]')
        expect(el).not.toBeNull()
        return el
      })
      const btn = th.querySelector('button')
      expect(btn).not.toBeNull() // a real button: Tab reaches it, Enter / Space sort
      const firstBranch = () => th.closest('table').querySelector('tbody tr td[data-col], tbody tr').textContent
      fireEvent.click(btn)
      await waitFor(() => expect(th.getAttribute('aria-sort')).toBe('descending'))
      expect(firstBranch()).toContain('فرع أ')
      fireEvent.click(btn)
      await waitFor(() => expect(th.getAttribute('aria-sort')).toBe('ascending'))
      expect(firstBranch()).toContain('فرع ب')
    } finally { Object.assign(fx, keep) }
  })
})
