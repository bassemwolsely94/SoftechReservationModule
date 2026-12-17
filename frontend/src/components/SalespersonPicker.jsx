import { useRef, useState } from 'react'
import Popover from './Popover'

/*
 * SalespersonPicker — مسئول البيع chosen by usercode OR name (searches SOFTECH `users`).
 * Displays "usercode — name"; only the usercode is ever sent to the ERP (P.salesperson).
 */
export default function SalespersonPicker({ P, className = '' }) {
  const [open, setOpen] = useState(false)
  const inputRef = useRef(null)   // anchor of the floating list
  const cls = className || 'w-full border rounded px-2 py-1.5 text-sm'
  const display = P.salesperson
    ? `${P.salesperson}${P.salespersonName ? ' — ' + P.salespersonName : ''}`
    : ''
  // only privileged roles may change the seller — everyone else sees their own, locked
  const locked = !(P.ref?.can_change_seller)
  if (locked) {
    return <input value={display || '—'} readOnly title="مقفول على المستخدم الحالى"
                  className={cls + ' bg-gray-100 text-gray-600 cursor-not-allowed'} />
  }
  return (
    <div>
      <input
        ref={inputRef}
        value={open ? P.salespersonQuery : display}
        onChange={e => P.setSalespersonQuery(e.target.value)}
        onFocus={() => { setOpen(true); P.setSalespersonQuery('') }}
        onBlur={() => setTimeout(() => setOpen(false), 150)}
        placeholder="كود أو اسم البائع…"
        className={cls + (P.salesperson && !open ? ' bg-green-50 border-green-300' : '')} />
      <Popover open={open && (P.salespeople || []).length > 0} anchorRef={inputRef} onClose={() => setOpen(false)}
               role="listbox" ariaLabel="مسئول البيع" className="w-64 text-xs">
        <div className="max-h-56 overflow-auto">
          {(P.salespeople || []).map(p => (
            <button key={p.usercode}
                    onMouseDown={e => { e.preventDefault(); P.selectSalesperson(p); setOpen(false) }}
                    className="block w-full text-right px-2 py-1.5 border-b last:border-0 hover:bg-indigo-50">
              <span className="font-mono text-gray-500">{p.usercode}</span> — {p.name}
            </button>
          ))}
        </div>
      </Popover>
    </div>
  )
}
