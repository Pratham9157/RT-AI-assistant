/**
 * The pictures RT uses, and which one belongs to what it is doing.
 *
 * Each picture is a line drawing on a 24 by 24 grid, made for this project. The same drawing is used
 * twice: as a small icon on a button or card (icons.tsx), and as the shape that the grains in the
 * middle of the window take (orb/points.ts). So the icon and the big shape always match.
 */
import type { Args } from './events'
import type { Look } from './orb/engine'
import type { ActionCard, Screen } from './state'
import { clockOf } from './time'

const SCREEN = 'M4 4.5h16A1.5 1.5 0 0 1 21.5 6v9.5A1.5 1.5 0 0 1 20 17H4a1.5 1.5 0 0 1-1.5-1.5V6A1.5 1.5 0 0 1 4 4.5Z'
const WINDOW = 'M4 5h16a1.5 1.5 0 0 1 1.5 1.5v11A1.5 1.5 0 0 1 20 19H4a1.5 1.5 0 0 1-1.5-1.5v-11A1.5 1.5 0 0 1 4 5ZM2.5 9.5h19'
const FOLDER = 'M4 5h5l2.5 3H20a1.5 1.5 0 0 1 1.5 1.5v8A1.5 1.5 0 0 1 20 19H4a1.5 1.5 0 0 1-1.5-1.5v-11A1.5 1.5 0 0 1 4 5Z'
const SPEAKER = 'M4 9.5h3.5L12 5.5v13l-4.5-4H4Z'

