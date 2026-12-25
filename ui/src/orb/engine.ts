/**
 * The orb: RT itself, made of drifting letters from three scripts.
 *
 * Each letter has a place it wants to be, which depends on what RT is doing, and a spring pulls it
 * there. Changing the state only changes the places, so the letters flow from one shape to the
 * next. The graphics chip draws all letters in one call.
 *
 *   idle       a slow, loose globe
 *   listening  flat rings of writing, one per script, that ripple inwards with your voice
 *   thinking   three tilted orbits spinning in different directions, with letters changing
 *   acting     a small tight core that sends a stream of letters to the running action's card
 *   asking     a still question mark
 *   speaking   a globe that sends waves outwards with RT's voice
 *   ringing    the time of a reminder, which sends out two waves like the strokes of a bell
 *   offline    letters fallen into a low grey heap
 *
 * Whenever there is a phrase to show, most letters gather to spell it and the rest frame it.
 */
import type { RtState } from '../events'
import { scriptOf } from '../text'
import { COLUMNS, drawAtlas, GLOW_CELL, PER_SCRIPT, ROWS, SCRIPTS, wordShape, type WordShape } from './glyphs'

export type Look = RtState | 'ringing' | 'offline'

/** Where things are on screen, in CSS pixels. */
export interface Places {
  slot: DOMRect // The space reserved for the orb.
  target: DOMRect | null // The spinning mark on the running action's card, if it is visible.
}

const MOST_LETTERS = 1700
const FEWEST_LETTERS = 500
const FLOATS = 9 // Numbers sent per letter: x, y, size, turn, cell, red, green, blue, opacity.
const TAU = Math.PI * 2

// One ink per script, in the order of SCRIPTS, then grey for offline. Values from 0 to 1.
const INKS = [
  [1.0, 0.7, 0.36], // Hindi: saffron
  [0.44, 0.89, 0.71], // Gujarati: mint
  [0.95, 0.94, 0.89], // English: ivory
  [0.52, 0.57, 0.68], // Offline: grey
] as const

const VERTEX = `#version 300 es
in vec2 place; in float size; in float turn; in float cell; in vec4 ink;
uniform vec2 view; uniform float density;
out vec4 color; out float angle; flat out vec2 corner;
void main() {
  gl_Position = vec4(place / view * vec2(2.0, -2.0) + vec2(-1.0, 1.0), 0.0, 1.0);
  gl_PointSize = size * density;
  color = ink; angle = turn;
  corner = vec2(mod(cell, ${COLUMNS}.0), floor(cell / ${COLUMNS}.0));
}`

// Turns each square point into one letter from the picture, tilted by its angle.
const FRAGMENT = `#version 300 es
precision mediump float;
in vec4 color; in float angle; flat in vec2 corner;
uniform sampler2D atlas;
out vec4 result;
void main() {
  vec2 p = gl_PointCoord - 0.5;
  float c = cos(angle), s = sin(angle);
  p = vec2(c * p.x - s * p.y, s * p.x + c * p.y);
  if (max(abs(p.x), abs(p.y)) > 0.5) discard;
  float a = texture(atlas, (corner + p + 0.5) / vec2(${COLUMNS}.0, ${ROWS}.0)).a * color.a;
  // Covering less than it adds makes overlapping letters glow.
  result = vec4(color.rgb * a, a * 0.55);
}`

/** Repeatable random numbers, so the orb looks the same in every screenshot. */
function randomFrom(seed: number): () => number {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

/** Compile the drawing program and connect one buffer of letters to it. */
function setUp(gl: WebGL2RenderingContext) {
  const program = gl.createProgram()
  for (const [kind, code] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]] as const) {
    const shader = gl.createShader(kind)!
    gl.shaderSource(shader, code)
    gl.compileShader(shader)
    gl.attachShader(program, shader)
  }
  gl.linkProgram(program)
  // Skip this check if the graphics chip was just lost, because every call fails then.
  if (!gl.getProgramParameter(program, gl.LINK_STATUS) && !gl.isContextLost()) {
    throw new Error(`The orb could not be drawn: ${gl.getProgramInfoLog(program)}`)
  }
  gl.useProgram(program)

  // Tell the program where each number of a letter is.
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer())
  let offset = 0
  for (const [name, length] of [['place', 2], ['size', 1], ['turn', 1], ['cell', 1], ['ink', 4]] as const) {
    const where = gl.getAttribLocation(program, name)
    gl.enableVertexAttribArray(where)
    gl.vertexAttribPointer(where, length, gl.FLOAT, false, FLOATS * 4, offset * 4)
    offset += length
  }

  // Load the picture of letters, with smaller copies so that tiny letters stay smooth.
  gl.bindTexture(gl.TEXTURE_2D, gl.createTexture())
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, drawAtlas())
  gl.generateMipmap(gl.TEXTURE_2D)
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR)
  gl.enable(gl.BLEND)
  gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA)
  return { view: gl.getUniformLocation(program, 'view'), density: gl.getUniformLocation(program, 'density') }
}

