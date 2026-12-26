/**
 * Turns a drawing or some written words into points, so that grains can form them.
 *
 * Points are given from -1 to 1 around the centre, with y upwards, one after the other: x, y, x, y.
 */
import { DRAWINGS, type Drawing, type Shape } from '../shapes'

/** The fonts for written words. The Indian fonts have no digits or Latin letters of their own. */
export const FONT = "'Anek Latin', 'Anek Devanagari', 'Anek Gujarati', 'Nirmala UI', sans-serif"

const PEN = 0.62 // Half the width of a line, on the 24 by 24 grid of the drawings.
const STEP = 0.05 // How close together the points along a line are.
const ASK = 10 // The browser is asked for every tenth place only, because each answer takes it a while.

/** Points along every line of a drawing. */
function fromDrawing(name: Drawing): number[] {
  const points: number[] = []
  const line = document.createElementNS('http://www.w3.org/2000/svg', 'path')
  for (const part of DRAWINGS[name].split(/(?=M)/)) {
    line.setAttribute('d', part)
    const length = line.getTotalLength()
    // A dot is a very short line. It needs as many points as a round spot of the pen has room for.
    const each = length < 0.5 ? 40 : 3
    let from = line.getPointAtLength(0)
    let to = from
    for (let n = 0; n * STEP <= length; n++) {
      if (n % ASK === 0) [from, to] = [to, line.getPointAtLength((n + ASK) * STEP)]
      const part = (n % ASK) / ASK // The places between two answers are on a straight line.
      const x = from.x + (to.x - from.x) * part
      const y = from.y + (to.y - from.y) * part
      for (let i = 0; i < each; i++) {
        const angle = Math.random() * Math.PI * 2
        const out = Math.sqrt(Math.random()) * PEN * (length < 0.5 ? 1.7 : 1)
        points.push((x + Math.cos(angle) * out) / 12 - 1, 1 - (y + Math.sin(angle) * out) / 12)
      }
    }
  }
  return points
}

/** Points that fill some written words, in any script. */
function fromText(text: string): number[] {
  const width = 360
  const height = 200
  const sheet = document.createElement('canvas')
  sheet.width = width
  sheet.height = height
  const pen = sheet.getContext('2d', { willReadFrequently: true })
  if (!pen) return []
  pen.textAlign = 'center'
  pen.textBaseline = 'middle'
  pen.font = `700 130px ${FONT}`
  // Long words get smaller letters, so that they fit.
  const wide = pen.measureText(text).width
  if (wide > 330) pen.font = `700 ${(130 * 330) / wide}px ${FONT}`
  pen.fillText(text, width / 2, height / 2 + 8)
  const { data } = pen.getImageData(0, 0, width, height)
  const points: number[] = []
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      if (data[(y * width + x) * 4 + 3]! < 120) continue // Nothing is written here.
      points.push(((x + Math.random()) / width - 0.5) * 2.5, (0.5 - (y + Math.random()) / height) * 1.39)
    }
  }
  return points
}

const known = new Map<Shape, Float32Array>() // Shapes that were already worked out.

/** The points of a shape. An empty list means that there is nothing to form. */
export function pointsOf(shape: Shape): Float32Array {
  let points = known.get(shape)
  if (!points) {
    const [kind, name] = [shape.slice(0, 5), shape.slice(5)]
    points = new Float32Array(kind === 'icon:' ? fromDrawing(name as Drawing) : name.trim() ? fromText(name) : [])
    if (known.size > 40) known.clear() // Values such as "41%" would otherwise fill the memory.
    known.set(shape, points)
  }
  return points
}
