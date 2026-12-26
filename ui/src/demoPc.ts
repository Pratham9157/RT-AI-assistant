/**
 * The pretend PC behind the dials and the dock in demo mode. It answers with the same messages as the
 * core, after a short delay like a real one. No volume, screen or program of this PC changes.
 */
import type { Args, ClientMessage, PcShown, RtEvent } from './events'

/** Make the pretend PC. */
export function pretendPc(send: (event: RtEvent) => void) {
  let shown: PcShown = { type: 'pc', volume: 68, muted: false, brightness: 72, battery: 84, charging: false }
  let ids = 0

  /** Remember a change and answer with everything. */
  function show(changes: Partial<PcShown> = {}): void {
    send((shown = { ...shown, ...changes }))
  }

  /** Do what an action says, if it belongs to a dial. The story of the demo uses this too. */
  function apply(tool: string, args: Args): boolean {
    if (tool === 'set_volume') show({ volume: Number(args.percent) })
    else if (tool === 'mute') show({ muted: args.on === true })
    else if (tool === 'set_brightness') show({ brightness: Number(args.percent) })
    else return tool === 'media_control'
    return true
  }

  return {
    show,
    apply,
    /** Answer a message from the window. Returns false if it belongs to something else. */
    handle(message: ClientMessage): boolean {
      if (message.type !== 'use_pc') return false
      const { tool, args } = message
      setTimeout(() => {
        if (apply(tool, args)) return
        const action = { type: 'action', id: `hand-${++ids}`, tool, args } as const
        send({ ...action, status: 'running', result: '' })
        setTimeout(() => send({ ...action, status: 'done', result: 'Demo: nothing really happened.' }), 900)
      }, 40)
      return true
    },
  }
}
