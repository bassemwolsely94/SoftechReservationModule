// Wave 2a — slim sticky strip under a selectable table: «n محدد من total», the screen's bulk actions,
// «إلغاء التحديد». Not a modal. With no ticks it only carries the filter-cleared note (or nothing).
// z 22: over the sticky column titles (20), under page headers (25) and menus (30 and up).
// `shownOnly`: more rows exist than are loaded, so «تحديد الظاهر» ticks the loaded rows only and says «المعروض».
export default function SelectionBar({ selection, testId = 'selection-bar', shownOnly = false, children }) {
  // `label` lets a screen with its own selection (reconciliation candidates) word the count itself.
  const { count, total, clear, selectVisible, clearedNote, label } = selection
  if (count === 0) {
    if (!clearedNote) return null
    return (
      <div role="status" data-testid={testId} className="sticky bottom-0 z-[22] border-t border-gray-200 bg-white/90 px-3 py-1.5 text-xs text-gray-500 backdrop-blur">
        {clearedNote}
      </div>
    )
  }
  return (
    <div role="region" aria-label="التحديد" data-testid={testId}
      className="sticky bottom-0 z-[22] flex flex-wrap items-center gap-2 border-t border-gray-200 bg-white/90 px-3 py-1.5 text-sm backdrop-blur">
      <span className="font-medium text-gray-700">{label ?? `${count} محدد من ${total}`}</span>
      {selectVisible && count < total && (
        <button type="button" onClick={selectVisible} className="text-xs text-brand-600 underline hover:text-brand-800">
          {shownOnly ? 'تحديد المعروض' : 'تحديد الظاهر'} ({total})
        </button>
      )}
      {children}
      <button type="button" onClick={clear} className="ms-auto text-xs text-gray-500 hover:text-gray-700">إلغاء التحديد</button>
    </div>
  )
}
