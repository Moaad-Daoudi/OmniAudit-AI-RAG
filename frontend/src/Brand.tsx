import { Link } from 'react-router-dom'

/** La marque : une gravure réduite à ses sept pétales. */
export const Mark = ({ size = 32 }: { size?: number }) => <svg className="mark-logo" width={size} height={size} viewBox="0 0 30 30" fill="none" stroke="currentColor" strokeWidth="1.25" aria-hidden="true">
  {Array.from({ length: 7 }, (_, i) => <ellipse key={i} cx="15" cy="9.2" rx="4.6" ry="7.6" transform={`rotate(${i * 360 / 7} 15 15)`}/>)}
</svg>

export const Brand = () => <Link className="brand" to="/"><Mark/>Trivium AI</Link>
