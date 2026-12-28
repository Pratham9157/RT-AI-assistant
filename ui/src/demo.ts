/**
 * Demo mode (?demo): plays a scripted story that shows every state and every kind of message.
 *
 * It exists so anyone can see RT's window without installing the core. It uses made-up data, never
 * opens a connection, and the window shows a "Demo" label the whole time.
 */
import type { Link, Listener } from './connection'
import { pretendNotebook } from './demoNotebook'
import { pretendPc } from './demoPc'
import { pretendSettings } from './demoSettings'
import type { Action, Approval, Args, RtState } from './events'

/** What was said before ?demo=long begins: long and short, three languages, as in daily use. */
const EARLIER: [asked: string, answer: string, cannot?: boolean][] = [
  ['ક્રોમ ખોલો', 'ખોલી દીધું.'],
  ['To.', 'Sorry, I didn’t catch what you meant by “To.” What would you like me to do?'],
  [
    'ગુજરાતીમાં મને એક કાવત બોલીને બતાવો',
    'ચોક્કસ, હું તમને એક નાની કવિતા સંભળાવી રહ્યો છું. સૂરજ ઊગે પૂરબમાં, પંખી ગાય ગીત મીઠાં, હસતાં રહો, પ્રેમ વહાવો, જીવન બને સુંદર ગીત.',
  ],
  ['पंखा चालू कर दो', 'यह काम मुझसे नहीं हो सकता: पंखा चालू करना। कारण: RT सिर्फ़ इस PC को चलाता है।', true],
  [
    'Find the electricity bill I downloaded last month and tell me how much it is',
    'I found it: Torrent_Power_Electricity_Bill_November_2026_Consumer_No_100482291_final_signed(2).pdf in Downloads. The amount is ₹2,340, and it is due on 4 January.',
  ],
  ['आवाज़ थोड़ी कम करो', 'हो गया, आवाज़ अब चालीस प्रतिशत है।'],
  ['Thanks', 'Any time!'],
  [
    'કાલે સવારે આઠ વાગ્યે મમ્મીને ફોન કરવાનું યાદ કરાવજે, અને what is the difference between a virus and bacteria?',
    'સારું, કાલે સવારે આઠ વાગ્યે યાદ કરાવીશ. Bacteria એક જ કોષના જીવ છે અને જાતે જીવી શકે છે, જ્યારે virus ઘણો નાનો હોય છે અને બીજા જીવના કોષમાં જ વધે છે. તેથી antibiotics ફક્ત bacteria સામે કામ કરે છે, virus સામે નહીં. શરદી અને flu virus થી થાય છે.',
  ],
]

/** Thrown inside the script to leave it when the demo stops or restarts. */
class Stopped extends Error {}

