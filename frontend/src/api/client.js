import axios from 'axios'
import { loginUrlFor, requestRelogin } from './sessionExpiry'

// Auth lives in httpOnly cookies set by the server (core/auth_cookies.py): page
// script never sees a token. X-Requested-With marks our own requests — the
// server refuses cookie-authenticated writes without it (CSRF protection).
const XHR = { 'X-Requested-With': 'XMLHttpRequest' }

const api = axios.create({
  baseURL: '/api',
  headers: { 'Content-Type': 'application/json', ...XHR },
  withCredentials: true,
})

// The JSON default above would make axios serialise a FormData body to JSON (the server answers
// 415 and the file is lost), so every upload goes as multipart whether or not its call says so.
api.interceptors.request.use((config) => {
  if (config.data instanceof FormData) config.headers.setContentType('multipart/form-data')
  return config
})

// One refresh at a time, shared by every request that hit a 401 meanwhile.
let refreshing = null
// Exported for the live sockets: a socket closed with 4002 (access token expired, N5)
// rotates the cookie here before it reconnects.
export function refreshSession() {
  if (!refreshing) {
    refreshing = axios.post('/api/auth/refresh/', {}, { headers: XHR, withCredentials: true })
      .finally(() => { refreshing = null })
  }
  return refreshing
}

// Browsers that still hold tokens in localStorage (pre-cookie builds): trade the
// refresh token for cookies once, then forget it — no forced re-login.
export async function migrateLegacyTokens() {
  // The old 2FA "remember" token (removed in N3: only an approved device remembers now).
  localStorage.removeItem('mfa_device_token')
  const legacy = localStorage.getItem('refresh_token')
  localStorage.removeItem('access_token')
  localStorage.removeItem('refresh_token')
  if (!legacy) return
  try {
    await axios.post('/api/auth/refresh/', { refresh: legacy }, { headers: XHR, withCredentials: true })
  } catch { /* expired — the user simply logs in again */ }
}

const NO_REFRESH = ['/auth/login/', '/auth/refresh/', '/auth/logout/', '/auth/2fa/']

// Access cookie expired → rotate it from the refresh cookie, retry once.
api.interceptors.response.use(
  res => res,
  async err => {
    const original = err.config || {}
    const url = original.url || ''
    if (err.response?.status === 401 && !original._retry && !NO_REFRESH.some(p => url.includes(p))) {
      original._retry = true
      try {
        await refreshSession()
        return api(original)
      } catch {
        if (!window.location.pathname.startsWith('/login') && !url.includes('/auth/me/')) {
          // FE-12: sign in again over the page and retry (the 401 means the server did nothing),
          // or — with no overlay mounted — go to the login page, which brings the user back here.
          const relogin = requestRelogin()
          if (relogin) {
            try {
              await relogin
              return api(original)
            } catch { /* the user gave up: the overlay has already moved them to the login page */ }
          } else {
            window.location.href = loginUrlFor()
          }
        }
      }
    }
    return Promise.reject(err)
  }
)

export default api

// ── Auth ──────────────────────────────────────────────────────────────────────

export const authApi = {
  login: (username, password) => api.post('/auth/login/', { username, password }),
  me: () => api.get('/auth/me/'),
  roles: () => api.get('/auth/roles/'),
  logout: () => api.post('/auth/logout/', {}),

  // ── Two-factor (TOTP) ──
  verify2fa: (mfaToken, code, rememberDevice) =>
    api.post('/auth/2fa/verify/', { mfa_token: mfaToken, code, remember_device: !!rememberDevice }),
  setup2fa:  (mfaToken) => api.post('/auth/2fa/setup/',  mfaToken ? { mfa_token: mfaToken } : {}),
  enable2fa: (code, mfaToken) =>
    api.post('/auth/2fa/enable/', { code, ...(mfaToken ? { mfa_token: mfaToken } : {}) }),
  disable2fa:(password, code) => api.post('/auth/2fa/disable/', { password, code }),
  status2fa: () => api.get('/auth/2fa/status/'),
  forgetDevices: () => api.post('/auth/2fa/forget-devices/'),
}

// ── Reservations ──────────────────────────────────────────────────────────────

export const reservationsApi = {
  list:         (params, config) => api.get('/reservations/', { params, ...config }),
  get:          (id) => api.get(`/reservations/${id}/`),
  create:       (data) => api.post('/reservations/', data),
  update:       (id, data) => api.patch(`/reservations/${id}/`, data),
  changeStatus: (id, status, note = '') =>
    api.post(`/reservations/${id}/change-status/`, { status, note }),
  dashboard:    (params) => api.get('/reservations/dashboard/', { params }),

  // Chatter — supports text, image attachment, and voice note (FormData or JSON)
  activities:   (id) => api.get(`/reservations/${id}/activities/`),
  logActivity:  (id, formData) => {
    const isFormData = formData instanceof FormData
    return api.post(`/reservations/${id}/log/`, formData, {
      headers: isFormData ? { 'Content-Type': 'multipart/form-data' } : {},
    })
  },

  // Downpayments
  getDownpayments: (id) => api.get(`/reservations/${id}/downpayments/`),
  addDownpayment:  (id, data) => api.post(`/reservations/${id}/downpayments/`, data),

  // Delete a chatter activity (soft-delete — tombstone stays)
  deleteActivity:  (id, activityId) => api.delete(`/reservations/${id}/activities/${activityId}/`),

  // Print receipt — returns structured data; frontend calls window.print()
  printReceipt:    (id) => api.get(`/reservations/${id}/print/`),

  // WhatsApp share — returns { message_text }; frontend opens wa.me
  shareWhatsapp:   (id) => api.post(`/reservations/${id}/share-whatsapp/`),

  // Extra images (multi-upload)
  getImages:    (id) => api.get(`/reservations/${id}/images/`),
  uploadImages: (id, formData) =>
    api.post(`/reservations/${id}/images/`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    }),
  deleteImage:  (reservationId, imageId) =>
    api.delete(`/reservations/${reservationId}/images/${imageId}/delete/`),

  // ERP match verification (post-fulfillment — doccode 115 مبيعات نقدية)
  checkErpMatch: (id) => api.post(`/reservations/${id}/check-erp-match/`),

  // Reservation lines (basket)
  getLines:     (id) => api.get(`/reservations/${id}/lines/`),
  addLine:      (id, data) => api.post(`/reservations/${id}/lines/`, data),
  deleteLine:   (id, lineId) => api.delete(`/reservations/${id}/lines/${lineId}/delete/`),

  // Merge duplicate reservations
  merge:        (id, targetId) => api.post(`/reservations/${id}/merge/`, { target_id: targetId }),

  // Bulk actions (assign / change_status / export)
  bulk:         (data) => api.post('/reservations/bulk/', data, {
    responseType: data.action === 'export' ? 'blob' : 'json',
  }),

  // Analytics
  analytics:    (params) => api.get('/reservations/analytics/', { params }),

  // Customer reservation history (last 10 for same customer)
  customerHistory: (id) => api.get(`/reservations/${id}/customer-history/`),

  // Create with force (bypasses duplicate check)
  createForce:  (data) => api.post('/reservations/?force=true', data),
}

// Project 3 — «مبيعات فائتة»: suggestions only; confirm = POST /reservations/ with missed_sale
export const missedSalesApi = {
  list:   (params)               => api.get('/pos-orders/missed-sales/', { params }),
  get:    (id)                   => api.get(`/pos-orders/missed-sales/${id}/`),
  reject: (id, reason, note = '') => api.post(`/pos-orders/missed-sales/${id}/reject/`, { reason, note }),
}

// ── Customers ─────────────────────────────────────────────────────────────────

export const customersApi = {
  list:       (params) => api.get('/customers/', { params }),
  get:        (id) => api.get(`/customers/${id}/`),

  // Recognize-on-type for the POS customer field (+ duplicate surfacing)
  recognize:  (q, opts = {}) => api.get('/customers/recognize/', { params: { q, ...opts } }),
  // Autocomplete for the new-customer address fields (values already stored). field: area|district|landmark
  addressSuggest: (field, q, area = '') => api.get('/customers/address-suggest/', { params: { field, q, area } }),
  // Compact Customer-360 for the POS side-drawer
  posSummary: (id, params = {}) => api.get(`/customers/${id}/pos-summary/`, { params }),
  // P-05 contact consent — the backend owns the rule; POST needs customers edit
  consent: (id) => api.get(`/customers/${id}/consent/`),
  recordConsent: (id, purpose, granted, source = 'counter') =>
    api.post(`/customers/${id}/consent/`, { purpose, granted, source }),
  // Revalidated repeat-order proposal (never blind-copy). opts: { branch, invoice }
  repeatOrder: (id, opts = {}) => api.get(`/customers/${id}/repeat-order/`, { params: opts }),
  // Digital receipt payload + channel send (whatsapp/sms/email/print; honest stubs)
  receipt:     (id, invoice) => api.get(`/customers/${id}/receipt/`, { params: invoice ? { invoice } : {} }),
  sendReceipt: (id, channel, invoice) => api.post(`/customers/${id}/receipt/`, { channel, invoice }),
  // Configurable CRM segmentation thresholds (admin PATCH)
  segmentationConfig:      () => api.get('/customers/segmentation-config/'),
  updateSegmentationConfig: (data) => api.patch('/customers/segmentation-config/', data),
  create:     (data) => api.post('/customers/', data),
  update:     (id, data) => api.patch(`/customers/${id}/`, data),

  // purchases — pass doc_code param if filtering
  purchases:  (id, docCode) =>
    api.get(`/customers/${id}/purchases/`,
      docCode ? { params: { doc_code: docCode } } : {}),

  reservations: (id) => api.get(`/customers/${id}/reservations/`),
  unmetDemand:  (id) => api.get(`/customers/${id}/unmet-demand/`),
  topItems:     (id) => api.get(`/customers/${id}/top_items/`),
  addNote:      (id, note) => api.post(`/customers/${id}/notes/`, { note }),
  deleteNote:   (customerId, noteId) =>
    api.delete(`/customers/${customerId}/notes/${noteId}/`),
  updateConditions: (id, chronic_conditions) =>
    api.patch(`/customers/${id}/update_conditions/`, { chronic_conditions }),

  // 360° patient profile — aggregates chronic meds, timeline, purchases, etc.
  patientProfile:    (id)         => api.get(`/customers/${id}/patient-profile/`),
  timeline:          (id, limit = 50) => api.get(`/customers/${id}/timeline/`, { params: { limit } }),

  // Health profile (CustomerHealthProfile — structured chronic conditions)
  healthProfile:     (id)         => api.get(`/customers/${id}/health-profile/`),
  updateHealthProfile:(id, data)  => api.patch(`/customers/${id}/health-profile/`, data),
  refreshHealth:     (id)         => api.post(`/customers/${id}/refresh-health/`),

  // Intelligence
  recommendations:   (id, params) => api.get(`/customers/${id}/recommendations/`, { params }),
  churnAtRisk:       (params)     => api.get('/customers/churn-at-risk/', { params }),
}


// ── Items ─────────────────────────────────────────────────────────────────────

export const itemsApi = {
  list:  (params) => api.get('/items/', { params }),
  get:   (id) => api.get(`/items/${id}/`),
  stock: (id) => api.get(`/items/${id}/stock/`),

  /**
   * Wildcard-aware item search.
   * q supports SOFTECH-style wildcards: "pan*500", "*cillin", "amox*"
   * Optional: branch_id → includes qty_at_branch in results.
   */
  // noLive: PG catalog only — never a live SOFTECH read (the POS, during a sale)
  wildcardSearch: (q, branchId = null, { network = false, noLive = false } = {}) =>
    api.get('/items/softech-search/', {
      params: { q, ...(branchId ? { branch_id: branchId } : {}), ...(network ? { network: 1 } : {}),
                ...(noLive ? { no_live: 1 } : {}) },
    }),

  /**
   * Returns all distinct filter dropdown options for the items catalog.
   * Response: { medicine_types, categories, suppliers, families,
   *             insurance_types, item_level_options, trans_options,
   *             nosale_classif_options, store_classif_options }
   */
  filterOptions: () => api.get('/items/filter-options/'),

  // Full intelligence aggregator (all modules in one call)
  fullIntel:     (softech_id)            => api.get(`/items/${softech_id}/intel/`),

  // Ingredient maps (chronic module write via catalog API)
  listIngredients:  (softech_id)         => api.get(`/items/${softech_id}/ingredients/`),
  addIngredient:    (softech_id, data)   => api.post(`/items/${softech_id}/ingredients/`, data),
  deleteIngredient: (softech_id, map_id) => api.delete(`/items/${softech_id}/ingredients/${map_id}/`),

  // Bundles
  listBundles:   (params) => api.get('/items/bundles/', { params }),
  getBundle:     (id)     => api.get(`/items/bundles/${id}/`),

  // Variant groups
  listVariantGroups: (params) => api.get('/items/variant-groups/', { params }),

  // Per-branch top-sellers for the POS Quick-Sell grid
  quickSell: (branchId, opts = {}) => api.get('/items/quick-sell/', { params: { branch: branchId, ...opts } }),

  // Merchandising tags
  listTags:   (params) => api.get('/items/tags/', { params }),
  createTag:  (data)   => api.post('/items/tags/', data),
  updateTag:  (id, data) => api.patch(`/items/tags/${id}/`, data),
  deleteTag:  (id)     => api.delete(`/items/tags/${id}/`),
  assignTag:  (itemId, tagId) => api.post(`/items/${itemId}/tags/`, { tag_id: tagId }),
  unassignTag:(itemId, tagId) => api.delete(`/items/${itemId}/tags/${tagId}/`),
  categoryTree: () => api.get('/items/category-tree/'),
}

// ── Offers & promotions (Phase 3 — evaluation only; no SOFTECH write yet) ──────

export const posAlternativesApi = {
  /** Verified alternatives (approved active ingredients only) — {verified, same[], other[]}. */
  get: (item, branch) => api.get('/composition/alternatives/', { params: { item, ...(branch ? { branch } : {}) } }),
}

// ── Counselling (Project 4, doc 34): drug assistant, pharmacist-approved sheets, WhatsApp card ──
export const counsellingApi = {
  status:   ()             => api.get('/counselling/status/'),
  list:     (params)       => api.get('/counselling/content/', { params }),
  get:      (id)           => api.get(`/counselling/content/${id}/`),
  create:   (data)         => api.post('/counselling/content/', data),
  update:   (id, data)     => api.patch(`/counselling/content/${id}/`, data),
  submit:   (id)           => api.post(`/counselling/content/${id}/submit/`),
  approve:  (id)           => api.post(`/counselling/content/${id}/approve/`),
  retire:   (id, reason)   => api.post(`/counselling/content/${id}/retire/`, { reason }),
  link:     (id, itemIds)  => api.post(`/counselling/content/${id}/link/`, { item_ids: itemIds }),
  unlink:   (id, itemId)   => api.post(`/counselling/content/${id}/unlink/`, { item_id: itemId }),
  suggest:  (id)           => api.get(`/counselling/content/${id}/suggest-items/`),
  versions: (id)           => api.get(`/counselling/content/${id}/versions/`),
  needs:    ()             => api.get('/counselling/content/needs/'),
  aiDraft:  (itemId)       => api.post('/counselling/content/ai-draft/', { item_id: itemId }),
  assistant:(itemId, branch) => api.get(`/counselling/assistant/${itemId}/`, { params: branch ? { branch } : {} }),
  previewCard: (data)      => api.post('/counselling/cards/preview/', data),
  sendCard:    (data)      => api.post('/counselling/cards/send/', data),
}

// ── Crews «الأطقم» (2026-11-13): /crews. Reads need crews view, every write crews edit (server) ──
export const crewsApi = {
  list:          (archived = false) => api.get('/crews/', { params: archived ? { archived: 1 } : {} }),
  create:        (data)             => api.post('/crews/', data),
  get:           (id)               => api.get(`/crews/${id}/`),
  update:        (id, data)         => api.patch(`/crews/${id}/`, data),
  remove:        (id)               => api.delete(`/crews/${id}/`),
  unarchive:     (id)               => api.post(`/crews/${id}/unarchive/`),
  members:       (id, date)         => api.get(`/crews/${id}/members/`, { params: date ? { date } : {} }),
  history:       (id, params)       => api.get(`/crews/${id}/history/`, { params }),
  addRule:       (id, data)         => api.post(`/crews/${id}/rules/`, data),
  endRule:       (id, rid, on)      => api.post(`/crews/${id}/rules/${rid}/end/`, { on }),
  replaceRule:   (id, rid, data)    => api.post(`/crews/${id}/rules/${rid}/replace/`, data),
  addManual:     (id, data)         => api.post(`/crews/${id}/manual/`, data),
  endManual:     (id, mid, on)      => api.post(`/crews/${id}/manual/${mid}/end/`, { on }),
  preview:       (data)             => api.post('/crews/preview/', data),
  options:       ()                 => api.get('/crews/options/'),
  unattributed:  (params)           => api.get('/crews/unattributed-sales/', { params }),
  genericConfig: ()                 => api.get('/crews/unattributed-sales/config/'),
  setGeneric:    (data)             => api.put('/crews/unattributed-sales/config/', data),
}

// ── Data health (data lifecycle Stage 5, doc 36): /data-health. Rules, held files, restore = admin (server) ──
export const dataHealthApi = {
  growth:     ()               => api.get('/data-health/growth/'),
  problems:   ()               => api.get('/data-health/problems/'),
  refresh:    ()               => api.post('/data-health/refresh/'),
  rules:      ()               => api.get('/data-health/rules/'),
  updateRule: (key, data)      => api.patch(`/data-health/rules/${key}/`, data),
  preview:    (key)            => api.post(`/data-health/rules/${key}/preview/`),
  held:       (state = 'held') => api.get('/data-health/held/', { params: { state } }),
  thumbnail:  (id)             => api.get(`/data-health/held/${id}/thumbnail/`, { responseType: 'blob' }),
  restore:    (id)             => api.post(`/data-health/held/${id}/restore/`),
}

export const offersApi = {
  // Offer CRUD (OfferViewSet) — write gated to admin/supervisor/purchasing server-side
  list:   (params) => api.get('/offers/', { params }),
  get:    (id) => api.get(`/offers/${id}/`),
  create: (data) => api.post('/offers/', data),
  update: (id, data) => api.patch(`/offers/${id}/`, data),
  remove: (id) => api.delete(`/offers/${id}/`),
  // Deterministic discount plan for a basket (read-only). body:
  // { basket:[{softech_id,qty,unit_price}], customer, branch, channel }
  evaluate: (body) => api.post('/offers/evaluate/', body),
  // DRY-RUN attach preview: adds per-line cust_discp + SOFTECH-recompute reconcile.
  // Writes nothing, no SOFTECH contact. Same body as evaluate.
  attachPreview: (body) => api.post('/offers/evaluate/', { ...body, attach_preview: true }),
  // Margin-protection floor (admin PATCH); cost/margin masked for other roles
  marginConfig:       () => api.get('/offers/margin-config/'),
  updateMarginConfig: (data) => api.patch('/offers/margin-config/', data),
  // Historical manual-promo detection (read-only provenance; no SOFTECH writes)
  manualMatches:  (params) => api.get('/offers/manual-matches/', { params }),
  runDetection:   (data = {}) => api.post('/offers/detect-manual/', data),
  // Attach offers onto a real POS order (PG-only; gated by POS_OFFERS_EXECUTION_ENABLED)
  applyToOrder:   (orderId, commit = true) => api.post('/offers/apply-to-order/', { order: orderId, commit }),
  // Flexible product selector (config UI): whitelisted fields + live preview of matches
  targetFields:   () => api.get('/offers/target-fields/'),
  targetPreview:  (body) => api.post('/offers/target-preview/', body),
  // Distinct real values for a dropdown/code field (producers, suppliers, families…)
  fieldValues:    (field, q) => api.get('/offers/field-values/', { params: { field, q } }),
  // Contradiction checks for a SAVED offer (no items / loss / overlap / priority)
  validate:       (id) => api.get(`/offers/${id}/validate/`),
  // Channel A: flat-rate offer → item posdiscp. Plan = dry-run diff (no SOFTECH write).
  posdiscpPlan:   (id) => api.get(`/offers/${id}/posdiscp-plan/`),
  posdiscpApply:  (id, confirm = false) => api.post(`/offers/${id}/posdiscp-apply/`, { confirm }),
  // Channel B: gift/spend/single-percent → SOFTECH native specialoffers table (dry-run plan).
  promoPlan:      (id) => api.get(`/offers/${id}/promo-plan/`),
  promoApply:     (id, confirm = false) => api.post(`/offers/${id}/promo-apply/`, { confirm }),
}

// ── Universal search (cross-domain: items + customers + orders + reservations) ──

export const searchApi = {
  /**
   * One box across every domain. Backend enforces the safety rule: item identity
   * (code/barcode) is matched EXACTLY (result.exact=true); names are fuzzy.
   * opts: { branch, types: 'items,customers', limit }
   * → { query, count, results: { items, customers, orders, reservations } }
   */
  universal: (q, opts = {}) => api.get('/search/universal', { params: { q, ...opts } }),
}

// ── Branches ──────────────────────────────────────────────────────────────────

export const branchesApi = {
  // params.scope: 'live' (default: HQ + retail) | 'live_hq' | 'retail' (no HQ) | 'all' | 'pending' (last two admin only)
  list:    (params) => api.get('/branches/', { params }),
  // admin: every kind, incl. closed/pending/call-center; non-admins (403) get the live list instead
  listAll: () => api.get('/branches/', { params: { scope: 'all' } })
    .catch(e => (e?.response?.status === 403 ? api.get('/branches/') : Promise.reject(e))),

  // Branch fields — admin only
  update:  (branchId, data) => api.patch(`/branches/${branchId}/`, data),

  // BranchSettings feature flags — admin only
  getSettings:    (branchId) => api.get(`/branches/${branchId}/settings/`),
  updateSettings: (branchId, data) => api.patch(`/branches/${branchId}/settings/`, data),
}

// ── Sync ──────────────────────────────────────────────────────────────────────

export const softechParallelApi = {                                                       // Stage 0: writer gates + parity
  gates:       (cursor) => api.get('/softech-parallel/gates/', cursor ? { params: { cursor } } : undefined),
  switchGate:  (body) => api.post('/softech-parallel/gates/switch/', body),
  parityCases: (params = {}) => api.get('/softech-parallel/parity-cases/', { params }),
}

export const syncApi = {
  status:       () => api.get('/sync/status/'),
  trigger:      (full = false) => api.post('/sync/trigger/', { full }),
  logs:         () => api.get('/sync/logs/'),
  branchHealth: (probe = false) => api.get('/sync/branch-health/', probe ? { params: { probe: 1 } } : undefined),
  schedulerStatus: () => api.get('/sync/scheduler-status/'),
  softechLoad:  (hours = 24) => api.get('/sync/softech-load/', { params: { hours } }),
  slowRequests: (days = 14, sort = 'p95', limit = 10) =>                               // P-56 + perf stage 1
    api.get('/sync/slow-requests/', { params: { days, sort, limit } }),
  writerSwitches: () => api.get('/sync/writer-switches/'),                              // P-54
  deltaShadow: (days = 7) => api.get('/sync/delta-shadow/', { params: { days } }),     // doc 40 §6 shadow report
  // Per-domain data freshness for module freshness bars. `domains` = array e.g. ['stock'].
  freshness:    (domains) => api.get('/sync/freshness/', domains?.length ? { params: { domains: domains.join(',') } } : undefined),
  // Trigger a specific tiered lane ('fast' = stock+sales, ~15s; 'slow'; 'full').
  triggerLane:  (lane) => api.post('/sync/trigger/', { lane }),
}

// ── Access (network badge + trusted networks, security N1) ───────────────────

export const accessApi = {
  whoami:        () => api.get('/access/whoami/'),
  networks:      () => api.get('/access/networks/'),
  createNetwork: (data) => api.post('/access/networks/', data),
  updateNetwork: (id, data) => api.patch(`/access/networks/${id}/`, data),
  deleteNetwork: (id) => api.delete(`/access/networks/${id}/`),
  devices:       (params) => api.get('/access/devices/', { params }),
  updateDevice:  (id, data) => api.patch(`/access/devices/${id}/`, data),
  approveDevice: (id) => api.post(`/access/devices/${id}/approve/`),
  blockDevice:   (id, note) => api.post(`/access/devices/${id}/block/`, { note }),
  retireDevice:  (id) => api.post(`/access/devices/${id}/retire/`),
  bulkApproveDevices: (ids) => api.post('/access/devices/bulk-approve/', { ids }),
  zonePolicies:  () => api.get('/access/zone-policies/'),
  zonePolicyChoices: () => api.get('/access/zone-policies/choices/'),
  updateZonePolicy: (id, data) => api.patch(`/access/zone-policies/${id}/`, data),
}

// ── Dashboard ─────────────────────────────────────────────────────────────────

export const dashboardApi = {
  summary:   (params) => api.get('/dashboard/summary/', { params }),
  followups: ()       => api.get('/dashboard/followups/'),
  purchasing:(days)   => api.get('/dashboard/purchasing/', { params: { days } }),
  supply:    (days)   => api.get('/dashboard/supply/', { params: { days } }),   // doc 24 KPIs
}


// ── Personal Dashboard (per-user SOFTECH identity claims + configurable widgets) ──

// In-app help (دليل الاستخدام) — /api/help/. Reading: everyone; edits: help/edit grant.
export const helpApi = {
  index:      ()                 => api.get('/help/'),
  screen:     (key, params = {}) => api.get(`/help/screens/${key}/`, { params }),
  module:     (key)              => api.get(`/help/modules/${key}/`),
  search:     (q, params = {})   => api.get('/help/search/', { params: { q, ...params } }),
  save:       (key, data, note, public_note = '') => api.put(`/help/screens/${key}/`, { data, note, public_note }),
  revert:     (key, note)        => api.delete(`/help/screens/${key}/`, { data: { note } }),
  revisions:  (key)              => api.get(`/help/screens/${key}/revisions/`),
  feedback:   (payload)          => api.post('/help/feedback/', payload),
  feedbackList: (params = {})    => api.get('/help/feedback/', { params }),
  resolveFeedback: (id, resolved = true) => api.post(`/help/feedback/${id}/resolve/`, { resolved }),
  stats:      (days = 30)        => api.get('/help/stats/', { params: { days } }),
  whatsNew:   ()                 => api.get('/help/whats-new/'),
  whatsNewSeen: ()               => api.post('/help/whats-new/'),
  notesLog:   (days = 30)        => api.get('/help/notes-log/', { params: { days } }),
  checkNote:  (kind, key, note, data) => api.post('/help/notes-check/', { kind, key, note, data }),
  glossary:   ()                 => api.get('/help/glossary/'),
  addTerm:    (data)             => api.post('/help/glossary/', data),
  saveTerm:   (id, data)         => api.put(`/help/glossary/${id}/`, data),
  deleteTerm: (id)               => api.delete(`/help/glossary/${id}/`),
  scanGlossary: (screen_key, data) => api.post('/help/glossary/scan/', { screen_key, data }),
  scanTrainingGlossary: (kind, key, data) => api.post('/help/glossary/scan/', { kind, key, data }),
  firstDay:   (mobile = false)   => api.get('/help/first-day/', { params: mobile ? { mobile: 1 } : {} }),
  hideFirstDay: (hidden = true)  => api.post('/help/first-day/', { hidden }),
  tourEvent:  (payload)          => api.post('/help/tour-event/', payload),
  journey:        (id)             => api.get(`/help/journeys/${id}/`),
  saveJourney:    (id, data, note) => api.put(`/help/journeys/${id}/`, { data, note }),
  revertJourney:  (id, note)       => api.delete(`/help/journeys/${id}/`, { data: { note } }),
  usage:      (days = 30)        => api.get('/help/usage/', { params: { days } }),
  ask:        (payload)          => api.post('/help/ask/', payload),
  manual:     (params)           => api.get('/help/manual/', { params }),
  training:   (kind, key)        => api.get(`/help/training/${kind}/${key}/`),
  saveTraining: (kind, key, data, note, public_note = '') => api.put(`/help/training/${kind}/${key}/`, { data, note, public_note }),
  revertTraining: (kind, key, note) => api.delete(`/help/training/${kind}/${key}/`, { data: { note } }),
  onboarding: (role)             => api.get('/help/onboarding/', { params: role ? { role } : {} }),
  productTour: (params = {})     => api.get('/help/product-tour/', { params }),
  learned:    (screen_key, done = true) => api.post('/help/onboarding/learned/', { screen_key, done }),
  team:       (params = {})      => api.get('/help/onboarding/team/', { params }),
  remind:     (staff_ids)        => api.post('/help/onboarding/remind/', { staff_ids }),
  quiz:       (module)           => api.get(`/help/quizzes/${module}/`),
  submitQuiz: (module, answers)  => api.post(`/help/quizzes/${module}/submit/`, { answers }),
}

