/**
 * GroupTable — one table for branches / salespeople / channels / categories (doc 33 §6).
 * Rows come from the server as {rows, total}; GP is shown only when the rows carry it.
 */
import useGridKeyboard from '../../hooks/useGridKeyboard'
import useSortableRows from '../../hooks/useSortableRows'
import useColumnOrder from '../../hooks/useColumnOrder'
import SortTh from '../SortTh'
import ColumnOrderReset from '../ColumnOrderReset'
import { fmt } from './KpiCards'
import Explain from './Explain'

const getKey = r => r.key
// one saved column order per group table (the page shows several); `gridKey` overrides
const GROUP_KEYS = { 'الفرع': 'branches', 'البائع': 'sales', 'القناة': 'channels', 'الفئة': 'categories' }
const CELL = 'px-3 py-2 tabular-nums'
const GP_TITLE = 'إجمالي الربح = مجموع (إيراد السطر − تكلفته) على القنوات المحسوبة في الربح، بدون أصناف زي العبوات المجانية — نفس قواعد لوحة KPI. الهامش = الربح ÷ إيراد القنوات دي (مش ÷ صافي المبيعات)'

function groupColumns(firstLabel, hasGp) {
  const n = (key, label, title, digits) => ({ key, label, title, type: 'number', th: CELL, td: CELL,
                                              cell: r => fmt(r[key], digits) })
  return [
    { key: 'label', label: firstLabel, type: 'text', th: 'px-3 py-2 text-right', td: 'px-3 py-2 font-medium text-gray-800',
      totalTd: 'px-3 py-2', cell: r => r.label },
    n('distinct_pics', 'عملاء', 'عدد العملاء (PIC) المميّزين اللي اشتروا من هنا في الفترة'),
    n('new', 'جدد', 'أول شراء ليهم في الفترة، والكود اتسجل في SOFTECH قبل بداية الفترة بـ30 يوم أو أقل'),
    n('returning', 'عائدون', 'اشتروا في الفترة وليسوا جدد'),
    n('reactivated', 'مُعاد تنشيطهم', 'عائدون ورجعوا بعد سنة أو أكتر من غير شراء'),
    n('visits', 'زيارات', 'فواتير العميل في نفس اليوم = زيارة واحدة'),
    n('net', 'صافي', 'صافي المبيعات بعد المرتجعات'),
    ...(hasGp ? [n('gp', 'الربح', GP_TITLE)] : []),
    n('basket_net', 'سلة (صافي)', 'صافي المبيعات ÷ الزيارات', 2),
    n('units_per_visit', 'أصناف/زيارة', 'متوسط عدد الوحدات في الزيارة', 2),
    n('lines_per_visit', 'سطور لكل زيارة', 'متوسط عدد سطور الفاتورة في الزيارة', 2),
  ]
}

export default function GroupTable({ data, title, note, firstLabel = 'الاسم', explain, gridKey }) {
  const allRows = data?.rows || []
  const { sorted: rows, headerProps } = useSortableRows(allRows, { persistKey: `pic-group-${title || firstLabel}` })
  const total = data?.total
  const hasGp = allRows.some(r => 'gp' in r) || (total && 'gp' in total)
  const kb = useGridKeyboard({ rows, getKey })
  const co = useColumnOrder(gridKey || `pic.groups.${GROUP_KEYS[firstLabel] || 'other'}`, groupColumns(firstLabel, hasGp))
  return (
    <div className="bg-white rounded-xl border border-gray-200 overflow-hidden">
      {(title || co.isCustom) && (
        <div className="flex items-center justify-between gap-2 px-4 pt-3">
          {title ? <h3 className="text-sm font-bold text-gray-700">{title}</h3> : <span />}
          <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
        </div>
      )}
      {explain && <Explain className="px-4 pt-1 pb-1" {...explain} />}
      <div {...kb.containerProps} className={`overflow-x-auto ${kb.containerProps.className}`}>
        <table className="w-full text-xs">
          <thead className="bg-gray-50 text-gray-500">
            <tr>
              {co.ordered.map(c => (
                <SortTh key={c.key} {...headerProps(c.key, c.type)} className={c.th} title={c.title}
                        colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(r => {
              const rp = kb.rowProps(r)
              return (
                <tr key={r.key} {...rp} className={`border-t border-gray-100 hover:bg-gray-50 ${rp.className}`}>
                  {co.ordered.map(c => <td key={c.key} className={c.td}>{c.cell(r)}</td>)}
                </tr>
              )
            })}
            {total && (
              <tr className="border-t-2 border-gray-300 bg-gray-50 font-bold">
                {co.ordered.map(c => <td key={c.key} className={c.totalTd || c.td}>{c.cell(total)}</td>)}
              </tr>
            )}
            {rows.length === 0 && (
              <tr><td colSpan={co.ordered.length} className="px-3 py-6 text-center text-gray-400">لا بيانات</td></tr>
            )}
          </tbody>
        </table>
      </div>
      {note && <p className="text-xs text-gray-400 px-4 py-2">{note}</p>}
    </div>
  )
}
