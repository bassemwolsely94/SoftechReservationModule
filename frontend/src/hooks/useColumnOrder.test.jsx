// Per-user column order: load once, drag / Alt+arrow to move, one debounced PUT, reset = DELETE.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

vi.mock('../api/client', () => ({
  gridLayoutApi: { get: vi.fn(), put: vi.fn(), reset: vi.fn() },
}))
const { gridLayoutApi } = await import('../api/client')
const { default: useColumnOrder } = await import('./useColumnOrder')
const { default: SortTh } = await import('../components/SortTh')
const { default: ColumnOrderReset } = await import('../components/ColumnOrderReset')

const COLS = [{ key: 'code' }, { key: 'name' }, { key: 'stock' }, { key: 'gap' }]
const keys = r => r.current.ordered.map(c => c.key)

function wrapper({ children }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return <QueryClientProvider client={qc}>{children}</QueryClientProvider>
}

function dragEvent(type) {
  const data = {}
  return { type, preventDefault: vi.fn(), stopPropagation: vi.fn(),
           dataTransfer: { setData: (k, v) => { data[k] = v }, getData: k => data[k], effectAllowed: '', dropEffect: '' } }
}

beforeEach(() => {
  vi.clearAllMocks()
  gridLayoutApi.get.mockResolvedValue({ data: { grid: 'test.grid', order: [] } })
  gridLayoutApi.put.mockResolvedValue({ data: {} })
  gridLayoutApi.reset.mockResolvedValue({})
})
afterEach(() => { cleanup(); vi.useRealTimers() })

describe('useColumnOrder', () => {
  it('default order when nothing is saved', async () => {
    const { result } = renderHook(() => useColumnOrder('test.grid', COLS), { wrapper })
    await waitFor(() => expect(gridLayoutApi.get).toHaveBeenCalledWith('test.grid'))
    expect(keys(result)).toEqual(['code', 'name', 'stock', 'gap'])
    expect(result.current.isCustom).toBe(false)
  })

  it('a failed load just means the default order', async () => {
    gridLayoutApi.get.mockRejectedValue(new Error('404'))
    const { result } = renderHook(() => useColumnOrder('test.grid', COLS), { wrapper })
    await waitFor(() => expect(gridLayoutApi.get).toHaveBeenCalled())
    expect(keys(result)).toEqual(['code', 'name', 'stock', 'gap'])
  })

  it('applies the saved order (stale keys dropped)', async () => {
    gridLayoutApi.get.mockResolvedValue({ data: { grid: 'test.grid', order: ['gap', 'old', 'code', 'name', 'stock'] } })
    const { result } = renderHook(() => useColumnOrder('test.grid', COLS), { wrapper })
    await waitFor(() => expect(keys(result)).toEqual(['gap', 'code', 'name', 'stock']))
    expect(result.current.isCustom).toBe(true)
  })

  it('drag code onto stock reorders and saves once after the pause', async () => {
    const { result } = renderHook(() => useColumnOrder('test.grid', COLS), { wrapper })
    await waitFor(() => expect(gridLayoutApi.get).toHaveBeenCalled())
    vi.useFakeTimers()
    act(() => result.current.colProps('code').onDragStart(dragEvent('dragstart')))
    const over = dragEvent('dragover')
    act(() => result.current.colProps('stock').onDragOver(over))
    expect(over.preventDefault).toHaveBeenCalled()
    expect(result.current.dropTarget).toBe('stock')
    act(() => result.current.colProps('stock').onDrop(dragEvent('drop')))
    act(() => result.current.colProps('code').onDragEnd(dragEvent('dragend')))
    expect(keys(result)).toEqual(['name', 'stock', 'code', 'gap'])
    expect(result.current.dropTarget).toBeNull()
    expect(result.current.isCustom).toBe(true)
    expect(gridLayoutApi.put).not.toHaveBeenCalled()
    act(() => { vi.advanceTimersByTime(650) })
    expect(gridLayoutApi.put).toHaveBeenCalledTimes(1)
    expect(gridLayoutApi.put).toHaveBeenCalledWith('test.grid', ['name', 'stock', 'code', 'gap'])
  })

  it('several quick moves = one PUT; unmount flushes a pending save', async () => {
    const { result, unmount } = renderHook(() => useColumnOrder('test.grid', COLS), { wrapper })
    await waitFor(() => expect(gridLayoutApi.get).toHaveBeenCalled())
    vi.useFakeTimers()
    const alt = key => ({ key, altKey: true, preventDefault: vi.fn(), stopPropagation: vi.fn() })
    act(() => result.current.colProps('code').onKeyDown(alt('ArrowLeft')))
    act(() => result.current.colProps('code').onKeyDown(alt('ArrowLeft')))
    expect(keys(result)).toEqual(['name', 'stock', 'code', 'gap'])
    unmount()
    expect(gridLayoutApi.put).toHaveBeenCalledTimes(1)
    expect(gridLayoutApi.put).toHaveBeenCalledWith('test.grid', ['name', 'stock', 'code', 'gap'])
  })

  it('Alt+ArrowLeft moves toward the end (RTL), Alt+ArrowRight toward the start; plain keys do nothing', async () => {
    const { result } = renderHook(() => useColumnOrder('test.grid', COLS), { wrapper })
    await waitFor(() => expect(gridLayoutApi.get).toHaveBeenCalled())
    const ev = (key, altKey = true) => ({ key, altKey, preventDefault: vi.fn(), stopPropagation: vi.fn() })
    const left = ev('ArrowLeft')
    act(() => result.current.colProps('name').onKeyDown(left))
    expect(left.preventDefault).toHaveBeenCalled()
    expect(keys(result)).toEqual(['code', 'stock', 'name', 'gap'])
    act(() => result.current.colProps('name').onKeyDown(ev('ArrowRight')))
    expect(keys(result)).toEqual(['code', 'name', 'stock', 'gap'])
    const plain = ev('ArrowLeft', false)
    act(() => result.current.colProps('name').onKeyDown(plain))
    act(() => result.current.colProps('name').onKeyDown(ev('Enter', false)))
    expect(plain.preventDefault).not.toHaveBeenCalled()
    expect(keys(result)).toEqual(['code', 'name', 'stock', 'gap'])
  })

  it('pinned columns are not draggable and never move', async () => {
    const cols = [{ key: 'sel', pinned: true }, ...COLS]
    const { result } = renderHook(() => useColumnOrder('test.grid', cols), { wrapper })
    await waitFor(() => expect(gridLayoutApi.get).toHaveBeenCalled())
    expect(result.current.colProps('sel').draggable).toBe(false)
    expect(result.current.colProps('code').draggable).toBe(true)
    act(() => result.current.colProps('code').onKeyDown({ key: 'ArrowRight', altKey: true, preventDefault() {}, stopPropagation() {} }))
    expect(keys(result)).toEqual(['sel', 'code', 'name', 'stock', 'gap'])
  })

  it('reset DELETEs and restores the default order', async () => {
    gridLayoutApi.get.mockResolvedValue({ data: { grid: 'test.grid', order: ['gap', 'stock', 'name', 'code'] } })
    const { result } = renderHook(() => useColumnOrder('test.grid', COLS), { wrapper })
    await waitFor(() => expect(result.current.isCustom).toBe(true))
    act(() => result.current.reset())
    expect(gridLayoutApi.reset).toHaveBeenCalledWith('test.grid')
    expect(keys(result)).toEqual(['code', 'name', 'stock', 'gap'])
    expect(result.current.isCustom).toBe(false)
  })
})

