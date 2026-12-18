/**
 * DataTable.jsx — reusable sortable + resizable + scrollable table
 *
 * Column definition shape:
 *   key        string           data key on each row object
 *   label      string           header text
 *   type       'text'|'number'|'currency'|'percent'|'integer'
 *              used for sort comparison (text = locale; others = numeric)
 *   width      number           initial column width in px (default 120)
 *   minWidth   number           minimum width during resize (default 60)
 *   sortable   bool             (default true)
 *   render     (value, row, i) => ReactNode   custom cell content
 *   headerClass  string         extra classes on <th>
 *   cellClass    string         extra classes on <td>
 *   align      'right'|'left'|'center'   (default 'right' — RTL)
 *
 * Props:
 *   columns       array of column defs
 *   rows          array of data objects
 *   rowKey        (row, i) => key  (default: index)
 *   rowClassName  (row, i) => string
 *   emptyLabel    string shown when rows is empty
 *   stickyHeader  bool (default true)
 *   maxHeight     CSS string e.g. 'calc(100vh - 300px)' — enables vertical scroll
 *   defaultSort   { key, dir: 'asc'|'desc' }
 *   theadClass    string extra classes on <thead>
 *   gridKey       string — opt-in movable columns (useColumnOrder): drag a header or Alt+←/→ on it,
 *                 saved per user; «استعادة الترتيب» appears above the table once the order differs.
 *                 Widths are kept per column key, so a width follows its column.
 */
import { useState, useRef, useMemo, useCallback, useEffect } from 'react'
import useColumnOrder from '../hooks/useColumnOrder'
import ColumnOrderReset from './ColumnOrderReset'

export function SortIcon({ active, dir }) {
  if (!active) {
    return (
      <span className="inline-block opacity-25 ml-1 text-[10px] leading-none">↕</span>
    )
  }
  return (
    <span className="inline-block text-brand-600 ml-1 text-[10px] leading-none font-bold">
      {dir === 'asc' ? '↑' : '↓'}
    </span>
  )
}

export default function DataTable(props) {
  return props.gridKey ? <MovableDataTable {...props} /> : <DataTableCore {...props} />
}

function MovableDataTable(props) {
  const co = useColumnOrder(props.gridKey, props.columns || [])
  return <DataTableCore {...props} co={co} />
}

