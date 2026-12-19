import { cloneElement, Fragment, useState } from 'react'
import useColumnOrder from '../hooks/useColumnOrder'
import ColumnOrderReset from '../components/ColumnOrderReset'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { syncApi } from '../api/client'
import useHelpTab from '../help/useHelpTab'
import WriterGatesTab from './sync/WriterGatesTab'
import useRoles from '../hooks/useRoles'
import { format } from 'date-fns'
import { ar } from 'date-fns/locale'

const toLatinDigits = s => s ? s.replace(/[٠-٩]/g, d => String.fromCharCode(d.charCodeAt(0) - 0x660)) : s
import { SkeletonCard, EmptyState, PageHeader, SectionTitle, Spinner } from '../components/ui'
import useSortableRows from '../hooks/useSortableRows'
import SortTh from '../components/SortTh'

const STATUS_CFG = {
  success: { cls: 'bg-green-100 text-green-700', dot: 'bg-green-500', label: 'نجح' },
  failed:  { cls: 'bg-red-100 text-red-700',     dot: 'bg-red-500',   label: 'فشل' },
  running: { cls: 'bg-yellow-100 text-yellow-700', dot: 'bg-yellow-400 animate-pulse', label: 'جارٍ' },
}

function StatusPill({ status }) {
  const cfg = STATUS_CFG[status] || { cls: 'bg-gray-100 text-gray-600', dot: 'bg-gray-400', label: status }
  return (
    <span className={`badge ${cfg.cls} gap-1.5`}>
      <span className={`w-1.5 h-1.5 rounded-full ${cfg.dot}`} />
      {cfg.label}
    </span>
  )
}

const BRANCH_STATE_CFG = {
  ok:      { cls: 'bg-green-100 text-green-700', dot: 'bg-green-500',           label: 'متصل' },
  down:    { cls: 'bg-amber-100 text-amber-700', dot: 'bg-amber-500',          label: 'غير متصل' },
  chronic: { cls: 'bg-red-100 text-red-700',     dot: 'bg-red-500 animate-pulse', label: 'منقطع باستمرار' },
}

function relTime(iso) {
  if (!iso) return null
  try {
    return toLatinDigits(format(new Date(iso), 'd MMM — HH:mm', { locale: ar }))
  } catch { return null }
}

function nodeLabel(n) {
  if (n.is_hq) return 'المركز الرئيسي'
  return n.name ? `فرع ${n.branch_id} — ${n.name}` : `فرع ${n.branch_id}`
}

