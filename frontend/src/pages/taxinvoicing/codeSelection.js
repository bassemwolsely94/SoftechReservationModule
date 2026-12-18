/**
 * Pure helpers for the ETA code screens' row selection (table UX wave 2b). Display only: the server decides what
 * is sent and what happened; these only read its answers back onto the ticked rows.
 */
export const MAX_SEND = 200               // the server takes ids[:200] (coding.MAX_PER_ACTION); above it the button is disabled
export const OVER_CAP = 'الحد ٢٠٠ في المرة'
export const MIXED_ENV = 'ابعت اختبار لوحده وإنتاج لوحده'
export const NO_ANSWER = 'لم يصل رد من السيرفر'

const isProduction = r => r?.environment === 'production'

/** How many of the ticked requests go to the test system and how many to production. */
export function envSplit(rows, selected) {
  let test = 0
  let production = 0
  for (const r of rows) {
    if (!selected.has(r.id)) continue
    if (isProduction(r)) production += 1
    else test += 1
  }
  return { test, production }
}

/**
 * A codes send answers with counts only (plus `refused[]` for requests that could not be built), so each row's
 * outcome comes from the list read again after the send. A row is done only if that list shows it `submitted`;
 * a row still prepared / failed / uncertain stays ticked with the reason, and one the list no longer has is failed.
 *   sent       ids that were sent        rowsAfter  rows of the refetched list
 *   resp       { stopped, refused: [{id, why}], ... }
 */
export function settleSend({ sent, rowsAfter, resp }) {
  const after = new Map((rowsAfter || []).map(r => [r.id, r]))
  const refused = new Map((resp?.refused || []).map(x => [x.id, x.why]))
  const done = []
  const failed = []
  for (const id of sent) {
    const row = after.get(id)
    if (refused.has(id)) failed.push({ id, detail: refused.get(id) || 'رُفض' })
    else if (!row) failed.push({ id, detail: NO_ANSWER })
    else if (row.status === 'submitted') done.push(id)
    else failed.push({ id, detail: `لم يُرسل — ${resp?.stopped || row.error || row.status_label || row.status}` })
  }
  return { done, failed }
}

/**
 * Prepare answers {created: [request ids], skipped: [{itemcode, why}]}. The created ids are the new requests', not
 * the ticked rows', so a row is done when it was not skipped. If created + skipped does not add up to the rows
 * sent, some answer is missing: say so by counts and mark nothing done.
 *   sentRows   [{ id, itemcode }]
 */
export function settlePrepare(sentRows, resp) {
  const skipped = resp?.skipped || []
  const created = resp?.created || []
  if (created.length + skipped.length !== sentRows.length) {
    return { done: [], failed: [], partial: { ok: created.length, skipped: skipped.length } }
  }
  const why = new Map(skipped.map(s => [s.itemcode, s.why]))
  const done = []
  const failed = []
  for (const r of sentRows) {
    if (why.has(r.itemcode)) failed.push({ id: r.id, detail: why.get(r.itemcode) || 'تُرك' })
    else done.push(r.id)
  }
  return { done, failed }
}

/**
 * The coding queue's decide answer: {decided: [itemcode], skipped: [{itemcode, why}]}. A sent row is done only if
 * it is in `decided`; a skipped one carries its reason, and one named in neither list is failed, never done.
 */
export function settleDecided(sent, resp) {
  const decided = new Set(resp?.decided || [])
  const why = new Map((resp?.skipped || []).map(s => [s.itemcode, s.why]))
  const done = []
  const failed = []
  for (const key of sent) {
    if (decided.has(key)) done.push(key)
    else failed.push({ id: key, detail: why.get(key) || NO_ANSWER })
  }
  return { done, failed }
}

export const READ_FAILED = 'تعذر قراءة الحالة بعد الإرسال — حدّث الصفحة'

/**
 * Read the list again after a codes send and settle each sent id from it. If the read fails nothing can be said
 * to be sent: every id is failed (stays ticked) and none is marked done.
 */
export async function readBack({ sent, resp, fetchRows }) {
  try {
    const fresh = (await fetchRows()) || []
    return { result: settleSend({ sent, rowsAfter: fresh, resp }), fresh }
  } catch {
    return { result: { done: [], failed: sent.map(id => ({ id, detail: READ_FAILED })) }, fresh: [] }
  }
}
