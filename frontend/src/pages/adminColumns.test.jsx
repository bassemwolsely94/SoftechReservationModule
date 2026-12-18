// Admin / system grids (grid wave 4): the default column order, and a saved per-user order from the
// server applied to headers and cells. API mocked.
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
  const names = ['approvalsApi', 'auditApi', 'accessApi', 'branchesApi', 'usersApi', 'authApi', 'phoneAlertsApi',
                 'tasksApi', 'syncApi', 'personalApi', 'dataHealthApi', 'crewsApi']
  return { ...Object.fromEntries(names.map(n => [n, api(n)])),
           gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() } }
})
vi.mock('../store/authStore', () => {
  const state = { user: { id: 1, role: 'admin', username: 'admin' } }
  const useAuthStore = sel => (typeof sel === 'function' ? sel(state) : state)
  useAuthStore.getState = () => state
  return { default: useAuthStore }
})
vi.mock('../help/useHelpTab', () => ({ default: () => {} }))
vi.mock('../help/FirstDay', () => ({ default: () => null }))
vi.mock('../help/WhatsNewCard', () => ({ default: () => null }))
vi.mock('../components/GamificationCard', () => ({ default: () => null }))
vi.mock('../hooks/usePermission', () => ({
  usePermission: () => true, usePermissionAny: () => true, useModuleAction: () => true, default: () => true,
}))

const { gridLayoutApi } = await import('../api/client')
const { default: ApprovalsPage } = await import('./ApprovalsPage')
const { default: AuditPage } = await import('./AuditPage')
const { default: DevicesPage } = await import('./DevicesPage')
const { default: ErpPermissionsPage } = await import('./ErpPermissionsPage')
const { default: PhoneAlertsPage } = await import('./PhoneAlertsPage')
const { default: TrustedNetworksPage } = await import('./TrustedNetworksPage')
const { default: UserManagementPage } = await import('./UserManagementPage')
const { default: UsersPage } = await import('./UsersPage')
const { default: TaskSchedulesPage } = await import('./TaskSchedulesPage')
const { default: TasksPage } = await import('./TasksPage')
const { default: SyncPage } = await import('./SyncPage')
const { default: MyDashboardPage } = await import('./MyDashboardPage')
const { default: ProblemsTab } = await import('./dataHealth/ProblemsTab')
const { default: HeldFilesTab } = await import('./dataHealth/HeldFilesTab')
const { default: RulesTab } = await import('./dataHealth/RulesTab')
const { default: GrowthTab } = await import('./dataHealth/GrowthTab')
const { default: CrewList } = await import('./crews/CrewList')
const { default: CrewMembers } = await import('./crews/CrewMembers')
const { default: CrewHistory } = await import('./crews/CrewHistory')

function show(ui) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>)
}
function colsOf(container, probe) {
  const th = container.querySelector(`th[data-col="${probe}"]`)
  return th ? [...th.closest('tr').querySelectorAll('th')].map(h => h.getAttribute('data-col')) : null
}
const click = text => async () => fireEvent.click(await screen.findByText(text))
const AT = '2026-12-01T10:00:00Z'

const growth = {
  isLoading: false, isError: false,
  data: { as_of: AT, current: {}, measures: { removed: [{ rule_key: 'r', label_ar: 'قاعدة', count: 1, bytes: 10 }] },
          tables: [{ table: 't1', total_bytes: 10, growth_bytes: 1, row_estimate: 5, classified: true, rule_label_ar: 'x' }],
          types: [{ key: 'img', label_ar: 'صور', bytes: 1, files: 1 }], folders: [{ folder: 'f', bytes: 1, files: 1 }] },
}
const crewQuery = { isLoading: false, data: [{ id: 1, name: 'طاقم', type_label: 'وظيفي', member_count: 2, last_change: AT }] }

let saved = {}
beforeEach(() => {
  saved = {}
  gridLayoutApi.get.mockImplementation(grid => Promise.resolve({ data: { grid, order: saved[grid] || [] } }))
  gridLayoutApi.put.mockResolvedValue({ data: {} })
  gridLayoutApi.reset.mockResolvedValue({})
  Object.assign(fx, {
    approvalsApi: { pending: [{ id: 1, title: 'طلب', status: 'pending', workflow_name: 'إجازة', requested_at: AT }] },
    auditApi: {
      flagSummary: {},
      logs: { results: [{ id: 1, action: 'user_login', action_label: 'دخول', model_name: 'User', object_id: 2, created_at: AT }] },
    },
    accessApi: {
      whoami: {},
      devices: [{ id: 1, name: 'PC-1', kind: 'pc', status: 'pending', status_label: 'بانتظار', users: [] }],
      networks: [{ id: 1, name: 'فرع', cidr: '10.0.0.0/24', kind: 'branch_lan', is_active: true, notes: '' }],
    },
    usersApi: {
      erpMap: [], erpGroups: [], erpSystems: [{ system: 'IM', screens: 3, sample: 'x' }],
      list: { results: [{ id: 1, full_name: 'أحمد', username: 'ahmed', role: 'admin', is_active: true }], count: 1, roles: [] },
    },
    phoneAlertsApi: {
      owners: [{ id: 1, kind_label: 'توفير', staff_name: 'س', is_escalation: false, active: true }],
      log: { results: [{ id: 1, event_label: 'حدث', phone: '010', status: 'sent', created_at: AT, reminders_sent: 0 }] },
    },
    tasksApi: {
      listSchedules: [{ id: 1, name: 'جدول', frequency: 'daily', is_active: true, generated_count: 1 }],
      list: [{ id: 1, task_number: 'T-1', title: 'مهمة', status: 'open', priority: 'normal', task_type: 'general' }],
    },
    syncApi: {
      status: {}, logs: [], branchHealth: {}, schedulerStatus: {}, slowRequests: { days: 14, endpoints: [] },
      deltaShadow: { streams: [], recent: [], full_checks: [] }, softechLoad: { totals: {} },
      writerSwitches: { writer_instance: false, flags: [{ flag: 'F', protects: 'p', value: true, effective: false }] },
    },
    personalApi: {
      widgets: { results: [{ id: 1, widget_type: 'my_analytics', size: 'md', config: {} }] },
      identities: { results: [] }, capabilities: {}, catalog: { results: [] }, pendingIdentities: { results: [] },
      widgetData: { data: { channels: [], top_items: [{ name: 'BRUFEN', softech_id: '11', qty: 2, value: 10 }] } },
    },
    dataHealthApi: {
      problems: { as_of: AT, problems: [{ key: 'p', label_ar: 'مشكلة', count: 2, change: 1, owner_role_ar: 'مدير' }] },
      held: { total: 1, rows: [{ id: 1, rule_label_ar: 'قاعدة', size: 10, moved_at: AT, purge_after: AT }] },
      rules: { rules: [{ key: 'r', label_ar: 'قاعدة', kind: 'rows', mode: 'off', keep_days: 30 }] },
    },
    crewsApi: {
      members: [{ key: 'k1', name: 'عضو', source: 'rule' }],
      history: { spans: [{ key: 'k1', name: 'عضو', from: '2026-01-01', to: '2026-02-01' }],
                 changes: [{ at: AT, user_name: 'admin', action_label: 'إضافة' }] },
    },
  })
})
afterEach(cleanup)