/** Start the demo. It offers the same functions as a real connection. See main.tsx for `kind`. */
export function startDemo(listener: Listener, kind: string): Link {
  const settings = pretendSettings(listener.onEvent, kind)
  const notebook = pretendNotebook(listener.onEvent, kind)
  const pc = pretendPc(listener.onEvent)
  let run = 0 // Goes up on every stop, so an older script notices that it is no longer wanted.
  let ids = 0
  let answerQuestion: ((approved: boolean) => void) | null = null
  let choose: ((text: string) => void) | null = null

  /** Play the whole story again and again, until stopped. */
  async function play(): Promise<void> {
    const mine = ++run
    const { onEvent } = listener

    /** Wait, then stop the script if the demo was stopped in the meantime. */
    const wait = async (seconds: number) => {
      // The story also waits while a new user is being welcomed or a wake word is recorded.
      do await new Promise((resolve) => setTimeout(resolve, seconds * 1000))
      while (mine === run && settings.busy())
      if (mine !== run) throw new Stopped()
    }
    /** Change RT's state. */
    const be = (state: RtState) => onEvent({ type: 'state', state })
    /** Add a line of conversation. */
    const say = (role: 'user' | 'rt', text: string, cannot = false) => onEvent({ type: 'message', role, text, cannot })

    /** Send made-up loudness that rises and falls like speech. */
    const sound = async (seconds: number) => {
      for (let t = 0; t < seconds; t += 0.05) {
        const syllables = Math.abs(Math.sin(t * 9)) * (0.55 + 0.45 * Math.sin(t * 2.3))
        onEvent({ type: 'level', value: 0.08 + 0.85 * syllables })
        await wait(0.05)
      }
      onEvent({ type: 'level', value: 0 })
    }
    /** The user speaks, and RT shows what it heard. */
    const hear = async (text: string) => {
      be('listening')
      await sound(2.4)
      say('user', text)
      await wait(0.3)
      be('thinking')
      await wait(4)
    }
    /** RT replies aloud. */
    const reply = async (text: string, cannot = false) => {
      say('rt', text, cannot)
      be('speaking')
      await sound(1.5 + text.length * 0.07)
      be('idle')
      await wait(2)
    }
    /** Pretend to run one action. */
    const act = async (tool: string, args: Args, result: string, status: Action['status'] = 'done', id = `demo-${++ids}`) => {
      const action = { type: 'action', id, tool, args } as const
      be('acting')
      onEvent({ ...action, status: 'running', result: '' })
      await wait(2.4)
      if (status === 'done') pc.apply(tool, args)
      onEvent({ ...action, status, result })
      await wait(0.9)
    }
    /** Ask first, and return the answer. Without one, the demo answers by itself after some seconds. */
    const ask = async (tool: string, args: Args, reason: Approval['reason'], result: string, usual: boolean, patience = 7) => {
      const id = `demo-${++ids}`
      be('asking')
      // As in the core: of all actions, only those in another window can be allowed for the whole task.
      const whole_task = tool === 'click'
      onEvent({ type: 'approval', id, tool, args, reason, dangerous: !whole_task, by_click: false, whole_task, expires_in: 60 })
      const approved = await new Promise<boolean>((resolve) => {
        answerQuestion = resolve
        setTimeout(resolve, patience * 1000, usual)
      })
      answerQuestion = null
      if (mine !== run) throw new Stopped()
      onEvent({ type: 'approval_closed', id, approved })
      if (approved) await act(tool, args, result, 'done', id)
      else onEvent({ type: 'action', id, tool, args, status: 'denied', result: '' })
      return approved
    }

    /** Ask how to go on, and return the answer. Without one, the demo gives the usual answer by itself. */
    const pick = async (question: string, choices: string[], usual: string, patience = 7) => {
      const id = `demo-${++ids}`
      be('asking')
      onEvent({ type: 'choice', id, question, choices, outside_text: kind === 'choice', expires_in: 180 })
      const chosen = await new Promise<string>((resolve) => {
        choose = resolve
        setTimeout(resolve, patience * 1000, usual)
      })
      choose = null
      if (mine !== run) throw new Stopped()
      onEvent({ type: 'choice_closed', id })
      return chosen
    }

    const accounts = ['asha@home.example', 'asha@work.example', 'Use another account']
    try {
      if (kind === 'ringing') return // Only the reminders, without a story.
      if (kind === 'talk') return onEvent({ type: 'talking', on: true })
      // With all that can appear around it, for the tests of the layout.
      if (kind === 'choice') onEvent({ type: 'talking', on: true })
      if (kind === 'choice') await pick('કયું એકાઉન્ટ ખોલું? There are three of them.', accounts, accounts[0]!, 60)
      if (kind === 'task') await ask('click', { window: 'YouTube - Edge', control: 'Search' }, 'risky', 'Clicked.', false, 60)
      if (kind.startsWith('long')) {
        // "long-4" stops after the fourth one, to look at it alone.
        const only = Number(kind.split('-')[1])
        for (const each of EARLIER.slice(0, only || undefined)) {
          say('user', each[0])
          say('rt', each[1], each[2])
        }
        if (only) return
        notebook.remind('ચા ઉતારવાની છે', 1) // As a timer, see Countdown.tsx.
        await wait(5)
        await hear('यूट्यूब पर वो पुराना गाना चलाओ जो मैंने कल सुना था, और थोड़ी आवाज़ बढ़ा दो')
        await act('read_screen', { window: 'YouTube - Edge' }, 'History, 14 videos')
        await act('play_youtube', { query: 'Lag Ja Gale - Lata Mangeshkar' }, 'Playing.')
        await act('set_volume', { percent: 65 }, 'The volume is 65%.')
        await reply('“लग जा गले” चल रहा है, लता मंगेशकर की आवाज़ में। आवाज़ अब पैंसठ प्रतिशत है। कल आपने इसके बाद दो और गाने सुने थे: “अजीब दास्ताँ है ये” और “प्यार किया तो डरना क्या”। इन्हें भी लाइन में लगा दूँ?')
        return notebook.remind('ચા ઉતારવાની છે', 0)
      }
      if (kind === 'question') await ask('delete_file', { path: 'C:\\Users\\Demo\\notes.txt' }, 'risky', 'Moved to the Recycle Bin.', false, 60)
      for (;;) {
        // Gujarati: open an app.
        onEvent({ type: 'provider', name: 'Claude Code', note: '' })
        be('idle')
        await wait(3)
        await hear('ક્રોમ ખોલો')
        await act('open_app', { name: 'chrome' }, 'Chrome is open.')
        await reply('ક્રોમ ખુલી ગયું છે. બીજું કંઈ કરું?')

        // Hindi: turn the volume down. The dial follows.
        await hear('आवाज़ चालीस कर दो')
        await act('set_volume', { percent: 40 }, 'The volume is 40%.')
        await reply('आवाज़ अब चालीस प्रतिशत है।')

        // An open conversation: no wake word is needed any more. RT asks which account it should use.
        onEvent({ type: 'talking', on: true })
        await wait(1.5)
        await hear('મારું જીમેલ ખોલો')
        await act('open_website', { url: 'https://mail.google.com' }, 'Opened in the browser.')
        await act('read_screen', {}, 'Choose an account')
        const account = await pick('બે એકાઉન્ટ છે. કયું ખોલું?', accounts, 'બીજું વાળું')
        const clicked = await ask('click', { window: 'Google - Edge', control: account }, 'risky', 'Clicked.', true)
        await reply(clicked ? 'જીમેલ ખુલી ગયું છે.' : 'સારું, મેં કંઈ દબાવ્યું નથી.')
        onEvent({ type: 'talking', on: false })
        await wait(2)

        // Hindi: find a file, switch to another AI, and delete after asking.
        await hear('मेरी पुरानी रिपोर्ट ढूँढकर हटा दो')
        onEvent({
          type: 'provider',
          name: 'Gemini',
          note: 'Claude Code reached its limit, so Gemini is continuing.',
        })
        await act('find_files', { name: 'रिपोर्ट' }, 'Found 1 file: रिपोर्ट मसौदा 2.docx')
        const deleted = await ask(
          'delete_file',
          { path: 'C:\\Users\\Demo\\Documents\\रिपोर्ट मसौदा 2.docx' },
          'risky',
          'Moved to the Recycle Bin.',
          true,
        )
        await reply(deleted ? 'हो गया। पुरानी रिपोर्ट अब रीसायकल बिन में है।' : 'ठीक है, मैंने कुछ नहीं हटाया।')

        // English: a web page fails once, then RT has read outside text and must ask.
        await hear('Read the recipe on example.com and save it on my Desktop')
        await act('read_web_page', { url: 'https://example.com/recipe' }, 'The page took too long to answer.', 'failed')
        onEvent({ type: 'error', text: 'example.com did not answer. RT is trying once more.' })
        await act('read_web_page', { url: 'https://example.com/recipe' }, 'Read 420 words about lemon rice.')
        const saved = await ask(
          'create_file',
          { path: 'C:\\Users\\Demo\\Desktop\\lemon rice.txt', content: 'Lemon rice\n\n1. Cook the rice.\n2. Add lemon.' },
          'after_untrusted_text',
          'Saved.',
          false,
        )
        await reply(
          saved
            ? 'The recipe for lemon rice is on your Desktop.'
            : 'The recipe is lemon rice. I did not save it, because the answer was no.',
        )

        // English: tidy up a folder. RT looks first, so the question can say what will happen.
        const folder = 'C:\\Users\\Demo\\Downloads'
        await hear('Tidy up my Downloads folder')
        await act(
          'preview_organise_folder',
          { folder },
          'Images: 9 (beach.jpg, menu.png, ...)\nDocuments: 7 (bill.pdf, ...)\nVideos: 3 (birthday.mp4, ...)\nPrograms: 4 (setup.exe, ...)',
        )
        const tidy = await ask('organise_folder', { folder }, 'after_untrusted_text', 'Sorted 23 files.', true, 9)
        await reply(tidy ? 'Done. Your 23 files are in 4 folders now.' : 'All right. I moved nothing.')

        // Gujarati: a routine, which is several actions with one short phrase.
        await hear('કામ શરૂ')
        await act('open_website', { url: 'https://mail.google.com' }, 'Opened in the browser.')
        await act('mute', { on: true }, 'The sound is off.')
        await reply('ઈમેલ ખુલ્લો છે અને અવાજ બંધ છે. કામ શરૂ કરો!')

        // Hindi: something that RT cannot do. It says so plainly, with the reason.
        await hear('पंखा चालू कर दो')
        await reply('यह काम मुझसे नहीं हो सकता: पंखा चालू करना। कारण: RT सिर्फ़ इस PC को चलाता है।', true)

        // Hindi: look at a picture, and remember something. RT asks before each picture, and then also before
        // the note, because a picture can contain text from others.
        await hear('इस फ़ोटो में गाड़ी कहाँ खड़ी है? याद रखना।')
        const picture = { name: 'IMG_2041.jpg', app: 'photos', question: 'Where is the car parked?' }
        if (await ask('look_at_window', picture, 'risky', 'The sign says level 3.', true)) {
          const car = 'गाड़ी लेवल 3 पर खड़ी है'
          const kept = await ask('remember', { text: car }, 'after_untrusted_text', 'RT will remember it.', true)
          if (kept) notebook.remember(car)
          await reply(kept ? `${car}। यह याद रहेगा।` : `${car}। मैंने इसे नोट नहीं किया।`)
        } else await reply('ठीक है, मैंने फ़ोटो नहीं देखी।')

        // Gujarati: a reminder. In the demo, two minutes pass quickly.
        await hear('બે મિનિટ પછી ચા ઉતારવાનું યાદ કરાવજે')
        await act('set_reminder', { text: 'ચા ઉતારવાની છે', at: '', in_minutes: 2, repeat: 'never' }, 'RT will say this.')
        notebook.remind('ચા ઉતારવાની છે', 2)
        await reply('સારું, બે મિનિટ પછી યાદ કરાવીશ.')
        await wait(3)
        notebook.remind('ચા ઉતારવાની છે', 0)
        await wait(0.5)
        be('speaking')
        await sound(3)
        be('idle')
        await wait(12)
      }
    } catch (error) {
      if (!(error instanceof Stopped)) throw error
    }
  }

  listener.onConnection('demo', null)
  settings.show()
  notebook.show()
  pc.show()
  void play()

  return {
    /** React to the viewer's buttons without pretending that anything real happened. */
    send(message) {
      if (settings.handle(message) || notebook.handle(message) || pc.handle(message)) return true
      if (message.type === 'answer') answerQuestion?.(message.approved)
      else if (message.type === 'choose') choose?.(message.text)
      else if (message.type === 'text' && choose) choose(message.text)
      else if (message.type === 'talk') listener.onEvent({ type: 'talking', on: message.on })
      else if (message.type === 'try_voice') {
        listener.onEvent({ type: 'state', state: 'speaking' })
        setTimeout(() => listener.onEvent({ type: 'state', state: 'idle' }), 4000)
      }
      else if (message.type === 'stop') {
        run++ // Ends the script at its next step.
        listener.onEvent({ type: 'state', state: 'idle' })
        listener.onEvent({ type: 'error', text: 'Demo stopped. Reload the page to play it again.' })
      } else if (message.type === 'resize') {
        // A web page cannot resize the browser, so say how to see the other layout instead.
        const [size, view] = message.small ? ['smaller', 'small'] : ['bigger', 'full']
        const text = `The demo cannot resize this window. Make it ${size} yourself to see the ${view} view.`
        listener.onEvent({ type: 'error', text })
      } else {
        listener.onEvent({ type: 'error', text: 'This is only a demo, so RT cannot hear or do anything.' })
      }
      return true
    },
    /** Nothing to reconnect to. */
    retry() {},
    /** End the script. */
    close() {
      run++
      settings.handle({ type: 'stop' })
    },
  }
}
