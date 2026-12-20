import { test, expect } from '@playwright/test'
const button = (p, name) => p.getByRole('button', { name, exact: true })
const snap = async (p, name) => {
  await p.evaluate(() => document.fonts.ready)
  await p.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }))
  if (await p.locator('.leaflet-container').count()) {
    await p
      .waitForFunction(
        () => {
          const tiles = [...document.querySelectorAll('img.leaflet-tile')]
          return tiles.length > 0 && tiles.every((t) => t.complete)
        },
        null,
        { timeout: 18000 },
      )
      .catch(() => console.warn('Tile timeout', name))
    await p.waitForTimeout(450)
  }
  await p.screenshot({ path: '../data/phase7/' + name + '.png', fullPage: true })
}
const read = async (p, path) => {
  const response = await p.request.get('/api/v1/' + path)
  expect(response.ok()).toBeTruthy()
  return response.json()
}
async function submit(p, action, path) {
  const response = p.waitForResponse((r) => r.url().endsWith('/' + path))
  await button(p, action).evaluate((el) => {
    el.click()
    el.click()
  })
  const res = await response
  expect(res.ok(), await res.text()).toBeTruthy()
  return res.json()
}
const errors = []
test.beforeEach(async ({ page: p }) => {
  errors.length = 0
  p.on('pageerror', (e) => errors.push(e.message))
  expect(await read(p, 'ai/status')).toMatchObject({
    mode: 'mock',
    simulation_mode: true,
    browser_test: true,
  })
})
test.afterEach(() => expect(errors).toEqual([]))
test('review a simulated family, reserve once and release the same beds', async ({ page: p }) => {
  const posts = []
  p.on('request', (r) => {
    if (r.method() === 'POST') posts.push(r.url())
  })
  await p.goto('/report')
  await expect(p.getByText('Simulated AI')).toBeVisible()
  await button(p, 'Hinglish sample').click()
  await snap(p, 'report')
  await button(p, 'Analyze report').click()
  await expect(p.getByLabel('People count')).toHaveValue('4')
  await snap(p, 'review')
  await p.getByLabel('People count').fill('2')
  await expect(button(p, 'Choose location')).toBeDisabled()
  await p.getByLabel('People count').fill('4')
  await button(p, 'Choose location').click()
  await p.locator('.leaflet-container').click({ position: { x: 280, y: 135 } })
  await expect(p.getByLabel('Latitude')).not.toHaveValue('')
  await p.getByLabel('Latitude').fill('28.61')
  await p.getByLabel('Longitude').fill('77.21')
  const assessment = await submit(p, 'Confirm location & assess', 'ai/analyze-report')
  console.log(
    'Weather',
    assessment.weather.mode,
    assessment.weather.available,
    assessment.weather.reason,
  )
  await expect(button(p, 'Submit for human approval')).toBeDisabled()
  await p.getByRole('checkbox', { name: /Citizen confirmed/ }).check()
  await snap(p, 'priority')
  await button(p, 'Submit for human approval').click()
  const created = await submit(p, 'Approve & create request', 'ai/confirm-report')
  const request = () => read(p, 'requests/' + created.request_id)
  expect((await request()).status).toBe('REVIEWED')
  await p.getByRole('link', { name: 'Plan allocation' }).click()
  await expect(button(p, 'Generate preview')).toBeEnabled()
  const plan = await submit(p, 'Generate preview', 'allocations/preview')
  expect(plan.strategy).toBe('optimized')
  expect(plan.assignments).toHaveLength(1)
  expect(plan.assignments[0].request_id).toBe(created.request_id)
  const beds = async () =>
    (await read(p, 'shelters/' + plan.assignments[0].shelter_id)).available_capacity
  const before = await beds()
  await expect(p.locator('.leaflet-overlay-pane path')).toHaveCount(1)
  await expect(p.locator('.toast')).toHaveCount(0)
  await expect(p.locator('.pin.shelters')).toBeVisible()
  await p.evaluate(() => window.scrollTo(0, 0))
  await snap(p, 'allocation')
  await button(p, 'Approve').click()
  expect(await beds()).toBe(before)
  const outcome = await submit(p, 'Confirm reservation', 'allocations/confirm')
  const after = await beds()
  expect(after).toBe(before - 4)
  expect((await request()).status).toBe('ALLOCATED')
  const booking = outcome.allocations[0]
  await p
    .locator('.item')
    .filter({ hasText: created.request_id.slice(0, 6).toUpperCase() })
    .getByRole('button', { name: 'Cancel reservation' })
    .click()
  await submit(p, 'Confirm cancellation', 'allocations/' + booking.id + '/cancel')
  // Assert the transient notice before the additional inventory reads can outlast it.
  await expect(p.getByText(/beds released/)).toBeVisible()
  const restored = await beds()
  console.log('Free beds', before, after, restored)
  expect(restored).toBe(before)
  expect((await request()).status).toBe('CANCELLED')
  for (const path of ['confirm-report', 'preview', 'confirm', 'cancel'])
    expect(posts.filter((url) => url.endsWith('/' + path))).toHaveLength(1)
})
async function publicMode(p) {
  await p.route('**/ai/status', async (route) => {
    const response = await route.fetch()
    await route.fulfill({ response, json: { ...(await response.json()), database: 'public' } })
  })
}
test('public comparisons go straight to Analytics and placements stay read-only', async ({ page: p }) => {
  await publicMode(p)
  const main = p.locator('main')
  const link = (name) => main.getByRole('link', { name }).click()
  async function compare() {
    await link(/Compare strategies/)
    await expect(p).toHaveURL(/\/analytics$/)
    await expect(main.getByRole('heading', { name: 'Performance analytics' })).toBeVisible()
    await expect(main.getByText('Measured comparison')).toBeVisible()
    await expect(main.getByText('Proposed placements')).toHaveCount(0)
    await expect(main.getByText('Saved Bedrock evaluation')).toBeVisible()
  }
  await p.goto('/')
  await compare()
  await p.goBack()
  await link('Open Demo Lab')
  await compare()
  await p.goBack()
  await link('Open Allocation Engine')
  await expect(main.getByText('Proposed placements')).toBeVisible()
  await expect(button(p, 'Generate preview')).toHaveCount(0)
  await main.getByRole('button', { name: /Map request/ }).first().click()
  await expect(main.locator('.leaflet-overlay-pane path')).toHaveCount(1)
  await button(p, 'Show all on map').click()
  await expect(main.locator('.leaflet-overlay-pane path')).toHaveCount(
    await main.locator('tbody tr').count(),
  )
  await compare()
  await p.setViewportSize({ width: 390, height: 844 })
  for (const name of ['Overview', 'Live Map', 'AI Report', 'Assistance Requests', 'Shelters',
    'Volunteers', 'Allocation Engine', 'Analytics', 'Demo Lab']) {
    await button(p, 'Open navigation').click()
    await p.locator('.mobileNav').getByRole('link', { name, exact: true }).click()
    await expect(p.locator('.appHeader strong')).toHaveText(name)
    await expect(main.locator('h1')).toBeVisible()
    expect(await p.evaluate(() => document.documentElement.scrollWidth), name).toBeLessThanOrEqual(390)
  }
  await compare()
})
test('dashboard cards carry the right filters through directory details', async ({ page: p }) => {
  await publicMode(p)
  await p.goto('/')
  for (const [card, filter, value] of [
    ['Active requests', 'Status', 'Active'],
    ['Available beds', 'Status', 'OPEN'],
    ['Available volunteers', 'Status', 'Available'],
    ['Urgent requests', 'Priority', 'Urgent'],
  ]) {
    const tile = p.locator('.kpi').filter({ hasText: card })
    const count = await tile.locator('strong').innerText()
    await tile.click()
    const select = p.getByRole('combobox', { name: filter, exact: true })
    await expect(select).toHaveValue(value)
    if (card !== 'Available beds')
      await expect(p.getByText(count + ' matching records', { exact: false })).toBeVisible()
    await p.locator('tbody button').first().click()
    await expect(p.getByRole('dialog')).toBeVisible()
    await expect(p.getByRole('button', { name: /Mark |Save inventory/ })).toHaveCount(0)
    await p.keyboard.press('Escape')
    await expect(p.getByRole('dialog')).toHaveCount(0)
    await expect(select).toHaveValue(value)
    await p.goBack()
    await expect(p.locator('.kpi')).toHaveCount(4)
  }
})
test('public status offers fixed examples and hides local transaction controls', async ({
  page: p,
}) => {
  await publicMode(p)
  await p.goto('/report')
  await expect(p.getByText(/Read-only synthetic demo/)).toBeVisible()
  await expect(p.getByLabel('Incident report')).toHaveCount(0)
  await p.locator('main').getByRole('link', { name: 'Demo Lab' }).click()
  await expect(p.getByText('1. Check a report')).toBeVisible()
  await expect(button(p, 'Run Greedy')).toHaveCount(0)
  await expect(p.getByRole('button', { name: /Last bed|Stale proposal/ })).toHaveCount(0)
  await p.getByRole('link', { name: 'Try sample report' }).click()
  await expect(p).toHaveURL(/\/report$/)
  await expect(button(p, 'Extract details')).toBeVisible()
  await button(p, 'Extract details').click()
  await button(p, 'Approve demo & preview').click()
  const card = p.getByRole('region', { name: 'Allocation preview' })
  await expect(card.getByText('Allocation preview ready')).toBeVisible()
  await expect(card.getByText('4 / 4')).toBeVisible()
  await expect(card.getByText('6 / 10')).toBeVisible()
  await expect(card.getByText('Same simulated location')).toBeVisible()
  await expect(card.getByText(/No beds have been reserved/)).toBeVisible()
  await card.screenshot({ path: '../data/phase7/allocation-preview.png' })
  await button(p, 'English').click()
  await button(p, 'Extract details').click()
  await p.getByLabel('Corrected count').fill('3')
  await button(p, 'Approve demo & preview').click()
  await expect(card.getByText('3 / 3')).toBeVisible()
  await p.getByLabel('Corrected count').fill('4')
  await expect(card).toHaveCount(0)
  await button(p, 'Approve demo & preview').click()
  await expect(card.getByText('4 / 4')).toBeVisible()
  await p.setViewportSize({ width: 390, height: 844 })
  await p.getByLabel('Corrected count').fill('11')
  await button(p, 'Approve demo & preview').click()
  await expect(card.getByText('No suitable placement')).toBeVisible()
  await expect(card.getByText(/10 beds for 11 people/)).toBeVisible()
  await expect(card.getByText('Recommended shelter')).toHaveCount(0)
  await expect(card).toBeInViewport()
  await card.getByRole('link', { name: 'Explore Allocation Engine' }).click()
  await expect(p).toHaveURL(/\/allocation$/)
  await expect(p.getByText('Proposed placements')).toBeVisible()
})
test('guide links and health work with the configured API base', async ({ page: p }) => {
  await publicMode(p)
  await p.goto('/guide')
  await expect(p.getByText('API online', { exact: true })).toBeVisible()
  await p.getByRole('link', { name: 'Explore roles' }).click()
  await expect(p).toHaveURL(/\/guide#roles$/)
  await p.getByRole('link', { name: 'Return to dashboard' }).click()
  await expect(p.getByRole('heading', { name: 'Response overview' })).toBeVisible()
})
test('exercise all isolated demonstrations', async ({ page: p }) => {
  await p.goto('/demo')
  const click = (name) => button(p, name).click()
  await click('Run Greedy')
  await expect(p.getByText('2 / 6')).toBeVisible()
  await click('Run Optimized')
  await expect(p.getByText('6 / 6')).toBeVisible()
  await click('Reset Simulation')
  await expect(p.getByText('Ready to simulate')).toHaveCount(2)
  await click('Compare Both')
  await expect(p.getByText(/4 additional people/)).toBeVisible()
  await p.waitForTimeout(1300)
  await snap(p, 'demo')
  await click('02 · Multilingual report')
  for (const language of ['English', 'Hindi', 'Hinglish']) {
    await click(language)
    await click('Extract details')
    if (language === 'English') await p.getByLabel('Corrected count').fill('3')
    await click('Approve demo & preview')
    await expect(p.getByText('Allocation preview ready')).toBeVisible()
  }
  await click('03 · Last bed')
  await click('Race for last bed')
  await expect(p.getByText(/No double booking/)).toBeVisible()
  await snap(p, 'race')
  await click('04 · Stale proposal')
  await click('Run stale proposal')
  await expect(p.getByText('Recalculated recommendation')).toBeVisible()
  await snap(p, 'stale')
  await click('Approve alternative')
  await expect(p.getByText('Replacement confirmed')).toBeVisible()
  await expect(p.getByText('0 beds left')).toHaveCount(2)
  await snap(p, 'stale-approved')
  await click('Reset Simulation')
  await expect(p.getByText('Replacement confirmed')).toHaveCount(0)
})
test('navigate, filter directories, open details and inspect proposed conflicts', async ({
  page: p,
}) => {
  await p.goto('/')
  const nav = (name) => p.locator('aside').getByRole('link', { name, exact: true }).click()
  await expect(p.getByText('Simulation', { exact: true })).toBeVisible()
  await p.getByRole('link', { name: 'Run Optimization' }).click()
  await expect(p).toHaveURL(/\/allocation$/)
  await expect(button(p, 'Generate preview')).toBeVisible()
  await p.goBack()
  const summary = await read(p, 'dashboard/summary')
  await expect(p.locator('.kpi strong').nth(1)).toHaveText(
    summary.available_capacity.toLocaleString('en-US'),
  )
  await button(p, 'Collapse sidebar').click()
  await button(p, 'Collapse sidebar').click()
  await nav('Live Map')
  await p.reload()
  await p.getByRole('checkbox', { name: 'Volunteers' }).uncheck()
  await button(p, 'Toggle fullscreen').click()
  await p.keyboard.press('Escape')
  await expect(p.locator('.mapBox.full')).toHaveCount(0)
  await p.getByLabel('Search map').fill('Badarpur Winter Centre')
  await p.locator('.pin.shelters').first().click()
  await p.getByText('View details', { exact: true }).click()
  await expect(p.getByRole('dialog')).toBeVisible()
  await p.getByLabel('Free beds').fill('-1')
  await expect(button(p, 'Save inventory')).toBeDisabled()
  await p.keyboard.press('Escape')
  await p.getByLabel('Status', { exact: true }).selectOption('FULL')
  await expect(p.locator('tbody tr').first()).toContainText('Full')
  await nav('Volunteers')
  await button(p, 'Next').click()
  await expect(p.getByText(/Page 2 of/)).toBeVisible()
  await p.getByLabel('Status', { exact: true }).selectOption('Available')
  await expect(p.getByText(/Page 1 of/)).toBeVisible()
  await p.locator('tbody button').first().click()
  await expect(p.getByRole('dialog')).toContainText('Remaining')
  await p.keyboard.press('Escape')
  await nav('Assistance Requests')
  await p.getByLabel('Status', { exact: true }).selectOption('REVIEWED')
  await p.locator('tbody button').first().click()
  await expect(p.getByRole('dialog')).toContainText('Request lifecycle')
  await p.keyboard.press('Escape')
  await nav('Analytics')
  await expect(p.getByText(/177 additional people/)).toBeVisible()
  await expect(p.locator('.recharts-bar-rectangle').first()).toBeVisible()
  await snap(p, 'analytics')
  await p.getByLabel('Scenario').selectOption('normal')
  await p.getByRole('combobox', { name: 'Requests', exact: true }).selectOption('50')
  await nav('Allocation Engine')
  await p.getByLabel('Strategy').selectOption('compare')
  await button(p, 'Generate preview').click()
  await p.getByRole('button', { name: /greedy ·/ }).click()
  await p.route('**/allocations/confirm', (route) =>
    route.fulfill({ status: 409, json: { error: { message: 'Stale resource' } } }),
  )
  await button(p, 'Approve').first().click()
  await button(p, 'Confirm reservation').click()
  await expect(p.getByRole('dialog')).toContainText('Stale resource')
  await p.keyboard.press('Escape')
  await expect(button(p, 'Approve').first()).toBeDisabled()
  await button(p, 'Refresh & recompute').click()
  await expect(button(p, 'Approve').first()).toBeEnabled()
  await p.route('**/allocations/preview', async (route) => {
    const response = await route.fetch()
    const data = await response.json()
    await route.fulfill({ response, json: { ...data, expires_at: new Date(0).toISOString() } })
  })
  await p.getByLabel('Strategy').selectOption('optimized')
  await button(p, 'Generate preview').click()
  await expect(p.getByText(/Proposal expired/)).toBeVisible()
  await expect(button(p, 'Approve').first()).toBeDisabled()
})
test('report corrections, unrecognized input and missing information', async ({ page: p }) => {
  await p.goto('/report')
  await expect(button(p, 'Analyze report')).toBeDisabled()
  await button(p, 'English sample').click()
  await button(p, 'Analyze report').click()
  await expect(button(p, 'Choose location')).toBeDisabled()
  await p.getByLabel('People count').fill('3')
  await expect(button(p, 'Choose location')).toBeEnabled()
  await button(p, 'Back').click()
  await p.getByLabel('Incident report').fill('Unrecognized synthetic report')
  await button(p, 'Analyze report').click()
  await expect(p.getByText(/Manual entry required/)).toBeVisible()
  await expect(p.getByLabel('People count')).toHaveValue('')
})
test('show a loading state and a retriable error without invented statistics', async ({
  page: p,
}) => {
  await p.route('**/dashboard/summary', (route) =>
    route.fulfill({ status: 503, json: { error: { message: 'Unavailable inventory' } } }),
  )
  await p.goto('/')
  await expect(p.getByLabel('Loading workspace').first()).toBeVisible()
  await expect(p.getByRole('alert')).toContainText('Unavailable inventory')
  await expect(p.locator('.kpi')).toHaveCount(0)
  await p.unroute('**/dashboard/summary')
  await button(p, 'Retry').click()
  await expect(p.locator('.kpi')).toHaveCount(4)
})
test('explain slow and failed basemap loads without hiding inventory', async ({ page: p }) => {
  let release
  const blocked = new Promise((resolve) => { release = resolve })
  await p.route('https://tile.openstreetmap.org/**', async (route) => {
    await blocked
    await route.abort()
  })
  try {
    await p.goto('/map', { waitUntil: 'domcontentloaded' })
    await expect(p.getByText('Map tiles are loading slowly')).toBeVisible({ timeout: 30000 })
  } finally {
    release()
  }
  await expect(p.getByText(/Map tiles unavailable/)).toBeVisible()
  await expect(p.locator('.leaflet-marker-icon').first()).toBeVisible()
})
test('fit the workspace at five viewport sizes', async ({ page: p }) => {
  await p.goto('/')
  await expect(p.locator('.kpi')).toHaveCount(4)
  const pages = [
    'Overview',
    'Live Map',
    'AI Report',
    'Assistance Requests',
    'Shelters',
    'Volunteers',
    'Allocation Engine',
    'Analytics',
    'Demo Lab',
  ]
  for (const [width, height] of [
    [1920, 1080],
    [1440, 900],
    [1366, 768],
    [1024, 768],
    [390, 844],
  ]) {
    await p.setViewportSize({ width, height })
    for (const name of pages) {
      if (width === 390) await button(p, 'Open navigation').click()
      const menu = p.locator(width === 390 ? '.mobileNav' : 'aside')
      await menu.getByRole('link', { name, exact: true }).click()
      await expect(p.locator('.appHeader strong')).toHaveText(name)
      await expect(p.locator('main h1')).toBeVisible()
      await p.evaluate(
        () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))),
      )
      expect(
        await p.evaluate(() => document.documentElement.scrollWidth),
        name + ' ' + width,
      ).toBeLessThanOrEqual(width)
      if (
        name === 'Overview' ||
        (width === 1440 &&
          ['Live Map', 'Assistance Requests', 'Volunteers', 'Shelters'].includes(name))
      ) {
        await p.waitForTimeout(1000)
        const file =
          {
            'Live Map': 'map',
            'Assistance Requests': 'requests',
            Volunteers: 'volunteers',
            Shelters: 'shelters',
          }[name] || (width === 390 ? 'mobile' : width === 1440 ? 'dashboard' : 'size' + width)
        await snap(p, file)
        if (file === 'dashboard')
          await p.locator('.queue').screenshot({ path: '../data/phase7/queue.png' })
      }
    }
  }
})
test('replan once after a second coordinator closes the shelter and require a new approval', async ({
  page: p,
}) => {
  const rows = (await read(p, 'requests?limit=100')).items
  const row = rows.find((r) => r.status === 'REVIEWED' && !r.required_accessibility.length)
  await p.goto('/allocation?id=' + row.id)
  await expect(button(p, 'Generate preview')).toBeEnabled()
  const plan = await submit(p, 'Generate preview', 'allocations/preview')
  const a = plan.assignments[0]
  const site = await read(p, 'shelters/' + a.shelter_id)
  const changed = await p.request.patch('/api/v1/shelters/' + site.id, {
    data: { status: 'CLOSED' },
  })
  expect(changed.ok()).toBeTruthy()
  let replans = 0
  p.on('request', (r) => {
    if (r.url().endsWith('/allocations/replan')) replans++
  })
  const updated = p.waitForResponse((r) => r.url().endsWith('/allocations/replan'))
  await button(p, 'Approve').click()
  const rejected = p.waitForResponse((r) => r.url().endsWith('/allocations/confirm'))
  await button(p, 'Confirm reservation').click()
  expect((await rejected).status()).toBe(409)
  const response = await updated
  expect(response.ok(), await response.text()).toBeTruthy()
  const result = await response.json()
  expect(result.changes[0].conflict_reason).toBe('SHELTER_CLOSED')
  const b = result.proposal.assignments[0]
  expect(b.shelter_id).not.toBe(site.id)
  expect(b.people_count).toBe(row.people_count)
  const remaining = async () => (await read(p, 'shelters/' + b.shelter_id)).available_capacity
  const before = await remaining()
  expect((await read(p, 'requests/' + row.id)).status).toBe('REVIEWED')
  await expect(button(p, 'Approve').first()).toBeDisabled()
  await button(p, 'Review alternative').click()
  await expect(p.locator('.warning')).toContainText('This shelter has closed')
  await snap(p, 'replanning')
  await button(p, 'Approve alternative').click()
  expect(await remaining()).toBe(before)
  const confirmed = await submit(p, 'Confirm reservation', 'allocations/confirm')
  expect(confirmed.allocations[0].shelter_id).toBe(b.shelter_id)
  expect(await remaining()).toBe(before - row.people_count)
  expect(replans).toBe(1)
  console.log(
    'Replanned',
    site.name,
    'to',
    (await read(p, 'shelters/' + b.shelter_id)).name,
    before,
    await remaining(),
  )
})
