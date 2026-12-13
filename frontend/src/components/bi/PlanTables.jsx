/** The four monthly tables of a plan run (income statement, cash flow, short balance sheet, bank ratios). Figures
 *  arrive as strings from the stored run and are shown as they are; picking the months of a year is the only
 *  thing done here. */
import { MONTHS_AR, RatioCell, money } from './shared'

const IS_ROWS = [['net_sales', 'المبيعات الصافية'], ['cost_of_sales', 'تكلفة المبيعات'], ['gross_profit', 'مجمل الربح', 1],
  ['other_revenue', 'إيرادات أخرى'], ['interest_income', 'فوائد دائنة'], ['capital_gains', 'أرباح رأسمالية'],
  ['general_expenses', 'مصروفات عمومية'], ['selling_expenses', 'مصروفات بيع وتوزيع'], ['depreciation', 'الإهلاك'],
  ['operating_expenses', 'مصروفات تشغيل'], ['financing_expenses', 'مصروفات تمويل'], ['unclassified', 'غير مصنف'],
  ['income_tax', 'ضريبة الدخل'], ['net_profit', 'صافي الربح', 1]]
const CF_ROWS = [['cash_open', 'النقدية أول الشهر'], ['net_profit', 'صافي الربح'], ['depreciation', 'الإهلاك'],
  ['change_inventory', '(−) التغير في المخزون'], ['change_receivables', '(−) التغير في العملاء'], ['change_payables', '(+) التغير في الموردين'],
  ['capex', '(−) الإنفاق الرأسمالي'], ['draws', '(+) سحوبات التسهيلات'], ['repayments', '(−) السداد'], ['drawings', 'مسحوبات الملاك (−)'],
  ['net_cash_flow', 'صافي التدفق النقدي', 1], ['cash_close', 'النقدية آخر الشهر', 1]]
const BS_ROWS = [['cash', 'النقدية'], ['inventory', 'المخزون'], ['receivables', 'العملاء'], ['other_current_assets', 'أصول متداولة أخرى'],
  ['fixed_assets_net', 'الأصول الثابتة (صافي)'], ['other_assets', 'أصول أخرى'], ['payables', 'الموردون'],
  ['short_term_debt', 'ديون قصيرة الأجل'], ['long_term_debt', 'ديون طويلة الأجل'], ['other_liabilities', 'خصوم أخرى'], ['equity', 'حقوق الملكية']]
const RATIO_ROWS = [['dscr', 'DSCR (تغطية خدمة الدين)', 'ratio'], ['interest_cover', 'تغطية الفوائد', 'ratio'],
  ['debt_ebitda', 'الدين / EBITDA', 'ratio'], ['utilisation_pct', 'نسبة الاستخدام %', 'ratio'], ['current_ratio', 'نسبة التداول', 'ratio'], ['stock_days', 'أيام المخزون'],
  ['receivable_days', 'أيام التحصيل'], ['supplier_days', 'أيام السداد للموردين'], ['cash_cycle', 'دورة النقدية (يوم)']]

function Head({ title, idx, months, extra }) {
  return (
    <thead className="bg-gray-50 text-gray-600"><tr>
      <th className="text-start px-3 py-2 sticky start-0 bg-gray-50">{title}</th>
      {idx.map(i => <th key={i} className="px-3 py-2 text-end whitespace-nowrap">{MONTHS_AR[months[i][1] - 1]}</th>)}
      {extra && <th className="px-3 py-2 text-end whitespace-nowrap">{extra}</th>}
    </tr></thead>
  )
}

const rowCls = (bold) => `border-t border-gray-100 ${bold ? 'font-semibold bg-gray-50' : ''}`

function Wrap({ title, children, hint }) {
  return (
    <section className="space-y-1">
      <h4 className="text-sm font-semibold text-gray-700">{title}</h4>
      <div className="overflow-x-auto bg-white rounded-xl border border-gray-200"><table className="min-w-full text-sm">{children}</table></div>
      {hint && <div className="text-xs text-gray-400">{hint}</div>}
    </section>
  )
}

export function IncomeTable({ block, months, idx, yearTotals }) {
  return (
    <Wrap title="قائمة الدخل">
      <Head title="البند" idx={idx} months={months} extra={yearTotals ? 'السنة' : null} />
      <tbody>
        {IS_ROWS.filter(([k]) => block[k] !== undefined).map(([k, label, bold]) => (
          <tr key={k} className={rowCls(bold)}>
            <td className="px-3 py-1.5 sticky start-0 bg-white whitespace-nowrap">{label}</td>
            {idx.map(i => <td key={i} className="px-3 py-1.5 text-end tabular-nums">{money(block[k][i])}</td>)}
            {yearTotals && <td className="px-3 py-1.5 text-end tabular-nums font-semibold">{money(yearTotals[k])}</td>}
          </tr>
        ))}
      </tbody>
    </Wrap>
  )
}

export function SeriesTable({ title, rows, block, months, idx, hint }) {
  return (
    <Wrap title={title} hint={hint}>
      <Head title="البند" idx={idx} months={months} />
      <tbody>
        {rows.filter(([k]) => block[k] !== undefined).map(([k, label, bold]) => (   // a key an older engine did not store is left out, never zero-filled

          <tr key={k} className={rowCls(bold)}>
            <td className="px-3 py-1.5 sticky start-0 bg-white whitespace-nowrap">{label}</td>
            {idx.map(i => <td key={i} className="px-3 py-1.5 text-end tabular-nums">{money(block[k][i])}</td>)}
          </tr>
        ))}
      </tbody>
    </Wrap>
  )
}

export const CASH_FLOW_ROWS = CF_ROWS
export const BALANCE_ROWS = BS_ROWS

export function RatiosTable({ ratios, months, idx }) {
  return (
    <Wrap title="النسب البنكية">
      <Head title="النسبة" idx={idx} months={months} />
      <tbody>
        {RATIO_ROWS.filter(([k]) => idx.length === 0 || ratios[idx[0]][k] !== undefined).map(([k, label, kind]) => (
          <tr key={k} className="border-t border-gray-100">
            <td className="px-3 py-1.5 sticky start-0 bg-white whitespace-nowrap">{label}</td>
            {idx.map(i => (
              <td key={i} className="px-3 py-1.5 text-end">
                {kind === 'ratio' ? <RatioCell cell={ratios[i][k]} breaches={(ratios[i].breaches || []).filter(b => (b.ratio === 'utilisation' ? 'utilisation_pct' : b.ratio) === k)} /> : <span className="tabular-nums">{money(ratios[i][k])}</span>}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </Wrap>
  )
}
