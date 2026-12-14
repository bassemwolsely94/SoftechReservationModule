/**
 * DataFreshnessBar — top-of-screen data freshness + sync.
 *
 * Two modes:
 *  • domains mode (NEW): pass domains={['stock']} to show PER-DOMAIN freshness
 *    (last successful sync of exactly the data this module relies on) with an
 *    optional fast-lane refresh button. Source: /api/sync/freshness/.
 *  • KPI mode (legacy): pass dataThrough/daysElapsed/… to show the KPI board's
 *    MTD completeness + a rollup-rebuild button. Unchanged.
 */
import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { syncApi, kpiApi } from '../api/client'
import { FALLBACK_POLL_MS, useOnFreshnessChange } from '../store/liveStore'

// Domains served by the fast lane (stock+sales+branches, ~15s to refresh).
const FAST_DOMAINS = new Set(['stock', 'sales', 'branches'])
// Domains the SOFTECH sync trigger can refresh at all (fast or slow lane).
// Custom-source domains (purchases, expiry) are synced by their own engines, so
// the sync-trigger refresh button must NOT appear for them.
const SYNC_REFRESHABLE = new Set(['stock', 'sales', 'branches', 'catalog', 'customers', 'users'])

function fmtAge(seconds) {
  if (seconds == null) return 'لم تتم مزامنة'
  const m = Math.round(seconds / 60)
  if (m < 1) return 'الآن'
  if (m < 60) return `منذ ${m} د`
  const h = Math.floor(m / 60)
  if (h < 24) return `منذ ${h} س${m % 60 ? ` ${m % 60} د` : ''}`
  return `منذ ${Math.floor(h / 24)} يوم`
}