export const personalApi = {
  // C23 saved filters per user on worklist screens (own + shared with my role)
  savedViews:      (screen)    => api.get('/personal/saved-views/', { params: { screen } }),
  createSavedView: (data)      => api.post('/personal/saved-views/', data),
  updateSavedView: (id, data)  => api.patch(`/personal/saved-views/${id}/`, data),
  deleteSavedView: (id)        => api.delete(`/personal/saved-views/${id}/`),

  // Person search for claiming an identity — kind: 'supplier' | 'customer'
  searchPersons: (q, kind) => api.get('/personal/persons/search/', { params: { q, ...(kind ? { kind } : {}) } }),

  // Identity claims
  identities:       ()      => api.get('/personal/identities/'),
  claimIdentity:    (data)  => api.post('/personal/identities/', data),
  deleteIdentity:   (id)    => api.delete(`/personal/identities/${id}/`),
  // Admin review queue
  pendingIdentities:()      => api.get('/personal/identities/pending/'),
  reviewIdentity:   (id, action, note) =>
    api.post(`/personal/identities/${id}/review/`, { action, note }),

  // Widgets
  catalog:      ()          => api.get('/personal/widgets/catalog/'),
  widgets:      ()          => api.get('/personal/widgets/'),
  addWidget:    (data)      => api.post('/personal/widgets/', data),
  updateWidget: (id, data)  => api.patch(`/personal/widgets/${id}/`, data),
  deleteWidget: (id)        => api.delete(`/personal/widgets/${id}/`),
  layout:       (items)     => api.post('/personal/widgets/layout/', items),
  widgetData:   (id, refresh) =>
    api.get(`/personal/widgets/${id}/data/`, refresh ? { params: { refresh: 1 } } : {}),

  // Document remarks (stktransm.comments) — read rides in widgetData; this is the write
  capabilities:  ()     => api.get('/personal/me/capabilities/'),
  setComment:    (data) => api.post('/personal/documents/comment/', data),
  setChequeNote: (data) => api.post('/personal/cheques/note/', data),
  setRevision:   (data) => api.post('/personal/revision/', data),
}

// Per-user grid column order (useColumnOrder) — own data only; response { grid, order: [] }
export const gridLayoutApi = {
  get:   (grid)        => api.get(`/personal/grid-layouts/${grid}/`),
  put:   (grid, order) => api.put(`/personal/grid-layouts/${grid}/`, { order }),
  reset: (grid)        => api.delete(`/personal/grid-layouts/${grid}/`),
}

// ── Gamification (التحفيز) — own data open to all; reports/config gated server-side ──
export const gamificationApi = {
  me:          ()            => api.get('/gamification/me/'),
  leaderboard: (params = {}) => api.get('/gamification/leaderboard/', { params }),
  branches:    (params = {}) => api.get('/gamification/branches/', { params }),
  rules:       ()            => api.get('/gamification/rules/'),
  levels:      ()            => api.get('/gamification/levels/'),
  badges:      (params = {}) => api.get('/gamification/badges/', { params }),
  updateRule:  (key, data)   => api.patch(`/gamification/rules/${key}/`, data),
  updateLevel: (n, data)     => api.patch(`/gamification/levels/${n}/`, data),
  updateBadge: (key, data)   => api.patch(`/gamification/badges/${key}/`, data),
  adjust:      (data)        => api.post('/gamification/adjust/', data),
  run:         (data = {})   => api.post('/gamification/run/', data),
  report:      (params = {}) => api.get('/gamification/reports/overview/', { params }),
  exportReport:(params = {}) => api.get('/gamification/reports/export/', { params, responseType: 'blob' }),
  changes:     ()            => api.get('/gamification/changes/'),
  // reward catalog
  rewards:      (params = {}) => api.get('/gamification/rewards/', { params }),
  createReward: (data)        => api.post('/gamification/rewards/', data),
  updateReward: (id, data)    => api.patch(`/gamification/rewards/${id}/`, data),
  wallet:       ()            => api.get('/gamification/wallet/'),
  redeem:       (data)        => api.post('/gamification/redemptions/', data),
  redemptions:  (params = {}) => api.get('/gamification/redemptions/', { params }),
  cancelRedemption: (id, data = {}) => api.post(`/gamification/redemptions/${id}/cancel/`, data),
  fulfilRedemption: (id, data = {}) => api.post(`/gamification/redemptions/${id}/fulfil/`, data),
  // monthly champions
  champions:      (params = {}) => api.get('/gamification/champions/', { params }),
  crownChampions: (data = {})   => api.post('/gamification/champions/crown/', data),
  revokeChampion: (id, data)    => api.post(`/gamification/champions/${id}/revoke/`, data),
  // branch team challenges
  challenges:        ()         => api.get('/gamification/challenges/'),
  createChallenge:   (data)     => api.post('/gamification/challenges/', data),
  updateChallenge:   (id, data) => api.patch(`/gamification/challenges/${id}/`, data),
  evaluateChallenge: (id)       => api.post(`/gamification/challenges/${id}/evaluate/`),
}

// ── Notifications ─────────────────────────────────────────────────────────────

export const targetsApi = {
  list:   (params = {}) => api.get('/incentives/targets/', { params }),
  create: (data)        => api.post('/incentives/targets/', data),
  update: (id, data)    => api.patch(`/incentives/targets/${id}/`, data),
  remove: (id)          => api.delete(`/incentives/targets/${id}/`),
  // live call-center crews a target can name (served under the targets permission)
  crews:  ()            => api.get('/incentives/targets/crews/'),
}

// Branch-KPI forecasting (doc 16)
export const kpiApi = {
  board: (params = {}) => api.get('/forecasting/kpi-board/', { params }),
  // Legacy-format target workbook (one sheet per model: a,b,avg) — forecast targets + achieved.
  exportSheet: (params = {}) => api.get('/forecasting/kpi-board/export/', { params, responseType: 'blob' }),
  // On-demand rebuild of the current month + any stale recent month's rollups (background).
  refresh: () => api.post('/forecasting/kpi-board/refresh/'),
  // Rollup freshness for the current + previous months ({running, months:[{year,month,computed_at,stale}]}).
  refreshStatus: () => api.get('/forecasting/kpi-board/refresh/'),
  // Daily follow-up board for salespeople with an assigned target this month (achieved resolved live).
  salespersonBoard: (params = {}) => api.get('/forecasting/salesperson-board/', { params }),
}

// Forecast scenarios (doc 16, Phase 3)
export const forecastApi = {
  list:    (params = {}) => api.get('/forecasting/scenarios/', { params }),
  create:  (data)        => api.post('/forecasting/scenarios/', data),
  get:     (id)          => api.get(`/forecasting/scenarios/${id}/`),
  update:  (id, data)    => api.patch(`/forecasting/scenarios/${id}/`, data),
  remove:  (id)          => api.delete(`/forecasting/scenarios/${id}/`),
  factors: (id, rows)    => api.patch(`/forecasting/scenarios/${id}/factors/`, rows),
  generate:(id)          => api.post(`/forecasting/scenarios/${id}/generate/`),
  results: (id, params={})=> api.get(`/forecasting/scenarios/${id}/results/`, { params }),
  commit:  (id)          => api.post(`/forecasting/scenarios/${id}/commit/`),
  // per-cell pull: set ONE target (branch/scope × metric) from this scenario's forecast
  commitCell:(id, data)  => api.post(`/forecasting/scenarios/${id}/commit-cell/`, data),
  // rolling outlook: running month + next N months per branch + chain (read-only)
  plan:    (params = {}) => api.get('/forecasting/plan/', { params }),
  // backtest — model accuracy on history
  backtestList:  ()      => api.get('/forecasting/backtest/'),
  backtestRun:   (data={})=> api.post('/forecasting/backtest/run/', data),
  // full-scenario Excel export (per-KPI branch rows + totals + factors)
  exportScenario:(id)    => api.get(`/forecasting/scenarios/${id}/export/`, { responseType: 'blob' }),
  // grounded reference values (seasonality/benchmark/growth/inflation)
  references:        ()      => api.get('/forecasting/references/'),
  computeReferences: (data={})=> api.post('/forecasting/references/', data),
  applyReferences:   (id)    => api.post(`/forecasting/scenarios/${id}/apply-references/`),
  // profit-exclusion list (items removed from معامل الربحية)
  profitExclusions:     ()        => api.get('/forecasting/profit-exclusions/'),
  profitExclusionAdd:   (data)    => api.post('/forecasting/profit-exclusions/', data),
  profitExclusionSet:   (id, data)=> api.patch(`/forecasting/profit-exclusions/${id}/`, data),
  profitExclusionDel:   (id)      => api.delete(`/forecasting/profit-exclusions/${id}/`),
}

// Narrative insights / automated audit (doc 18)
export const insightsApi = {
  reports:  (params = {}) => api.get('/insights/reports/', { params }),
  report:   (id)          => api.get(`/insights/reports/${id}/`),
  generate: (data = {})   => api.post('/insights/reports/generate/', data),
  scopes:   (id)          => api.get(`/insights/reports/${id}/scopes/`),
  scoped:   (id, params)  => api.get(`/insights/reports/${id}/scoped/`, { params }),
  freshness:(params = {}) => api.get('/insights/reports/freshness/', { params }),
  backfill: (data = {})   => api.post('/insights/reports/backfill/', data),
  rules:    ()            => api.get('/insights/rules/'),
  updateRule: (id, data)  => api.patch(`/insights/rules/${id}/`, data),
  exceptions: (params = {}) => api.get('/insights/exceptions/', { params }),   // C32 weekly HQ list
}

// Phone alerts (WhatsApp) admin API — admin + supervisor only (enforced server-side)
export const phoneAlertsApi = {
  modes:         ()           => api.get('/notifications/phone-alerts/modes/'),
  policies:      ()           => api.get('/notifications/phone-alerts/policies/'),
  savePolicies:  (rows)       => api.patch('/notifications/phone-alerts/policies/', rows),
  owners:        ()           => api.get('/notifications/phone-alerts/owners/'),
  addOwner:      (data)       => api.post('/notifications/phone-alerts/owners/', data),
  updateOwner:   (id, data)   => api.patch(`/notifications/phone-alerts/owners/${id}/`, data),
  deleteOwner:   (id)         => api.delete(`/notifications/phone-alerts/owners/${id}/`),
  branchMobiles: ()           => api.get('/notifications/phone-alerts/branch-mobiles/'),
  saveBranchMobile: (data)    => api.patch('/notifications/phone-alerts/branch-mobiles/', data),
  testBranchMobile: (branchId) => api.post(`/notifications/phone-alerts/branch-mobiles/${branchId}/test/`),
  channel:       ()           => api.get('/notifications/phone-alerts/channel/'),
  saveChannel:   (accountId)  => api.put('/notifications/phone-alerts/channel/', { channel_account_id: accountId || null }),
  log:           (params)     => api.get('/notifications/phone-alerts/log/', { params }),
  logDetail:     (id)         => api.get(`/notifications/phone-alerts/log/${id}/`),
  switches:      ()           => api.get('/notifications/phone-alerts/switches/'),
}

export const notificationsApi = {
  list:        (params = {}) => api.get('/notifications/', { params }),
  unreadCount: (params = {}) => api.get('/notifications/unread-count/', { params }),
  categoryCounts: ()         => api.get('/notifications/category-counts/'),
  markRead:    (id)          => api.post(`/notifications/${id}/read/`),
  markAllRead: (params = {}) => api.post('/notifications/mark-all-read/', null, { params }),
  deleteOne:   (id)          => api.delete(`/notifications/${id}/`),
  clearAll:    ()            => api.delete('/notifications/clear-all/'),
  deleteOld:   ()            => api.delete('/notifications/delete-old/'),

  // Snooze ("remind me later" on a notification)
  snooze:      (id, body)    => api.post(`/notifications/${id}/snooze/`, body),

  // Bulk actions (inbox): {ids, action: 'read'|'delete'|'snooze', minutes?}
  bulk:        (body)        => api.post('/notifications/bulk/', body),

  // Announcements / internal broadcast
  announcements:       ()        => api.get('/notifications/announcements/'),
  createAnnouncement:  (data)    => api.post('/notifications/announcements/', data),
  ackAnnouncement:     (id)      => api.post(`/notifications/announcements/${id}/ack/`),
  announcementStats:   (id)      => api.get(`/notifications/announcements/${id}/`),
  deleteAnnouncement:  (id)      => api.delete(`/notifications/announcements/${id}/`),

  // Personal reminders (private, lightweight)
  reminders:        (params = {}) => api.get('/notifications/reminders/', { params }),
  createReminder:   (data)        => api.post('/notifications/reminders/', data),
  deleteReminder:   (id)          => api.delete(`/notifications/reminders/${id}/`),

  // User notification preferences
  getPreferences:    ()       => api.get('/notifications/preferences/'),
  updatePreferences: (data)   => api.patch('/notifications/preferences/', data),

  // Web Push (VAPID) — browser push subscriptions
  vapidPublicKey:  ()          => api.get('/notifications/push/vapid-public-key/'),
  pushSubscribe:   (sub)       => api.post('/notifications/push/subscribe/', sub),
  pushUnsubscribe: (body)      => api.post('/notifications/push/unsubscribe/', body),

  // Chatter
  chatterList: (modelName, recordId, params = {}) =>
    api.get(`/notifications/chatter/${modelName}/${recordId}/`, { params }),
  chatterPost: (modelName, recordId, message) =>
    api.post(`/notifications/chatter/${modelName}/${recordId}/post/`, { message }),
  // files: { attachment?, voiceNote? } — voiceNote goes to the dedicated field so
  // an image AND a voice note can ride the same message.
  chatterPostWithFile: (modelName, recordId, message, files = {}) => {
    const { attachment, voiceNote } = files
    const fd = new FormData()
    if (message)    fd.append('message', message)
    if (attachment) fd.append('attachment', attachment)
    if (voiceNote)  fd.append('voice_note', voiceNote)
    return api.post(
      `/notifications/chatter/${modelName}/${recordId}/post/`,
      fd,
      { headers: { 'Content-Type': 'multipart/form-data' } },
    )
  },
}

// ── QA branch inspections ───────────────────────────────────────────────────
export const qaApi = {
  templates: ()         => api.get('/qa/templates/'),
  list:      (params)   => api.get('/qa/inspections/', { params }),
  get:       (id)       => api.get(`/qa/inspections/${id}/`),
  create:    (data)     => api.post('/qa/inspections/', data),
  update:    (id, data) => api.patch(`/qa/inspections/${id}/`, data),
  submit:    (id, data) => api.post(`/qa/inspections/${id}/submit/`, data),
  // C31 fridge log
  fridges:   (params)   => api.get('/qa/fridges/', { params }),
  createFridge: (data)  => api.post('/qa/fridges/', data),
  fridgeMonth: (id, month) => api.get(`/qa/fridges/${id}/month/`, { params: { month } }),
  recordFridgeReading: (data) => api.post('/qa/fridge-readings/', data),
}

// ── Transfers ─────────────────────────────────────────────────────────────────

export const transfersApi = {
  // CRUD
  list:    (params, config) => api.get('/transfers/', { params, ...config }),
  get:     (id)     => api.get(`/transfers/${id}/`),
  create:  (data)   => api.post('/transfers/', data),
  // save + submit in one server transaction: a refused submit saves nothing (full audit FE-11)
  createAndSubmit: (data) => api.post('/transfers/', data, { params: { submit: 1 } }),
  update:  (id, data) => api.patch(`/transfers/${id}/`, data),
  delete:  (id)     => api.delete(`/transfers/${id}/`),

  // State machine actions
  submit:     (id)         => api.post(`/transfers/${id}/submit/`),
  approve:    (id, data)   => api.post(`/transfers/${id}/approve/`, data || {}),
  reject:     (id, data)   => api.post(`/transfers/${id}/reject/`, data),
  revision:   (id, data)   => api.post(`/transfers/${id}/revision/`, data),
  sendToERP:  (id, data)   => api.post(`/transfers/${id}/send-to-erp/`, data),
  complete:   (id, data)   => api.post(`/transfers/${id}/complete/`, data || {}),
  cancel:     (id)         => api.post(`/transfers/${id}/cancel/`),
  cancelPacked: (id, data) => api.post(`/transfers/${id}/cancel-packed/`, data || {}),

  // «تجهيز التحويل»: live stock + lots, save lots, pack, and the branch-pair route table
  prepare:    (id)         => api.get(`/transfers/${id}/prepare/`),
  saveLots:   (id, data)   => api.put(`/transfers/${id}/lots/`, data),
  pack:       (id, data)   => api.post(`/transfers/${id}/pack/`, data),
  // S2 direct SOFTECH writer: the 125 preview, the retry, and the person's way out of «تعذّر الإدخال»
  preview125:   (id)       => api.get(`/transfers/${id}/preview-125/`),
  retryWrite:   (id)       => api.post(`/transfers/${id}/retry-write/`),
  resolveWrite: (id, data) => api.post(`/transfers/${id}/resolve-write/`, data),
  routes:     ()           => api.get('/transfers/routes/'),
  saveRoutes: (data)       => api.put('/transfers/routes/', data),

  // Item management
  addItem:    (id, data)   => api.post(`/transfers/${id}/items/`, data),
  removeItem: (id, itemId) => api.delete(`/transfers/${id}/items/${itemId}/`),
  updateItem: (id, itemId, data) => api.patch(`/transfers/${id}/items/${itemId}/`, data),

  // Chatter — supports text, image, and voice note
  getMessages:  (id)       => api.get(`/transfers/${id}/messages/`),
  sendMessage:  (id, data) => {
    const isFormData = data instanceof FormData
    return api.post(`/transfers/${id}/messages/`, data, {
      headers: isFormData ? { 'Content-Type': 'multipart/form-data' } : {},
    })
  },

  // Stock lookup
  itemStock:  (itemId)     => api.get('/transfers/item_stock/', { params: { item_id: itemId } }),

  // Delivery dispatch — POST { delivery_person_name }
  dispatch: (id, data) => api.post(`/transfers/${id}/record-dispatch/`, data),

  // ERP stktrans reference validation — POST { doc_number }
  validateErpRef: (id, data) => api.post(`/transfers/${id}/validate-erp-ref/`, data),

  // Delete a chatter message (soft-delete — tombstone stays)
  deleteMessage:  (id, messageId) => api.delete(`/transfers/${id}/messages/${messageId}/`),

  // Print receipt — returns structured receipt data
  printReceipt:   (id) => api.get(`/transfers/${id}/print/`),

  // WhatsApp share — returns { message_text }
  shareWhatsapp:  (id) => api.post(`/transfers/${id}/share-whatsapp/`),

  // ERP match verification — admin/purchasing manual trigger
  checkErpMatch: (id) => api.post(`/transfers/${id}/check-erp-match/`),

  // Analytics & reporting
  analytics:         (params) => api.get('/transfers/analytics/', { params }),
  discrepancyReport: (params) => api.get('/transfers/discrepancy-report/', { params }),
}




export const purchasingApi = {
  // Engine runs (audit log)
  runs:        (params)  => api.get('/purchasing/runs/', { params }),
  latestRun:   ()        => api.get('/purchasing/runs/latest/'),
  lastAttempt: ()        => api.get('/purchasing/runs/latest/', { params: { any: 1 } }),
  activeRun:   ()        => api.get('/purchasing/runs/active/'),

  // Trigger a new engine run.
  // data: { params?: { weight_30d, weight_90d, weight_365d, abc_a_threshold, abc_b_threshold } }
  // Omit data (or pass {}) to use the current saved EngineConfig defaults.
  triggerRun:  (data = {}) => api.post('/purchasing/trigger/', data),
  catchupSync: ()          => api.post('/purchasing/catchup/'),
  syncItems:   ()          => api.post('/purchasing/sync-items/'),

  // Pre-computed summary stats for dashboard header cards (server-side aggregation)
  // Returns: { total_items, count_A/B/C/X, items_with_gap, total_gap_value, total_monthly_value, ... }
  summary:     ()        => api.get('/purchasing/summary/'),

  // Per-item × per-branch metrics
  // params: { branch, abc_class, needs_purchase, search, ordering, page, page_size }
  metrics:     (params, config)  => api.get('/purchasing/metrics/', { params, ...config }),

  // Cross-branch aggregated (ABC dashboard)
  // params: { abc_class, search, ordering, page, page_size }
  aggregated:  (params, config)  => api.get('/purchasing/aggregated/', { params, ...config }),
  seasonality:        ()  => api.get('/purchasing/seasonality/'),
  seasonalityRefresh: ()  => api.post('/purchasing/seasonality/refresh/'),

  // Export — returns file download (arraybuffer for xlsx, blob for csv)
  // params: { format: 'xlsx'|'csv', view: 'branch'|'network'|'aggregated'|'metrics'|'pivot', branch?, abc_class? }
  export:      (params)  => api.get('/purchasing/export/', {
    params,
    responseType: params.format === 'csv' ? 'blob' : 'arraybuffer',
  }),
  // performance Stage 4: the same export as a background job (start -> /export-jobs/<id>/)
  startExport: (params) => api.post('/purchasing/export/jobs/', null, { params }),
  advancedExport: (params) => api.get('/purchasing/advanced-export/', { params, responseType: 'arraybuffer' }),
  advancedPivotExport: (params) => api.get('/purchasing/advanced-pivot-export/', { params, responseType: 'arraybuffer' }),

  // ── Market shortage detector (نواقص السوق) ─────────────────────────────────
  shortageCandidates: (params)      => api.get('/purchasing/shortage/candidates/', { params }),
  shortageDeltas:     ()            => api.get('/purchasing/shortage/deltas/'),
  shortageConfirmed:  (params)      => api.get('/purchasing/shortage/confirmed/', { params }),
  shortageDismissed:  ()            => api.get('/purchasing/shortage/dismissed/'),
  shortageMedTypes:   ()            => api.get('/purchasing/shortage/med-types/'),
  shortageSearch:     (q)           => api.get('/purchasing/shortage/search/', { params: { q } }),
  shortageFlag:       (data)        => api.post('/purchasing/shortage/flag/', data),
  shortageUnflag:     (itemId)      => api.post('/purchasing/shortage/unflag/', { item_id: itemId }),
  shortageDismiss:    (data)        => api.post('/purchasing/shortage/dismiss/', data),
  shortageRetrieve:   (itemId)      => api.post('/purchasing/shortage/retrieve/', { item_id: itemId }),
  shortageExport:     (params)      => api.get('/purchasing/shortage/export/', { params, responseType: 'arraybuffer' }),
  shortageWhatsapp:   (params)      => api.get('/purchasing/shortage/whatsapp/', { params }),
  shortageSuggestMatches: (itemId)  => api.get('/purchasing/shortage/suggest-matches/', { params: { item_id: itemId } }),
  shortageTrends:     ()            => api.get('/purchasing/shortage/trends/'),

  // ── Phantom substitution (مبيعات وهمية) ──
  phantomCandidates:  (params)      => api.get('/purchasing/phantom/candidates/', { params }),
  phantomExcluded:    (params)      => api.get('/purchasing/phantom/excluded/', { params }),
  phantomSummary:     ()            => api.get('/purchasing/phantom/summary/'),
  phantomMedTypes:    ()            => api.get('/purchasing/phantom/med-types/'),
  phantomMonthly:     (params)      => api.get('/purchasing/phantom/monthly/', { params }),
  phantomConfirm:     (data)        => api.post('/purchasing/phantom/confirm/', data),
  phantomExclude:     (data)        => api.post('/purchasing/phantom/exclude/', data),
  phantomReset:       (itemId)      => api.post('/purchasing/phantom/reset/', { item_id: itemId }),

  // ── Demand-spike over-purchase (📈 ذروة الطلب) ──
  spikeCandidates:    (params)      => api.get('/purchasing/spike/candidates/', { params }),
  spikeSummary:       ()            => api.get('/purchasing/spike/summary/'),
  spikeMedTypes:      ()            => api.get('/purchasing/spike/med-types/'),
  spikeConfirm:       (itemId)      => api.post('/purchasing/spike/confirm/', { item_id: itemId }),
  spikeUnconfirm:     (itemId)      => api.post('/purchasing/spike/unconfirm/', { item_id: itemId }),
  // C25 / P-34 tiered cover («🎯 التغطية حسب الفئة», read-only)
  coverTiersSummary:  (params)      => api.get('/purchasing/cover-tiers/summary/', { params }),
  coverTiersLines:    (params)      => api.get('/purchasing/cover-tiers/lines/', { params }),
  coverTiersExport:   (params)      => api.get('/purchasing/cover-tiers/lines/', { params: { ...params, format: 'xlsx' }, responseType: 'blob' }),
  // P-27 dead stock («🧊 مخزون راكد», read-only)
  deadStockSummary:   ()            => api.get('/purchasing/dead-stock/summary/'),
  deadStockLines:     (params)      => api.get('/purchasing/dead-stock/lines/', { params }),
  deadStockExport:    (params)      => api.get('/purchasing/dead-stock/lines/', { params: { ...params, format: 'xlsx' }, responseType: 'blob' }),
  deadStockRecompute: ()            => api.post('/purchasing/dead-stock/recompute/'),
  deadStockRecomputeStatus: ()      => api.get('/purchasing/dead-stock/recompute/'),
  deadStockDecide:    (body)        => api.post('/purchasing/dead-stock/decisions/', body),
  deadStockHold:      (body)        => api.post('/purchasing/dead-stock/strategic-hold/', body),

  // EngineConfig singleton — GET returns current weights/thresholds; PATCH updates them (admin only)
  config:       ()       => api.get('/purchasing/config/'),
  updateConfig: (data)   => api.patch('/purchasing/config/', data),

  // ── Module 2 — Transfer recommendations ────────────────────────────────
  // Latest run metadata (linked to the latest demand run)
  transferRecRun:     ()       => api.get('/purchasing/transfer-recs/run/'),
  // Summary stats: counts, total value, by_abc, top_items
  transferRecSummary: ()       => api.get('/purchasing/transfer-recs/summary/'),
  // Filterable list: ?abc_class=A&status=pending&from_branch=&to_branch=&search=
  transferRecs:       (params, config) => api.get('/purchasing/transfer-recs/', { params, ...config }),
  // Approve / reject a single recommendation
  transferRecStatus:  (id, data) => api.patch(`/purchasing/transfer-recs/${id}/status/`, data),
  // Undo an approve / reject within the server's window → the row back at «انتظار» (400/403 + {detail} if refused)
  transferRecUndo:    (id)       => api.post(`/purchasing/transfer-recs/${id}/undo/`),

  // Filter-options — distinct values for dropdown population
  // Returns: { medicine_types, supplier_codes, family_codes, categories }
  filterOptions: () => api.get('/purchasing/filter-options/'),

  // ── Module 13 — Lost Sales Intelligence ────────────────────────────────
  // Latest LostSalesRun audit record
  lostSalesRun:     ()       => api.get('/purchasing/lost-sales/run/'),
  // Summary KPIs: total_lost_revenue, top_items, root_cause_breakdown, avg_availability
  lostSalesSummary: ()       => api.get('/purchasing/lost-sales/summary/'),
}


