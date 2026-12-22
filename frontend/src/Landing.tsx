import {
  Component,
  lazy,
  Suspense,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ArrowDown, ArrowRight, ArrowUpRight, Pause, Play, ShieldCheck } from 'lucide-react'
import { useReducedMotion } from 'motion/react'
import type { Portfolio, Role } from './api'
import { twin, type TwinProps } from './twin'
import { useSmoothScroll } from './smooth'
import { evidence, type Journey } from './journey'
import Preloader from './Preloader'

const Scene = lazy(() => import('./Scene'))
const PaperFlow = lazy(() => import('./PaperFlow'))

class SceneBoundary extends Component<{ children: ReactNode; fallback: ReactNode; failed: () => void }> {
  state = { failed: false }
  static getDerivedStateFromError() {
    return { failed: true }
  }
  componentDidCatch() { this.props.failed() }
  render() {
    return this.state.failed ? this.props.fallback : this.props.children
  }
}

function Diagram({ model, inspect }: Pick<TwinProps, 'model' | 'inspect'>) {
  return (
    <svg className="diagram" viewBox="0 0 720 480" aria-label="Schéma statique des pièces et des écarts">
      <defs>
        <linearGradient id="om-line" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#5bb8ff" stopOpacity="0.9" />
          <stop offset="50%" stopColor="#ff9e44" stopOpacity="0.95" />
          <stop offset="100%" stopColor="#5bb8ff" stopOpacity="0.9" />
        </linearGradient>
      </defs>
      <circle cx="360" cy="240" r="210" fill="none" stroke="#5bb8ff" strokeOpacity="0.14" strokeDasharray="3 8" />
      <circle cx="360" cy="240" r="140" fill="none" stroke="#5bb8ff" strokeOpacity="0.18" />
      <path d="M114 225L360 120 606 225 360 387Z" fill="none" stroke="url(#om-line)" strokeWidth="2.5" strokeDasharray="8 6" />
      {model.pages.map((p, i) => (
        <g
          key={p.id}
          transform={`translate(${18 + i * 246},${i === 1 ? 22 : 105})`}
          onClick={() => inspect(p.url)}
          style={{ cursor: 'pointer' }}
        >
          <rect width="192" height="218" rx="12" fill="#0d2645" stroke="#5bb8ff" strokeOpacity="0.45" strokeWidth="1.5" />
          <rect x="6" y="6" width="180" height="206" rx="8" fill="#eef5ff" />
          <rect x="6" y="6" width="180" height="44" rx="8" fill="#13335a" />
          <text x="96" y="34" textAnchor="middle" fill="#ffffff" fontSize="15" fontWeight="600">
            {p.label}
          </text>
          <text x="96" y="70" textAnchor="middle" fill="#214975" fontSize="11.5" fontFamily="JetBrains Mono, monospace">
            {p.id}
          </text>
          {[0, 1, 2].map((j) => (
            <rect
              key={j}
              x="22"
              y={94 + j * 34}
              width="148"
              height="16"
              rx="4"
              fill={i === j ? '#ff9e44' : '#a9c2dc'}
            />
          ))}
        </g>
      ))}
      <g onClick={() => inspect('contract')} style={{ cursor: 'pointer' }}>
        <circle cx="360" cy="383" r="56" fill="none" stroke="#5bb8ff" strokeOpacity="0.35" strokeDasharray="4 6" />
        <circle cx="360" cy="383" r="46" fill="#10385e" stroke="#5bb8ff" strokeWidth="3" />
        <path d="M339 381l15 15 28-30" stroke="#fff" strokeWidth="7" strokeLinecap="round" strokeLinejoin="round" fill="none" />
        <text x="360" y="460" textAnchor="middle" fill="white" fontSize="17" fontWeight="600">
          Contrat {model.contract}
        </text>
      </g>
    </svg>
  )
}

export function Brand({ close }: { close?: () => void }) {
  return (
    <Link className="brand" to="/" onClick={close}>
      <svg width="34" height="38" viewBox="0 0 36 40" aria-hidden="true">
        <path fill="#5bb8ff" d="M18 0 35 10v19L18 39 1 29V10zm0 6L6 13v13l12 7 12-7V13z" fillRule="evenodd" />
        <path fill="#ff9e44" d="m9 19 3-3 5 5L30 8l3 3-16 16z" />
      </svg>
      OmniAudit <span>AI</span>
    </Link>
  )
}

