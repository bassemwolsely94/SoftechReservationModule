// Table UX wave 2b — pure settle helpers for the ETA code screens. A codes send answers with counts only,
// so what happened to each row is read from the refetched list; a row is done only if it shows `submitted`.
import { describe, expect, it } from 'vitest'
import { MAX_SEND, readBack, NO_ANSWER, envSplit, settleDecided, settlePrepare, settleSend } from './codeSelection'

const row = (id, status, extra = {}) => ({ id, status, itemcode: `I${id}`, environment: 'preprod', ...extra })

describe('settleSend', () => {
  it('counts a row as done only when the refetch shows it submitted', () => {
    const out = settleSend({ sent: [1, 2, 3], resp: { submitted: 2, failed: 1 },
      rowsAfter: [row(1, 'submitted'), row(2, 'submitted'), row(3, 'failed', { error: 'رفضت المصلحة' })] })
    expect(out.done).toEqual([1, 2])
    expect(out.failed).toEqual([{ id: 3, detail: 'لم يُرسل — رفضت المصلحة' }])
  })

  it('stop-on-uncertain: the rows after the stop stay prepared and carry the stop message', () => {
    const out = settleSend({ sent: [1, 2, 3, 4], resp: { submitted: 1, failed: 0, uncertain: 1, stopped: 'توقف الإرسال: رد غير مؤكد' },
      rowsAfter: [row(1, 'submitted'), row(2, 'uncertain'), row(3, 'prepared'), row(4, 'prepared')] })
    expect(out.done).toEqual([1])
    expect(out.failed.map(f => f.id)).toEqual([2, 3, 4])
    expect(out.failed.every(f => f.detail === 'لم يُرسل — توقف الإرسال: رد غير مؤكد')).toBe(true)
  })

  it('refused[] gives the per-row reason and wins over the row state', () => {
    const out = settleSend({ sent: [1, 2], resp: { submitted: 1, refused: [{ id: 2, why: 'تعذر إنشاء الطلب' }] },
      rowsAfter: [row(1, 'submitted'), row(2, 'prepared')] })
    expect(out.failed).toEqual([{ id: 2, detail: 'تعذر إنشاء الطلب' }])
  })

  it('a sent id missing from the refetch is failed, never done', () => {
    const out = settleSend({ sent: [1, 2], resp: {}, rowsAfter: [row(1, 'submitted')] })
    expect(out.done).toEqual([1])
    expect(out.failed).toEqual([{ id: 2, detail: NO_ANSWER }])
  })

  it('a row still prepared with no stop and no error says it was not sent', () => {
    const out = settleSend({ sent: [5], resp: {}, rowsAfter: [row(5, 'prepared', { status_label: 'جاهز للإرسال' })] })
    expect(out.failed[0].detail).toBe('لم يُرسل — جاهز للإرسال')
  })
})

describe('settlePrepare', () => {
  const sent = [{ id: 1, itemcode: 'A' }, { id: 2, itemcode: 'B' }, { id: 3, itemcode: 'C' }]
  it('maps skipped itemcodes back to the ticked rows; the rest are done', () => {
    const out = settlePrepare(sent, { created: [11, 12], skipped: [{ itemcode: 'B', why: 'يوجد طلب مفتوح لهذا الصنف' }] })
    expect(out.done).toEqual([1, 3])
    expect(out.failed).toEqual([{ id: 2, detail: 'يوجد طلب مفتوح لهذا الصنف' }])
  })
  it('does not claim rows done when the answer does not add up to what was sent', () => {
    const out = settlePrepare(sent, { created: [11], skipped: [] })
    expect(out.partial).toBeTruthy()
    expect(out.done).toEqual([])
  })
})

describe('envSplit and cap', () => {
  it('splits the ticked requests into test and production', () => {
    const rows = [row(1, 'prepared'), row(2, 'prepared', { environment: 'production' }), row(3, 'failed', { environment: 'production' })]
    expect(envSplit(rows, new Set([1, 2, 3]))).toEqual({ test: 1, production: 2 })
    expect(envSplit(rows, new Set([1]))).toEqual({ test: 1, production: 0 })
  })
  it('the cap is 200 per send', () => {
    expect(MAX_SEND).toBe(200)
  })
})

describe('settleDecided', () => {
  it('decided rows are done, skipped ones carry their reason, an unanswered one is failed', () => {
    const out = settleDecided(['900', '901', '902'], { decided: ['900'], skipped: [{ itemcode: '901', why: 'للصنف قرار سابق' }] })
    expect(out.done).toEqual(['900'])
    expect(out.failed).toEqual([{ id: '901', detail: 'للصنف قرار سابق' }, { id: '902', detail: NO_ANSWER }])
  })
})

describe('readBack', () => {
  it('a refetch that throws fails every sent id and marks nothing done', async () => {
    const out = await readBack({ sent: [1, 2], resp: { submitted: 2 }, fetchRows: () => Promise.reject(new Error('net')) })
    expect(out.result.done).toEqual([])
    expect(out.result.failed.map(f => f.id)).toEqual([1, 2])
    expect(out.fresh).toEqual([])
  })
  it('a good refetch settles from the fresh rows', async () => {
    const out = await readBack({ sent: [1], resp: {}, fetchRows: () => Promise.resolve([row(1, 'submitted')]) })
    expect(out.result.done).toEqual([1])
  })
})