// ── /supply workspace (التوريد والمعدلات) ──────────────────────────────────────
// Feature 1: sales-rate (معدل الإستهلاك) writeback — proposed → approved → executed.
export const supplyApi = {
  ratePushes:  ()             => api.get('/purchasing/rates/pushes/'),
  ratePush:    (id)           => api.get(`/purchasing/rates/pushes/${id}/`),
  ratePushExcel: (id)         => api.get(`/purchasing/rates/pushes/${id}/export/`, { responseType: 'blob' }),
  proposeRate: (data = {})    => api.post('/purchasing/rates/propose/', data),
  approveRate: (id, data = {}) => api.post(`/purchasing/rates/pushes/${id}/approve/`, data),
  executeRate: (id)           => api.post(`/purchasing/rates/pushes/${id}/execute/`),

  // Feature 2: ISR (طلب توريد) — propose → approve → push (stockisrm israpp=1).
  isrList:    ()             => api.get('/purchasing/isr/pushes/'),
  isrGet:     (id)           => api.get(`/purchasing/isr/pushes/${id}/`),
  isrPropose: (data = {})    => api.post('/purchasing/isr/propose/', data),
  isrFilterOptions: ()       => api.get('/purchasing/isr/filter-options/'),
  isrApprove: (id, data = {}) => api.post(`/purchasing/isr/pushes/${id}/approve/`, data),
  isrPush:    (id, data = {}) => api.post(`/purchasing/isr/pushes/${id}/push/`, data),
  isrPushReview: (id) => api.get(`/purchasing/isr/pushes/${id}/push-review/`),
  isrCancel:  (id, reason)   => api.post(`/purchasing/isr/pushes/${id}/cancel/`, { reason }),
  isrTransferPreview: ()     => api.get('/purchasing/isr/transfer-preview/'),
  isrTransfer: (data = {})   => api.post('/purchasing/isr/transfer/', data),
  isrTransferExcel: (params = {}) => api.get('/purchasing/isr/transfer-preview/export/', { params, responseType: 'blob' }),
  // categories go as ONE comma list — axios would send an array as category[]=… which the
  // server never read, so every filter returned all categories (owner bug 2026-10-24)
  distPreview: ({ category, ...params } = {}) => api.get('/purchasing/isr/distribution/', {
    params: { ...params, ...(category ? { category: [].concat(category).join(',') } : {}) } }),
  // «التوزيعة» plan (doc 30 phases B–D): build (reads SOFTECH) → review waves → generate drafts
  distPlan:         (id)        => api.get('/purchasing/isr/distribution/plan/', { params: id ? { id } : {} }),
  distPlanBuild:    (data = {}) => api.post('/purchasing/isr/distribution/plan/build/', data),
  distPlanGenerate: (id)        => api.post(`/purchasing/isr/distribution/plan/${id}/generate/`, {}),
  distPlanExcel:    (id)        => api.get(`/purchasing/isr/distribution/plan/${id}/export/`, { responseType: 'blob' }),
  distExcel: ({ category, ...params } = {}) => api.get('/purchasing/isr/distribution/', {
    params: { ...params, format: 'xlsx', ...(category ? { category: [].concat(category).join(',') } : {}) },
    responseType: 'blob' }),
  // تلبية طلبات الفروع — ISR fulfilment plan (READ-ONLY) + its Excel workbook
  isrFulfilment:       (data) => api.post('/purchasing/isr/fulfilment/', data),
  isrFulfilmentExport: (data) => api.post('/purchasing/isr/fulfilment/export/', data, { responseType: 'blob' }),
  isrFulfilmentExportJob: (data) => api.post('/purchasing/isr/fulfilment/export/jobs/', data),
  isrFulfilmentRecent: (days) => api.get('/purchasing/isr/fulfilment/recent/', { params: { days } }),
  isrFulfilmentProposals: (data) => api.post('/purchasing/isr/fulfilment/proposals/', data),
  // proposals for the needy branches (those that did not ask) — «احتياج الشبكة»
  isrFulfilmentNeedy: (data) => api.post('/purchasing/isr/fulfilment/needy/', data),
  // «طلبات واتساب» — branch requests pasted from WhatsApp groups
  brList:        ()              => api.get('/purchasing/isr/branch-requests/'),
  brCreate:      (data)          => api.post('/purchasing/isr/branch-requests/', data),
  brGet:         (id)            => api.get(`/purchasing/isr/branch-requests/${id}/`),
  brText:        (id, text)      => api.post(`/purchasing/isr/branch-requests/${id}/text/`, { text }),
  brOcr:         (id, file)      => { const f = new FormData(); f.append('image', file)
                                      return api.post(`/purchasing/isr/branch-requests/${id}/ocr/`, f) },
  brLine:        (id, lid, data) => api.patch(`/purchasing/isr/branch-requests/${id}/lines/${lid}/`, data),
  brSearch:      (id, lid, q)    => api.get(`/purchasing/isr/branch-requests/${id}/lines/${lid}/search/`, { params: { q } }),
  brConfirmSafe: (id)            => api.post(`/purchasing/isr/branch-requests/${id}/confirm-safe/`),
  brConfirm:     (id)            => api.post(`/purchasing/isr/branch-requests/${id}/confirm/`),
  brCancel:      (id)            => api.post(`/purchasing/isr/branch-requests/${id}/cancel/`),
  brAnalysis:    (id, data)      => api.post(`/purchasing/isr/branch-requests/${id}/analysis/`, data),
  brExport:      (id, data)      => api.post(`/purchasing/isr/branch-requests/${id}/analysis/export/`, data, { responseType: 'blob' }),
  brTransfers:   (id, data)      => api.post(`/purchasing/isr/branch-requests/${id}/transfers/`, data),
  brNeedy:       (id, data)      => api.post(`/purchasing/isr/branch-requests/${id}/needy/`, data),

  // Doc 24 — Demand/Supply orchestration (/api/supply/).
  // Availability inbox (supplier PUSH)
  availList:      (params = {})   => api.get('/supply/availability/', { params }),
  availGet:       (id)            => api.get(`/supply/availability/${id}/`),
  availCreate:    (data)          => api.post('/supply/availability/', data),
  availAnalysis:  (id)            => api.get(`/supply/availability/${id}/analysis/`),
  // the review grid as Excel, with «بيانات الصنف»
  availExport:    (id)            => api.get(`/supply/availability/${id}/export/`, { responseType: 'blob' }),
  availOcr:       (id, file)      => { const f = new FormData(); f.append('image', file)
                                       return api.post(`/supply/availability/${id}/ocr/`, f) },
  // extra = { mapping: {col: role}, header_row } — the confirmed column layout (remembered
  // per supplier; omitted → the server applies a remembered one or suggests columns)
  availImport:    (id, file, extra = null) => { const f = new FormData(); f.append('file', file)
                                       if (extra) { f.append('mapping', JSON.stringify(extra.mapping))
                                                    if (extra.header_row != null) f.append('header_row', extra.header_row) }
                                       return api.post(`/supply/availability/${id}/import-file/`, f) },
  availForgetLayout: (lid)         => api.post(`/supply/availability/layouts/${lid}/forget/`),
  availDelete:    (id)            => api.delete(`/supply/availability/${id}/`),
  availAddLine:   (id, raw_text)  => api.post(`/supply/availability/${id}/add-line/`, { raw_text }),
  availLine:      (id, lid, data) => api.patch(`/supply/availability/${id}/lines/${lid}/`, data),
  availMatches:   (id, lid)       => api.get(`/supply/availability/${id}/lines/${lid}/matches/`),
  // one supplier line → one or several items (several = the line is split into siblings)
  availItems:     (id, lid, item_ids) => api.post(`/supply/availability/${id}/lines/${lid}/items/`, { item_ids }),
  availScope:     (id, branch_ids) => api.post(`/supply/availability/${id}/scope/`, { branch_ids }),
  availLock:      (id, note = '') => api.post(`/supply/availability/${id}/lock/`, { note }),
  availUnlock:    (id, reason)    => api.post(`/supply/availability/${id}/unlock/`, { reason }),
  availHistory:   (id)            => api.get(`/supply/availability/${id}/history/`),
  freshness:      ()              => api.get('/supply/freshness/'),
  syncStock:      ()              => api.post('/supply/freshness/sync-stock/'),
  // «مقارنة الموردين» — cross-supplier comparison of the daily «الوارد» lists (read-only)
  comparison:      (days)        => api.get('/supply/comparison/', { params: { days } }),
  comparisonExcel: (days)        => api.get('/supply/comparison/', { params: { days, format: 'xlsx' }, responseType: 'blob' }),
  // «مقارنة أسعار الشراء» — accredited suppliers compared on saved purchase invoices
  purchasePrices:      (params = {}) => api.get('/supply/purchase-prices/', { params }),
  purchasePricesExcel: (params = {}) => api.get('/supply/purchase-prices/', { params: { ...params, format: 'xlsx' }, responseType: 'blob' }),
  purchasePriceItem:   (code)        => api.get(`/supply/purchase-prices/item/${code}/`),
  boughtDearer:        (params = {}) => api.get('/supply/bought-dearer/', { params }),
  refreshPurchases:    ()            => api.post('/supply/freshness/refresh-purchases/'),
  // P-31 «استلام بدون طلب»: params { status }; body { action: return|accept|reopen, reason }
  receipts:            (params)      => api.get('/supply/receipts/', { params }),
  missingBonus:        (params)      => api.get('/supply/missing-bonus/', { params }),
  outHere:             (params)      => api.get('/supply/out-here/', { params }),
  receiptDecide:       (id, body)    => api.post(`/supply/receipts/${id}/decide/`, body),
  supplierNetwork: (itemId)      => api.get(`/supply/comparison/network/${itemId}/`),
  supplierCodeReport:      (days) => api.get('/supply/reports/supplier-codes/', { params: { days } }),
  supplierCodeReportExcel: (days) => api.get('/supply/reports/supplier-codes/',
                                             { params: { days, format: 'xlsx' }, responseType: 'blob' }),
  availConfirm:   (id, line_ids)  => api.post(`/supply/availability/${id}/confirm-matches/`,
                                              line_ids ? { line_ids } : {}),
  // Shortage cases (daily follow-up)
  cases:          (params = {})   => api.get('/supply/cases/', { params }),
  caseGet:        (id)            => api.get(`/supply/cases/${id}/`),
  casesSummary:   (params = {})   => api.get('/supply/cases/summary/', { params }),
  casesExcel:     (params = {})   => api.get('/supply/cases/export/', { params, responseType: 'blob' }),
  caseRec:        (id)            => api.get(`/supply/cases/${id}/recommendation/`),
  caseTransition: (id, status, reason = '') => api.post(`/supply/cases/${id}/transition/`, { status, reason }),
  caseEvaluate:   (id)            => api.post(`/supply/cases/${id}/evaluate/`),
  caseApproveTransfer: (id, data) => api.post(`/supply/cases/${id}/approve-transfer/`, data),
  casesSweep:     ()              => api.post('/supply/cases/sweep/'),
  // Execution: order list + decision log
  orderPreview:   (data)          => api.post('/supply/order-list/preview/', data),
  orderCommit:    (data)          => api.post('/supply/order-list/commit/', data),
  orderExcel:     (data)          => api.post('/supply/order-list/excel/', data, { responseType: 'blob' }),
  decisions:      (params = {})   => api.get('/supply/decisions/', { params }),
}


export const demandApi = {
  // CRUD
  list:   (params) => api.get('/demand/', { params }),
  get:    (id)     => api.get(`/demand/${id}/`),
  create: (data)   => api.post('/demand/', data),
  update: (id, data) => api.patch(`/demand/${id}/`, data),

  // State machine
  assign:          (id, data) => api.post(`/demand/${id}/assign/`, data),
  followUp:        (id, data) => api.post(`/demand/${id}/follow-up/`, data),
  stockETA:        (id, data) => api.post(`/demand/${id}/stock-eta/`, data),
  suggestTransfer: (id, data) => api.post(`/demand/${id}/suggest-transfer/`, data),
  flagPurchasing:  (id, data) => api.post(`/demand/${id}/flag-purchasing/`, data),
  fulfill:         (id, data) => api.post(`/demand/${id}/fulfill/`, data),
  markLost:        (id, data) => api.post(`/demand/${id}/lost/`, data),
  cancel:          (id, data) => api.post(`/demand/${id}/cancel/`, data),

  // Items
  addItem:    (id, data)   => api.post(`/demand/${id}/items/`, data),
  removeItem: (id, itemId) => api.delete(`/demand/${id}/items/${itemId}/`),

  // Logs
  getLogs: (id)         => api.get(`/demand/${id}/logs/`),
  addLog:  (id, data)   => api.post(`/demand/${id}/logs/`, data),

  // Follow-ups
  getFollowups:      (id)         => api.get(`/demand/${id}/followups/`),
  scheduleFollowup:  (id, data)   => api.post(`/demand/${id}/schedule-followup/`, data),
  completeFollowup:  (id, taskId, data) => api.post(`/demand/${id}/followups/${taskId}/complete/`, data),

  // ERP
  enrichFromERP: (id)    => api.post(`/demand/${id}/enrich/`),
  erpLookup:     (params) => api.get('/demand/erp-lookup/', { params }),

  // Phase 3 — therapeutic substitution at capture
  substitutes:   (params) => api.get('/demand/substitutes/', { params }),

  // Recovery loop (Phase 1)
  recoveryQueue: (params)            => api.get('/demand/recovery-queue/', { params }),
  recoverItem:   (id, itemId, data) => api.post(`/demand/${id}/items/${itemId}/recover/`, data || {}),
  markNotified:  (id, itemId, data) => api.post(`/demand/${id}/items/${itemId}/notified/`, data || {}),
  optOutItem:    (id, itemId, data) => api.post(`/demand/${id}/items/${itemId}/opt-out/`, data || {}),
  disqualifyItem:(id, itemId, data) => api.post(`/demand/${id}/items/${itemId}/disqualify/`, data),
  requalifyItem: (id, itemId)       => api.post(`/demand/${id}/items/${itemId}/requalify/`),

  // Demand ↔ Reservation bridge (Phase 1b)
  itemToReservation: (id, itemId)   => api.post(`/demand/${id}/items/${itemId}/to-reservation/`),
  fromReservation:   (data)         => api.post('/demand/from-reservation/', data),

  // Dashboard
  dashboard: (params) => api.get('/demand/dashboard/', { params }),
  // Phase 2 — confirmed-vs-inferred lost value reconciliation
  reconciliation: () => api.get('/demand/lost-value-reconciliation/'),

  // Purchase suggestions (demand-driven reorder)
  purchaseSuggestions:     ()     => api.get('/demand/purchase-suggestions/'),
  pushPurchaseSuggestions: (data) => api.post('/demand/purchase-suggestions/push/', data || {}),
  // Capture leaderboard + bulk actions
  captureLeaderboard: (params) => api.get('/demand/capture-leaderboard/', { params }),
  bulkAction:         (data)   => api.post('/demand/bulk/', data),
  // Intelligence panels + shelf QR
  substitutionAnalytics: (params) => api.get('/demand/substitution-analytics/', { params }),
  priceObjections:       (params) => api.get('/demand/price-objections/', { params }),
  shelfQr:               (params) => api.get('/demand/shelf-qr/', { params }),
}

// ── Chronic Classifier ────────────────────────────────────────────────────────

// ── Invoices ──────────────────────────────────────────────────────────────────

export const invoicesApi = {
  // Invoice CRUD
  list:          (params)       => api.get('/invoices/invoices/', { params }),
  get:           (id)           => api.get(`/invoices/invoices/${id}/`),
  create:        (formData)     => api.post('/invoices/invoices/', formData, {
                                    headers: { 'Content-Type': 'multipart/form-data' },
                                  }),
  updateHeader:  (id, data)     => api.patch(`/invoices/invoices/${id}/update-header/`, data),
  linkVendor:    (id, data)     => api.post(`/invoices/invoices/${id}/link-vendor/`, data),

  // Line management
  addLine:       (id, data)     => api.post(`/invoices/invoices/${id}/add-line/`, data),
  updateLine:    (id, lid, data)=> api.patch(`/invoices/invoices/${id}/lines/${lid}/`, data),
  deleteLine:    (id, lid)      => api.delete(`/invoices/invoices/${id}/lines/${lid}/delete/`),
  lineMatches:   (id, lid)      => api.get(`/invoices/invoices/${id}/lines/${lid}/matches/`),
  // SofTech-mirror editable grid
  grid:          (id, params)   => api.get(`/invoices/invoices/${id}/grid/`, { params }),
  recomputeLine: (id, payload)  => api.post(`/invoices/invoices/${id}/recompute-line/`, payload),
  learnMapping:  (id, lid, data = {}) => api.post(`/invoices/invoices/${id}/lines/${lid}/learn/`, data),

  // OCR
  runOcr:        (id, engine)   => api.post(`/invoices/invoices/${id}/run-ocr/`, engine ? { engine } : {}),
  ocrEngines:    ()            => api.get('/invoices/invoices/ocr-engines/'),

  // Multi-invoice PDF bundles (review workbench)
  listBatches:   (params)       => api.get('/invoices/invoice-batches/', { params }),
  getBatch:      (id)           => api.get(`/invoices/invoice-batches/${id}/`),
  createBatch:   (formData)     => api.post('/invoices/invoice-batches/', formData, {
                                    headers: { 'Content-Type': 'multipart/form-data' },
                                  }),
  reprocessBatch:(id)           => api.post(`/invoices/invoice-batches/${id}/reprocess/`),

  // Anomaly check — returns { count, anomalies: [{line_id, type, message, severity}] }
  anomalies:     (id)           => api.get(`/invoices/invoices/${id}/anomalies/`),

  // Status transitions
  confirm:       (id)           => api.post(`/invoices/invoices/${id}/confirm/`),
  reject:        (id)           => api.post(`/invoices/invoices/${id}/reject/`),
  reopen:        (id)           => api.post(`/invoices/invoices/${id}/reopen/`),

  // SOFTECH writeback (final purchase doc, doccode 10/120)
  pushPreview:   (id)           => api.post(`/invoices/invoices/${id}/push-preview/`),
  duplicateCheck:(id)           => api.get(`/invoices/invoices/${id}/duplicate-check/`),
  confirmGreen:  (id)           => api.post(`/invoices/invoices/${id}/confirm-green/`),
  reconcile3way: (id)           => api.get(`/invoices/invoices/${id}/reconcile-financials/`),
  // PO / goods-received (separate advisory workflow)
  poMatch:       (id, poId)     => api.post(`/invoices/invoices/${id}/po-match/`, poId ? { po: poId } : {}),
  listPurchaseOrders: (params)  => api.get('/invoices/purchase-orders/', { params }),
  createPurchaseOrder:(data)    => api.post('/invoices/purchase-orders/', data),
  validateErp:   (id)           => api.post(`/invoices/invoices/${id}/validate/`),
  // overrides: {acknowledge_warnings, warnings_reason, override_duplicate, duplicate_reason}
  push:          (id, overrides)  => api.post(`/invoices/invoices/${id}/push/`, { ...(overrides || {}) }),
  pushBatch:     (ids, extra)     => api.post(`/invoices/invoices/push-batch/`, { invoice_ids: ids, ...(extra || {}) }),
  reconcile:     (id)           => api.post(`/invoices/invoices/${id}/reconcile/`),
  createReturn:  (id)           => api.post(`/invoices/invoices/${id}/create-return/`),

  // Exports
  exportExcel:   (id)           => api.get(`/invoices/invoices/${id}/export-excel/`, { responseType: 'arraybuffer' }),
  exportCsv:     (id)           => api.get(`/invoices/invoices/${id}/export-csv/`,   { responseType: 'blob' }),

  // Vendor profiles
  listVendors:   (params)       => api.get('/invoices/vendors/', { params }),
  mainVendors:   ()             => api.get('/invoices/vendors/main/'),
  linkableVendors: ()           => api.get('/invoices/vendors/linkable/'),
  createVendor:  (data)         => api.post('/invoices/vendors/', data),
  updateVendor:  (id, data)     => api.patch(`/invoices/vendors/${id}/`, data),
  getVendor:     (id)           => api.get(`/invoices/vendors/${id}/`),
}

// ── Vouchers ──────────────────────────────────────────────────────────────────

export const vouchersApi = {
  // ── Core CRUD ──────────────────────────────────────────────────────────────
  list:        (params)       => api.get('/vouchers/vouchers/', { params }),
  get:         (id)           => api.get(`/vouchers/vouchers/${id}/`),
  create:      (data)         => api.post('/vouchers/vouchers/', data),
  update:      (id, data)     => api.patch(`/vouchers/vouchers/${id}/`, data),
  cancel:      (id)           => api.post(`/vouchers/vouchers/${id}/cancel/`),

  // ── Eligibility & OTP ──────────────────────────────────────────────────────
  // Check if a customer (by phone) is eligible to use a voucher
  validateEligibility: (id, data) =>
    api.post(`/vouchers/vouchers/${id}/validate/`, data),

  // Generate OTP — returns { otp_id, expires_at, whatsapp_url }
  // data = { phone, order_amount? }
  generateOtp: (id, data)    => api.post(`/vouchers/vouchers/${id}/generate-otp/`, data),
  // Delivery checker — did the OTP reach the customer's WhatsApp? (state, label, error)
  otpStatus:   (id, otpId)   => api.get(`/vouchers/vouchers/${id}/otp-status/`, { params: { otp_id: otpId } }),

  // Verify OTP — returns VoucherRedemptionDocument on success
  // data = { code, phone, order_amount? }
  verifyOtp:   (id, data)    => api.post(`/vouchers/vouchers/${id}/verify-otp/`, data),

  // ── Assignment (voucher_category='assigned') ───────────────────────────────
  // Assign a voucher to a customer phone
  assign:      (id, data)    => api.post(`/vouchers/vouchers/${id}/assign/`, data),

  // List all assignments for a voucher
  getAssignments: (id)       => api.get(`/vouchers/vouchers/${id}/assignments/`),

  // ── Audit / Reports ────────────────────────────────────────────────────────
  redemptions: (id)          => api.get(`/vouchers/vouchers/${id}/redemptions/`),

  // Aggregate report — params: { date_from?, date_to?, branch?, voucher_id? }
  report:      (params)      => api.get('/vouchers/vouchers/report/', { params }),

  // ── POS Redemption Documents ───────────────────────────────────────────────
  // Retrieve a document by its reference_code (POS lookup)
  getDocument: (refCode)     => api.get(`/vouchers/documents/${refCode}/`),

  // Mark a document as used — data = { order_amount?, notes? }
  markDocumentUsed: (refCode, data) =>
    api.post(`/vouchers/documents/${refCode}/mark-used/`, data),

  // Trigger WhatsApp share for a document — returns { message_text, whatsapp_url }
  documentWhatsapp: (refCode) =>
    api.post(`/vouchers/documents/${refCode}/whatsapp/`),

  // Fetch receipt data (authenticated), then caller renders HTML for window.print()
  documentPrint: (refCode) => api.get(`/vouchers/documents/${refCode}/print/`),
}

// ── Gift coupons (paper coupons, SOFTECH supplier 1268) — apps/vouchers/coupon_views.py ──
export const couponsApi = {
  overview:     ()            => api.get('/vouchers/coupons/overview/'),
  check:        (params)      => api.get('/vouchers/coupons/check/', { params }),   // same rules as the POS guard
  serial:       (q)           => api.get('/vouchers/coupons/serial/', { params: { q } }),
  customers:    (params)      => api.get('/vouchers/coupons/customers/', { params }),
  noSerial:     (params)      => api.get('/vouchers/coupons/no-serial/', { params }),
  sync:         ()            => api.post('/vouchers/coupons/sync/'),
  batches:      ()            => api.get('/vouchers/coupons/batches/'),
  generate:     (data)        => api.post('/vouchers/coupons/batches/', data),
  exportFile:   (id, kind)    => api.get(`/vouchers/coupons/batches/${id}/export/`, { params: { kind }, responseType: 'blob' }),
  probe:        (id)          => api.post(`/vouchers/coupons/batches/${id}/probe/`),
  push:         (id, data)    => api.post(`/vouchers/coupons/batches/${id}/push/`, data),
  verify:       (id)          => api.get(`/vouchers/coupons/batches/${id}/verify/`),
}

// ── Shortage ──────────────────────────────────────────────────────────────────

export const shortageApi = {
  // List CRUD
  list:         (params)       => api.get('/shortage/lists/', { params }),
  get:          (id)           => api.get(`/shortage/lists/${id}/`),
  create:       (data)         => api.post('/shortage/lists/', data),

  // Item management
  addItem:      (id, data)     => api.post(`/shortage/lists/${id}/add-item/`, data),
  updateItem:   (id, iid, data)=> api.patch(`/shortage/lists/${id}/items/${iid}/`, data),
  deleteItem:   (id, iid)      => api.delete(`/shortage/lists/${id}/items/${iid}/delete/`),

  // Matching — returns top-N candidates for a ShortageItem (default top=3)
  itemMatches:  (id, iid, params = {}) => api.get(`/shortage/lists/${id}/items/${iid}/matches/`, { params }),

  // Bulk text import — { lines: ['name qty unit', ...] }
  bulkImport:   (id, data)     => api.post(`/shortage/lists/${id}/bulk-import/`, data),

  // Voice import — { transcript: 'raw speech text' }
  voiceImport:  (id, data)     => api.post(`/shortage/lists/${id}/voice-import/`, data),

  // OCR — multipart/form-data with 'image' field
  // Returns { raw_text, lines: [...], line_count }
  ocrExtract:   (id, formData) =>
    api.post(`/shortage/lists/${id}/ocr/`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    }),

  // Internal stock check — returns transfer suggestions per confirmed item
  stockCheck:   (id)           => api.get(`/shortage/lists/${id}/stock-check/`),
  // P-33 (a): the WhatsApp path's two-leg transfer proposals — plan (read only) and create
  transferPlan: (id, params)   => api.get(`/shortage/lists/${id}/transfer-plan/`, { params }),
  transfers:    (id, body)     => api.post(`/shortage/lists/${id}/transfers/`, body),
  needyProposals: (id, body)   => api.post(`/shortage/lists/${id}/needy-proposals/`, body),

  // State transitions
  submit:       (id)           => api.post(`/shortage/lists/${id}/submit/`),
  resolve:      (id)           => api.post(`/shortage/lists/${id}/resolve/`),

  // Single-list Excel export — returns arraybuffer
  exportExcel:  (id)           => api.get(`/shortage/lists/${id}/export-excel/`, { responseType: 'arraybuffer' }),
  // Comprehensive supplier matrix (a code column per main distributor + sourcing guide)
  exportSupplierMatrix: (id)   => api.get(`/shortage/lists/${id}/export-supplier-matrix/`, { responseType: 'arraybuffer' }),
  // Single-supplier purchase order carrying that supplier's own item codes
  exportSupplierPo: (id, suppcode, name) =>
    api.get(`/shortage/lists/${id}/export-supplier-po/${suppcode}/`, { params: { name }, responseType: 'arraybuffer' }),

  // Legacy CSV export — returns blob
  exportCsv:    (id)           => api.get(`/shortage/lists/${id}/export/`, { responseType: 'blob' }),

  // Aggregated view — params: { branch_ids, status, date_from, date_to }
  aggregate:    (params)       => api.get('/shortage/lists/aggregate/', { params }),

  // Aggregated Excel export — same params, returns arraybuffer
  exportAggregated: (params)   =>
    api.get('/shortage/lists/export-aggregated/', { params, responseType: 'arraybuffer' }),
}

// ── Stock Count ───────────────────────────────────────────────────────────────

// Small daily counts (Project 2) — /api/stockcount/daily/ (404 while DAILY_COUNT_ENABLED is off).
export const dailyCountApi = {
  my:        ()           => api.get('/stockcount/daily/my/'),
  board:     (params)     => api.get('/stockcount/daily/board/', { params }),
  staff:     (branch)     => api.get('/stockcount/daily/staff/', { params: { branch } }),
  report:    (params)     => api.get('/stockcount/daily/report/', { params }),
  reportXlsx: (params)    => api.get('/stockcount/daily/report/', { params: { ...params, export: 'xlsx' }, responseType: 'blob' }),
  recount:   (id, data)   => api.post(`/stockcount/daily/picks/${id}/recount/`, data),
  accept:    (id, data)   => api.post(`/stockcount/daily/picks/${id}/accept/`, data),
  escalate:  (id, data)   => api.post(`/stockcount/daily/picks/${id}/escalate/`, data),
  generate:  (data)       => api.post('/stockcount/daily/generate/', data),
  settings:  ()           => api.get('/stockcount/daily/settings/'),
  saveSettings: (data)    => api.patch('/stockcount/daily/settings/', data),
}

export const stockCountApi = {
  // Session CRUD
  list:         (params) => api.get('/stockcount/sessions/', { params }),
  get:          (id)     => api.get(`/stockcount/sessions/${id}/`),
  create:       (data)   => api.post('/stockcount/sessions/', data),
  update:       (id, data) => api.patch(`/stockcount/sessions/${id}/`, data),
  destroy:      (id)     => api.delete(`/stockcount/sessions/${id}/`),

  // Workflow actions
  // POST → returns { item_count, items: [{item_code, item_name, item_medicine, category_name, expected_qty}] }
  previewItems:      (id)  => api.post(`/stockcount/sessions/${id}/preview-items/`),

  // POST → captures immutable snapshot; returns { item_count, snapshot_at }
  generateSnapshot:  (id)  => api.post(`/stockcount/sessions/${id}/generate-snapshot/`),

  // GET  → downloads blank count sheet (xlsx/csv); returns blob
  exportSheet:       (id)  => api.get(`/stockcount/sessions/${id}/export-sheet/`, { responseType: 'blob' }),

  // POST → multipart/form-data with 'file'; returns variance summary
  uploadResults:     (id, formData) => api.post(
    `/stockcount/sessions/${id}/upload-results/`,
    formData,
    { headers: { 'Content-Type': 'multipart/form-data' } },
  ),

  // GET  → JSON variance report; ?variance_type=surplus|deficit|ok|all
  varianceReport:    (id, params) => api.get(`/stockcount/sessions/${id}/variance-report/`, { params }),

  // GET  → downloads colour-coded adjustment sheet (xlsx/csv); returns blob
  adjustmentExport:  (id)  => api.get(`/stockcount/sessions/${id}/adjustment-export/`, { responseType: 'blob' }),

  // GET  → paginated snapshots list; ?variance_type, ?search, ?page
  snapshots:         (id, params) => api.get(`/stockcount/sessions/${id}/snapshots/`, { params }),

  // POST → live single-item count entry { item_code, counted_qty }; instant variance
  countItem:         (id, data)   => api.post(`/stockcount/sessions/${id}/count-item/`, data),

  // POST → close session
  close:             (id)  => api.post(`/stockcount/sessions/${id}/close/`),
}

// ── Config / Settings ─────────────────────────────────────────────────────────

export const configApi = {
  // System settings
  listSettings:   (params) => api.get('/config/settings/', { params }),
  updateSetting:  (id, value) => api.patch(`/config/settings/${id}/`, { value }),
  bulkUpdate:     (data)    => api.post('/config/settings/bulk_update/', data),
  byKey:          (keys)    => api.post('/config/settings/by_key/', { keys }),

  // Pharmacy profile
  pharmacyProfile: ()        => api.get('/config/pharmacy/'),
  updatePharmacy:  (data)    => api.patch('/config/pharmacy/', data),

  // Appearance / theme (GET is public; PUT is admin-only)
  getTheme:        ()        => api.get('/config/theme/'),
  updateTheme:     (data)    => api.put('/config/theme/', data),

  // Dropdown options
  listDropdowns:  (params)  => api.get('/config/dropdowns/', { params }),
  getDropdownKey: (key)     => api.get('/config/dropdowns/', { params: { key } }),
  groupedDropdowns: ()      => api.get('/config/dropdowns/grouped/'),
  dropdownKeys:   ()        => api.get('/config/dropdowns/keys/'),
  createDropdown: (data)    => api.post('/config/dropdowns/', data),
  updateDropdown: (id, data)=> api.patch(`/config/dropdowns/${id}/`, data),
  deleteDropdown: (id)      => api.delete(`/config/dropdowns/${id}/`),
  reorderDropdowns:(items)  => api.post('/config/dropdowns/reorder/', items),
}

// ── Incentives ────────────────────────────────────────────────────────────────

