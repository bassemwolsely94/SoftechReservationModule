// Wave 2a — settle a bulk run on a selection: failed rows stay ticked (with their reason), done rows
// untick and are marked acted so they stay faded in place. Pure glue; the screen owns the server call.

// Counts-only endpoints: with nothing skipped/failed every sent key is done; otherwise we can't tell
// which rows, so report counts only (settleBulk then unticks all and marks nothing).
export function countsToResult(sentKeys, resp = {}) {
  const skipped = (resp.skipped || 0) + (resp.failed || 0)
  if (skipped === 0) return { done: sentKeys, failed: [] }
  const ok = [resp.ok, resp.done, resp.updated].find(v => v !== undefined)
  return { done: [], failed: [], partial: { ok, skipped } }
}

// result: { done: key[], failed: [{id, detail}], partial? } → { [key]: detail } for row-level reasons
export function settleBulk(result, { selection, acted, rowOf, doneResult, doneRow }) {
  if (result?.partial) {
    selection.clear()
    return {}
  }
  const failed = result?.failed || []
  selection.setOnly(failed.map(f => f.id))
  if (acted) {
    for (const key of result?.done || []) {
      const row = rowOf ? rowOf(key) : undefined
      acted.mark(key, doneResult, doneRow ? doneRow(row) : row)
    }
  }
  return Object.fromEntries(failed.map(f => [f.id, f.detail]))
}
