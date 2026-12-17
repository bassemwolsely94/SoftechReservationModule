/**
 * Problems tab (المشكلات) of /data-health: open data problems as counts only, with the change since the
 * previous measurement, who owns each, and a link to the screen where it is fixed. Nothing is fixed here.
 */
import { Fragment, cloneElement } from 'react'
import useColumnOrder from '../../hooks/useColumnOrder'
import ColumnOrderReset from '../../components/ColumnOrderReset'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { dataHealthApi } from '../../api/client'
import useSortableRows from '../../hooks/useSortableRows'
import SortTh from '../../components/SortTh'
import { TD, TH, errText, fmtDate, fmtInt } from './format'

function Change({ value }) {
  if (value == null || value === 0) return <span className="text-gray-400">—</span>
  // more open problems is worse
  return <span className={value > 0 ? 'text-red-600' : 'text-emerald-700'} dir="ltr">{value > 0 ? `+${fmtInt(value)}` : fmtInt(value)}</span>
}

export default function ProblemsTab({ refreshing }) {
  const q = useQuery({
    queryKey: ['data-health', 'problems'],
    queryFn: () => dataHealthApi.problems().then(r => r.data),
    refetchInterval: refreshing ? 4000 : false,
  })
  const rows = q.data?.problems || []
  const { sorted, headerProps: h } = useSortableRows(rows, { persistKey: 'data-health-problems' })

  const co = useColumnOrder('data_health.problems', [{ key: 'label_ar' }, { key: 'count' }, { key: 'change' }, { key: 'owner_role_ar' }, { key: 'note' }, { key: 'link', pinned: true }])
  const heads = {
    label_ar: <SortTh {...h('label_ar', 'text')} className={TH}>المشكلة</SortTh>,
    count: <SortTh {...h('count', 'number')} className={TH}>العدد</SortTh>,
    change: <SortTh {...h('change', 'number')} className={TH}>التغير</SortTh>,
    owner_role_ar: <SortTh {...h('owner_role_ar', 'text')} className={TH}>المسؤول</SortTh>,
    note: <SortTh className={TH}>ملاحظة</SortTh>,
    link: <SortTh className={TH}><span className="sr-only">رابط</span></SortTh>,
  }
  if (q.isLoading) return <p className="text-sm text-gray-500">جارٍ التحميل…</p>
  if (q.isError) return <p className="text-sm text-red-600">{errText(q.error)}</p>
  return (
    <div className="space-y-3">
      <p className="text-xs text-gray-500">
        أعداد فقط، من آخر قياس ({fmtDate(q.data.as_of, true)}). هذه الشاشة لا تصلح شيئًا: الإصلاح من الشاشة المرتبطة.
        «—» في العدد يعني أن هذا العدد لم يُحسب في آخر قياس.
        {' '}<ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
      </p>
      <div className="card p-0 overflow-x-auto" data-tour="data-health-main-problems">
        <table className="w-full">
          <thead className="bg-gray-50"><tr>
            {co.ordered.map(c => cloneElement(heads[c.key], { key: c.key, colProps: co.colProps(c.key), dropTarget: co.dropTarget }))}
          </tr></thead>
          <tbody className="divide-y divide-gray-100">
            {sorted.map(p => {
              const cells = {
                label_ar: (
                <td className={TD}>{p.label_ar}</td>
                ),
                count: (
                <td className={`${TD} tabular-nums font-semibold`}>{fmtInt(p.count)}</td>
                ),
                change: (
                <td className={`${TD} tabular-nums`}><Change value={p.change} /></td>
                ),
                owner_role_ar: (
                <td className={TD}>{p.owner_role_ar}</td>
                ),
                note: (
                <td className={`${TD} text-xs text-gray-500`}>{p.note_ar || ''}</td>
                ),
                link: (
                <td className={TD}>
                  {p.link ? <Link to={p.link} className="text-brand-700 hover:underline text-xs whitespace-nowrap">فتح الشاشة</Link> : null}
                </td>
                ),
              }
              return (
              <tr key={p.key}>
                {co.ordered.map(c => <Fragment key={c.key}>{cells[c.key]}</Fragment>)}
              </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}
