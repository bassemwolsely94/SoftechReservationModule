// Grid column order: merge a saved per-user order with the grid's current columns, move keys.
import { describe, expect, it } from 'vitest'
import { mergeOrder, moveKey, shiftKey } from './columnOrder'

const COLS = [{ key: 'code' }, { key: 'name' }, { key: 'stock' }, { key: 'gap' }]
const PINNED = [{ key: 'sel', pinned: true }, { key: 'code' }, { key: 'name' }, { key: 'stock' }, { key: 'act', pinned: true }]

describe('mergeOrder', () => {
  it('no saved order = the default order', () => {
    expect(mergeOrder(null, COLS)).toEqual(['code', 'name', 'stock', 'gap'])
    expect(mergeOrder([], COLS)).toEqual(['code', 'name', 'stock', 'gap'])
  })

  it('applies the saved order', () => {
    expect(mergeOrder(['gap', 'stock', 'name', 'code'], COLS)).toEqual(['gap', 'stock', 'name', 'code'])
  })

  it('drops stale keys and duplicates; a new column appears right after its default predecessor', () => {
    // 'old' no longer exists; 'stock' is new to this user (not in the saved list)
    expect(mergeOrder(['name', 'old', 'code', 'gap', 'name'], COLS)).toEqual(['name', 'stock', 'code', 'gap'])
  })

  it('a new first column goes first', () => {
    expect(mergeOrder(['gap', 'stock', 'name'], COLS)).toEqual(['code', 'gap', 'stock', 'name'])
  })

  it('ignores junk input', () => {
    expect(mergeOrder('nope', COLS)).toEqual(['code', 'name', 'stock', 'gap'])
    expect(mergeOrder([1, null, 'gap', 'stock'], COLS)).toEqual(['code', 'name', 'gap', 'stock'])
  })

  it('pinned columns keep their default index whatever the saved order says', () => {
    expect(mergeOrder(['act', 'stock', 'sel', 'name', 'code'], PINNED)).toEqual(['sel', 'stock', 'name', 'code', 'act'])
  })
})

describe('moveKey', () => {
  const O = ['a', 'b', 'c', 'd']
  it('moving forward takes the target slot', () => {
    expect(moveKey(O, 'a', 'c')).toEqual(['b', 'c', 'a', 'd'])
  })
  it('moving backward lands before the target', () => {
    expect(moveKey(O, 'd', 'b')).toEqual(['a', 'd', 'b', 'c'])
  })
  it('unknown or same key = unchanged', () => {
    expect(moveKey(O, 'a', 'a')).toEqual(O)
    expect(moveKey(O, 'x', 'a')).toEqual(O)
    expect(moveKey(O, 'a', 'x')).toEqual(O)
  })
  it('never moves a pinned column, nor onto one; pinned columns keep their index', () => {
    const P = ['sel', 'a', 'b', 'c', 'act']
    expect(moveKey(P, 'sel', 'b', ['sel', 'act'])).toEqual(P)
    expect(moveKey(P, 'a', 'act', ['sel', 'act'])).toEqual(P)
    expect(moveKey(P, 'a', 'c', ['sel', 'act'])).toEqual(['sel', 'b', 'c', 'a', 'act'])
  })
})

describe('shiftKey', () => {
  const O = ['a', 'b', 'c']
  it('moves one step either way', () => {
    expect(shiftKey(O, 'a', 1)).toEqual(['b', 'a', 'c'])
    expect(shiftKey(O, 'c', -1)).toEqual(['a', 'c', 'b'])
  })
  it('stops at the ends', () => {
    expect(shiftKey(O, 'c', 1)).toEqual(O)
    expect(shiftKey(O, 'a', -1)).toEqual(O)
    expect(shiftKey(O, 'x', 1)).toEqual(O)
  })
  it('stops at a pinned column and never moves a pinned one', () => {
    const P = ['sel', 'a', 'b', 'act']
    expect(shiftKey(P, 'a', -1, ['sel', 'act'])).toEqual(P)
    expect(shiftKey(P, 'b', 1, ['sel', 'act'])).toEqual(P)
    expect(shiftKey(P, 'sel', 1, ['sel', 'act'])).toEqual(P)
    expect(shiftKey(P, 'a', 1, ['sel', 'act'])).toEqual(['sel', 'b', 'a', 'act'])
  })
})