// onRefresh (optional): a module's own refresher for custom-source domains that the
// SOFTECH lane trigger cannot refresh (e.g. finance → /finance/trigger-sync/).
function DomainFreshness({ domains, canEdit, compact, onRefresh }) {
  const qc = useQueryClient()
  const [refreshing, setRefreshing] = useState(false)
  // perf Stage 5: refetch when the server says one of these domains changed (freshness_changed).
  // A 5-min poll stays (was 60 s) so a sync that STOPS still turns the bar amber without any event.
  // The forced refresh still polls fast until it lands.
  const { data, refetch, dataUpdatedAt } = useQuery({
    queryKey: ['data-freshness', domains.join(',')],
    queryFn: () => syncApi.freshness(domains).then(r => r.data),
    refetchInterval: refreshing ? 4000 : FALLBACK_POLL_MS,
  })
  useOnFreshnessChange(() => { refetch() }, domains)
  // Age the "منذ X د" labels on the client between fetches (a re-render each minute, no request).
  const [, setTick] = useState(0)
  useEffect(() => {
    const t = setInterval(() => setTick(n => n + 1), 60_000)
    return () => clearInterval(t)
  }, [])
  const sinceFetch = dataUpdatedAt ? Math.max(0, (Date.now() - dataUpdatedAt) / 1000) : 0

  const doms = data?.domains || {}
  const list = domains.map(k => ({ key: k, ...(doms[k] || {}) })).filter(d => d.label_ar)
    .map(d => (d.age_seconds == null ? d : { ...d, age_seconds: d.age_seconds + sinceFetch }))
  const anyStale = list.some(d => d.stale)
  const lane = domains.every(d => FAST_DOMAINS.has(d)) ? 'fast' : 'full'
  // Only offer the sync-trigger button when EVERY domain is refreshable by it.
  const canRefresh = canEdit && (onRefresh || domains.every(d => SYNC_REFRESHABLE.has(d)))

  // Compact inline chip for dense screens (POS header): one dot + hover detail,
  // no block, no button — keeps the cashier surface calm.
  if (compact) {
    if (!list.length) return null
    const title = list.map(d => `${d.label_ar}: ${fmtAge(d.age_seconds)}`).join('  ·  ')
    return (
      <span className="inline-flex items-center gap-1 text-[11px] shrink-0" title={title} dir="rtl">
        <span className={`w-1.5 h-1.5 rounded-full ${anyStale ? 'bg-amber-500' : 'bg-emerald-500'}`} />
        <span className={anyStale ? 'text-amber-700 font-semibold' : 'text-gray-400'}>
          {anyStale ? 'بيانات قد تكون قديمة' : 'البيانات محدّثة'}
        </span>
      </span>
    )
  }

  async function refresh() {
    setRefreshing(true)
    try { await (onRefresh ? onRefresh() : syncApi.triggerLane(lane)) } catch { /* surfaced by staleness */ }
    let n = 0
    const t = setInterval(() => {
      qc.invalidateQueries({ queryKey: ['data-freshness', domains.join(',')] })
      if (++n >= 8) { clearInterval(t); setRefreshing(false) }
    }, 4000)
  }

  const cls = anyStale
    ? 'bg-amber-50 text-amber-800 border-amber-200'
    : 'bg-emerald-50 text-emerald-700 border-emerald-100'

  return (
    <div className={`mb-3 text-xs rounded-lg px-3 py-2 border flex flex-wrap items-center gap-x-3 gap-y-1 ${cls}`} dir="rtl">
      {list.map(d => {
        const sales = d.key === 'sales'
        const behind = sales && d.behind_days > 0
        const warn = d.stale || behind || (sales && d.complete === false)
        return (
          <span key={d.key} className={`inline-flex items-center gap-1 ${warn ? 'font-bold' : ''}`}>
            <span className={`w-1.5 h-1.5 rounded-full ${warn ? 'bg-amber-500' : 'bg-emerald-500'}`} />
            {d.label_ar}: {fmtAge(d.age_seconds)}
            {sales && d.data_through && <span className="opacity-75"> · حتى {d.data_through}</span>}
            {behind && <span> · متأخّرة ~{d.behind_days} يوم</span>}
            {sales && d.complete === false && !behind && <span> · بيانات ناقصة</span>}
          </span>
        )
      })}
      {list.some(d => d.last_run_failed) && (
        <span className="text-red-600 font-bold">· آخر مزامنة فشلت</span>
      )}
      {canRefresh && (
        <button data-tour="freshness-sync-now" onClick={refresh} disabled={refreshing}
          className={`ml-auto px-2.5 py-1 rounded-md text-white text-[11px] font-bold disabled:opacity-50 ${anyStale ? 'bg-amber-600' : 'bg-emerald-600'}`}>
          {refreshing ? '⏳ جارٍ التحديث…' : '🔄 تحديث الآن'}
        </button>
      )}
    </div>
  )
}

function daysBehind(dateStr, expectedStr) {
  if (!dateStr) return null
  // the KPI board says which day it should be through (the server's cut-off): compare to that,
  // so a closed month (through its last day) is never "behind"
  if (expectedStr) {
    return Math.max(0, Math.round((new Date(expectedStr + 'T00:00:00') - new Date(dateStr + 'T00:00:00')) / 86400000))
  }
  const d = new Date(dateStr + 'T00:00:00')
  const today = new Date(); today.setHours(0, 0, 0, 0)
  // "complete through yesterday" is on-time (today is still in progress)
  return Math.max(0, Math.round((today - d) / 86400000) - 1)
}

export default function DataFreshnessBar({ domains, compact, onRefresh, ...rest }) {
  // NEW per-domain freshness mode (modules pass `domains`); falls through to the
  // legacy KPI/MTD mode when `domains` is absent. `compact` renders a tiny inline
  // chip for dense screens (e.g. POS header). Two components, so each keeps its own
  // hooks in a fixed order (rules of hooks).
  if (domains && domains.length) return <DomainFreshness domains={domains} canEdit={rest.canEdit} compact={compact} onRefresh={onRefresh} />
  return <KpiFreshness {...rest} />
}

