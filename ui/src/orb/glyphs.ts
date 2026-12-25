/**
 * Drawing letters for the orb: one picture holding every letter the orb uses, and the points that
 * make up a word, so that small letters can gather into the shape of a big word.
 */
import type { Script } from '../text'

/** The font list used on canvas. It matches --font-sans in style.css. */
export const FONT = '"Anek Latin", "Anek Gujarati", "Anek Devanagari", "Nirmala UI", sans-serif'

/** The order of scripts everywhere in the orb. Ring 0 is Hindi, 1 is Gujarati and 2 is English. */
export const SCRIPTS: Script[] = ['deva', 'gujr', 'latn']

// Sixteen letters per script, chosen to look different from each other at small sizes.
const LETTERS = [
  [...'अआइएकखगघचजटतधभमह'],
  [...'અઆઇએકખગઘચજટતધભમહ'],
  [...'ABEGKQRSaefgkrty'],
]
export const PER_SCRIPT = 16
const CELL = 64
export const COLUMNS = 8
export const ROWS = 7 // Six rows of letters, and one more for the soft glow.
/** The cell with a soft round spot instead of a letter. It draws the orb's glow. */
export const GLOW_CELL = 48

/** Draw every letter into one picture. The graphics chip then draws the whole orb in one step. */
export function drawAtlas(): HTMLCanvasElement {
  const canvas = document.createElement('canvas')
  canvas.width = CELL * COLUMNS
  canvas.height = CELL * ROWS
  const pen = canvas.getContext('2d')!
  pen.fillStyle = '#fff'
  pen.textAlign = 'center'
  pen.textBaseline = 'alphabetic'
  pen.font = `600 40px ${FONT}`
  LETTERS.flat().forEach((letter, i) => {
    // Centre the letter by its real edges, because Indian letters hang from a line on top.
    const m = pen.measureText(letter)
    const x = ((i % COLUMNS) + 0.5) * CELL
    const y = (Math.floor(i / COLUMNS) + 0.5) * CELL
    pen.fillText(letter, x, y + (m.actualBoundingBoxAscent - m.actualBoundingBoxDescent) / 2)
  })
  // The soft spot, fading to nothing before the edge of its cell.
  const x = ((GLOW_CELL % COLUMNS) + 0.5) * CELL
  const y = (Math.floor(GLOW_CELL / COLUMNS) + 0.5) * CELL
  const soft = pen.createRadialGradient(x, y, 0, x, y, CELL / 2 - 2)
  soft.addColorStop(0, 'rgba(255,255,255,1)')
  soft.addColorStop(0.35, 'rgba(255,255,255,0.42)')
  soft.addColorStop(0.7, 'rgba(255,255,255,0.09)')
  soft.addColorStop(1, 'rgba(255,255,255,0)')
  pen.fillStyle = soft
  pen.fillRect(x - CELL / 2, y - CELL / 2, CELL, CELL)
  return canvas
}

/** Points that form a word, measured from its centre, and the gap between them. */
export interface WordShape {
  points: Float32Array // x, y, x, y, ...
  gap: number
  width: number // The size of the written phrase, so other letters can stay clear of it.
  height: number
}

/** Split words over `count` lines of similar length. */
function toLines(text: string, count: number): string[] {
  const words = text.split(' ')
  const lines: string[] = []
  let rest = text.length
  while (words.length > 0) {
    const goal = rest / Math.max(1, count - lines.length)
    let line = words.shift()!
    // Take another word while that brings the line closer to its fair share.
    while (words.length > 0 && line.length + words[0]!.length / 2 < goal) line += ` ${words.shift()!}`
    lines.push(line)
    rest -= line.length
  }
  return lines
}

/**
 * Find about `count` evenly spaced points on the ink of a phrase, drawn as large as fits.
 *
 * The browser draws the phrase first, so joined letters and vowel signs come out right. Only then
 * is it turned into points.
 */
export function wordShape(text: string, width: number, height: number, count: number): WordShape {
  const canvas = document.createElement('canvas')
  const pen = canvas.getContext('2d', { willReadFrequently: true })!
  const LINE = 1.3 // Room for signs above and below the letters.

  // Try one, two and three lines, and keep whichever allows the largest letters.
  pen.font = `700 100px ${FONT}`
  let lines = [text]
  let size = 0
  let written = 0 // Width of the widest line.
  for (const rows of [1, 2, 3]) {
    const attempt = toLines(text, rows)
    const widest = Math.max(...attempt.map((line) => pen.measureText(line).width), 1)
    const fits = Math.min((100 * width) / widest, height / (LINE * attempt.length))
    if (fits > size * 1.08) [lines, size, written] = [attempt, fits, (widest * fits) / 100]
  }

  canvas.width = Math.ceil(width) + 8
  canvas.height = Math.ceil(height) + 8
  pen.font = `700 ${size}px ${FONT}`
  pen.textAlign = 'center'
  pen.textBaseline = 'middle'
  lines.forEach((line, i) => {
    pen.fillText(line, canvas.width / 2, canvas.height / 2 + (i - (lines.length - 1) / 2) * size * LINE)
  })

  // Count the inked pixels to learn how far apart the points must be.
  const { data } = pen.getImageData(0, 0, canvas.width, canvas.height)
  let ink = 0
  for (let i = 3; i < data.length; i += 4) if (data[i]! > 128) ink++
  const gap = Math.max(1, Math.sqrt(ink / Math.max(1, count)))

  // Walk over the drawing in steps of that gap. Every second row is shifted, which looks smoother.
  const points: number[] = []
  for (let row = 0, y = 0; y < canvas.height; row++, y = row * gap) {
    for (let x = row % 2 ? gap / 2 : 0; x < canvas.width; x += gap) {
      const alpha = data[(Math.floor(y) * canvas.width + Math.floor(x)) * 4 + 3]!
      if (alpha > 128) points.push(x - canvas.width / 2, y - canvas.height / 2)
    }
  }
  return { points: new Float32Array(points), gap, width: written, height: size * LINE * lines.length }
}