export const incentivesApi = {
  // Programs
  listPrograms:   (params)       => api.get('/incentives/programs/', { params }),
  getProgram:     (id)           => api.get(`/incentives/programs/${id}/`),
  createProgram:  (data)         => api.post('/incentives/programs/', data),
  updateProgram:  (id, data)     => api.patch(`/incentives/programs/${id}/`, data),
  deleteProgram:  (id)           => api.delete(`/incentives/programs/${id}/`),
  // D-17: a program with transactions/settlements/logs can't be deleted (409) — archive it instead
  archiveProgram: (id, data)     => api.post(`/incentives/programs/${id}/archive/`, data || {}),

  // Calculate — body: { period_start, period_end, user_ids?, force? }
  // Returns 409 if the period has finalized settlements and force is not true; with force only
  // open (non-finalized) settlements are recalculated — finalized ones are never touched (D-16)
  calculate:      (id, data)     => api.post(`/incentives/programs/${id}/calculate/`, data),

  // Simulate (dry-run) — same body as calculate; never writes to DB
  simulate:       (id, data)     => api.post(`/incentives/programs/${id}/simulate/`, data),

  // Report (GET action on a program)
  report:         (id, params)   => api.get(`/incentives/programs/${id}/report/`, { params }),

  // Finalize (POST action on a program)
  finalize:       (id, data)     => api.post(`/incentives/programs/${id}/finalize/`, data),

  // Rules
  listRules:      (params)       => api.get('/incentives/rules/', { params }),
  getRule:        (id)           => api.get(`/incentives/rules/${id}/`),
  createRule:     (data)         => api.post('/incentives/rules/', data),
  updateRule:     (id, data)     => api.patch(`/incentives/rules/${id}/`, data),
  deleteRule:     (id)           => api.delete(`/incentives/rules/${id}/`),

  // Rule Items — multi-item management
  // Add / update one item (idempotent)
  addRuleItem:    (ruleId, data) => api.post(`/incentives/rules/${ruleId}/add-item/`, data),

  // Remove one item by item_code
  removeRuleItem: (ruleId, itemCode) =>
    api.delete(`/incentives/rules/${ruleId}/remove-item/`, { params: { item_code: itemCode } }),

  // Clear ALL items from a rule
  clearRuleItems: (ruleId)       => api.delete(`/incentives/rules/${ruleId}/clear-items/`),

  // Bulk-import items — JSON mode
  // data = { items: [{item_code, item_name?, incentive_override?},...], mode: 'replace'|'append' }
  importRuleItems: (ruleId, data) => api.post(`/incentives/rules/${ruleId}/import-items/`, data),

  // Bulk-import items — CSV mode (FormData with 'csv_file' + 'mode')
  importRuleItemsCsv: (ruleId, formData) =>
    api.post(`/incentives/rules/${ruleId}/import-items/`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    }),

  // Transactions (read-only)
  listTransactions: (params)     => api.get('/incentives/transactions/', { params }),

  // Settlements
  listSettlements: (params)      => api.get('/incentives/settlements/', { params }),
  getSettlement:   (id)          => api.get(`/incentives/settlements/${id}/`),
  receipt:         (id)          => api.get(`/incentives/settlements/${id}/receipt/`),
  // D-16: admin only, written reason required; audited before/after
  unlockSettlement: (id, reason) => api.post(`/incentives/settlements/${id}/unlock/`, { reason }),

  // Adjustment Entries — manual +/- corrections per user per period
  // params: { program, user, period_start, period_end }
  listAdjustments:  (params)     => api.get('/incentives/adjustments/', { params }),
  createAdjustment: (data)       => api.post('/incentives/adjustments/', data),
  updateAdjustment: (id, data)   => api.patch(`/incentives/adjustments/${id}/`, data),
  deleteAdjustment: (id)         => api.delete(`/incentives/adjustments/${id}/`),

  // Calculation Logs — audit trail for every calculate/simulate run
  // params: { program, mode }
  listLogs: (params) => api.get('/incentives/logs/', { params }),
  getLog:   (id)     => api.get(`/incentives/logs/${id}/`),

  // Near-Expiry Stock — live query from SOFTECH stkbalexpiry
  // params: { expiry_within_days?, branch_codes?, item_codes? }
  nearExpiryStock:  (params) => api.get('/incentives/near-expiry-stock/', { params }),

  // Near-Expiry Incentive Report — from IncentiveTransaction (post-calculation)
  // params: { period_start, period_end, user_id? }
  nearExpiryReport: (programId, params) =>
    api.get(`/incentives/programs/${programId}/near-expiry-report/`, { params }),

  // Feature 1 — Employee Live Progress Dashboard
  myProgress: () => api.get('/incentives/my-progress/'),

  // Feature 3 — Smart Item Suggestions
  // params: { expiry_within_days?, branch_code?, max_results?, include_tags? }
  suggestItems: (params) => api.get('/incentives/suggest-items/', { params }),

  // Feature 4 — Program Clone
  // data: { new_start_date, new_end_date, new_name? }
  cloneProgram: (id, data) => api.post(`/incentives/programs/${id}/clone/`, data),

  // Feature 6 — Excel Export (returns blob)
  // params: { period_start, period_end }
  exportSettlements: (id, params) =>
    api.get(`/incentives/programs/${id}/export-settlements/`, {
      params,
      responseType: 'blob',
    }),

  // Feature 10 — ROI Report
  // params: { period_start, period_end, comparison_days? }
  roiReport: (id, params) =>
    api.get(`/incentives/programs/${id}/roi-report/`, { params }),
}

// ── User Management & Permissions ─────────────────────────────────────────────

export const usersApi = {
  // Staff profile CRUD
  list:          (params)       => api.get('/users/staff/', { params }),
  get:           (id)           => api.get(`/users/staff/${id}/`),
  create:        (data)         => api.post('/users/staff/', data),
  update:        (id, data)     => api.patch(`/users/staff/${id}/`, data),
  delete:        (id)           => api.delete(`/users/staff/${id}/`),

  // Admin actions
  resetPassword: (id, newPassword) =>
    api.post(`/users/staff/${id}/reset-password/`, { new_password: newPassword }),
  toggleActive:  (id) => api.post(`/users/staff/${id}/toggle-active/`),
  unlockLogin:   (id) => api.post(`/users/${id}/unlock-login/`),
  forgetDevices: (id) => api.post(`/users/${id}/forget-devices/`),
  resetMfa:      (id, reason) => api.post(`/users/${id}/reset-2fa/`, { reason }),
  activityLog:   (id) => api.get(`/users/staff/${id}/activity-log/`),

  // Self-service
  changePassword: (oldPassword, newPassword, confirmPassword) =>
    api.post('/auth/change-password/', {
      old_password: oldPassword,
      new_password: newPassword,
      confirm_password: confirmPassword,
    }),

  // ERP user lookup (for creation form validation)
  erpUsers:       (params) => api.get('/users/erp-users/', { params }),

  // Permissions matrix (admin only)
  getPermissions:  ()        => api.get('/users/permissions/'),
  savePermissions: (updates) => api.post('/users/permissions/', updates),

  // Current-user permissions (any role)
  myPermissions: () => api.get('/users/my-permissions/'),

  // SOFTECH permission inheritance (admin)
  erpMyPerms:     ()        => api.get('/users/erp-permissions/me/'),
  erpGroups:      ()        => api.get('/users/erp-permissions/groups/'),
  erpSystems:     ()        => api.get('/users/erp-permissions/systems/'),
  erpMap:         ()        => api.get('/users/erp-permissions/map/'),
  erpMapAdd:      (data)    => api.post('/users/erp-permissions/map/', data),
  erpMapDelete:   (id)      => api.delete(`/users/erp-permissions/map/${id}/`),
  erpRebuild:     (data={}) => api.post('/users/erp-permissions/rebuild/', data),
}

// ── Delivery Tracking ─────────────────────────────────────────────────────────

export const deliveryApi = {
  // Orders
  list:      (params)    => api.get('/delivery/', { params }),
  get:       (id)        => api.get(`/delivery/${id}/`),
  create:    (data)      => api.post('/delivery/', data),
  update:    (id, data)  => api.patch(`/delivery/${id}/`, data),
  summary:   ()          => api.get('/delivery/summary/'),
  dashboard: (params)    => api.get('/delivery/dashboard/', { params }),
  stuckOrders: ()        => api.get('/delivery/stuck-orders/'),   // C21 read-only

  // Lifecycle transitions
  assign:      (id, data) => api.post(`/delivery/${id}/assign/`, data),
  accept:      (id, data) => api.post(`/delivery/${id}/accept/`, data),
  dispatch:    (id, data) => api.post(`/delivery/${id}/dispatch/`, data),
  complete:    (id, data) => api.post(`/delivery/${id}/complete/`, data),
  partial:     (id, data) => api.post(`/delivery/${id}/partial/`, data),
  unavailable: (id, data) => api.post(`/delivery/${id}/unavailable/`, data),
  fail:        (id, data) => api.post(`/delivery/${id}/fail/`, data),
  cancel:      (id, data) => api.post(`/delivery/${id}/cancel/`, data),
  return:      (id, data) => api.post(`/delivery/${id}/return/`, data),
  close:       (id, data) => api.post(`/delivery/${id}/close/`, data),
  collectCash: (id, data) => api.post(`/delivery/${id}/collect-cash/`, data),
  backfill:    (id, data) => api.post(`/delivery/${id}/backfill/`, data),
  getItems:    (id)       => api.get(`/delivery/${id}/items/`),
  whatsapp:    (id)       => api.get(`/delivery/${id}/whatsapp/`),
  trackingLink:(id)       => api.get(`/delivery/${id}/tracking-link/`),   // staff: shareable link
  submitCsat:  (id, data) => api.post(`/delivery/${id}/csat/`, data),           // F14

  // F4 — Free delivery threshold check
  checkThreshold: (params) => api.get('/delivery/threshold/', { params }),

  // F5 — Route plan
  routePlan:   (params) => api.get('/delivery/route-plan/', { params }),

  // F9 — Area fees
  listAreaFees:   (params)   => api.get('/delivery/area-fees/', { params }),
  createAreaFee:  (data)     => api.post('/delivery/area-fees/', data),
  updateAreaFee:  (id, data) => api.patch(`/delivery/area-fees/${id}/`, data),
  deleteAreaFee:  (id)       => api.delete(`/delivery/area-fees/${id}/`),

  // F10 — Driver performance
  driverPerformance: (params) => api.get('/delivery/driver-performance/', { params }),

  // F11 — Area heatmap
  areaHeatmap: (params) => api.get('/delivery/area-heatmap/', { params }),

  // F12 — Shift report
  shiftReport: (params) => api.get('/delivery/shift-report/', { params }),

  // F13 — Customer location memory
  customerProfile: (phone) => api.get('/delivery/customer-profile/', { params: { phone } }),

  // F14 — CSAT report
  csatReport: (params) => api.get('/delivery/csat-report/', { params }),

  // C20 — small orders + fee-less invoices (report only)
  smallOrders:      (params) => api.get('/delivery/small-orders/', { params }),

  // F6 — Driver App
  myOrders:    () => api.get('/delivery/app/my-orders/'),
  myRoute:     () => api.get('/delivery/app/my-route/'),
  updateGps:   (id, data) => api.post(`/delivery/app/orders/${id}/location/`, data),

  // Route batching (runs)
  listRoutes:    (params)   => api.get('/delivery/routes/', { params }),
  getRoute:      (id)       => api.get(`/delivery/routes/${id}/`),
  createRoute:   (data)     => api.post('/delivery/routes/', data),
  dispatchRoute: (id)       => api.post(`/delivery/routes/${id}/dispatch/`),
  // POD completion (multipart supports a photo)
  completeWithPod: (id, formData) => api.post(`/delivery/${id}/complete/`, formData),

  // Drivers
  listDrivers:  (params)   => api.get('/delivery/drivers/', { params }),
  getDriver:    (id)        => api.get(`/delivery/drivers/${id}/`),
  createDriver: (data)      => api.post('/delivery/drivers/', data),
  updateDriver: (id, data)  => api.patch(`/delivery/drivers/${id}/`, data),

  // Customer locations (multi-location v2)
  listLocations:   (customerId)        => api.get(`/delivery/customers/${customerId}/locations/`),
  createLocation:  (customerId, data)  => api.post(`/delivery/customers/${customerId}/locations/`, data),
  updateLocation:  (locId, data)       => api.patch(`/delivery/locations/${locId}/`, data),
  deleteLocation:  (locId)             => api.delete(`/delivery/locations/${locId}/`),

  // Legacy single-location compat (used by old views — maps to new list endpoint)
  getLocation:    (customerId)       => api.get(`/delivery/customers/${customerId}/locations/`),
  upsertLocation: (customerId, data) => api.post(`/delivery/customers/${customerId}/locations/`, data),
}

// ── Payment Tracking ──────────────────────────────────────────────────────────

export const paymentsApi = {
  list:    (params)   => api.get('/payments/', { params }),
  get:     (id)       => api.get(`/payments/${id}/`),
  create:  (data)     => api.post('/payments/', data),
  update:  (id, data) => api.patch(`/payments/${id}/`, data),
  summary: ()         => api.get('/payments/summary/'),

  // Actions
  confirm:    (id, data) => api.post(`/payments/${id}/confirm/`, data || {}),
  reconcile:  (id, data) => api.post(`/payments/${id}/reconcile/`, data),
  dispute:    (id, data) => api.post(`/payments/${id}/dispute/`, data),

  // Screenshot upload
  uploadScreenshot: (id, formData) =>
    api.post(`/payments/${id}/screenshot/`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    }),
}

// ── Analytics ─────────────────────────────────────────────────────────────────

export const analyticsApi = {
  filterOptions:       ()            => api.get('/analytics/filter-options/'),
  sales:               (params)      => api.get('/analytics/sales/',          { params }),
  customers:           (params)      => api.get('/analytics/customers/',      { params }),
  performance:         (params)      => api.get('/analytics/performance/',    { params }),
  inventory:           (params)      => api.get('/analytics/inventory/',      { params }),
  customerSearch:      (q, limit=20) => api.get('/analytics/customer-search/', { params: { q, limit } }),
  churn:               (params = {}) => api.get('/analytics/churn/',               { params }),
  branchContribution:  (params = {}) => api.get('/analytics/branch-contribution/',  { params }),
  inventoryInvestment: (params = {}) => api.get('/analytics/inventory-investment/', { params }),
  marginBoard:         (params = {}) => api.get('/analytics/margin-board/',         { params }),
}

// ── Tasks ─────────────────────────────────────────────────────────────────────

export const tasksApi = {
  // CRUD
  list:   (params) => api.get('/tasks/', { params }),
  get:    (id)     => api.get(`/tasks/${id}/`),
  create: (data)   => api.post('/tasks/', data),
  update: (id, data) => api.patch(`/tasks/${id}/`, data),

  // Actions
  complete: (id, data) => api.post(`/tasks/${id}/complete/`, data || {}),
  reopen:   (id)       => api.post(`/tasks/${id}/reopen/`),

  // Assignments
  getAssignments:    (id)         => api.get(`/tasks/${id}/assignments/`),
  addAssignment:     (id, data)   => api.post(`/tasks/${id}/assignments/`, data),
  removeAssignment:  (id, asgId)  => api.delete(`/tasks/${id}/assignments/${asgId}/remove/`),

  // Checklist items
  getItems:    (id)             => api.get(`/tasks/${id}/items/`),
  addItem:     (id, data)       => api.post(`/tasks/${id}/items/`, data),
  updateItem:  (id, itemId, data) => api.patch(`/tasks/${id}/items/${itemId}/`, data),
  deleteItem:  (id, itemId)     => api.delete(`/tasks/${id}/items/${itemId}/`),

  // Messages / chatter
  getMessages:   (id)       => api.get(`/tasks/${id}/messages/`),
  sendMessage:   (id, body) => api.post(`/tasks/${id}/messages/`, { body }),
  deleteMessage: (id, msgId)=> api.delete(`/tasks/${id}/messages/${msgId}/delete/`),

  // Attachments
  getAttachments:    (id)         => api.get(`/tasks/${id}/attachments/`),
  uploadAttachment:  (id, formData) =>
    api.post(`/tasks/${id}/attachments/`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    }),
  deleteAttachment:  (id, attId)  => api.delete(`/tasks/${id}/attachments/${attId}/delete/`),

  // Audit
  getAuditLogs: (id) => api.get(`/tasks/${id}/audit/`),

  // Special views
  myTasks:   (params) => api.get('/tasks/my/', { params }),
  dashboard: (params) => api.get('/tasks/dashboard/', { params }),
  options:   ()       => api.get('/tasks/options/'),

  // Schedules
  listSchedules:   (params) => api.get('/tasks/schedules/', { params }),
  getSchedule:     (id)     => api.get(`/tasks/schedules/${id}/`),
  createSchedule:  (data)   => api.post('/tasks/schedules/', data),
  updateSchedule:  (id, data) => api.patch(`/tasks/schedules/${id}/`, data),
  deleteSchedule:  (id)     => api.delete(`/tasks/schedules/${id}/`),
  runSchedule:     (id)     => api.post(`/tasks/schedules/${id}/run/`),
}

// ── Composition (active-ingredient reconciliation) ────────────────────────────
export const compositionApi = {
  summary:        ()            => api.get('/composition/candidates/summary/'),
  candidates:     (params)      => api.get('/composition/candidates/', { params }),
  moleculeGroups: (params)      => api.get('/composition/candidates/molecule_groups/', { params }),
  classes:        ()            => api.get('/composition/classes/', { params: { active: 1 } }),
  createClass:    (data)        => api.post('/composition/classes/', data),
  approve:        (id, classId) => api.post(`/composition/candidates/${id}/approve/`, classId ? { class_id: classId } : {}),
  reject:         (id, notes)   => api.post(`/composition/candidates/${id}/reject/`, { notes: notes || '' }),
  nonDrug:        (id, classKey)=> api.post(`/composition/candidates/${id}/non-drug/`, { class_key: classKey }),
  setClass:       (id, classId) => api.post(`/composition/candidates/${id}/set-class/`, { class_id: classId }),
  candidateItems: (id)          => api.get(`/composition/candidates/${id}/items/`),
  editCandidate:  (id, components) => api.post(`/composition/candidates/${id}/edit/`, { components }),
  // Track A — structured search
  search:          (params)     => api.get('/composition/search/', { params }),
  searchMolecules: (q)          => api.get('/composition/search/molecules/', { params: { q } }),
  searchFacets:    ()           => api.get('/composition/search/facets/'),
  rebuildIndex:    ()           => api.post('/composition/search/rebuild/'),
}

export const chronicApi = {
  // Medication Tags
  listTags:    (params)       => api.get('/chronic/tags/', { params }),
  createTag:   (data)         => api.post('/chronic/tags/', data),
  updateTag:   (id, data)     => api.patch(`/chronic/tags/${id}/`, data),
  deleteTag:   (id)           => api.delete(`/chronic/tags/${id}/`),

  // Active Ingredients
  listIngredients:    (params)     => api.get('/chronic/ingredients/', { params }),
  getIngredient:      (id)         => api.get(`/chronic/ingredients/${id}/`),
  createIngredient:   (data)       => api.post('/chronic/ingredients/', data),
  updateIngredient:   (id, data)   => api.patch(`/chronic/ingredients/${id}/`, data),
  deleteIngredient:   (id)         => api.delete(`/chronic/ingredients/${id}/`),
  addTag:             (id, tagId)  => api.post(`/chronic/ingredients/${id}/add_tag/`, { tag_id: tagId }),
  removeTag:          (id, tagId)  => api.delete(`/chronic/ingredients/${id}/remove_tag/`, { data: { tag_id: tagId } }),
  getIngredientItems: (id)         => api.get(`/chronic/ingredients/${id}/items/`),
  getProtocols:       (id)         => api.get(`/chronic/ingredients/${id}/protocols/`),
  addProtocol:        (id, data)   => api.post(`/chronic/ingredients/${id}/protocols/`, data),

  // Follow-Up Protocols
  listProtocols:   (params)     => api.get('/chronic/protocols/', { params }),
  updateProtocol:  (id, data)   => api.patch(`/chronic/protocols/${id}/`, data),
  deleteProtocol:  (id)         => api.delete(`/chronic/protocols/${id}/`),

  // Item ↔ Ingredient Maps
  listItemMaps:   (params)     => api.get('/chronic/item-maps/', { params }),
  createItemMap:  (data)       => api.post('/chronic/item-maps/', data),
  deleteItemMap:  (id)         => api.delete(`/chronic/item-maps/${id}/`),

  // Item Classifier (main module page)
  // stktransm.phcode = customer personcode — items are classified directly per-item
  listItems:     (params)     => api.get('/chronic/items/', { params }),
  getItem:       (id)         => api.get(`/chronic/items/${id}/`),
  classifyItem:  (id, data)   => api.post(`/chronic/items/${id}/classify/`, data),
  unclassifyItem:(id, params) => api.delete(`/chronic/items/${id}/unclassify/`, { params }),
  getItemSummary:()           => api.get('/chronic/items/summary/'),

  // Task Generator
  previewTasks:  (data)       => api.post('/chronic/task-generator/preview/', data),
  generateTasks: (data)       => api.post('/chronic/task-generator/generate/', data),
}

// ── Procurement Intelligence API ──────────────────────────────────────────────
export const procurementIntelApi = {
  // Dashboard + Overview (Module 1)
  dashboard:       (params)              => api.get('/procurement/dashboard/', { params }),
  overview:        (params)              => api.get('/procurement/overview/', { params }),
  snapshots:       (params)              => api.get('/procurement/snapshots/', { params }),

  // Supplier Performance (Module 2)
  listSuppliers:   (params)              => api.get('/procurement/suppliers/', { params }),
  getSupplier:     (supplierCode)        => api.get(`/procurement/suppliers/${supplierCode}/`),
  supplierHistory: (supplierCode, params) => api.get(`/procurement/suppliers/${supplierCode}/history/`, { params }),

  // Item Procurement + Mapping (Module 3 + 4)
  itemAnalysis:    (itemCode, params)    => api.get(`/procurement/items/${itemCode}/analysis/`, { params }),
  listMappings:    (params)              => api.get('/procurement/mappings/', { params }),

  // Margin Analysis (Module 5)
  margins:         (params)              => api.get('/procurement/margins/', { params }),

  // Return Analysis (Module 6)
  returns:         (params)              => api.get('/procurement/returns/', { params }),

  // Price Control (Module 8)
  priceControl:    (params)              => api.get('/procurement/price-control/', { params }),

  // Optimization (Module 9)
  optimization:    (params)              => api.get('/procurement/optimization/', { params }),

  // Buyer Performance (Module 10)
  listBuyers:      (params)              => api.get('/procurement/buyers/', { params }),

  // Branch Procurement (Module 11)
  branchProcurement: (params)            => api.get('/procurement/branches/', { params }),

  // Purchase Lines (drill-down)
  listLines:       (params)              => api.get('/procurement/lines/', { params }),

  // Engine Runs
  listRuns:        (params)              => api.get('/procurement/runs/', { params }),
  triggerEngine:   (data)                => api.post('/procurement/trigger/', data),

  // Alerts
  listAlerts:      (params)              => api.get('/procurement/alerts/', { params }),
  resolveAlert:    (id, data)            => api.patch(`/procurement/alerts/${id}/resolve/`, data),

  // v2/v3: Purchase History (enhanced with SOFTECH item-attribute + range filters)
  history:             (params)          => api.get('/procurement/history/', { params }),
  historySummary:      (params)          => api.get('/procurement/history/summary/', { params }),
  filterOptions:       ()               => api.get('/procurement/filter-options/'),

  // v2: Supplier Segmentation
  listSegments:        (params)          => api.get('/procurement/segments/', { params }),
  segmentsSummary:     (params)          => api.get('/procurement/segments/summary/', { params }),
  updateSegment:       (id, data)        => api.patch(`/procurement/segments/${id}/update/`, data),

  // v2: Enhanced Supplier Performance
  listSuppliersEnhanced: (params)        => api.get('/procurement/suppliers-enhanced/', { params }),

  // v2: FOC Analysis
  focAnalysis:         (params)          => api.get('/procurement/foc/', { params }),

  // v2: Expiry Returns
  expiryReturns:       (params)          => api.get('/procurement/expiry-returns/', { params }),

  // v2: Tax Burden
  taxBurden:           (params)          => api.get('/procurement/tax-burden/', { params }),

  // v3: Admin-managed supplier categories + classification rules
  listCategories:      (params)          => api.get('/procurement/categories/', { params }),
  createCategory:      (data)            => api.post('/procurement/categories/', data),
  updateCategory:      (id, data)        => api.patch(`/procurement/categories/${id}/`, data),
  deleteCategory:      (id)              => api.delete(`/procurement/categories/${id}/`),
  listRules:           (params)          => api.get('/procurement/classification-rules/', { params }),
  createRule:          (data)            => api.post('/procurement/classification-rules/', data),
  updateRule:          (id, data)        => api.patch(`/procurement/classification-rules/${id}/`, data),
  deleteRule:          (id)              => api.delete(`/procurement/classification-rules/${id}/`),
  reclassify:          ()               => api.post('/procurement/reclassify/', {}),
  personCodes:         (params)          => api.get('/procurement/person-codes/', { params }),
}

// ── Product Experience / Commerce Catalog API ─────────────────────────────────
export const productsApi = {
  // Catalog browsing
  list:             (params)             => api.get('/products/', { params }),
  search:           (params)             => api.get('/products/search/', { params }),
  filterOptions:    ()                   => api.get('/products/filter-options/'),

  // Product detail
  getBySlug:        (slug)               => api.get(`/products/slug/${slug}/`),
  getByBarcode:     (barcode)            => api.get(`/products/barcode/${barcode}/`),
  getDetail:        (id)                 => api.get(`/products/${id}/`),
  getCard:          (id)                 => api.get(`/products/${id}/card/`),
  getAvailability:  (id, params)         => api.get(`/products/${id}/availability/`, { params }),
  getShareCard:     (id)                 => api.get(`/products/${id}/share/`),

  // Tracking
  trackInteraction: (id, type)           => api.post(`/products/${id}/track/`, { type }),

  // Media management
  uploadMedia:      (id, formData)       => api.post(`/products/${id}/media/upload/`, formData, {
                                             headers: { 'Content-Type': 'multipart/form-data' },
                                           }),
  updateMedia:      (id, mediaId, data)  => api.patch(`/products/${id}/media/${mediaId}/`, data),
  deleteMedia:      (id, mediaId)        => api.delete(`/products/${id}/media/${mediaId}/`),

  // Content management
  getContent:       (id)                 => api.get(`/products/${id}/content/`),
  updateContent:    (id, data)           => api.put(`/products/${id}/content/`, data),
  patchContent:     (id, data)           => api.patch(`/products/${id}/content/`, data),

  // Attributes management
  getAttributes:    (id)                 => api.get(`/products/${id}/attributes/`),
  updateAttributes: (id, data)           => api.put(`/products/${id}/attributes/`, data),
  patchAttributes:  (id, data)           => api.patch(`/products/${id}/attributes/`, data),

  // SEO management
  getSeo:           (id)                 => api.get(`/products/${id}/seo/`),
  updateSeo:        (id, data)           => api.put(`/products/${id}/seo/`, data),
  patchSeo:         (id, data)           => api.patch(`/products/${id}/seo/`, data),

  // Similar items (same therapeutic class)
  getSimilar:       (id, params)         => api.get(`/products/${id}/similar/`, { params }),

  // Demand crosslink (open demands + shortages for an item)
  getDemand:        (id)                 => api.get(`/products/${id}/demand/`),

  // Price list export — returns a blob
  export:           (params)             => api.get('/products/export/', { params, responseType: 'blob' }),

  // Admin operations
  bulkInitialize:   ()                   => api.post('/products/bulk-initialize/'),
  // Note: backend URL is /api/products/bulk-initialize/ — placed before wildcard route
}

// ── Call Center ───────────────────────────────────────────────────────────────

export const callCenterApi = {
  // ── Calls CRUD ───────────────────────────────────────────────────────────────
  list:    (params) => api.get('/callcenter/calls/', { params }),
  get:     (id)     => api.get(`/callcenter/calls/${id}/`),
  create:  (data)   => api.post('/callcenter/calls/', data),
  update:  (id, data) => api.patch(`/callcenter/calls/${id}/`, data),

  // Phone lookup — returns all matching customers + 360 context for selected one.
  // Pass customer_id to load full context for a specific customer when multiple match.
  // '__unknown__' is a UI sentinel meaning "proceed without a customer" — never sent to the API.
  lookup:  (phone, customerId = null) =>
    api.get('/callcenter/calls/lookup/', {
      params: {
        phone,
        ...(customerId && customerId !== '__unknown__' ? { customer_id: customerId } : {}),
      },
    }),

  // Pending callbacks — mode='overdue'|'all'
  pendingCallbacks: (mode = 'overdue', auto = false) =>
    api.get('/callcenter/calls/pending-callbacks/', { params: { mode, ...(auto ? { auto: 1 } : {}) } }),
  markCallbackDone: (id) => api.patch(`/callcenter/calls/${id}/`, { status: 'answered' }),

  // Dashboard KPIs
  dashboard: ()     => api.get('/callcenter/calls/dashboard/'),

  // ── AI Summarization ────────────────────────────────────────────────────────
  summarize: (callId) => api.post(`/callcenter/calls/${callId}/summarize/`),
  transcribe: (callId) => api.post(`/callcenter/calls/${callId}/transcribe/`),
  whisperStatus:  ()          => api.get('/callcenter/whisper/'),
  whisperControl: (data)      => api.post('/callcenter/whisper/control/', data),
  correctTranscript: (id, corrected_text) =>
    api.post(`/callcenter/transcripts/${id}/correct/`, { corrected_text }),

  // ── Attachments ─────────────────────────────────────────────────────────────
  getAttachments:    (callId)         => api.get(`/callcenter/calls/${callId}/attachments/`),
  uploadAttachment:  (callId, formData) =>
    api.post(`/callcenter/calls/${callId}/attachments/`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    }),
  deleteAttachment:  (callId, attId)  => api.delete(`/callcenter/calls/${callId}/attachments/${attId}/`),

  // ── Case management from a call ─────────────────────────────────────────────
  createCase: (callId, data)  => api.post(`/callcenter/calls/${callId}/create-case/`, data),
  linkCase:   (callId, caseId) => api.patch(`/callcenter/calls/${callId}/link-case/`, { case_id: caseId }),

  // ── Follow-up creation from a call ──────────────────────────────────────────
  createFollowup: (callId, data) => api.post(`/callcenter/calls/${callId}/create-followup/`, data),

  // @mention autocomplete — call center staff list
  agents: () => api.get('/callcenter/calls/agents/'),

  // ── Quality scoring ──────────────────────────────────────────────────────────
  getQuality:    (callId)       => api.get(`/callcenter/calls/${callId}/quality/`),
  createQuality: (callId, data) => api.post(`/callcenter/calls/${callId}/quality/`, data),
  updateQuality: (callId, data) => api.patch(`/callcenter/calls/${callId}/quality/`, data),

  // ── Address change requests ──────────────────────────────────────────────────
  listAddressUpdates:  (params)  => api.get('/callcenter/address-updates/', { params }),
  applyAddressUpdate:  (id)      => api.post(`/callcenter/address-updates/${id}/apply/`),

  // Per-call address updates
  callAddressUpdates:  (callId)  => api.get(`/callcenter/calls/${callId}/address-updates/`),
  addCallAddressUpdate: (callId, data) =>
    api.post(`/callcenter/calls/${callId}/address-updates/`, data),
  applyCallAddressUpdate: (callId, updateId) =>
    api.post(`/callcenter/calls/${callId}/address-updates/${updateId}/apply/`),

  // ── Call Items (items discussed during a call) ──────────────────────────────
  getItems:    (callId)         => api.get(`/callcenter/calls/${callId}/items/`),
  addItem:     (callId, data)   => api.post(`/callcenter/calls/${callId}/items/`, data),
  removeItem:  (callId, itemId) => api.delete(`/callcenter/calls/${callId}/items/${itemId}/`),
  updateItem:  (callId, itemId, data) => api.patch(`/callcenter/calls/${callId}/items/${itemId}/`, data),

  // Quick-convert call items → Reservation(s)
  // data: { branch_id, notes?, priority?, channel?, item_ids? }
  convertToReservation: (callId, data) =>
    api.post(`/callcenter/calls/${callId}/convert-to-reservation/`, data),

  // Quick-convert call items → TransferRequest
  // data: { requesting_branch_id, supplying_branch_id?, notes?, item_ids? }
  convertToTransfer: (callId, data) =>
    api.post(`/callcenter/calls/${callId}/convert-to-transfer/`, data),

  // ── Cases CRUD + state machine ───────────────────────────────────────────────
  cases:         {
    list:    (params) => api.get('/callcenter/cases/', { params }),
    get:     (id)     => api.get(`/callcenter/cases/${id}/`),
    create:  (data)   => api.post('/callcenter/cases/', data),
    update:  (id, data) => api.patch(`/callcenter/cases/${id}/`, data),

    // State machine
    assign:    (id, data) => api.post(`/callcenter/cases/${id}/assign/`, data),
    escalate:  (id, data) => api.post(`/callcenter/cases/${id}/escalate/`, data),
    resolve:   (id, data) => api.post(`/callcenter/cases/${id}/resolve/`, data),
    close:     (id)       => api.post(`/callcenter/cases/${id}/close/`),
    csat:      (id, data) => api.post(`/callcenter/cases/${id}/csat/`, data),

    // Events / chatter — supports JSON { message } OR FormData { message, attachment, attachment_type }
    addNote:   (id, messageOrFormData) => {
      const isFormData = messageOrFormData instanceof FormData
      return api.post(`/callcenter/cases/${id}/add-note/`, messageOrFormData, {
        headers: isFormData ? { 'Content-Type': 'multipart/form-data' } : {},
      })
    },
    events:    (id)           => api.get(`/callcenter/cases/${id}/events/`),

    // Views
    myQueue:   ()             => api.get('/callcenter/cases/my-queue/'),
    dashboard: ()             => api.get('/callcenter/cases/dashboard/'),
  },
}

