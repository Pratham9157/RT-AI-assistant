/**
 * The field for one service's key, for the AIs and for Sarvam's voices.
 *
 * Safety: a key only ever exists in this text field. It is sent and the field is emptied in the same
 * moment, so React, messages and the console never hold it. The core never sends a key back.
 */
import { useEffect, useId, useRef, useState, type SyntheticEvent } from 'react'
import type { ClientMessage, SettingsShown } from '../events'
import type { Problem } from '../state'
import { BUTTON, FIELD } from './controls'

/** The services that work with a key. */
export type KeyProvider = Extract<ClientMessage, { type: 'save_key' }>['provider']

const SAVING = 'Saving…'
const REMOVING = 'Removing…'

interface KeyFieldProps {
  provider: KeyProvider
  name: string // How the user knows this service.
  address: string // Where to get a key. Plain text, because a link would replace RT's own window.
  shown: SettingsShown
  problems: Problem[]
  onKey: (provider: KeyProvider, key: string) => boolean // False if RT is not connected.
}

/** Enter, replace or remove one key. */
export function KeyField({ provider, name, address, shown, problems, onKey }: KeyFieldProps) {
  const id = useId()
  const field = useRef<HTMLInputElement>(null) // Read only when saving, so the key is never copied.
  const [note, setNote] = useState('')
  const saved = shown.ready[provider]

  // The core answers with a problem if it did not work, and with new settings if it did. The problem
  // is checked first, so a failed save is never called saved. New settings can also arrive for
  // another reason, so they only count if they say what the user wanted.
  useEffect(() => setNote(''), [problems])
  useEffect(
    () => setNote((old) => (old === SAVING && saved ? 'Key saved.' : old === REMOVING && !saved ? 'Key removed.' : old)),
    [shown],
  )

  /** Send the key, or an empty one to remove it, and empty the field at once. */
  function send(key: string): void {
    if (!onKey(provider, key)) return // Not connected. The user can try the same key again.
    field.current!.value = ''
    field.current!.focus() // The Remove button may disappear, and the focus must not go with it.
    setNote(key ? SAVING : REMOVING)
  }

  /** Save with the button or the Enter key. */
  function submit(event: SyntheticEvent): void {
    event.preventDefault()
    send(field.current!.value.trim())
  }

  return (
    <form onSubmit={submit} className="mt-2">
      <label htmlFor={id} className="text-sm text-quiet">
        {saved ? `Replace the saved ${name} key. ` : `${name} key. `}
        Get one at <span className="text-ink select-all">{address}</span>
      </label>
      <div className="mt-1 flex gap-2">
        {/* The browser checks `pattern`: the core only accepts keys without spaces, up to 400 characters.
            Its message is `title`, which never repeats the key. */}
        <input
          ref={field}
          id={id}
          type="password"
          required
          pattern="\s*[!-~]{1,400}\s*"
          title="A key has no spaces and at most 400 characters."
          autoComplete="off"
          spellCheck={false}
          className={FIELD}
        />
        <button type="submit" aria-label={`Save ${name} key`} className={BUTTON}>
          Save
        </button>
        {saved && (
          <button type="button" aria-label={`Remove ${name} key`} onClick={() => send('')} className={BUTTON}>
            Remove
          </button>
        )}
      </div>
      <p role="status" className="text-sm">
        {note}
      </p>
    </form>
  )
}
