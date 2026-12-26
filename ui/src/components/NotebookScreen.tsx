/**
 * The Notebook: what RT reminds the user of, what it remembers, and the user's routines.
 *
 * Notes and reminders are made by talking to RT, so here they can only be read and deleted. Reminders
 * that rang are not in the list, because they are shown above it, see Ringing.tsx.
 */
import { useId, useRef, useState } from 'react'
import type { ClientMessage, NotebookShown, Reminder, Routine } from '../events'
import { LANG, scriptOf } from '../text'
import { isSoon, repeatOf, useNow, whenOf } from '../time'
import { BUTTON, CARD } from './controls'
import { Digits, Ring } from './Countdown'
import { Routines } from './Routines'
import { Screen, type ScreenFrame } from './Screen'
import { useStill } from './useStill'

/** Tells whether a click counts, and how buttons look until it does. */
export type Guard = ReturnType<typeof useStill>

interface NotebookScreenProps {
  notebook: NotebookShown
  routines: Routine[]
  connected: boolean
  demo: boolean
  frame: ScreenFrame
  send: (message: ClientMessage) => boolean
  onRoutines: (routines: Routine[]) => void // Saves all routines.
  onClose: () => void
}

/** The whole screen. App.tsx shows it only when the core has sent the notebook and the settings. */
export function NotebookScreen({ notebook, routines, connected, demo, frame, send, onRoutines, onClose }: NotebookScreenProps) {
  const scroller = useRef<HTMLDivElement>(null)
  const [editing, setEditing] = useState<string | null>(null) // The name of the routine being changed.
  const now = useNow()
  // When an entry disappears, or a reminder rings above, everything below it moves. A click that was
  // meant for one entry must then not delete another.
  const guard = useStill(scroller, JSON.stringify([notebook, routines, editing]))

  /** Start a routine as if the user had typed its name, and show what RT does. */
  function run(name: string): void {
    if (send({ type: 'text', text: name })) onClose()
  }

  return (
    <Screen {...frame} scroller={scroller} name="Notebook" closing="Close the Notebook" onClose={onClose}>
      {demo && <p className="text-warn">Demo: nothing is really saved.</p>}
      {/* Without the core nothing can be changed, so the buttons are turned off until it is back. */}
      <fieldset disabled={!connected} className="contents">
        <Part
          title="Reminders"
          about="They ring only while RT is open, even if minimised. Settings can open RT when Windows starts. A missed one rings when RT opens again."
          example="કાલે સવારે આઠ વાગ્યે દવા લેવાનું યાદ કરાવજે"
          entries={notebook.reminders
            .filter((each) => !each.rang)
            .map((each) => ({ ...each, when: whenOf(each.at, now), repeat: repeatOf(each), timer: isSoon(each, now) ? each : undefined }))}
          guard={guard}
          onDelete={(id) => send({ type: 'remove_reminder', id })}
        />
        <Part
          title="Notes"
          about="What you asked RT to remember. They are kept on this PC, and the AI gets them with every request."
          example="याद रखना कि मेरी गाड़ी लेवल तीन पर खड़ी है"
          entries={notebook.notes}
          guard={guard}
          onDelete={(id) => send({ type: 'forget_note', id })}
        />
        <Routines
          routines={routines}
          editing={editing}
          guard={guard}
          onEditing={setEditing}
          onSave={onRoutines}
          onRun={run}
        />
      </fieldset>
    </Screen>
  )
}

interface PartProps {
  title: string
  about: string
  example: string // What the user can say to get the first entry.
  entries: { id: string; text: string; when?: string; repeat?: string; timer?: Reminder | undefined }[]
  guard: Guard
  onDelete: (id: string) => void
}

/** A list of reminders or notes, each with a way to delete it. */
function Part({ title, about, example, entries, guard, onDelete }: PartProps) {
  const id = useId()
  const heading = useRef<HTMLHeadingElement>(null)
  return (
    <section aria-labelledby={id} className={CARD}>
      <h3 ref={heading} id={id} tabIndex={-1} className="w-fit text-2xl font-semibold compact:text-xl">
        {title}
      </h3>
      <p className="mt-1 text-sm text-quiet">{about}</p>
      {entries.length === 0 && (
        <p className="mt-3">
          Nothing yet. Say <span lang={LANG[scriptOf(example)]}>“{example}”</span>
        </p>
      )}
      <ul className="mt-3">
        {entries.map(({ id: entry, text, when, repeat, timer }) => (
          <li key={entry} className="flex items-start gap-4 border-t border-seam py-3 compact:gap-2">
            {timer && <Ring reminder={timer} />}
            <div className="min-w-0 flex-1">
              {when && (
                <p id={`${id}-${entry}-when`} className="flex flex-wrap gap-x-3 text-sm text-quiet">
                  <span className="font-medium text-ink tabular-nums">{when}</span>
                  {repeat}
                </p>
              )}
              <p id={`${id}-${entry}`} lang={LANG[scriptOf(text)]} className="text-lg leading-snug wrap-anywhere compact:text-base">
                {text}
              </p>
            </div>
            {timer && (
              <span className="mt-1.5">
                <Digits reminder={timer} />
              </span>
            )}
            <button
              type="button"
              // With the time, so it is heard that a repeating reminder ends for good.
              aria-describedby={`${id}-${entry} ${id}-${entry}-when`}
              onClick={(event) => {
                if (guard.early(event)) return
                onDelete(entry)
                heading.current!.focus() // This button disappears, and the focus must not go with it.
              }}
              className={`${BUTTON} ${guard.ready}`}
            >
              Delete
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}