export default function Landing({
  data,
  home,
  role,
  analyst,
  tools,
}: {
  data: Portfolio
  home: string
  role: Role
  analyst: () => void
  tools: ReactNode
}) {

  const model = useMemo(() => twin(data), [data])
  const navigate = useNavigate()
  const reduced = useReducedMotion()
  const [webgl, setWebgl] = useState(false)
  const [visible, setVisible] = useState(false)
  const [playing, play] = useState(true)
  const stage = useRef<HTMLDivElement>(null)

  const track = useRef<HTMLElement>(null)
  const journey = useRef<Journey>({ progress: 1 })
  const sheets = useMemo(() => evidence(data), [data])
  const [wide, setWide] = useState(false)
  const travel = webgl && wide && !reduced
  const [phase, setPhase] = useState(0)
  const jump = useSmoothScroll(travel)

  useEffect(() => {
    const media = matchMedia('(min-width: 881px) and (min-height: 620px) and (pointer: fine)')
    const resize = () => setWide(media.matches)
    resize()
    media.addEventListener('change', resize)
    return () => media.removeEventListener('change', resize)
  }, [])

  useEffect(() => {
    const gl = document.createElement('canvas').getContext('webgl2')
    setWebgl(Boolean(gl))
    gl?.getExtension('WEBGL_lose_context')?.loseContext()
    let inside = false
    const refresh = () => setVisible(inside && !document.hidden)
    const observer = new IntersectionObserver(([entry]) => {
      inside = entry.isIntersecting
      refresh()
    })
    observer.observe(stage.current!)
    document.addEventListener('visibilitychange', refresh)
    return () => {
      observer.disconnect()
      document.removeEventListener('visibilitychange', refresh)
    }
  }, [])

  const inspect = (path: string) => {
    if (path === 'contract')
      return navigate(role === 'Admin' ? '/fournisseurs' : role === 'Approbateur' ? '/regles' : '/contrats')
    if (role === 'Admin') analyst()
    navigate(path)
  }

  const fallback = <Diagram model={model} inspect={inspect} />

  return (
    <>
      <Preloader />
      <main ref={track} className={travel ? 'landing voyage' : 'landing'} data-phase={phase} tabIndex={-1}>
        <div className="landing-bg" aria-hidden="true" />
        {travel && <div id="papier-donnees" className="waypoint" />}
        <div className="landing-hero-screen">
          <div className="mast">
            <div className="mast-left">
              <Brand />
              <span className="module-sig">Innovation &amp; Digitalisation</span>
            </div>
            {tools}
            <div className="mast-links">
              <Link to="/vision/import">Vision</Link>
              <Link to="/digitalisation">
                Avant / après <ArrowUpRight size={16} />
              </Link>
            </div>
          </div>

          <div className="hero">
            <div className="pitch" inert={phase !== 0}>
              <h1>
                Aucune <span>alerte</span>
                <br />
                sans <em>preuve.</em>
              </h1>
              <p>
                De la facture à la clause du contrat, retrouvez l’origine de chaque écart et gardez la main sur la décision.
              </p>
              <div className="pitch-actions">
                <Link className="primary" to={home}>
                  Entrer dans le cockpit <ArrowRight size={18} />
                </Link>
                <a className="ghost-scroll" href="#papier-donnees">
                  Innovation &amp; Digitalisation <ArrowDown size={15} />
                </a>
              </div>
              <div className="assurance">
                <ShieldCheck size={17} /> Mode démo · Traitement local
              </div>
            </div>

            <section className="twin">
              <div className="line">
                <h2>Jumeau numérique du dossier</h2>
                {webgl && !reduced && (
                  <button type="button" onClick={() => play(!playing)}>
                    {playing ? <Pause size={14} /> : <Play size={14} />}
                    {playing ? 'Pause' : 'Animer'}
                  </button>
                )}
                {travel && phase < 4 && (
                  <button type="button" className="skip" onClick={() => {
                    jump(track.current!.offsetHeight - innerHeight)
                    stage.current?.focus({ preventScroll: true })
                  }}>Passer <ArrowDown size={14} /></button>
                )}
              </div>
              <div className="stage" ref={stage} tabIndex={-1}>
                {webgl ? (
                  <SceneBoundary fallback={fallback} failed={() => setWebgl(false)}>
                    <Suspense fallback={fallback}>
                      <Scene
                        journey={journey.current}
                        sheets={sheets}
                        model={model}
                        inspect={inspect}
                        active={playing && visible && !reduced}
                        failed={() => setWebgl(false)}
                      />
                    </Suspense>
                  </SceneBoundary>
                ) : (
                  fallback
                )}
              </div>
              <div className="pieces">
                {model.pages.map((p) => (
                  <button type="button" key={p.id} onClick={() => inspect(p.url)}>
                    {p.label}
                  </button>
                ))}
                <button type="button" onClick={() => inspect('contract')}>
                  Contrat {model.contract}
                </button>
              </div>
            </section>
          </div>

          <section className="findings" inert={phase !== 0}>
            <div>
              <h2>{data.report.supplier_name}</h2>
              <p>
                <code>{data.report.dossier_id}</code> · {role === 'Admin' ? 'Preuves en mode Analyste' : 'Dossier de démo'}
              </p>
            </div>
            {model.findings.map((f) => (
              <button type="button" key={f.url} onClick={() => inspect(f.url)}>
                <span>
                  {f.label}
                  <small>{f.detail}</small>
                </span>
                <strong>{f.value}</strong>
                <ArrowUpRight size={17} />
              </button>
            ))}
          </section>
          <div id={travel ? undefined : 'papier-donnees'}>
            <Suspense fallback={null}>
              <PaperFlow data={data} inspect={inspect} phase={phase} travel={travel}
                track={track} journey={journey.current} setPhase={setPhase} />
            </Suspense>
          </div>
        </div>
      </main>
    </>
  )
}