/** The loudness of a silent bell that is struck twice every three seconds. */
function bell(seconds: number): number {
  const beat = seconds % 3
  return beat < 0.12 || (beat > 0.35 && beat < 0.47) ? 1 : 0
}

/** Create the orb on a canvas. Returns null if this PC cannot draw it. */
export function createOrb(canvas: HTMLCanvasElement, measure: () => Places) {
  // "low-power" picks the integrated chip on laptops with two, so RT does not drain the battery.
  const context = canvas.getContext('webgl2', { antialias: false, powerPreference: 'low-power' })
  if (!context) return null
  const gl = context // A name TypeScript knows is never null inside the functions below.
  let uniforms = setUp(gl)

  // ---------- The letters ----------
  const random = randomFrom(7)
  const N = MOST_LETTERS
  const x = new Float32Array(N)
  const y = new Float32Array(N)
  const speedX = new Float32Array(N)
  const speedY = new Float32Array(N)
  const size = new Float32Array(N)
  const opacity = new Float32Array(N)
  const letter = new Uint8Array(N) // Which of its script's sixteen letters it shows.
  const luck = new Float32Array(N) // A fixed random number that makes each letter behave differently.
  const luck2 = new Float32Array(N)
  const globe = new Float32Array(N * 3) // Its place on a ball of radius 1.
  const wordSlot = new Int32Array(N).fill(-1) // Which point of the current phrase it forms, or -1.
  const tilt = new Float32Array(N) // How far it is turned, in radians.
  const travelled = new Float32Array(N) // How far along a stream it is, from 0 to 1.
  for (let i = 0; i < N; i++) {
    luck[i] = random()
    luck2[i] = random()
    letter[i] = Math.floor(random() * PER_SCRIPT)
    // Turning by the golden angle spreads points evenly over a ball.
    const height = 1 - (2 * (i + 0.5)) / N
    const radius = Math.sqrt(1 - height * height)
    globe[i * 3] = Math.cos(i * 2.399963) * radius
    globe[i * 3 + 1] = height
    globe[i * 3 + 2] = Math.sin(i * 2.399963) * radius
  }
  // Mix the order, so using fewer letters thins out the whole ball instead of cutting off its end.
  for (let i = N - 1; i > 0; i--) {
    const j = Math.floor(random() * (i + 1))
    for (let k = 0; k < 3; k++) {
      const swap = globe[i * 3 + k]!
      globe[i * 3 + k] = globe[j * 3 + k]!
      globe[j * 3 + k] = swap
    }
  }
  const sent = new Float32Array((N + 1) * FLOATS) // One extra for the glow.

  // ---------- What to show ----------
  let look: Look = 'idle'
  let phrase = ''
  let shape: WordShape | null = null
  let phraseInk = 2
  let places = measure()
  let goalLevel = 0
  let levelAt = 0
  let level = 0
  const heard = new Float32Array(64) // Recent loudness, newest first, so waves can travel.
  let calm = false

  // ---------- Timing and quality ----------
  let count = N // The most letters this PC can move smoothly.
  let shown = N // How many are visible now. A small orb needs fewer, or it becomes a blur.
  let sharpest = 1.5 // The most screen pixels drawn per CSS pixel, on each axis.
  let running = 0 // The number of the next frame, or 0 when stopped.
  let last = 0
  let clock = 0
  let frames = 0
  let slowTime = 0
  let slowFrames = 0

  /** Match the canvas to the window's size and to how sharp we can afford to be. */
  function resize(): void {
    const density = Math.min(devicePixelRatio, sharpest)
    canvas.width = Math.round(innerWidth * density)
    canvas.height = Math.round(innerHeight * density)
    gl.viewport(0, 0, canvas.width, canvas.height)
    gl.uniform2f(uniforms.view, innerWidth, innerHeight)
    gl.uniform1f(uniforms.density, density)
    findPlaces()
    if (phrase) spell()
  }

  /** Look at the page again, and spell the phrase again if its space changed size. */
  function findPlaces(): void {
    const before = places.slot
    places = measure()
    const { width, height } = places.slot
    shown = Math.min(count, Math.max(480, Math.round(Math.min(width, height) * 3.6)))
    if (phrase && Math.abs(before.width - width) + Math.abs(before.height - height) > 4) spell()
  }

  /** Give each point of the phrase to a letter. */
  function spell(): void {
    wordSlot.fill(-1)
    shape = null
    if (!phrase) return
    const { width, height } = places.slot
    // Three quarters of the letters spell. The others keep floating, so the orb stays alive.
    const wanted = Math.floor(shown * 0.76)
    const found = wordShape(phrase, width * 0.8, height * (look === 'asking' ? 0.74 : 0.5), wanted)
    const total = found.points.length / 2
    if (total === 0) return
    shape = found
    phraseInk = SCRIPTS.indexOf(scriptOf(phrase))
    // Match letters and points from left to right, so they flow together instead of crossing.
    const byPoint = Array.from({ length: total }, (_, i) => i).sort((a, b) => found.points[a * 2]! - found.points[b * 2]!)
    const chosen = Array.from({ length: Math.min(shown, total) }, (_, i) => i).sort((a, b) => x[a]! - x[b]!)
    chosen.forEach((i, order) => {
      wordSlot[i] = byPoint[Math.floor((order * total) / chosen.length)]!
    })
  }

  /** Work out where every letter wants to be, and move it there by `dt` seconds. */
  function move(dt: number, jump: boolean): void {
    const { slot, target } = places
    const cx = slot.x + slot.width / 2
    const cy = slot.y + slot.height / 2
    const R = Math.min(slot.width, slot.height) * 0.4
    const letterSize = Math.max(9.5, Math.min(17, R * 0.085)) // Includes the empty edge around a letter.
    const breath = 1 + 0.025 * Math.sin(clock * 0.9)
    // How far a stream of letters travels: to the running card, or down out of the orb if hidden.
    const goalX = target ? target.x - 6 : cx
    const goalY = target ? target.y + target.height / 2 : slot.bottom
    // The frame around a phrase: clear of its words, but inside the orb's own space.
    const frameX = Math.min(slot.width * 0.48, Math.max(R * 1.2, (shape?.width ?? 0) / 2 + 28))
    const frameY = Math.min(slot.height * 0.47, Math.max(R, (shape?.height ?? 0) / 2 + 20))
    const smooth = jump ? 1 : 1 - Math.exp(-7 * dt)

    for (let i = 0; i < count; i++) {
      const ring = i % 3 // The letter's script, which is also its ring or orbit.
      const u = luck[i]!
      const v = luck2[i]!
      let tx = cx
      let ty = cy
      let tSize = letterSize
      let tOpacity = 0.6
      let turned = (u - 0.5) * 0.7 // A slight tilt, so the letters look afloat.
      let pull = 26 // How strongly the spring pulls.
      let restart = false // True when a streaming letter goes back to the beginning.

      if (wordSlot[i]! >= 0 && shape) {
        // Spell the phrase. A small shiver keeps it alive, and loudness makes it swell.
        const p = wordSlot[i]! * 2
        const swell = 1 + level * (look === 'ringing' ? 0.1 : 0.05)
        tx = cx + shape.points[p]! * swell + Math.sin(clock * 2 + u * TAU) * 0.6
        ty = cy + shape.points[p + 1]! * swell + Math.cos(clock * 2.3 + v * TAU) * 0.6
        tSize = Math.max(6.5, shape.gap * 2.5)
        tOpacity = 0.95
        turned *= 0.5
        pull = 40 + u * 50
      } else if (shape) {
        // The letters that are not spelling circle the phrase like a frame, so it stays readable.
        const turn = u * TAU + clock * 0.14 * (ring === 1 ? -1 : 1)
        const wave = look === 'speaking' || look === 'ringing' ? heard[Math.floor(v * 24)]! : 0
        const out = 0.92 + v * 0.14 + wave * (look === 'ringing' ? 0.3 : 0.12)
        tx = cx + Math.cos(turn) * frameX * out
        ty = cy + Math.sin(turn) * frameY * out
        tSize = letterSize * (0.7 + v * 0.4)
        tOpacity = 0.35 + v * 0.3 + wave * 0.35
      } else if (look === 'listening') {
        // Flat rings that ripple with the voice, the outer ring first, like sound arriving. Each
        // script has a band of three lines, so its letters stand side by side like writing.
        const inwards = v < 0.1
        const line = Math.floor(i / 3) % 3
        const turn = (i / shown) * TAU + clock * 0.06 * (ring === 1 ? -1 : 1)
        let radius = R * (0.62 + ring * 0.17) + line * letterSize * 0.72
        const loud = heard[(2 - ring) * 5 + 2 - line]!
        radius += R * loud * (0.1 * Math.sin(turn * 8 + clock * 5) + 0.06 * Math.sin(turn * 15 - clock * 7))
        tOpacity = 0.55 + loud * 0.45
        turned = turn + Math.PI / 2 // Every letter stands upright on its ring.
        // Indian letters are wider and the inner rings are shorter, so those rings rest some
        // letters. Otherwise they would overlap and could not be recognised.
        const group = Math.floor(i / 9)
        if ((ring === 0 && group % 2 === 0) || (ring === 1 && group % 3 === 0)) tOpacity = 0
        if (inwards) {
          // A few letters fall in from outside: RT is taking sound in.
          const p = (u + clock * 0.45) % 1
          restart = p < travelled[i]!
          travelled[i] = p
          radius = R * (1.28 - p * 0.62)
          tOpacity = Math.sin(p * Math.PI) * 0.7
        }
        tx = cx + Math.cos(turn) * radius
        ty = cy + Math.sin(turn) * radius
        tSize = letterSize * (0.95 + loud * 0.5)
      } else if (look === 'thinking') {
        // One orbit per script, each tilted differently, like the rings of a gyroscope.
        const turn = u * TAU + clock * (1.5 + ring * 0.25) * (ring === 1 ? -1 : 1)
        const radius = R * (0.98 + (v - 0.5) * 0.26)
        const px = Math.cos(turn) * radius
        const depth = Math.sin(turn)
        const py = depth * radius * 0.3 + (v - 0.5) * R * 0.1
        const tilt = (ring - 1) * 1.047 + clock * 0.18
        tx = cx + px * Math.cos(tilt) - py * Math.sin(tilt)
        ty = cy + px * Math.sin(tilt) + py * Math.cos(tilt)
        tSize = letterSize * (0.95 + depth * 0.4)
        tOpacity = 0.55 + depth * 0.42
        pull = 60
        // Letters keep changing, as if RT is searching for the right words.
        if (!jump && Math.random() < dt * 2.5) letter[i] = Math.floor(Math.random() * PER_SCRIPT)
      } else if (look === 'acting' && u < 0.24) {
        // A stream from the core to the card, so it is clear what RT is working on.
        const p = (v + clock * 0.5) % 1
        restart = p < travelled[i]!
        travelled[i] = p
        const spread = (u / 0.24 - 0.5) * (R * 0.8 * (1 - p) ** 1.5 + 20 * (1 - p * 0.6))
        // An S-shaped curve that leaves the core sideways and reaches the card sideways.
        tx = cx + (goalX - cx) * p
        ty = cy + (goalY - cy) * p * p * (3 - 2 * p) + spread
        tOpacity = Math.min(1, Math.sin(p * Math.PI) * 1.8)
        tSize = letterSize * (1.15 - p * 0.35)
        pull = 160
      } else if (look === 'offline') {
        // Everything has fallen and lies still, piled up a little in the middle.
        const side = (u - 0.5) * 2
        tx = cx + side * R * 1.5
        ty = cy + R * 0.7 - v * v * R * 0.42 * (1 - side * side)
        tOpacity = 0.42
        turned = (v - 0.5) * 3
        pull = 9 + v * 10
      } else {
        // A turning globe: idle, speaking, and the core while acting.
        const spin = clock * (look === 'acting' ? 1.6 : 0.16) + 0.4
        const gx = globe[i * 3]!
        const gy = globe[i * 3 + 1]!
        const gz = globe[i * 3 + 2]!
        const rx = gx * Math.cos(spin) + gz * Math.sin(spin)
        const rz = gz * Math.cos(spin) - gx * Math.sin(spin)
        const lean = 0.38 // Tips the globe towards the viewer.
        const ry = gy * Math.cos(lean) - rz * Math.sin(lean)
        const depth = rz * Math.cos(lean) + gy * Math.sin(lean)
        let radius = R * breath * (0.94 + (v - 0.5) * 0.16)
        if (look === 'acting') radius *= 0.52
        if (look === 'speaking') {
          // Loudness travels from the middle to the edge, so the voice looks like it leaves RT.
          const wave = heard[Math.floor(v * 24)]!
          radius = R * (0.5 + v * 0.75 + wave * 0.42)
          tOpacity += wave * 0.4
        }
        const near = 1 / (1 - depth * 0.26)
        tx = cx + rx * radius * near
        ty = cy + ry * radius * near
        tSize = letterSize * (0.82 + depth * 0.38) * near
        tOpacity *= 0.62 + depth * 0.5
        // A band of light drifts over the globe, so RT looks awake even when it is idle.
        const light = Math.sin(ry * 2.6 + rx * 1.8 - clock * 0.7)
        if (light > 0) tOpacity += light ** 4 * 0.45 * (0.6 + depth * 0.4)
      }

      if (i >= shown) tOpacity = 0
      if (jump || restart) {
        x[i] = tx
        y[i] = ty
        speedX[i] = speedY[i] = 0
        if (restart) opacity[i] = 0
      } else {
        // A spring with just enough braking to settle without bouncing.
        const brake = 2 * Math.sqrt(pull) * 0.92
        speedX[i]! += ((tx - x[i]!) * pull - speedX[i]! * brake) * dt
        speedY[i]! += ((ty - y[i]!) * pull - speedY[i]! * brake) * dt
        x[i]! += speedX[i]! * dt
        y[i]! += speedY[i]! * dt
      }
      tilt[i] = turned
      size[i]! += (tSize - size[i]!) * smooth
      opacity[i]! += (tOpacity - opacity[i]!) * smooth
    }
  }

  /** Send the letters to the graphics chip and draw them. */
  function draw(): void {
    const { slot } = places
    gl.clear(gl.COLOR_BUFFER_BIT)
    // Without any room, for example beside a reminder in the lowest window, it would be only a dot.
    if (Math.min(slot.width, slot.height) < 32) return
    // The glow behind everything. It brightens with the voice.
    const glow = Math.min(slot.width, slot.height) * (1.15 + level * 0.25)
    const glowInk = look === 'asking' ? INKS[0] : INKS[2]
    const glowOpacity = look === 'offline' ? 0 : (look === 'asking' ? 0.2 : 0.11) + level * 0.12
    sent.set([slot.x + slot.width / 2, slot.y + slot.height / 2, glow, 0, GLOW_CELL, ...glowInk, glowOpacity])
    for (let i = 0; i < count; i++) {
      const at = (i + 1) * FLOATS
      const spelling = wordSlot[i]! >= 0
      // While spelling, every letter takes the script and ink of the phrase.
      const script = spelling ? phraseInk : i % 3
      const ink = INKS[look === 'offline' ? 3 : script]!
      sent[at] = x[i]!
      sent[at + 1] = y[i]!
      sent[at + 2] = size[i]!
      sent[at + 3] = tilt[i]!
      sent[at + 4] = script * PER_SCRIPT + letter[i]!
      sent[at + 5] = ink[0]
      sent[at + 6] = ink[1]
      sent[at + 7] = ink[2]
      sent[at + 8] = Math.max(0, opacity[i]!)
    }
    gl.bufferData(gl.ARRAY_BUFFER, sent, gl.DYNAMIC_DRAW, 0, (count + 1) * FLOATS)
    gl.drawArrays(gl.POINTS, 0, count + 1)
  }

  /** Use fewer letters and a softer picture if this PC cannot keep up. It never goes back up,
   *  because switching back and forth would be more noticeable than the lower detail. */
  function watchSpeed(elapsed: number): void {
    // Very long gaps mean the window was covered or the PC slept, not that drawing is slow.
    if (elapsed > 0.25) return
    slowTime += elapsed
    if (++slowFrames < 90) return
    const perSecond = slowFrames / slowTime
    slowTime = slowFrames = 0
    if (perSecond > 50 || count === FEWEST_LETTERS) return
    count = Math.max(FEWEST_LETTERS, Math.round(count * 0.7))
    sharpest = 1
    canvas.dataset.letters = String(count)
    resize()
  }

  /** Draw one moving frame and ask for the next one. */
  function frame(now: number): void {
    running = requestAnimationFrame(frame)
    const elapsed = last ? (now - last) / 1000 : 1 / 60
    last = now
    watchSpeed(elapsed)
    const dt = Math.min(elapsed, 1 / 30) // A long gap must not fling letters off the screen.
    clock += dt
    // Cards move while they appear, so look again a few times a second.
    if (frames++ % 8 === 0) findPlaces()
    // Loudness rises fast and falls slowly, and fades out if the core stops sending it.
    const goal = look === 'ringing' ? bell(clock) : now - levelAt < 300 ? goalLevel : 0
    level += (goal - level) * (1 - Math.exp(-(goal > level ? 24 : 6) * dt))
    heard.copyWithin(1, 0)
    heard[0] = level
    move(dt, false)
    draw()
  }

  /** Reduced motion: draw one still picture, with every letter already in its place. */
  function still(): void {
    findPlaces()
    level = 0
    heard.fill(0)
    move(0, true)
    draw()
  }

  /** Start, stop or redraw, depending on the reduced-motion setting and whether we are visible. */
  function update(): void {
    cancelAnimationFrame(running)
    running = last = 0
    if (document.hidden) return // Nobody can see it, so use no power.
    if (calm) still()
    else running = requestAnimationFrame(frame)
  }

  /** The graphics driver restarted. Prevent the default, which would never give the canvas back. */
  function lost(event: Event): void {
    event.preventDefault()
    cancelAnimationFrame(running)
  }

  /** The graphics driver is back, so load everything again. */
  function restored(): void {
    uniforms = setUp(gl)
    resize()
    update()
  }

  /** The window changed size. The letters move along with the orb's place at once. If they flew
   *  there, the orb would be missing for a moment after the switch to the small window. */
  function resized(): void {
    const before = places.slot
    resize()
    const now = places.slot
    const byX = now.x + now.width / 2 - (before.x + before.width / 2)
    const byY = now.y + now.height / 2 - (before.y + before.height / 2)
    for (let i = 0; i < count; i++) {
      x[i]! += byX
      y[i]! += byY
    }
    if (calm) still()
  }

  canvas.dataset.letters = String(count)
  addEventListener('resize', resized)
  document.addEventListener('visibilitychange', update)
  canvas.addEventListener('webglcontextlost', lost)
  canvas.addEventListener('webglcontextrestored', restored)
  resize()
  move(0, true) // Begin as a finished globe, not as letters flying out of a corner.

  return {
    /** Show what RT is doing, with a phrase to spell or an empty string for none. */
    show(nextLook: Look, nextPhrase: string): void {
      const changed = nextLook !== look
      look = nextLook
      findPlaces()
      // Asking spells a question mark, which says "RT needs you" in all three languages.
      const wanted = look === 'asking' ? '?' : look === 'offline' ? '' : nextPhrase
      if (wanted !== phrase) {
        phrase = wanted
        spell()
      }
      if (!calm || document.hidden) return
      still()
      // A short fade is not movement, so it is safe for reduced motion.
      if (changed) canvas.animate([{ opacity: 0.2 }, { opacity: 1 }], 300)
    },
    /** Report the loudness of the microphone or of RT's voice, from 0 to 1. */
    hear(value: number): void {
      goalLevel = Math.min(1, Math.max(0, value))
      levelAt = performance.now()
    },
    /** Switch between moving and still. */
    setCalm(value: boolean): void {
      calm = value
      update()
    },
    /** Redraw a still orb after cards appeared or moved. The moving orb notices by itself. */
    refresh(): void {
      if (calm && !document.hidden) still()
    },
    /** Stop drawing and let go of the graphics chip. */
    destroy(): void {
      cancelAnimationFrame(running)
      removeEventListener('resize', resized)
      document.removeEventListener('visibilitychange', update)
      canvas.removeEventListener('webglcontextlost', lost)
      canvas.removeEventListener('webglcontextrestored', restored)
    },
  }
}