function DataTableCore({
  co,
  columns = [],
  rows = [],
  rowKey,
  rowClassName,
  emptyLabel = 'لا توجد بيانات',
  stickyHeader = true,
  maxHeight,
  defaultSort,
  theadClass = 'bg-gray-50 text-xs text-gray-500',
  onSorted,   // optional: the rows in the order shown, for a selection whose Shift ranges must follow the screen
}) {
  const [sortKey, setSortKey] = useState(defaultSort?.key ?? null)
  const [sortDir, setSortDir] = useState(defaultSort?.dir ?? 'desc')
  const [widthByKey, setWidthByKey] = useState({})
  const shown  = co ? co.ordered : columns
  const widthOf = col => widthByKey[col.key] ?? col.width ?? 120
  const resizing = useRef(false) // a press on the resize strip must not start a column move

  // ── resize tracking via ref (no stale closures) ──────────────────────
  const dragRef = useRef(null)

  const onResizeStart = useCallback((e, col, startWidth) => {
    e.preventDefault()
    e.stopPropagation()
    resizing.current = true
    const startX     = e.clientX
    dragRef.current  = { key: col.key, minW: col.minWidth ?? 60, startX, startWidth }

    const onMove = (ev) => {
      if (!dragRef.current) return
      const { key, minW, startX: sx, startWidth: sw } = dragRef.current
      const newW = Math.max(minW, sw + ev.clientX - sx)
      setWidthByKey(prev => ({ ...prev, [key]: newW }))
    }

    const onUp = () => {
      dragRef.current = null
      resizing.current = false
      document.removeEventListener('mousemove', onMove)
      document.removeEventListener('mouseup',   onUp)
    }

    document.addEventListener('mousemove', onMove)
    document.addEventListener('mouseup',   onUp)
  }, [])

  // ── column sort toggle ────────────────────────────────────────────────
  const handleSort = useCallback((key, type) => {
    setSortKey(prev => {
      if (prev === key) {
        setSortDir(d => d === 'asc' ? 'desc' : 'asc')
        return key
      }
      // First click: asc for text, desc for numbers
      setSortDir(type === 'text' ? 'asc' : 'desc')
      return key
    })
  }, [])

  // ── sorted rows ───────────────────────────────────────────────────────
  const sortedRows = useMemo(() => {
    if (!sortKey) return rows
    const col  = columns.find(c => c.key === sortKey)
    const type = col?.type ?? 'text'
    return [...rows].sort((a, b) => {
      const av = a[sortKey], bv = b[sortKey]
      let cmp
      if (type === 'text') {
        cmp = String(av ?? '').localeCompare(String(bv ?? ''), 'ar-EG')
      } else {
        cmp = (Number(av) || 0) - (Number(bv) || 0)
      }
      return sortDir === 'asc' ? cmp : -cmp
    })
  }, [rows, sortKey, sortDir, columns])

  useEffect(() => { onSorted?.(sortedRows) }, [sortedRows, onSorted])

  const totalWidth = shown.reduce((a, c) => a + widthOf(c), 0)

  const containerStyle = {}
  if (maxHeight) {
    containerStyle.maxHeight  = maxHeight
    containerStyle.overflowY  = 'auto'
  }

  return (
    <>
    {co?.isCustom && <div className="flex justify-end"><ColumnOrderReset isCustom reset={co.reset} /></div>}
    <div className="overflow-x-auto w-full" style={containerStyle}>
      <table
        style={{
          tableLayout: 'fixed',
          width: totalWidth,
          borderCollapse: 'collapse',
        }}
      >
        <thead
          className={`${theadClass} ${stickyHeader ? 'sticky top-0 z-10' : ''}`}
          style={stickyHeader ? { boxShadow: '0 1px 0 #e5e7eb' } : {}}
        >
          <tr>
            {shown.map(col => {
              const canSort = col.sortable !== false
              const align   = col.align ?? 'right'
              const cp      = co ? co.colProps(col.key) : null
              const target  = cp && co.dropTarget === col.key
              const move    = cp?.draggable ? {
                ...cp,
                tabIndex: 0,
                onDragStart: e => { if (resizing.current) { e.preventDefault(); return } cp.onDragStart(e) },
              } : (cp || {})
              return (
                <th
                  key={col.key}
                  {...move}
                  {...(target ? { 'data-drop-target': 'true' } : {})}
                  style={{
                    width:    widthOf(col),
                    minWidth: col.minWidth ?? 60,
                    position: 'relative',
                    userSelect: 'none',
                  }}
                  className={`px-3 py-2.5 whitespace-nowrap font-semibold
                    text-${align}
                    ${canSort ? 'cursor-pointer hover:bg-gray-100' : ''}
                    ${col.headerClass ?? ''}
                    ${cp?.draggable ? 'cursor-grab' : ''}
                    ${target ? 'border-s-2 border-s-brand-600' : ''}
                  `}
                  onClick={() => canSort && handleSort(col.key, col.type ?? 'text')}
                >
                  {col.label}
                  {canSort && (
                    <SortIcon active={sortKey === col.key} dir={sortDir} />
                  )}

                  {/* Resize handle — thin draggable strip at the right edge */}
                  <div
                    onMouseDown={e => onResizeStart(e, col, widthOf(col))}
                    onClick={e => e.stopPropagation()}
                    title="اسحب لتغيير العرض"
                    style={{
                      position: 'absolute',
                      right:  0,
                      top:    0,
                      bottom: 0,
                      width:  5,
                      cursor: 'col-resize',
                      zIndex: 1,
                    }}
                    className="group"
                  >
                    <div className="absolute inset-0 rounded-sm opacity-0 group-hover:opacity-100 bg-brand-400 transition-opacity" />
                  </div>
                </th>
              )
            })}
          </tr>
        </thead>

        <tbody>
          {sortedRows.length === 0 ? (
            <tr>
              <td
                colSpan={shown.length}
                className="text-center py-14 text-gray-400 text-sm"
              >
                {emptyLabel}
              </td>
            </tr>
          ) : (
            sortedRows.map((row, i) => (
              <tr
                key={rowKey ? rowKey(row, i) : i}
                className={`border-b border-gray-50 hover:bg-gray-50 transition-colors ${
                  rowClassName ? rowClassName(row, i) : ''
                }`}
              >
                {shown.map(col => {
                  const align = col.align ?? 'right'
                  const raw   = row[col.key]
                  return (
                    <td
                      key={col.key}
                      style={{ width: widthOf(col) }}
                      className={`px-3 py-2 text-sm whitespace-nowrap text-${align} ${col.cellClass ?? ''}`}
                    >
                      {col.render
                        ? col.render(raw, row, i)
                        : raw ?? '—'}
                    </td>
                  )
                })}
              </tr>
            ))
          )}
        </tbody>
      </table>
    </div>
    </>
  )
}
