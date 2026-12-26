/**
 * The frame around a screen that covers the window: Settings and the Notebook.
 *
 * RT stays visible beside it when there is room. It is a native modal dialog like the approval.
 * The browser puts the newest dialog on top, so a question that arrives while a screen is open always
 * wins, and gives the focus back afterwards.
 */
import { motion } from 'motion/react'
import { useLayoutEffect, useRef, type KeyboardEvent, type ReactNode, type RefObject, type SyntheticEvent } from 'react'
import { FailedIcon, MicIcon } from '../icons'

/** What App.tsx gives to every screen. */
export interface ScreenFrame {
  covered: boolean // True during a question. This screen then fades out behind it.
  listening: boolean // True while the microphone is on.
  notices: ReactNode // What the user must see now, and would otherwise be hidden behind this screen.
  title: RefObject<HTMLHeadingElement | null>
  opener: RefObject<HTMLButtonElement | null> // Gets the focus when this screen closes.
}

interface ScreenProps extends ScreenFrame {
  name: string
  closing: string // What the closing button is called for screen readers.
  onClose: () => void
  onEscape?: () => void // If Escape should do something else first.
  scroller?: RefObject<HTMLDivElement | null> // The part that scrolls, for a screen that watches it.
  children: ReactNode
}

/** One screen. */
export function Screen(props: ScreenProps) {
  const { covered, listening, notices, title, opener, name, closing, onClose, onEscape = onClose, scroller, children } = props
  const dialog = useRef<HTMLDialogElement>(null)

  // Open above the window, which the browser then disables. The title gets the focus, so a screen
  // reader says where the user is, and pressing Enter by accident changes nothing.
  useLayoutEffect(() => {
    const element = dialog.current!
    element.showModal()
    title.current!.focus()
    return () => {
      element.close()
      opener.current?.focus()
    }
  }, [])

  /** React removes the dialog, not the browser. */
  function escape(event: SyntheticEvent): void {
    event.preventDefault()
    onEscape()
  }

  /** Handle the Escape key, unless it is held down or belongs to a word being typed. */
  function keyDown(event: KeyboardEvent): void {
    if (event.key !== 'Escape' || event.nativeEvent.isComposing) return
    if (event.repeat) event.preventDefault()
    else escape(event)
  }

  return (
    <dialog
      ref={dialog}
      aria-labelledby="screen-title"
      onKeyDown={keyDown}
      onCancel={escape}
      // During a question this screen fades out, because RT shows the picture of the action behind it.
      className={`flex h-dvh max-h-none w-full max-w-none flex-col bg-page text-ink transition-opacity duration-300 backdrop:bg-transparent lg:bg-transparent ${
        covered ? 'opacity-0' : ''
      }`}
    >
      <header className="flex min-h-16 items-center gap-4 px-8 py-3 max-lg:border-b max-lg:border-seam compact:min-h-0 compact:gap-2 compact:px-3 compact:py-2">
        <h2
          id="screen-title"
          ref={title}
          tabIndex={-1}
          className="wide shrink-0 text-3xl leading-tight font-bold tracking-tight outline-none compact:text-base"
        >
          {name}
        </h2>
        {/* RT may be hidden here, and the user must always know when RT listens. */}
        <p className="flex min-w-0 flex-1 items-center gap-2 text-warn compact:text-sm">
          {listening && (
            <>
              <MicIcon className="size-5 shrink-0" />
              <span>
                Listening<span className="compact:sr-only">. The microphone is on.</span>
              </span>
            </>
          )}
        </p>
        <button
          type="button"
          onClick={onClose}
          aria-label={closing}
          title="Close"
          className="grid size-10 shrink-0 place-items-center rounded-full border border-seam bg-plate hover:bg-raised compact:size-8"
        >
          <FailedIcon />
        </button>
      </header>

      <div className="min-h-0 flex-1 lg:grid lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <div data-orb-slot aria-hidden className="hidden lg:block" />
        <motion.div
          // From above, never from below: a reminder's buttons would pass under the "Yes" of a question.
          initial={{ opacity: 0, y: -20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ type: 'spring', stiffness: 260, damping: 30 }}
          className="flex h-full min-h-0 flex-col lg:mr-7 lg:h-[calc(100%-1.75rem)] lg:rounded-4xl lg:border lg:border-seam lg:bg-page/85"
        >
          {/* Above the scrolling part, so it is seen wherever the user is. Only a visible notice has an
              icon, and only then does it need space around it. */}
          <div className="px-8 has-[svg]:py-3 compact:px-3 compact:has-[svg]:py-2">
            <div className="mx-auto flex max-w-2xl flex-col gap-2">{notices}</div>
          </div>
          {/* `relative` keeps hidden texts for screen readers inside, or they would stretch the dialog. */}
          <div ref={scroller} className="relative min-h-0 flex-1 overflow-y-auto px-7 py-7 compact:px-3 compact:py-3">
            <div className="mx-auto flex max-w-2xl flex-col gap-5 compact:gap-4">{children}</div>
          </div>
        </motion.div>
      </div>
    </dialog>
  )
}
