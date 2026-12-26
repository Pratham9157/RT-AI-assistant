/**
 * Shows which AI answers, and lets the user prefer another one with two clicks.
 *
 * Adapted from "AI Input" of Watermelon UI, see THIRD_PARTY.md. It changes the same order as Settings,
 * so if the chosen AI fails, the others still take over.
 */
import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useRef, useState } from 'react'
import type { Provider, ProviderName, SettingsShown } from '../events'
import { DoneIcon, Icon } from '../icons'
import { isUsable, PROVIDER_NAMES } from '../settings'

interface AiPickerProps {
  shown: SettingsShown | null
  provider: Provider | null // Who answered last.
  onChoose: (order: ProviderName[]) => void
  onSetUp: () => void // Opens Settings, where AIs are set up.
}

/** The button with the name of the AI, and its menu. */
export function AiPicker({ shown, provider, onChoose, onSetUp }: AiPickerProps) {
  const [open, setOpen] = useState(false)
  const [before, setBefore] = useState<Provider | null>(null) // Who had answered when the user chose.
  const area = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const usable = shown ? shown.settings.provider_order.filter((name) => isUsable(shown, name)) : []
  const first = usable[0]
  // Who really answered, because RT may have switched. Right after a choice, that is old news.
  const name = provider && provider !== before ? provider.name : first ? PROVIDER_NAMES[first] : 'No AI yet'

  // A click anywhere else closes the menu.
  useEffect(() => {
    if (!open) return
    const away = (event: PointerEvent) => !area.current!.contains(event.target as Node) && setOpen(false)
    addEventListener('pointerdown', away)
    return () => removeEventListener('pointerdown', away)
  }, [open])

  /** Close the menu, and give the focus back to its button. */
  function close(): void {
    setOpen(false)
    button.current!.focus()
  }

  return (
    <div
      ref={area}
      onKeyDown={(event) => {
        if (event.key !== 'Escape' || !open) return
        event.stopPropagation()
        close()
      }}
      className="relative shrink-0"
    >
      <button
        ref={button}
        type="button"
        disabled={!shown}
        aria-expanded={open}
        aria-label={`Answered by ${name}. Choose an AI`}
        title="Which AI answers"
        onClick={() => setOpen(!open)}
        className="flex h-11 max-w-36 items-center gap-1 rounded-full bg-ink/10 pr-2.5 pl-4 font-medium hover:bg-ink/15 disabled:text-quiet"
      >
        <span className="truncate">{name}</span>
        <motion.span animate={{ rotate: open ? 180 : 0 }} className="shrink-0">
          <Icon name="more" className="size-4" />
        </motion.span>
      </button>
      <AnimatePresence>
        {open && (
          <motion.div
            role="group"
            aria-label="Choose an AI"
            initial={{ opacity: 0, y: 12, scale: 0.94, filter: 'blur(8px)' }}
            animate={{ opacity: 1, y: 0, scale: 1, filter: 'blur(0px)' }}
            exit={{ opacity: 0, y: 12, scale: 0.94, filter: 'blur(8px)', transition: { duration: 0.15 } }}
            // A spring swings past its goal, and there is no blur below 0.
            transition={{ type: 'spring', stiffness: 400, damping: 30, filter: { duration: 0.2 } }}
            className="absolute bottom-full -left-1 z-20 mb-3.5 w-68 origin-bottom-left rounded-3xl border border-seam bg-raised p-1.5 shadow-[0_24px_50px_-16px_#000]"
          >
            <p className="px-3.5 pt-2 pb-1 text-sm text-quiet">
              {usable.length > 0 ? 'Asked first. The others help out if it fails.' : 'No AI is ready yet.'}
            </p>
            {usable.map((each) => (
              <button
                key={each}
                type="button"
                aria-pressed={each === first}
                onClick={() => {
                  setBefore(provider)
                  onChoose([each, ...shown!.settings.provider_order.filter((other) => other !== each)])
                  close()
                }}
                className="flex w-full items-center justify-between gap-3 rounded-2xl px-3.5 py-2.5 text-left font-medium hover:bg-ink/10 aria-pressed:bg-ink/10"
              >
                {PROVIDER_NAMES[each]}
                {each === first && <DoneIcon className="size-4.5 text-good" />}
              </button>
            ))}
            <button
              type="button"
              onClick={() => {
                setOpen(false)
                onSetUp()
              }}
              className="flex w-full items-center gap-2 rounded-2xl px-3.5 py-2.5 text-left text-quiet hover:bg-ink/10 hover:text-ink"
            >
              <Icon name="gear" className="size-4.5" />
              Set up an AI
            </button>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}
