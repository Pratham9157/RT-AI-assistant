/**
 * The pretend core behind the Notebook and the ringing reminders in demo mode. It answers with the
 * same messages as rt/notebook.py, after a short delay like a real one. Nothing is saved.
 */
import type { ClientMessage, NotebookShown, Reminder, RtEvent } from './events'

/** A moment some minutes from now, written as the core does: this PC's clock, without a time zone. */
function inMinutes(minutes: number): string {
  const now = new Date()
  return new Date(now.getTime() + (minutes - now.getTimezoneOffset()) * 60_000).toISOString().slice(0, 19)
}

/** The same, for a time of day some days from now. */
function onDay(days: number, time: string): string {
  return `${inMinutes(days * 1440).slice(0, 10)}T${time}:00`
}

const COMING: Reminder[] = [
  { id: 'tablets', text: 'દવા લેવાની છે', at: onDay(1, '08:00'), repeat: 'daily', rang: false },
  { id: 'call', text: 'Call the electrician about the kitchen light', at: onDay(1, '15:00'), repeat: 'never', rang: false },
  { id: 'rent', text: 'किराया भेजना है', at: onDay(9, '10:30'), repeat: 'weekly', rang: false },
]

// Five at once, as after a weekend. The second one is about as long as a reminder can be.
const RANG: Reminder[] = [
  { id: 'plants', text: 'पौधों को पानी देना है', at: onDay(-3, '18:30'), repeat: 'never', rang: true },
  {
    id: 'bank',
    text: 'બેંકમાં જઈને નવી ચેકબુક લેવાની છે અને મમ્મીની પાસબુકમાં એન્ટ્રી પણ કરાવવાની છે. આધાર કાર્ડ, જૂની પાસબુક અને ફોટા સાથે લઈ જવાનું ભૂલવું નહીં, અને પાછા આવતી વખતે દૂધ, શાક અને ટપાલની ટિકિટ પણ લેતા આવવું.',
    at: onDay(-1, '11:00'),
    repeat: 'never',
    rang: true,
  },
  { id: 'parcel', text: 'Send the parcel to Ahmedabad', at: onDay(-1, '16:00'), repeat: 'never', rang: true },
  { id: 'bill', text: 'बिजली का बिल भरना है', at: inMinutes(-90), repeat: 'never', rang: true },
  { id: 'mother', text: 'મમ્મીને ફોન કરવાનો છે', at: inMinutes(0), repeat: 'never', rang: true },
]

/** Make the pretend core. `kind` is the word after ?demo= in the address, see main.tsx. */
export function pretendNotebook(send: (event: RtEvent) => void, kind: string) {
  const ringing = kind === 'ringing' || kind === 'question'
  let shown: NotebookShown = {
    type: 'notebook',
    notes: [
      { id: 'parking', text: 'I park on level 3' },
      { id: 'sister', text: 'મારી બહેનનો જન્મદિવસ ૧૪ માર્ચે છે' },
    ],
    reminders: [...(ringing ? RANG : []), ...COMING],
  }
  if (kind === 'first-run') shown = { ...shown, notes: [], reminders: [] }

  /** Remember a change and answer with everything, a moment later. */
  function show(changes: Partial<NotebookShown> = {}): void {
    const answer = (shown = { ...shown, ...changes })
    setTimeout(() => send(answer), 150)
  }
  /** All reminders except one. */
  const others = (id: string) => shown.reminders.filter((each) => each.id !== id)

  return {
    show,
    /** Keep a note, like the action of the same name. */
    remember(text: string): void {
      show({ notes: [...shown.notes.filter((each) => each.text !== text), { id: text, text }] })
    },
    /** Add a reminder, or let it ring if its time is now. */
    remind(text: string, minutes: number): void {
      const reminder: Reminder = { id: text, text, at: inMinutes(minutes), repeat: 'never', rang: minutes === 0 }
      show({ reminders: [reminder, ...others(text)] })
    },
    /** Answer a message from the window. Returns false if it belongs to something else. */
    handle(message: ClientMessage): boolean {
      switch (message.type) {
        case 'forget_note':
          show({ notes: shown.notes.filter((each) => each.id !== message.id) })
          return true
        case 'remove_reminder':
          show({ reminders: others(message.id) })
          return true
        case 'snooze_reminder': {
          const later = shown.reminders.filter((each) => each.id === message.id)
          show({ reminders: [...later.map((each) => ({ ...each, rang: false, at: inMinutes(10) })), ...others(message.id)] })
          return true
        }
        default:
          return false
      }
    },
  }
}