// ── Audit & Abuse Flags ───────────────────────────────────────────────────────

export const auditApi = {
  // P-57 screen-usage telemetry — the beacon every page sends + the usage report
  screenView: (data)      => api.post('/audit/screen-view/', data),
  usage:      (params)    => api.get('/audit/usage/', { params }),

  // Audit logs (read-only)
  logs:      (params, config)     => api.get('/audit/logs/', { params, ...config }),
  logForObject: (model, id) => api.get('/audit/logs/for-object/', { params: { model, id } }),
  logForUser:   (staffId) => api.get('/audit/logs/for-user/', { params: { staff_id: staffId } }),

  // Abuse flags
  flags:      (params, config)    => api.get('/audit/flags/', { params, ...config }),
  flagSummary: ()         => api.get('/audit/flags/summary/'),

  // Review a flag — data: { status: 'reviewed'|'dismissed'|'escalated', note? }
  reviewFlag: (id, data)  => api.post(`/audit/flags/${id}/review/`, data),

  // Trigger abuse detection scan — window_hours defaults to 24
  runDetection: (windowHours = 24) =>
    api.post('/audit/flags/run-detection/', { window_hours: windowHours }),
}

// ── Follow-Up Tasks (Chronic Medications) ─────────────────────────────────────

// WhatsApp refill reminders (B1) — apps/followups/reminder_views.py
export const refillRemindersApi = {
  overview: () => api.get('/followups/refill-reminders/'),
  preview:  () => api.get('/followups/refill-reminders/preview/'),
  run:      () => api.post('/followups/refill-reminders/run/'),
}

// B7 duplicate customer-code merge queue (review only — no SOFTECH write here)
export const customerMergeApi = {
  list: (params) => api.get('/customers/merge-candidates/', { params }),
  act:  (id, action, data) => api.post(`/customers/merge-candidates/${id}/${action}/`, data || {}),
  bulk: (action, strength = 'strong', limit = 100) =>
    api.post('/customers/merge-candidates/bulk/', { action, strength, limit }),
}

export const followupsApi = {
  // Dashboard KPIs
  dashboard:    ()         => api.get('/followups/tasks/dashboard/'),

  // List tasks — full advanced filter params supported:
  // status, task_type, sales_channel (csv), favoured_only, branch, assigned_to,
  // indication, effect_code, medicine_type, item_search, customer_search,
  // segment, churn_segment, due_after, due_before, overdue_only, by_priority, ordering
  list:         (params, config)   => api.get('/followups/tasks/', { params, ...config }),

  // Single task detail (includes FBT + call_history)
  detail:       (id)       => api.get(`/followups/tasks/${id}/`),

  // Filter-meta dropdowns (channels, indications, medicine_types, segments, statuses)
  filterMeta:   ()         => api.get('/followups/tasks/filter-meta/'),

  // Full pipeline: generate new → auto-close ERP-confirmed → escalate overdue→missed
  generate:     (data)     => api.post('/followups/tasks/generate/', data),
  escalate:     (data)     => api.post('/followups/tasks/escalate/', data || {}),
  autoClose:    ()         => api.post('/followups/tasks/auto-close/'),
  backfillChannels:      ()           => api.post('/followups/tasks/backfill-channels/'),
  backfillTxDetail:      ()           => api.post('/followups/tasks/backfill-tx-detail/'),
  updatePriorityScores:  ()           => api.post('/followups/tasks/update-priority-scores/'),
  cleanupDead:           (data)       => api.post('/followups/tasks/cleanup-dead/', data || {}),
  autoCloseExtended:     (data)       => api.post('/followups/tasks/auto-close-extended/', data || {}),
  deduplicate:           (data)       => api.post('/followups/tasks/deduplicate/', data || {}),

  // Feature 9: Outcome presets
  outcomePresets:  ()                       => api.get('/followups/tasks/outcome-presets/'),
  applyOutcome:    (id, presetId, note='')  => api.post(`/followups/tasks/${id}/outcome/`, { preset_id: presetId, note }),

  // Feature 10: Bulk actions
  // action: 'mark_called'|'mark_done'|'mark_missed'|'apply_preset'|'assign'|'pin'|'unpin'|'cancel'
  bulkAction: (taskIds, action, opts = {}) => api.post('/followups/tasks/bulk-action/', {
    task_ids: taskIds, action, ...opts,
  }),

  // Feature 12: Phone flag
  flagPhone:   (id)  => api.post(`/followups/tasks/${id}/flag-phone/`),
  unflagPhone: (id)  => api.post(`/followups/tasks/${id}/unflag-phone/`),

  // Feature 7: My queue
  myQueue: ()        => api.get('/followups/tasks/my-queue/'),
  // Outbound call lists (campaigns) — {name, script, criteria:{segments,branch_id,inactive_days_min,inactive_days_max}, agent_ids}
  callLists:        (status = 'active') => api.get('/followups/call-lists/', { params: { status } }),
  callListPreview:  (criteria) => api.post('/followups/call-lists/preview/', { criteria }),
  callListCreate:   (data)     => api.post('/followups/call-lists/', data),
  callListClose:    (id)       => api.post(`/followups/call-lists/${id}/close/`),
  callListAgents:   ()         => api.get('/followups/call-lists/agents/'),

  // Feature 3: Create campaign
  createCampaign: (data) => api.post('/followups/tasks/create-campaign/', data),

  // Feature 4: Upsell message
  upsellMessage: (id)    => api.get(`/followups/tasks/${id}/upsell-message/`),

  // Feature 6: Grouped by customer + multi-item WhatsApp
  grouped:       (params) => api.get('/followups/tasks/grouped/', { params }),
  // markCalled: false = preview only; true when the user opens WhatsApp (marks the tasks called)
  multiWhatsapp: (taskIds, includeUpsell = false, markCalled = false) => api.post('/followups/tasks/multi-whatsapp/', {
    task_ids: taskIds, include_upsell: includeUpsell, mark_called: markCalled,
  }),

  // Feature 23: Create demand record
  createDemand: (id, data) => api.post(`/followups/tasks/${id}/create-demand/`, data || {}),

  // Feature 24: Assign voucher
  assignVoucher: (id, voucherCode) => api.post(`/followups/tasks/${id}/assign-voucher/`, {
    voucher_code: voucherCode,
  }),

  // Pin / unpin — manual tracking (sends quiet notification to pinner only)
  pin:    (id)             => api.post(`/followups/tasks/${id}/pin/`),
  unpin:  (id)             => api.post(`/followups/tasks/${id}/unpin/`),

  // Assign — accepts any combination of: assignee_ids, role, branch_id, use_task_branch, replace
  // Examples:
  //   assign(id, { assignee_ids: [3, 7] })
  //   assign(id, { role: 'call_center' })
  //   assign(id, { role: 'pharmacist', branch_id: 5 })
  //   assign(id, { branch_id: 5 })
  //   assign(id, { use_task_branch: true })
  //   assign(id, { assignee_ids: [3], replace: false })  ← add without removing
  assign:           (id, data) => api.post(`/followups/tasks/${id}/assign/`, data),
  clearAssignments: (id)       => api.post(`/followups/tasks/${id}/clear-assignments/`),

  // State transitions
  call:   (id, note = '') => api.post(`/followups/tasks/${id}/call/`,   { note }),
  done:   (id, note = '') => api.post(`/followups/tasks/${id}/done/`,   { note }),
  missed: (id, note = '') => api.post(`/followups/tasks/${id}/missed/`, { note }),

  // WhatsApp: mark called + return pre-filled wa.me URL with Arabic message
  whatsapp: (id)           => api.post(`/followups/tasks/${id}/whatsapp/`),

  // Call center: create a CallLog linked to this task's customer + item
  // Body: { status: 'answered'|'no_answer'|..., notes: '...', mark_done?: bool }
  logCall:  (id, data)     => api.post(`/followups/tasks/${id}/log-call/`, data),

  // Direct task creation / update
  create:   (data)         => api.post('/followups/tasks/', data),
  update:   (id, data)     => api.patch(`/followups/tasks/${id}/`, data),

  // Chronic profiles
  listChronic:  (params)   => api.get('/followups/chronic/', { params }),
  inferFromErp: ()         => api.post('/followups/chronic/infer-from-erp/'),
}

// ── Finance Intelligence Platform ─────────────────────────────────────────────

export const financeApi = {
  // P-41 contract receivables («مستحقات التعاقدات»)
  receivablesSummary:  ()       => api.get('/finance/receivables/summary/'),
  receivablesInvoices: (pc)     => api.get(`/finance/receivables/${pc}/invoices/`),
  receivablesTerms:    (body)   => api.patch('/finance/receivables/terms/', body),
  receivablesExport:   ()       => api.get('/finance/receivables/export/', { responseType: 'blob' }),
  receivablesRefresh:  ()       => api.post('/finance/receivables/refresh/'),
  // P-40 13-week cash view («النقدية ١٣ أسبوع»)
  cashView:          (params)       => api.get('/finance/cash-view/', { params }),
  cashViewLine:      (key, params)  => api.get(`/finance/cash-view/lines/${key}/`, { params }),
  cashOpening:       ()             => api.get('/finance/cash-view/opening-balance/'),
  cashOpeningAdd:    (body)         => api.post('/finance/cash-view/opening-balance/', body),
  cashFixed:         ()             => api.get('/finance/cash-view/fixed-outflows/'),
  cashFixedAdd:      (body)         => api.post('/finance/cash-view/fixed-outflows/', body),
  cashFixedUpdate:   (body)         => api.patch('/finance/cash-view/fixed-outflows/', body),
  cashViewExport:    (params)       => api.get('/finance/cash-view/export/', { params, responseType: 'blob' }),
  // P-42 supplier terms («شروط الموردين»)
  supplierTerms:          ()       => api.get('/finance/supplier-terms/'),
  supplierTermCreate:     (body)   => api.post('/finance/supplier-terms/', body),
  supplierTermUpdate:     (body)   => api.patch('/finance/supplier-terms/', body),
  supplierTermsCalendar:  (params) => api.get('/finance/supplier-terms/calendar/', { params }),
  supplierTermsOnTime:    ()       => api.get('/finance/supplier-terms/on-time/'),
  supplierTermsEarlyPay:  ()       => api.get('/finance/supplier-terms/early-pay/'),
  supplierTermsResidue:   ()       => api.get('/finance/supplier-terms/residue/'),
  supplierTermsExport:    (sheet)  => api.get('/finance/supplier-terms/export/', { params: { sheet }, responseType: 'blob' }),
  supplierTermsRecompute: ()       => api.post('/finance/supplier-terms/recompute/'),
  supplierTermsRecomputeStatus: () => api.get('/finance/supplier-terms/recompute/'),
  // Dashboard — consolidated KPIs for the current or specified period
  dashboard:       (params)       => api.get('/finance/dashboard/', { params }),

  // Periods
  periods:         (params)       => api.get('/finance/periods/', { params }),

  // Chart of Accounts
  accounts:        (params)       => api.get('/finance/accounts/', { params }),
  accountTree:     ()             => api.get('/finance/accounts/tree/'),

  // Financial Snapshots (pre-computed KPIs)
  snapshots:       (params)       => api.get('/finance/snapshots/', { params }),

  // P&L Statement
  pnl:             (params)       => api.get('/finance/pnl/', { params }),

  // Journal Entries
  journal:         (params)       => api.get('/finance/journal/', { params }),
  journalDetail:   (id)           => api.get(`/finance/journal/${id}/`),

  // Trial Balance
  trialBalance:    (params)       => api.get('/finance/trial-balance/', { params }),
  accountBalances: (params)       => api.get('/finance/account-balances/', { params }),

  // Treasury / Cash Flow
  treasury:        (params)       => api.get('/finance/treasury/', { params }),
  cashFlow:        (params)       => api.get('/finance/cash-flow/', { params }),

  // Expenses
  expenses:            (params) => api.get('/finance/expenses/', { params }),
  expenseBreakdown:    (params) => api.get('/finance/expenses/breakdown/', { params }),
  expenseSubcategories:(params) => api.get('/finance/expenses/subcategories/', { params }),

  // Schema Dictionary (Phase 0)
  schema:          (params)       => api.get('/finance/schema/', { params }),
  schemaDetail:    (id)           => api.get(`/finance/schema/${id}/`),
  updateSchema:    (id, data)     => api.patch(`/finance/schema/${id}/`, data),

  // ETL Triggers (admin/pharmacist only)
  triggerDiscover: ()             => api.post('/finance/trigger-discover/'),
  triggerSync:     (data)         => api.post('/finance/trigger-sync/', data),

  // Sync Run History
  syncRuns:        (params)       => api.get('/finance/sync-runs/', { params }),
}

// ── Finance general ledger («الحسابات العامة») — finance's own chart of accounts ──
// Errors come back as {code, detail}; amounts are Decimal strings.
const xlsx = (params) => ({ params: { ...params, format: 'xlsx' }, responseType: 'blob' })
export const glApi = {
  groups:          (params)        => api.get('/finance/gl/groups/', { params }),
  accounts:        (params)        => api.get('/finance/gl/accounts/', { params }),
  accountUpdate:   (code, body)    => api.patch(`/finance/gl/accounts/${encodeURIComponent(code)}/`, body),
  accountsImport:  (file, dryRun)  => {
    const fd = new FormData()
    fd.append('file', file)
    fd.append('dry_run', dryRun ? 'true' : 'false')
    return api.post('/finance/gl/accounts/import/', fd)
  },
  entries:         (params)        => api.get('/finance/gl/entries/', { params }),
  // cursor `next` link: absolute (http://host/api/…) → relative to baseURL, so it goes through the proxy
  entriesPage:     (url)           => api.get(String(url).replace(/^.*?\/api(?=\/)/, '')),
  entry:           (id)            => api.get(`/finance/gl/entries/${id}/`),
  entryCreate:     (body)          => api.post('/finance/gl/entries/', body),
  entryUpdate:     (id, body)      => api.put(`/finance/gl/entries/${id}/`, body),
  entryDelete:     (id)            => api.delete(`/finance/gl/entries/${id}/`),
  entryApprove:    (id)            => api.post(`/finance/gl/entries/${id}/approve/`),
  entriesApprove:  (ids)           => api.post('/finance/gl/entries/approve/', { ids }),
  entryReverse:    (id, reason)    => api.post(`/finance/gl/entries/${id}/reverse/`, { reason }),
  trialBalance:       (params) => api.get('/finance/gl/reports/trial-balance/', { params }),
  trialBalanceXlsx:   (params) => api.get('/finance/gl/reports/trial-balance/', xlsx(params)),
  accountStatement:     (params) => api.get('/finance/gl/reports/account-statement/', { params }),
  accountStatementXlsx: (params) => api.get('/finance/gl/reports/account-statement/', xlsx(params)),
  statements:      (params) => api.get('/finance/gl/reports/statements/', { params }),
  statementsXlsx:  (params) => api.get('/finance/gl/reports/statements/', xlsx(params)),
  position:        (params) => api.get('/finance/gl/reports/position/', { params }),
  positionXlsx:    (params) => api.get('/finance/gl/reports/position/', xlsx(params)),
  branchPl:        (params) => api.get('/finance/gl/reports/branch-pl/', { params }),
  branchPlXlsx:    (params) => api.get('/finance/gl/reports/branch-pl/', xlsx(params)),
  comparison:      (params) => api.get('/finance/gl/reports/comparison/', { params }),
  comparisonXlsx:  (params) => api.get('/finance/gl/reports/comparison/', xlsx(params)),
  // ── drafting (Plan 2): parties, maps, posting rules, runs, exceptions ──
  parties:         (params)        => api.get('/finance/gl/parties/', { params }),
  partiesPage:     (url)           => api.get(String(url).replace(/^.*?\/api(?=\/)/, '')),
  partyCreate:     (body)          => api.post('/finance/gl/parties/', body),
  partiesImport:   (file)          => {
    const fd = new FormData()
    fd.append('file', file)
    return api.post('/finance/gl/parties/import/', fd)
  },
  partiesConfirmUpload: (file, dryRun) => {
    const fd = new FormData()
    fd.append('file', file)
    fd.append('dry_run', dryRun ? 'true' : 'false')
    return api.post('/finance/gl/parties/confirm-upload/', fd)
  },
  partiesPropose:  ()              => api.post('/finance/gl/parties/propose/'),
  partyConfirm:    (id, personcode) => api.post(`/finance/gl/parties/${id}/confirm/`, { personcode }),
  partyReject:     (id)            => api.post(`/finance/gl/parties/${id}/reject/`),
  maps:            (params)        => api.get('/finance/gl/maps/', { params }),
  mapPut:          (kind, value, body) => api.put(`/finance/gl/maps/${encodeURIComponent(kind)}/${encodeURIComponent(value)}/`, body),
  rulesMeta:       ()              => api.get('/finance/gl/rules/meta/'),
  partyPersons:    (params)        => api.get('/finance/gl/parties/persons/', { params }),
  unmappedValues:  (params)        => api.get('/finance/gl/exceptions/unmapped-values/', { params }),
  rules:           (params)        => api.get('/finance/gl/rules/', { params }),
  ruleSave:        (body)          => api.post('/finance/gl/rules/', body),
  ruleVersions:    (code)          => api.get(`/finance/gl/rules/${encodeURIComponent(code)}/versions/`),
  rulePreview:     (body)          => api.post('/finance/gl/rules/preview/', body),
  draftRun:        (body)          => api.post('/finance/gl/drafting/run/', body),
  draftRuns:       (params)        => api.get('/finance/gl/drafting/runs/', { params }),
  draftRun1:       (id)            => api.get(`/finance/gl/drafting/runs/${id}/`),
  exceptions:      (params)        => api.get('/finance/gl/exceptions/', { params }),
  exceptionsCounts: (params)       => api.get('/finance/gl/exceptions/counts/', { params }),
  exceptionsPage:  (url)           => api.get(String(url).replace(/^.*?\/api(?=\/)/, '')),
  exceptionIgnore: (id, note)      => api.post(`/finance/gl/exceptions/${id}/ignore/`, { note }),
  mixedPatterns:   ()              => api.get('/finance/gl/exceptions/mixed-patterns/'),
  mixedPatternDecide: (body)       => api.post('/finance/gl/exceptions/mixed-patterns/decide/', body),
  exceptionsRedraft: (ids)         => api.post('/finance/gl/exceptions/redraft/', { ids }),
  exceptionAcceptSoftech: (id, body) => api.post(`/finance/gl/exceptions/${id}/accept-softech/`, body),   // {note, version}
  exceptionKeepEdit: (id, body)    => api.post(`/finance/gl/exceptions/${id}/keep-edit/`, body),          // {note, version}
  entrySource:     (id)            => api.get(`/finance/gl/entries/${id}/source/`),
  correctionFromException: (exception_id, reason) => api.post('/finance/gl/corrections/from-exception/', { exception_id, reason }),
  // ── period close and cutover (Plan 3) ──
  periods:         (year)          => api.get('/finance/gl/periods/', { params: { year } }),
  period:          (id)            => api.get(`/finance/gl/periods/${id}/`),               // polled while closing: no SOFTECH read
  periodChecklist: (id)            => api.get(`/finance/gl/periods/${id}/checklist/`),     // reads SOFTECH: never on a timer
  periodClose:     (id)            => api.post(`/finance/gl/periods/${id}/close/`),
  periodReopen:    (id, reason)    => api.post(`/finance/gl/periods/${id}/reopen/`, { reason }),
  closingStock:    (id, preview)   => api.get(`/finance/gl/periods/${id}/closing-stock/`, { params: preview ? { preview: 1 } : {} }),
  closingStockStores:      ()      => api.get('/finance/gl/closing-stock-stores/'),
  closingStockStoresPatch: (stores) => api.patch('/finance/gl/closing-stock-stores/', { stores }),
  // ── sub-ledgers and the ledger-vs-SOFTECH comparison ──
  subledger:       (kind, params)  => api.get(`/finance/gl/subledgers/${kind}/`, { params }),
  subledgerXlsx:   (kind, params)  => api.get(`/finance/gl/subledgers/${kind}/`, xlsx(params)),
  suppliersVsAp:     (params)      => api.get('/finance/gl/subledgers/suppliers-vs-ap/', { params }),
  suppliersVsApXlsx: (params)      => api.get('/finance/gl/subledgers/suppliers-vs-ap/', xlsx(params)),
  compare:         (period, check) => api.get('/finance/gl/compare/', { params: { period, ...(check ? { check } : {}) } }),
  compareRefresh:  (period, checks) => api.post('/finance/gl/compare/refresh/', { period, ...(checks ? { checks } : {}) }),  // 202: runs in the background
  compareLine:     (id)            => api.get(`/finance/gl/compare/lines/${id}/`),                  // reads SOFTECH
  compareExplain:  (id, text)      => api.post(`/finance/gl/compare/lines/${id}/explain/`, { text }),
  compareChecks:   ()              => api.get('/finance/gl/compare/checks/'),
  compareCheckSave: (body)         => api.patch('/finance/gl/compare/checks/', body),
  manualImportPreview: (file, book) => {
    const fd = new FormData()
    fd.append('file', file)
    if (book) fd.append('book', book)
    return api.post('/finance/gl/manual-import/preview/', fd)
  },
  manualImport:    (file, book, includeMixed) => {
    const fd = new FormData()
    fd.append('file', file)
    if (book) fd.append('book', book)
    includeMixed.forEach(k => fd.append('include_mixed', k))
    return api.post('/finance/gl/manual-import/', fd)
  },
  validation:      (file, through) => {
    const fd = new FormData()
    fd.append('file', file)
    if (through) fd.append('through', through)
    return api.post('/finance/gl/validation/', fd, { responseType: 'blob' })
  },
}

// ── Recommendations / FBT API ─────────────────────────────────────────────────
export const recommendationsApi = {
  latestRun:    ()                    => api.get('/recommendations/run/'),
  runsHistory:  (params)              => api.get('/recommendations/runs/', { params }),
  trigger:      (data={})             => api.post('/recommendations/trigger/', data),
  fbtList:      (params)              => api.get('/recommendations/fbt/', { params }),
  fbtForItem:   (itemId, limit=6)     =>
    api.get('/recommendations/fbt/for-item/', { params: { item_id: itemId, limit } }),
  customerRecs: (customerId, limit=8) =>
    api.get('/recommendations/customer/', { params: { customer_id: customerId, limit } }),
  // Ranked basket opportunities (FBT + personal + bundle), safety-filtered
  basketIntel:  ({ items, customer, branch, limit = 6 }) =>
    api.get('/recommendations/basket-intel/', { params: { items: (items || []).join(','), customer, branch, limit } }),
}

// ── Cheque Planning + Treasury API ───────────────────────────────────────────
export const chequesApi = {
  // Calendar
  holidays:    (params)  => api.get('/cheques/holidays/', { params }),

  // Preview (no DB write)
  preview:     (data)    => api.post('/cheques/preview/', data),

  // Treasury dashboard
  treasury:    ()        => api.get('/cheques/treasury/'),

  // Plans CRUD
  plans:       (params)  => api.get('/cheques/plans/', { params }),
  createPlan:  (data)    => api.post('/cheques/plans/', data),
  planDetail:  (id)      => api.get(`/cheques/plans/${id}/`),
  updatePlan:  (id, data) => api.patch(`/cheques/plans/${id}/`, data),
  deletePlan:  (id)      => api.delete(`/cheques/plans/${id}/`),

  // Workflow
  activate:    (id)      => api.post(`/cheques/plans/${id}/activate/`),
  cancelPlan:  (id)      => api.post(`/cheques/plans/${id}/cancel/`),

  // Instalment update
  updateInstalment: (planId, instId, data) =>
    api.patch(`/cheques/plans/${planId}/instalments/${instId}/`, data),
}

// ── WhatsApp Campaign API ─────────────────────────────────────────────────────
export const campaignsApi = {
  // List + create
  list:   (params) => api.get('/campaigns/', { params }),
  create: (data)   => api.post('/campaigns/', data),

  // Detail
  get:    (id)     => api.get(`/campaigns/${id}/`),
  update: (id, data) => api.patch(`/campaigns/${id}/`, data),
  delete: (id)     => api.delete(`/campaigns/${id}/`),

  // Audience preview (returns {total_customers, has_phone, sample_names})
  previewAudience: (id, targetFilter) =>
    api.post(`/campaigns/${id}/preview-audience/`, { target_filter: targetFilter }),

  // Approval workflow
  requestApproval: (id)           => api.post(`/campaigns/${id}/request-approval/`),
  approve:         (id)           => api.post(`/campaigns/${id}/approve/`),
  reject:          (id, reason)   => api.post(`/campaigns/${id}/reject/`, { reason }),
  queue:           (id, data={})  => api.post(`/campaigns/${id}/queue/`, data),
  cancel:          (id)           => api.post(`/campaigns/${id}/cancel/`),

  // Messages
  messages:            (id, params) => api.get(`/campaigns/${id}/messages/`, { params }),
  updateMessageStatus: (id, msgId, data) =>
    api.patch(`/campaigns/${id}/messages/${msgId}/status/`, data),

  // Stats
  stats: (id) => api.get(`/campaigns/${id}/stats/`),
}

// ── Catalog Enrichment API ────────────────────────────────────────────────────
export const enrichmentApi = {
  // Item queue — sorted by completeness_score ASC
  // params: { q, score_lt, score_gte, category, is_published, has_pending, ordering, page, page_size }
  queue:       (params)       => api.get('/enrichment/enrichments/', { params }),

  // Full enrichment record for one item
  get:         (id)           => api.get(`/enrichment/enrichments/${id}/`),
  patch:       (id, data)     => api.patch(`/enrichment/enrichments/${id}/`, data),

  // Item detail — enrichment record + pending suggestions + SOFTECH snapshot
  itemDetail:  (itemPk)       => api.get(`/enrichment/items/${itemPk}/`),

  // Generate suggestions for a single item on demand
  generate:    (itemPk, overwrite = false) =>
    api.post(`/enrichment/items/${itemPk}/generate/`, { overwrite }),

  // Suggestions list — params: { item, status, field, batch }
  suggestions: (params)       => api.get('/enrichment/suggestions/', { params }),

  // Approve — pass edited value or omit to use suggested_value
  approve:     (id, value)    => api.post(`/enrichment/suggestions/${id}/approve/`, { value }),

  // Reject
  reject:      (id, notes)    => api.post(`/enrichment/suggestions/${id}/reject/`, { notes: notes || '' }),

  // Bulk-approve pending suggestions above a confidence threshold
  bulkApprove: (itemId, minConfidence = 0.8) =>
    api.post('/enrichment/suggestions/bulk-approve/', {
      item_id: itemId, min_confidence: minConfidence,
    }),

  // Batch processing
  batches:      (params)      => api.get('/enrichment/batches/', { params }),
  batchDetail:  (id)          => api.get(`/enrichment/batches/${id}/`),
  createBatch:  (data)        => api.post('/enrichment/batches/', data),
  cancelBatch:  (id)          => api.post(`/enrichment/batches/${id}/cancel/`),

  // Aggregate completeness stats
  report:       ()            => api.get('/enrichment/report/'),

  // Trigger full score recompute in background
  recomputeScores: ()         => api.post('/enrichment/recompute-scores/'),
}

