/**
 * ProfitLossPage.jsx
 * Route: /finance/pnl
 *
 * P&L Statement — Revenue → COGS → Gross Profit → Expenses → Net Profit
 * Cost of sales is SOFTECH's own (Σ qty × cost price, sales − returns); net purchases is a memo line only.
 * Net revenue is VAT-exclusive the SOFTECH way, while gross sales and returns are VAT-inclusive.
 * When the month's SOFTECH cost is not synced yet the server sends the profit figures blank (null) and a
 * cost_basis_label, which is shown in their place.
 */

import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { financeApi } from '../api/client'
import DataFreshnessBar from '../components/DataFreshnessBar'
import useAuthStore from '../store/authStore'

const fmt  = (n, d = 0) => (n === null || n === undefined ? '—'
  : parseFloat(n || 0).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d }))
const pct  = (n, d = 1) => (n === null || n === undefined ? '' : `${fmt(n, d)}%`)
const withPct = (v, p) => (v === null || v === undefined ? '—' : `${fmt(v)}  (${pct(p)})`)
/** A loss in brackets, a gain as is. */
const signed = v => (parseFloat(v) < 0 ? `(${fmt(Math.abs(parseFloat(v)))})` : fmt(v))
const tone = v => (v === null || v === undefined ? undefined : parseFloat(v) >= 0 ? 'green' : 'red')

function PnlRow({ label, value, indent = 0, bold = false, separator = false, color }) {
  const colorClass = color === 'green' ? 'text-green-700'
    : color === 'red'   ? 'text-red-600'
    : color === 'blue'  ? 'text-blue-700'
    : 'text-gray-800'

  return (
    <>
      {separator && <tr><td colSpan={2} className="py-2"><div className="border-t border-gray-200" /></td></tr>}
      <tr className="hover:bg-gray-50">
        <td className={`px-4 py-2 text-sm ${bold ? 'font-semibold' : ''} ${colorClass}`}
            style={{ paddingRight: `${16 + indent * 16}px` }}>
          {label}
        </td>
        <td className={`px-4 py-2 text-sm text-left ${bold ? 'font-semibold' : ''} ${colorClass}`}>
          {value}
        </td>
      </tr>
    </>
  )
}

