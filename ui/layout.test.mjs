/**
 * Checks in a real browser that nobody says "yes" to a question by accident.
 *
 * A question appears by itself, where the user may be about to click something else. So "Yes" must
 * never be where Stop, the microphone, Send, the size button or a reminder's buttons are, and a click
 * must not count in the first half second. And Stop must stay in its place when something appears.
 * Other tests have no layout, so they cannot notice this.
 *
 * Run `npm run build` first, then `npm run test:layout`. It uses the Microsoft Edge that belongs to
 * Windows, without showing it. The demo needs no server: its files are read from the folder.
 */
import assert from 'node:assert/strict'
import { readdirSync, statSync } from 'node:fs'
import { after, before, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright-core'

const BUILT = fileURLToPath(new URL('../rt/page/', import.meta.url))
const SOURCE = fileURLToPath(new URL('src/', import.meta.url))
const GUARD = 500 // As in useStill.ts, in milliseconds.

// Every width with every height. 304 x 281 is the inside of RT's smallest window, 364 x 401 of its
// always-on-top one. The layout changes at 560 x 480 and at a width of 1080.
const WIDTHS = [304, 364, 559, 560, 800, 1079, 1080, 1280, 1920]
const HEIGHTS = [281, 401, 479, 480, 560, 639, 640, 800, 1080]

let browser
before(async () => {
  const files = readdirSync(SOURCE, { recursive: true }).map((name) => statSync(SOURCE + name).mtimeMs)
  assert.ok(statSync(`${BUILT}index.html`).mtimeMs > Math.max(...files), 'rt/page is older than ui/src. Run "npm run build" first.')
  // Without 3D graphics the orb is missing. It covers nothing, and it is slow on a PC without a graphics chip.
  browser = await chromium.launch({ channel: 'msedge', headless: true, args: ['--disable-3d-apis'] })
})
after(() => browser?.close())

/** Open the demo. main.tsx lists what `kind` can be. */
async function open(kind, width, height) {
  const page = await browser.newPage({ viewport: { width, height } })
  await page.route('**/*', (route) => {
    const { pathname } = new URL(route.request().url())
    return route.fulfill({ path: BUILT + (pathname === '/' ? 'index.html' : pathname) })
  })
  await page.goto(`http://localhost/?demo=${kind}`)
  return page
}

/** Open the demo with five reminders that rang and an open question. */
async function ask(width, height) {
  const page = await open('question', width, height)
  await page.getByRole('alertdialog').waitFor()
  await page.getByText('In 10 minutes').first().waitFor({ state: 'attached' })
  return page
}

/** Runs in the page: find the place of "Yes" and of everything it must not cover, after a resize. */
async function measure() {
  // The first frame still has the old layout, and the second one is drawn with the new one.
  for (let i = 0; i < 2; i++) await new Promise(requestAnimationFrame)
  const list = document.querySelector('[aria-label="Reminders that rang"]').getBoundingClientRect()
  const places = [...document.querySelectorAll('button')].map((button) => {
    let { left, top, right, bottom } = button.getBoundingClientRect()
    // Of a reminder that is partly scrolled away, only the visible part can be clicked.
    if (button.closest('[aria-label="Reminders that rang"]')) {
      top = Math.max(top, list.top)
      bottom = Math.min(bottom, list.bottom)
    }
    return { name: button.ariaLabel ?? button.textContent, left, top, right, bottom }
  })
  return {
    yes: places.find(({ name }) => name === 'Yes, do it'),
    others: places.filter(({ name, top, bottom }) => /^(Stop RT|Talk to RT|Listening|Keep listening|Send|Switch to|Done|In 10)/.test(name) && top < bottom),
  }
}

/** Whether two places share any point. */
const overlap = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom

for (const screen of ['the main window', 'the Notebook']) {
  for (const letters of [10, 2000]) {
    test(`"Yes" covers nothing important, over ${screen}, for a value of ${letters} letters`, async () => {
      const page = await ask(1280, 800)
      // The question makes the window behind it inactive, but the page can still press its button.
      if (screen === 'the Notebook') await page.evaluate(() => document.querySelector('[aria-label=Notebook]').click())
      // A long value makes the question as high as the window. A short one leaves it in the middle.
      await page.evaluate((text) => (document.querySelector('#ask-exact dd').textContent = text), 'x'.repeat(letters))
      const wrong = []
      for (const width of WIDTHS) {
        for (const height of HEIGHTS) {
          await page.setViewportSize({ width, height })
          const { yes, others } = await page.evaluate(measure)
          assert.ok(others.length >= 7, `${width} x ${height}: some buttons are missing or hidden. Were they renamed?`)
          for (const other of others) {
            if (overlap(yes, other)) wrong.push(`${width} x ${height}: "Yes" covers "${other.name}"`)
            const inside = other.left >= 0 && other.top >= 0 && other.right <= width && other.bottom <= height
            if (!inside) wrong.push(`${width} x ${height}: "${other.name}" is outside the window`)
          }
        }
      }
      assert.deepEqual(wrong, [])
      await page.close()
    })
  }
}

/** Click on "Yes" like a user. Tells how long "Yes" had been in its place, and whether RT still asks. */
async function clickYes(page) {
  const { yes } = await page.evaluate(measure)
  await page.mouse.click((yes.left + yes.right) / 2, (yes.top + yes.bottom) / 2)
  return page.evaluate(() => ({ waited: window.waited, asking: document.querySelector('[role=alertdialog]') !== null }))
}

/** Runs in the page: note when "Yes" moves, and how long after that a click comes. */
function watchYes() {
  const yes = [...document.querySelectorAll('button')].find((each) => each.textContent === 'Yes, do it')
  let place, movedAt
  const look = () => {
    const { x, y } = yes.getBoundingClientRect()
    if (place !== `${x} ${y}`) movedAt = performance.now()
    place = `${x} ${y}`
    requestAnimationFrame(look)
  }
  look()
  addEventListener('click', (event) => (window.waited = event.timeStamp - movedAt), true)
}

for (const [width, height] of [[1280, 800], [364, 401]]) {
  test(`a click on "Yes" counts only after half a second, at ${width} x ${height}`, async () => {
    for (let early = 0, tries = 1; early < 3; tries++) {
      assert.ok(tries <= 10, 'This PC is too slow to click within half a second, so the test says nothing.')
      const page = await ask(width, height)
      await page.evaluate(watchYes)
      await page.setViewportSize({ width: width + 10, height: height + 10 }) // This moves "Yes".
      const first = await clickYes(page)
      if (first.waited < GUARD) {
        early++
        assert.ok(first.asking, `A click counted after ${Math.round(first.waited)} ms.`)
        // The same click must work later. Otherwise this test would also pass if "Yes" never worked.
        await page.waitForTimeout(GUARD + 200)
        assert.equal((await clickYes(page)).asking, false, 'A click after half a second must count.')
      }
      await page.close()
    }
  })
}

// What can appear by itself, and what then must be inside the window as well.
const APPEARING = {
  ringing: 'In 10 minutes',
  talk: 'End',
  choice: 'asha@home.example',
  'long-8': '7 earlier',
}
for (const [kind, needed] of Object.entries(APPEARING)) {
  test(`Stop stays where it is for ?demo=${kind}, and "${needed}" can be reached`, async () => {
    const pages = await Promise.all(['', kind].map((each) => open(each, 1280, 800)))
    await pages[1].getByText(needed).first().waitFor()
    await pages[1].waitForTimeout(600) // Until it has flown in.
    const wrong = []
    for (const width of WIDTHS) {
      for (const height of HEIGHTS) {
        await Promise.all(pages.map((page) => page.setViewportSize({ width, height })))
        const [calm, now] = await Promise.all([pages[0].evaluate(measureStop), pages[1].evaluate(measureStop, needed)])
        if (`${calm.stop}` !== `${now.stop}`) wrong.push(`${width} x ${height}: Stop moved from ${calm.stop} to ${now.stop}`)
        if (!now.reached) wrong.push(`${width} x ${height}: "${needed}" cannot be clicked`)
      }
    }
    assert.deepEqual(wrong, [])
    for (const page of pages) await page.close()
  })
}

/**
 * Runs in the page: the place of Stop right after a resize, and whether a click on `needed` reaches it.
 * The stage grows and shrinks with a short movement, so `needed` gets one second. Stop gets no time.
 */
async function measureStop(needed) {
  for (let i = 0; i < 2; i++) await new Promise(requestAnimationFrame)
  const { x, y } = document.querySelector('[aria-label^="Stop RT"]').getBoundingClientRect()
  if (!needed) return { stop: [Math.round(x), Math.round(y)] }
  const canClick = () => {
    const button = [...document.querySelectorAll('button')].find((each) => each.textContent.includes(needed) && each.offsetParent)
    const place = button?.getBoundingClientRect()
    const hit = place && document.elementFromPoint(place.x + place.width / 2, place.y + place.height / 2)
    return Boolean(hit && button.contains(hit))
  }
  const start = performance.now()
  while (!canClick() && performance.now() - start < 1000) await new Promise(requestAnimationFrame)
  return { stop: [Math.round(x), Math.round(y)], reached: canClick() }
}
