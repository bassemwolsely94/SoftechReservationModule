/**
 * SortTh — a sortable column header: <th aria-sort> holding a full-width button (Enter / Space
 * work natively) with the label and the shared SortIcon. Spread `headerProps(key, type)` from
 * useSortableRows / useServerSort. Without `onSort` it renders a plain <th> (unsortable column).
 *
 *   <SortTh {...headerProps('net', 'number')} className="px-3 py-2" title="…">صافي</SortTh>
 *
 * Movable columns: pass `colProps={co.colProps(key)}` and `dropTarget={co.dropTarget}` from
 * useColumnOrder — the header becomes draggable (grab cursor + grip) and shows a brand line on its
 * inline-start edge while another header is dragged over it.
 */
import { SortIcon } from './DataTable'

// Enter / Space belong to the sort button, never to a surrounding useGridKeyboard grid
const keep = e => { if (e.key === 'Enter' || e.key === ' ') e.stopPropagation() }

// Column-order props from useColumnOrder: draggable header + a drop marker on the target
function orderProps(colProps, dropTarget, className) {
  if (!colProps) return { className }
  const target = dropTarget != null && dropTarget === colProps['data-col']
  const cls = [className, colProps.draggable ? 'group cursor-grab active:cursor-grabbing' : '',
               target ? 'border-s-2 border-s-brand-600' : ''].filter(Boolean).join(' ')
  return { ...colProps, className: cls, ...(target ? { 'data-drop-target': 'true' } : {}) }
}

export default function SortTh({ active = false, dir, onSort, ariaSort, className = '', title, children,
                                 colProps, dropTarget, ...rest }) {
  const extra = orderProps(colProps, dropTarget, className)
  const grip = colProps?.draggable
    ? <span aria-hidden="true" className="me-1 text-gray-400 select-none opacity-0 group-hover:opacity-100 transition-opacity">⋮⋮</span>
    : null
  // no sort button inside: a movable header takes focus itself so Alt+←/→ can reach it
  if (!onSort) return <th title={title} tabIndex={colProps?.draggable ? 0 : undefined} {...rest} {...extra}>{grip}{children}</th>
  return (
    <th title={title} aria-sort={ariaSort || (active ? (dir === 'asc' ? 'ascending' : 'descending') : 'none')} {...rest} {...extra}>
      <button type="button" onClick={onSort} onKeyDown={keep}
              className="w-full bg-transparent p-0 cursor-pointer select-none hover:text-brand-700 [font:inherit] [color:inherit] [text-align:inherit]">
        {grip}{children}<span className="ms-1"><SortIcon active={active} dir={dir} /></span>
      </button>
    </th>
  )
}
