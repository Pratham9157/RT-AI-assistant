/**
 * RT's window: puts the parts together and connects them to the core, or to the demo.
 *
 * A large window reads from left to right: the user's day, RT itself with what was said, and the PC
 * with what RT did. A middle-sized one shows one of the three at a time, chosen with tabs. A small one
 * shows only RT, the newest line and the controls, so it can float above other programs.
 */
import { MotionConfig } from 'motion/react'
import { useEffect, useLayoutEffect, useReducer, useRef, useState, useSyncExternalStore, type SyntheticEvent } from 'react'
import { StatusMark } from './components/Actions'
import { AiPicker } from './components/AiPicker'
import { Approval } from './components/Approval'
import { Choose } from './components/Choose'
import { ColourDots } from './components/Colours'
import { CommandBar } from './components/CommandBar'
import { ControlsSide } from './components/ControlsSide'
import { Conversation } from './components/Conversation'
import { Dock } from './components/Dock'
import { Examples } from './components/Examples'
import { groupsFor } from './components/Groups'
import { MyDay } from './components/MyDay'
import { NotebookScreen } from './components/NotebookScreen'
import { Orbit } from './components/Orbit'
import { Ringing } from './components/Ringing'
import { SettingsScreen } from './components/SettingsScreen'
import { Announcer, ConnectionNotice, Detail, detailOf, Problems, ProviderNote, StateLabel, StateWord } from './components/Status'
import { Talk } from './components/Talk'
import { Tabs, type Tab } from './components/Tabs'
import { useStill } from './components/useStill'
import type { Link, Listener } from './connection'
import { titleOf } from './describe'
import type { ClientMessage } from './events'
import { LargerIcon, NotebookIcon, SettingsIcon, SmallerIcon } from './icons'
import type { Look } from './orb/engine'
import { Orb, type OrbHandle } from './orb/Orb'
import { sameWords } from './settings'
import { shapeOf } from './shapes'
import { newestAction, reduce, ringingOf, settingsNow, START, STATUS_WORDS, type Edits, type WindowState } from './state'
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
  'grid size-10 place-items-center rounded-full border border-seam bg-plate/90 hover:bg-raised ' +
  'disabled:text-edge disabled:hover:bg-plate compact:size-8'

/** What RT should look like. An open question always wins, because it needs the user. A reminder
 *  that rang waits while RT is busy, so the user still sees what RT is doing. */
function lookOf(state: WindowState): Look {
  if (state.connection !== 'open' && state.connection !== 'demo') return 'offline'
  if (state.questions.length > 0) return 'asking'
  if (state.rt !== 'idle') return state.rt
  if (ringingOf(state).length > 0) return 'ringing'
  return state.talking ? 'listening' : 'idle'
}

