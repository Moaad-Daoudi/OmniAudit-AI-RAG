import { useEffect, useState } from 'react'

const INTRO_KEY = 'omniaudit.intro.v2'

export default function Preloader() {
  const [phase, setPhase] = useState<'idle' | 'run' | 'done'>(() => {
    if (typeof window === 'undefined') return 'done'
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return 'done'
    if (sessionStorage.getItem(INTRO_KEY) === '1') return 'done'
    return 'run'
  })

  useEffect(() => {
    if (phase !== 'run') return
    sessionStorage.setItem(INTRO_KEY, '1')
    const exit = window.setTimeout(() => setPhase('idle'), 780)
    const done = window.setTimeout(() => setPhase('done'), 1180)
    return () => {
      window.clearTimeout(exit)
      window.clearTimeout(done)
    }
  }, [phase])

  if (phase === 'done') return null

  return (
    <div
      className={'preloader' + (phase === 'idle' ? ' leaving' : '')}
      aria-hidden="true"
    >
      <div className="preloader-grid" />
      <div className="preloader-core">
        <div className="preloader-mark">
          <svg width="42" height="46" viewBox="0 0 36 40">
            <path
              className="preloader-hex"
              fill="none"
              stroke="#5bb8ff"
              strokeWidth="2.1"
              d="M18 2 33 10.5v19L18 38 3 29.5v-19Z"
            />
            <path
              className="preloader-check"
              fill="none"
              stroke="#ff9e44"
              strokeWidth="3.1"
              strokeLinecap="round"
              strokeLinejoin="round"
              d="m10 19.5 5.2 5.2L26 13.5"
            />
          </svg>
        </div>
        <div className="preloader-word">
          Trivium <span>AI</span>
        </div>
        <div className="preloader-bar">
          <i />
        </div>
        <div className="preloader-meta">Innovation &amp; Digitalisation</div>
      </div>
    </div>
  )
}
