import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

const prepare = vi.fn()
vi.mock('../../api/client', () => ({
  transfersApi: {
    prepare: (...a) => prepare(...a),
    saveLots: vi.fn(), approve: vi.fn(), pack: vi.fn(),
    retryWrite: vi.fn(), resolveWrite: vi.fn(), preview125: vi.fn(),
  },
}))

const { default: PreparePanel } = await import('./PreparePanel')
const { default: PackPanel } = await import('./PackPanel')
const { default: WriteStuckPanel } = await import('./WriteStuckPanel')

afterEach(() => { cleanup(); vi.clearAllMocks() })

const wrap = ui => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>,
)

const items = [{ id: 1, item: 11, item_name: 'BRUFEN 100 SYR', quantity: '3', approved_quantity: '3' }]

describe('PreparePanel', () => {
  it('shows the server data, the disabled next-stage routes and the refusal reason', async () => {
    prepare.mockResolvedValue({ data: {
      as_of: '2026-11-29 10:00', notes: [], route: { mode: 'direct', is_set: true },
      lines: [{ item_id: 11, name: 'BRUFEN 100 SYR', quantity: '3', approved_quantity: null, send_stock: 42,
        receive_stock: 0, receive_rate: 4.2, in_transit: 0, unit_options: ['pack'],
        lots: [{ expiry: '2027-05-31', storecode: '1', batch: '1103', qty: '3', unit: 'pack' }] }],
    } })
    const tr = { id: 7, status: 'pending', items, can_approve: false, can_prepare: false,
      approve_refusal: 'لا يمكن لمن جهّز الطلب اعتماده' }
    wrap(<PreparePanel tr={tr} onChanged={() => {}} />)
    await waitFor(() => expect(screen.getByText('BRUFEN 100 SYR')).toBeTruthy())
    expect(screen.getByText(/1103 · 05\/2027/)).toBeTruthy()
    expect(screen.getByText('لا يمكن لمن جهّز الطلب اعتماده')).toBeTruthy()
    expect(screen.getByText(/اعتماد ← إدخال يدوي/).closest('button').disabled).toBe(true)
    expect(screen.getByText(/اعتماد ← الروبوت/).closest('button').disabled).toBe(true)
  })
})

const gridData = { data: {
  as_of: '2026-11-29 10:00', notes: [], route: { mode: 'direct', is_set: true },
  lines: [{ item_id: 11, name: 'BRUFEN 100 SYR', quantity: '3', approved_quantity: null, send_stock: 42,
    receive_stock: 0, receive_rate: 4.2, in_transit: 0, unit_options: ['pack'], lots: [] }],
} }
const approver = { id: 7, status: 'pending', items, can_approve: true, can_prepare: false }

describe('PreparePanel approve guard (final-fix I8)', () => {
  it('keeps approve disabled while the grid is still loading', () => {
    prepare.mockReturnValue(new Promise(() => {}))          // never resolves
    wrap(<PreparePanel tr={approver} onChanged={() => {}} />)
    expect(screen.getByText(/اعتماد ← إدخال يدوي/).closest('button').disabled).toBe(true)
  })

  it('keeps approve disabled when the grid failed to load', async () => {
    prepare.mockRejectedValue({ response: { data: { detail: 'تعذّر' } } })
    wrap(<PreparePanel tr={approver} onChanged={() => {}} />)
    await waitFor(() => expect(screen.getByText('تعذّر')).toBeTruthy())
    expect(screen.getByText(/اعتماد ← إدخال يدوي/).closest('button').disabled).toBe(true)
  })

  it('enables approve with a number, and a CLEARED input blocks it with «أدخل الكمية»', async () => {
    prepare.mockResolvedValue(gridData)
    wrap(<PreparePanel tr={approver} onChanged={() => {}} />)
    await waitFor(() => expect(screen.getByText('BRUFEN 100 SYR')).toBeTruthy())
    const btn = screen.getByText(/اعتماد ← إدخال يدوي/).closest('button')
    expect(btn.disabled).toBe(false)
    fireEvent.change(screen.getByLabelText(/الكمية المعتمدة/), { target: { value: '' } })
    expect(btn.disabled).toBe(true)
    expect(screen.getByText('أدخل الكمية')).toBeTruthy()
    fireEvent.change(screen.getByLabelText(/الكمية المعتمدة/), { target: { value: '0' } })
    expect(btn.disabled).toBe(false)                         // a typed 0 is a number
  })
})

