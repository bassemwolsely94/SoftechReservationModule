/**
 * ColumnOrderReset — the one small «استعادة الترتيب» link shown only while a grid's column order
 * differs from its default (useColumnOrder `isCustom`). No modal, no confirm: one click resets.
 *
 *   <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
 */
export default function ColumnOrderReset({ isCustom, reset, className = '' }) {
  if (!isCustom) return null
  return (
    <button type="button" onClick={reset} data-tour="grid-columns-reset"
            title="إرجاع الأعمدة إلى ترتيبها الأصلي"
            className={`text-xs text-brand-700 hover:underline bg-transparent p-0 ${className}`}>
      استعادة الترتيب
    </button>
  )
}
