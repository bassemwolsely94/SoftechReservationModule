import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

vi.mock('../api/client', () => ({
  gridLayoutApi: { get: vi.fn(), put: vi.fn(() => Promise.resolve({})), reset: vi.fn(() => Promise.resolve({})) },
}))
const { gridLayoutApi } = await import('../api/client')
const { default: DataTable } = await import('./DataTable')

const COLS = [
  { key: 'code', label: 'كود', width: 90 },
  { key: 'name', label: 'الصنف', width: 260 },
  { key: 'qty', label: 'كمية', type: 'number', width: 80 },
]
const ROWS = [{ code: 'A1', name: 'بانادول', qty: 3 }]
const heads = () => screen.getAllByRole('columnheader').map(h => h.textContent.replace(/[↕↑↓⋮]/g, '').trim())
const wrap = ui => render(<QueryClientProvider client={new QueryClient()}>{ui}</QueryClientProvider>)

afterEach(() => { cleanup(); vi.clearAllMocks() })

describe('DataTable movable columns', () => {
  it('without gridKey it renders as before, with no query provider needed', () => {
    render(<DataTable columns={COLS} rows={ROWS} />)
    expect(heads()).toEqual(['كود', 'الصنف', 'كمية'])
    expect(gridLayoutApi.get).not.toHaveBeenCalled()
  })

  it('with gridKey a saved order moves headers and cells together, widths follow the column', async () => {
    gridLayoutApi.get.mockResolvedValue({ data: { grid: 't.dt', order: ['qty', 'code', 'name'] } })
    wrap(<DataTable gridKey="t.dt" columns={COLS} rows={ROWS} />)
    await waitFor(() => expect(heads()).toEqual(['كمية', 'كود', 'الصنف']))
    const cells = screen.getAllByRole('cell').map(c => c.textContent)
    expect(cells).toEqual(['3', 'A1', 'بانادول'])
    expect(screen.getByText('الصنف').closest('th').style.width).toBe('260px')
    expect(screen.getByText('استعادة الترتيب')).toBeTruthy()
  })

  it('default order adds no wrapper above the table (no extra gap in space-y parents)', async () => {
    gridLayoutApi.get.mockResolvedValue({ data: { grid: 't.dt3', order: [] } })
    const { container } = wrap(<DataTable gridKey="t.dt3" columns={COLS} rows={ROWS} />)
    await waitFor(() => expect(gridLayoutApi.get).toHaveBeenCalled())
    expect(container.firstElementChild.className).toContain('overflow-x-auto')
  })

  it('Alt+ArrowLeft on a header moves it one step toward the end', async () => {
    gridLayoutApi.get.mockResolvedValue({ data: { grid: 't.dt2', order: [] } })
    wrap(<DataTable gridKey="t.dt2" columns={COLS} rows={ROWS} />)
    const th = screen.getByText('كود').closest('th')
    expect(th.tabIndex).toBe(0)
    fireEvent.keyDown(th, { key: 'ArrowLeft', altKey: true })
    await waitFor(() => expect(heads()).toEqual(['الصنف', 'كود', 'كمية']))
  })
})
