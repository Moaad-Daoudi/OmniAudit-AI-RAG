import { Component, lazy, Suspense, useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { useReducedMotion } from 'motion/react'
import type { HttpApi, Piece } from './api/http'
import type { ExtractionResult } from './api/schemas'
import { leaf, order, threads, type Leaf, type PageKey, type Read } from './liasse'

const Scene = lazy(() => import('./LiasseScene'))

class SceneBoundary extends Component<{ children: ReactNode; fallback: ReactNode }> {
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  render() { return this.state.failed ? this.props.fallback : this.props.children }
}
const hasWebgl = () => {
  const gl = document.createElement('canvas').getContext('webgl2')
  gl?.getExtension('WEBGL_lose_context')?.loseContext()
  return !!gl
}
/** Les mêmes pages sans 3D, côte à côte. */
const Flat = ({ leaves }: { leaves: Leaf[] }) => <div className="flat-liasse">{leaves.map(l =>
  <figure key={l.key} data-piece={l.key}><figcaption>{l.title}<span>{l.number}</span></figcaption>
    <div style={{ aspectRatio: l.aspect / l.crop }}><img src={l.src} alt=""/></div></figure>)}</div>

/** Les trois vraies pièces du dossier, à tourner et à écarter : un fil relie chaque valeur à la même valeur ailleurs. */
export default function LiasseViewer({ api, read }: { api: HttpApi; read: { piece: Piece; result: ExtractionResult }[] }) {
  const reduced = useReducedMotion()
  const [images, setImages] = useState<Record<string, string>>()
  const [webgl, setWebgl] = useState(false)
  const [failed, setFailed] = useState(false)
  const [spread, setSpread] = useState(1)
  const [focus, setFocus] = useState<PageKey | null>(null)
  const lost = useCallback(() => setWebgl(false), [])
  const complete = order.every(key => read.some(r => r.piece.type === key && r.result.document && r.result.pages.length))

  useEffect(() => {
    if (!complete) return
    let live = true
    const urls: string[] = []
    setWebgl(hasWebgl())
    Promise.all(read.map(async ({ piece }) => {
      const url = URL.createObjectURL(await api.page(piece.id, 1))
      urls.push(url)
      return [piece.type, url] as const
    })).then(pairs => { if (live) setImages(Object.fromEntries(pairs)) }, () => { if (live) setFailed(true) })
    return () => { live = false; urls.forEach(url => URL.revokeObjectURL(url)) }
  }, [api, read, complete])

  const model = useMemo(() => {
    if (!complete || !images) return null
    const results = Object.fromEntries(read.map(r => [r.piece.type, r.result])) as unknown as Read
    return { leaves: order.map(key => leaf(key, results[key], images[key])), threads: threads(results) }
  }, [read, images, complete])

  if (!complete) return null
  if (failed) return <p>L’image des pièces n’est pas disponible pour la vue en 3D.</p>
  if (!model) return <p role="status">Préparation de la vue en 3D…</p>
  const broken = model.threads.filter(t => t.off)
  const flat = <Flat leaves={model.leaves}/>
  return <section className="viewer" aria-label="Pièces du dossier en 3D">
    <div className="viewer-stage">
      {webgl ? <SceneBoundary fallback={flat}><Suspense fallback={null}>
        <Scene leaves={model.leaves} threads={model.threads} spread={spread} focus={focus} choose={setFocus} still={!!reduced} failed={lost}/>
      </Suspense></SceneBoundary> : flat}
    </div>
    <div className="viewer-tools">
      {model.leaves.map(l => <button type="button" key={l.key} data-piece={l.key} aria-pressed={focus === l.key}
        onClick={() => setFocus(focus === l.key ? null : l.key)}>{l.title}</button>)}
      {webgl && <label>Écarter les pièces<input type="range" min=".35" max="1.45" step=".01" value={spread} disabled={!!focus}
        onChange={e => setSpread(Number(e.target.value))}/></label>}
    </div>
    <p>{model.threads.length ? `${model.threads.length} valeur${model.threads.length > 1 ? 's reliées' : ' reliée'} d’une pièce à l’autre` : 'Aucune valeur n’a pu être reliée d’une pièce à l’autre'}{broken.length > 0 && <>, dont {broken.length} qui ne {broken.length > 1 ? 'concordent' : 'concorde'} pas : {broken.map((t, i) =>
      <span key={t.id}>{i > 0 && ', '}<b>{t.label}</b> ({t.stops.map(s => s.value.replace('.', ',')).join(' → ')})</span>)}</>}.
      {webgl && ' Glissez pour tourner, cliquez sur une pièce pour la lire.'}</p>
  </section>
}