/** The two sides. In a large window they are as high as everything under the top bar. */
const SIDE =
  'min-h-0 flex-col gap-[clamp(0.9rem,2.6vh,1.6rem)] overflow-y-auto overflow-x-clip pt-1 pb-3 transition-opacity duration-300 ' +
  'mx-auto w-full max-w-md roomy:row-[2/5] roomy:flex roomy:max-w-none'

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
  const [tab, setTab] = useState<Tab>('talk') // Only for a middle-sized window.
  const orb = useRef<OrbHandle>(null)
  const link = useRef<Link>(null)
  const box = useRef<HTMLTextAreaElement>(null)
  const gear = useRef<HTMLButtonElement>(null)
  const book = useRef<HTMLButtonElement>(null)
  const title = useRef<HTMLHeadingElement>(null) // Of the screen on top, if there is one.
  const page = useRef<HTMLDivElement>(null) // Everything that is not a screen or a question.
  const meter = useRef<HTMLProgressElement>(null)
  const wave = useRef<HTMLSpanElement>(null) // The lines of an open conversation.
  const compact = useCompact()

  // Connect once, and disconnect when the window closes.
  useEffect(() => {
    link.current = start({
      onEvent(event) {
        // Loudness goes straight to the animation. Redrawing the page many times a second would be slow.
        if (event.type !== 'level') return dispatch({ kind: 'event', event, now: performance.now() })
        orb.current?.hear(event.value)
        if (meter.current) meter.current.value = event.value
        wave.current?.style.setProperty('--level', String(event.value))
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

  // The colours belong to the whole page. Set before it is drawn, so it never appears in the old ones.
  const shown = settingsNow(state)
  const colours = shown?.settings.colours ?? 'gulal'
  useLayoutEffect(() => void (document.documentElement.dataset.colours = colours), [colours])

  // Whatever RT does, show it where it happens.
  const busy = state.rt !== 'idle'
  useEffect(() => {
    if (busy) setTab('talk')
  }, [busy])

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
    const settings = { ...shown!.settings, ...edits }
    if (send({ type: 'save_settings', settings })) dispatch({ kind: 'edited', edits })
  }

  /** Report a yes or no, and remove the question. */
  function answer(id: string, approved: boolean): void {
    send({ type: 'answer', id, approved })
    dispatch({ kind: 'answered', id })
  }

  const look = lookOf(state)
  const wakeWord = shown?.settings.wake_words[0] ?? shown?.recorded_words[0]
  const connected = state.connection === 'open' || demo
  const question = state.questions[0] // The oldest question first.
  const dimmed = question ? 'opacity-25' : '' // Everything except the question steps back.
  const screenOpen = state.screen !== null
  const teaching = state.recording?.status === 'speak' ? state.recording.name : undefined
  const ringing = ringingOf(state)
  const line = state.lines.at(-1)
  const action = newestAction(state)
  const shape = shapeOf({
    look,
    word: teaching,
    time: ringing[0] && clockOf(ringing[0].at),
    asked: question?.tool,
    choosing: state.choice !== null,
    newest: action,
    cannot: line?.cannot === true && line.key >= state.since,
    screen: state.screen,
  })
  // RT does a routine from the moment its name was said until RT is idle again.
  const asked = state.lines.findLast((each) => each.role === 'user')
  const routines = shown?.settings.routines ?? []
  const routine = busy && asked ? routines.find(({ name }) => sameWords(name, asked.text)) : undefined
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
  const choice = state.choice && (
    <Choose
      key={state.choice.id}
      choice={state.choice}
      listening={state.rt === 'listening' || state.talking}
      onChoose={(text) => {
        send({ type: 'choose', id: state.choice!.id, text })
        ;(screenOpen ? title : box).current?.focus() // The clicked button disappears.
      }}
    />
  )
  // The window comes forward by itself when a reminder rings, RT hears its name or asks something. A click
  // or key that was meant for another program must then not lock the PC or start a routine. Nor may the
  // second click on "No" reach what is under the question.
  const { early } = useStill(page, `${ringing.map((each) => each.id + each.at)} ${state.calls} ${question?.id} ${state.choice?.id}`)
  /** Drop what came too early, and all repeats of a key that is held down. Stopping always works. */
  function careful(event: SyntheticEvent): void {
    const { nativeEvent: native } = event
    const unwanted = native instanceof KeyboardEvent ? native.repeat && [' ', 'Enter'].includes(native.key) : early(event)
    if (!unwanted || (event.target as Element).closest('[data-stop]')) return
    event.preventDefault()
    event.stopPropagation()
  }
  // A mouse button that goes down already moves a slider, so waiting for the click would be too late.
  const guarded = { onPointerDownCapture: careful, onMouseDownCapture: careful, onClickCapture: careful, onKeyDownCapture: careful }
  const notices = (
    <>
      <ConnectionNotice connection={state.connection} retryAt={state.retryAt} onRetry={() => link.current?.retry()} />
      <Problems problems={state.problems} onDismiss={(key) => dispatch({ kind: 'dismiss', key })} />
    </>
  )
  const announcer = <Announcer announcements={state.announcements} langOf={(line) => LANG[scriptOf(line)]} />
  const frame = {
    covered: question !== undefined,
    listening: state.rt === 'listening' || state.talking,
    notices: (
      <>
        {reminders}
        {choice}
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
        shape={shape}
        actions={state.actions}
        line={line}
        colours={colours}
        layout={`${tab}/${state.questions.length}/${compact}/${screenOpen}/${state.problems.map((each) => each.key)}/${ringing.length}/${state.choice?.id}/${state.talking}`}
        handle={orb}
      />
      {/* A screen covers everything except RT, so this part fades out completely. */}
      <div
        ref={page}
        className={`relative mx-auto grid h-full max-w-[110rem] grid-cols-1 grid-rows-[auto_auto_minmax(0,1fr)_auto] gap-x-10 px-7 pb-5 transition-opacity duration-300 roomy:grid-cols-[clamp(15rem,22vw,18.75rem)_minmax(0,1fr)_clamp(15rem,22vw,18.75rem)] compact:p-3 ${screenOpen ? 'opacity-0' : ''}`}
      >
        <header className="flex min-h-16 flex-wrap items-center gap-x-5 gap-y-2 py-3 roomy:col-span-3 compact:min-h-0 compact:flex-nowrap compact:gap-x-3 compact:py-0">
          <h1 className="wide text-3xl leading-none font-bold tracking-tight compact:text-lg">RT</h1>
          {!compact && <StateWord look={look} state={state} />}
          {demo && (
            <p className="rounded-full border border-warn/60 px-3 py-0.5 text-sm font-medium text-warn compact:px-2 compact:text-xs">
              {compact ? 'Demo' : 'Demo: nothing here is real'}
            </p>
          )}
          {/* In a narrow window the tabs get a row of their own. */}
          {!compact && (
            <div className="order-last flex w-full justify-center min-[50rem]:order-none min-[50rem]:ml-auto min-[50rem]:w-auto roomy:hidden">
              <Tabs value={tab} onChange={setTab} />
            </div>
          )}
          <div className="ml-auto flex min-w-0 items-center gap-3 min-[50rem]:ml-0 roomy:ml-auto compact:ml-auto compact:gap-2">
            {compact ? (
              <ProviderNote provider={state.provider} />
            ) : (
              <ColourDots value={colours} disabled={!connected || !shown} onChange={(value) => edit({ colours: value })} />
            )}
            <div className="flex shrink-0 gap-2">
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
                disabled={!shown || !state.notebook} // As for Settings. It shows routines too.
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
                disabled={!shown} // Nothing to show until the core has sent the settings.
                aria-label="Settings"
                title="Settings"
                className={TOP_BUTTON}
              >
                <SettingsIcon />
              </button>
            </div>
          </div>
        </header>

        <div className="min-h-0 roomy:col-start-2">{!screenOpen && reminders}</div>

        {compact ? (
          <main className="flex min-h-0 flex-col overflow-clip">
            <div data-orb-slot aria-hidden className="min-h-0 flex-1" />
            <StateLabel look={look} state={state} />
            <Newest look={look} state={state} />
          </main>
        ) : (
          <>
            <aside
              {...guarded}
              data-side="day"
              aria-label="My day"
              className={`${SIDE} ${dimmed} ${tab === 'day' ? 'flex' : 'hidden'} roomy:col-start-1`}
            >
              <MyDay
                notebook={state.notebook}
                routines={routines}
                pc={state.pc}
                running={routine?.name ?? null}
                action={action?.status === 'running' ? action : null}
                connected={connected}
                onRun={(name) => send({ type: 'text', text: name })}
                onStop={() => send({ type: 'stop' })}
                onNotebook={() => dispatch({ kind: 'screen', screen: 'notebook' })}
              />
            </aside>
            <main
              className={`min-h-0 flex-col items-center transition-opacity duration-300 roomy:col-start-2 roomy:row-start-3 roomy:flex ${dimmed} ${tab === 'talk' ? 'flex' : 'hidden'}`}
            >
              <div data-orb-slot className="relative min-h-0 w-full flex-1">
                {look === 'idle' && state.lines.length === 0 && !screenOpen && (
                  <Orbit word={shown?.settings.wake_word_enabled ? wakeWord : undefined} />
                )}
              </div>
              <Detail look={look} state={state} />
              <Conversation lines={state.lines} room={`${ringing.length}/${state.choice?.id}/${state.talking}`} />
              {/* Not while RT asks something, because an example is no answer to it. */}
              {ringing.length === 0 && !state.choice && <Examples onTry={tryExample} />}
            </main>
            <aside
              {...guarded}
              data-side="controls"
              aria-label="Controls"
              className={`${SIDE} ${dimmed} ${tab === 'controls' ? 'flex' : 'hidden'} roomy:col-start-3`}
            >
              <ControlsSide
                pc={state.pc}
                actions={state.actions}
                connected={connected}
                send={send}
                onPeek={(what) => orb.current?.peek(what)}
              />
            </aside>
          </>
        )}

        <footer
          className={`relative z-10 mx-auto flex w-full max-w-2xl flex-col gap-2 pt-2 transition-opacity duration-300 roomy:col-start-2 roomy:row-start-4 ${dimmed}`}
        >
          {!screenOpen && notices}
          {!screenOpen && choice}
          <Talk
            on={state.talking}
            choosing={state.choice !== null}
            word={wakeWord}
            connected={connected}
            wave={wave}
            onEnd={() => send({ type: 'talk', on: false })}
          />
          {!compact && state.provider?.note && (
            <p className="text-center text-sm text-balance text-quiet">{state.provider.note}</p>
          )}
          <CommandBar
            text={text}
            onText={setText}
            onSend={sendText}
            onListen={() => send({ type: 'listen' })}
            onTalk={() => send({ type: 'talk', on: !state.talking })}
            onStop={() => send({ type: 'stop' })}
            rt={state.rt}
            talking={state.talking}
            choosing={state.choice !== null}
            connected={connected}
            box={box}
          >
            {!compact && (
              <AiPicker
                shown={shown}
                provider={state.provider}
                onChoose={(order) => edit({ provider_order: order })}
                onSetUp={() => dispatch({ kind: 'screen', screen: 'settings' })}
              />
            )}
          </CommandBar>
          {!compact && (
            // While reminders ring it only keeps its place, because Stop above it must not move.
            <div {...guarded} className={ringing.length > 0 ? 'invisible' : ''}>
              <Dock
                disabled={!connected}
                onUse={({ tool, args, drawing }) => {
                  if (send({ type: 'use_pc', tool, args })) orb.current?.peek(`icon:${drawing}`)
                }}
              />
            </div>
          )}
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
          routines={routines}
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
          groups={groupsFor(question, state)}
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
      <p className="flex h-10 items-center justify-center gap-2 pb-4 text-sm">
        <StatusMark status={action.status} />
        <span className="truncate">{titleOf(action.tool, action.args)}</span>
        <span className="shrink-0 text-quiet">{STATUS_WORDS[action.status]}</span>
      </p>
    )
  }
  const note = detailOf(look, state)
  if (note) return <p className="h-10 text-center text-sm text-quiet">{note}</p>
  return (
    // Long replies scroll inside this fixed space, so RT keeps its size.
    <p
      tabIndex={line ? 0 : undefined}
      lang={line && LANG[scriptOf(line.text)]}
      className="h-10 overflow-y-auto text-center text-sm leading-5 wrap-anywhere"
    >
      {line?.text}
    </p>
  )
}
