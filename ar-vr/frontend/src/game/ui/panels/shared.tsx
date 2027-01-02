export function Swatches({ colours, size = 26 }: { colours: string[]; size?: number }) {
  return (
    <span className="ory-style-swatches" aria-hidden>
      {colours.map((c, i) => (
        <i key={`${c}-${i}`} style={{ background: c, width: size, height: size }} title={c} />
      ))}
    </span>
  )
}

export function BreakdownBars({ rows }: { rows: { label: string; score: number; max: number }[] }) {
  return (
    <ul className="ory-style-bars">
      {rows.map(row => (
        <li key={row.label}>
          <span>{row.label}</span>
          <span className="ory-style-bar" aria-hidden><i style={{ width: `${Math.min(100, Math.round((row.score / Math.max(1, row.max)) * 100))}%` }} /></span>
          <b>{row.score}</b>
        </li>
      ))}
    </ul>
  )
}
