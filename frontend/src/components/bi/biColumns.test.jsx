// BI per-field list grids (grid wave 4): default column order and a saved per-user order from the server is
// applied to headers and cells. Month / year / scenario grids stay fixed and are not tested here. API mocked.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

const fx = vi.hoisted(() => ({}))
vi.mock('../../api/client', () => {
  // plain functions (not vi.fn): restoreMocks must not wipe them between tests
  const api = name => new Proxy({}, {
    get: (_t, k) => () => Promise.resolve({ data: fx[name]?.[k] ?? [] }),
  })
  return { biApi: api('biApi'), usersApi: api('usersApi'), branchesApi: api('branchesApi'),
           gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() } }
})
vi.mock('./PlanEditor', () => ({ default: () => null }))

const { gridLayoutApi } = await import('../../api/client')
const { default: AccessTab } = await import('./AccessTab')
const { default: BranchesTab } = await import('./BranchesTab')
const { default: PlansTab } = await import('./PlansTab')
const { default: ReconTab } = await import('./ReconTab')
const { default: TopUpsTab } = await import('./TopUpsTab')
const { default: PlanSweep } = await import('./PlanSweep')
const { default: FacilityPanel } = await import('./FacilityPanel')

function show(ui) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>)
}
function colsOf(container, probe) {
  const th = container.querySelector(`th[data-col="${probe}"]`)
  return th ? [...th.closest('tr').querySelectorAll('th')].map(h => h.getAttribute('data-col')) : null
}
const click = name => async () => fireEvent.click(await screen.findByText(name))

let saved = {}
beforeEach(() => {
  saved = {}
  gridLayoutApi.get.mockImplementation(grid => Promise.resolve({ data: { grid, order: saved[grid] || [] } }))
  gridLayoutApi.put.mockResolvedValue({ data: {} })
  gridLayoutApi.reset.mockResolvedValue({})
  Object.assign(fx, {
    biApi: {
      grants: [{ id: 1, staff_id: 5, staff_name: 'Ali', note: 'n', granted_by: 'owner', granted_at: '2026-12-01' }],
      branchHistory: [{ id: 1, branch: 3, branch_name: 'Main', opened: '2020-01-01', closed: null, source: 'manual' }],
      plans: [{ id: 7, name: 'Budget 2027', kind_label: 'موازنة', base_year: 2026, base_month: 12, horizon_months: 12,
                status: 'draft', status_label: 'مسودة', version: 1 }],
      planMeta: { plan_kinds: [] },
      recon: [{ line: 'net_sales', label: 'المبيعات', system: '10', official: '12', difference: '2', note: '' }],
      topups: [{ id: 1, year: 2026, month: null, line: 'rent', line_label: 'إيجار', amount: '100', rule: 'sales_share', note: '' }],
      lines: [],
      planStressSweep: { metric: 'net_profit', base: '5', rows: [{ key: 'sales_growth_pct', step: '1', down: '4', up: '6', swing: '2' }] },
      facility: { id: 9, lender: 'Bank', code: 'F1', rate_type: 'fixed', rates: [], months: [],
                  schedule: [{ n: 1, date: '2027-01-01', phase: 'repay', opening: '100', principal: '10', interest: '1',
                               payment: '11', closing: '90' }] },
    },
    usersApi: { list: [] },
    branchesApi: { listAll: [] },
  })
})
afterEach(cleanup)

const SWEEP_KEYS = [{ key: 'sales_growth_pct', label: 'نمو المبيعات' }]

// [grid key, render, probe column, default order, after-render step]
const CASES = [
  ['bi.access', () => <AccessTab />, 'granted_by', ['staff_name', 'note', 'granted_by', 'granted_at', 'status', 'actions']],
  ['bi.branches', () => <BranchesTab />, 'opened', ['branch', 'opened', 'closed', 'source']],
  ['bi.plans', () => <PlansTab />, 'base', ['name', 'kind', 'base', 'horizon_months', 'status', 'version']],
  ['bi.recon', () => <ReconTab />, 'difference', ['label', 'system', 'official', 'difference', 'note']],
  ['bi.topups', () => <TopUpsTab />, 'amount', ['year', 'month', 'line', 'amount', 'rule', 'note', 'actions']],
  ['bi.plan.sweep', () => <PlanSweep id={1} keys={SWEEP_KEYS} metrics={['net_profit']} />, 'swing',
    ['key', 'step', 'down', 'up', 'swing'], click('احسب')],
  ['bi.facility.schedule', () => <FacilityPanel id={9} onClose={() => {}} onSavedNew={() => {}} />, 'principal',
    ['n', 'date', 'phase', 'opening', 'principal', 'interest', 'payment', 'closing']],
]

// pinned columns keep their default slot; the rest is reversed
function reversedKeepingLast(order, pinnedLast) {
  return pinnedLast ? [...order.slice(0, -1).reverse(), order[order.length - 1]] : [...order].reverse()
}

describe('BI grids — movable columns', () => {
  it.each(CASES)('%s: default order', async (grid, ui, probe, order, step) => {
    const { container } = show(ui())
    if (step) await step()
    await waitFor(() => expect(colsOf(container, probe)).toEqual(order))
    expect(gridLayoutApi.get).toHaveBeenCalledWith(grid)
  })

  it.each(CASES)('%s: a saved order is applied (cells follow)', async (grid, ui, probe, order, step) => {
    const pinnedLast = order[order.length - 1] === 'actions'
    const want = reversedKeepingLast(order, pinnedLast)
    saved[grid] = want
    const { container } = show(ui())
    if (step) await step()
    await waitFor(() => expect(colsOf(container, probe)).toEqual(want))
    const row = container.querySelector(`th[data-col="${probe}"]`).closest('table').querySelector('tbody tr')
    expect(row.children.length).toBe(order.length)
    expect(container.textContent).toContain('استعادة الترتيب')
  })

  it('bi.recon: cells follow a saved order (difference first)', async () => {
    saved['bi.recon'] = ['difference', 'label', 'system', 'official', 'note']
    const { container } = show(<ReconTab />)
    await waitFor(() => expect(colsOf(container, 'difference')?.[0]).toBe('difference'))
    const cells = container.querySelector('tbody tr').children
    expect(cells[0].textContent).toBe('2')
    expect(cells[1].textContent).toBe('المبيعات')
  })
})
