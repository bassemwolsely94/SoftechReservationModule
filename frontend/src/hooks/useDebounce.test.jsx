import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, renderHook } from '@testing-library/react'
import useDebounce, { useDebouncedInput } from './useDebounce'

beforeEach(() => vi.useFakeTimers())
afterEach(() => vi.useRealTimers())

describe('useDebounce (shared, unchanged behaviour)', () => {
  it('follows the value after the delay', () => {
    const { result, rerender } = renderHook(p => useDebounce(p.v), { initialProps: { v: 'a' } })
    rerender({ v: 'ab' })
    expect(result.current).toBe('a')
    act(() => { vi.advanceTimersByTime(349) })
    expect(result.current).toBe('a')
    act(() => { vi.advanceTimersByTime(2) })
    expect(result.current).toBe('ab')
  })
})

describe('useDebouncedInput', () => {
  const setup = (initial = '') => {
    const commit = vi.fn()
    const hook = renderHook(p => useDebouncedInput(p.value, commit), { initialProps: { value: initial } })
    return { commit, ...hook }
  }

  it('shows typing at once and commits once, 350 ms after the last key', () => {
    const { result, commit } = setup()
    act(() => result.current[1]('a'))
    expect(result.current[0]).toBe('a')
    expect(commit).not.toHaveBeenCalled()
    act(() => { vi.advanceTimersByTime(200) })
    act(() => result.current[1]('ab'))
    act(() => { vi.advanceTimersByTime(349) })
    expect(commit).not.toHaveBeenCalled()
    act(() => { vi.advanceTimersByTime(2) })
    expect(commit).toHaveBeenCalledTimes(1)
    expect(commit).toHaveBeenCalledWith('ab')
  })

  it('a saved / URL value shows at once and is not re-committed', () => {
    const { result, commit } = setup('TR-12')
    expect(result.current[0]).toBe('TR-12')
    act(() => { vi.advanceTimersByTime(1000) })
    expect(commit).not.toHaveBeenCalled()
  })

  it('reset() empties the box at once and the typed-but-unsent text never arrives late', () => {
    const { result, commit } = setup()
    act(() => result.current[1]('abc'))                 // typed, still waiting
    act(() => result.current[2]())                      // «مسح الفلاتر»
    expect(result.current[0]).toBe('')
    act(() => { vi.advanceTimersByTime(1000) })
    expect(commit).not.toHaveBeenCalled()
  })

  it('clearing a committed search from outside empties the box and sends nothing later', () => {
    const { result, rerender, commit } = setup('abc')
    act(() => result.current[1]('abcd'))                // typing on top of the committed value
    rerender({ value: 'abc' })
    rerender({ value: '' })                             // «مسح»: committed value cleared
    expect(result.current[0]).toBe('')
    act(() => { vi.advanceTimersByTime(1000) })
    expect(commit).not.toHaveBeenCalled()
    expect(result.current[0]).toBe('')
  })
})