/** Every drawing. Each separate line starts with a capital M, which orb/points.ts relies on. */
export const DRAWINGS = {
  alert: 'M12 4 3 19.5h18ZM12 10v4.5M12 17v.1',
  bell: 'M12 3.5v1M6.5 16.5V11a5.5 5.5 0 0 1 11 0v5.5l1.5 1.5H5ZM10 20.5h4',
  bin: 'M4 6.5h16M9 6.5V4h6v2.5M6 6.5l1 13.5h10l1-13.5M10 10.5v6M14 10.5v6',
  bolt: 'M13 3 5 13.5h6L10 21l8-10.5h-6Z',
  book: 'M7 3.5h10.5a1.5 1.5 0 0 1 1.5 1.5v14a1.5 1.5 0 0 1-1.5 1.5H7ZM4.5 8H7M4.5 12H7M4.5 16H7M11 8.5h4.5M11 12h4.5',
  box: 'M3.5 8 12 3.5 20.5 8v8L12 20.5 3.5 16ZM3.5 8l8.5 4.5L20.5 8M12 12.5v8',
  calculator:
    'M6.5 3h11A1.5 1.5 0 0 1 19 4.5v15a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 5 19.5v-15A1.5 1.5 0 0 1 6.5 3Z' +
    'M8 6.5h8v3H8ZM8.5 13.5v.1M12 13.5v.1M15.5 13.5v.1M8.5 17v.1M12 17v.1M15.5 17v.1',
  camera:
    'M4.5 7.5h3L9 5h6l1.5 2.5h3A1.5 1.5 0 0 1 21 9v8.5a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5V9a1.5 1.5 0 0 1 1.5-1.5Z' +
    'M12 9.5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7Z',
  check: 'M5 12.5l4.5 4.5L19 7.5',
  close: `${WINDOW}M9.5 11.8l5 5M14.5 11.8l-5 5`,
  cross: 'M7 7l10 10M17 7 7 17',
  dash: 'M6 12h12',
  eye: 'M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12ZM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6Z',
  file: 'M6.5 3h7l5 5v11.5A1.5 1.5 0 0 1 17 21H6.5A1.5 1.5 0 0 1 5 19.5v-15A1.5 1.5 0 0 1 6.5 3ZM13.5 3v5h5M8.5 13h7M8.5 16.5h5',
  folder: FOLDER,
  gear:
    'M10.3 5.6L10.5 2.9L13.5 2.9L13.7 5.6L15.3 6.3L17.3 4.5L19.5 6.7L17.7 8.7L18.4 10.3L21.1 10.5L21.1 13.5L18.4 13.7' +
    'L17.7 15.3L19.5 17.3L17.3 19.5L15.3 17.7L13.7 18.4L13.5 21.1L10.5 21.1L10.3 18.4L8.7 17.7L6.7 19.5L4.5 17.3L6.3 15.3' +
    'L5.6 13.7L2.9 13.5L2.9 10.5L5.6 10.3L6.3 8.7L4.5 6.7L6.7 4.5L8.7 6.3ZM12 9.4a2.6 2.6 0 1 0 0 5.2 2.6 2.6 0 0 0 0-5.2Z',
  globe: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18ZM3 12h18M12 3c5 5 5 13 0 18M12 3c-5 5-5 13 0 18',
  keyboard:
    'M4 6.5h16A1.5 1.5 0 0 1 21.5 8v8a1.5 1.5 0 0 1-1.5 1.5H4A1.5 1.5 0 0 1 2.5 16V8A1.5 1.5 0 0 1 4 6.5Z' +
    'M6.5 10v.1M10 10v.1M14 10v.1M17.5 10v.1M8 14h8',
  larger: 'M14 4h6v6M20 4l-6.5 6.5M10 20H4v-6M4 20l6.5-6.5',
  lock: 'M6.5 10.5h11A1.5 1.5 0 0 1 19 12v7a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 5 19v-7a1.5 1.5 0 0 1 1.5-1.5ZM8 10.5v-3a4 4 0 0 1 8 0v3M12 14.5V17',
  mic: 'M12 3a3 3 0 0 0-3 3v5a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3ZM5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21',
  more: 'M6 9.5l6 6 6-6',
  music: 'M8.5 17.5V5.5l11-2v12M8.5 17.5a2.7 2.7 0 1 1-2.7-2.7 2.7 2.7 0 0 1 2.7 2.7ZM19.5 15.5a2.7 2.7 0 1 1-2.7-2.7 2.7 2.7 0 0 1 2.7 2.7Z',
  next: 'M5.5 5.5v13l9-6.5ZM18 5.5v13',
  no: 'M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16ZM6.5 6.5l11 11',
  note: 'M5 4h14v11l-5 5H5ZM14 20v-5h5M8.5 8.5h7M8.5 12h4',
  pc: `${SCREEN}M12 17v3.5M8 20.5h8`,
  picture:
    'M5 4h14a1.5 1.5 0 0 1 1.5 1.5v13A1.5 1.5 0 0 1 19 20H5a1.5 1.5 0 0 1-1.5-1.5v-13A1.5 1.5 0 0 1 5 4Z' +
    'M3.5 16l4.5-4.5 4 4 3-3 5.5 5.5M15.5 7.5a1 1 0 1 0 0 2 1 1 0 0 0 0-2Z',
  play: 'M4.5 5.5v13l8.5-6.5ZM16 6v12M20 6v12', // Play and pause are one key.
  pointer: 'M5.5 3.5l13 8-5.8 1.4-3 5.6Z',
  power: 'M12 3v8M7 6.3a8 8 0 1 0 10 0',
  previous: 'M18.5 5.5v13l-9-6.5ZM6 5.5v13',
  question: 'M8.5 9a3.5 3.5 0 1 1 5 3.2c-1 .6-1.5 1.2-1.5 2.3M12 18v.1',
  hear: 'M8 5.5v13l10.5-6.5Z',
  running: 'M12 4a8 8 0 1 1-8 8',
  search: 'M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13ZM15.5 15.5l5 5',
  send: 'M12 19V5M6 11l6-6 6 6',
  smaller: 'M20 10h-6V4M14 10l6.5-6.5M4 14h6v6M10 14l-6.5 6.5',
  sort: `${FOLDER}M8.5 13.5h7M13 11l2.5 2.5L13 16`,
  speaker: `${SPEAKER}M15 9.5a3.8 3.8 0 0 1 0 5M17.8 6.8a8 8 0 0 1 0 10.4`,
  silent: `${SPEAKER}M15.5 9.5l5 5M20.5 9.5l-5 5`,
  talk: 'M3 10v4M7.5 6.5v11M12 3.5v17M16.5 6.5v11M21 10v4',
  sun:
    'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8ZM12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4' +
    'M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4',
  terminal: `${SCREEN}M6.5 8.5l3 2.5-3 2.5M12 13.5h4.5M8 20.5h8`,
  video: `${SCREEN}M10 8v5.5l5-2.75ZM8 20.5h8`,
  window: WINDOW,
} as const

