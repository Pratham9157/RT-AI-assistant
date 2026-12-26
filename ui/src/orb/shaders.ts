/**
 * The two small programs that run on the graphics chip: one draws the background, one the grains.
 *
 * Short names are used here because a shader reads like a formula. What they mean:
 *   view     the size of the canvas          middle   the centre of the shape, both in canvas pixels
 *   size     half the size of the shape      time     seconds since the start
 *   loud     loudness from 0 to 1            warning  how much everything turns amber, from 0 to 1
 *   faded    how grey everything is, from 0 to 1, for when RT is disconnected
 *   c1..c4   the four colours of the grains, from cool to warm
 */
export const NAMES = ['view', 'middle', 'size', 'density', 'time', 'loud', 'warning', 'faded', 'c1', 'c2', 'c3', 'c4', 'page', 'amber'] as const

/** One triangle that is larger than the canvas, so it covers every pixel. */
export const COVER = `
attribute vec2 corner;
void main() { gl_Position = vec4(corner, 0.0, 1.0); }`

/** Glowing light behind the shape, and layered waves along the floor that rise with the voice. */
export const FLOOR = `
precision highp float;
uniform vec2 view, middle;
uniform float size, time, loud, warning, faded;
uniform vec3 c1, c2, c3, c4, page, amber;

// A little noise, because soft light on a dark page would otherwise show visible steps.
float noise(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }

void main() {
  vec2 at = gl_FragCoord.xy / view;
  float wide = view.x / view.y;
  vec3 color = page;

  vec2 from = (gl_FragCoord.xy - middle) / size;
  vec3 glow = mix(mix(c1, c2, 0.5 + 0.5 * sin(time * 0.21 + from.x)), c3, 0.5 + 0.5 * sin(time * 0.17 + from.y * 1.4));
  glow = mix(glow, amber, warning * 0.7);
  color += glow * (0.13 + 0.16 * loud) * (1.0 - faded) * exp(-dot(from, from) * 0.55);

  for (int i = 0; i < 5; i++) {
    float n = float(i);
    float top = 0.40 - n * 0.075
      + 0.045 * sin(at.x * wide * (2.1 + n * 0.35) + time * (0.22 + n * 0.05) + n * 1.7)
      + 0.022 * sin(at.x * wide * (4.7 - n * 0.3) - time * 0.31 + n * 2.3) * (1.0 + 3.0 * loud);
    vec3 ink = n < 1.0 ? mix(c3, c4, 0.25) : n < 2.0 ? mix(c3, c2, 0.4) : n < 3.0 ? c2 : c1;
    ink = mix(ink, amber, warning * 0.6);
    ink = mix(ink, vec3(dot(ink, vec3(0.3, 0.5, 0.2)) * 0.5), faded);
    float inside = smoothstep(top + 0.0015, top - 0.0015, at.y);
    float edge = exp(-max(top - at.y, 0.0) * 13.0); // Brightest along the crest of each wave.
    color = mix(color, page * 0.85 + ink * (0.035 + 0.17 * edge), inside * 0.8);
  }
  color += (noise(gl_FragCoord.xy + fract(time)) - 0.5) / 160.0;
  gl_FragColor = vec4(color, 1.0);
}`

/** Puts each grain in its place. Nearer grains are larger. */
export const GRAIN = `
attribute vec3 place;  // x and y in canvas pixels, and the depth.
attribute vec3 kind;   // A fixed random number, the opacity, and the size.
uniform vec2 view, middle;
uniform float size, density;
varying float luck, opacity;
varying vec2 from;
void main() {
  luck = kind.x;
  opacity = kind.y;
  from = (place.xy - middle) / size;
  gl_Position = vec4(place.xy / view * 2.0 - 1.0, 0.0, 1.0);
  gl_PointSize = kind.z * density * (1.0 + place.z * 0.55);
}`

/** Makes each grain a soft round spot. Its colour depends on where it is, so shapes shimmer. */
export const GRAIN_COLOUR = `
precision mediump float;
uniform vec3 c1, c2, c3, c4, amber;
uniform float warning, faded;
varying float luck, opacity;
varying vec2 from;
void main() {
  float out_ = length(gl_PointCoord - 0.5);
  if (out_ > 0.5) discard;
  float t = clamp(0.5 + from.x * 0.34 + from.y * 0.26 + (luck - 0.5) * 0.34, 0.0, 1.0);
  vec3 color = t < 0.4 ? mix(c1, c2, t / 0.4) : t < 0.75 ? mix(c2, c3, (t - 0.4) / 0.35) : mix(c3, c4, (t - 0.75) / 0.25);
  color = mix(color, amber, warning * 0.8);
  color = mix(color, vec3(1.0), smoothstep(0.93, 1.0, luck) * 0.75); // A few white sparks.
  color = mix(color, vec3(0.50, 0.48, 0.53), faded);
  float a = smoothstep(0.5, 0.12, out_) * opacity;
  gl_FragColor = vec4(color * a, a);
}`
