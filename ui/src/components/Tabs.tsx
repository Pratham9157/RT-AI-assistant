/**
 * Chooses which of the three parts a middle-sized window shows. A large one shows all of them at once.
 *
 * Adapted from "Fluid Tabs" of Watermelon UI, see THIRD_PARTY.md.
 */
import { motion } from 'motion/react'

export type Tab = 'talk' | 'day' | 'controls'
const TABS: { tab: Tab; name: string }[] = [
  { tab: 'talk', name: 'Talk' },
  { tab: 'day', name: 'My day' },
  { tab: 'controls', name: 'Controls' },
]

/** The row of tabs. `aria-pressed` and not a tab list, because in a large window there are no tabs at all. */
export function Tabs({ value, onChange }: { value: Tab; onChange: (tab: Tab) => void }) {
  return (
    <div role="group" aria-label="Parts of the window" className="flex rounded-full border border-seam bg-plate/90 p-1 roomy:hidden">
      {TABS.map(({ tab, name }) => (
        <button
          key={tab}
          type="button"
          aria-pressed={tab === value}
          data-tab-of={tab} // Grains fly here when the part that they aim at is on this tab.
          onClick={() => onChange(tab)}
          className="relative h-8 rounded-full px-4 font-medium text-quiet hover:text-ink aria-pressed:text-ink"
        >
          {tab === value && (
            <motion.span
              layoutId="tab"
              transition={{ type: 'spring', stiffness: 260, damping: 26 }}
              className="absolute inset-0 rounded-full bg-ink/15"
            />
          )}
          <span className="relative">{name}</span>
        </button>
      ))}
    </div>
  )
}
