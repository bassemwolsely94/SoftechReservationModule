import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

vi.mock('../api/client', () => ({ accessApi: { whoami: vi.fn() } }))
const { accessApi } = await import('../api/client')
const { default: NetworkBadge } = await import('./NetworkBadge')

afterEach(cleanup)

describe('NetworkBadge', () => {
  it('Item 8: the desktop pill carries its title text as aria-label', async () => {
    accessApi.whoami.mockResolvedValue({ data: { zone: 'external' } })
    render(<QueryClientProvider client={new QueryClient()}><NetworkBadge /></QueryClientProvider>)
    const el = await screen.findByLabelText('خارج الشبكة')
    expect(el.getAttribute('title')).toBe('خارج الشبكة')
  })
})