function BranchHealthPanel({ data, onProbe, probing }) {
  const nodes = data?.nodes || data?.branches
  if (!data || !nodes?.length) return null
  const { summary, chronic_threshold } = data

  return (
    <div data-tour="admin-sync-branch-health">
      <SectionTitle icon="🔌">حالة اتصال الشبكة (المركز + الفروع)</SectionTitle>
      <div className="card">
        {/* Summary badges */}
        <div className="flex items-center gap-2 flex-wrap mb-3">
          <span className="badge bg-green-100 text-green-700 gap-1.5">
            <span className="w-1.5 h-1.5 rounded-full bg-green-500" />
            متصل {summary.ok}
          </span>
          {summary.down > 0 && (
            <span className="badge bg-amber-100 text-amber-700 gap-1.5">
              <span className="w-1.5 h-1.5 rounded-full bg-amber-500" />
              غير متصل {summary.down}
            </span>
          )}
          {summary.chronic > 0 && (
            <span className="badge bg-red-100 text-red-700 gap-1.5">
              <span className="w-1.5 h-1.5 rounded-full bg-red-500 animate-pulse" />
              منقطع باستمرار {summary.chronic}
            </span>
          )}
          <span className="text-xs font-bold text-gray-500 mr-auto">
            {summary.ok}/{summary.total} نقطة متصلة
          </span>
          {data.probe === 'refused' && (
            <span className="text-xs text-amber-700">الفحص المباشر للمدير فقط</span>
          )}
          {data.probe === 'cooldown' && (
            <span className="text-xs text-amber-700">انتظر دقيقة</span>
          )}
          {onProbe && (
            <button data-tour="admin-sync-probe"
              onClick={onProbe}
              disabled={probing}
              className="btn-secondary text-xs disabled:opacity-50 gap-1"
            >
              {probing ? <Spinner size="sm" /> : '🔄'} فحص الآن
            </button>
          )}
        </div>

        {/* Per-node grid — every node incl. HQ, so 6/6 is visible at a glance */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
          {nodes.map(n => {
            const cfg = BRANCH_STATE_CFG[n.state] || BRANCH_STATE_CFG.ok
            return (
              <div key={n.host}
                className={`flex items-center justify-between gap-3 px-3 py-2 rounded-lg border ${
                  n.is_hq ? 'bg-blue-50 border-blue-200' : 'bg-gray-50 border-gray-100'
                }`}>
                <div className="flex items-center gap-2.5 min-w-0">
                  <span className={`w-2 h-2 rounded-full shrink-0 ${cfg.dot}`} />
                  <span className="font-semibold text-sm text-gray-800 truncate">
                    {n.is_hq && <span className="ml-1">🏢</span>}
                    {nodeLabel(n)}
                  </span>
                  <span className="text-xs text-gray-400 font-mono truncate hidden sm:inline">{n.host}</span>
                </div>
                <div className="flex flex-col items-end gap-0.5 shrink-0">
                  <div className="flex items-center gap-2">
                    {n.state === 'ok'
                      ? (n.last_elapsed_ms != null && (
                          <span className="text-xs text-gray-400">{Math.round(n.last_elapsed_ms)}ms</span>
                        ))
                      : (
                          <span className="text-xs text-gray-500">منذ {n.consecutive_failures} محاولة</span>
                        )}
                    <span className={`badge ${cfg.cls}`}>{cfg.label}</span>
                  </div>
                  <span className="text-[11px] text-gray-400 whitespace-nowrap">
                    آخر محاولة {relTime(n.last_checked_at) || '—'}
                    {n.state !== 'ok' && n.last_ok_at && <> · آخر اتصال {relTime(n.last_ok_at)}</>}
                  </span>
                </div>
              </div>
            )
          })}
        </div>

        {(summary.down > 0 || summary.chronic > 0) && (
          <p className="text-[11px] text-gray-400 mt-2">
            تُعتبر النقطة «منقطعة باستمرار» بعد فشل {chronic_threshold} محاولات متتالية.
          </p>
        )}
      </div>
    </div>
  )
}

// ── SOFTECH load (doc 30): what we ask of SOFTECH, per job / code / server ──
const LOAD_PERIODS = [[1, 'آخر ساعة'], [24, 'آخر 24 ساعة'], [168, 'آخر 7 أيام']]
const LOAD_GROUPS = [['by_scope', 'حسب المهمة', 'scope'], ['by_caller', 'حسب الكود', 'caller'], ['by_node', 'حسب السيرفر', 'label']]
const n0 = v => (v || 0).toLocaleString('en-US')
const secs = ms => (ms || 0) >= 60_000 ? `${n0(Math.round(ms / 60_000))} د` : `${n0(Math.round((ms || 0) / 1000))} ث`

function scopeLabel(s, roleLabel = (r) => r) {
  if (!s) return '—'
  if (s === 'web') return 'الشاشات (طلبات المستخدمين)'
  if (s.startsWith('web:')) {
    const [, zone, role] = s.split(':')
    const where = zone === 'internal' ? 'داخل الشبكة' : 'خارج الشبكة'
    return `الشاشات · ${where} · ${role === 'anon' ? 'غير مسجّل الدخول' : roleLabel(role)}`
  }
  if (s.startsWith('job:')) return `مهمة مجدولة · ${s.slice(4)}`
  if (s.startsWith('cmd:')) return `أمر يدوي · ${s.slice(4)}`
  return s
}

// P-54 switch table: which SOFTECH writers are on, and whether THIS server is the one
// allowed to write (admin only — the card stays hidden on a 403).
function WriterSwitchesPanel() {
  const { data, error } = useQuery({
    queryKey: ['writerSwitches'],
    queryFn: () => syncApi.writerSwitches().then(r => r.data),
    retry: false,
  })
  const { sorted: flags, headerProps } = useSortableRows(data?.flags || [], {
    getValue: (f, k) => (k === 'value' ? (f.value ? 1 : 0) : k === 'effective' ? (f.effective ? 1 : 0) : f[k]),
  })
  const co = useColumnOrder('sync.writer_switches', [{ key: 'flag' }, { key: 'protects' }, { key: 'value' }, { key: 'effective' }])
  const heads = {
    flag: <SortTh {...headerProps('flag')} className="text-right p-1.5">المفتاح</SortTh>,
    protects: <SortTh {...headerProps('protects')} className="text-right p-1.5">بيحمي</SortTh>,
    value: <SortTh {...headerProps('value', 'number')} className="p-1.5">في الإعدادات</SortTh>,
    effective: <SortTh {...headerProps('effective', 'number')} className="p-1.5">فعلياً</SortTh>,
  }
  if (error || !data) return null
  const role = data.writer_instance
    ? { cls: 'bg-emerald-50 border-emerald-200 text-emerald-800', text: 'السيرفر ده هو اللي بيكتب في SOFTECH' }
    : { cls: 'bg-gray-50 border-gray-200 text-gray-700', text: 'السيرفر ده مش بيكتب في SOFTECH (نسخة تطوير / قراءة بس) — حتى لو المفتاح شغال' }
  return (
    <div data-tour="admin-sync-writer-switches" className="bg-white rounded-2xl border border-gray-200 p-4">
      <SectionTitle icon="🔐">مفاتيح الكتابة في SOFTECH</SectionTitle>
      <div className="flex justify-end"><ColumnOrderReset isCustom={co.isCustom} reset={co.reset} /></div>
      <div className={`text-sm rounded-lg border px-3 py-2 mb-3 ${role.cls}`}>
        {role.text}
        {data.softech_read_only && <span className="font-bold"> · قفل القراءة فقط شغال</span>}
      </div>
      <table className="w-full text-sm">
        <thead className="text-xs text-gray-500"><tr>
          {co.ordered.map(c => cloneElement(heads[c.key], { key: c.key, colProps: co.colProps(c.key), dropTarget: co.dropTarget }))}
        </tr></thead>
        <tbody>
          {flags.map(f => {
            const cells = {
              flag: (
              <td className="p-1.5 font-mono text-[11px]" dir="ltr">{f.flag}</td>
              ),
              protects: (
              <td className="p-1.5 text-xs text-gray-600">{f.protects}</td>
              ),
              value: (
              <td className="p-1.5 text-center">{f.value ? 'ON' : 'OFF'}</td>
              ),
              effective: (
              <td className={`p-1.5 text-center font-bold ${f.effective ? 'text-emerald-700' : 'text-gray-400'}`}>
                {f.effective ? 'بيكتب' : 'مقفول'}
              </td>
              ),
            }
            return (
            <tr key={f.flag} className="border-t border-gray-100">
              {co.ordered.map(c => <Fragment key={c.key}>{cells[c.key]}</Fragment>)}
            </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

// P-56 "measure before optimising": the slowest API routes (admin only — the server
// returns 403 for anyone else and the card then stays hidden). Two rankings: p95 (the
// slowest single calls) or total time (a little slow but called all day costs more).
const SLOW_SORTS = [['p95', 'الأبطأ'], ['total', 'الأكثر استهلاكًا للوقت']]

function SlowRequestsPanel() {
  const [sort, setSort] = useState('p95')
  const { data, error } = useQuery({
    queryKey: ['slowRequests', sort],
    queryFn: () => syncApi.slowRequests(14, sort, 25).then(r => r.data),
    retry: false,
    placeholderData: prev => prev,
  })
  const { sorted: endpoints, headerProps } = useSortableRows(data?.endpoints || [], {
    getValue: (r, k) => (k === 'path' ? `${r.path} ${r.method}` : r[k]),
  })
  const co = useColumnOrder('sync.slow_requests', [{ key: 'path' }, { key: 'count' }, { key: 'p50_ms' }, { key: 'p95_ms' }, { key: 'max_ms' }, { key: 'total_s' }])
  const heads = {
    path: <SortTh {...headerProps('path')} className="text-right p-1.5">المسار</SortTh>,
    count: <SortTh {...headerProps('count', 'number')} className="p-1.5">مرات بطيئة</SortTh>,
    p50_ms: <SortTh {...headerProps('p50_ms', 'number')} className="p-1.5">p50 (مللي)</SortTh>,
    p95_ms: <SortTh {...headerProps('p95_ms', 'number')} className="p-1.5">p95 (مللي)</SortTh>,
    max_ms: <SortTh {...headerProps('max_ms', 'number')} className="p-1.5">أقصى (مللي)</SortTh>,
    total_s: <SortTh {...headerProps('total_s', 'number')} className="p-1.5">الإجمالي (ث)</SortTh>,
  }
  if (error || !data) return null
  return (
    <div data-tour="admin-sync-slow-requests" className="bg-white rounded-2xl border border-gray-200 p-4">
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <SectionTitle icon="🐢">أبطأ الطلبات (آخر {data.days} يوم)</SectionTitle>
        <div className="inline-flex rounded-lg border border-gray-200 bg-white p-0.5" role="group" aria-label="ترتيب أبطأ الطلبات">
          {SLOW_SORTS.map(([k, label]) => (
            <button key={k} type="button" onClick={() => setSort(k)} aria-pressed={sort === k}
              className={`px-2.5 py-1 text-xs font-bold rounded-md ${sort === k ? 'bg-brand-500 text-white' : 'text-gray-600 hover:bg-gray-50'}`}>
              {label}
            </button>
          ))}
          <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
        </div>
      </div>
      <p className="text-xs text-gray-500 mb-2">
        بيتسجّل بس أي طلب أبطأ من {data.threshold_ms} مللي ثانية.{' '}
        {data.sort === 'total'
          ? 'الترتيب بمجموع الوقت اللي الطلب ده خده في كل مرّاته (الإجمالي بالثواني) — اللي بطيء شوية بس بيتطلب طول اليوم بيطلع فوق.'
          : 'الترتيب بزمن ٩٥٪ من المرات (p95) — أبطأ المسارات في المرة الواحدة.'}{' '}
        الترتيب بالعناوين على المسارات المعروضة فقط.
      </p>
      {data.endpoints.length === 0 ? (
        <div className="text-sm text-gray-400">مفيش طلبات بطيئة متسجّلة.</div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-xs text-gray-500"><tr>
              {co.ordered.map(c => cloneElement(heads[c.key], { key: c.key, colProps: co.colProps(c.key), dropTarget: co.dropTarget }))}
            </tr></thead>
            <tbody>
              {endpoints.map(r => {
                const cells = {
                  path: (
                  <td className="p-1.5 font-mono text-xs" dir="ltr">{r.method} /{r.path}</td>
                  ),
                  count: (
                  <td className="p-1.5 text-center tabnum">{r.count}</td>
                  ),
                  p50_ms: (
                  <td className="p-1.5 text-center tabnum">{r.p50_ms}</td>
                  ),
                  p95_ms: (
                  <td className={`p-1.5 text-center tabnum ${data.sort === 'p95' ? 'font-bold' : ''}`}>{r.p95_ms}</td>
                  ),
                  max_ms: (
                  <td className="p-1.5 text-center tabnum">{r.max_ms}</td>
                  ),
                  total_s: (
                  <td className={`p-1.5 text-center tabnum ${data.sort === 'total' ? 'font-bold' : ''}`}>{r.total_s}</td>
                  ),
                }
                return (
                <tr key={r.method + r.path} className="border-t border-gray-100">
                  {co.ordered.map(c => <Fragment key={c.key}>{cells[c.key]}</Fragment>)}
                </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

// doc 40 §6: delta sync SHADOW — the full read still writes; a small "changed since last time" read is only
// compared. A stream may switch ON only after 7 days with 0 missed rows and the owner's sign-off.
const DELTA_STREAMS = [
  { key: 'stkbal', label: 'المخزون' },
  { key: 'localcustomers', label: 'العملاء' },
]

function DeltaShadowPanel() {
  const { data, error } = useQuery({
    queryKey: ['deltaShadow'],
    queryFn: () => syncApi.deltaShadow(7).then(r => r.data),
    retry: false,
  })
  const { sorted: recent, headerProps } = useSortableRows(data?.recent || [])
  const co = useColumnOrder('sync.delta_shadow', [{ key: 'at' }, { key: 'stream' }, { key: 'rows_changed' }, { key: 'rows_delta' }, { key: 'missed' }, { key: 'delta_ms' }, { key: 'note' }])
  const heads = {
    at: <SortTh {...headerProps('at')} className="text-right p-1.5">الوقت</SortTh>,
    stream: <SortTh {...headerProps('stream')} className="text-right p-1.5">المصدر</SortTh>,
    rows_changed: <SortTh {...headerProps('rows_changed', 'number')} className="p-1.5">اتغيّر فعلاً</SortTh>,
    rows_delta: <SortTh {...headerProps('rows_delta', 'number')} className="p-1.5">القراءة الصغيرة</SortTh>,
    missed: <SortTh {...headerProps('missed', 'number')} className="p-1.5">فوائت</SortTh>,
    delta_ms: <SortTh {...headerProps('delta_ms', 'number')} className="p-1.5">مللي</SortTh>,
    note: <SortTh className="text-right p-1.5">ملاحظة / أمثلة</SortTh>,
  }
  if (error || !data) return null
  const modeText = m => (m === 'on' ? 'تشغيل فعلي (on)' : m === 'shadow' ? 'مقارنة (shadow)' : 'متوقف (off)')
  const streamLabel = k => DELTA_STREAMS.find(s => s.key === k)?.label || k
  return (
    <div data-tour="admin-sync-delta-shadow" className="bg-white rounded-2xl border border-gray-200 p-4">
      <SectionTitle icon="🔍">قراءة التغيّرات فقط — وضع المقارنة</SectionTitle>
      <p className="text-xs text-gray-500 mb-2">
        القراءة الكاملة هي اللي بتكتب زي النهارده؛ في وضع المقارنة بنقرا كمان الصفوف اللي اتغيّرت بس ونقارن.
        {' '}«فوائت» = صف اتغيّر فعلاً والقراءة الصغيرة ماجابتهوش — لازم تفضل صفر ٧ أيام قبل التشغيل الفعلي.
        {' '}في وضع on بنقرا المتغيّر بس ونكتبه + قراءة كاملة يومياً بعد ٤ الصبح تصحّح أي فرق.
      </p>
      {DELTA_STREAMS.map(({ key, label }) => {
        const st = (data.streams || []).find(s => s.stream === key)
        const mode = data.mode?.[key] || 'off'
        return (
          <div key={key} className="mb-3">
            <div className="text-xs font-bold text-gray-600 mb-1">{label} — الوضع الحالي: {modeText(mode)}</div>
            {st ? (
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-sm">
                <div className="rounded-lg bg-gray-50 p-2"><div className="text-xs text-gray-500">مقارنات ({data.days} يوم)</div><div className="font-bold tabnum">{st.runs}</div></div>
                <div className={`rounded-lg p-2 ${st.missed_total || st.missed_new_total ? 'bg-red-50 text-red-700' : 'bg-green-50 text-green-700'}`}><div className="text-xs">فوائت</div><div className="font-bold tabnum">{st.missed_total}{st.missed_new_total ? ` (+${st.missed_new_total} جديد)` : ''}</div></div>
                <div className="rounded-lg bg-gray-50 p-2"><div className="text-xs text-gray-500">صفوف القراءة الصغيرة / الكاملة</div><div className="font-bold tabnum">{st.delta_rows_avg} / {st.full_rows_avg}</div></div>
                <div className="rounded-lg bg-gray-50 p-2"><div className="text-xs text-gray-500">الزمن (مللي) صغيرة / كاملة</div><div className="font-bold tabnum">{st.delta_ms_avg} / {st.full_ms_avg}</div></div>
              </div>
            ) : (
              <div className="text-sm text-gray-400">لسه مفيش مقارنات{mode === 'off' ? ' — الوضع متوقف.' : '.'}</div>
            )}
          </div>
        )
      })}
      {(data.full_checks || []).length > 0 && (
        <div className="mb-3">
          <div className="text-xs font-bold text-gray-600 mb-1">القراءات الكاملة (المطابقة اليومية): صفوف اتصحّحت = فرق سابه التشغيل السريع</div>
          <div className="flex flex-wrap gap-1.5">
            {data.full_checks.map(c => (
              <span key={c.at} title={c.note || JSON.stringify(c.per_branch)}
                className={`text-xs rounded-md px-2 py-1 tabnum ${c.ok ? 'bg-green-50 text-green-700' : 'bg-amber-50 text-amber-800'}`}>
                {format(new Date(c.at), 'd/M HH:mm')} · {c.reason} · تصحيح {c.corrected} · تصفير {c.zeroed}
              </span>
            ))}
          </div>
        </div>
      )}
      {recent.length > 0 && (
        <div className="overflow-x-auto">
          <div className="flex justify-end"><ColumnOrderReset isCustom={co.isCustom} reset={co.reset} /></div>
          <table className="w-full text-sm">
            <thead className="text-xs text-gray-500"><tr>
              {co.ordered.map(c => cloneElement(heads[c.key], { key: c.key, colProps: co.colProps(c.key), dropTarget: co.dropTarget }))}
            </tr></thead>
            <tbody>
              {recent.map(r => {
                const cells = {
                  at: (
                  <td className="p-1.5 tabnum">{format(new Date(r.at), 'd/M HH:mm')}</td>
                  ),
                  stream: (
                  <td className="p-1.5">{streamLabel(r.stream)}</td>
                  ),
                  rows_changed: (
                  <td className="p-1.5 text-center tabnum">{r.rows_changed}</td>
                  ),
                  rows_delta: (
                  <td className="p-1.5 text-center tabnum">{r.rows_delta}</td>
                  ),
                  missed: (
                  <td className={`p-1.5 text-center tabnum ${r.missed || r.missed_new ? 'text-red-600 font-bold' : ''}`}>{r.missed}{r.missed_new ? ` (+${r.missed_new} جديد)` : ''}</td>
                  ),
                  delta_ms: (
                  <td className="p-1.5 text-center tabnum">{r.delta_ms}</td>
                  ),
                  note: (
                  <td className="p-1.5 text-xs text-gray-500" dir="ltr">{r.note || (r.missed_sample || []).join(', ')}</td>
                  ),
                }
                return (
                <tr key={r.at + r.stream} className="border-t border-gray-100">
                  {co.ordered.map(c => <Fragment key={c.key}>{cells[c.key]}</Fragment>)}
                </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

function SoftechLoadPanel() {
  const { roleLabel } = useRoles()
  const [hours, setHours] = useState(24)
  const [group, setGroup] = useState('by_scope')
  const { data, isLoading } = useQuery({
    queryKey: ['softechLoad', hours],
    queryFn: () => syncApi.softechLoad(hours).then(r => r.data),
    refetchInterval: 60_000,
  })
  const t = data?.totals || {}
  const [, , key] = LOAD_GROUPS.find(g => g[0] === group)
  // sort every loaded row first, then show the top 15 (the server returns the whole group list)
  const { sorted: sortedRows, headerProps } = useSortableRows(data?.[group] || [], {
    getValue: (r, k) => (k === 'label' ? (group === 'by_scope' ? scopeLabel(r.scope, roleLabel) : r[key]) : r[k]),
  })
  const rows = sortedRows.slice(0, 15)
  const co = useColumnOrder('sync.softech_load', [{ key: 'label' }, { key: 'connects' }, { key: 'queries' }, { key: 'rows' }, { key: 'query_ms' }])
  const heads = {
    label: <SortTh {...headerProps('label')} className="text-right py-1.5">{LOAD_GROUPS.find(g => g[0] === group)[1].replace('حسب ', '')}</SortTh>,
    connects: <SortTh {...headerProps('connects', 'number')} className="text-center">اتصالات</SortTh>,
    queries: <SortTh {...headerProps('queries', 'number')} className="text-center">استعلامات</SortTh>,
    rows: <SortTh {...headerProps('rows', 'number')} className="text-center">صفوف</SortTh>,
    query_ms: <SortTh {...headerProps('query_ms', 'number')} className="text-center">الزمن</SortTh>,
  }
  const tile = (label, value, sub) => (
    <div className="bg-gray-50 rounded-xl px-3 py-2">
      <div className="text-xs text-gray-500">{label}</div>
      <div className="font-black text-gray-800 tabnum">{value}</div>
      {sub && <div className="text-[11px] text-gray-400">{sub}</div>}
    </div>
  )
  const seg = (options, value, onChange) => (
    <div className="inline-flex rounded-lg border border-gray-200 bg-white p-0.5">
      {options.map(([k, label]) => (
        <button key={k} onClick={() => onChange(k)}
          className={`px-2.5 py-1 text-xs font-bold rounded-md ${value === k ? 'bg-brand-500 text-white' : 'text-gray-600 hover:bg-gray-50'}`}>
          {label}
        </button>
      ))}
    </div>
  )
  return (
    <div data-tour="admin-sync-softech-load">
      <SectionTitle icon="📊">حمل SOFTECH — ما نطلبه من السيرفر</SectionTitle>
      <div className="card space-y-3">
        <div className="flex items-center gap-2 flex-wrap">
          {seg(LOAD_PERIODS, hours, setHours)}
          {seg(LOAD_GROUPS, group, setGroup)}
          <ColumnOrderReset isCustom={co.isCustom} reset={co.reset} />
        </div>
        {isLoading ? <SkeletonCard lines={3} /> : !data?.totals?.connects && !data?.totals?.queries ? (
          <div className="text-sm text-gray-500">
            {data?.enabled === false ? 'القياس متوقف (SOFTECH_LOAD_TELEMETRY=False).' : 'لا توجد قراءات بعد في هذه الفترة — تظهر خلال دقيقة من أول اتصال.'}
          </div>
        ) : (
          <>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              {tile('اتصالات (تسجيل دخول)', n0(t.connects), t.connect_failures ? `${n0(t.connect_failures)} فاشلة` : null)}
              {tile('استعلامات', n0(t.queries), t.query_errors ? `${n0(t.query_errors)} فاشلة` : null)}
              {tile('صفوف مسحوبة', n0(t.rows))}
              {tile('زمن الاستعلامات', secs(t.query_ms), t.max_query_ms ? `أبطأ واحد ${secs(t.max_query_ms)}` : null)}
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="text-gray-400 border-b border-gray-100">
                    {co.ordered.map(c => cloneElement(heads[c.key], { key: c.key, colProps: co.colProps(c.key), dropTarget: co.dropTarget }))}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r, i) => {
                    const cells = {
                      label: (
                      <td className="py-1.5 font-medium text-gray-700 max-w-[22rem] truncate" dir={group === 'by_caller' ? 'ltr' : undefined}
                          title={r[key]}>{group === 'by_scope' ? scopeLabel(r.scope, roleLabel) : r[key]}</td>
                      ),
                      connects: (
                      <td className="text-center tabnum">{n0(r.connects)}{r.connect_failures ? <span className="text-red-500"> ({n0(r.connect_failures)}✕)</span> : null}</td>
                      ),
                      queries: (
                      <td className="text-center tabnum">{n0(r.queries)}</td>
                      ),
                      rows: (
                      <td className="text-center tabnum">{n0(r.rows)}</td>
                      ),
                      query_ms: (
                      <td className="text-center tabnum">{secs(r.query_ms)}</td>
                      ),
                    }
                    return (
                    <tr key={i} className="border-b border-gray-50">
                      {co.ordered.map(c => <Fragment key={c.key}>{cells[c.key]}</Fragment>)}
                    </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>
    </div>
  )
}

export default function SyncPage() {
  const qc = useQueryClient()
  const [tab, setTab] = useState('status')
  useHelpTab(tab)

  const { data: status, isLoading: statusLoading } = useQuery({
    queryKey: ['syncStatus'],
    queryFn: () => syncApi.status().then(r => r.data),
    refetchInterval: 15_000,
  })

  const { data: logs, isLoading: logsLoading } = useQuery({
    queryKey: ['syncLogs'],
    queryFn: () => syncApi.logs().then(r => r.data),
    refetchInterval: 30_000,
  })

  const { data: branchHealth } = useQuery({
    queryKey: ['branchHealth'],
    queryFn: () => syncApi.branchHealth().then(r => r.data),
    refetchInterval: 30_000,
  })

  const { data: schedulerState } = useQuery({
    queryKey: ['schedulerStatus'],
    queryFn: () => syncApi.schedulerStatus().then(r => r.data),
    refetchInterval: 30_000,
  })

  const triggerMutation = useMutation({
    mutationFn: (full) => syncApi.trigger(full),
    onSuccess: () => {
      setTimeout(() => {
        qc.invalidateQueries({ queryKey: ['syncStatus'] })
        qc.invalidateQueries({ queryKey: ['syncLogs'] })
      }, 2000)
    },
  })

  const probeMutation = useMutation({
    mutationFn: () => syncApi.branchHealth(true).then(r => r.data),
    onSuccess: (data) => qc.setQueryData(['branchHealth'], data),
  })

  const isBusy = triggerMutation.isPending || status?.status === 'running'

  return (
    <div className="min-h-full bg-gray-50" dir="rtl">
      <PageHeader
        title="المزامنة مع SOFTECH"
        subtitle="تحديث تلقائي كل 5 دقائق · Sybase ASE 12.5"
        actions={
          <div className="flex gap-2">
            <button data-tour="admin-sync-now"
              disabled={isBusy}
              onClick={() => triggerMutation.mutate(false)}
              className="btn-secondary text-sm disabled:opacity-50"
            >
              {isBusy ? <Spinner size="sm" /> : '↻'}
              {isBusy ? 'جارٍ...' : 'مزامنة الآن'}
            </button>
            <button data-tour="admin-sync-full"
              disabled={isBusy}
              onClick={() => triggerMutation.mutate(true)}
              className="btn-primary text-sm disabled:opacity-50"
            >
              مزامنة كاملة (90 يوم)
            </button>
          </div>
        }
      />

      <div className="px-6 pt-4">
        <div className="flex gap-1 bg-gray-100 rounded-lg p-1 w-fit" data-tour="admin-sync-tabs">
          {[
            { key: 'status', label: 'حالة المزامنة' },
            { key: 'writer-gates', label: 'بوابات الكتابة' },
          ].map(t => (
            <button key={t.key} onClick={() => setTab(t.key)}
              className={`px-4 py-2 rounded-md text-sm font-medium transition ${
                tab === t.key ? 'bg-white shadow text-gray-900' : 'text-gray-500 hover:text-gray-700'
              }`}>
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {tab === 'writer-gates' && <WriterGatesTab />}

      {tab === 'status' && <div className="page-body space-y-5">

        {/* Scheduler-down warning */}
        {schedulerState && !schedulerState.running && (
          <div data-tour="admin-sync-scheduler" className="card border-r-4 bg-red-50" style={{ borderRightColor: '#ef4444' }}>
            <div className="flex items-center gap-3">
              <span className="text-2xl">⚠️</span>
              <div>
                <div className="font-bold text-red-700 text-sm">المجدول متوقف — المهام لا تعمل</div>
                <div className="text-xs text-red-600 mt-0.5">
                  {schedulerState.last_heartbeat
                    ? `آخر نبضة منذ ${schedulerState.seconds_ago}ث`
                    : 'لا توجد نبضة مسجّلة'}
                  {' · '}شغّل: <code className="bg-white px-1 rounded">python manage.py run_scheduler</code>
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Status card */}
        {statusLoading ? (
          <SkeletonCard lines={3} />
        ) : status ? (
          <div data-tour="admin-sync-status"
            className="card border-r-4"
            style={{
              borderRightColor:
                status.status === 'success' ? '#10b981' :
                status.status === 'failed'  ? '#ef4444' : '#f59e0b',
            }}
          >
            <div className="flex items-center justify-between flex-wrap gap-3">
              <div className="flex items-center gap-3">
                <div className={`w-3 h-3 rounded-full shrink-0 ${
                  status.status === 'success' ? 'bg-green-500' :
                  status.status === 'running' ? 'bg-yellow-400 animate-pulse' : 'bg-red-500'
                }`} />
                <div>
                  <div className="font-bold text-gray-800 text-sm">
                    {status.status === 'success' ? 'المزامنة تعمل بشكل طبيعي' :
                     status.status === 'running' ? 'جارٍ المزامنة الآن...' :
                     status.status === 'failed'  ? 'فشلت آخر مزامنة' :
                     'لم تتم مزامنة بعد'}
                  </div>
                  {status.last_at && (
                    <div className="text-xs text-gray-500 mt-0.5">
                      آخر مزامنة:{' '}
                      {toLatinDigits(format(new Date(status.last_at), 'd MMM yyyy — HH:mm', { locale: ar }))}
                    </div>
                  )}
                </div>
              </div>
              <div className="flex items-center gap-4 text-sm flex-wrap">
                {status.records > 0 && (
                  <div className="text-center">
                    <div className="font-black text-gray-800 tabnum">
                      {status.records?.toLocaleString('en-US')}
                    </div>
                    <div className="text-xs text-gray-400">سجل</div>
                  </div>
                )}
                {status.duration && (
                  <div className="text-center">
                    <div className="font-black text-gray-800 tabnum">{status.duration}ث</div>
                    <div className="text-xs text-gray-400">المدة</div>
                  </div>
                )}
                <StatusPill status={status.status} />
              </div>
            </div>
            {status.error && (
              <div className="mt-3 bg-red-50 border border-red-200 rounded-xl px-3 py-2 text-xs text-red-700 font-mono">
                {status.error}
              </div>
            )}
          </div>
        ) : null}

        {/* Network connection health (HQ + branches) */}
        <BranchHealthPanel
          data={branchHealth}
          onProbe={() => probeMutation.mutate()}
          probing={probeMutation.isPending}
        />

        {/* What we ask of SOFTECH (doc 30) */}
        <SoftechLoadPanel />

        {/* Slowest endpoints (P-56) */}
        <SlowRequestsPanel />
        <DeltaShadowPanel />

        {/* SOFTECH writer switches (P-54) */}
        <WriterSwitchesPanel />

        {/* Logs */}
        <div data-tour="admin-sync-logs">
          <SectionTitle icon="📋">سجل المزامنة</SectionTitle>

          {logsLoading ? (
            <div className="space-y-2">
              {[1,2,3].map(i => <SkeletonCard key={i} lines={2} />)}
            </div>
          ) : !logs?.length ? (
            <div className="card">
              <EmptyState
                icon={<span className="text-5xl">📭</span>}
                title="لا يوجد سجل بعد"
                sub="ستظهر هنا نتائج كل عملية مزامنة"
              />
            </div>
          ) : (
            <div className="space-y-2">
              {logs.map((run, i) => (
                <div key={run.id || i} className="card p-4">
                  <div className="flex items-center justify-between gap-3 flex-wrap">
                    <div className="flex items-center gap-3">
                      <StatusPill status={run.status} />
                      <div>
                        <div className="text-sm font-semibold text-gray-800">
                          {run.started_at
                            ? toLatinDigits(format(new Date(run.started_at), 'd MMM yyyy — HH:mm', { locale: ar }))
                            : '—'}
                        </div>
                        {run.completed_at && (
                          <div className="text-xs text-gray-400 mt-0.5">
                            انتهت:{' '}
                            {toLatinDigits(format(new Date(run.completed_at), 'HH:mm:ss', { locale: ar }))}
                          </div>
                        )}
                      </div>
                    </div>
                    <div className="flex items-center gap-4 text-sm">
                      {run.records_synced > 0 && (
                        <div className="text-center">
                          <div className="font-black text-gray-800 tabnum">
                            {run.records_synced?.toLocaleString('en-US')}
                          </div>
                          <div className="text-xs text-gray-400">سجل</div>
                        </div>
                      )}
                      {run.duration_seconds && (
                        <div className="text-center">
                          <div className="font-black text-gray-800 tabnum">
                            {run.duration_seconds}ث
                          </div>
                          <div className="text-xs text-gray-400">مدة</div>
                        </div>
                      )}
                    </div>
                  </div>
                  {run.error_message && (
                    <div className="mt-2 text-xs text-red-600 bg-red-50 rounded-lg px-3 py-2 font-mono">
                      {run.error_message}
                    </div>
                  )}
                  {/* Per-table log */}
                  {run.logs?.length > 0 && (
                    <div className="mt-3 border-t border-gray-100 pt-3 grid grid-cols-2 sm:grid-cols-3 gap-2">
                      {run.logs.map((log, j) => (
                        <div key={j} className="bg-gray-50 rounded-lg px-2.5 py-1.5 text-xs">
                          <div className="text-gray-500 truncate">{log.table_name}</div>
                          <div className="font-bold text-gray-800 tabnum">
                            {log.records_processed?.toLocaleString('en-US')}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>}
    </div>
  )
}