// ── Catalog Intelligence API ──────────────────────────────────────────────────
export const catalogIntelApi = {
  // Variant groups
  variantGroups:      (params)         => api.get('/items/variant-groups/', { params }),
  createVariantGroup: (data)           => api.post('/items/variant-groups/', data),
  variantGroupDetail: (id)             => api.get(`/items/variant-groups/${id}/`),
  updateVariantGroup: (id, data)       => api.patch(`/items/variant-groups/${id}/`, data),
  deleteVariantGroup: (id)             => api.delete(`/items/variant-groups/${id}/`),
  addVariantMember:   (groupId, data)  => api.post(`/items/variant-groups/${groupId}/members/`, data),
  removeVariantMember:(groupId, mId)   => api.delete(`/items/variant-groups/${groupId}/members/${mId}/`),

  // Bundles
  bundles:      (params)         => api.get('/items/bundles/', { params }),
  createBundle: (data)           => api.post('/items/bundles/', data),
  bundleDetail: (id)             => api.get(`/items/bundles/${id}/`),
  updateBundle: (id, data)       => api.patch(`/items/bundles/${id}/`, data),
  deleteBundle: (id)             => api.delete(`/items/bundles/${id}/`),
  addBundleItem:   (bundleId, data)  => api.post(`/items/bundles/${bundleId}/items/`, data),
  removeBundleItem:(bundleId, biId)  => api.delete(`/items/bundles/${bundleId}/items/${biId}/`),
}

// ── Image Acquisition API ─────────────────────────────────────────────────────
export const imageApi = {
  // Jobs
  jobs:         (params)    => api.get('/images/jobs/', { params }),
  jobDetail:    (id)        => api.get(`/images/jobs/${id}/`),
  createJob:    (data)      => api.post('/images/jobs/', data),
  bulkJobs:     (data)      => api.post('/images/jobs/bulk/', data),
  cancelJob:    (id)        => api.post(`/images/jobs/${id}/cancel/`),

  // Candidates
  candidates:   (params)    => api.get('/images/candidates/', { params }),
  reviewCandidate: (id, data) => api.post(`/images/candidates/${id}/review/`, data),
  redownload:   (id)        => api.post(`/images/candidates/${id}/redownload/`),

  // Stats
  report:       ()          => api.get('/images/report/'),
  reviewQueue:  (params)    => api.get('/images/review-queue/', { params }),
  filterMeta:   ()          => api.get('/images/filter-meta/'),
  reviseAll:    (data)      => api.post('/images/jobs/revise-all/', data),
  insights:     ()          => api.get('/images/insights/'),

  // Product gallery
  productSearch:(params)              => api.get('/images/products/search/', { params }),
  gallery:      (itemId)              => api.get(`/images/products/${itemId}/gallery/`),
  itemCandidates:(itemId, params)     => api.get(`/images/products/${itemId}/candidates/`, { params }),
  uploadImage:  (itemId, formData)    => api.post(`/images/products/${itemId}/upload/`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  }),
  setPrimary:   (itemId, mediaId)     => api.post(`/images/products/${itemId}/set-primary/${mediaId}/`),
  reorderImages:(itemId, orderList)   => api.patch(`/images/products/${itemId}/reorder/`, { order: orderList }),
  deleteImage:  (itemId, mediaId)     => api.delete(`/images/products/${itemId}/images/${mediaId}/`),
}

// ── Insurance Claims ───────────────────────────────────────────────────────────
export const commerceApi = {
  status:        ()               => api.get('/commerce/status/'),
  types:         ()               => api.get('/commerce/types/'),
  recipients:    (params={})      => api.get('/commerce/recipients/', { params }),
  createRecipient:(data)          => api.post('/commerce/recipients/', data),
  addLocation:   (rid, data)      => api.post(`/commerce/recipients/${rid}/locations/`, data),
  documents:     (params={})      => api.get('/commerce/documents/', { params }),
  document:      (id)             => api.get(`/commerce/documents/${id}/`),
  createDocument:(data)           => api.post('/commerce/documents/', data),
  updateDocument:(id, data)       => api.patch(`/commerce/documents/${id}/`, data),
  deleteDocument:(id)             => api.delete(`/commerce/documents/${id}/`),
  addLine:       (id, data)       => api.post(`/commerce/documents/${id}/lines/`, data),
  editLine:      (id, lid, data)  => api.patch(`/commerce/documents/${id}/lines/${lid}/`, data),
  deleteLine:    (id, lid)        => api.delete(`/commerce/documents/${id}/lines/${lid}/`),
  setCell:       (id, lid, data)  => api.post(`/commerce/documents/${id}/lines/${lid}/cells/`, data),
  grid:          (id)             => api.get(`/commerce/documents/${id}/grid/`),
  exportDocument:(id)             => api.get(`/commerce/documents/${id}/export/`, { responseType: 'blob' }),
}

export const insuranceApi = {
  // Clients
  clients:            (params)       => api.get('/insurance/clients/', { params }),
  clientDetail:       (id)           => api.get(`/insurance/clients/${id}/`),
  createClient:       (data)         => api.post('/insurance/clients/', data),
  updateClient:       (id, data)     => api.patch(`/insurance/clients/${id}/`, data),
  personsFromSoftech: ()             => api.get('/insurance/clients/persons-from-softech/'),

  // Subclients
  subclients:         (params)       => api.get('/insurance/subclients/', { params }),
  createSubclient:    (data)         => api.post('/insurance/subclients/', data),
  updateSubclient:    (id, data)     => api.patch(`/insurance/subclients/${id}/`, data),

  // Contracts
  contracts:          (params)       => api.get('/insurance/contracts/', { params }),
  createContract:     (data)         => api.post('/insurance/contracts/', data),
  updateContract:     (id, data)     => api.patch(`/insurance/contracts/${id}/`, data),

  // Claims
  claims:             (params)       => api.get('/insurance/claims/', { params }),
  claimDetail:        (id)           => api.get(`/insurance/claims/${id}/`),
  deleteClaim:        (id)           => api.delete(`/insurance/claims/${id}/`),
  createAndImport:    (data)         => api.post('/insurance/claims/create-and-import/', data),
  listMotalbas:       (subclient_id) => api.get('/insurance/claims/list-motalbas/', { params: { subclient_id } }),
  discoverMotalbas:   (params)       => api.get('/insurance/claims/discover-motalbas/', { params }),
  bulkImport:         (items)        => api.post('/insurance/claims/bulk-import/', { items }),
  reimport:           (id, data)     => api.post(`/insurance/claims/${id}/import-from-softech/`, data),
  resyncPreview:      (id, motalbaNo) => api.get(`/insurance/claims/${id}/resync/preview/`, { params: motalbaNo ? { motalba_no: motalbaNo } : {} }),
  resyncApply:        (id, data)     => api.post(`/insurance/claims/${id}/resync/apply/`, data),
  resyncRuns:         (id)           => api.get(`/insurance/claims/${id}/resync/runs/`),
  resyncRevert:       (id, runId)    => api.post(`/insurance/claims/${id}/resync/runs/${runId}/revert/`),
  changeStatus:       (id, data)     => api.post(`/insurance/claims/${id}/change-status/`, data),

  // Prescriptions — lines (lazy) + adjustments & exclusions
  prescriptionLines:  (claimId, rxId)       => api.get(`/insurance/claims/${claimId}/prescriptions/${rxId}/lines/`),
  updatePatientName:  (claimId, rxId, patient_name) => api.patch(`/insurance/claims/${claimId}/prescriptions/${rxId}/patient/`, { patient_name }),
  revertPatientName:  (claimId, rxId) => api.patch(`/insurance/claims/${claimId}/prescriptions/${rxId}/patient/`, { revert: true }),
  patientNameSuggest: (claimId, q) => api.get(`/insurance/claims/${claimId}/patient-name-suggest/`, { params: { q } }),
  nameSuggestions:    (claimId) => api.get(`/insurance/claims/${claimId}/name-suggestions/`),
  applyNameSuggestions: (claimId, choices) => api.post(`/insurance/claims/${claimId}/name-suggestions/apply/`, { choices }),
  editLine:           (claimId, rxId, lineId, data) => api.patch(`/insurance/claims/${claimId}/prescriptions/${rxId}/lines/${lineId}/`, data),
  resetLine:          (claimId, rxId, lineId) => api.post(`/insurance/claims/${claimId}/prescriptions/${rxId}/lines/${lineId}/reset/`),
  reviewLine:         (claimId, rxId, lineId, data) => api.post(`/insurance/claims/${claimId}/prescriptions/${rxId}/lines/${lineId}/review/`, data || {}),
  flaggedLines:       (claimId)             => api.get(`/insurance/claims/${claimId}/flagged-lines/`),
  // SOFTECH re-price writeback (gated)
  repricePreview:     (claimId, data) => api.post(`/insurance/claims/${claimId}/softech-reprice/preview/`, data),
  repriceReceiptLines:(claimId, docno, branch) => api.get(`/insurance/claims/${claimId}/softech-reprice/receipt-lines/`, { params: { docno, branch } }),
  repriceItemReceipts:(claimId, itemcode)   => api.get(`/insurance/claims/${claimId}/softech-reprice/item-receipts/`, { params: { itemcode } }),
  // preview → typed confirmation → apply (the only write path; guard-checked server-side)
  repricePlan:        (claimId, data)         => api.post(`/insurance/claims/${claimId}/softech-reprice/plan/`, data),
  repricePlanFromCatalog: (claimId)          => api.post(`/insurance/claims/${claimId}/softech-reprice/plan-from-catalog/`),
  repricePlanApply:   (claimId, planId, data) => api.post(`/insurance/claims/${claimId}/softech-reprice/plan/${planId}/apply/`, data),
  repricePlanRevert:  (claimId, planId)       => api.post(`/insurance/claims/${claimId}/softech-reprice/plan/${planId}/revert/`),
  repriceRebalance:   (claimId, runId, data) => api.post(`/insurance/claims/${claimId}/softech-reprice/runs/${runId}/rebalance/`, data),
  dateEditPreview:    (claimId, params) => api.get(`/insurance/claims/${claimId}/softech-date/preview/`, { params }),
  dateEditPlan:       (claimId, data) => api.post(`/insurance/claims/${claimId}/softech-date/plan/`, data),
  dateEditPlanApply:  (claimId, planId, data) => api.post(`/insurance/claims/${claimId}/softech-date/plan/${planId}/apply/`, data),
  dateEditRuns:       (claimId)       => api.get(`/insurance/claims/${claimId}/softech-date/runs/`),
  dateEditRevert:     (claimId, runId, target = 'both') => api.post(`/insurance/claims/${claimId}/softech-date/runs/${runId}/revert/`, { target }),
  dateEditRevertOverlay: (claimId, runId) => api.post(`/insurance/claims/${claimId}/softech-date/runs/${runId}/revert-overlay/`),
  // Temporary receipt line-edit (replace / omit / add an item — print, then revert)
  lineEditPlan:          (claimId, data) => api.post(`/insurance/claims/${claimId}/softech-lineedit/plan/`, data),
  lineEditReceiptLines:  (claimId, docno, branch) => api.get(`/insurance/claims/${claimId}/softech-lineedit/receipt-lines/`, { params: { docno, branch } }),
  lineEditApply:         (claimId, planId, data) => api.post(`/insurance/claims/${claimId}/softech-lineedit/plan/${planId}/apply/`, data),
  lineEditRuns:          (claimId) => api.get(`/insurance/claims/${claimId}/softech-lineedit/runs/`),
  lineEditRevert:        (claimId, runId, target) => api.post(`/insurance/claims/${claimId}/softech-lineedit/runs/${runId}/revert/`, { target }),
  lineEditRevertOverlay: (claimId, runId) => api.post(`/insurance/claims/${claimId}/softech-lineedit/runs/${runId}/revert-overlay/`),
  repriceRuns:        (claimId)       => api.get(`/insurance/claims/${claimId}/softech-reprice/runs/`),
  repriceRunsExport:  (claimId, status) => api.get(`/insurance/claims/${claimId}/softech-reprice/runs/export/`, {
    responseType: 'blob', params: status ? { status } : {},
  }),
  repriceReplacementChecklist: (claimId) => api.get(`/insurance/claims/${claimId}/softech-reprice/replacement-checklist/`, {
    responseType: 'blob',
  }),
  repriceRevert:      (claimId, runId) => api.post(`/insurance/claims/${claimId}/softech-reprice/runs/${runId}/revert/`),
  adjustRx:           (claimId, rxId, data) => api.post(`/insurance/claims/${claimId}/prescriptions/${rxId}/adjust/`, data),
  removeAdjustment:   (claimId, rxId)       => api.delete(`/insurance/claims/${claimId}/prescriptions/${rxId}/adjust/`),
  excludeRx:          (claimId, rxId, data) => api.post(`/insurance/claims/${claimId}/prescriptions/${rxId}/exclude/`, data),
  includeRx:          (claimId, rxId)       => api.delete(`/insurance/claims/${claimId}/prescriptions/${rxId}/exclude/`),

  // «بحث برقم الروشتة» on the claims list — every claim a receipt sits in (read-only)
  findReceipt:        (docnumber, branch)   => api.get('/insurance/claims/find-receipt/', { params: { docnumber, ...(branch ? { branch } : {}) } }),
  findPatientReceipts: (patient)            => api.get('/insurance/claims/find-receipt/', { params: { patient } }),

  // Manual Rx
  lookupRx:           (claimId, docnumber, branch) => api.get(`/insurance/claims/${claimId}/lookup-rx/`, { params: { docnumber, branch: branch || undefined } }),
  addManualRx:        (claimId, data)       => api.post(`/insurance/claims/${claimId}/manual-rx/`, data),
  updateManualRx:     (claimId, mrxId, data) => api.patch(`/insurance/claims/${claimId}/manual-rx/${mrxId}/`, data),
  removeManualRx:     (claimId, mrxId)      => api.delete(`/insurance/claims/${claimId}/manual-rx/${mrxId}/`),

  // Supplements
  supplements:        (claimId)             => api.get(`/insurance/claims/${claimId}/supplements/`),
  addSupplement:      (claimId, data)       => api.post(`/insurance/claims/${claimId}/supplements/`, data),
  updateSupplement:   (claimId, supId, data) => api.patch(`/insurance/claims/${claimId}/supplements/${supId}/`, data),
  deleteSupplement:   (claimId, supId)      => api.delete(`/insurance/claims/${claimId}/supplements/${supId}/`),

  // Payments & Deductions
  payments:           (claimId)             => api.get(`/insurance/claims/${claimId}/payments/`),
  addPayment:         (claimId, data)       => api.post(`/insurance/claims/${claimId}/payments/`, data),
  deductions:         (claimId)             => api.get(`/insurance/claims/${claimId}/deductions/`),
  addDeduction:       (claimId, data)       => api.post(`/insurance/claims/${claimId}/deductions/`, data),

  // Invoice data + export
  invoiceDataset:     (claimId)             => api.get(`/insurance/claims/${claimId}/invoice-dataset/`),
  exportExcel:        (claimId, template, opts) => api.get(`/insurance/claims/${claimId}/export/excel/`, {
    params: { template, ...(opts || {}) },   // opts: { layout, sort_by, sort_dir }
    responseType: 'blob',
  }),

  // Cache sync (motalba + companiesitems)
  cacheStats:         ()                    => api.get('/insurance/sync-cache/'),
  syncCache:          ()                    => api.post('/insurance/sync-cache/'),

  // Parent clients (عميل أب)
  parentClients:      (params)              => api.get('/insurance/parent-clients/', { params }),
  rosters:            (params)              => api.get('/insurance/rosters/', { params }),
  portfolio:          (params)              => api.get('/insurance/portfolio/', { params }),
  portfolioExport:    (params)              => api.get('/insurance/portfolio/', { params: { ...params, format: 'xlsx' }, responseType: 'blob' }),
  portfolioItemsExport: (params)            => api.get('/insurance/portfolio/', { params: { ...params, format: 'items_xlsx' }, responseType: 'blob' }),
  billingGroupSuggestions: (claimId)        => api.get(`/insurance/claims/${claimId}/billing-group-suggestions/`),
  createParentClient: (data)                => api.post('/insurance/parent-clients/', data),
  updateParentClient: (id, data)            => api.patch(`/insurance/parent-clients/${id}/`, data),
  deleteParentClient: (id)                  => api.delete(`/insurance/parent-clients/${id}/`),

  // Billing groups (تقسيم المطالبة إلى فئات)
  billingGroups:      (claimId)             => api.get('/insurance/billing-groups/', { params: { claim_id: claimId } }),
  createBillingGroup: (data)                => api.post('/insurance/billing-groups/', data),
  updateBillingGroup: (id, data)            => api.patch(`/insurance/billing-groups/${id}/`, data),
  deleteBillingGroup: (id)                  => api.delete(`/insurance/billing-groups/${id}/`),
  autoAssignGroup:    (id)                  => api.post(`/insurance/billing-groups/${id}/auto-assign/`),
  assignRxToGroup:    (id, ids, manualIds, supIds, move = false)  => api.post(`/insurance/billing-groups/${id}/assign-rx/`, { prescription_ids: ids || [], manual_rx_ids: manualIds || [], supplement_ids: supIds || [], move }),
  billingBoard:       (claimId)             => api.get(`/insurance/claims/${claimId}/billing-board/`),
  unassignRxFromGroup:(id, ids, manualIds, supIds)  => api.post(`/insurance/billing-groups/${id}/unassign-rx/`, { prescription_ids: ids || [], manual_rx_ids: manualIds || [], supplement_ids: supIds || [] }),
  refreshGroups:      (claimId)             => api.post('/insurance/billing-groups/refresh-all/', { claim_id: claimId }),
  exportGroup:        (id, template)        => api.get(`/insurance/billing-groups/${id}/export/`, {
    params: { template },
    responseType: 'blob',
  }),

  // Pre-flight readiness validation (before issuing)
  readiness:          (claimId)             => api.get(`/insurance/claims/${claimId}/readiness/`),
  omissions:          (claimId)             => api.get(`/insurance/claims/${claimId}/omissions/`),

  // Official cover letter (Word) + submission package (ZIP)
  exportStatistical:  (claimId)             => api.get(`/insurance/claims/${claimId}/export/statistical/`, { responseType: 'blob' }),
  coverLetter:        (claimId)             => api.get(`/insurance/claims/${claimId}/cover-letter/`, { responseType: 'blob' }),
  submissionPackage:  (claimId)             => api.get(`/insurance/claims/${claimId}/submission-package/`, { responseType: 'blob' }),

  // Print/export profiles (تخصيص الطباعة)
  exportProfiles:        (params)           => api.get('/insurance/export-profiles/', { params }),
  createExportProfile:   (data, cfg)        => api.post('/insurance/export-profiles/', data, cfg),
  updateExportProfile:   (id, data, cfg)    => api.patch(`/insurance/export-profiles/${id}/`, data, cfg),
  deleteExportProfile:   (id)               => api.delete(`/insurance/export-profiles/${id}/`),

  // Value discrepancy (frozen vs current master classification + price)
  discrepancy:        (claimId)             => api.get(`/insurance/claims/${claimId}/discrepancy/`),
  discrepancyExport:  (claimId)             => api.get(`/insurance/claims/${claimId}/discrepancy-export/`, {
    responseType: 'blob',
  }),
  applyCurrentMaster: (claimId, opts)       => api.post(`/insurance/claims/${claimId}/apply-current-master/`, opts || {}),
  applyHistory:       (claimId)             => api.get(`/insurance/claims/${claimId}/apply-history/`),
  revertApplyRun:     (claimId, runId)      => api.post(`/insurance/claims/${claimId}/apply-runs/${runId}/revert/`),

  // Item classification corrections (تصويبات تصنيف الأصناف)
  itemOverrides:       (params)             => api.get('/insurance/item-overrides/', { params }),
  createItemOverride:  (data)               => api.post('/insurance/item-overrides/', data),
  updateItemOverride:  (id, data)           => api.patch(`/insurance/item-overrides/${id}/`, data),
  deleteItemOverride:  (id)                 => api.delete(`/insurance/item-overrides/${id}/`),
  itemOverrideLookup:  (code)               => api.get('/insurance/item-overrides/catalog-lookup/', { params: { code } }),
  itemOverrideAffected:(id)                 => api.get(`/insurance/item-overrides/${id}/affected-claims/`),
  overridesPreview:    (claimId)            => api.get(`/insurance/claims/${claimId}/overrides-preview/`),
  applyOverrides:      (claimId)            => api.post(`/insurance/claims/${claimId}/apply-overrides/`),
  claimItems:          (claimId)            => api.get(`/insurance/claims/${claimId}/claim-items/`),
  claimItemsExport:    (claimId)            => api.get(`/insurance/claims/${claimId}/claim-items/`, { params: { format: 'xlsx' }, responseType: 'blob' }),
  prescriptionsByItem: (claimId, q)         => api.get(`/insurance/claims/${claimId}/prescriptions-by-item/`, { params: { q } }),
  auditLog:            (claimId, params={}) => api.get(`/insurance/claims/${claimId}/audit-log/`, { params }),
  deleteManualPrescription: (claimId, rxId) => api.delete(`/insurance/claims/${claimId}/manual-prescription/${rxId}/`),
  // Name separation lists (فصل الأسماء)
  separationLists:     ()                   => api.get('/insurance/separation-lists/'),
  createSeparationList:(data)               => api.post('/insurance/separation-lists/', data),
  updateSeparationList:(id, data)           => api.patch(`/insurance/separation-lists/${id}/`, data),
  deleteSeparationList:(id)                 => api.delete(`/insurance/separation-lists/${id}/`),
  separationNames:     (id)                 => api.get(`/insurance/separation-lists/${id}/names/`),
  addSeparationNames:  (id, names_text)     => api.post(`/insurance/separation-lists/${id}/names/`, { names_text }),
  updateSeparationName:(id, nameId, data)   => api.patch(`/insurance/separation-lists/${id}/names/${nameId}/`, data),
  deleteSeparationName:(id, nameId)         => api.delete(`/insurance/separation-lists/${id}/names/${nameId}/`),
  moveSeparationNames: (id, name_ids, target_list_id) => api.post(`/insurance/separation-lists/${id}/move-names/`, { name_ids, target_list_id }),
  separationMatches:   (claimId, listId)    => api.get(`/insurance/claims/${claimId}/separation-matches/`, { params: listId ? { list_id: listId } : {} }),
  bulkExclude:         (claimId, ids, reason) => api.post(`/insurance/claims/${claimId}/bulk-exclude/`, { prescription_ids: ids, reason }),
  markReviewed:        (claimId, ids, reviewed) => api.post(`/insurance/claims/${claimId}/mark-reviewed/`, { prescription_ids: ids, reviewed }),
  rosterCheck:         (claimId)            => api.get(`/insurance/claims/${claimId}/roster-check/`),
  rosterDecision:      (claimId, data)      => api.post(`/insurance/claims/${claimId}/roster-decision/`, data),
  reviewItems:         (claimId)            => api.get(`/insurance/claims/${claimId}/review-items/`),
  applyReviewDecision: (claimId, item_code, category) => api.post(`/insurance/claims/${claimId}/apply-review-decision/`, { item_code, category }),

  // Pivot / cross-tab analysis
  pivotConfig:        (source)              => api.get('/insurance/claims/pivot-config/', { params: { source } }),
  pivot:              (params)              => api.get('/insurance/claims/pivot/', { params }),
  pivotTemplates:     ()                    => api.get('/insurance/pivot-templates/'),
  savePivotTemplate:  (data)               => api.post('/insurance/pivot-templates/', data),
  deletePivotTemplate:(id)                  => api.delete(`/insurance/pivot-templates/${id}/`),
  reallocationReport: (params)              => api.get('/insurance/claims/reallocation-report/', {
    params,
    responseType: 'blob',
  }),
  pivotExport:        (params)              => api.get('/insurance/claims/pivot-export/', {
    params,
    responseType: 'blob',
  }),
}


export const pricingApprovalsApi = {
  list:          (params)         => api.get('/pricing-approvals/', { params }),
  get:           (id)             => api.get(`/pricing-approvals/${id}/`),
  create:        (data)           => api.post('/pricing-approvals/', data),
  approve:       (id, notes = '') => api.post(`/pricing-approvals/${id}/approve/`, { notes }),
  reject:        (id, notes = '') => api.post(`/pricing-approvals/${id}/reject/`, { notes }),
  itemPrices:    (softechId)      => api.get(`/pricing-approvals/items/${softechId}/prices/`),
  // Live preview: { pack_price, pack_qty, sale_tax_pct } → { unit_price, pack_price_tax }
  preview:       (params)         => api.get('/pricing-approvals/preview/', { params }),
  approverInfo:  ()               => api.get('/pricing-approvals/approver-info/'),
  pendingCount:  ()               => api.get('/pricing-approvals/pending-count/'),
  // Discount-alignment audit
  alignmentScan:     (params)     => api.get('/pricing-approvals/alignment/', { params }),
  alignmentPolicies: ()           => api.get('/pricing-approvals/alignment/policies/'),
  savePolicy:        (data)       => api.post('/pricing-approvals/alignment/policies/', data),
  alignmentTiers:    ()           => api.get('/pricing-approvals/alignment/tiers/'),
  alignmentApply:    (data)       => api.post('/pricing-approvals/alignment/apply/', data),
  tierPreview:       (params)     => api.get('/pricing-approvals/alignment/tier-preview/', { params }),
  tierCreate:        (data)       => api.post('/pricing-approvals/alignment/tier-create/', data),

  // Replication status / repair (#2, #12)
  replication:       (id)            => api.get(`/pricing-approvals/${id}/replication/`),
  forceReplication:  (id, mode='restamp') => api.post(`/pricing-approvals/${id}/force-replication/`, { mode }),
  itemReplication:   (softechId)     => api.get(`/pricing-approvals/replication/item/${softechId}/`),

  // SLA dashboard (#9)
  sla:               ()              => api.get('/pricing-approvals/sla/'),

  // Rollback (#10)
  rollback:          (id)            => api.post(`/pricing-approvals/${id}/rollback/`, {}),

  // CSV/Excel import (#11)
  import:            (formData)      => api.post('/pricing-approvals/import/', formData, {
                                          headers: { 'Content-Type': 'multipart/form-data' } }),

  // Replication audit (#7/#8)
  runScan:           (days=30)       => api.post('/pricing-approvals/replication/scan/', { days }),
  scans:             ()              => api.get('/pricing-approvals/replication/scans/'),
  scanDetail:        (id, params)    => api.get(`/pricing-approvals/replication/scans/${id}/`, { params }),
  repair:            (data)          => api.post('/pricing-approvals/replication/repair/', data),

  // Insights & policy (#4 / #5 / #8 / #10 / #11)
  branchHealth:      ()              => api.get('/pricing-approvals/branch-health/'),
  whoChangedWhat:    (days=30)       => api.get('/pricing-approvals/who-changed-what/', { params: { days } }),
  discountImpact:    (window=30)     => api.get('/pricing-approvals/discount-impact/', { params: { window } }),
  policyGet:         ()              => api.get('/pricing-approvals/policy/'),
  policySet:         (data)          => api.post('/pricing-approvals/policy/', data),
  priceHistory:      (softechId)     => api.get(`/pricing-approvals/history/${softechId}/`),
}


export const loyaltyApi = {
  tiers:              ()                  => api.get('/loyalty/tiers/'),
  rewards:            ()                  => api.get('/loyalty/rewards/'),
  account:            (customerId)        => api.get(`/loyalty/customers/${customerId}/account/`),
  transactions:       (customerId, p)     => api.get(`/loyalty/customers/${customerId}/transactions/`, { params: p }),
  adjust:             (customerId, data)  => api.post(`/loyalty/customers/${customerId}/adjust/`, data),
  redeem:             (customerId, data)  => api.post(`/loyalty/customers/${customerId}/redeem/`, data),
  redemptions:        (customerId)        => api.get(`/loyalty/customers/${customerId}/redemptions/`),
  approveRedemption:  (id)               => api.post(`/loyalty/redemptions/${id}/approve/`),
  softechBalance:     (customerId)        => api.get(`/loyalty/customers/${customerId}/softech-balance/`),
  softechLog:         (customerId)        => api.get(`/loyalty/customers/${customerId}/softech-log/`),
}

export const referralApi = {
  myCode:         ()                  => api.get('/referral/my-code/'),
  customerCode:   (customerId)        => api.get(`/referral/customers/${customerId}/code/`),
  submitLead:     (customerId, data)  => api.post(`/referral/customers/${customerId}/leads/`, data),
  customerLeads:  (customerId, p)     => api.get(`/referral/customers/${customerId}/leads/list/`, { params: p }),
  leads:          (p)                 => api.get('/referral/leads/', { params: p }),
  leadDetail:     (id)                => api.get(`/referral/leads/${id}/`),
  leadEvents:     (id)                => api.get(`/referral/leads/${id}/events/`),
  validate:       (id, data)          => api.post(`/referral/leads/${id}/validate/`, data),
  invite:         (id)                => api.post(`/referral/leads/${id}/invite/`),
}

export const whatsappApi = {
  conversations:  (p)           => api.get('/whatsapp/conversations/', { params: p }),
  conversation:   (id)          => api.get(`/whatsapp/conversations/${id}/`),
  messages:       (cid, p)      => api.get(`/whatsapp/conversations/${cid}/messages/`, { params: p }),
  sendText:       (cid, data)   => api.post(`/whatsapp/conversations/${cid}/send/`, data),
  sendTemplate:   (cid, data)   => api.post(`/whatsapp/conversations/${cid}/send-template/`, data),
  templates:      ()             => api.get('/whatsapp/templates/'),
}

