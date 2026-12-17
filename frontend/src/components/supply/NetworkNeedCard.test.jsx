import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render as rtlRender, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

// the item grid keeps a per-user column order (useColumnOrder → react-query + gridLayoutApi)
vi.mock('../../api/client', async (importOriginal) => ({
  ...(await importOriginal()),
  gridLayoutApi: { get: () => Promise.resolve({ data: { order: [] } }), put: () => Promise.resolve({}), reset: () => Promise.resolve({}) },
}))
const render = (ui) => rtlRender(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>)

vi.mock('../../hooks/useBranchLabels', () => {
  const bl = (c) => `${c} · فرع`
  bl.nameOf = () => 'فرع'
  return { default: () => bl }
})
import NetworkNeedCard from './NetworkNeedCard'

const network = {
  totals: { need_unrequested: 14, shortage: 6, hq_left: 3, from_hq: 5, from_branches: 3 },
  items: [{
    code: 'A1', name: 'بنادول', requesters: ['170'], needy: ['130'], need_unrequested: 14,
    from_hq: 5, from_branches: 3, shortage: 6, hq_left: 3,
    rows: { 130: { role: 'needy', need: 14, plan: 14, from_branches: 3, from_hq: 5, shortage: 6, cover: 0.2 } },
  }, {
    code: 'C3', name: 'فولتارين', requesters: ['160'], needy: ['140', '150'], need_unrequested: 9,
    from_hq: 0, from_branches: 4, shortage: 0, hq_left: 0,
    rows: {
      140: { role: 'needy', need: 5, plan: 5, from_branches: 4, from_hq: 0, shortage: 1, cover: 0.31 },
      150: { role: 'needy', need: 4, plan: 4, from_branches: 0, from_hq: 0, shortage: 4, cover: 0.5 },
    },
  }],
}

describe('NetworkNeedCard', () => {
  afterEach(cleanup)

  it('renders the totals, the preview note and one item row', () => {
    render(<NetworkNeedCard network={network} />)
    expect(screen.getByText('للمعاينة — لا يُرسل شيء')).toBeTruthy()
    expect(screen.getByText('إجمالي الشراء (الشبكة) — قبل خصم أوامر الشراء المفتوحة')).toBeTruthy()
    expect(screen.getByText('متبقي بالرئيسي')).toBeTruthy()
    expect(screen.getByText('بنادول')).toBeTruthy()
    expect(screen.getByText(/130 · فرع/)).toBeTruthy()
  })

  it('shows every item the backend sends (it sends only items with unrequested need)', () => {
    render(<NetworkNeedCard network={network} />)
    expect(screen.getByText('فولتارين')).toBeTruthy()
    expect(screen.getByText(/140 · فرع/)).toBeTruthy()
    expect(screen.getByText(/150 · فرع/)).toBeTruthy()
  })

  it('says so when no branch that did not ask is short', () => {
    render(<NetworkNeedCard network={{ totals: network.totals, items: [] }} />)
    expect(screen.getByText('لا يوجد احتياج غير مطلوب.')).toBeTruthy()
    expect(screen.getByText('متبقي بالرئيسي')).toBeTruthy()
  })

  it('renders nothing without a network', () => {
    const { container } = render(<NetworkNeedCard network={null} />)
    expect(container.textContent).toBe('')
  })

  describe('create proposals button', () => {
    const BTN = 'إنشاء مقترحات للفروع المحتاجة'
    const wrap = (ui) => render(<MemoryRouter>{ui}</MemoryRouter>)

    it('is hidden when nothing is unrequested, when canCreate is false or without onCreate', () => {
      const none = { ...network, totals: { ...network.totals, need_unrequested: 0 } }
      wrap(<NetworkNeedCard network={none} canCreate onCreate={vi.fn()} />)
      expect(screen.queryByText(BTN)).toBeNull()
      cleanup()
      wrap(<NetworkNeedCard network={network} canCreate={false} onCreate={vi.fn()} />)
      expect(screen.queryByText(BTN)).toBeNull()
      cleanup()
      wrap(<NetworkNeedCard network={network} canCreate />)
      expect(screen.queryByText(BTN)).toBeNull()
    })

    it('calls onCreate on click and lists what was made and what was skipped', async () => {
      const onCreate = vi.fn().mockResolvedValue({
        isr: [{ branch: '130', id: 71, line_count: 3, qty: 14 }],
        transfers: [{ donor: '140', branch: '130', id: 9, request_number: 'TR-9', line_count: 1, qty: 3 }],
        skipped: [
          { branch: '150', donor: null, code: 'A1', name: 'بنادول', reason: 'exists', detail: 'مقترح بالفعل' },
          { branch: '150', donor: '140', code: 'C3', name: 'فولتارين', reason: 'exists', detail: 'مقترح بالفعل' },
          { branch: '160', donor: '140', code: 'C3', name: 'فولتارين', reason: 'route_busy', detail: 'المسار مشغول' },
        ],
      })
      wrap(<NetworkNeedCard network={network} canCreate onCreate={onCreate} />)
      fireEvent.click(screen.getByText(BTN))
      await waitFor(() => expect(onCreate).toHaveBeenCalledTimes(1))
      expect(await screen.findByText(/#71/)).toBeTruthy()
      const link = screen.getByText(/TR-9/).closest('a')
      expect(link.getAttribute('href')).toBe('/transfers/9')
      // ISR proposal number links to the ISR tab
      expect(screen.getByText('#71').closest('a').getAttribute('href')).toBe('/?tab=isr')
      // skipped list is collapsed, grouped by (reason, branch) with a count, and shows code + name
      const details = screen.getByText(/تم تخطي/).closest('details')
      expect(details.open).toBe(false)
      expect(screen.getAllByText(/مقترح بالفعل/)).toHaveLength(1)
      expect(screen.getByText(/مقترح بالفعل \(2 صنف\)/).textContent).toMatch(/A1 بنادول، C3 فولتارين/)
      expect(screen.getByText(/المسار مشغول \(1 صنف\)/)).toBeTruthy()
    })

    it('shows the backend error inline', async () => {
      const onCreate = vi.fn().mockRejectedValue({ response: { data: { detail: 'غير مصرح لك بإنشاء مقترحات التحويل.' } } })
      wrap(<NetworkNeedCard network={network} canCreate onCreate={onCreate} />)
      fireEvent.click(screen.getByText(BTN))
      expect(await screen.findByText('غير مصرح لك بإنشاء مقترحات التحويل.')).toBeTruthy()
    })
  })
})
