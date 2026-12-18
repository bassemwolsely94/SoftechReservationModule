/**
 * Grid column order helpers (pure). A grid declares `columns` ([{ key, pinned? }]) in its default
 * order; each user may keep their own order of the keys (saved on the server per grid).
 *
 * - mergeOrder(saved, columns): the saved order first (known keys only, no duplicates); a column the
 *   saved list does not name (new since it was saved) goes right after its default predecessor;
 *   pinned columns (row checkbox, actions) always sit at their default index.
 * - moveKey(order, from, to, pinned): `from` takes the slot of `to` (so a drag can reach either end).
 * - shiftKey(order, key, delta, pinned): one step; stops at the ends and at a pinned column.
 */

function splitPinned(order, pinnedKeys) {
  const pinned = new Set(pinnedKeys || [])
  const slots = []
  const free = []
  order.forEach((k, i) => (pinned.has(k) ? slots.push([i, k]) : free.push(k)))
  return { pinned, slots, free }
}

function withPinned(free, slots) {
  const out = free.slice()
  for (const [i, k] of slots) out.splice(Math.min(i, out.length), 0, k)
  return out
}

export function mergeOrder(savedKeys, columns) {
  const cols = columns || []
  const defaults = cols.map(c => c.key)
  const pinnedKeys = cols.filter(c => c.pinned).map(c => c.key)
  const { pinned, slots, free: defaultFree } = splitPinned(defaults, pinnedKeys)
  if (!Array.isArray(savedKeys) || savedKeys.length === 0) return defaults

  const known = new Set(defaultFree)
  const out = []
  for (const k of savedKeys) {
    if (typeof k === 'string' && known.has(k) && !out.includes(k)) out.push(k)
  }
  let prev = null
  for (const k of defaultFree) {
    if (!out.includes(k)) out.splice(prev == null ? 0 : out.indexOf(prev) + 1, 0, k)
    prev = k
  }
  return pinned.size ? withPinned(out, slots) : out
}

export function moveKey(order, fromKey, toKey, pinnedKeys = []) {
  const { pinned, slots, free } = splitPinned(order, pinnedKeys)
  if (fromKey === toKey || pinned.has(fromKey) || pinned.has(toKey)) return order
  const from = free.indexOf(fromKey)
  const to = free.indexOf(toKey)
  if (from < 0 || to < 0) return order
  free.splice(from, 1)
  free.splice(to, 0, fromKey)
  return withPinned(free, slots)
}

export function shiftKey(order, key, delta, pinnedKeys = []) {
  const pinned = new Set(pinnedKeys || [])
  const i = order.indexOf(key)
  const j = i + delta
  if (i < 0 || !delta || pinned.has(key) || j < 0 || j >= order.length) return order
  const between = order.slice(Math.min(i, j), Math.max(i, j) + 1)
  if (between.some(k => pinned.has(k))) return order
  return moveKey(order, key, order[j], pinnedKeys)
}