// ── Omni — unified omnichannel inbox (doc 15) ─────────────────────────────────
export const omniApi = {
  conversations: (p)          => api.get('/omni/conversations/', { params: p }),
  conversation:  (id)         => api.get(`/omni/conversations/${id}/`),
  update:        (id, data)   => api.patch(`/omni/conversations/${id}/`, data),
  timeline:      (id, p)      => api.get(`/omni/conversations/${id}/timeline/`, { params: p }),
  reply:         (id, data)   => api.post(`/omni/conversations/${id}/reply/`, data),
  accounts:      (p)          => api.get('/omni/accounts/', { params: p }),
  createAccount: (data)       => api.post('/omni/accounts/', data),
  updateAccount: (id, data)   => api.patch(`/omni/accounts/${id}/`, data),
  accountHealth: (id)         => api.get(`/omni/accounts/${id}/health/`),
  wallboard:     ()           => api.get('/omni/wallboard/'),
  transcribe:    (eventId)    => api.post(`/omni/events/${eventId}/transcribe/`),
  aiAssist:      (id)         => api.post(`/omni/conversations/${id}/ai-assist/`),
  analytics:     (p)          => api.get('/omni/analytics/', { params: p }),
  automations:   ()           => api.get('/omni/automations/'),
  createAutomation: (data)    => api.post('/omni/automations/', data),
  updateAutomation: (id, d)   => api.patch(`/omni/automations/${id}/`, d),
  deleteAutomation: (id)      => api.delete(`/omni/automations/${id}/`),
  automationRuns:   (p)       => api.get('/omni/automation-runs/', { params: p }),
}

export const pbxApi = {
  agents:         ()        => api.get('/pbx/agents/'),
  myExtension:    ()        => api.get('/pbx/my-extension/'),
  queues:         ()        => api.get('/pbx/queues/'),
  sessions:       (p)       => api.get('/pbx/sessions/', { params: p }),
  session:        (id)      => api.get(`/pbx/sessions/${id}/`),
  live:           ()        => api.get('/pbx/live/'),
  spy:            (data)    => api.post('/pbx/spy/', data),   // {target_ext, mode: listen|whisper}
  dial:           (data)    => api.post('/pbx/dial/', data),  // {destination, caller_id_name?}
  status:         ()        => api.get('/pbx/status/'),
  diagnostics:    ()        => api.post('/pbx/diagnostics/'),
  extensionStatus: ()       => api.get('/pbx/extensions/status/'),
  mapExtension:   (data)    => api.post('/pbx/extensions/map/', data),  // {extension, staff_id, extension_type?}
  staffChoices:   (q)       => api.get('/pbx/staff-choices/', { params: { q } }),
  webrtcConfig:   ()        => api.get('/pbx/webrtc/config/'),
  setWebrtc:      (data)    => api.post('/pbx/extensions/webrtc/', data),  // {extension, enabled, sip_password?}
}

// ── Approvals ─────────────────────────────────────────────────────────────────
export const approvalsApi = {
  // Workflows (admin setup)
  workflows:       (params)      => api.get('/approvals/workflows/', { params }),
  getWorkflow:     (id)          => api.get(`/approvals/workflows/${id}/`),

  // Approval Requests
  requests:        (params)      => api.get('/approvals/requests/', { params }),
  getRequest:      (id)          => api.get(`/approvals/requests/${id}/`),

  // Decision — data: { decision: 'approved'|'rejected', notes? }
  decide:          (id, data)    => api.post(`/approvals/requests/${id}/decide/`, data),

  // Awaiting MY decision; optional { category: 'operational'|'hr'|'finance' }
  pending:         (params)      => api.get('/approvals/requests/pending/', { params }),

  // My pending — shorthand for requests?status=pending&assigned_to_me=true
  myPending:       ()            => api.get('/approvals/requests/', { params: { status: 'pending', assigned_to_me: 'true' } }),
}

// ── Batches / FEFO ────────────────────────────────────────────────────────────
export const batchesApi = {
  // Batch list + detail
  list:            (params)      => api.get('/batches/', { params }),
  get:             (id)          => api.get(`/batches/${id}/`),

  // FEFO recommendation: ?item=&branch=
  fefo:            (itemId, branchId) =>
    api.get('/batches/fefo/', { params: { item: itemId, branch: branchId } }),

  // Near-expiry KPI summary: ?branch=&days=
  nearExpirySummary: (params)    => api.get('/batches/near-expiry/', { params }),

  // Active NearExpiryAlert list: ?branch=&threshold=
  alerts:          (params)      => api.get('/batches/alerts/', { params }),

  // Quarantine a batch — data: { reason }
  quarantine:      (id, reason)  => api.post(`/batches/${id}/quarantine/`, { reason }),

  // ── Purchase-Expiry Physical Audit ──────────────────────────────────────────
  // Candidate worklist: body { from, to, branches?, categories?, only_in_stock?, min_qty? }
  purchaseExpiryCandidates: (body) => api.post('/batches/purchase-expiry/candidates/', body),
  // Export the displayed rows to xlsx: body { items, from, to, branch_label }
  purchaseExpiryExport:     (body) => api.post('/batches/purchase-expiry/export/', body, { responseType: 'blob' }),
  // Supplier dating scorecard: params { months_back?, short_dated_months?, categories? }
  purchaseExpirySupplierScorecard: (params) => api.get('/batches/purchase-expiry/supplier-scorecard/', { params }),
  // Inter-branch rebalancing suggestion: body { item_code, from_branch?, days_to_expiry }
  purchaseExpiryRebalanceSuggest: (body) => api.post('/batches/purchase-expiry/rebalance-suggest/', body),
  // Expiry-prone items (procurement feedback): params { months_back?, short_dated_months?, min_short_pct? }
  purchaseExpiryProneItems: (params) => api.get('/batches/purchase-expiry/expiry-prone/', { params }),
  // A5.2 request a near-expiry markdown (pending discount-approval): body { item_code, discount_pct, days_to_expiry?, branch? }
  purchaseExpiryRequestMarkdown: (body) => api.post('/batches/purchase-expiry/request-markdown/', body),
  // Live stock-expiry (stkbalexpiry mirror across all nodes)
  stockExpirySummary: (params) => api.get('/batches/stock-expiry/summary/', { params }),
  stockExpiryRebalance: (params) => api.get('/batches/stock-expiry/rebalance/', { params }),   // B3 network worklist
  stockExpiryReport:  (params) => api.get('/batches/stock-expiry/report/', { params }),
  stockExpiryStores:  (params) => api.get('/batches/stock-expiry/stores/', { params }),
  stockExpiryRuns:    ()       => api.get('/batches/stock-expiry/runs/'),
  stockExpirySync:    (body)   => api.post('/batches/stock-expiry/sync/', body || {}),
  stockExpiryExport:  (body)   => api.post('/batches/stock-expiry/export/', body, { responseType: 'blob' }),
  stockExpirySpawnCount: (body) => api.post('/batches/stock-expiry/spawn-count/', body),
  // Disposal / return workflow (expired backlog)
  expiryDisposalList:   (params) => api.get('/batches/stock-expiry/disposal/', { params }),
  expiryDisposalCreate: (body)   => api.post('/batches/stock-expiry/disposal/', body),
  expiryDisposalStatus: (id, body) => api.post(`/batches/stock-expiry/disposal/${id}/status/`, body),
  expiryDisposalExport: (body)   => api.post('/batches/stock-expiry/disposal/export/', body, { responseType: 'blob' }),
  // Backfill runs (status)
  purchaseExpiryRuns:       (params) => api.get('/batches/purchase-expiry/runs/', { params }),
  // Trigger a backfill (admin): body { years?|from?|to?, branch?, categories? }
  purchaseExpirySync:       (body) => api.post('/batches/purchase-expiry/sync/', body || {}),
  // Spawn a physical count session: body { branch, from, to, item_codes?, categories?, name? }
  purchaseExpirySpawnCount: (body) => api.post('/batches/purchase-expiry/spawn-count/', body),
  // Return-window calendar (P-29): params { month?, supplier?, location?, state?, branch? }
  returnWindow:          (params) => api.get('/batches/return-window/', { params }),
  returnWindowRequest:   (lines)  => api.post('/batches/return-window/request/', { lines }),
  returnWindowAnswer:    (id, body) => api.post(`/batches/return-window/${id}/answer/`, body),
  returnWindowPolicies:  ()       => api.get('/batches/return-window/policies/'),
  returnWindowSavePolicy: (body)  => api.post('/batches/return-window/policies/', body),
  returnWindowExport:    (body)   => api.post('/batches/return-window/export/', body, { responseType: 'blob' }),
  returnWindowReconcile: ()       => api.post('/batches/return-window/reconcile/'),
  // Near-expiry action worklist (C04 / P-28): lots are the server's line keys
  nearExpiry:              (params) => api.get('/batches/near-expiry/', { params }),
  nearExpiryChoose:        (body)   => api.post('/batches/near-expiry/choose/', body),
  nearExpiryRequestReturn: (lots)   => api.post('/batches/near-expiry/request-return/', { lots }),
  nearExpiryLinkTransfer:  (body)   => api.post('/batches/near-expiry/link-transfer/', body),
  nearExpiryOutcomes:      (params) => api.get('/batches/near-expiry/outcomes/', { params }),
  nearExpiryCheckOutcomes: ()       => api.post('/batches/near-expiry/check-outcomes/'),
}

// ── HR Workflow ───────────────────────────────────────────────────────────────
export const hrApi = {
  // Leave types + balances
  leaveTypes:      (params)      => api.get('/hr/leave-types/', { params }),
  leaveBalances:   (params)      => api.get('/hr/leave-balances/', { params }),

  // Leave requests — creation goes through the `submit/` action, not a bare collection POST
  leaveRequests:   (params)      => api.get('/hr/leave-requests/', { params }),
  getLeaveRequest: (id)          => api.get(`/hr/leave-requests/${id}/`),
  submitLeave:     (data)        => api.post('/hr/leave-requests/submit/', data),
  cancelLeave:     (id)          => api.post(`/hr/leave-requests/${id}/cancel/`),

  // Overtime requests
  overtimeList:    (params)      => api.get('/hr/overtime/', { params }),
  submitOvertime:  (data)        => api.post('/hr/overtime/submit/', data),
  cancelOvertime:  (id)          => api.post(`/hr/overtime/${id}/cancel/`),

  // Salary advances
  advanceList:     (params)      => api.get('/hr/salary-advances/', { params }),
  submitAdvance:   (data)        => api.post('/hr/salary-advances/submit/', data),
  cancelAdvance:   (id)          => api.post(`/hr/salary-advances/${id}/cancel/`),

  // Geofenced attendance (clock in/out)
  attendanceStatus:   ()       => api.get('/hr/attendance/status/'),
  attendanceList:     (params) => api.get('/hr/attendance/', { params }),
  attendanceCheckIn:  (data)   => api.post('/hr/attendance/check-in/', data),
  attendanceCheckOut: (data)   => api.post('/hr/attendance/check-out/', data),

  // Expense claims
  expenseList:     (params)      => api.get('/hr/expense-claims/', { params }),
  submitExpense:   (data)        => api.post('/hr/expense-claims/submit/', data),
  cancelExpense:   (id)          => api.post(`/hr/expense-claims/${id}/cancel/`),

  // Permits (اذن مأمورية / اذن تعديل شيفت)
  permitList:      (params)      => api.get('/hr/permits/', { params }),
  submitPermit:    (data)        => api.post('/hr/permits/submit/', data),
  cancelPermit:    (id)          => api.post(`/hr/permits/${id}/cancel/`),

  // Shifts
  shifts:          (params)      => api.get('/hr/shifts/', { params }),
  shiftAssignments:(params)      => api.get('/hr/shift-assignments/', { params }),
}

// ── Payment Audit ─────────────────────────────────────────────────────────────
export const paymentAuditApi = {
  // Bank statement imports
  statements:      (params)      => api.get('/payments/audit/statements/', { params }),
  getStatement:    (id)          => api.get(`/payments/audit/statements/${id}/`),
  uploadStatement: (formData)    => api.post('/payments/audit/statements/', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  }),
  runMatching:     (id)          => api.post(`/payments/audit/statements/${id}/run-matching/`),
  formOptions:     ()            => api.get('/payments/audit/statements/form-options/'),

  // Statement lines
  lines:           (params)      => api.get('/payments/audit/stmt-lines/', { params }),
  manualMatch:     (id, data)    => api.post(`/payments/audit/stmt-lines/${id}/manual-match/`, data),

  // Payment exceptions
  exceptions:      (params)      => api.get('/payments/audit/exceptions/', { params }),
  resolveException:(id, data)    => api.post(`/payments/audit/exceptions/${id}/resolve/`, data),
  dismissException:(id)          => api.post(`/payments/audit/exceptions/${id}/dismiss/`),
  assignException: (id, data)    => api.post(`/payments/audit/exceptions/${id}/assign/`, data),
}

// ── Forecasting ───────────────────────────────────────────────────────────────
export const forecastingApi = {
  // Seasonality indices
  seasonality:       (params)    => api.get('/forecasting/seasonality/', { params }),
  computeSeasonality:()          => api.post('/forecasting/seasonality/compute/'),

  // Forecast runs (audit log)
  runs:              (params)    => api.get('/forecasting/runs/', { params }),
  triggerForecast:   ()          => api.post('/forecasting/runs/trigger/'),

  // Forecast accuracy
  accuracy:          (params)    => api.get('/forecasting/accuracy/', { params }),
  updateActual:      (id, data)  => api.post(`/forecasting/accuracy/${id}/update-actual/`, data),
}

// ── Transfers In Transit ──────────────────────────────────────────────────────

export const transitsApi = {
  list:         (params, config)  => api.get('/transits/', { params, ...config }),
  get:          (id)      => api.get(`/transits/${id}/`),
  exportPicking:      (id)  => api.get(`/transits/${id}/export-picking/`, { responseType: 'blob' }),
  exportPickingBulk:  (ids) => api.post('/transits/export-picking/', { ids }, { responseType: 'blob' }),
  exportStocking:     (id)  => api.get(`/transits/${id}/export-stocking/`, { responseType: 'blob' }),
  exportStockingBulk: (ids) => api.post('/transits/export-stocking/', { ids }, { responseType: 'blob' }),
  markReceived: (id, data) => api.post(`/transits/${id}/mark-received/`, data || {}),
  addNote:      (id, body) => api.post(`/transits/${id}/add-note/`, { body }),
  forceClose:   (id, reason) => api.post(`/transits/${id}/force-close/`, { reason }),
  sync:         ()        => api.post('/transits/sync/'),
  dashboard:    (params)  => api.get('/transits/dashboard/', { params }),
  analytics:    (params)  => api.get('/transits/analytics/', { params }),
  scorecard:    (params)  => api.get('/transits/scorecard/', { params }),
}

// ── SOFTECH code maps (/code-maps) — channel + item-category meanings ─────────

export const codeMapsApi = {
  // list → { rows: [...], choices: { groups: [{ value, label }] } }
  channels:      ()         => api.get('/config/code-maps/channels/'),
  patchChannel:  (id, data) => api.patch(`/config/code-maps/channels/${id}/`, data),
  itemTypes:     ()         => api.get('/config/code-maps/item-types/'),
  patchItemType: (id, data) => api.patch(`/config/code-maps/item-types/${id}/`, data),
}

// ── SOFTECH screen robot (/rpa) — staff API, paths per Task 9 ──────────────────

export const rpaApi = {
  status:        ()          => api.get('/rpa/status/'),
  jobs:          (params)    => api.get('/rpa/jobs/', { params }),
  createJob:     (formData)  => api.post('/rpa/jobs/', formData),          // multipart
  job:           (id)        => api.get(`/rpa/jobs/${id}/`),
  approveJob:    (id)        => api.post(`/rpa/jobs/${id}/approve/`),
  cancelJob:     (id, reason) => api.post(`/rpa/jobs/${id}/cancel/`, { reason }),
  document:      (id)        => api.get(`/rpa/documents/${id}/`),
  // decision: 'retry' | 'posted' | 'cancelled' (the server checks SOFTECH for retry and posted)
  resolve:       (id, decision, reason) => api.post(`/rpa/documents/${id}/resolve/`, { decision, reason }),
  recipes:       ()          => api.get('/rpa/recipes/'),
  createRecipe:  (formData)  => api.post('/rpa/recipes/', formData),        // multipart .dld
  approveRecipe: (id)        => api.post(`/rpa/recipes/${id}/approve/`),
  editRecipe:    (id, data)  => api.patch(`/rpa/recipes/${id}/`, data),   // draft only; admin
  setScreen:     (key, enabled) => api.post(`/rpa/screens/${key}/`, { enabled }),   // admin; never live
  devices:       ()          => api.get('/rpa/devices/'),
  addDevice:     (label)     => api.post('/rpa/devices/', { label }),       // → { device, token } once
  revokeDevice:  (id)        => api.post(`/rpa/devices/${id}/revoke/`),
}

// Supplier-portal robot (/rpa/portals). The server owns every rule (rounding, four-eyes, retry gates).
export const rpaPortalApi = {
  portals:        ()             => api.get('/rpa/portal/portals/'),
  setPortal:      (key, data)    => api.patch(`/rpa/portal/portals/${key}/`, data),        // admin; audited
  accounts:       ()             => api.get('/rpa/portal/accounts/'),
  addAccount:     (data)         => api.post('/rpa/portal/accounts/', data),               // admin; no secrets
  editAccount:    (id, data)     => api.patch(`/rpa/portal/accounts/${id}/`, data),        // admin; audited
  buylists:       (params)       => api.get('/rpa/portal/buylists/', { params }),
  buylist:        (id)           => api.get(`/rpa/portal/buylists/${id}/`),
  fromPivot:      (snapshot_id)  => api.post('/rpa/portal/buylists/from-pivot/', { snapshot_id }),
  fromIsr:        (push_id)      => api.post('/rpa/portal/buylists/from-isr/', { push_id }),
  upload:         (formData)     => api.post('/rpa/portal/buylists/upload/', formData),     // multipart
  pick:           (id, line_id, supplier) => api.post(`/rpa/portal/buylists/${id}/pick/`, { line_id, supplier }),
  sendOther:      (id, supplier) => api.post(`/rpa/portal/buylists/${id}/send-other/`, { supplier }),
  sendOtherXlsx:  (id, supplier) => api.post(`/rpa/portal/buylists/${id}/send-other/?format=xlsx`, { supplier },
                                             { responseType: 'blob' }),
  jobs:           (params)       => api.get('/rpa/portal/jobs/', { params }),
  createJob:      (data)         => api.post('/rpa/portal/jobs/', data),
  job:            (id)           => api.get(`/rpa/portal/jobs/${id}/`),
  approveJob:     (id, reasons)  => api.post(`/rpa/portal/jobs/${id}/approve/`, { reasons }),
  cancelJob:      (id, reason)   => api.post(`/rpa/portal/jobs/${id}/cancel/`, { reason }),
  discovery:      (jobId)        => api.get(`/rpa/portal/discovery/${jobId}/`),
  confirmCode:    (availability_line_id) => api.post('/rpa/portal/discovery/confirm/', { availability_line_id }),
  noneOfThese:    (buyline_id)   => api.post('/rpa/portal/discovery/none/', { buyline_id }),
  baskets:        (params)       => api.get('/rpa/portal/baskets/', { params }),
  basket:         (id)           => api.get(`/rpa/portal/baskets/${id}/`),
  // action: 'retry' | 'link_order' | 'cancel' (+ order_ref, confirm_none, confirm_placed_order_cancel, reason)
  resolveBasket:  (id, data)     => api.post(`/rpa/portal/baskets/${id}/resolve/`, data),
  historyCheck:   (id)           => api.post(`/rpa/portal/baskets/${id}/history-check/`),
  remainders:     ()             => api.get('/rpa/portal/remainders/'),
}

// ── Pick zones (replenishment picking-sheet classification) ───────────────────

export const pickZonesApi = {
  // zones — pass { branch: '' } for the default config, { branch: id } for a warehouse config
  listZones:    (params)    => api.get('/transits/pick-zones/', { params }),
  createZone:   (data)      => api.post('/transits/pick-zones/', data),
  updateZone:   (id, data)  => api.patch(`/transits/pick-zones/${id}/`, data),
  deleteZone:   (id)        => api.delete(`/transits/pick-zones/${id}/`),
  seedDefaults: ()          => api.post('/transits/pick-zones/seed-defaults/'),
  copyDefaults: (branch, purpose) => api.post('/transits/pick-zones/copy-defaults/', { branch, purpose }),
  // settings (price threshold — global)
  getSettings:  ()          => api.get('/transits/pick-zones/settings/'),
  saveSettings: (data)      => api.post('/transits/pick-zones/settings/', data),
  // live tester
  preview:      (data)      => api.post('/transits/pick-zones/preview/', data),
  // uncategorized catalog items
  uncategorized:(params)    => api.get('/transits/pick-zones/uncategorized/', { params }),
  // item-master column values (rule dropdowns)
  fieldValues:  (field)     => api.get('/transits/pick-zones/field-values/', { params: { field } }),
  // bulk classification (products-table column)
  classifyItems:(codes, branch) => api.post('/transits/pick-zones/classify-items/', { codes, branch: branch || null }),
  // rules
  listRules:    (params)    => api.get('/transits/pick-rules/', { params }),
  createRule:   (data)      => api.post('/transits/pick-rules/', data),
  updateRule:   (id, data)  => api.patch(`/transits/pick-rules/${id}/`, data),
  deleteRule:   (id)        => api.delete(`/transits/pick-rules/${id}/`),
  reorderRules: (ids)       => api.post('/transits/pick-rules/reorder/', { ordered_ids: ids }),
  // per-item overrides
  listOverrides:  (params)      => api.get('/transits/item-overrides/', { params }),
  createOverride: (data)        => api.post('/transits/item-overrides/', data),
  updateOverride: (id, data)    => api.patch(`/transits/item-overrides/${id}/`, data),
  deleteOverride: (id)          => api.delete(`/transits/item-overrides/${id}/`),
}

// ── A/P–A/R Reconciliation (سداد فواتير) — doc 23 ──────────────────────────────
export const reconciliationApi = {
  dashboard:      (params) => api.get('/finance/reconciliation/dashboard/', { params }),
  parties:        (params) => api.get('/finance/reconciliation/parties/', { params }),
  partyLedger:    (pc)     => api.get(`/finance/reconciliation/parties/${pc}/ledger/`),
  partyTimeline:  (pc)     => api.get(`/finance/reconciliation/parties/${pc}/timeline/`),
  invoices:       (params) => api.get('/finance/reconciliation/invoices/', { params }),
  payments:       (params) => api.get('/finance/reconciliation/payments/', { params }),
  candidates:     (params) => api.get('/finance/reconciliation/candidates/', { params }),
  exceptions:     (params) => api.get('/finance/reconciliation/exceptions/', { params }),
  // C15: bulk decision on exceptions — { ids, action: investigating|resolved|dismissed|open, note }
  decideExceptions: (data) => api.post('/finance/reconciliation/exceptions/decide/', data),
  runs:           (params) => api.get('/finance/reconciliation/runs/', { params }),
  workbench:      (params) => api.get('/finance/reconciliation/workbench/', { params }),
  approve:        (id, data) => api.post(`/finance/reconciliation/candidates/${id}/approve/`, data || {}),
  reject:         (id, data) => api.post(`/finance/reconciliation/candidates/${id}/reject/`, data || {}),
  bulkApprove:    (data)   => api.post('/finance/reconciliation/candidates/bulk-approve/', data || {}),
  candidateGroups: (params) => api.get('/finance/reconciliation/candidates/groups/', { params }),
  selectionAction: (data)  => api.post('/finance/reconciliation/candidates/selection-action/', data),
  bulkReject:     (data)   => api.post('/finance/reconciliation/candidates/bulk-reject/', data || {}),
  bulkWrite:      (data)   => api.post('/finance/reconciliation/allocations/bulk-write-softech/', data || {}),
  reverseSoftech: (id, note) => api.post(`/finance/reconciliation/allocations/${id}/reverse-softech/`, { note: note || '' }),
  supplierOptions: (params) => api.get('/finance/reconciliation/supplier-options/', { params }),
  invoiceLines:   (id)     => api.get(`/finance/reconciliation/invoices/${id}/lines/`),
  unpaid:         (params) => api.get('/finance/reconciliation/unpaid/', { params }),
  partial:        (params) => api.get('/finance/reconciliation/partial/', { params }),
  partialExport:  (params) => api.get('/finance/reconciliation/partial/export/', { params, responseType: 'blob' }),
  unpaidExport:   (params) => api.get('/finance/reconciliation/unpaid/export/', { params, responseType: 'blob' }),
  returnsChainsExport: (params) => api.get('/finance/reconciliation/returns-chains/export/', { params, responseType: 'blob' }),
  reviewExport:   (params) => api.get('/finance/reconciliation/review/export/', { params, responseType: 'blob' }),
  manualAllocate: (data)   => api.post('/finance/reconciliation/allocations/manual/', data),
  undoAllocation: (id)     => api.post(`/finance/reconciliation/allocations/${id}/undo/`),
  writeSoftech:   (id)     => api.post(`/finance/reconciliation/allocations/${id}/write-softech/`),
}


// ── بدل الروشتة / buy-back cases (doc 25 — Phase 0: read-only reconstruction) ──
// Every figure is computed server-side from the SOFTECH mirrors; the UI only displays
// and records link decisions (no SOFTECH writes, no money movement).
export const replacementApi = {
  list:            (params = {}) => api.get('/replacement/cases/', { params }),
  summary:         (params = {}) => api.get('/replacement/cases/summary/', { params }),
  get:             (id)          => api.get(`/replacement/cases/${id}/`),
  rebuild:         (id)          => api.post(`/replacement/cases/${id}/rebuild/`),
  decideLink:      (id, casedocId, data) => api.post(`/replacement/cases/${id}/links/${casedocId}/decide/`, data),
  decideException: (id, excId, data)     => api.post(`/replacement/cases/${id}/exceptions/${excId}/decide/`, data),
  exceptions:      (params = {}) => api.get('/replacement/exceptions/', { params }),
  runs:            ()            => api.get('/replacement/runs/'),

  // Phase 1 — live workflow. Every mutating call sends the case `version` (409 = stale screen).
  create:          (data)        => api.post('/replacement/cases/', data),
  patientSales:    (params)      => api.get('/replacement/cases/patient-sales/', { params }),
  patientBalance:  (params)      => api.get('/replacement/cases/patient-balance/', { params }),
  patientOrders:   (params)      => api.get('/replacement/cases/patient-orders/', { params }),
  fundOrder:       (data)        => api.post('/replacement/cases/fund-order/', data),
  unfundOrder:     (data)        => api.post('/replacement/cases/unfund-order/', data),
  setItems:        (id, data)    => api.post(`/replacement/cases/${id}/items/`, data),
  calculate:       (id, data)    => api.post(`/replacement/cases/${id}/calculate/`, data),
  submit:          (id, data)    => api.post(`/replacement/cases/${id}/submit/`, data),
  approve:         (id, data)    => api.post(`/replacement/cases/${id}/approve/`, data),
  reject:          (id, data)    => api.post(`/replacement/cases/${id}/reject/`, data),
  reopen:          (id, data)    => api.post(`/replacement/cases/${id}/reopen/`, data),
  cancel:          (id, data)    => api.post(`/replacement/cases/${id}/cancel/`, data),
  linkContract:    (id, data)    => api.post(`/replacement/cases/${id}/link-contract/`, data),
  linkPurchase:    (id, data)    => api.post(`/replacement/cases/${id}/link-purchase/`, data),      // native SOFTECH doc (parallel entry)
  linkProductSale: (id, data)    => api.post(`/replacement/cases/${id}/link-product-sale/`, data),
  preparePurchase: (id, data)    => api.post(`/replacement/cases/${id}/prepare-purchase/`, data),
  prepareContract: (id, data)    => api.post(`/replacement/cases/${id}/prepare-contract-sale/`, data),
  prepareProducts: (id, data)    => api.post(`/replacement/cases/${id}/prepare-product-sale/`, data),
  requestPayout:   (id, data)    => api.post(`/replacement/cases/${id}/payouts/`, data),
  cancelPayout:    (id, pid, data) => api.post(`/replacement/cases/${id}/payouts/${pid}/cancel/`, data),
  confirmPayout:   (id, pid, data) => api.post(`/replacement/cases/${id}/payouts/${pid}/confirm/`, data),
  requestReversal: (id, data)    => api.post(`/replacement/cases/${id}/reversals/`, data),
  actReversal:     (id, rid, verb, data) => api.post(`/replacement/cases/${id}/reversals/${rid}/${verb}/`, data),
  insurerRejection: (id, data)   => api.post(`/replacement/cases/${id}/insurer-rejection/`, data),
  postOperation:   (id, opId, data) => api.post(`/replacement/cases/${id}/operations/${opId}/post/`, data),
  rules:           ()            => api.get('/replacement/rules/'),
  grants:          ()            => api.get('/replacement/grants/'),
}

// ── Stock Transactions Audit (تدقيق حركات المخزون, doc 32) — every rule enforced server-side ──
// Usage-instructions slip (Project 5) — flag + RBAC enforced server-side (apps/usage_print/access.py)
export const usagePrintApi = {
  sheet:        (params)        => api.get('/usage-print/sheet/', { params }),
  line:         (id, data)      => api.post(`/usage-print/lines/${id}/`, data),
  print:        (id, layout)    => api.post(`/usage-print/sheets/${id}/print/`, { layout }),
  prescription: (id, file)      => {
    const fd = new FormData()
    fd.append('prescription_image', file)
    return api.post(`/usage-print/sheets/${id}/prescription/`, fd, { headers: { 'Content-Type': 'multipart/form-data' } })
  },
  settings:     ()              => api.get('/usage-print/settings/'),
  saveSettings: (data)          => api.put('/usage-print/settings/', data),
}

