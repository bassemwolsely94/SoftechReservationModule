import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { useRef } from 'react'
import Popover from './Popover'

function Harness({ open = true, onClose }) {
  const ref = useRef(null)
  return (
    <div data-testid="host" style={{ position: 'sticky', zIndex: 10 }}>
      <button ref={ref}>تصدير</button>
      <Popover open={open} anchorRef={ref} onClose={onClose} ariaLabel="خيارات التصدير">
        <button>Excel</button>
      </Popover>
    </div>
  )
}

afterEach(cleanup)

describe('Popover', () => {
  it('renders on document.body, outside the sticky header that holds its button', () => {
    render(<Harness onClose={() => {}} />)
    const panel = screen.getByRole('dialog', { name: 'خيارات التصدير' })
    expect(panel.parentElement).toBe(document.body)
    expect(screen.getByTestId('host').contains(panel)).toBe(false)
    expect(panel.className).toContain('fixed')
  })

  it('closes on Escape and on a press outside, not on a press inside or on its button', () => {
    const onClose = vi.fn()
    render(<Harness onClose={onClose} />)
    fireEvent.mouseDown(screen.getByText('Excel'))
    fireEvent.mouseDown(screen.getByText('تصدير'))
    expect(onClose).not.toHaveBeenCalled()
    fireEvent.mouseDown(document.body)
    expect(onClose).toHaveBeenCalledTimes(1)
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(2)
  })

  it('a press inside a nested floating panel keeps the outer one open', () => {
    const onClose = vi.fn()
    render(<Harness onClose={onClose} />)
    const nested = document.createElement('div')
    nested.setAttribute('data-popover', '')
    const inner = document.createElement('span')
    nested.appendChild(inner)
    document.body.appendChild(nested)
    fireEvent.mouseDown(inner)
    expect(onClose).not.toHaveBeenCalled()
    nested.remove()
  })

  it('opened from a button, focus moves to the first item in the panel', () => {
    render(<Harness onClose={() => {}} />)
    expect(document.activeElement).toBe(screen.getByText('Excel'))
  })

  it('renders nothing while closed', () => {
    render(<Harness open={false} onClose={() => {}} />)
    expect(screen.queryByRole('dialog')).toBeNull()
  })
})
