import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, act } from '@testing-library/react'
import ListCount from './ListCount'

afterEach(cleanup)

describe('ListCount', () => {
  it('says how many of the total are shown, with Latin digits and thousands, and offers more', () => {
    const onMore = vi.fn()
    render(<ListCount shown={500} total={1240} hasMore onMore={onMore} />)
    expect(screen.getByText(/المعروض 500 من 1,240/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'تحميل المزيد' }))
    expect(onMore).toHaveBeenCalled()
  })

  it('shows no button when every row is loaded', () => {
    render(<ListCount shown={40} total={40} hasMore={false} onMore={() => {}} />)
    expect(screen.queryByRole('button')).toBeNull()
    expect(screen.getByText(/40/)).toBeTruthy()
  })

  it('busy: the button is aria-disabled and reads «جارٍ التحميل…»', () => {
    const onMore = vi.fn()
    render(<ListCount shown={50} total={90} hasMore busy onMore={onMore} />)
    const b = screen.getByRole('button', { name: 'جارٍ التحميل…' })
    expect(b.getAttribute('aria-disabled')).toBe('true')
    fireEvent.click(b)
    expect(onMore).not.toHaveBeenCalled()
  })

  it('renders nothing when the total is 0', () => {
    const { container } = render(<ListCount shown={0} total={0} hasMore={false} />)
    expect(container.firstChild).toBeNull()
  })
})

describe('ListCount gap', () => {
  it('Fix 3: shown < total with nothing left to load still says so, without a button', () => {
    render(<ListCount shown={38} total={40} hasMore={false} onMore={() => {}} />)
    expect(screen.getByText(/المعروض 38 من 40/)).toBeTruthy()
    expect(screen.queryByRole('button')).toBeNull()
  })
})

describe('ListCount focus (keyboard)', () => {
  it('Item 7: busy keeps the button focusable (aria-disabled), and a click while busy does nothing', () => {
    const onMore = vi.fn()
    render(<ListCount shown={50} total={90} hasMore busy onMore={onMore} />)
    const b = screen.getByRole('button', { name: 'جارٍ التحميل…' })
    expect(b.getAttribute('aria-disabled')).toBe('true')
    expect(b.disabled).toBe(false)
    fireEvent.click(b)
    expect(onMore).not.toHaveBeenCalled()
  })

  it('Item 7: when the focused button goes away, focus moves to the count line', () => {
    const { rerender } = render(<ListCount shown={50} total={90} hasMore onMore={() => {}} />)
    const b = screen.getByRole('button', { name: 'تحميل المزيد' })
    act(() => b.focus())
    expect(document.activeElement).toBe(b)
    rerender(<ListCount shown={90} total={90} hasMore={false} onMore={() => {}} />)
    expect(document.activeElement).toBe(screen.getByTestId('list-count'))
  })

  it('Item 7: focus is not stolen when the user had moved on', () => {
    const { rerender } = render(<div><input data-testid="other" /><ListCount shown={50} total={90} hasMore onMore={() => {}} /></div>)
    act(() => screen.getByRole('button', { name: 'تحميل المزيد' }).focus())
    const other = screen.getByTestId('other')
    act(() => other.focus())
    rerender(<div><input data-testid="other" /><ListCount shown={90} total={90} hasMore={false} onMore={() => {}} /></div>)
    expect(document.activeElement).toBe(other)
  })
})
