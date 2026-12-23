import { Component, lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { ArrowDown, ArrowRight } from 'lucide-react'
import { useReducedMotion } from 'motion/react'
import type { Portfolio } from './api'
import { Brand } from './Brand'
import { demoLiasse, tints, type Leaf, type LeafKey } from './liasse'
import { twin } from './twin'

const Scene = lazy(() => import('./LiasseScene'))
const steps = ['Réunir', 'Lire', 'Comparer', 'Chercher', 'Décider']

export class SceneBoundary extends Component<{ children: ReactNode; fallback: ReactNode }> {
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  render() { return this.state.failed ? this.props.fallback : this.props.children }
}

/** La même liasse sans WebGL : trois vraies pages teintées par le navigateur. */
export const FlatLiasse = ({ leaves }: { leaves: Leaf[] }) => <div className="flat-liasse">
  {leaves.map(l => <figure key={l.key} data-piece={l.key}><figcaption>{l.title}<span>{l.number}</span></figcaption>
    <div style={{ aspectRatio: l.aspect / l.crop, background: tints[l.key].paper }}><img src={l.src} alt=""/></div></figure>)}
</div>

export const hasWebgl = () => {
  const gl = document.createElement('canvas').getContext('webgl2')
  gl?.getExtension('WEBGL_lose_context')?.loseContext()
  return !!gl
}

export default function Landing({ data, home, tools }: { data: Portfolio; home: string; tools: ReactNode }) {
  const reduced = useReducedMotion()
  const [webgl, setWebgl] = useState(false)
  const [step, setStep] = useState(0)
  const [focus, setFocus] = useState<LeafKey | null>(null)
  const track = useRef<HTMLElement>(null)
  const progress = useRef(0)
  const demo = useMemo(() => demoLiasse(data), [data])
  const findings = useMemo(() => twin(data).findings, [data])
  const quantity = demo.threads.find(t => t.off && t.stops.length === 3)!
  const active = demo.clauses.findIndex(c => c.article === data.report.findings[1].contract_analysis!.citations[0].clause_number)
  const contract = useMemo(() => ({ name: demo.contract, clauses: demo.clauses, active }), [demo, active])
  const failed = useCallback(() => setWebgl(false), [])

  useEffect(() => setWebgl(hasWebgl()), [])
  useEffect(() => {
    const read = () => {
      const tops = [...track.current!.querySelectorAll<HTMLElement>('.chapter-stop')].map(s => s.offsetTop)
      const i = tops.filter(top => top <= scrollY).length - 1
      const next = i < 0 ? 0 : i >= tops.length - 1 ? tops.length - 1 : i + (scrollY - tops[i]) / (tops[i + 1] - tops[i])
      const closest = Math.round(next)
      progress.current = reduced ? closest : next
      setStep(closest)
    }
    read()
    addEventListener('scroll', read, { passive: true })
    addEventListener('resize', read)
    return () => { removeEventListener('scroll', read); removeEventListener('resize', read) }
  }, [reduced])
  useEffect(() => setFocus(null), [step])
  useEffect(() => {
    const close = (e: KeyboardEvent) => { if (e.key === 'Escape') setFocus(null) }
    addEventListener('keydown', close)
    return () => removeEventListener('keydown', close)
  }, [])

  const flat = <FlatLiasse leaves={demo.leaves}/>
  const chapter = (i: number, children: ReactNode) => <section className="chapter-stop" id={'etape-' + i} aria-label={steps[i]}><div>{children}</div></section>

  return <main ref={track} className="landing" tabIndex={-1}>
    <header className="mast"><Brand/>{tools}<Link className="enter" to={home}>Ouvrir la plateforme</Link></header>
    <div className="stage">
      {webgl ? <SceneBoundary fallback={flat}><Suspense fallback={null}>
        <Scene leaves={demo.leaves} threads={demo.threads} contract={contract} report={findings} progress={progress}
          focus={focus} choose={key => setFocus(key as LeafKey | null)} still={!!reduced} failed={failed}/>
      </Suspense></SceneBoundary> : flat}
    </div>

    {chapter(0, <>
      <h1>Trois pièces, un contrat, une décision</h1>
      <p>Trivium AI lit la commande, la réception et la facture, les compare ligne par ligne, puis cherche dans le contrat si l’écart est permis.</p>
      <div className="calls"><Link className="primary" to={home}>Ouvrir la plateforme <ArrowRight size={18}/></Link>
        <a href="#etape-1">Suivre un dossier <ArrowDown size={16}/></a></div>
      <div className="legend-pieces">{demo.leaves.map(l =>
        <button type="button" key={l.key} data-piece={l.key} aria-pressed={focus === l.key} onClick={() => setFocus(focus === l.key ? null : l.key)}>{l.title}</button>)}</div>
    </>)}
    {chapter(1, <>
      <h2>Chaque valeur garde sa place sur la page</h2>
      <p>Un modèle entraîné et des règles lisent les pièces, même scannées. Chaque montant, date ou quantité reste relié à l’endroit où il est imprimé. En cas de doute, la plateforme le signale au lieu de deviner.</p>
    </>)}
    {chapter(2, <>
      <h2><span>{quantity.stops[0].value} commandés,</span> <span>{quantity.stops[1].value} reçus,</span> <span>{quantity.stops[2].value} facturés</span></h2>
      <p>Les feuillets se superposent et chaque valeur cherche la sienne sur les autres pièces. Quand un fil devient rouge, les chiffres ne concordent pas. Le calcul est exact et ne passe jamais par l’IA.</p>
      <ul className="gaps">{findings.map(f => <li key={f.url}><span>{f.label}<small>{f.detail}</small></span><strong>{f.value}</strong></li>)}</ul>
    </>)}
    {chapter(3, <>
      <h2>Le contrat <span>permet-il</span> cet écart ?</h2>
      <p>Un agent cherche la clause, relit la pièce et vérifie sa conclusion. Sans citation retrouvée mot pour mot dans le contrat, il n’a pas le droit de conclure.</p>
      <blockquote>« {demo.clauses[active].quote} »<cite>Article {demo.clauses[active].article}, page {demo.clauses[active].page}</cite></blockquote>
    </>)}
    {chapter(4, <>
      <h2>La plateforme prépare, une personne décide</h2>
      <p>Le rapport réunit les écarts, les calculs et les preuves. Aucun paiement et aucun courrier ne partent seuls.</p>
      <div className="calls"><Link className="primary" to={home}>Ouvrir la plateforme <ArrowRight size={18}/></Link>
        <Link to="/digitalisation">Avant et après, en détail</Link></div>
      <small>Dossier de démonstration {data.report.dossier_id}, documents fictifs.</small>
    </>)}

    <nav className="route" aria-label="Étapes du contrôle"><ol>{steps.map((name, i) =>
      <li key={name}><a href={'#etape-' + i} aria-current={step === i ? 'step' : undefined}>{name}</a></li>)}</ol></nav>
  </main>
}
