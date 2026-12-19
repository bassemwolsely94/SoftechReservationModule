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
  contact_name: `عميل وهمى ${id}`, customer_name: `عميل وهمى ${id}`, contact_phone: `0100000${1000 + id}`, item_name: `صنف وهمى ${id}`,
  branch_name: 'فرع تجريبى', requesting_branch_name: 'فرع أ', supplying_branch_name: 'فرع ب',
  lines: [], items_count: 1, created_at: '2026-12-01T10:00:00Z',
})
const list = (n, extra = {}) => ({
  count: n, next: null, previous: null, results: Array.from({ length: n }, (_, i) => ({ ...row(i + 1), ...extra })),
})
const LONG = 'اسم وهمى طويل جدا للتجربة فقط مع تركيز خمسمائة مجم وعبوة ستين قرص ممتد المفعول مغلف'
const ANSWERS = {
  '/api/auth/me/': USER,
  '/api/users/my-permissions/': { role: 'admin', permissions: {}, seeded: [] },
  '/api/help/': { modules: [], screens: [] },
  '/api/branches/': [],
  '/api/reservations/': list(60),
  '/api/transfers/': list(60),
  '/api/pos-orders/live-check-gaps/': list(60, { status: 'open' }),
  '/api/transits/': list(60),
  '/api/invoices/invoices/': list(60, { supplier_name: LONG, invoice_number: 'INV-TEST-0000000000001', vendor_name: LONG }),
  '/api/purchasing/runs/latest/': { id: 1, status: 'success', finished_at: '2026-12-01T10:00:00Z', calc_date: '2026-12-01' },
  '/api/purchasing/aggregated/': list(60, { item_name: LONG, item_code: 'T0000001', abc_class: 'A', total_monthly_avg: 12345.6, total_monthly_value: 98765432 }),
  '/api/approvals/requests/pending/': list(60),
  '/api/pos-orders/missed-sales/': list(60, { status: 'new' }),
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

  // column titles that reach the bottom of a short window go behind the bar, not over it
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }))
  const titles = page.locator('main thead')
  await page.setViewportSize({ width: 1280, height: Math.round((await edges(titles)).bottom) })
  expect((await edges(titles)).bottom).toBeGreaterThan((await edges(bar)).top + 5)
  expect(await bar.evaluate(el => {
    const { left, width, top: y, height } = el.getBoundingClientRect()
    return [0.2, 0.5, 0.8].every(f => el.contains(document.elementFromPoint(left + width / 2, y + height * f)))
  })).toBe(true)
})

test('a short page header stays at the top of the window, above the rows', async ({ page }) => {
  await page.goto('/transits')
  const header = page.locator('.sticky-page-header')
  const titles = page.locator('main thead')
  await expect(titles).toBeVisible()

  await scrollPage(page, 0.5)
  expect((await edges(header)).top).toBe(0)

  // the rows, and the column titles with their own z-index, pass behind it
  await titles.evaluate(el => window.scrollTo({ top: window.scrollY + el.getBoundingClientRect().top - 20, behavior: 'instant' }))
  expect((await edges(titles)).top).toBeLessThan((await edges(header)).bottom)
  const covered = await header.evaluate(el => {
    const { left, width, height } = el.getBoundingClientRect()
    return [0.1, 0.4, 0.6, 0.9].every(f => el.contains(document.elementFromPoint(left + width / 2, height * f)))
  })
  expect(covered).toBe(true)
})