function KpiFreshness({ dataThrough, expectedThrough, rebuildPending, daysElapsed, daysTotal, canEdit, invalidateKeys = [] }) {
  const qc = useQueryClient()
  const [refreshing, setRefreshing] = useState(false)
  const { data: sync } = useQuery({
    queryKey: ['sync-status-bar'],
    queryFn: () => syncApi.status().then(r => r.data),
    refetchInterval: refreshing ? 5000 : false,
  })
  // monthly rollups (the board/forecast source): which recent months need a rebuild
  const { data: roll } = useQuery({
    queryKey: ['kpi-rollup-status'],
    queryFn: () => kpiApi.refreshStatus().then(r => r.data),
    refetchInterval: refreshing ? 5000 : 300000,
  })
  const staleMonths = (roll?.months || []).filter(m => m.stale)
  const lastSync = sync?.completed_at || sync?.started_at
  const behind = daysBehind(dataThrough, expectedThrough)
  const stale = (behind != null && behind >= 1) || staleMonths.length > 0 || !!rebuildPending

  async function refresh() {
    setRefreshing(true)
    try { await kpiApi.refresh() } catch { /* surfaced below */ }
    // rollups rebuild in the background — refetch until the job reports done (max ~3 min)
    let n = 0
    const t = setInterval(async () => {
      let running = false
      try { running = (await kpiApi.refreshStatus()).data?.running } catch { /* keep polling */ }
      if ((n++ > 0 && !running) || n >= 36) {
        clearInterval(t); setRefreshing(false)
        qc.invalidateQueries({ queryKey: ['kpi-rollup-status'] })
        invalidateKeys.forEach(k => qc.invalidateQueries({ queryKey: k }))
      }
    }, 5000)
  }

  const cls = stale
    ? 'bg-amber-50 text-amber-800 border-amber-200'
    : 'bg-emerald-50 text-emerald-700 border-emerald-100'
  return (
    <div className={`mb-3 text-xs rounded-lg px-3 py-2 border flex flex-wrap items-center gap-x-3 gap-y-1 ${cls}`}>
      <span>
        {dataThrough
          ? <>🕒 البيانات حتى <b>{dataThrough}</b> — آخر يوم مكتمل، اليوم الجارى لا يدخل (المحقق والهدف حتى تاريخه){daysTotal ? <> · يوم <b>{daysElapsed}</b> من <b>{daysTotal}</b></> : null}</>
          : <>🕒 بيانات التنبؤ مبنية على المجاميع الشهرية (KpiActualRollup)</>}
      </span>
      {lastSync && <span className="opacity-80">· آخر مزامنة {new Date(lastSync).toLocaleString('ar-EG')}</span>}
      {behind != null && behind >= 1 && <span className="font-bold">· متأخّرة ~{behind} يوم عن {expectedThrough ? `آخر يوم مكتمل (${expectedThrough})` : 'أمس'}</span>}
      {rebuildPending && !(behind >= 1) && <span className="font-bold">· يُعاد الحساب حتى آخر يوم مكتمل خلال 30 دقيقة</span>}
      {staleMonths.length > 0 && (
        <span className="font-bold" title="مبيعات هذه الأشهر تغيّرت بعد آخر حساب للمجاميع — تُحدَّث تلقائياً كل 30 دقيقة">
          · مجاميع تحتاج تحديث: {staleMonths.map(m => `${m.year}-${String(m.month).padStart(2, '0')}`).join('، ')}
        </span>
      )}
      {canEdit && (
        <button data-tour="freshness-kpi-rebuild" onClick={refresh} disabled={refreshing}
          className={`ml-auto px-2.5 py-1 rounded-md text-white text-[11px] font-bold disabled:opacity-50 ${stale ? 'bg-amber-600' : 'bg-emerald-600'}`}>
          {refreshing ? '⏳ جارٍ التحديث…' : '🔄 تحديث البيانات'}
        </button>
      )}
      {refreshing && <span className="text-[11px] opacity-70">يُعاد بناء المجاميع — قد يستغرق دقيقة</span>}
    </div>
  )
}
