/**
 * Turns an action such as open_app {"name": "chrome"} into plain words such as "Opening Chrome".
 *
 * These titles are only for the action cards. Approvals show the exact action and arguments
 * instead, because a friendly summary could leave out something important.
 */
import type { Args } from './events'

// {x} is replaced by argument x. {x^} also gives it a capital letter, for app names.
// An action missing from this list still works: see titleOf.
const TITLES: Record<string, string> = {
  // Apps and windows
  open_app: 'Opening {name^}',
  close_app: 'Closing {name^}',
  open_settings: 'Opening Windows Settings: {page}',
  search_spotify: 'Searching Spotify for {query}',
  focus_window: 'Switching to {name^}',
  arrange_window: 'Changing the {name^} window: {action}',
  list_windows: 'Checking which windows are open',
  // Sound, screen and power
  set_volume: 'Setting the volume to {percent}%',
  change_volume: 'Changing the volume by {by}',
  mute: 'Turning mute {on}',
  set_brightness: 'Setting the brightness to {percent}%',
  change_brightness: 'Changing the brightness by {by}',
  browser: 'Browser: {action}',
  close_tab: 'Closing the tab {window}',
  media_control: 'Media: {action}',
  take_screenshot: 'Taking a screenshot',
  system_status: 'Checking this PC',
  lock_pc: 'Locking the PC',
  power: 'Power: {action}',
  cancel_power: 'Cancelling the shutdown',
  run_command: 'Running a command: {purpose}',
  // Using other windows
  read_screen: 'Reading {window}',
  click: 'Clicking {control} in {window}',
  type_text: 'Typing into {control} in {window}',
  type_and_enter: 'Typing into {control} in {window}, then Enter',
  scroll: 'Scrolling {window}: {to}',
  look_at_window: 'Looking at {name^}',
  // Web
  search_web: 'Searching the web for {query}',
  open_website: 'Opening {url}',
  play_youtube: 'Playing {query} on YouTube',
  read_web_page: 'Reading {url}',
  // Files and folders
  find_files: 'Looking for {name}',
  list_folder: 'Looking in {folder}',
  read_document: 'Reading {path}',
  open_file: 'Opening {path}',
  create_file: 'Creating {path}',
  create_folder: 'Creating the folder {path}',
  move_or_rename: 'Moving {source} to {destination}',
  copy_file: 'Copying {source}',
  delete_file: 'Moving {path} to the Recycle Bin',
  preview_organise_folder: 'Planning how to organise {folder}',
  organise_folder: 'Organising {folder}',
  // Notes and reminders
  remember: 'Remembering: {text}',
  forget: 'Forgetting: {text}',
  set_reminder: 'Setting a reminder: {text}',
  list_reminders: 'Checking your reminders',
  reminder_done: 'Putting away the reminder: {text}', // One that repeats rings again.
  remove_reminder: 'Deleting the reminder for good: {text}',
}

/** Shorten one argument for a title. The card's details always hold the full value. */
function short(value: unknown): string {
  if (typeof value === 'boolean') return value ? 'on' : 'off'
  let text = typeof value === 'string' ? value : JSON.stringify(value)
  // "https://www." is the same for most pages, and choices such as "shut_down" are not words.
  text = text.replace(/^https?:\/\/(www\.)?/i, '').replace(/^[a-z]+(_[a-z]+)+$/, (name) => name.replaceAll('_', ' '))
  // For a file, its name says more than the folders before it.
  if (/^([a-z]:|~|\\)?[\\/]/i.test(text)) text = text.split(/[\\/]/).filter(Boolean).at(-1) ?? text
  const letters = [...text] // Splits by whole characters, so an emoji is never cut in half.
  return letters.length > 40 ? `${letters.slice(0, 40).join('')}…` : text
}

/** "set_volume" becomes "Set volume". */
export function nameOfTool(tool: string): string {
  const words = tool.replace(/[_-]+/g, ' ').trim()
  return words.charAt(0).toUpperCase() + words.slice(1)
}

/** Describe an action in plain words. */
export function titleOf(tool: string, args: Args): string {
  const title = Object.hasOwn(TITLES, tool) ? TITLES[tool] : undefined
  const needed = [...(title ?? '').matchAll(/\{(\w+)\^?\}/g)].map((m) => m[1]!)
  if (title && needed.every((key) => args[key] != null && args[key] !== '')) {
    return title.replace(/\{(\w+)(\^?)\}/g, (_, key: string, capital: string) => {
      const text = short(args[key])
      return capital ? text.charAt(0).toUpperCase() + text.slice(1) : text
    })
  }
  // An unknown action, or one with an argument missing: its own name plus its first simple value.
  const first = Object.values(args).find((v) => typeof v === 'string' || typeof v === 'number')
  return first === undefined || first === '' ? nameOfTool(tool) : `${nameOfTool(tool)}: ${short(first)}`
}
