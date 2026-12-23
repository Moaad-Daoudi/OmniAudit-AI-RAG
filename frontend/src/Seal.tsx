import type { Review } from './api/http'

const words: Record<Review['decision'], [string, string]> = {
  approuver: ['Approuvé', 'green'], rejeter: ['Rejeté', 'red'], demander_verification: ['À vérifier', 'amber'],
}
/** Un cercle ondulé, comme le bord d’un cachet gravé. */
const ring = (radius: number, depth: number, turn: number) => Array.from({ length: 145 }, (_, i) => {
  const a = i / 144 * Math.PI * 2, r = radius + depth * Math.sin(a * 24 + turn)
  return `${i ? 'L' : 'M'}${(60 + r * Math.cos(a)).toFixed(2)} ${(60 + r * Math.sin(a)).toFixed(2)}`
}).join('') + 'Z'
const RINGS = [0, 1.05, 2.1, 3.15, 4.2, 5.25].map(turn => ring(49, 5, turn))

/** Le cachet d’une décision. `fresh` : elle vient d’être prise, le cachet se pose. */
export function Seal({ decision, fresh = false }: { decision: Review['decision']; fresh?: boolean }) {
  const [word, tone] = words[decision]
  return <svg className="seal" data-tone={tone} data-fresh={fresh || undefined} viewBox="0 0 120 120" width="112" height="112" aria-hidden="true">
    {RINGS.map(d => <path key={d.slice(0, 24)} d={d}/>)}
    <circle cx="60" cy="60" r="41"/>
    <text x="60" y="65" textAnchor="middle">{word}</text>
  </svg>
}
