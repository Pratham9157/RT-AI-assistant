/**
 * RT itself: thousands of coloured grains that take the shape of whatever RT is doing.
 *
 * Each grain has a place it wants to be, and a spring pulls it there. Changing the shape only
 * changes the places, so the grains stream from one shape into the next. The graphics chip draws
 * the background and all grains in two calls.
 *
 *   idle       a ribbon tied in three loops, one for each language RT speaks
 *   listening  rings that ripple inwards with your voice
 *   thinking   a turning spiral
 *   speaking   strands that swing with RT's voice, from the middle outwards
 *   offline    a low grey heap
 *
 * Whenever there is something to show, the grains form that instead: the picture of the action that
 * runs, a value such as "40%", or the time of a reminder. ../shapes.ts decides which.
 *
 * Grains also fly: from the text box to RT when you ask something, and from RT to the part of the
 * window that changes when an action is done.
 */
import type { RtState } from '../events'
import type { Shape } from '../shapes'
import { pointsOf } from './points'
import { COVER, FLOOR, GRAIN, GRAIN_COLOUR, NAMES } from './shaders'

export type Look = RtState | 'ringing' | 'offline'
type Place = { x: number; y: number }
/** Finds an element of the page each time it is needed, because it can move or disappear. */
export type Find = () => Element | null | undefined

/** A stream of grains on its way from one place to another. */
interface Flight {
  from: Place
  to: Find
  start: number
  first: number // The number of its first spark.
  bend: 1 | -1 // Which way its path curves.
  landed?: () => void
}

const MOST_GRAINS = 7200
const FEWEST_GRAINS = 2000
const SPARKS = 1080 // Grains that only fly.
const PER_FLIGHT = 360
const FLIGHT = 1100 // Milliseconds.
const PEEK = 1300 // How long a shape stays after the user turned a dial, in milliseconds.
const FLOATS = 6 // Numbers sent per grain, see `place` and `kind` in shaders.ts.
const TAU = Math.PI * 2

/** Compile one drawing program and find its inputs. */
function build(gl: WebGLRenderingContext, vertex: string, fragment: string) {
  const program = gl.createProgram()
  for (const [kind, code] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]] as const) {
    const shader = gl.createShader(kind)!
    gl.shaderSource(shader, code)
    gl.compileShader(shader)
    gl.attachShader(program, shader)
  }
  gl.linkProgram(program)
  // Skip this check if the graphics chip was just lost, because every call fails then.
  if (!gl.getProgramParameter(program, gl.LINK_STATUS) && !gl.isContextLost()) {
    throw new Error(`RT's animation could not be drawn: ${gl.getProgramInfoLog(program)}`)
  }
  const at = Object.fromEntries(NAMES.map((name) => [name, gl.getUniformLocation(program, name)]))
  return { program, at: at as Record<(typeof NAMES)[number], WebGLUniformLocation | null> }
}

/** Prepare both programs and their memory on the graphics chip. */
function setUp(gl: WebGLRenderingContext, bytes: number) {
  const corners = gl.createBuffer()
  gl.bindBuffer(gl.ARRAY_BUFFER, corners)
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW)
  const memory = gl.createBuffer()
  gl.bindBuffer(gl.ARRAY_BUFFER, memory)
  gl.bufferData(gl.ARRAY_BUFFER, bytes, gl.DYNAMIC_DRAW)
  gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_COLOR) // Overlapping grains glow, but never burn out to white.
  return { floor: build(gl, COVER, FLOOR), grains: build(gl, GRAIN, GRAIN_COLOUR), corners, memory }
}

/** The loudness of a silent bell that is struck twice every three seconds. */
function bell(seconds: number): number {
  const beat = seconds % 3
  return beat < 0.12 || (beat > 0.35 && beat < 0.47) ? 1 : 0
}

