/**
 * NumbersTab — «أرقام جديدة» (doc 33 §8). Management only. Numbers that called (or were called)
 * with no PIC, plus the conversions (became a PIC / bought). Numbers arrive masked; the server
 * dials and labels by an opaque number id. Labelling a number removes it from the list.
 */
import { useEffect, useState } from 'react'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { picAnalyticsApi } from '../../api/client'
import useGridKeyboard from '../../hooks/useGridKeyboard'
import useServerSort from '../../hooks/useServerSort'
import useSortableRows from '../../hooks/useSortableRows'
import useColumnOrder from '../../hooks/useColumnOrder'
import SortTh from '../SortTh'
import ColumnOrderReset from '../ColumnOrderReset'
import { errText } from '../../pages/supply/supplyUi'
import { KpiCard, fmt, fmtDate, fmtDateTime, fmtDuration } from './KpiCards'
import { Pager } from './MissedTab'
import Explain from './Explain'

const LABELS = [['staff', 'موظف'], ['supplier', 'مورد'], ['branch', 'فرع'], ['doctor', 'طبيب'], ['spam', 'مزعج'], ['other', 'أخرى']]
const getKey = r => r.number_id
const getConvKey = r => r.pic
const getAgentKey = r => r.agent_ext
const getBranchKey = r => r.branch_id ?? 'none'
const getLabelKey = r => r.label_id
const NUMBER_SORTS = ['kind', 'calls_in', 'calls_out', 'answered', 'missed', 'first_call', 'last_call', 'last_agent', 'talk_seconds']   // server whitelists
const LABEL_SORTS = ['label', 'note', 'created_by', 'created_at']
const CELL = 'px-3 py-2 tabular-nums'
const R = 'px-3 py-2 text-right'
const CONVERSION_COLUMNS = [
  { key: 'name', label: 'العميل', sort: 'text', th: R, td: 'px-3 py-2 font-medium text-gray-800', cell: r => r.customer_name || r.pic },
  { key: 'number', label: 'الرقم', th: R, td: 'px-3 py-2 tabular-nums', dir: 'ltr', cell: r => r.number || '—' },
  { key: 'first_call', label: 'أول مكالمة', sort: 'date', th: CELL, td: CELL, cell: r => fmtDateTime(r.first_call) },
  { key: 'created_at', label: 'تاريخ التسجيل', sort: 'date', th: CELL, td: CELL, cell: r => fmtDate(r.created_at) },
  { key: 'bought', label: 'اشترى', sort: 'number', th: CELL, td: CELL, cell: r => (r.bought ? 'نعم' : 'لا') },
]
const splitColumns = firstLabel => [
  { key: 'label', label: firstLabel, sort: 'text', th: R, td: 'px-3 py-2 font-medium text-gray-800', cell: r => r.label || '—' },
  { key: 'became_pic', label: 'أصبحوا عملاء', sort: 'number', th: CELL, td: CELL, cell: r => fmt(r.became_pic) },
  { key: 'became_pic_and_bought', label: 'اشتروا', sort: 'number', th: CELL, td: CELL, cell: r => fmt(r.became_pic_and_bought) },
]