describe('SortTh + ColumnOrderReset with the hook', () => {
  const onSort = vi.fn()
  function Grid() {
    const co = useColumnOrder('test.grid', COLS)
    return (
      <div>
        <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
        <table><thead><tr>
          {co.ordered.map(c => (
            <SortTh key={c.key} onSort={c.key === 'code' ? onSort : undefined}
                    colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.key}</SortTh>
          ))}
        </tr></thead></table>
      </div>
    )
  }

  it('headers move with Alt+ArrowLeft; Enter on the sort button still sorts; reset link appears', async () => {
    render(<Grid />, { wrapper })
    await waitFor(() => expect(gridLayoutApi.get).toHaveBeenCalled())
    const heads = () => screen.getAllByRole('columnheader').map(th => th.getAttribute('data-col'))
    expect(heads()).toEqual(['code', 'name', 'stock', 'gap'])
    expect(screen.queryByText('استعادة الترتيب')).toBeNull()
    const btn = screen.getByRole('button', { name: /code/ })
    fireEvent.keyDown(btn, { key: 'Enter' })
    fireEvent.click(btn)
    expect(onSort).toHaveBeenCalled()
    expect(heads()).toEqual(['code', 'name', 'stock', 'gap'])
    fireEvent.keyDown(btn, { key: 'ArrowLeft', altKey: true })
    expect(heads()).toEqual(['name', 'code', 'stock', 'gap'])
    expect(screen.getByRole('columnheader', { name: /code/ }).getAttribute('draggable')).toBe('true')
    fireEvent.click(screen.getByText('استعادة الترتيب'))
    expect(gridLayoutApi.reset).toHaveBeenCalledWith('test.grid')
    expect(heads()).toEqual(['code', 'name', 'stock', 'gap'])
  })

  it('shows a drop marker on the header being dragged over', async () => {
    render(<Grid />, { wrapper })
    await waitFor(() => expect(gridLayoutApi.get).toHaveBeenCalled())
    const th = k => screen.getAllByRole('columnheader').find(el => el.getAttribute('data-col') === k)
    fireEvent.dragStart(th('code'))
    fireEvent.dragOver(th('gap'))
    expect(th('gap').getAttribute('data-drop-target')).toBe('true')
    expect(th('name').getAttribute('data-drop-target')).toBeNull()
  })
})

describe('useColumnOrder — keyboard reach (final review)', () => {
  it('an unsortable movable header is focusable and keeps focus after Alt+ArrowLeft', async () => {
    const { render, screen, fireEvent, waitFor } = await import('@testing-library/react')
    const { QueryClient, QueryClientProvider } = await import('@tanstack/react-query')
    const SortTh = (await import('../components/SortTh')).default
    const cols = [{ key: 'code' }, { key: 'name' }, { key: 'qty' }]
    function T() {
      const co = useColumnOrder('test.kbd', cols)
      return <table><thead><tr>{co.ordered.map(c =>
        <SortTh key={c.key} colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.key}</SortTh>)}</tr></thead></table>
    }
    render(<QueryClientProvider client={new QueryClient()}><T /></QueryClientProvider>)
    const th = screen.getByText('code').closest('th')
    expect(th.tabIndex).toBe(0)
    th.focus()
    fireEvent.keyDown(th, { key: 'ArrowLeft', altKey: true })
    await waitFor(() => expect(screen.getAllByRole('columnheader').map(h => h.textContent.replace('⋮⋮', ''))).toEqual(['name', 'code', 'qty']))
    expect(document.activeElement).toBe(screen.getByText('code').closest('th'))
  })
})
