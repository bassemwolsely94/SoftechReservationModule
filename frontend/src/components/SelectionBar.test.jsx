import { describe, it, expect, vi, afterEach } from 'vitest'
import { render, screen, fireEvent, cleanup } from '@testing-library/react'
import SelectionBar from './SelectionBar'
import SelectAllBox from './SelectAllBox'

afterEach(cleanup)
const mk = (o = {}) => ({ count: 2, total: 5, clear: vi.fn(), selectVisible: vi.fn(), clearedNote: null, ...o })

describe('SelectionBar', () => {
  it('renders nothing at 0 with no note', () => {
    const { container } = render(<SelectionBar selection={mk({ count: 0 })}>x</SelectionBar>)
    expect(container.firstChild).toBeNull()
  })
  it('shows count, actions, clear and select-visible', () => {
    const s = mk()
    render(<SelectionBar selection={s}><button>act</button></SelectionBar>)
    expect(screen.getByRole('region', { name: 'التحديد' })).toBeTruthy()
    expect(screen.getByText('2 محدد من 5')).toBeTruthy()
    expect(screen.getByText('act')).toBeTruthy()
    fireEvent.click(screen.getByText('إلغاء التحديد'))
    expect(s.clear).toHaveBeenCalled()
    fireEvent.click(screen.getByText('تحديد الظاهر (5)'))
    expect(s.selectVisible).toHaveBeenCalled()
  })
  it('hides select-visible when all ticked', () => {
    render(<SelectionBar selection={mk({ count: 5 })} />)
    expect(screen.queryByText('تحديد الظاهر (5)')).toBeNull()
  })
  it('shows only the note when cleared', () => {
    render(<SelectionBar selection={mk({ count: 0, clearedNote: 'تم إلغاء التحديد بعد تغيير الفلتر' })}><button>act</button></SelectionBar>)
    expect(screen.getByRole('status').textContent).toBe('تم إلغاء التحديد بعد تغيير الفلتر')
    expect(screen.queryByText('act')).toBeNull()
  })
})

describe('SelectAllBox', () => {
  it('renders a checkbox with header props, indeterminate when mixed', () => {
    const ref = el => { if (el) el.indeterminate = true }
    const onChange = vi.fn()
    render(<SelectAllBox selection={{ headerProps: { checked: false, ref, onChange, disabled: false, 'aria-checked': 'mixed' } }} />)
    const box = screen.getByLabelText('تحديد الكل')
    expect(box.indeterminate).toBe(true)
    expect(box.getAttribute('aria-checked')).toBe('mixed')
    fireEvent.click(box)
    expect(onChange).toHaveBeenCalled()
  })
})
