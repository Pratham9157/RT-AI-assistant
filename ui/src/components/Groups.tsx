/**
 * For the question "may RT tidy up this folder?": how many files go into which new folder.
 *
 * If RT looked at the folder first, this shows what it found. It only adds to the question. The exact
 * action is always shown above it, and what RT may do depends on that alone.
 */
import { motion } from 'motion/react'
import { Icon } from '../icons'
import type { Drawing } from '../shapes'
import type { Question, WindowState } from '../state'
import { Rolling } from './AnimatedText'

const DRAWN: Record<string, Drawing> = {
  Documents: 'file',
  Images: 'picture',
  Videos: 'video',
  Music: 'music',
  Archives: 'box',
  Programs: 'window',
}

/**
 * Read the numbers from the newest look, if it was at the same folder and belongs to this request (`since`,
 * see state.ts). Old numbers could make the user agree to much more than they think. rt/tools/files.py
 * writes one line for each group, such as "Images: 9 (a.png, b.png)". Anything else is left out, also
 * names of files.
 */
export function groupsFor(
  { tool, args }: Pick<Question, 'tool' | 'args'>,
  { actions, since }: Pick<WindowState, 'actions' | 'since'>,
): { name: string; count: number }[] {
  if (tool !== 'organise_folder') return []
  const look = actions.findLast((each) => each.tool === 'preview_organise_folder')
  if (look?.status !== 'done' || look.key < since || look.args.folder !== args.folder) return []
  return look.result.split('\n').flatMap((line) => {
    const [, name, count] = /^(\w+): (\d{1,6}) \(/.exec(line) ?? []
    return name && Object.hasOwn(DRAWN, name) ? [{ name, count: Number(count) }] : []
  })
}

/** One tile for each new folder. */
export function Groups({ groups }: { groups: { name: string; count: number }[] }) {
  if (groups.length === 0) return null
  const total = groups.reduce((sum, { count }) => sum + count, 0)
  return (
    <div className="mt-3 compact:hidden">
      <p className="text-sm text-quiet">
        When RT looked a moment ago, there {total === 1 ? 'was 1 file' : `were ${total} files`} to sort:
      </p>
      <ul className="mt-2 grid grid-cols-3 gap-2">
        {groups.map(({ name, count }, i) => (
          <motion.li
            key={name}
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{ delay: 0.1 + i * 0.07 }}
            className="flex items-center gap-2.5 rounded-2xl bg-raised px-3 py-2"
          >
            <span aria-hidden className="powder grid size-8 shrink-0 place-items-center rounded-xl">
              <Icon name={DRAWN[name]!} className="size-4.5" />
            </span>
            <span className="min-w-0 leading-tight">
              <span className="sr-only">{count} </span>
              <span className="block text-xl font-bold">
                <Rolling value={count} />
              </span>
              <span className="block truncate text-sm text-quiet">{name}</span>
            </span>
          </motion.li>
        ))}
      </ul>
    </div>
  )
}