describe('PackPanel', () => {
  it('blocks «تم التجهيز» while an input is cleared (not read as 0)', () => {
    wrap(<PackPanel tr={{ id: 7, status: 'approved', items }} onChanged={() => {}} />)
    const btn = screen.getByText('✓ تم التجهيز').closest('button')
    expect(btn.disabled).toBe(false)
    fireEvent.change(screen.getByLabelText(/الكمية المُجهَّزة/), { target: { value: '' } })
    expect(btn.disabled).toBe(true)
    expect(screen.getByText('أدخل الكمية')).toBeTruthy()
  })

  it('caps each quantity at the approved figure', () => {
    wrap(<PackPanel tr={{ id: 7, status: 'approved', items }} onChanged={() => {}} />)
    const input = screen.getByLabelText(/الكمية المُجهَّزة/)
    expect(input.getAttribute('max')).toBe('3')
    expect(screen.getByText('✓ تم التجهيز')).toBeTruthy()
  })
})

describe('PackPanel — a refused direct write (R15)', () => {
  const refused = { id: 7, status: 'approved', items, vehicle: 'direct', write_error: 'الرصيد تغيّر: «BRUFEN» — أعد التجهيز' }

  it('shows the refusal reason back at «معتمد»', () => {
    wrap(<PackPanel tr={refused} onChanged={() => {}} />)
    expect(screen.getByText(/رُفض الإدخال المباشر: الرصيد تغيّر/)).toBeTruthy()
  })

  it('does not repeat it when the page already shows the same pack result', () => {
    wrap(<PackPanel tr={refused} packWrite={{ kind: 'refused', detail: refused.write_error }} onChanged={() => {}} />)
    expect(screen.queryByText(/رُفض الإدخال المباشر:/)).toBeNull()
  })

  it('shows nothing for the manual route', () => {
    wrap(<PackPanel tr={{ ...refused, vehicle: 'manual' }} onChanged={() => {}} />)
    expect(screen.queryByText(/رُفض الإدخال المباشر:/)).toBeNull()
  })
})

describe('WriteStuckPanel — the way out (I1 / R15)', () => {
  it('packed + direct the writer may not write: switch to manual or cancel, no «stuck» wording', () => {
    wrap(<WriteStuckPanel tr={{ id: 7, status: 'packed', vehicle: 'direct', can_resolve_write: true }} onChanged={() => {}} />)
    expect(screen.getByText(/الإدخال المباشر غير متاح الآن/)).toBeTruthy()
    expect(screen.queryByText(/تعذّر الإدخال/)).toBeNull()
    expect(screen.getByText('حوّل إلى إدخال يدوي')).toBeTruthy()
    expect(screen.getByText('إلغاء')).toBeTruthy()
  })

  it('packed + direct whose write never started: retry only, no way-out buttons', () => {
    wrap(<WriteStuckPanel tr={{ id: 7, status: 'packed', vehicle: 'direct', can_retry_write: true,
      can_resolve_write: false }} onChanged={() => {}} />)
    expect(screen.getByText(/لم يُدخل إذن الصرف في سوفتك بعد/)).toBeTruthy()
    expect(screen.getByText('تحقق وأعد المحاولة')).toBeTruthy()
    expect(screen.queryByText('حوّل إلى إدخال يدوي')).toBeNull()
    expect(screen.queryByText('إلغاء')).toBeNull()
  })

  it('a refused write at «معتمد»: manual only', () => {
    wrap(<WriteStuckPanel tr={{ id: 7, status: 'approved', vehicle: 'direct', can_resolve_write: true,
      write_error: 'الرصيد تغيّر' }} onChanged={() => {}} />)
    expect(screen.getByText(/رُفض الإدخال المباشر/)).toBeTruthy()
    expect(screen.getByText('الرصيد تغيّر')).toBeTruthy()
    expect(screen.getByText('حوّل إلى إدخال يدوي')).toBeTruthy()
    expect(screen.queryByText('إلغاء')).toBeNull()
  })
})