// [grid key, render, probe column, default order, after-render step]
const CASES = [
  ['hr.approvals', () => <ApprovalsPage />, 'title', ['sel', 'title', 'workflow', 'by', 'status', 'date', 'actions']],
  ['admin.audit.logs', () => <AuditPage />, 'action',
    ['icon', 'action', 'user_name', 'model_name', 'created_at', 'expand'], click('📋 سجل الإجراءات')],
  ['admin.devices', () => <DevicesPage />, 'kind',
    ['sel', 'name', 'kind', 'branch', 'users', 'network', 'first_seen', 'last_seen', 'actions']],
  ['admin.erp_permissions.systems', () => <ErpPermissionsPage />, 'screens', ['system', 'screens', 'sample', 'mapped'],
    click('أنظمة Softech')],
  ['phone_alerts.owners', () => <PhoneAlertsPage />, 'staff_name',
    ['kind_label', 'staff_name', 'is_escalation', 'active', 'actions'], click('👥 المسؤولون')],
  ['phone_alerts.log', () => <PhoneAlertsPage />, 'phone',
    ['created_at', 'event_label', 'source_text', 'recipient_name', 'phone', 'status', 'reminders_sent'], click('📜 السجل')],
  ['admin.trusted_networks', () => <TrustedNetworksPage />, 'cidr',
    ['name', 'cidr', 'kind', 'branch', 'is_active', 'notes', 'actions']],
  ['admin.users', () => <UserManagementPage />, 'role', ['user', 'role', 'branch', 'softech', 'status', 'actions']],
  ['admin.staff', () => <UsersPage />, 'erp', ['user', 'erp', 'role', 'branch', 'status', 'pages', 'actions']],
  ['tasks.schedules', () => <TaskSchedulesPage />, 'frequency',
    ['name', 'frequency', 'branch', 'assign_to', 'generated_count', 'last_run_at', 'is_active', 'actions']],
  ['tasks.list', () => <TasksPage />, 'title',
    ['task_number', 'title', 'status', 'priority', 'task_type', 'branch', 'assigned_to', 'due_date']],
  ['sync.writer_switches', () => <SyncPage />, 'protects', ['flag', 'protects', 'value', 'effective']],
  ['me.analytics.top_items', () => <MyDashboardPage />, 'qty', ['name', 'qty', 'value']],
  ['data_health.problems', () => <ProblemsTab />, 'count', ['label_ar', 'count', 'change', 'owner_role_ar', 'note', 'link']],
  ['data_health.held', () => <HeldFilesTab />, 'size',
    ['thumb', 'rule_label_ar', 'record_type_ar', 'size', 'moved_at', 'purge_after', 'deleted_by', 'state', 'restore']],
  ['data_health.rules', () => <RulesTab />, 'mode', ['label_ar', 'kind', 'mode', 'keep_days', 'last_real_at', 'last_preview_count']],
  ['data_health.tables', () => <GrowthTab query={growth} />, 'total_bytes',
    ['table', 'total_bytes', 'growth_bytes', 'empty_bytes', 'row_estimate', 'rule_label_ar']],
  ['crews.list', () => <CrewList query={crewQuery} archived={false} onSelect={() => {}} onArchived={() => {}} />, 'type_label',
    ['name', 'type_label', 'member_count', 'last_change']],
  ['crews.members', () => <CrewMembers crewId={1} />, 'hr_number',
    ['name', 'hr_number', 'job_title', 'branch_label', 'codes', 'exts', 'source']],
  ['crews.history.changes', () => <CrewHistory crewId={1} />, 'user_name', ['at', 'user_name', 'action_label', 'diff']],
]

// pinned columns (checkbox, icons, actions) never move: a saved order moves the rest around them
const PINNED = new Set(['sel', 'icon', 'expand', 'actions', 'link', 'thumb', 'restore'])
const reversed = order => {
  const free = order.filter(k => !PINNED.has(k)).reverse()
  return order.map(k => (PINNED.has(k) ? k : free.shift()))
}

describe('admin / system grids — movable columns', () => {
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
})