// small split table (conversions by agent / by branch): label + became PIC + became PIC and bought
function SplitTable({ title, firstLabel, rows: allRows, getKey, tour, gridName }) {
  const { sorted: rows, headerProps } = useSortableRows(allRows, { persistKey: `pic-split-${tour}` })
  const kb = useGridKeyboard({ rows, getKey })
  const co = useColumnOrder(`pic.numbers.${gridName}`, splitColumns(firstLabel))
  return (
    <div className="bg-white rounded-xl border border-gray-200 overflow-hidden" data-tour={tour}>
      <div className="flex items-center justify-between gap-2 px-4 pt-3">
        <h3 className="text-sm font-bold text-gray-700">{title}</h3>
        <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
      </div>
      <div {...kb.containerProps} className={`overflow-x-auto ${kb.containerProps.className}`}>
        <table className="w-full text-xs">
          <thead className="bg-gray-50 text-gray-500">
            <tr>
              {co.ordered.map(c => (
                <SortTh key={c.key} {...(c.sort ? headerProps(c.key, c.sort) : {})} className={c.th}
                        colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(r => {
              const rp = kb.rowProps(r)
              return (
                <tr key={getKey(r)} {...rp} className={`border-t border-gray-100 hover:bg-gray-50 ${rp.className}`}>
                  {co.ordered.map(c => <td key={c.key} className={c.td} dir={c.dir}>{c.cell(r)}</td>)}
                </tr>
              )
            })}
            {rows.length === 0 && <tr><td colSpan={co.ordered.length} className="px-3 py-6 text-center text-gray-400">لا بيانات</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function Labelled() {
  const qc = useQueryClient()
  const [page, setPage] = useState(1)
  const [ordering, setOrdering] = useState('')
  const [err, setErr] = useState('')
  const list = useQuery({
    queryKey: ['pic-analytics', 'labels', page, ordering],
    queryFn: () => picAnalyticsApi.labels({ page, page_size: 50, ...(ordering ? { ordering } : {}) }).then(r => r.data),
    staleTime: 2 * 60_000, placeholderData: keepPreviousData,
  })
  const undo = useMutation({
    mutationFn: id => picAnalyticsApi.unlabel(id).then(r => r.data),
    onSuccess: () => setErr(''),
    onError: e => setErr(errText(e, 'تعذّر إلغاء التصنيف')),
    // refresh either way: the number returns to the list, or a label removed elsewhere (404) disappears
    onSettled: () => qc.invalidateQueries({ queryKey: ['pic-analytics'] }),
  })
  const rows = list.data?.rows || []
  // undoing the last row of a later page: step back instead of showing an empty page
  useEffect(() => {
    if (page > 1 && list.data && rows.length === 0) setPage(p => p - 1)
  }, [page, list.data, rows.length])
  const kb = useGridKeyboard({ rows, getKey: getLabelKey })
  const { headerProps } = useServerSort(ordering, o => { setOrdering(o); setPage(1) }, { allowed: LABEL_SORTS })
  const columns = [
    { key: 'number', label: 'الرقم', th: R, td: 'px-3 py-2 tabular-nums', dir: 'ltr', cell: r => r.number || '—' },
    { key: 'label', label: 'التصنيف', sort: 'text', th: R, td: 'px-3 py-2', cell: r => r.label_display || r.label || '—' },
    { key: 'note', label: 'ملاحظة', sort: 'text', th: R, td: 'px-3 py-2', cell: r => r.note || '—' },
    { key: 'created_by', label: 'بواسطة', sort: 'text', th: R, td: 'px-3 py-2', cell: r => r.created_by || '—' },
    { key: 'created_at', label: 'التاريخ', sort: 'date', th: CELL, td: CELL, cell: r => fmtDateTime(r.created_at) },
    { key: 'action', label: 'إجراء', pinned: true, th: R, td: 'px-3 py-2', cell: r => (
      <button className="btn-secondary text-xs py-1" disabled={undo.isPending && undo.variables === r.label_id}
              onClick={() => undo.mutate(r.label_id)}>إلغاء التصنيف</button>) },
  ]
  const co = useColumnOrder('pic.numbers.labelled', columns)
  return (
    <div className="bg-white rounded-xl border border-gray-200 overflow-hidden" data-tour="pic-analytics-labelled">
      <div className="flex items-center justify-between gap-2 px-4 pt-3">
        <h3 className="text-sm font-bold text-gray-700">الأرقام المصنّفة</h3>
        <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
      </div>
      <p className="text-xs text-gray-400 px-4">أرقام صنّفتها (موظف، مورد…) فخرجت من قائمة الأرقام الجديدة والفائتة. «إلغاء التصنيف» يعيدها.</p>
      {err && <p className="text-xs text-red-700 px-4 pt-1">{err}</p>}
      <div {...kb.containerProps} className={`overflow-x-auto ${kb.containerProps.className}`}>
        <table className="w-full text-xs">
          <thead className="bg-gray-50 text-gray-500">
            <tr>
              {co.ordered.map(c => (
                <SortTh key={c.key} {...(c.sort ? headerProps(c.key, c.sort) : {})} className={c.th}
                        colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(r => {
              const rp = kb.rowProps(r)
              return (
                <tr key={r.label_id} {...rp} className={`border-t border-gray-100 hover:bg-gray-50 ${rp.className}`}>
                  {co.ordered.map(c => <td key={c.key} className={c.td} dir={c.dir}>{c.cell(r)}</td>)}
                </tr>
              )
            })}
            {rows.length === 0 && <tr><td colSpan={co.ordered.length} className="px-3 py-6 text-center text-gray-400">لا أرقام مصنّفة</td></tr>}
          </tbody>
        </table>
      </div>
      <Pager count={list.data?.count || 0} page={page} onPage={setPage} noun="رقم" />
    </div>
  )
}

function Conversions({ data }) {
  // the server returns the newest 200 conversions: they are sorted here (no paging exists for this list)
  const { sorted: rows, headerProps } = useSortableRows(data?.rows || [], {
    persistKey: 'pic-conversions', getValue: (r, k) => (k === 'name' ? (r.customer_name || r.pic) : r[k]) })
  const kb = useGridKeyboard({ rows, getKey: getConvKey })
  const co = useColumnOrder('pic.numbers.conversions', CONVERSION_COLUMNS)
  return (
    <div className="space-y-3" data-tour="pic-analytics-conversions">
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <KpiCard label="أصبحوا عملاء" value={fmt(data?.became_pic)} tone="green" />
        <KpiCard label="أصبحوا عملاء واشتروا" value={fmt(data?.became_pic_and_bought)} tone="brand" />
      </div>
      <Explain id="nm-conv" hint="أرقام كلمتنا قبل ما تتسجّل كعملاء، ثم اتسجّلت كعميل جديد في الفترة."
               lines={['«أصبحوا عملاء» = رقم له مكالمة قبل تاريخ تسجيل العميل في SOFTECH، والتسجيل في الفترة المختارة.',
                       '«واشتروا» = بعد التسجيل (أو في يومه) اشترى فعلاً. التحوّل بيتقسّم على الموظف اللي كلّم الرقم وعلى الفرع اللي اشترى منه.']}
               example="رقم اتصل في 3 أكتوبر، اتسجّل عميل في 5 أكتوبر، واشترى في 6 أكتوبر ← أصبح عميل واشترى" />
      <div className="grid lg:grid-cols-2 gap-3">
        <SplitTable title="التحوّل حسب الموظف" firstLabel="الموظف" rows={data?.by_agent || []} getKey={getAgentKey} tour="pic-analytics-conv-agent" gridName="conv_agent" />
        <SplitTable title="التحوّل حسب الفرع" firstLabel="الفرع" rows={data?.by_branch || []} getKey={getBranchKey} tour="pic-analytics-conv-branch" gridName="conv_branch" />
      </div>
      <div className="bg-white rounded-xl border border-gray-200 overflow-hidden">
        <div className="flex items-center justify-between gap-2 px-4 pt-3">
          <h3 className="text-sm font-bold text-gray-700">أرقام تحوّلت إلى عملاء</h3>
          <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
        </div>
        <div {...kb.containerProps} className={`overflow-x-auto ${kb.containerProps.className}`}>
          <table className="w-full text-xs">
            <thead className="bg-gray-50 text-gray-500">
              <tr>
                {co.ordered.map(c => (
                <SortTh key={c.key} {...(c.sort ? headerProps(c.key, c.sort) : {})} className={c.th}
                        colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
              ))}
              </tr>
            </thead>
            <tbody>
              {rows.map(r => {
                const rp = kb.rowProps(r)
                return (
                  <tr key={r.pic} {...rp} className={`border-t border-gray-100 hover:bg-gray-50 ${rp.className}`}>
                    {co.ordered.map(c => <td key={c.key} className={c.td} dir={c.dir}>{c.cell(r)}</td>)}
                  </tr>
                )
              })}
              {rows.length === 0 && <tr><td colSpan={co.ordered.length} className="px-3 py-6 text-center text-gray-400">لا تحوّلات في هذه الفترة</td></tr>}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}

export default function NumbersTab({ params, ready }) {
  const qc = useQueryClient()
  const [page, setPage] = useState(1)
  const [ordering, setOrdering] = useState('')
  const [status, setStatus] = useState({})
  const [label, setLabel] = useState({})

  const list = useQuery({
    queryKey: ['pic-analytics', 'numbers', params, page, ordering],
    queryFn: () => picAnalyticsApi.numbers({ ...params, page, page_size: 50, ...(ordering ? { ordering } : {}) }).then(r => r.data),
    enabled: ready, staleTime: 2 * 60_000, placeholderData: keepPreviousData,
  })
  const conv = useQuery({
    queryKey: ['pic-analytics', 'conversions', params],
    queryFn: () => picAnalyticsApi.conversions(params).then(r => r.data),
    enabled: ready, staleTime: 2 * 60_000, placeholderData: keepPreviousData,
  })
  const mark = (id, ok, text) => setStatus(s => ({ ...s, [id]: { ok, text } }))
  const dial = useMutation({
    mutationFn: id => picAnalyticsApi.numberDial(id).then(r => r.data),
    onSuccess: (d, id) => mark(id, true, d.detail),
    onError: (e, id) => mark(id, false, errText(e, 'تعذّر الاتصال')),
  })
  const doLabel = useMutation({
    mutationFn: ({ id, value }) => picAnalyticsApi.labelNumber({ number_id: id, label: value, note: '' }).then(r => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['pic-analytics'] }),     // the row leaves the list
    onError: (e, { id }) => {
      mark(id, false, errText(e, 'تعذّر التصنيف'))
      setLabel(l => ({ ...l, [id]: '' }))
    },
  })

  const rows = list.data?.rows || []
  const kb = useGridKeyboard({ rows, getKey })
  const { headerProps } = useServerSort(ordering, o => { setOrdering(o); setPage(1) }, { allowed: NUMBER_SORTS })
  const cell = CELL
  const n = (key, label, sort, show) => ({ key, label, sort, th: cell, td: cell, cell: show })
  // built here: the action cell needs this tab's dial / label state
  const columns = [
    { key: 'number', label: 'الرقم', th: R, td: 'px-3 py-2 tabular-nums', dir: 'ltr', cell: r => r.number || '—' },
    n('kind', 'النوع', 'text', r => (r.kind === 'mobile' ? 'موبايل' : 'أرضي')),
    n('calls_in', 'واردة', 'number', r => fmt(r.calls_in)),
    n('calls_out', 'صادرة', 'number', r => fmt(r.calls_out)),
    n('answered', 'تمت الإجابة', 'number', r => fmt(r.answered)),
    n('missed', 'فائتة', 'number', r => fmt(r.missed)),
    n('first_call', 'أول مكالمة', 'date', r => fmtDateTime(r.first_call)),
    n('last_call', 'آخر مكالمة', 'date', r => fmtDateTime(r.last_call)),
    { key: 'last_agent', label: 'آخر موظف', sort: 'text', th: R, td: 'px-3 py-2',
      cell: r => (r.last_agent ? (r.last_agent.staff_name || r.last_agent.pbx_name || r.last_agent.agent_ext) : '—') },
    n('talk_seconds', 'وقت الحديث', 'number', r => fmtDuration(r.talk_seconds)),
    { key: 'action', label: 'إجراء', pinned: true, th: R, td: 'px-3 py-2', cell: r => {
      const st = status[r.number_id]
      return (<>
        <div className="flex gap-1.5 flex-wrap items-center">
          <button className="btn-secondary text-xs py-1" disabled={dial.isPending && dial.variables === r.number_id}
                  onClick={() => dial.mutate(r.number_id)}>📞 اتصل</button>
          <select className="input text-xs py-1" value={label[r.number_id] || ''}
                  onChange={e => {
                    const v = e.target.value
                    setLabel(l => ({ ...l, [r.number_id]: v }))
                    if (v) doLabel.mutate({ id: r.number_id, value: v })
                  }}>
            <option value="">ليس عميلاً…</option>
            {LABELS.map(([k, t]) => <option key={k} value={k}>{t}</option>)}
          </select>
        </div>
        {st && <p className={`mt-1 text-xs ${st.ok ? 'text-green-700' : 'text-red-700'}`}>{st.text}</p>}
      </>)
    } },
  ]
  const co = useColumnOrder('pic.numbers', columns)
  return (
    <div className="space-y-4">
      <div className="bg-white rounded-xl border border-gray-200 overflow-hidden" data-tour="pic-analytics-numbers-grid">
        <div className="flex items-center justify-between gap-2 px-4 pt-3">
          <h3 className="text-sm font-bold text-gray-700">أرقام لا ترتبط بأي عميل</h3>
          <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
        </div>
        <Explain id="nm-list" className="px-4 pb-1"
                 hint="أرقام اتصلت بينا أو اتصلنا بيها ومش مسجّلة على أي عميل (PIC) — ممكن تبقى عملاء جدد."
                 lines={['الصف = رقم واحد بمكالماته في الفترة. «النوع» موبايل أو أرضي. الأرقام المشتركة بين عملاء، ومكالمات التحويل، مش بتظهر هنا.',
                         'لو الرقم مش عميل (موظف، مورد، فرع، طبيب، مزعج) صنّفه فيختفي من هنا ومن الفائتة — وتقدر ترجّعه من «الأرقام المصنّفة».',
                         'لما العميل يتسجّل في SOFTECH، مكالماته القديمة بتتربط بيه تلقائياً بعد المزامنة وبيظهر في «التحوّل» فوق.']} />
        <div {...kb.containerProps} className={`overflow-x-auto ${kb.containerProps.className}`}>
          <table className="w-full text-xs">
            <thead className="bg-gray-50 text-gray-500">
              <tr>
                {co.ordered.map(c => (
                <SortTh key={c.key} {...(c.sort ? headerProps(c.key, c.sort) : {})} className={c.th}
                        colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
              ))}
              </tr>
            </thead>
            <tbody>
              {rows.map(r => {
                const rp = kb.rowProps(r)
                return (
                  <tr key={r.number_id} {...rp} className={`border-t border-gray-100 hover:bg-gray-50 align-top ${rp.className}`}>
                    {co.ordered.map(c => <td key={c.key} className={c.td} dir={c.dir}>{c.cell(r)}</td>)}
                  </tr>
                )
              })}
              {rows.length === 0 && <tr><td colSpan={co.ordered.length} className="px-3 py-6 text-center text-gray-400">لا أرقام جديدة</td></tr>}
            </tbody>
          </table>
        </div>
        <Pager count={list.data?.count || 0} page={page} onPage={setPage} noun="رقم" />
      </div>
      <Conversions data={conv.data} />
      <Labelled />
    </div>
  )
}
