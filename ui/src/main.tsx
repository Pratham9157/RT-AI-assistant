/**
 * Starts the window. This is the only place that chooses between the real core and the demo.
 */
import { createRoot } from 'react-dom/client'
import { App } from './App'
import { connect, takeToken } from './connection'
import { startDemo } from './demo'
import './style.css'

// Take the secret out of the address first, before anything else can read or show it.
const token = takeToken()
// ?demo plays the story, ?demo=first-run also greets a new user, and ?demo=no-voice has no microphone.
// ?demo=ringing shows five reminders that rang, and ?demo=question also asks something at once.
// ?demo=choice asks which account to use, and ?demo=talk is an open conversation in which nobody speaks.
// ?demo=long goes on after eight exchanges (?demo=long-4 shows only the first four), and ?demo=task asks for
// a yes that covers a whole task.
const demo = new URLSearchParams(location.search).get('demo')

// The demo never receives the secret and never calls connect(), so it cannot reach the core.
const root = createRoot(document.getElementById('root')!)
root.render(
  demo === null ? (
    <App demo={false} start={(listener) => connect(token, listener)} />
  ) : (
    <App demo start={(listener) => startDemo(listener, demo)} />
  ),
)
