/** Lines that rise and fall with the loudness, like a voice. App.tsx writes it into --level, see `data-loud`. */
const LINES = Array.from({ length: 13 }, (_, i) => i)

export function Wave() {
  return (
    <span aria-hidden data-loud className="wave shrink-0">
      {LINES.map((line) => (
        <i key={line} />
      ))}
    </span>
  )
}