/** Read the colours from style.css, as three numbers from 0 to 1 each. */
function readColours(): number[][] {
  const style = getComputedStyle(document.documentElement)
  const pen = document.createElement('canvas').getContext('2d')!
  return ['grain-1', 'grain-2', 'grain-3', 'grain-4', 'page', 'warn'].map((name) => {
    pen.fillStyle = style.getPropertyValue(`--color-${name}`) // The browser turns any way of writing it into #rrggbb.
    return [1, 3, 5].map((at) => parseInt(String(pen.fillStyle).slice(at, at + 2), 16) / 255)
  })
}

/** Create the animation on a canvas. `find` gives the space reserved for it. Returns null if this PC cannot draw it. */
export function createOrb(canvas: HTMLCanvasElement, find: Find) {
  // "low-power" picks the integrated chip on laptops with two, so RT does not drain the battery.
  const context = canvas.getContext('webgl', { alpha: false, antialias: false, powerPreference: 'low-power' })
  if (!context) return null
  const gl = context // A name TypeScript knows is never null inside the functions below.

  // ---------- The grains ----------
  const N = MOST_GRAINS
  const luck = new Float32Array(N * 4) // Four fixed random numbers that make each grain different.
  const place = new Float32Array(N * 3) // x, y and depth, in units of the shape's size.
  const speed = new Float32Array(N * 3)
  const drawn = new Float32Array(N * 3) // Its place in the present picture, if there is one.
  const sent = new Float32Array((N + SPARKS) * FLOATS)
  for (let i = 0; i < N; i++) {
    for (let k = 0; k < 4; k++) luck[i * 4 + k] = Math.random()
    // They begin far outside, so RT gathers out of nothing when the window opens.
    const angle = Math.random() * TAU
    const out = 2 + Math.random() * 2
    place.set([Math.cos(angle) * out, Math.sin(angle) * out, 0], i * 3)
  }
  let chip = setUp(gl, sent.byteLength)

  // ---------- What to show ----------
  let look: Look = 'idle'
  let shape: Shape = ''
  let formed: Shape = '' // The picture in `drawn`.
  let peeked: Shape = ''
  let peekUntil = 0
  let colours = readColours()
  let goalLevel = 0
  let levelAt = 0
  let level = 0
  const heard = new Float32Array(32) // Recent loudness, newest first, so waves can travel.
  let warning = 0
  let faded = 0
  let calm = false
  let flights: Flight[] = []
  let nextSpark = 0

  // ---------- Where it is, in CSS pixels ----------
  const middle = { x: innerWidth / 2, y: innerHeight / 2 }
  let size = 0 // Half the width of the shape. 0 means that its space was not found yet.
  let seen = 1 // How visible it is. It steps back while its own space is hidden.
  const pointer = { x: -9999, y: -9999 }

  // ---------- Timing and quality ----------
  let count = N // The most grains this PC can move smoothly.
  let sharpest = 1.5 // The most screen pixels drawn per CSS pixel, on each axis.
  let density = 1
  let running = 0 // The number of the next frame, or 0 when stopped.
  let last = 0 // When the browser last offered to draw.
  let drew = 0 // When we last did.
  let clock = 0
  let spin = 0
  let slowTime = 0
  let slowFrames = 0

  /** Match the canvas to the window's size and to how sharp we can afford to be. */
  function resize(): void {
    density = Math.min(devicePixelRatio || 1, sharpest)
    canvas.width = Math.max(1, Math.round(innerWidth * density))
    canvas.height = Math.max(1, Math.round(innerHeight * density))
  }

  /** Move with the reserved space. `part` is how much of the way, from 0 to 1. */
  function follow(part: number): boolean {
    const slot = find()?.getBoundingClientRect()
    // With hardly any room, a tiny blot would remain. It steps back instead, as if its space were hidden.
    if (!slot?.width || slot.height < 28) return false
    // In a small window it fills its space. In a large one it stops growing.
    const wanted = Math.max(1, Math.min(slot.width / 2.5, slot.height / 2.25, 270))
    const by = size ? part : 1
    middle.x += (slot.x + slot.width / 2 - middle.x) * by
    middle.y += (slot.y + slot.height / 2 - middle.y) * by
    size += (wanted - size) * by
    return true
  }

  /** Give each grain its point of the picture. A few keep drifting around it, like dust. */
  function form(next: Shape): void {
    formed = next
    const points = next ? pointsOf(next) : []
    if (!points.length) return void (formed = '')
    for (let i = 0; i < N; i++) {
      const [a, b, c, d] = [luck[i * 4]!, luck[i * 4 + 1]!, luck[i * 4 + 2]!, luck[i * 4 + 3]!]
      const point = Math.floor((a * points.length) / 2) * 2
      const dust = d > 0.93
      const out = 1.05 + c * 0.2
      drawn[i * 3] = dust ? Math.cos(b * TAU) * out : points[point]!
      drawn[i * 3 + 1] = dust ? Math.sin(b * TAU) * out : points[point + 1]!
      drawn[i * 3 + 2] = (c - 0.5) * 0.22
    }
  }

  /** Work out where every grain wants to be, and move it there by `dt` seconds. */
  function move(dt: number, jump: boolean): void {
    const T = clock
    const L = level
    const shown = Math.min(count, Math.round(1300 + size * 24)) // A small shape needs fewer, or it becomes a blur.
    spin += dt * (look === 'thinking' ? 2.4 : 0.28)
    // The ribbon turns slowly in three directions, so it is never seen the same way twice.
    const [cosY, sinY] = [Math.cos(Math.sin(spin * 1.7) * 0.62), Math.sin(Math.sin(spin * 1.7) * 0.62)]
    const [cosX, sinX] = [Math.cos(Math.sin(T * 0.37) * 0.42), Math.sin(Math.sin(T * 0.37) * 0.42)]
    const [cosR, sinR] = [Math.cos(T * 0.09), Math.sin(T * 0.09)]
    // Pictures only sway a little, so they stay easy to recognise.
    const sway = Math.sin(T * 0.8) * 0.3
    const [cosS, sinS] = [Math.cos(sway), Math.sin(sway)]
    const pointerX = (pointer.x - middle.x) / size
    const pointerY = (middle.y - pointer.y) / size
    const height = canvas.height

    for (let i = 0; i < shown; i++) {
      const a = luck[i * 4]!
      const b = luck[i * 4 + 1]!
      const c = luck[i * 4 + 2]!
      const d = luck[i * 4 + 3]!
      const k = i * 3
      let x: number
      let y: number
      let z: number
      let light = 0.8 // How much its depth and the shape let it shine.
      let deep = 0.42
      let pull = 40 + d * 70 // How strongly the spring pulls.

      if (formed) {
        // A picture, a value or a word.
        const px = drawn[k]!
        const pz = drawn[k + 2]! + Math.sin(T * 1.6 + a * TAU) * 0.02
        const swell = 0.88 + L * (look === 'ringing' ? 0.16 : 0.08)
        x = (px * cosS + pz * sinS) * swell
        y = (drawn[k + 1]! + Math.sin(T * 1.1) * 0.025) * swell
        z = pz * cosS - px * sinS
        light = 1
        deep = 0
      } else if (look === 'listening') {
        // Rings. Your voice reaches the outer one first and travels inwards.
        const ring = Math.floor(b * 6)
        const loud = heard[(5 - ring) * 3]!
        const angle = a * TAU
        const wave = Math.sin(angle * 5 + T * 3 + ring) * 0.5 + Math.sin(angle * 9 - T * 5.2) * 0.3 + Math.sin(angle * 14 + T * 7) * 0.2
        const out = 0.5 + ring * 0.095 + wave * loud * (0.1 + ring * 0.05) + (c - 0.5) * 0.02
        const turned = angle + T * 0.12 * (ring % 2 ? 1 : -1)
        x = Math.cos(turned) * out
        y = Math.sin(turned) * out
        z = wave * loud * 0.5
      } else if (look === 'thinking' || look === 'acting') {
        // A spiral with three arms, seen from the side.
        const out = 0.08 + a ** 0.7 * 0.98
        const angle = Math.floor(b * 3) * (TAU / 3) + out * 3.6 + (c - 0.5) * 0.55 - spin * 1.1
        const depth = Math.sin(angle) * out
        x = Math.cos(angle) * out
        y = depth * 0.62 - (d - 0.5) * 0.25 * (1.1 - out)
        z = depth * 0.7
      } else if (look === 'speaking') {
        // Strands like strings of an instrument. RT's voice starts in the middle and runs outwards.
        const strand = Math.floor(b * 7)
        const along = a * 2 - 1
        const loud = heard[Math.floor(Math.abs(along) * 24)]!
        const tight = (1 - along * along) ** 1.5 // Held still at both ends.
        const swing = Math.sin(along * (4.6 + strand * 0.35) + T * (1.6 + strand * 0.13) + strand * 0.9)
        x = along * 1.3
        y = tight * ((0.1 + loud * 0.6) * (0.4 + strand * 0.1) * swing + loud * 0.2 * Math.sin(along * 13 - T * 6 + strand)) + (c - 0.5) * 0.03
        z = Math.sin(along * 3 + strand + T) * 0.3
      } else if (look === 'offline') {
        // Everything has fallen and lies still, piled up a little in the middle.
        const side = a * 2 - 1
        x = side * 1.4
        y = d * d * 0.5 * (1 - side * side) - 0.72
        z = (c - 0.5) * 0.3
        pull = 9 + b * 10
      } else {
        // One endless ribbon tied in three loops. A voice makes it wider.
        const t = a * TAU + T * 0.16
        const wide = (b - 0.5) * (0.5 + L * 0.5)
        const twist = t * 1.5 + T * 0.25
        const n = 1 + Math.cos(twist) * wide * 0.55 + (c - 0.5) * 0.07
        const px = ((Math.sin(t) + 2 * Math.sin(2 * t)) / 2.75) * n
        const py = ((Math.cos(t) - 2 * Math.cos(2 * t)) / 2.75) * n
        const pz = (-Math.sin(3 * t) / 2.4) * n + Math.sin(twist) * wide * 0.62
        const y1 = py * cosX - pz * sinX
        const z1 = py * sinX + pz * cosX
        const x1 = px * cosY + z1 * sinY
        const swell = (0.76 + L * 0.2) * (d > 0.95 ? 1.35 + c * 0.5 : 1) // A few float far around it.
        x = (x1 * cosR - y1 * sinR) * swell
        y = (x1 * sinR + y1 * cosR) * swell
        z = (z1 * cosY - px * sinY) * swell
        light = 0.95
        deep = 0.55
      }

      if (jump) {
        place[k] = x
        place[k + 1] = y
        place[k + 2] = z
        speed[k] = speed[k + 1] = speed[k + 2] = 0
      } else {
        // Grains make room for the mouse pointer.
        const dx = place[k]! - pointerX
        const dy = place[k + 1]! - pointerY
        const near = dx * dx + dy * dy
        if (near < 0.12) {
          const push = (((0.12 - near) * 190) / (Math.sqrt(near) + 0.02)) * dt
          speed[k]! += dx * push
          speed[k + 1]! += dy * push
        }
        const brake = Math.exp(-dt * (8 + d * 5))
        speed[k] = (speed[k]! + (x - place[k]!) * pull * dt) * brake
        speed[k + 1] = (speed[k + 1]! + (y - place[k + 1]!) * pull * dt) * brake
        speed[k + 2] = (speed[k + 2]! + (z - place[k + 2]!) * pull * dt) * brake
        place[k]! += speed[k]! * dt
        place[k + 1]! += speed[k + 1]! * dt
        place[k + 2]! += speed[k + 2]! * dt
      }

      const depth = place[k + 2]!
      const reach = size * (1 + depth * 0.16) * density // Nearer ones are a little further out.
      const o = i * FLOATS
      sent[o] = middle.x * density + place[k]! * reach
      sent[o + 1] = height - middle.y * density + place[k + 1]! * reach
      sent[o + 2] = depth
      sent[o + 3] = c
      sent[o + 4] = (0.3 + d * 0.5) * (light + depth * deep) * seen
      sent[o + 5] = (1.5 + c * c * 2.1) * (0.6 + size / 420)
    }
    // The rest stays invisible, and starts from here if it is needed again.
    for (let i = shown; i < N; i++) sent[i * FLOATS + 4] = 0
  }

  /** Move the flying grains along their curves. */
  function flyOn(now: number): void {
    sent.fill(0, N * FLOATS)
    flights = flights.filter((flight) => {
      const done = (now - flight.start) / FLIGHT
      const to = centreOf(flight.to())
      // The place lights up when most have arrived, not when the last one has.
      if (done > 0.62 || !to) {
        flight.landed?.()
        flight.landed = undefined
      }
      if (done >= 1 || !to) return false
      const { from, bend } = flight
      const dx = to.x - from.x
      const dy = to.y - from.y
      const viaX = from.x + dx * 0.5 - dy * 0.28 * bend
      const viaY = from.y + dy * 0.5 + dx * 0.28 * bend
      for (let i = 0; i < PER_FLIGHT; i++) {
        const lucky = i * 4
        const p = Math.min(1, Math.max(0, done * 1.75 - luck[lucky]! * 0.75)) // They leave one after another.
        const t = p * p * (3 - 2 * p)
        if (t <= 0 || t >= 1) continue
        const u = 1 - t
        const spread = Math.sin(t * Math.PI) * 68
        const x = u * u * from.x + 2 * u * t * viaX + t * t * to.x + (luck[lucky + 1]! - 0.5) * spread
        const y = u * u * from.y + 2 * u * t * viaY + t * t * to.y + (luck[lucky + 2]! - 0.5) * spread
        const o = (N + flight.first + i) * FLOATS
        sent[o] = x * density
        sent[o + 1] = canvas.height - y * density
        sent[o + 3] = luck[lucky + 2]!
        sent[o + 4] = 0.9 * Math.min(1, u * 5)
        sent[o + 5] = 1.8 + luck[lucky + 3]! * 2.6
      }
      return true
    })
  }

  /** The middle of an element, or null if it is not on the screen. */
  function centreOf(element: Element | null | undefined): Place | null {
    const box = element?.getBoundingClientRect()
    return box?.width ? { x: box.x + box.width / 2, y: box.y + box.height / 2 } : null
  }

  /** Draw the background, and all grains on top. */
  function draw(): void {
    gl.viewport(0, 0, canvas.width, canvas.height)
    for (const { program, at } of [chip.floor, chip.grains]) {
      gl.useProgram(program)
      gl.uniform2f(at.view, canvas.width, canvas.height)
      gl.uniform2f(at.middle, middle.x * density, canvas.height - middle.y * density)
      gl.uniform1f(at.size, Math.max(size, 40) * density)
      gl.uniform1f(at.density, density)
      gl.uniform1f(at.time, clock)
      gl.uniform1f(at.loud, level)
      gl.uniform1f(at.warning, warning)
      gl.uniform1f(at.faded, faded)
      ;([at.c1, at.c2, at.c3, at.c4, at.page, at.amber] as const).forEach((where, i) => gl.uniform3fv(where, colours[i]!))
      if (program === chip.floor.program) {
        gl.disable(gl.BLEND)
        connect(program, chip.corners, { corner: 2 })
        gl.drawArrays(gl.TRIANGLES, 0, 3)
      } else {
        gl.enable(gl.BLEND)
        connect(program, chip.memory, { place: 3, kind: 3 })
        gl.bufferSubData(gl.ARRAY_BUFFER, 0, sent)
        gl.drawArrays(gl.POINTS, 0, N + SPARKS)
      }
    }
  }

  /** Tell a program where in the memory each of its numbers is. */
  function connect(program: WebGLProgram, memory: WebGLBuffer, parts: Record<string, number>): void {
    gl.bindBuffer(gl.ARRAY_BUFFER, memory)
    const total = Object.values(parts).reduce((sum, length) => sum + length, 0)
    let offset = 0
    for (const [name, length] of Object.entries(parts)) {
      const where = gl.getAttribLocation(program, name)
      gl.enableVertexAttribArray(where)
      gl.vertexAttribPointer(where, length, gl.FLOAT, false, total * 4, offset * 4)
      offset += length
    }
  }

  /** Use fewer grains and a softer picture if this PC cannot keep up. It never goes back up,
   *  because switching back and forth would be more noticeable than the lower detail. */
  function watchSpeed(elapsed: number): void {
    // Very long gaps mean the window was covered or the PC slept, not that drawing is slow.
    if (elapsed > 0.25) return
    slowTime += elapsed
    if (++slowFrames < 90) return
    const perSecond = slowFrames / slowTime
    slowTime = slowFrames = 0
    if (perSecond > 48 || (count === FEWEST_GRAINS && sharpest < 1)) return
    count = Math.max(FEWEST_GRAINS, Math.round(count * 0.7))
    sharpest = Math.max(0.6, sharpest * 0.75) // The background is one large soft picture, so this saves the most.
    resize()
  }

  /** Go some of the way to the warning colour and to grey. */
  function tint(part: number): void {
    warning += ((look === 'asking' || formed === 'icon:no' ? 1 : 0) - warning) * part
    faded += ((look === 'offline' ? 1 : 0) - faded) * part
  }

  /** Form what belongs here now: what the user is turning by hand, or what RT is doing. */
  function choose(now: number): void {
    const wanted = look === 'idle' && now < peekUntil ? peeked : shape
    if (wanted !== formed) form(wanted)
  }

  /** Draw one moving frame and ask for the next one. */
  function frame(now: number): void {
    running = requestAnimationFrame(frame)
    if (last) watchSpeed((now - last) / 1000)
    last = now
    // Fast screens would only cost power. At rest, half the frames are enough and save half of it.
    const resting = look === 'idle' && !formed && flights.length === 0 && level < 0.01 && clock > 4
    if (now - drew < (resting ? 30 : 12)) return
    // A long gap must not fling grains off the screen. The very first time can lie before `drew`.
    const dt = Math.min(Math.max(now - drew, 0) / 1000, 1 / 30)
    drew = now
    clock += dt
    choose(now)
    const visible = follow(1 - Math.exp(-dt * 7))
    seen += ((visible ? 1 : 0.13) - seen) * (1 - Math.exp(-dt * 8))
    tint(1 - Math.exp(-dt * 5))
    // Loudness rises fast and falls slowly, and fades out if the core stops sending it.
    const goal = look === 'ringing' ? bell(clock) : now - levelAt < 300 ? goalLevel : 0
    level += (goal - level) * (1 - Math.exp(-(goal > level ? 24 : 7) * dt))
    heard.copyWithin(1, 0)
    heard[0] = level
    move(dt, false)
    flyOn(now)
    draw()
  }

  /** Reduced motion: draw one still picture, with every grain already in its place. */
  function still(): void {
    choose(performance.now())
    seen = follow(1) ? 1 : 0.13
    level = 0
    heard.fill(look === 'speaking' || look === 'listening' ? 0.45 : 0) // Otherwise these two would be only lines.
    tint(1)
    move(0, true)
    sent.fill(0, N * FLOATS)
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
    chip = setUp(gl, sent.byteLength)
    update()
  }

  /** The window changed size. RT is in its new place at once. If it flew there, it would be missing
   *  for a moment after the switch to the small window. */
  function resized(): void {
    resize()
    size = 0
    if (calm && !document.hidden) still()
  }

  /** Remember where the mouse pointer is. */
  function pointed({ clientX, clientY }: PointerEvent): void {
    pointer.x = clientX
    pointer.y = clientY
  }
  const pointerLeft = () => void (pointer.x = -9999)

  addEventListener('resize', resized)
  addEventListener('pointermove', pointed, { passive: true })
  document.addEventListener('pointerleave', pointerLeft)
  document.addEventListener('visibilitychange', update)
  canvas.addEventListener('webglcontextlost', lost)
  canvas.addEventListener('webglcontextrestored', restored)
  resize()

  return {
    /** Show what RT is doing, and what the grains form, or '' for the shape of that state. */
    show(nextLook: Look, nextShape: Shape): void {
      const changed = nextLook !== look || nextShape !== shape
      look = nextLook
      shape = nextShape
      if (look !== 'idle') peekUntil = 0
      if (!calm || document.hidden) return
      still()
      // A short fade is not movement, so it is safe for reduced motion.
      if (changed) canvas.animate([{ opacity: 0.5 }, { opacity: 1 }], 300)
    },
    /** Form something for a moment, while the user turns a dial by hand. RT's own work comes first. */
    peek(what: Shape): void {
      peeked = what
      peekUntil = performance.now() + PEEK
      if (calm && !document.hidden) {
        still()
        setTimeout(() => calm && !document.hidden && still(), PEEK + 20)
      }
    },
    /** Send a stream of grains. Without `from` it starts at RT, and without `to` it ends there. */
    fly({ from, to, landed }: { from?: Find; to?: Find; landed?: () => void }): void {
      // A hidden or still picture has no flights, but what they announce happens all the same.
      if (calm || document.hidden) return landed?.()
      const start = from ? centreOf(from()) : { ...middle }
      if (!start) return landed?.()
      const home = { getBoundingClientRect: () => new DOMRect(middle.x - 1, middle.y - 1, 2, 2) } as Element
      flights.push({
        from: start,
        to: to ?? (() => home),
        start: performance.now(),
        first: nextSpark,
        bend: Math.random() < 0.5 ? -1 : 1,
        landed,
      })
      nextSpark = (nextSpark + PER_FLIGHT) % SPARKS
    },
    /** Push all grains outwards. The springs bring them back. */
    burst(force: number): void {
      if (calm) return
      for (let i = 0; i < N; i++) {
        const [x, y] = [place[i * 3]!, place[i * 3 + 1]!]
        const push = (force * (1.5 + luck[i * 4]! * 5)) / (Math.hypot(x, y) || 1)
        speed[i * 3]! += x * push
        speed[i * 3 + 1]! += y * push
      }
    },
    /** Report the loudness of the microphone or of RT's voice, from 0 to 1. */
    hear(value: number): void {
      goalLevel = Math.min(1, Math.max(0, value))
      levelAt = performance.now()
    },
    /** Take over the colours of the page, after the user chose others. */
    recolour(): void {
      colours = readColours()
      if (calm && !document.hidden) still()
    },
    /** Switch between moving and still. */
    setCalm(value: boolean): void {
      calm = value
      update()
    },
    /** Redraw a still picture after something on the page moved. The moving one notices by itself. */
    refresh(): void {
      if (calm && !document.hidden) still()
    },
    /** Stop drawing and let go of the graphics chip. */
    destroy(): void {
      cancelAnimationFrame(running)
      removeEventListener('resize', resized)
      removeEventListener('pointermove', pointed)
      document.removeEventListener('pointerleave', pointerLeft)
      document.removeEventListener('visibilitychange', update)
      canvas.removeEventListener('webglcontextlost', lost)
      canvas.removeEventListener('webglcontextrestored', restored)
    },
  }
}
