import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'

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
    code: 'B2', name: 'لا احتياج', requesters: ['170'], needy: [], need_unrequested: 0,
    from_hq: 0, from_branches: 0, shortage: 0, hq_left: 0, rows: {},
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
    expect(screen.queryByText('لا احتياج')).toBeNull()
  })

  it('renders nothing without a network', () => {
    const { container } = render(<NetworkNeedCard network={null} />)
    expect(container.textContent).toBe('')
  })
})
