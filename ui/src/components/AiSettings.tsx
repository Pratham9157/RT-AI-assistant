/** The AI part of Settings: which AIs RT may use, in which order, and their keys. */
import { motion } from 'motion/react'
import { useState } from 'react'
import type { ProviderName, SettingsShown } from '../events'
import { AlertIcon, DoneIcon, EndedIcon, SendIcon } from '../icons'
import { isUsable, moved, PROVIDER_NAMES } from '../settings'
import type { Edits, Problem } from '../state'
import { BUTTON, CARD, Switch } from './controls'
import { KeyField, type KeyProvider } from './KeyField'

// What each AI is and needs. `address` is where to get a key. It is plain text and not a link,
// because a link would replace RT's own window with that website.
const ABOUT: Record<ProviderName, { text: string; missing: string; address?: string }> = {
  claude_code: { text: '', missing: 'Not found on this PC' }, // Its switch explains it.
  gemini: {
    text: 'From Google, with a free tier. Google may use free-tier data to improve its products.',
    missing: 'Needs a key',
    address: 'aistudio.google.com',
  },
  groq: { text: 'Has a free tier.', missing: 'Needs a key', address: 'console.groq.com' },
  xai: { text: '', missing: 'Needs a key', address: 'console.x.ai' },
  ollama: { text: 'Runs on this PC and needs no key. Start Ollama with a model to use it.', missing: 'Not running' },
}

interface AiSettingsProps {
  shown: SettingsShown
  problems: Problem[]
  onEdit: (edits: Edits) => void
  onKey: (provider: KeyProvider, key: string) => boolean
}

/** The list of AIs. */
export function AiSettings({ shown, problems, onEdit, onKey }: AiSettingsProps) {
  const [news, setNews] = useState('') // The last move, for screen readers.
  const order = shown.settings.provider_order
  const usable = order.filter((name) => isUsable(shown, name)).map((name) => PROVIDER_NAMES[name])

  /** Move one AI up or down, and say where it is now. */
  function move(name: ProviderName, by: -1 | 1): void {
    const next = moved(order, name, by)
    if (next === order) return
    onEdit({ provider_order: next })
    setNews(`${PROVIDER_NAMES[name]} is now number ${next.indexOf(name) + 1} of ${next.length}.`)
  }

  return (
    <section aria-labelledby="ai-title" className={CARD}>
      <h3 id="ai-title" className="text-2xl font-semibold compact:text-xl">
        AI
      </h3>
      <p className="mt-1 flex items-start gap-2">
        {usable.length === 0 && <AlertIcon className="mt-0.5 size-5 shrink-0 text-warn" />}
        {usable.length === 0
          ? 'No AI is ready yet, so RT cannot answer. Set up any one of these.'
          : `Ready to use: ${usable.join(', then ')}.`}
      </p>
      <p className="mt-2 text-sm text-quiet">
        RT asks them in this order. If one fails or reaches its limit, the next one continues. Keys are kept in Windows
        Credential Manager.
      </p>
      <p className="mt-2 text-sm text-quiet">
        Your speech is turned into text on this PC. Only if that does not work, or while it is still being set up, RT
        uses Groq or Gemini for it, if you saved a key.
      </p>
      <ol className="mt-4">
        {order.map((name, index) => (
          // `layout` lets the rows slide when the order changes, so the eye can follow them.
          <motion.li key={name} layout="position" className="flex gap-3 border-t border-seam py-4 compact:gap-2 compact:py-3">
            <span aria-hidden className="w-5 shrink-0 text-lg font-medium text-quiet tabular-nums compact:w-4 compact:text-base">
              {index + 1}
            </span>
            <div className="min-w-0 flex-1">
              <div className="flex items-start gap-2">
                <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3">
                  <h4 className="text-lg font-medium compact:text-base">{PROVIDER_NAMES[name]}</h4>
                  <Readiness shown={shown} name={name} />
                </div>
                {/* aria-disabled at the ends, because a really disabled button would lose the focus
                    just when the user has moved an AI all the way. */}
                <button
                  type="button"
                  aria-label={`Move ${PROVIDER_NAMES[name]} up`}
                  title="Move up"
                  aria-disabled={index === 0}
                  onClick={() => move(name, -1)}
                  className={BUTTON}
                >
                  <SendIcon className="size-4" />
                </button>
                <button
                  type="button"
                  aria-label={`Move ${PROVIDER_NAMES[name]} down`}
                  title="Move down"
                  aria-disabled={index === order.length - 1}
                  onClick={() => move(name, 1)}
                  className={BUTTON}
                >
                  <SendIcon className="size-4 rotate-180" />
                </button>
              </div>
              {ABOUT[name].text && <p className="mt-1 text-sm text-quiet">{ABOUT[name].text}</p>}
              {name === 'claude_code' && (
                <div className="mt-2">
                  <Switch
                    label="Use Claude Code"
                    about="Uses the Claude Code you installed and signed in to. RT never sees your password. The terms of your Claude plan apply."
                    on={shown.settings.claude_code_enabled}
                    onChange={(on) => onEdit({ claude_code_enabled: on })}
                  />
                </div>
              )}
              {name !== 'claude_code' && name !== 'ollama' && (
                <KeyField
                  provider={name}
                  name={PROVIDER_NAMES[name]}
                  address={ABOUT[name].address!}
                  shown={shown}
                  problems={problems}
                  onKey={onKey}
                />
              )}
            </div>
          </motion.li>
        ))}
      </ol>
      <p role="status" className="sr-only">
        {news}
      </p>
    </section>
  )
}

/** Whether one AI can be used now, as an icon and words. */
function Readiness({ shown, name }: { shown: SettingsShown; name: ProviderName }) {
  const usable = isUsable(shown, name)
  const words = usable ? 'Ready' : shown.ready[name] ? 'Installed, but turned off' : ABOUT[name].missing
  const Icon = usable ? DoneIcon : EndedIcon
  return (
    <p className={`flex items-center gap-1 text-sm ${usable ? 'text-good' : 'text-quiet'}`}>
      <Icon className="size-4 shrink-0" />
      {words}
    </p>
  )
}
