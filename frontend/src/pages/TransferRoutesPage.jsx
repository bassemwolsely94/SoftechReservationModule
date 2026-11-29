/**
 * TransferRoutesPage — the route table (spec §6.4): for each sending → receiving branch pair,
 * «مباشر» (one transfer branch → branch) or «عبر المركز الرئيسي» (branch → HQ, then HQ → branch).
 * An unset pair behaves as via-HQ and is flagged «لم يُحدَّد المسار».
 *
 * The server owns who may edit: the GET carries `can_edit`; the controls show only when it is true,
 * and a refused save (403) still displays the server's Arabic reason inline.
 */
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { transfersApi } from '../api/client'
import SortTh from '../components/SortTh'
import useSortableRows from '../hooks/useSortableRows'
import useGridKeyboard from '../hooks/useGridKeyboard'
import { errText } from '../components/transfers/transferUi'

const MODES = [
  { value: 'direct', label: 'مباشر' },
  { value: 'via_hq', label: 'عبر المركز الرئيسي' },
]
const key = p => `${p.from}>${p.to}`
const getValue = (r, k) => r[k]

export default function TransferRoutesPage() {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const [edits, setEdits] = useState({})       // pair key -> mode
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')

  const { data, isLoading, isError, error: loadError } = useQuery({
    queryKey: ['transfer-routes'],
    queryFn: () => transfersApi.routes().then(r => r.data),
  })

  const rows = useMemo(() => (data?.pairs || []).map(p => ({
    ...p, id: key(p), from_label: p.from_name || p.from, to_label: p.to_name || p.to,
  })), [data])
  const { sorted, headerProps } = useSortableRows(rows, { getValue })
  const kb = useGridKeyboard({ rows: sorted, getKey: r => r.id })

  const canEdit = !!data?.can_edit
  const modeOf = r => edits[r.id] ?? r.mode
  const changed = rows.filter(r => edits[r.id] && edits[r.id] !== r.mode)
  const unset = rows.filter(r => !r.is_set).length
  const th = 'text-right pb-2 px-2 text-xs font-semibold text-gray-400'

  async function save() {
    setSaving(true); setError(''); setInfo('')
    try {
      const res = await transfersApi.saveRoutes({
        pairs: changed.map(r => ({ from: r.from, to: r.to, mode: edits[r.id] })),
      })
      setEdits({})
      setInfo(`تم حفظ ${res.data?.changed ?? changed.length} مسار`)
      qc.invalidateQueries({ queryKey: ['transfer-routes'] })
    } catch (e) {
      setError(errText(e))
    } finally { setSaving(false) }
  }

  return (
    <div className="p-6 space-y-4" dir="rtl">
      <div className="flex items-center gap-3 flex-wrap">
        <button onClick={() => navigate('/transfers')}
          className="text-gray-400 hover:text-gray-700 p-1 rounded-lg hover:bg-gray-100" aria-label="رجوع">←</button>
        <h1 className="text-xl font-black text-gray-900">مسارات التحويل بين الفروع</h1>
        {unset > 0 && <span className="text-xs text-amber-600">{unset} مسار لم يُحدَّد — يُعامل «عبر المركز الرئيسي»</span>}
      </div>

      <div className="card">
        {isLoading && <div className="text-xs text-gray-400 py-4">جارٍ التحميل…</div>}
        {isError && <div className="text-xs text-red-600">{errText(loadError, 'تعذّر تحميل المسارات')}</div>}
        {data && (
          <div className="overflow-x-auto" data-tour="transfers-routes-grid" {...kb.containerProps}>
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-gray-100">
                  <SortTh {...headerProps('from_label', 'text')} className={th}>من فرع</SortTh>
                  <SortTh {...headerProps('to_label', 'text')} className={th}>إلى فرع</SortTh>
                  <th className={th}>المسار</th>
                  <SortTh {...headerProps('is_set', 'number')} className={th}>الحالة</SortTh>
                </tr>
              </thead>
              <tbody>
                {sorted.map(r => {
                  const rp = kb.rowProps(r)
                  const dirty = edits[r.id] && edits[r.id] !== r.mode
                  return (
                    <tr key={r.id} {...rp} className={`border-b border-gray-50 ${rp.className}`}>
                      <td className="py-1.5 px-2 text-gray-800">{r.from_label}</td>
                      <td className="py-1.5 px-2 text-gray-800">{r.to_label}</td>
                      <td className="py-1.5 px-2">
                        {canEdit ? <select value={modeOf(r)} data-tour="transfers-routes-mode"
                          onChange={e => setEdits(p => ({ ...p, [r.id]: e.target.value }))}
                          className={`border rounded-lg px-2 py-1 text-sm ${dirty ? 'border-blue-400' : 'border-gray-300'}`}
                          aria-label={`المسار من ${r.from_label} إلى ${r.to_label}`}>
                          {MODES.map(m => <option key={m.value} value={m.value}>{m.label}</option>)}
                        </select> : (MODES.find(m => m.value === r.mode)?.label)}
                      </td>
                      <td className="py-1.5 px-2 text-xs">
                        {dirty ? <span className="text-blue-600">غير محفوظ</span>
                          : r.is_set ? <span className="text-green-700">محدَّد</span>
                            : <span className="text-amber-600">لم يُحدَّد المسار</span>}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
        {error && <div role="alert" className="mt-3 text-xs bg-red-50 border border-red-200 text-red-700 rounded-lg px-3 py-2">{error}</div>}
        {info && !error && <div className="mt-3 text-xs text-green-700">{info}</div>}
        {canEdit && <div className="mt-4 flex items-center gap-3">
          <button type="button" data-tour="transfers-routes-save" onClick={save}
            disabled={!changed.length || saving} className="btn-primary text-sm disabled:opacity-50">
            حفظ المسارات {changed.length > 0 && `(${changed.length})`}
          </button>
          <span className="text-[11px] text-gray-400">⌨ ↑↓ تنقل بين الصفوف</span>
        </div>}
      </div>
    </div>
  )
}
