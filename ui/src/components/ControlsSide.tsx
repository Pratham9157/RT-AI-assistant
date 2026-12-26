/**
 * The right side of the full window: the PC's sound and light, and what RT did.
 *
 * The dials are real. They show what Windows reports, also when the keyboard or RT changes it, and
 * turning them changes the PC directly, without asking an AI.
 */
import type { ClientMessage, HandTool, PcShown } from '../events'
import { Icon } from '../icons'
import type { Drawing, Shape } from '../shapes'
import type { ActionCard } from '../state'
import { Actions } from './Actions'
import { Dial, Light } from './Dial'
import { useHand } from './useHand'

interface ControlsSideProps {
  pc: PcShown | null // Null until the core has looked.
  actions: ActionCard[]
  connected: boolean
  send: (message: ClientMessage) => boolean
  onPeek: (shape: Shape) => void // Lets the grains form what the user is changing.
}

/** All of it. A PC without speakers or without its own screen has no dial for them. */
export function ControlsSide({ pc, actions, connected, send, onPeek }: ControlsSideProps) {
  /** Do something on the PC without asking an AI. */
  const use = (tool: HandTool, args: Record<string, number | boolean | string>) => void send({ type: 'use_pc', tool, args })
  return (
    <>
      {pc?.volume != null && <Sound volume={pc.volume} muted={pc.muted} disabled={!connected} use={use} onPeek={onPeek} />}
      {pc?.brightness != null && <Brightness value={pc.brightness} disabled={!connected} use={use} onPeek={onPeek} />}
      <Actions actions={actions} />
    </>
  )
}

interface PartProps {
  disabled: boolean
  use: (tool: HandTool, args: Record<string, number | boolean | string>) => void
  onPeek: (shape: Shape) => void
}

const MEDIA: { name: string; drawing: Drawing; action: string }[] = [
  { name: 'Previous track', drawing: 'previous', action: 'previous' },
  { name: 'Play or pause', drawing: 'play', action: 'play_pause' },
  { name: 'Next track', drawing: 'next', action: 'next' },
]
const ROUND =
  'grid size-11 place-items-center rounded-full border border-seam bg-plate transition-transform hover:bg-raised active:scale-90 ' +
  'disabled:text-edge disabled:hover:bg-plate low:size-10'

/** The volume dial, and the keys for music. */
function Sound({ volume, muted, disabled, use, onPeek }: PartProps & { volume: number; muted: boolean }) {
  const [shown, turn] = useHand(volume, (percent) => {
    // Whoever turns the dial of a muted PC wants to hear it.
    if (muted) use('mute', { on: false })
    use('set_volume', { percent })
  })
  return (
    <section aria-labelledby="sound-title">
      <h2 id="sound-title" className="pb-2 text-sm font-semibold text-quiet">
        Sound
      </h2>
      <div data-spot="sound" className="rounded-full">
        <Dial
          value={shown}
          muted={muted && shown === volume}
          disabled={disabled}
          onTurn={(value) => {
            turn(value)
            onPeek(`text:${Math.min(100, Math.max(0, Math.round(value)))}%`)
          }}
        />
      </div>
      <div className="mt-3 flex justify-center gap-2 low:mt-2">
        {MEDIA.map(({ name, drawing, action }) => (
          <button
            key={action}
            type="button"
            aria-label={name}
            title={name}
            disabled={disabled}
            onClick={() => {
              use('media_control', { action })
              onPeek(`icon:${drawing}`)
            }}
            className={ROUND}
          >
            <Icon name={drawing} />
          </button>
        ))}
        <button
          type="button"
          aria-label="Mute"
          aria-pressed={muted}
          title={muted ? 'Turn the sound on' : 'Mute'}
          disabled={disabled}
          onClick={() => {
            use('mute', { on: !muted })
            onPeek(muted ? 'icon:speaker' : 'icon:silent')
          }}
          className={`${ROUND} aria-pressed:border-ink aria-pressed:bg-ink aria-pressed:text-page`}
        >
          <Icon name={muted ? 'silent' : 'speaker'} />
        </button>
      </div>
    </section>
  )
}

/** The brightness of the built-in screen. */
function Brightness({ value, disabled, use, onPeek }: PartProps & { value: number }) {
  const [shown, turn] = useHand(value, (percent) => use('set_brightness', { percent }))
  return (
    <section aria-labelledby="light-title">
      <h2 id="light-title" className="flex justify-between pb-2 text-sm font-semibold text-quiet">
        Brightness <span className="tabular-nums">{shown}%</span>
      </h2>
      <div data-spot="light" className="rounded-full">
        <Light
          value={shown}
          disabled={disabled}
          onTurn={(value) => {
            turn(value)
            onPeek('icon:sun')
          }}
        />
      </div>
    </section>
  )
}