export default function ProfitLossPage() {
  const { user } = useAuthStore()
  const today = new Date()
  const [year,  setYear]  = useState(today.getFullYear())
  const [month, setMonth] = useState(today.getMonth() + 1)

  const MONTHS_AR = ['يناير','فبراير','مارس','أبريل','مايو','يونيو','يوليو','أغسطس','سبتمبر','أكتوبر','نوفمبر','ديسمبر']
  const YEARS     = Array.from({ length: 5 }, (_, i) => today.getFullYear() - i)

  const { data, isLoading, isError } = useQuery({
    queryKey: ['finance-pnl', year, month],
    queryFn:  () => financeApi.pnl({ year, month }).then(r => r.data),
    staleTime: 60_000,
  })

  return (
    <div className="space-y-5" dir="rtl">
      {/* Controls */}
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="text-base font-semibold text-gray-700">قائمة الأرباح والخسائر</h2>
        <div data-tour="finance-pnl-period" className="flex gap-2 mr-auto">
          <select value={year} onChange={e => setYear(Number(e.target.value))}
            className="border rounded-lg px-3 py-1.5 text-sm">
            {YEARS.map(y => <option key={y} value={y}>{y}</option>)}
          </select>
          <select value={month} onChange={e => setMonth(Number(e.target.value))}
            className="border rounded-lg px-3 py-1.5 text-sm">
            {MONTHS_AR.map((m, i) => <option key={i+1} value={i+1}>{m}</option>)}
          </select>
        </div>
      </div>

      <DataFreshnessBar domains={['finance_pl']}
        canEdit={user?.is_staff || user?.role === 'admin'}
        onRefresh={() => financeApi.triggerSync({})} />

      {isLoading && <div className="text-center py-16 text-gray-400 animate-pulse">جارٍ التحميل…</div>}
      {isError   && <div className="bg-red-50 border border-red-200 rounded-xl p-4 text-red-700 text-sm">تعذّر التحميل. قم بتشغيل المزامنة أولاً.</div>}

      {data && !isLoading && (
        <div className="bg-white rounded-xl border border-gray-200 overflow-hidden max-w-2xl">
          {/* Header */}
          <div data-tour="finance-pnl-header" className="bg-green-700 text-white px-4 py-3">
            <div className="font-bold text-base">قائمة الأرباح والخسائر</div>
            <div className="text-sm text-green-200">
              {data.period} — {data.branch || 'موحد (جميع الفروع)'}
            </div>
          </div>

          <table data-tour="finance-pnl-statement" className="w-full">
            <tbody>
              {/* Revenue */}
              <PnlRow label="الإيرادات" bold separator />
              <PnlRow label="إجمالي المبيعات (شامل الضريبة)" value={fmt(data.revenue?.gross_revenue)} indent={1} />
              <PnlRow label="المرتجعات (شاملة الضريبة)"     value={`(${fmt(data.revenue?.returns_value)})`} indent={1} color="red" />
              <PnlRow label="صافي الإيرادات — بدون ضريبة (بطريقة سوفتيك)" value={fmt(data.revenue?.net_revenue)} indent={1} bold color="blue" />

              {/* Cost of sales — SOFTECH's own */}
              <PnlRow label="تكلفة المبيعات (سوفتيك)"
                value={data.cogs?.cogs === null || data.cogs?.cogs === undefined
                  ? (data.cost_basis_label || '—') : `(${fmt(data.cogs.cogs)})`}
                indent={1} bold color={data.cogs?.cogs === null || data.cogs?.cogs === undefined ? undefined : 'red'} />

              {/* Gross Profit = net revenue − cost of sales */}
              <PnlRow label="إجمالي الربح"
                value={withPct(data.gross_profit, data.gross_margin_pct)}
                bold separator
                color={tone(data.gross_profit)}
              />

              {/* Stock losses no gross-profit figure contains — computed by the server, report only */}
              {data.losses && (
                <>
                  <PnlRow label="خسائر المخزون (للعلم — لا تدخل في الربح التشغيلي تحت)" separator />
                  {data.losses.lines.map(l => (
                    <PnlRow key={l.code} label={l.label} value={signed(l.amount)} indent={1}
                      color={parseFloat(l.amount) < 0 ? 'red' : undefined} />
                  ))}
                  <PnlRow label={data.losses.label}
                    value={withPct(data.losses.gross_profit_after_losses, data.losses.margin_pct)}
                    indent={1} bold color={tone(data.losses.gross_profit_after_losses)} />
                  {data.losses.expired_on_books !== null && (
                    <PnlRow label="منتهي الصلاحية ولسه على الدفاتر (رصيد، غير مخصوم)"
                      value={fmt(data.losses.expired_on_books)} indent={1} />
                  )}
                </>
              )}

              {/* Expenses */}
              <PnlRow label="المصروفات التشغيلية" bold separator />
              <PnlRow label="الرواتب"              value={fmt(data.expenses?.payroll)}    indent={1} />
              <PnlRow label="الإيجارات"            value={fmt(data.expenses?.rent)}       indent={1} />
              <PnlRow label="المرافق"              value={fmt(data.expenses?.utilities)}  indent={1} />
              <PnlRow label="مصروفات أخرى"        value={fmt(data.expenses?.other)}      indent={1} />
              <PnlRow label="إجمالي المصروفات"     value={`(${fmt(data.expenses?.total)})`} indent={1} bold color="red" />

              {/* Profits */}
              <PnlRow label="الربح التشغيلي" value={fmt(data.operating_profit)} bold separator
                color={tone(data.operating_profit)} />
              <PnlRow label="EBITDA"         value={fmt(data.ebitda)} indent={1} />
              <PnlRow label="صافي الربح"
                value={withPct(data.net_profit, data.net_margin_pct)}
                bold separator
                color={tone(data.net_profit)}
              />

              {/* Memo — purchases are not the cost of sales (branches are stocked by transfer) */}
              <PnlRow label="للعلم: المشتريات (ليست تكلفة المبيعات)" separator />
              <PnlRow label="إجمالي المشتريات"    value={fmt(data.cogs?.total_purchases)} indent={1} />
              <PnlRow label="مرتجعات المشتريات"   value={`(${fmt(data.cogs?.total_purchase_returns)})`} indent={1} />
              <PnlRow label="صافي المشتريات"      value={fmt(data.cogs?.net_purchases)} indent={1} />
            </tbody>
          </table>

          {data.losses && (
            <div className="border-t border-gray-200 bg-gray-50 px-4 py-2 text-xs text-gray-600" data-tour="finance-pnl-losses">
              خسائر المخزون بتكلفة سوفتيك، محسوبة حتى {data.losses.through}. لا تغيّر إجمالي الربح ولا صافي الربح.
            </div>
          )}

          {data.cost_basis && data.cost_basis !== 'softech' && (
            <div className="border-t border-red-200 bg-red-50 px-4 py-2 text-xs text-red-700" data-tour="finance-pnl-cost-basis">
              {data.cost_basis_label} — مجمل الربح وصافي الربح غير معروضين لهذا الشهر حتى تُزامن تكلفة المبيعات من سوفتيك.
            </div>
          )}

          {!data.is_complete && (
            <div className="border-t border-amber-200 bg-amber-50 px-4 py-2 text-xs text-amber-700" data-tour="finance-pnl-incomplete">
              ⚠ بيانات جزئية — بعض مصادر البيانات لم تُزامن بعد
            </div>
          )}
        </div>
      )}
    </div>
  )
}
