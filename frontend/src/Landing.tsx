import { useMemo, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { ArrowDown, ArrowRight } from 'lucide-react'
import type { Portfolio } from './api'
import AuditTable from './AuditTable'
import { Brand } from './Brand'
import { controls } from './controls'
import Film from './Film'
import Gravure from './Gravure'
import type { Petal } from './engraving'
import { order } from './liasse'
import type { PageImage } from './pages'

const steps = ['Réunir', 'Lire', 'Comparer', 'Chercher', 'Décider']
/** Trois façons d’entrer, avec l’arrêt du film qui leur ressemble. */
const doors = [
  ['/cockpit', 1, 'Contrôler un dossier', 'Déposez les pièces, suivez le contrôle, ouvrez chaque preuve.'],
  ['/assistant', 3, 'Interroger les dossiers', 'Posez une question en français. La réponse cite ses sources.'],
  ['/qualite', 2, 'Vérifier les mesures', 'Ce que les modèles réussissent, et ce qu’ils ratent encore.'],
] as const
const fr = (n: number, digits = 2) => n.toLocaleString('fr-FR', { minimumFractionDigits: digits, maximumFractionDigits: digits })
const start = { price: 12.5, quantity: 110, days: 5 }
const agreed = { price: 11.9, quantity: 100, days: 0 }
const images: PageImage = async piece => `/evidence/${piece}-1.png`

/** Les seuils du contrat de démonstration : articles 4.2, 9 et 8.1. */
function gaps({ price, quantity, days }: typeof start) {
  const rise = (price / agreed.price - 1) * 100, more = quantity - agreed.quantity
  const petal = (size: number, refused: boolean): Petal => size < .01 ? { d: 0, h: 0 } : { d: Math.min(2.2, Math.max(.35, size)), h: refused ? 1 : 0 }
  return [
    { ...petal(rise / 5, rise > 3), value: rise < .01 ? 'Concorde' : `+${fr(rise)} %`, answer: rise < .01 ? '' : rise > 3 ? 'refusé, plafond 3 %' : 'admis, plafond 3 %' },
    { ...petal(more / 10, more > 5), value: more ? `+${more}` : 'Concorde', answer: more ? more > 5 ? 'refusé, tolérance 5 %' : 'admis, tolérance 5 %' : '' },
    { ...petal(days / 5, true), value: days ? `+${days} jour${days > 1 ? 's' : ''}` : 'Concorde', answer: days ? `pénalité de ${fr(days * .5, 1)} %` : '' },
  ]
}

export default function Landing({ data, home, tools }: { data: Portfolio; home: string; tools: ReactNode }) {
  const [step, setStep] = useState(0)
  const [values, setValues] = useState(start)
  const [chosen, choose] = useState(0)
  const track = useRef<HTMLDivElement>(null)
  const { docs, report } = data
  const rows = useMemo(() => controls(docs, report, 'EUR'), [docs, report])
  const found = gaps(values), real = gaps(start)
  const moved = rows.map(r => {
    const i = ['price_variance', 'quantity_over_po', 'late_delivery'].indexOf(r.finding?.type ?? '')
    return i < 0 ? r.petal : { ...r.petal, ...found[i] }
  })
  const citation = rows.find(r => r.finding)!.finding!.contract_analysis!.citations[0]
  const agrees = found.every(g => !g.d)

  const chapter = (i: number, children: ReactNode) => <section className="chapter" id={'etape-' + i} aria-label={steps[i]}
    onFocus={() => { if (step !== i) document.getElementById('etape-' + i)?.scrollIntoView() }}><div className="panel-text">{children}</div></section>
  /** Le trait va de la valeur commandée à la valeur facturée ; l’encoche marque ce que le contrat admet. */
  const slider = (label: string, key: keyof typeof start, max: number, by: number, i: number, limit: number) => {
    const at = (n: number) => `${(n - agreed[key]) / (max - agreed[key]) * 100}%`
    return <label>{label}
      <span data-off={found[i].h > 0 || undefined}>{found[i].value}<small>{found[i].answer}</small></span>
      <input type="range" min={agreed[key]} max={max} step={by} value={values[key]} data-off={found[i].h > 0 || undefined}
        style={{ '--p': at(values[key]), '--seuil': at(limit) } as CSSProperties} onChange={e => setValues({ ...values, [key]: Number(e.target.value) })}/></label>
  }

  return <main className="landing nuit" tabIndex={-1}>
    <header className="mast"><Brand/>{tools}<Link className="enter" to={home}>Ouvrir la plateforme</Link></header>
    <div className="story" ref={track}>
      <Film track={track} step={step} onStep={setStep}/>
      <div className="chapters">
        {chapter(0, <>
          <h1>Trois pièces, une preuve</h1>
          <div className="foot">
            <p>La commande, la réception et la facture se rejoignent ici. VeriDoc AI les lit, les compare et cherche dans le contrat l’article qui tranche.</p>
            <div className="calls"><Link className="primary" to={home}>Ouvrir la plateforme<ArrowRight size={18}/></Link>
              <a href="#etape-1">Suivre un contrôle<ArrowDown size={16}/></a></div>
          </div>
        </>)}
        {chapter(1, <>
          <h2>Chaque valeur est lue à sa place</h2>
          <p>Un modèle entraîné et des règles lisent chaque pièce, même scannée. Chaque montant, date ou quantité garde sa position sur la page. En cas de doute, la valeur est signalée, jamais devinée.</p>
        </>)}
        {chapter(2, <>
          <h2>Un écart se voit tout de suite</h2>
          <p>Un fil relie chaque valeur d’une pièce à l’autre. Le calcul est exact et ne passe jamais par l’IA.</p>
          <dl className="gaps">{['Prix du roulement', 'Quantité de joints', 'Date de livraison'].map((name, i) =>
            <div key={name}><dt>{name}</dt><dd>{real[i].value}<small>{real[i].answer}</small></dd></div>)}</dl>
        </>)}
        {chapter(3, <>
          <h2>Le contrat tranche, article à l’appui</h2>
          <p>Un agent cherche l’article, relit la pièce et vérifie sa conclusion. Sans phrase retrouvée mot pour mot dans le contrat, il n’a pas le droit de conclure.</p>
          <blockquote>« {citation.quote} »</blockquote><p className="where">Article {citation.clause_number}, page {citation.page}</p>
        </>)}
        {chapter(4, <>
          <h2>Une personne décide</h2>
          <p>La plateforme réunit les écarts, les calculs et les preuves, puis prépare le courrier. Aucun paiement et aucun envoi ne partent seuls.</p>
          <div className="calls"><Link className="primary" to={home}>Ouvrir la plateforme<ArrowRight size={18}/></Link><a href="#essai">Essayer un contrôle<ArrowDown size={16}/></a></div>
        </>)}
      </div>
      <nav className="route" aria-label="Étapes du contrôle"><ol>{steps.map((name, i) =>
        <li key={name}><a href={'#etape-' + i} aria-current={step === i ? 'step' : undefined}>{name}</a></li>)}</ol></nav>
    </div>
    <div className="voile" aria-hidden="true"/>
    <section className="essay" id="essai">
      <div>
        <h2>Bougez une valeur, l’empreinte change</h2>
        <p>Un contrôle, un pétale. Quand les pièces concordent, la gravure est parfaite. Un écart la déforme à l’endroit exact. L’encoche sur chaque trait marque la limite du contrat.</p>
        <div className="sliders">
          {slider('Prix facturé du roulement', 'price', 13, .05, 0, agreed.price * 1.03)}
          {slider('Quantité facturée de joints', 'quantity', 120, 1, 1, agreed.quantity * 1.05)}
          {slider('Retard de livraison', 'days', 12, 1, 2, 0)}
        </div>
        <button type="button" onClick={() => setValues(agrees ? start : agreed)}>{agrees ? 'Remettre les écarts' : 'Tout remettre d’accord'}</button>
      </div>
      <Gravure id="demonstration" list={moved} tags label="Gravure du dossier de démonstration, déformée aux contrôles en écart"/>
    </section>
    <section className="landing-table" id="table">
      <h2>Tout le contrôle tient sur une feuille</h2>
      <p>Choisissez une ligne : la valeur imprimée, le calcul et l’article du contrat s’affichent aussitôt. Ce dossier est fictif, ses résultats sont ceux des vrais services.</p>
      <AuditTable rows={rows} chosen={chosen} choose={choose} report={report} currency="EUR" load={images} ids={Object.fromEntries(order.map(k => [k, k]))}
        numbers={{ purchase_order: docs.purchase_order.document.po_number.value, goods_received_note: docs.goods_received_note.document.grn_number.value, invoice: docs.invoice.document.invoice_number.value }}/>
    </section>
    <nav className="doors" aria-label="Entrer dans la plateforme">
      <h2>Par où commencer</h2>
      <ul>{doors.map(([to, shot, title, text]) => <li key={to}><Link to={to}>
        <img src={`/film/ecran-${shot}.webp`} alt="" loading="lazy"/><b>{title}</b><span>{text}</span></Link></li>)}</ul>
    </nav>
  </main>
}
