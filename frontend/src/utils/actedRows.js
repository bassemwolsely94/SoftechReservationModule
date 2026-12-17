/**
 * mergeActed — the server list, plus the rows the user acted on that the server no longer returns,
 * put back where they were so the table does not jump.
 *
 *   prevKeys    keys of the rows as last shown (in display order)
 *   serverRows  rows now returned by the server (their order wins)
 *   acted       Map<key, { row, result }> of rows the user acted on
 *   getKey      row => string
 *
 * A row the server still returns is always the server's copy. A missing acted row is re-inserted at
 * its previous index (clamped to the list length).
 */
export function mergeActed(prevKeys, serverRows, acted, getKey) {
  if (!acted || acted.size === 0) return serverRows
  const present = new Set(serverRows.map(getKey))
  const out = [...serverRows]
  prevKeys.forEach((key, index) => {
    if (present.has(key) || !acted.has(key)) return
    out.splice(Math.min(index, out.length), 0, acted.get(key).row)
  })
  return out
}