// Marketplace / delivery-app channels (doc 38) — flag + RBAC enforced server-side (apps/marketplace/access.py).
// Nothing here writes to SOFTECH; accepting an order only creates a POS draft.
export const marketplaceApi = {
  channels:      (params = {})  => api.get('/marketplace/channels/', { params }),
  createChannel: (data)         => api.post('/marketplace/channels/', data),
  updateChannel: (id, data)     => api.patch(`/marketplace/channels/${id}/`, data),
  pushStock:     (id)           => api.post(`/marketplace/channels/${id}/push-stock/`),
  stores:        (params = {})  => api.get('/marketplace/stores/', { params }),
  createStore:   (data)         => api.post('/marketplace/stores/', data),
  updateStore:   (id, data)     => api.patch(`/marketplace/stores/${id}/`, data),
  listings:      (params = {})  => api.get('/marketplace/listings/', { params }),
  createListing: (data)         => api.post('/marketplace/listings/', data),
  approve:       (id, data = {}) => api.post(`/marketplace/listings/${id}/approve/`, data),
  unapprove:     (id)           => api.post(`/marketplace/listings/${id}/unapprove/`),
  orders:        (params = {})  => api.get('/marketplace/orders/', { params }),
  order:         (id)           => api.get(`/marketplace/orders/${id}/`),
  manualOrder:   (data)         => api.post('/marketplace/orders/manual/', data),
  accept:        (id)           => api.post(`/marketplace/orders/${id}/accept/`),
  reject:        (id, reason)   => api.post(`/marketplace/orders/${id}/reject/`, { reason }),
  setStatus:     (id, to_status, note = '') => api.post(`/marketplace/orders/${id}/status/`, { to_status, note }),
  pushLog:       (params = {})  => api.get('/marketplace/push-log/', { params }),
  settlements:   (params = {})  => api.get('/marketplace/settlements/', { params }),
  settlement:    (id, params = {}) => api.get(`/marketplace/settlements/${id}/`, { params }),
  uploadSettlement: ({ channel, file, period_from, period_to, column_map }) => {
    const fd = new FormData()
    fd.append('channel', channel)
    fd.append('file', file)
    if (period_from) fd.append('period_from', period_from)
    if (period_to) fd.append('period_to', period_to)
    fd.append('column_map', JSON.stringify(column_map || {}))
    return api.post('/marketplace/settlements/', fd, { headers: { 'Content-Type': 'multipart/form-data' } })
  },
}

export const stockAuditApi = {
  me:           ()              => api.get('/stock-audit/me/'),
  summary:      (params = {})   => api.get('/stock-audit/summary/', { params }),
  findings:     (params = {})   => api.get('/stock-audit/findings/', { params }),
  finding:      (id)            => api.get(`/stock-audit/findings/${id}/`),
  review:       (id, data)      => api.post(`/stock-audit/findings/${id}/review/`, data),
  bulkReview:   (data)          => api.post('/stock-audit/findings/bulk-review/', data),
  makeTask:     (id)            => api.post(`/stock-audit/findings/${id}/task/`),      // C13 task + targeted count
  bulkTask:     (ids)           => api.post('/stock-audit/findings/bulk-task/', { ids }),
  exportFindings: (params = {}) => api.get('/stock-audit/findings/export/', { params, responseType: 'blob' }),
  byUser:       (params = {})   => api.get('/stock-audit/by-user/', { params }),
  rules:        ()              => api.get('/stock-audit/rules/'),
  updateRule:   (code, data)    => api.put(`/stock-audit/rules/${code}/`, data),
  setOverride:  (code, branch, data) => api.put(`/stock-audit/rules/${code}/overrides/${branch}/`, data),
  clearOverride:(code, branch)  => api.delete(`/stock-audit/rules/${code}/overrides/${branch}/`),
  access:       ()              => api.get('/stock-audit/access/'),
  grant:        (data)          => api.post('/stock-audit/access/', data),
  revoke:       (id, data = {}) => api.post(`/stock-audit/access/${id}/revoke/`, data),
  candidates:   (q)             => api.get('/stock-audit/access/candidates/', { params: { q } }),
  refresh:      ()              => api.post('/stock-audit/refresh/'),
  runs:         ()              => api.get('/stock-audit/runs/'),
  discountPolicy: (params = {}) => api.get('/stock-audit/discount-policy/', { params }),   // C07 unvalidated preview
}

// HR attendance (stage 1) — fingerprint machines → days. Every route is gated on the server by level
// (view / manage / admin); the page only hides controls. Display only: no pay, no deductions.
export const hrAttendanceApi = {
  me:             ()                => api.get('/hr-attendance/me/'),
  month:          (params = {})     => api.get('/hr-attendance/month/', { params }),
  exportMonth:    (params = {})     => api.get('/hr-attendance/month/export/', { params, responseType: 'blob' }),
  employees:      (params = {})     => api.get('/hr-attendance/employees/', { params }),
  employeeDays:   (id, params = {}) => api.get(`/hr-attendance/employees/${id}/days/`, { params }),
  issues:         ()                => api.get('/hr-attendance/issues/'),
  unknownIds:     ()                => api.get('/hr-attendance/unknown-ids/'),
  devices:        ()                => api.get('/hr-attendance/devices/'),
  editEmployee:   (id, data)        => api.patch(`/hr-attendance/employees/${id}/`, data),
  link:           (id, staff)       => api.post(`/hr-attendance/employees/${id}/link/`, { staff }),
  rejectLink:     (id, staff)       => api.post(`/hr-attendance/employees/${id}/reject-link/`, { staff }),
  unlink:         (id)              => api.post(`/hr-attendance/employees/${id}/unlink/`),
  hold:           (id, data)        => api.post(`/hr-attendance/employees/${id}/hold/`, data),
  genericLogin:   (staff)           => api.post('/hr-attendance/generic-login/', { staff }),
  notGenericLogin:(data)            => api.post('/hr-attendance/not-generic-login/', data),
  createEmployee: (code, data = {}) => api.post(`/hr-attendance/unknown-ids/${encodeURIComponent(code)}/create-employee/`, data),
  ignoreUnknown:  (code, reason)    => api.post(`/hr-attendance/unknown-ids/${encodeURIComponent(code)}/ignore/`, { reason }),
  unignoreUnknown:(code)            => api.post(`/hr-attendance/unknown-ids/${encodeURIComponent(code)}/unignore/`),
  confirmConflict:(code, data)     => api.post(`/hr-attendance/conflicts/${encodeURIComponent(code)}/confirm/`, data),
  collectNow:     ()                => api.post('/hr-attendance/collect-now/'),
  // Linked Gates trial (read-only copy of its punches): comparison, its file, and the machine mapping
  lgCompare:      (params = {})     => api.get('/hr-attendance/linkedgates/compare/', { params }),
  exportLgCompare:(params = {})     => api.get('/hr-attendance/linkedgates/compare/export/', { params, responseType: 'blob' }),
  lgDevices:      ()                => api.get('/hr-attendance/linkedgates/devices/'),
  mapLgDevice:    (lgId, deviceId)  => api.post(`/hr-attendance/linkedgates/devices/${lgId}/map/`, { device_id: deviceId }),
  agents:         ()                => api.get('/hr-attendance/agents/'),
  issueAgent:     (name)            => api.post('/hr-attendance/agents/issue/', { name }),
  revokeAgent:    (id)              => api.post(`/hr-attendance/agents/${id}/revoke/`),
  editDevice:     (id, data)        => api.patch(`/hr-attendance/devices/${id}/`, data),
  grants:         (params = {})     => api.get('/hr-attendance/grants/', { params }),
  grant:          (data)            => api.post('/hr-attendance/grants/', data),
  revokeGrant:    (id)              => api.post(`/hr-attendance/grants/${id}/revoke/`),
}

// PIC Analytics (doc 33) — every read takes the filter bar as query params (from, to, branch, …).
// Performance Stage 4 — follow / download one's own background export (any screen; useExportJob)
export const exportJobsApi = {
  // start a whitelisted export as a job: its own path (e.g. '/stock-audit/findings/export/') + jobs/
  start:  (path, params, body) => api.post(`${path}jobs/`, body ?? null, { params }),
  status: (id) => api.get(`/export-jobs/${id}/`),
  file:   (id) => api.get(`/export-jobs/${id}/download/`, { responseType: 'blob' }),
}

export const picAnalyticsApi = {
  access:     ()                => api.get('/pic-analytics/access/'),
  options:    (params = {})     => api.get('/pic-analytics/options/', { params }),
  overview:   (params = {})     => api.get('/pic-analytics/overview/', { params }),
  pics:       (params = {})     => api.get('/pic-analytics/pics/', { params }),
  groups:     (kind, params = {}) => api.get(`/pic-analytics/groups/${kind}/`, { params }),
  retention:  (params = {})     => api.get('/pic-analytics/retention/', { params }),
  overdue:    (params = {})     => api.get('/pic-analytics/retention/overdue/', { params }),
  // background export (a 12-month file outlives nginx's 60 s): start → poll → download
  startExport: (params = {})    => api.post('/pic-analytics/export/jobs/', null, { params }),
  exportJob:   (id)             => api.get(`/pic-analytics/export/jobs/${id}/`),
  exportJobFile: (id)           => api.get(`/pic-analytics/export/jobs/${id}/download/`, { responseType: 'blob' }),
  callCenter: (params = {})     => api.get('/pic-analytics/calls/center/', { params }),
  missed:     (params = {})     => api.get('/pic-analytics/calls/missed/', { params }),
  missedRows: (params = {})     => api.get('/pic-analytics/calls/missed/rows/', { params }),
  unanswered: (params = {})     => api.get('/pic-analytics/calls/unanswered/', { params }),
  missedDial: (callId)          => api.post(`/pic-analytics/calls/missed/${callId}/dial/`),
  missedCallback: (callId, data) => api.post(`/pic-analytics/calls/missed/${callId}/callback/`, data),
  numbers:    (params = {})     => api.get('/pic-analytics/numbers/', { params }),
  conversions: (params = {})    => api.get('/pic-analytics/numbers/conversions/', { params }),
  numberDial: (numberId)        => api.post(`/pic-analytics/numbers/${numberId}/dial/`),
  labelNumber: (data)           => api.post('/pic-analytics/numbers/label/', data),
  labels:     (params = {})     => api.get('/pic-analytics/numbers/labels/', { params }),
  unlabel:    (labelId)         => api.post(`/pic-analytics/numbers/labels/${labelId}/delete/`),
  grants:     ()                => api.get('/pic-analytics/grants/'),
  grant:      (data)            => api.post('/pic-analytics/grants/', data),
  revoke:     (id, data = {})   => api.post(`/pic-analytics/grants/${id}/revoke/`, data),
  candidates: (q)               => api.get('/pic-analytics/grants/candidates/', { params: { q } }),
  exclusions: ()                => api.get('/pic-analytics/exclusions/'),
  exclude:    (data)            => api.post('/pic-analytics/exclusions/', data),
  include:    (id, data = {})   => api.post(`/pic-analytics/exclusions/${id}/remove/`, data),
  exclusionSuggestions: (params = {}) => api.get('/pic-analytics/exclusions/suggestions/', { params }),
}

// Tax Invoicing (doc 36): ETA e-invoices for finalized insurance claims, e-receipts for branch sales.
// The server decides everything; `options` on the import steps is the explicit column mapping.
const _taxWorkbook = (url, file, fields = {}) => {
  const fd = new FormData()
  fd.append('file', file)
  Object.entries(fields).forEach(([k, v]) => {
    if (v !== undefined && v !== null) fd.append(k, typeof v === 'string' ? v : JSON.stringify(v))
  })
  return api.post(url, fd, { headers: { 'Content-Type': 'multipart/form-data' } })
}

export const taxInvoicingApi = {
  me:              ()             => api.get('/tax-invoicing/me/'),
  // Claims
  claims:          (params = {})  => api.get('/tax-invoicing/claims/', { params }),
  openInvoice:     (claimId)      => api.post(`/tax-invoicing/claims/${claimId}/invoice/`),
  claimFiscalStatus: (claimId)    => api.get(`/insurance/claims/${claimId}/fiscal-status/`),
  // Documents
  documents:       (params = {})  => api.get('/tax-invoicing/documents/', { params }),
  document:        (id, params = {}) => api.get(`/tax-invoicing/documents/${id}/`, { params }),
  print:           (id)           => api.get(`/tax-invoicing/documents/${id}/print/`),
  revalidate:      (id)           => api.post(`/tax-invoicing/documents/${id}/revalidate/`),
  refreshSource:   (id, reason)   => api.post(`/tax-invoicing/documents/${id}/refresh-source/`, { reason }),
  presentation:    (id, mode)     => api.post(`/tax-invoicing/documents/${id}/presentation/`, { mode }),
  approve:         (id)           => api.post(`/tax-invoicing/documents/${id}/approve/`),
  reopen:          (id, reason)   => api.post(`/tax-invoicing/documents/${id}/reopen/`, { reason }),
  preview:         (id)           => api.post(`/tax-invoicing/documents/${id}/preview/`),
  submit:          (id, confirm)  => api.post(`/tax-invoicing/documents/${id}/submit/`, { dry_run: false, confirm }),
  reconcile:       (id)           => api.post(`/tax-invoicing/documents/${id}/reconcile/`),
  createNote:      (id, data)     => api.post(`/tax-invoicing/documents/${id}/notes/`, data),
  requestReview:   (id, lineId, data) => api.post(`/tax-invoicing/documents/${id}/lines/${lineId}/review/`, data),
  decideReview:    (reviewId, data) => api.post(`/tax-invoicing/reviews/${reviewId}/decide/`, data),
  // Exceptions and items
  exceptions:      ()             => api.get('/tax-invoicing/exceptions/'),
  items:           (params = {})  => api.get('/tax-invoicing/items/', { params }),
  createItem:      (data)         => api.post('/tax-invoicing/items/', data),
  updateItem:      (id, data)     => api.patch(`/tax-invoicing/items/${id}/`, data),
  confirmVat:      (data)         => api.post('/tax-invoicing/items/confirm-vat/', data),
  importInspect:   (file, headerRow) => _taxWorkbook('/tax-invoicing/items/import/inspect/', file, { header_row: String(headerRow) }),
  importPreview:   (file, options) => _taxWorkbook('/tax-invoicing/items/import/preview/', file, { options }),
  importApply:     (file, options, previewHash) => _taxWorkbook('/tax-invoicing/items/import/apply/', file, { options, preview_hash: previewHash }),
  // Settings
  bases:           ()             => api.get('/tax-invoicing/bases/'),
  basisOptions:    ()             => api.get('/tax-invoicing/bases/options/'),
  createBasis:     (data)         => api.post('/tax-invoicing/bases/', data),
  deactivateBasis: (id, reason)   => api.post(`/tax-invoicing/bases/${id}/deactivate/`, { reason }),
  issuer:          ()             => api.get('/tax-invoicing/issuer/'),
  updateIssuer:    (data)         => api.patch('/tax-invoicing/issuer/', data),
  buyers:          ()             => api.get('/tax-invoicing/buyers/'),
  saveBuyer:       (data)         => api.post('/tax-invoicing/buyers/', data),
  signingStatus:   ()             => api.get('/tax-invoicing/signing/status/'),
  signingSmokeTest: ()            => api.post('/tax-invoicing/signing/smoke-test/'),
  // E-receipts
  etaStatus:       ()             => api.get('/tax-invoicing/eta/status/'),
  etaCheckLogin:   ()             => api.post('/tax-invoicing/eta/check-login/'),
  codes:           (params = {})  => api.get('/tax-invoicing/codes/', { params }),
  codeCandidates:  (params = {})  => api.get('/tax-invoicing/codes/candidates/', { params }),
  codesPrepare:    (data)         => api.post('/tax-invoicing/codes/prepare/', data),
  codeGpc:         (params = {})  => api.get('/tax-invoicing/codes/gpc/', { params }),
  historyProgress: ()             => api.get('/tax-invoicing/history/progress/'),
  historyRefresh:  (data)         => api.post('/tax-invoicing/history/refresh/', data),
  historyDocuments: (params)      => api.get('/tax-invoicing/history/documents/', { params }),
  historyReceipts: (params)       => api.get('/tax-invoicing/history/receipts/', { params }),
  historyDocument: (id)           => api.get(`/tax-invoicing/history/documents/${id}/`),
  historyReceipt:  (id)           => api.get(`/tax-invoicing/history/receipts/${id}/`),
  historyDocumentPdf: (id)        => api.get(`/tax-invoicing/history/documents/${id}/pdf/`, { responseType: 'blob' }),
  historyExport:   (kind, params) => api.get(`/tax-invoicing/history/${kind}/export/`, { params, responseType: 'blob' }),
  reconSummary:    (params)       => api.get('/tax-invoicing/history/recon/', { params }),
  reconLines:      (params)       => api.get('/tax-invoicing/history/recon/lines/', { params }),
  reconExport:     (params)       => api.get('/tax-invoicing/history/recon/export/', { params, responseType: 'blob' }),
  reconRefresh:    (data)         => api.post('/tax-invoicing/history/recon/refresh/', data),
  reconUncoded:    (params)       => api.get('/tax-invoicing/history/recon/uncoded/', { params }),
  reconUncodedExport: (params)    => api.get('/tax-invoicing/history/recon/uncoded/export/', { params, responseType: 'blob' }),
  codesAddFromCatalog: ()        => api.post('/tax-invoicing/codes/add-from-catalog/', {}),
  // Production coding queue (batch S1): the owner decides per item "code" or "keep out"
  codingQueue:     (params = {})  => api.get('/tax-invoicing/codes/queue/', { params }),
  codingDecide:    (data)         => api.post('/tax-invoicing/codes/queue/decide/', data),
  codingReopen:    (data)         => api.post('/tax-invoicing/codes/queue/reopen/', data),
  codingSetBrick:  (data)         => api.post('/tax-invoicing/codes/queue/brick/', data),
  codingSuggest:   (data)         => api.post('/tax-invoicing/codes/queue/suggest/', data),
  // Production code requests (batch S4): prepared from decisions, sent only through the server's gates
  codingPrepare:   (data)         => api.post('/tax-invoicing/codes/queue/prepare/', data),
  codingGs1:       (data)         => api.post('/tax-invoicing/codes/queue/gs1/', data),
  codingProduction: ()            => api.get('/tax-invoicing/codes/production/'),
  etaHolds:        (params = {})  => api.get('/tax-invoicing/codes/eta-holds/', { params }),
  egsSheet:        ()             => api.get('/tax-invoicing/codes/sheet/'),
  egsSheetBuild:   (data = {})    => api.post('/tax-invoicing/codes/sheet/build/', data),
  egsSheetDownload: (number, kind) => api.get(`/tax-invoicing/codes/sheet/${number}/download/`, { params: { kind }, responseType: 'blob' }),
  egsAgent:        ()             => api.get('/tax-invoicing/codes/sheet/agent/'),
  egsAgentFetch:   ()             => api.post('/tax-invoicing/codes/sheet/agent/fetch/'),
  egsAgentWrite:   (data = {})    => api.post('/tax-invoicing/codes/sheet/agent/write/', data),
  egsAgentImport:  (data)         => api.post('/tax-invoicing/codes/sheet/agent/import/', data),
  codesSend:       (data)         => api.post('/tax-invoicing/codes/send/', data),
  codesRefresh:    (data)         => api.post('/tax-invoicing/codes/refresh/', data),
  codesCheck:      (data)         => api.post('/tax-invoicing/codes/check/', data),
  codeUpdate:      (id, data)     => api.patch(`/tax-invoicing/codes/${id}/`, data),
  codeCancel:      (id, reason)   => api.post(`/tax-invoicing/codes/${id}/cancel/`, { reason }),
  receipts:        (params = {})  => api.get('/tax-invoicing/receipts/', { params }),
  receiptsSummary: ()             => api.get('/tax-invoicing/receipts/summary/'),
  receipt:         (id)           => api.get(`/tax-invoicing/receipts/${id}/`),
  importReceipts:  (data)         => api.post('/tax-invoicing/receipts/import/', data),
  issueReceipts:   (branch)       => api.post(`/tax-invoicing/receipts/branch/${encodeURIComponent(branch)}/issue/`),
  previewReceipts: (branch)       => api.post(`/tax-invoicing/receipts/branch/${encodeURIComponent(branch)}/submit/`, { dry_run: true }),
  submitReceipts:  (branch, confirm) => api.post(`/tax-invoicing/receipts/branch/${encodeURIComponent(branch)}/submit/`, { dry_run: false, confirm }),
  reconcileReceipts: (branch)     => api.post(`/tax-invoicing/receipts/branch/${encodeURIComponent(branch)}/reconcile/`),
  receiptConfigs:  ()             => api.get('/tax-invoicing/receipts/configs/'),
  chainLookup:     (branch)       => api.post(`/tax-invoicing/receipts/branch/${encodeURIComponent(branch)}/chain/lookup/`),
  startChain:      (branch, data) => api.post(`/tax-invoicing/receipts/branch/${encodeURIComponent(branch)}/chain/start/`, data),
  undoChainStart:  (branch, reason) => api.post(`/tax-invoicing/receipts/branch/${encodeURIComponent(branch)}/chain/undo/`, { reason }),
  endTestMapping:  (branch, reason) => api.post(`/tax-invoicing/receipts/branch/${encodeURIComponent(branch)}/test/end/`, { reason }),
  setSendFrom:     (branch, data) => api.post(`/tax-invoicing/receipts/branch/${encodeURIComponent(branch)}/send-from/`, data),
  saveReceiptConfig: (data)       => api.post('/tax-invoicing/receipts/configs/', data),
  channelRules:    ()             => api.get('/tax-invoicing/receipts/channels/'),
  channelsSeen:    ()             => api.get('/tax-invoicing/receipts/channels/seen/'),
  saveChannelRule: (data)         => api.post('/tax-invoicing/receipts/channels/', data),
}

// Contract (تعاقد) fast-entry assist — read-only PG history (POS Speed Wave §5). `customer` = the
// contract account's personcode (SoftechSalesOrder.cust_branch_code).
export const posApi = {
  contractAssist: {
    config:        (customer) => api.get('/pos-orders/contract-assist/config/', { params: { customer } }).then(r => r.data),
    patients:      (customer, q) => api.get('/pos-orders/contract-assist/patients/', { params: { customer, q } }).then(r => r.data.results || []),
    history:       (customer, patient, branch) => api.get('/pos-orders/contract-assist/history/', { params: { customer, patient, branch: branch || undefined } }).then(r => r.data.results || []),
    fieldValues:   (customer, column, q) => api.get('/pos-orders/contract-assist/field-values/', { params: { customer, column, q } }).then(r => r.data.results || []),
    approvalCheck: (customer, value) => api.get('/pos-orders/contract-assist/approval-check/', { params: { customer, value } }).then(r => r.data),
  },
}

// C22 / P-48 — rider payout ledger (/delivery/analytics → 💵 أجور الطيارين). Internal record: no money moves.
export const riderPayoutsApi = {
  rule:        ()            => api.get('/delivery/payouts/rule/'),
  rides:       (params)      => api.get('/delivery/payouts/rides/', { params }),
  recordRide:  (data)        => api.post('/delivery/payouts/rides/', data),
  voidRide:    (id, reason)  => api.post(`/delivery/payouts/rides/${id}/void/`, { reason }),
  periods:     (params)      => api.get('/delivery/payouts/periods/', { params }),
  period:      (id)          => api.get(`/delivery/payouts/periods/${id}/`),
  finalize:    (id, reason)  => api.post(`/delivery/payouts/periods/${id}/finalize/`, { reason }),
  unlock:      (id, reason)  => api.post(`/delivery/payouts/periods/${id}/unlock/`, { reason }),
  addAdjustment:    (id, data)    => api.post(`/delivery/payouts/periods/${id}/adjustments/`, data),
  removeAdjustment: (id, reason)  => api.post(`/delivery/payouts/adjustments/${id}/remove/`, { reason }),
  build:       (data)        => api.post('/delivery/payouts/build/', data),
}

// ── Owner BI (/api/bi/) — company-level actuals, official figures, top-ups ───────────────────────
export const biApi = {
  access:        ()              => api.get('/bi/access/'),
  grants:        ()              => api.get('/bi/grants/'),
  grant:         (data)          => api.post('/bi/grants/', data),          // { staff_id, note }
  revoke:        (id)            => api.post(`/bi/grants/${id}/revoke/`),
  lines:         ()              => api.get('/bi/lines/'),
  actuals:       (params)        => api.get('/bi/actuals/', { params }),    // { year, view, branch }
  exportActuals: (params)        => api.get('/bi/actuals/export/', { params, responseType: 'blob' }),
  losses:        (params)        => api.get('/bi/losses/', { params }),     // { year, branch } stock losses under gross profit
  official:      (params)        => api.get('/bi/official/', { params }),   // { year, period }
  saveOfficial:  (year, data)    => api.put('/bi/official/', data, { params: { year } }), // { period, figures, note }
  officialTemplate: (years)      => api.get('/bi/official/template/', { params: { years }, responseType: 'blob' }),
  uploadOfficial: (file)         => { const f = new FormData(); f.append('file', file); return api.post('/bi/official/upload/', f) },
  officialBalance: (params)      => api.get('/bi/official/balance/', { params }),
  topups:        ()              => api.get('/bi/topups/'),
  addTopup:      (data)          => api.post('/bi/topups/', data),
  patchTopup:    (id, data)      => api.patch(`/bi/topups/${id}/`, data),
  deleteTopup:   (id)            => api.delete(`/bi/topups/${id}/`),
  branchHistory: ()              => api.get('/bi/branch-history/'),
  patchBranch:   (id, data)      => api.patch(`/bi/branch-history/${id}/`, data),
  recon:         (params)        => api.get('/bi/recon/', { params }),
  saveReconNote: (year, code, data) => api.put(`/bi/recon/${year}/${code}/note/`, data), // { explanation }
  backfill:      ()              => api.get('/bi/backfill/'),
  // S2 — debt & cash
  facilities:    ()              => api.get('/bi/facilities/'),
  facility:      (id, params)    => api.get(`/bi/facilities/${id}/`, { params }),   // { year } = that year's months, all of them
  addFacility:   (data)          => api.post('/bi/facilities/', data),
  patchFacility: (id, data)      => api.patch(`/bi/facilities/${id}/`, data),
  addFacilityRate: (id, data)    => api.post(`/bi/facilities/${id}/rates/`, data),   // { effective_from, reference_rate, note }
  deleteFacilityRate: (id, rid)  => api.delete(`/bi/facilities/${id}/rates/${rid}/`),
  saveFacilityMonth: (id, y, m, data) => api.put(`/bi/facilities/${id}/months/${y}/${m}/`, data), // the whole row
  facilityTemplate: (year)       => api.get('/bi/facility-months/template/', { params: { year }, responseType: 'blob' }),
  uploadFacilityMonths: (file)   => { const f = new FormData(); f.append('file', file); return api.post('/bi/facility-months/upload/', f) },
  loanOutflows:  ()              => api.get('/bi/loan-outflows/'),
  convertLoanOutflow: (id, facility_id) => api.post(`/bi/loan-outflows/${id}/convert/`, { facility_id }),
  cash:          (year)          => api.get('/bi/cash/', { params: { year } }),
  saveCash:      (y, m, field, amount) => api.put(`/bi/cash/${y}/${m}/${field}/`, { amount }),
  clearCash:     (y, m, field)   => api.delete(`/bi/cash/${y}/${m}/${field}/`),
  ratios:        (year)          => api.get('/bi/ratios/', { params: { year } }),
  exportDebtCash: (year)         => api.get('/bi/debt-cash/export/', { params: { year }, responseType: 'blob' }),
  // S3a — plans
  planMeta:      ()              => api.get('/bi/plan-meta/'),
  plans:         ()              => api.get('/bi/plans/'),
  plan:          (id)            => api.get(`/bi/plans/${id}/`),
  createPlan:    (data)          => api.post('/bi/plans/', data),
  patchPlan:     (id, data)      => api.patch(`/bi/plans/${id}/`, data),
  deletePlan:    (id)            => api.delete(`/bi/plans/${id}/`),
  saveAssumption: (id, data)     => api.put(`/bi/plans/${id}/assumptions/`, data),
  deleteAssumption: (id, aid)    => api.delete(`/bi/plans/${id}/assumptions/${aid}/`),
  saveEvent:     (id, data, eid) => (eid ? api.patch(`/bi/plans/${id}/events/${eid}/`, data) : api.post(`/bi/plans/${id}/events/`, data)),
  deleteEvent:   (id, eid)       => api.delete(`/bi/plans/${id}/events/${eid}/`),
  saveOpening:   (id, code, amount) => api.put(`/bi/plans/${id}/opening/${code}/`, { amount }),
  runPlan:       (id)            => api.post(`/bi/plans/${id}/run/`, {}),
  planResults:   (id)            => api.get(`/bi/plans/${id}/results/`),
  revisePlan:    (id)            => api.post(`/bi/plans/${id}/revise/`, {}),
  approvePlan:   (id)            => api.post(`/bi/plans/${id}/approve/`, {}),
  lockPlan:      (id)            => api.post(`/bi/plans/${id}/lock/`, {}),
  // S3b — shifts and stress tests
  planShifts:    (id)            => api.get(`/bi/plans/${id}/shifts/`),
  savePlanShifts: (id, body)     => api.put(`/bi/plans/${id}/shifts/`, body),
  planStressScenarios: (id)      => api.get(`/bi/plans/${id}/stress/scenarios/`),
  planStressSweep: (id, metric)  => api.get(`/bi/plans/${id}/stress/sweep/`, { params: { metric } }),
  planStressGrid: (id, x, y, metric) => api.get(`/bi/plans/${id}/stress/grid/`, { params: { x, y, metric } }),
}
