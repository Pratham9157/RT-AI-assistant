/** Tests that grains fly only for what really worked. The drawing itself needs a real browser. */
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { expect, test, vi } from 'vitest'
import type { ActionCard } from '../state'

const engine = { show: vi.fn(), fly: vi.fn(), burst: vi.fn(), recolour: vi.fn(), refresh: vi.fn(), setCalm: vi.fn(), destroy: vi.fn() }
vi.mock('./engine', () => ({ createOrb: () => engine }))
const { Orb } = await import('./Orb')

test('grains fly once for an action that is done, and never for one that failed', async () => {
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} }) // jsdom has none, because it has no layout.
  window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList
  Object.defineProperty(document, 'fonts', { value: { load: () => Promise.resolve([]) } })
  const root = createRoot(document.body.appendChild(document.createElement('div')))
  const handle = { current: null }
  /** Show RT after these results. */
  const show = (...results: ActionCard['status'][]) =>
    act(async () => {
      const actions = results.map((status, i) => ({ type: 'action', id: `${i}`, tool: 'set_volume', args: {}, status, result: '', at: 0, key: i }) as ActionCard)
      root.render(<Orb look="acting" shape="" actions={actions} line={undefined} colours="gulal" layout="" handle={handle} />)
    })
  await show()
  await show('failed', 'denied', 'running')
  expect(engine.fly).not.toHaveBeenCalled()
  await show('failed', 'denied', 'done')
  await show('failed', 'denied', 'done')
  expect(engine.fly).toHaveBeenCalledTimes(1)
  act(() => root.unmount())
})
