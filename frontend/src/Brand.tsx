import { Link } from 'react-router-dom'

/** Trivium, « le carrefour de trois routes » : une par pièce, et la décision au centre. */
export const Mark = ({ size = 34 }: { size?: number }) => <svg className="mark-logo" width={size} height={size} viewBox="0 0 40 40" aria-hidden="true">
  <g fill="none" strokeWidth="8.5" strokeLinecap="round">
    <path stroke="#ffd94f" d="M20 21 6.5 8.5"/><path stroke="#ff8fb0" d="M20 21 33.5 8.5"/><path stroke="#5fd9b9" d="M20 21v13.5"/>
  </g>
  <circle cx="20" cy="20.5" r="6.2" fill="#fff"/><circle cx="20" cy="20.5" r="2.7" fill="#2a1038"/>
</svg>

export function Brand({ close }: { close?: () => void }) {
  return <Link className="brand" to="/" onClick={close}><Mark/>Trivium AI</Link>
}
