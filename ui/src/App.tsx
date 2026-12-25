/**
 * RT's window: puts the parts together and connects them to the core, or to the demo.
 *
 * The full layout reads from left to right: what was said, RT itself, what RT did. A small window
 * shows only the orb, the newest line and the controls, so it can float above other programs.
 */
import { MotionConfig } from 'motion/react'
import { useEffect, useReducer, useRef, useState, useSyncExternalStore } from 'react'
import { Actions, StatusMark } from './components/Actions'
import { Approval } from './components/Approval'
import { CommandBar } from './components/CommandBar'
import { Conversation } from './components/Conversation'
import { NotebookScreen } from './components/NotebookScreen'
import { Ringing } from './components/Ringing'
import { SettingsScreen } from './components/SettingsScreen'
import { Announcer, ConnectionNotice, detailOf, Problems, ProviderNote, StateLabel } from './components/Status'
import type { Link, Listener } from './connection'
import { titleOf } from './describe'
import type { ClientMessage } from './events'
import { LargerIcon, NotebookIcon, SettingsIcon, SmallerIcon } from './icons'
import type { Look } from './orb/engine'
import { Orb, type OrbHandle } from './orb/Orb'
import { reduce, ringingOf, settingsNow, START, STATUS_WORDS, type Edits, type WindowState } from './state'
import { LANG, scriptOf } from './text'
import { clockOf } from './time'

/** The same rule as the `compact` variant in style.css. */
const COMPACT = matchMedia('(max-width: 559px), (max-height: 479px)')

/** True while the window is small. Hidden parts are then left out of the page completely. */
function useCompact(): boolean {
  return useSyncExternalStore(
    (changed) => {
      COMPACT.addEventListener('change', changed)
      return () => COMPACT.removeEventListener('change', changed)
    },
    () => COMPACT.matches,
  )
}

/** The round buttons in the top bar. */
const TOP_BUTTON =
  'grid size-10 place-items-center rounded-full border border-thread hover:bg-raised disabled:border-seam ' +
  'disabled:text-thread disabled:hover:bg-transparent compact:size-8'

/** What the orb should look like. An open question always wins, because it needs the user. A reminder
 *  that rang waits while RT is busy, so the user still sees what RT is doing. */
function lookOf(state: WindowState): Look {
  if (state.connection !== 'open' && state.connection !== 'demo') return 'offline'
  if (state.questions.length > 0) return 'asking'
  return state.rt === 'idle' && ringingOf(state).length > 0 ? 'ringing' : state.rt
}

/** How long a changed setting is shown before the core has confirmed it, in milliseconds. */
export const CONFIRM_WITHIN = 3000

interface AppProps {
  demo: boolean
  /** Starts the real connection or the demo. main.tsx decides which. */
  start: (listener: Listener) => Link
}

