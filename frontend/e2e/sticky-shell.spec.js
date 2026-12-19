// The selection bar and the page headers stay in view while a long page scrolls. `position: sticky`
// binds to the nearest ancestor whose overflow is not `visible`, so an `overflow-auto` in the shell
// or an `overflow-hidden` card around the bar switches it off without any error. jsdom has no layout;
// only a browser can show this.
//
// Every API call is answered here, so the spec needs no seeded rows and no stored login.
import { test, expect } from '@playwright/test'

test.use({ viewport: { width: 1280, height: 700 } })

const USER = {
  id: 1, username: 'mock_admin', full_name: 'مستخدم تجريبى', role: 'admin', is_staff: true,
  branch_id: 1, branch_name: 'فرع تجريبى',
}
const row = id => ({
  id, request_number: `TR-TEST-${id}`, order_id: id, status: 'pending', priority: 'normal',
  contact_name: `عميل وهمى ${id}`, contact_phone: `0100000${1000 + id}`, item_name: `صنف وهمى ${id}`,
  branch_name: 'فرع تجريبى', requesting_branch_name: 'فرع أ', supplying_branch_name: 'فرع ب',
  lines: [], items_count: 1, created_at: '2026-12-01T10:00:00Z',
})
const list = (n, extra = {}) => ({
  count: n, next: null, previous: null, results: Array.from({ length: n }, (_, i) => ({ ...row(i + 1), ...extra })),
})
const ANSWERS = {
  '/api/auth/me/': USER,
  '/api/users/my-permissions/': { role: 'admin', permissions: {}, seeded: [] },
  '/api/help/': { modules: [], screens: [] },
  '/api/branches/': [],
  '/api/reservations/': list(60),
  '/api/transfers/': list(60),
  '/api/pos-orders/live-check-gaps/': list(60, { status: 'open' }),
}

test.beforeEach(async ({ page }) => {
  await page.routeWebSocket(/\/ws\//, () => {})
  await page.route(url => url.pathname.startsWith('/api/'), route =>
    route.fulfill({ json: ANSWERS[new URL(route.request().url()).pathname] ?? list(0) }))
})

/** Scroll the window so that `fraction` of the way down the page is in view. */
async function scrollPage(page, fraction) {
  const y = await page.evaluate(f => {
    const top = Math.round((document.documentElement.scrollHeight - window.innerHeight) * f)
    window.scrollTo({ top, behavior: 'instant' })
    return window.scrollY
  }, fraction)
  expect(y).toBeGreaterThan(300)     // a page that does not scroll would prove nothing
}
const edges = locator => locator.evaluate(el => {
  const { top, bottom } = el.getBoundingClientRect()
  return { top, bottom }
})

test('the selection bar stays at the bottom of the window in the middle of a long list', async ({ page }) => {
  await page.goto('/reservations/list')
  await page.locator('tbody input[type=checkbox]').first().check()
  const bar = page.getByTestId('reservations-bulk-bar')
  await expect(bar).toBeVisible()

  await scrollPage(page, 0.5)
  const { top, bottom } = await edges(bar)
  expect(top).toBeGreaterThan(0)
  expect(Math.abs(bottom - 700)).toBeLessThanOrEqual(1)
})

test('the page header stays at the top of the window, above the rows', async ({ page }) => {
  await page.goto('/transfers')
  await expect(page.getByText('TR-TEST-1', { exact: true })).toBeVisible()
  const header = page.locator('.sticky', { has: page.getByRole('heading', { name: 'طلبات التحويل' }) })

  await scrollPage(page, 0.5)
  expect((await edges(header)).top).toBe(0)

  // the rows, and the column titles with their own z-index, pass behind it
  await page.locator('main thead').evaluate(el =>
    window.scrollTo({ top: window.scrollY + el.getBoundingClientRect().top - 100, behavior: 'instant' }))
  expect((await edges(page.locator('main thead'))).top).toBeLessThan((await edges(header)).bottom)
  const covered = await header.evaluate(el => {
    const { left, width, height } = el.getBoundingClientRect()
    return [0.1, 0.4, 0.6, 0.9].every(f => el.contains(document.elementFromPoint(left + width / 2, height * f)))
  })
  expect(covered).toBe(true)
})

test('a bar inside a rounded card sticks too', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 420 })   // the card is taller than the window
  await page.goto('/pos/exceptions')
  const card = page.locator('[data-tour="pos-exceptions-unchecked"]')
  await card.locator('tbody input[type=checkbox]').first().check()
  const bar = page.getByTestId('live-gaps-bulk-bar')
  await expect(bar).toBeVisible()

  // the card starts in the window and ends below it
  await card.evaluate(el => window.scrollTo({ top: window.scrollY + el.getBoundingClientRect().top - 200, behavior: 'instant' }))
  expect((await edges(card)).bottom).toBeGreaterThan(420)
  expect(Math.abs((await edges(bar)).bottom - 420)).toBeLessThanOrEqual(1)
})

// The shell no longer scrolls sideways for a page, so a page wider than its column would widen the window.
test('wide screens keep their own scroll box: the window never scrolls sideways', async ({ page }) => {
  for (const path of ['/reservations', '/reservations/list', '/transfers', '/invoices', '/purchasing', '/pos']) {
    await page.goto(path)
    await expect(page.locator('main > div:last-child > *').first()).toBeVisible()
    await page.waitForLoadState('networkidle')
    expect(await page.evaluate(() => document.documentElement.scrollWidth), path).toBeLessThanOrEqual(1280)
  }
})
