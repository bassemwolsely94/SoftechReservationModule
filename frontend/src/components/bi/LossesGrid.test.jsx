import { render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { biApi } from '../../api/client'
import LossesGrid from './LossesGrid'

vi.mock('../../api/client', () => ({ biApi: { losses: vi.fn() } }))

const months = Array.from({ length: 12 }, (_, i) => i + 1)
const only = (m, v) => months.map(x => (x === m ? v : null))
const base = { year: 2026, months, rows: [], shown_months: [], book_months: [], company_level_branch: false,
  expired_on_books: null, expired_month: null, through: null }

const show = (data, props = {}) => {
  biApi.losses.mockResolvedValue({ data: { ...base, ...data } })
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <LossesGrid year={2026} branch="" {...props} />
    </QueryClientProvider>)
}

describe('LossesGrid', () => {
  beforeEach(() => vi.clearAllMocks())

  it('shows the server figures, the expired balance and the closed months', async () => {
    show({
      rows: [{ code: 'gross_profit_after_losses', label: 'إجمالي الربح بعد الخسائر', is_total: true, values: only(10, '700.00'), total: '700.00' }],
      shown_months: [10], book_months: [9], expired_on_books: '1234.00', expired_month: 10, through: '2026-10-31',
    })
    expect(await screen.findByText('إجمالي الربح بعد الخسائر')).toBeTruthy()
    expect(screen.getAllByText('700')).toHaveLength(2)
    expect(screen.getByText(/1,234/)).toBeTruthy()
    expect(screen.getByText(/أشهر مقفلة من الدفاتر \(سبتمبر\)/)).toBeTruthy()
  })

  it('explains why head office has no figures of its own', async () => {
    show({ company_level_branch: true }, { branch: '6' })
    expect(await screen.findByText(/على مستوى الشركة/)).toBeTruthy()
    expect(biApi.losses).toHaveBeenCalledWith({ year: 2026, branch: '6' })
  })
})
