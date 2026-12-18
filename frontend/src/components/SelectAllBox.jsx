// Wave 2a — the header checkbox of a selectable table: ☐ none · ▣ some · ☑ all (state from useRowSelection).
export default function SelectAllBox({ selection, label = 'تحديد الكل', className = '' }) {
  return <input type="checkbox" className={className} {...selection.headerProps} aria-label={label} />
}