export type Drawing = keyof typeof DRAWINGS

/** The drawing for each action. One that is missing here gets a lightning bolt. */
const OF_TOOL: Record<string, Drawing> = {
  open_app: 'window',
  open_settings: 'pc',
  search_spotify: 'search',
  close_app: 'close',
  focus_window: 'window',
  arrange_window: 'window',
  list_windows: 'window',
  set_volume: 'speaker',
  change_volume: 'speaker',
  mute: 'silent',
  set_brightness: 'sun',
  change_brightness: 'sun',
  browser: 'globe',
  close_tab: 'globe',
  media_control: 'play',
  take_screenshot: 'camera',
  system_status: 'pc',
  lock_pc: 'lock',
  power: 'power',
  cancel_power: 'power',
  run_command: 'terminal',
  read_screen: 'eye',
  look_at_window: 'eye',
  click: 'pointer',
  scroll: 'pointer',
  type_text: 'keyboard',
  type_and_enter: 'keyboard',
  search_web: 'search',
  open_website: 'globe',
  read_web_page: 'globe',
  play_youtube: 'video',
  find_files: 'search',
  list_folder: 'folder',
  create_folder: 'folder',
  read_document: 'file',
  open_file: 'file',
  create_file: 'file',
  copy_file: 'file',
  move_or_rename: 'sort',
  delete_file: 'bin',
  preview_organise_folder: 'sort',
  organise_folder: 'sort',
  remember: 'note',
  forget: 'note',
  set_reminder: 'bell',
  list_reminders: 'bell',
  reminder_done: 'bell',
  remove_reminder: 'bell',
}

/** The drawing for one action. */
export function drawingOf(tool: string, args: Args = {}): Drawing {
  if (tool === 'mute' && args.on === false) return 'speaker'
  return Object.hasOwn(OF_TOOL, tool) ? OF_TOOL[tool]! : 'bolt'
}

/** What the grains form: a drawing, some written words, or '' for the shape that belongs to RT's state. */
export type Shape = `icon:${Drawing}` | `text:${string}` | ''

/** What an action leaves behind, for the moment when RT talks about it: a value if there is one. */
function outcomeOf({ tool, args, status }: ActionCard): Shape {
  if (status === 'failed') return 'icon:cross'
  if (status !== 'done') return 'icon:no'
  if ((tool === 'set_volume' || tool === 'set_brightness') && typeof args.percent === 'number') return `text:${args.percent}%`
  if (tool === 'set_reminder' && typeof args.at === 'string' && args.at) return `text:${clockOf(args.at)}`
  if (tool === 'mute') return `icon:${drawingOf(tool, args)}`
  return 'icon:check'
}

interface Now {
  look: Look
  word?: string // A wake word that is being recorded.
  time?: string // Of the reminder that rang, if there is one.
  asked?: string // The action of the open question.
  choosing?: boolean // True while RT asks how to go on.
  newest: ActionCard | null // The newest action of the present request.
  cannot: boolean // True if RT's newest words say that it cannot do something.
  screen: Screen
}

/** Choose what the grains form right now. */
export function shapeOf({ look, word, time, asked, choosing, newest, cannot, screen }: Now): Shape {
  if (word) return `text:${word}`
  if (asked) return `icon:${drawingOf(asked)}`
  if (choosing) return 'icon:question'
  switch (look) {
    case 'acting':
      return newest ? `icon:${drawingOf(newest.tool, newest.args)}` : ''
    case 'speaking':
      if (cannot) return 'icon:no'
      return newest ? outcomeOf(newest) : time ? `text:${time}` : ''
    case 'ringing':
      return time ? `text:${time}` : 'icon:bell'
    case 'idle':
      return screen === 'settings' ? 'icon:gear' : screen === 'notebook' ? 'icon:book' : ''
    default:
      return ''
  }
}

/** The part of the window that shows the effect of an action. The grains fly there when it is done. */
export function spotOf(tool: string): string {
  if (['set_volume', 'change_volume', 'mute', 'media_control'].includes(tool)) return 'sound'
  if (tool === 'set_brightness' || tool === 'change_brightness') return 'light'
  if (/reminder/.test(tool)) return 'reminders'
  if (tool === 'remember' || tool === 'forget') return 'notes'
  return 'did'
}
