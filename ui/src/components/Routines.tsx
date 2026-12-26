/**
 * The routines in the Notebook: several things the user wants with one short phrase.
 *
 * Only the user can write them, here in the window. The AI has no action for it, because a routine is
 * a standing order.
 */
import { useId, useRef, useState, type SyntheticEvent } from 'react'
import type { Routine } from '../events'
import { MOST_ROUTINES, routineProblem } from '../settings'
import { LANG, scriptOf } from '../text'
import { BUTTON, CARD, FIELD } from './controls'
import type { Guard } from './NotebookScreen'

interface RoutinesProps {
  routines: Routine[]
  editing: string | null // The name of the routine being changed.
  guard: Guard
  onEditing: (name: string | null) => void
  onSave: (routines: Routine[]) => void
  onRun: (name: string) => void
}

/** The list of routines, and a form to add one. */
export function Routines({ routines, editing, guard, onEditing, onSave, onRun }: RoutinesProps) {
  const heading = useRef<HTMLHeadingElement>(null)
  const [news, setNews] = useState('') // What was just saved, for screen readers.

  /** Leave the form of one routine. It disappears, and the focus must not go with it. */
  function leave(): void {
    onEditing(null)
    heading.current!.focus()
  }

  return (
    <section aria-labelledby="routines-title" className={CARD}>
      <h3 ref={heading} id="routines-title" tabIndex={-1} className="w-fit text-2xl font-semibold compact:text-xl">
        Routines
      </h3>
      <p className="mt-1 text-sm text-quiet">
        Several things that RT does when you say or type one name. It still asks before anything risky.
      </p>
      {routines.length === 0 && <p className="mt-3">Nothing yet. Add one below, and then say its name, such as “Good night”</p>}
      <ul className="mt-3">
        {routines.map((routine) => (
          <li key={routine.name} className="border-t border-seam py-3">
            {editing === routine.name ? (
              <RoutineForm
                start={routine}
                others={routines.filter((each) => each !== routine)}
                action="Save"
                onSave={(changed) => {
                  onSave(routines.map((each) => (each === routine ? changed : each)))
                  leave()
                }}
                onCancel={leave}
                onEscape={leave}
              />
            ) : (
              <div className="flex flex-wrap items-start justify-end gap-x-4 gap-y-2">
                <div className="min-w-0 flex-1 basis-64">
                  <h4 lang={LANG[scriptOf(routine.name)]} className="text-lg leading-snug font-medium wrap-anywhere compact:text-base">
                    {routine.name}
                  </h4>
                  <p lang={LANG[scriptOf(routine.steps)]} className="whitespace-pre-wrap wrap-anywhere text-quiet compact:text-sm">
                    {routine.steps}
                  </p>
                </div>
                <div className="flex shrink-0 gap-2">
                  {/* The names of the buttons say which routine they belong to. */}
                  <button
                    type="button"
                    aria-label={`Run ${routine.name}`}
                    onClick={(event) => !guard.early(event) && onRun(routine.name)}
                    className={`${BUTTON} ${guard.ready}`}
                  >
                    Run
                  </button>
                  <button type="button" aria-label={`Change ${routine.name}`} onClick={() => onEditing(routine.name)} className={BUTTON}>
                    Change
                  </button>
                  <button
                    type="button"
                    aria-label={`Delete ${routine.name}`}
                    onClick={(event) => {
                      if (guard.early(event)) return
                      onSave(routines.filter((each) => each !== routine))
                      heading.current!.focus()
                    }}
                    className={`${BUTTON} ${guard.ready}`}
                  >
                    Delete
                  </button>
                </div>
              </div>
            )}
          </li>
        ))}
      </ul>
      {routines.length < MOST_ROUTINES ? (
        <div className="border-t border-seam pt-3">
          <RoutineForm
            start={{ name: '', steps: '' }}
            others={routines}
            action="Add"
            onSave={(added) => {
              onSave([...routines, added])
              setNews(`${added.name} is saved.`)
              if (routines.length + 1 === MOST_ROUTINES) heading.current!.focus() // This form disappears.
            }}
            onEscape={() => heading.current!.focus()}
          />
        </div>
      ) : (
        <p className="border-t border-seam pt-3 text-sm text-quiet">
          RT can keep {MOST_ROUTINES} routines. Delete one to add another.
        </p>
      )}
      <p role="status" className="sr-only">
        {news}
      </p>
    </section>
  )
}

interface RoutineFormProps {
  start: Routine
  others: Routine[]
  action: string // The word on the button.
  onSave: (routine: Routine) => void
  onCancel?: () => void // Only for a routine that exists already.
  onEscape: () => void // Moves the focus out of this form.
}

/** The name and the steps of one routine, to add or change it. */
function RoutineForm({ start, others, action, onSave, onCancel, onEscape }: RoutineFormProps) {
  const id = useId()
  const [name, setName] = useState(start.name)
  const [steps, setSteps] = useState(start.steps)
  const [problem, setProblem] = useState('')

  /** Save it, or say why that is not possible. */
  function submit(event: SyntheticEvent): void {
    event.preventDefault()
    const routine = { name: name.trim(), steps: steps.trim() }
    const found = routineProblem(routine, others)
    setProblem(found)
    if (found) return
    onSave(routine)
    if (onCancel) return
    setName('') // Free for the next new one.
    setSteps('')
  }

  return (
    <form
      onSubmit={submit}
      onKeyDown={(event) => {
        // Escape leaves this form first. Otherwise it would close the Notebook and lose the words. An
        // empty form has nothing to lose.
        const empty = !onCancel && !name && !steps
        if (event.key !== 'Escape' || empty || event.nativeEvent.isComposing) return
        event.preventDefault()
        event.stopPropagation()
        onEscape()
      }}
      className="flex flex-col"
    >
      <label htmlFor={`${id}-name`} className="text-sm text-quiet">
        {onCancel ? 'Name' : 'Name of a new routine'}
      </label>
      <input
        id={`${id}-name`}
        type="text"
        autoFocus={onCancel !== undefined}
        value={name}
        onChange={(event) => setName(event.target.value)}
        placeholder="Good night"
        autoComplete="off"
        aria-describedby={`${id}-problem`}
        // Room below, so the whole form comes into view together with its focused first field.
        className={`${FIELD} mt-1 scroll-mb-52 placeholder:text-quiet/80`}
      />
      <label htmlFor={`${id}-steps`} className="mt-2 text-sm text-quiet">
        What RT should do, in your own words
      </label>
      <textarea
        id={`${id}-steps`}
        rows={2}
        value={steps}
        onChange={(event) => setSteps(event.target.value)}
        placeholder="Pause the music, set the volume to 20 and lock the PC"
        aria-describedby={`${id}-problem`}
        className={`${FIELD} field-sizing-content mt-1 min-h-17 resize-none py-1.5 placeholder:text-quiet/80`}
      />
      <p id={`${id}-problem`} role="alert" className="mt-1 text-sm text-bad">
        {problem}
      </p>
      <div className="mt-1 flex justify-end gap-2">
        {onCancel && (
          <button type="button" onClick={onCancel} className={BUTTON}>
            Cancel
          </button>
        )}
        <button type="submit" className={BUTTON}>
          {action}
        </button>
      </div>
    </form>
  )
}
