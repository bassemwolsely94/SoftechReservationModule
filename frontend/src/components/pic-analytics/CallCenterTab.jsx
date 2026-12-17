/**
 * CallCenterTab — «مركز الاتصال» (doc 33 §7). Management only: one row per call-center agent
 * extension plus the team's new-PICs-sold card. All numbers come from the server.
 */
import useGridKeyboard from '../../hooks/useGridKeyboard'
import useSortableRows from '../../hooks/useSortableRows'
import useColumnOrder from '../../hooks/useColumnOrder'
import SortTh from '../SortTh'
import ColumnOrderReset from '../ColumnOrderReset'
import { KpiCard, fmt, fmtDuration } from './KpiCards'
import Explain from './Explain'

const getKey = r => r.agent_ext
const getValue = (r, k) => (k === 'name' ? (r.staff_name || r.pbx_name || '') : r[k])
const CELL = 'px-3 py-2 tabular-nums'
const pct = v => (v == null ? '—' : `${fmt(v, 1)}%`)
const n = (key, label, cell = r => fmt(r[key])) => ({ key, label, type: 'number', th: CELL, td: CELL, cell })
const COLUMNS = [
  { key: 'name', label: 'الموظف', type: 'text', th: 'px-3 py-2 text-right', td: 'px-3 py-2 font-medium text-gray-800',
    cell: r => r.staff_name || r.pbx_name || '—' },
  n('agent_ext', 'الداخلي', r => r.agent_ext),
  n('calls_in', 'واردة'),
  n('calls_out', 'صادرة'),
  n('answered', 'تمت الإجابة'),
  n('talk_seconds', 'وقت الحديث', r => fmtDuration(r.talk_seconds)),
  n('pics_reached', 'عملاء تم الوصول إليهم'),
  n('call_to_purchase_pct', 'مكالمة ← شراء %', r => pct(r.call_to_purchase_pct)),
  n('call_to_purchase_same_day_pct', 'شراء نفس اليوم %', r => pct(r.call_to_purchase_same_day_pct)),
  { ...n('new_pics_sold', 'عملاء جدد باعهم'),
    tdTitle: r => (r.new_pics_sold == null ? 'الرقم الداخلي غير مرتبط بموظف له كود سوفتك' : undefined) },
  n('unanswered_out', 'صادرة بلا رد'),
  n('avg_attempts_to_reach', 'متوسط المحاولات', r => fmt(r.avg_attempts_to_reach, 2)),
  n('not_reached', 'لم يُوصل إليهم'),
]

export default function CallCenterTab({ data }) {
  const { sorted: rows, headerProps } = useSortableRows(data?.rows || [], { getValue, persistKey: 'pic-call-center' })
  const kb = useGridKeyboard({ rows, getKey })
  const co = useColumnOrder('pic.call_center', COLUMNS)
  const th = data?.thresholds || {}
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3" data-tour="pic-analytics-calls-team">
        <KpiCard label="عملاء جدد باعها الفريق" value={fmt(data?.team_new_pics_sold)} tone="green"
                 sub="بكود البائع في الإعدادات" />
      </div>
      <Explain id="cc-table" hint="سطر لكل رقم داخلي لموظف في مركز الاتصال، عن مكالمات الفترة (بدون مكالمات التحويل)."
               lines={[
                 `مكالمة ← شراء %: من المكالمات المُجابة مع عملاء، كام نسبة اللي اشترى صاحبها خلال ${th.purchase_days ?? '—'} أيام. «شراء نفس اليوم %» = اشترى في نفس يوم المكالمة.`,
                 'عملاء تم الوصول إليهم = عملاء مميّزين ردّ عليهم الموظف. متوسط المحاولات = كام اتصال صادر لنفس الرقم في اليوم لحد ما رد. لم يُوصل إليهم = أرقام ما ردّتش خلال اليوم.',
                 'عملاء جدد باعهم: عملاء أول شراء لهم في الفترة بفاتورة بكود البائع المربوط بالموظف (— لو الرقم الداخلي غير مرتبط بموظف له كود). بطاقة الفريق = كل فواتير أكواد البائعين المحددة في إعدادات الكول سنتر، وممكن تختلف عن مجموع الصفوف (الصف بيعتمد على كود الموظف المربوط بالرقم الداخلي).',
                 'المكالمة على رقم مشترك بين أكتر من PIC بتتحسب مرة واحدة على أحدث مشترٍ.',
               ]}
               example={`موظف رد على 40 مكالمة لعملاء، و12 منهم اشتروا خلال ${th.purchase_days ?? '—'} أيام ← 30%`} />
      <div className="bg-white rounded-xl border border-gray-200 overflow-hidden" data-tour="pic-analytics-calls-grid">
        {co.isCustom && <div className="px-4 pt-2 text-left"><ColumnOrderReset isCustom={co.isCustom} reset={co.reset} /></div>}
        <div {...kb.containerProps} className={`overflow-x-auto ${kb.containerProps.className}`}>
          <table className="w-full text-xs">
            <thead className="bg-gray-50 text-gray-500">
              <tr>
                {co.ordered.map(c => (
                  <SortTh key={c.key} {...headerProps(c.key, c.type)} className={c.th}
                          colProps={co.colProps(c.key)} dropTarget={co.dropTarget}>{c.label}</SortTh>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map(r => {
                const rp = kb.rowProps(r)
                return (
                  <tr key={r.agent_ext} {...rp} className={`border-t border-gray-100 hover:bg-gray-50 ${rp.className}`}>
                    {co.ordered.map(c => <td key={c.key} className={c.td} title={c.tdTitle?.(r)}>{c.cell(r)}</td>)}
                  </tr>
                )
              })}
              {rows.length === 0 && <tr><td colSpan={co.ordered.length} className="px-3 py-6 text-center text-gray-400">لا مكالمات في هذه الفترة</td></tr>}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