/** The whole window. */
export function App({ demo, start }: AppProps) {
  const [state, dispatch] = useReducer(reduce, START)
  const [text, setText] = useState('')
  const orb = useRef<OrbHandle>(null)
  const link = useRef<Link>(null)
  const box = useRef<HTMLTextAreaElement>(null)
  const gear = useRef<HTMLButtonElement>(null)
  const book = useRef<HTMLButtonElement>(null)
  const title = useRef<HTMLHeadingElement>(null) // Of the screen on top, if there is one.
  const meter = useRef<HTMLProgressElement>(null)
  const compact = useCompact()

  // Connect once, and disconnect when the window closes.
  useEffect(() => {
    link.current = start({
      onEvent(event) {
        // Loudness goes straight to the orb. Redrawing the page many times a second would be slow.
        if (event.type !== 'level') return dispatch({ kind: 'event', event, now: performance.now() })
        orb.current?.hear(event.value)
        if (meter.current) meter.current.value = event.value
      },
      onConnection: (connection, retryAt) => dispatch({ kind: 'connection', connection, retryAt }),
    })
    return () => link.current?.close()
  }, [start])

  // After a moment, show only what the core really saved. If it refused a change, the user sees that.
  useEffect(() => {
    if (Object.keys(state.edits).length === 0) return
    const timer = setTimeout(() => dispatch({ kind: 'edits_over' }), CONFIRM_WITHIN)
    return () => clearTimeout(timer)
  }, [state.edits])

  /** Send a message to the core. */
  const send = (message: ClientMessage) => link.current?.send(message) ?? false

  /** Send the typed text, and keep it in the box if sending failed. */
  function sendText(): void {
    if (send({ type: 'text', text: text.trim() })) setText('')
  }

  /** Put an example in the text box, ready to edit or send. */
  function tryExample(example: string): void {
    setText(example)
    box.current?.focus()
  }

  /** Change some settings. The rest is sent along, including changes made a moment ago. */
  function edit(edits: Edits): void {
    const settings = { ...settingsNow(state)!.settings, ...edits }
    if (send({ type: 'save_settings', settings })) dispatch({ kind: 'edited', edits })
  }

  /** Report a yes or no, and remove the question. */
  function answer(id: string, approved: boolean): void {
    send({ type: 'answer', id, approved })
    dispatch({ kind: 'answered', id })
  }

  const look = lookOf(state)
  const connected = state.connection === 'open' || demo
  const question = state.questions[0] // The oldest question first.
  const dimmed = question ? 'opacity-25' : '' // Everything except the question steps back.
  const screenOpen = state.screen !== null
  const teaching = state.recording?.status === 'speak' ? state.recording.name : undefined
  const ringing = ringingOf(state)
  // These are shown on whichever screen is open, because Settings and the Notebook would hide them.
  const reminders = ringing.length > 0 && (
    <Ringing
      reminders={ringing}
      compact={compact}
      covered={question !== undefined}
      connected={connected}
      rest={screenOpen ? title : box}
      send={send}
    />
  )
  const notices = (
    <>
      <ConnectionNotice connection={state.connection} retryAt={state.retryAt} onRetry={() => link.current?.retry()} />
      <Problems problems={state.problems} onDismiss={(key) => dispatch({ kind: 'dismiss', key })} />
    </>
  )
  const announcer = <Announcer announcements={state.announcements} langOf={(line) => LANG[scriptOf(line)]} />
  const frame = {
    covered: question !== undefined,
    listening: state.rt === 'listening',
    notices: (
      <>
        {reminders}
        {notices}
        {/* Silent during a recording, because RT could record the screen reader's voice. */}
        {!question && teaching === undefined && announcer}
      </>
    ),
    title,
  }

  return (
    // reducedMotion="user" makes every card animation follow the Windows setting.
    <MotionConfig reducedMotion="user">
      <Orb
        look={look}
        line={state.lines.at(-1)}
        word={teaching}
        time={ringing[0] && clockOf(ringing[0].at)}
        layout={`${state.actions.length}/${state.questions.length}/${compact}/${screenOpen}/${state.problems.map((each) => each.key)}/${ringing.length}`}
        handle={orb}
      />
      {/* A screen covers everything except the orb, so this part fades out completely. */}
      <div
        className={`relative mx-auto flex h-full max-w-[1600px] flex-col gap-4 px-8 pt-5 pb-7 transition-opacity duration-300 compact:gap-1.5 compact:p-3 ${screenOpen ? 'opacity-0' : ''}`}
      >
        <header className="flex items-start justify-between gap-4 compact:items-center">
          <div className="flex shrink-0 items-center gap-3">
            <h1 className="wide text-2xl leading-none font-bold compact:text-base">RT</h1>
            {demo && (
              <p className="rounded-sm bg-saffron px-2 py-0.5 text-sm font-semibold text-dye compact:text-xs">
                {compact ? 'Demo' : 'Demo: nothing here is real'}
              </p>
            )}
          </div>
          <div className="flex min-w-0 items-start gap-4 compact:items-center compact:gap-2">
            <ProviderNote provider={state.provider} compact={compact} />
            <div className="-mt-1.5 flex shrink-0 gap-2 compact:-my-1">
              {/* It follows the layout on screen, so it is also right after resizing by hand. One button
                  for both directions keeps the focus when the layout changes. */}
              <button
                type="button"
                onClick={() => send({ type: 'resize', small: !compact })}
                disabled={!connected} // Only the core can resize the window.
                aria-label={compact ? 'Switch to the full window' : 'Switch to the small window'}
                title={compact ? 'Switch to the full window' : 'Switch to the small window, which stays above other apps'}
                className={TOP_BUTTON}
              >
                {compact ? <LargerIcon /> : <SmallerIcon />}
              </button>
              <button
                ref={book}
                type="button"
                onClick={() => dispatch({ kind: 'screen', screen: 'notebook' })}
                disabled={!state.settings || !state.notebook} // As for Settings. It shows routines too.
                aria-label="Notebook"
                title="Notebook: reminders, notes and routines"
                className={TOP_BUTTON}
              >
                <NotebookIcon />
              </button>
              <button
                ref={gear}
                type="button"
                onClick={() => dispatch({ kind: 'screen', screen: 'settings' })}
                disabled={!state.settings} // Nothing to show until the core has sent the settings.
                aria-label="Settings"
                title="Settings"
                className={TOP_BUTTON}
              >
                <SettingsIcon />
              </button>
            </div>
          </div>
        </header>

        {!screenOpen && reminders}

        {compact ? (
          <main className="flex min-h-0 flex-1 flex-col overflow-clip">
            <div data-orb-slot aria-hidden className="min-h-0 flex-1" />
            <StateLabel look={look} state={state} />
            <Newest look={look} state={state} />
          </main>
        ) : (
          <main
            className={`grid min-h-0 flex-1 grid-cols-2 grid-rows-[minmax(0,1.2fr)_minmax(0,1fr)] gap-x-8 gap-y-4 transition-opacity duration-300 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.9fr)_minmax(0,1fr)] lg:grid-rows-1 ${dimmed}`}
          >
            <Conversation lines={state.lines} onTry={tryExample} />
            <div className="order-first col-span-2 flex min-h-0 flex-col lg:order-none lg:col-span-1">
              <div data-orb-slot aria-hidden className="min-h-0 flex-1" />
              <StateLabel look={look} state={state} />
            </div>
            <Actions actions={state.actions} />
          </main>
        )}

        <footer className={`mx-auto flex w-full max-w-2xl flex-col gap-2 transition-opacity duration-300 ${dimmed}`}>
          {!screenOpen && notices}
          <CommandBar
            text={text}
            onText={setText}
            onSend={sendText}
            onListen={() => send({ type: 'listen' })}
            onStop={() => send({ type: 'stop' })}
            rt={state.rt}
            connected={connected}
            box={box}
          />
        </footer>
      </div>

      {(state.screen === 'settings' || state.screen === 'welcome') && (
        <SettingsScreen
          state={state}
          connected={connected}
          demo={demo}
          frame={{ ...frame, opener: gear }}
          meter={meter}
          send={send}
          dispatch={dispatch}
          onEdit={edit}
        />
      )}
      {state.screen === 'notebook' && (
        <NotebookScreen
          notebook={state.notebook!}
          routines={settingsNow(state)!.settings.routines}
          connected={connected}
          demo={demo}
          frame={{ ...frame, opener: book }}
          send={send}
          onRoutines={(routines) => edit({ routines })}
          onClose={() => dispatch({ kind: 'screen', screen: null })}
        />
      )}
      {question && (
        <Approval
          // The browser puts the newest dialog on top. If Settings opens by itself during a question,
          // the changed key opens the question again, so it is on top in every case.
          key={`${question.id} ${screenOpen}`}
          question={question}
          others={state.questions.length - 1}
          listening={state.rt === 'listening'}
          demo={demo}
          onAnswer={answer}
        >
          {announcer}
        </Approval>
      )}
      {!question && !screenOpen && announcer}
    </MotionConfig>
  )
}

/** In a small window: the running action, a note about the state, or the newest line. */
function Newest({ look, state }: { look: Look; state: WindowState }) {
  const line = state.lines.at(-1)
  const action = state.actions.at(-1)
  if (action && state.rt === 'acting') {
    return (
      <p className="flex h-10 items-start justify-center gap-2 text-sm">
        <StatusMark status={action.status} />
        <span className="truncate">{titleOf(action.tool, action.args)}</span>
        <span className="shrink-0 text-mist">{STATUS_WORDS[action.status]}</span>
      </p>
    )
  }
  const note = detailOf(look, state)
  if (note) return <p className="h-10 text-center text-sm text-mist">{note}</p>
  return (
    // Long replies scroll inside this fixed space, so the orb keeps its size.
    <p
      tabIndex={line ? 0 : undefined}
      lang={line && LANG[scriptOf(line.text)]}
      className="h-10 overflow-y-auto text-center text-sm leading-5 wrap-anywhere"
    >
      {line?.text}
    </p>
  )
}