test('a page header never keeps the rows out of sight: tall ones and small windows let it scroll away', async ({ page }) => {
  await page.goto('/transfers')               // 260 px: title, status tabs and filters
  await expect(page.getByText('TR-TEST-1', { exact: true })).toBeVisible()
  await scrollPage(page, 0.5)
  await expect(page.getByRole('heading', { name: 'طلبات التحويل' })).not.toBeInViewport()

  await page.goto('/transits')
  const header = page.locator('.sticky-page-header')
  await expect(page.locator('main thead')).toBeVisible()
  for (const [width, height, sticks] of [[1280, 700, true], [1280, 560, false], [900, 700, false]]) {
    await page.setViewportSize({ width, height })
    await scrollPage(page, 0.5)
    if (sticks) await expect(header).toBeInViewport()
    else await expect(header).not.toBeInViewport()
  }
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
for (const [path, shown] of [
  ['/reservations', page => page.getByText('عميل وهمى 1', { exact: true })],
  ['/reservations/list', page => page.locator('tbody input[type=checkbox]')],
  ['/transfers', page => page.getByText('TR-TEST-1', { exact: true })],
  ['/invoices', page => page.getByText(LONG)],
  ['/purchasing', page => page.locator('tbody').getByText(LONG)],
  ['/pos', page => page.locator('#pos-item-search input')],
]) {
  test(`${path} keeps its own scroll box: the window never scrolls sideways`, async ({ page }) => {
    await page.goto(path)
    await expect(shown(page).first()).toBeVisible()
    await expect(page.getByText('حدث خطأ أثناء عرض هذه الصفحة')).toHaveCount(0)     // the error screen is always narrow
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1280)
  })
}

/** Press a key `times` times; list the presses after which the active row is not fully in view. */
async function hiddenRowsAfter(page, key, times) {
  const hidden = []
  for (let i = 1; i <= times; i++) {
    await page.keyboard.press(key)
    const seen = await page.evaluate(() => {
      const row = document.querySelector('[data-kb-active]')
      const { top, bottom, left, width } = row.getBoundingClientRect()
      return [top + 2, (top + bottom) / 2, bottom - 2].every(y => row.contains(document.elementFromPoint(left + width / 2, y)))
    })
    if (!seen) hidden.push(i)
  }
  return hidden
}

// Enter acts on the active row, so the arrows must never leave it behind a bar or a header.
test('arrow keys keep the active row clear of the bar on a page that scrolls', async ({ page }) => {
  await page.goto('/approvals')
  const grid = page.getByTestId('approvals-grid')
  await grid.locator('tbody input[type=checkbox]').first().check()
  await expect(page.getByTestId('approvals-bulk-bar')).toBeVisible()
  await grid.focus()

  expect(await hiddenRowsAfter(page, 'ArrowDown', 40)).toEqual([])
  expect(await page.evaluate(() => window.scrollY)).toBeGreaterThan(300)
  expect(await hiddenRowsAfter(page, 'ArrowUp', 39)).toEqual([])
})

test('arrow keys keep the active row clear of the column titles and the bar in a grid with its own scroll box', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 560 })
  await page.goto('/missed-sales')
  const box = page.locator('[data-tour="missed-sales-table"]')
  await box.locator('tbody input[type=checkbox]').first().check()
  await expect(page.getByTestId('missed-sales-bulk-bar')).toBeVisible()
  await box.focus()

  expect(await hiddenRowsAfter(page, 'ArrowDown', 40)).toEqual([])
  expect(await box.evaluate(el => el.scrollTop)).toBeGreaterThan(300)
  expect(await hiddenRowsAfter(page, 'ArrowUp', 39)).toEqual([])
})

test('the top bar is one row from 1024 px up and never cuts the name of the business', async ({ page }) => {
  await page.route('**/api/auth/me/', route => route.fulfill({ json: { ...USER, full_name: LONG, branch_name: LONG } }))
  await page.goto('/reservations/list')
  await expect(page.locator('tbody input[type=checkbox]').first()).toBeVisible()
  const bar = page.locator('main > header')
  await expect(bar.locator('.btn-secondary')).toHaveCount(4)     // a user with every bell
  for (const width of [1024, 1280, 1366, 1920]) {
    await page.setViewportSize({ width, height: 700 })
    const found = await bar.evaluate(el => {
      const name = [...el.querySelectorAll('span')].find(s => s.textContent === 'صيدليات الرزيقي')
      const [text, box] = [name, name.parentElement].map(e => e.getBoundingClientRect())
      const dropped = text.top >= box.bottom
      return { height: el.offsetHeight, cut: !dropped && (text.left < box.left || text.right > box.right), page: document.documentElement.scrollWidth }
    })
    expect(found, `at ${width}`).toMatchObject({ cut: false, page: width })
    expect(found.height, `at ${width}`).toBeLessThan(70)
  }
})
