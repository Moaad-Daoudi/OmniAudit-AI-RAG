import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useLocation, useParams } from 'react-router-dom'
import { ArrowLeft, ArrowRight, Copy, Route as RouteIcon } from 'lucide-react'
import { choices, pieces, type Account, type Detail, type HttpApi, type Kind, type Piece } from './api/http'
import type { AuditReport, Invoice, PurchaseOrder } from './api/schemas'
import { Talk } from './Assistant'
import AuditTable from './AuditTable'
import { controls, type Pages } from './controls'
import { names } from './fields'
import { disputed, explain, labels, letter, overcharged, penalty, reserve, shown, summary, verdicts } from './findings'
import Gravure, { Mini } from './Gravure'
import type { Petal } from './engraving'
import { order, type PageKey } from './liasse'
import { date, risks } from './model'
import { usePages } from './pages'
import { amount, missing, Remote, useAction, Waiting } from './remote'
import { pieceOrder } from './Pieces'
import Reading from './Reading'
import ReviewPanel from './ReviewPanel'
import { backdrop } from './Head'

type Props = { api: HttpApi; account: Account }
type Data = Awaited<ReturnType<HttpApi['detail']>>
type StepKey = 'table' | 'pieces' | 'rapport' | 'decision'

const STEPS: readonly { key: StepKey; label: string }[] = [
  { key: 'table', label: 'Table d’audit' },
  { key: 'pieces', label: 'Pièces' },
  { key: 'rapport', label: 'Rapport et courrier' },
  { key: 'decision', label: 'Décision' },
]

export default function Case(props: Props) {
  const id = useParams().id!
  return <Dossier key={id} id={id} {...props}/>
}

export const tones = (status: string) => status.startsWith('Conforme') ? 'green'
  : status.includes('non justifié') || status.startsWith('Erreur') ? 'red'
  : status === 'À vérifier' ? 'amber' : 'blue'

const plural = (n: number, one: string, many = one + 's') => `${n} ${n > 1 ? many : one}`

/** Ce qu’il faut savoir et faire en ouvrant le dossier. */
function outlook({ item, progress, history, report }: Data, decider: boolean): { tone: string; title: string; text: string; step: StepKey; action: string } {
  const absent = (Object.keys(pieces) as Kind[]).filter(kind => !item.documents.some(d => d.type === kind))
  if (item.status === 'Erreur de traitement')
    return { tone: 'red', title: 'Le traitement n’a pas abouti', text: progress.erreur ?? 'Relancez le contrôle.', step: 'pieces', action: 'Voir les pièces' }
  if (absent.length)
    return { tone: 'blue', title: absent.length === 4 ? 'Ajoutez les quatre pièces' : `Il manque ${plural(absent.length, 'pièce')}`,
      text: 'À importer : ' + absent.map(kind => pieces[kind].toLowerCase()).join(', ') + '.', step: 'pieces', action: 'Ajouter les pièces' }
  if (!report)
    return { tone: 'blue', title: item.obsolete ? 'Une pièce a changé : le contrôle est à refaire' : 'Les quatre pièces sont là',
      text: 'Le contrôle compare les pièces, cherche les clauses du contrat et rédige la synthèse.', step: 'pieces', action: 'Aller au contrôle' }
  const doubtful = progress.lecture?.reduce((sum, l) => sum + l.a_verifier, 0) ?? 0
  const decided = history.decisions.filter(d => d.report_version === item.version).at(-1)
  if (decided)
    return { tone: 'green', title: 'Décision enregistrée : ' + choices[decided.decision].toLowerCase(), text: decided.motif, step: 'decision', action: 'Voir la décision' }
  const next = decider ? { step: 'decision' as const, action: 'Passer à la décision' } : { step: 'rapport' as const, action: 'Lire le rapport' }
  const found = disputed(report)
  if (found.length)
    return { tone: 'red', title: plural(found.length, 'écart') + ' à régler avant de payer', text: 'Chaque ligne en écart montre la valeur imprimée, le calcul et l’article du contrat.', ...next }
  if (report.findings.length)
    return { tone: 'amber', title: plural(report.findings.length, 'écart justifié', 'écarts justifiés') + ' par le contrat',
      text: 'Le contrat admet ces écarts. Relisez l’article cité avant de décider.', ...next }
  if (item.status === 'À vérifier')
    return { tone: 'amber', title: 'Une vérification est nécessaire', text: 'Aucun écart relevé, mais une information n’est pas assez sûre.', step: 'rapport', action: 'Lire les réserves' }
  return { tone: 'green', title: 'Commande, réception et facture concordent', text: 'Aucun écart relevé. Il reste à décider.' + (doubtful ? ` ${plural(doubtful, 'valeur lue reste', 'valeurs lues restent')} à vérifier dans les pièces.` : ''), ...next }
}

type Loaded = Data & { read: Pages }

/** Ce que la liste connaît déjà du dossier : son nom et sa gravure s’affichent sans attendre. */
export type Preview = { supplier: string; contrat: string | null; status: string; list: Petal[] }
const Sketch = ({ id, preview }: { id: string; preview: Preview }) => <section className="case-head nuit" style={backdrop(0)} data-waiting>
  <div className="gravure"><Mini id={id} list={preview.list} size={240} strands={5}/></div>
  <div className="case-name"><h1>{preview.supplier}</h1><p>Contrat {preview.contrat ?? missing}</p>
    <span className={'badge ' + tones(preview.status)}>{preview.status.replace(' — ', ', ')}</span></div>
  <Waiting label="Ouverture des pièces"/>
</section>

/** La gravure du dossier, ce qu’il faut en retenir, et la prochaine chose à faire. */
function Head({ data, decider, rows, chosen, choose, go }: {
  data: Loaded; decider: boolean; rows: ReturnType<typeof controls>; chosen?: number; choose: (i: number) => void; go: (step: StepKey) => void
}) {
  const { item, report, progress } = data
  const view = outlook(data, decider)
  const extra = report ? overcharged(report) : 0
  const rate = report && penalty(report)
  const doubtful = progress.lecture?.reduce((sum, l) => sum + l.a_verifier, 0) ?? 0
  const list = useMemo(() => rows.map(r => r.petal), [rows])
  const gaps = rows.filter(r => r.finding)
  return <section className="case-head nuit" style={backdrop(0)} data-tone={view.tone} data-empty={!report || undefined}>
    <Gravure list={list} id={item.id} strands={12} chosen={chosen} choose={rows.length > 2 && rows.length <= 12 ? choose : undefined}
      label={!report ? 'Gravure du dossier, avant contrôle' : gaps.length ? `Gravure du dossier : ${gaps.length} contrôle(s) en écart sur ${rows.length}` : 'Gravure du dossier : tout concorde'}/>
    <div className="case-name">
      <h1>{item.supplier}</h1>
      <p>Contrat {item.contrat ?? missing}, dossier créé le {date(item.date)}{item.risk && <>, risque <b className={item.risk}>{risks[item.risk].toLowerCase()}</b></>}</p>
      <span className={'badge ' + tones(item.status)}>{item.status.replace(' — ', ', ')}</span>
    </div>
    <div className="case-next"><h2>{view.title}</h2><p>{view.text}</p>
      <button type="button" className="primary" onClick={() => go(view.step)}>{view.action}<ArrowRight size={16}/></button></div>
    {report && <dl className="ledger">
      <div><dt>Montant de la facture, HT</dt><dd>{amount(item, 'symbol')}</dd></div>
      <div data-tone={extra > 0 ? 'red' : undefined}><dt>Facturé en trop, HT</dt><dd>{amount({ amount: extra, devise: item.devise }, 'symbol')}</dd></div>
      <div data-tone={rate ? 'red' : undefined}><dt>Pénalité de retard</dt><dd>{rate ? rate + ' %' : 'Aucune'}</dd></div>
      <div data-tone={doubtful ? 'amber' : undefined}><dt>Valeurs lues à vérifier</dt><dd>{doubtful}</dd></div>
    </dl>}
  </section>
}

function Dossier({ id, api, account }: Props & { id: string }) {
  const [revision, refresh] = useState(0)
  const { run, busy, notice } = useAction()
  const preview = (useLocation().state as { preview?: Preview } | null)?.preview
  const load = useCallback(async (): Promise<Loaded> => {
    const data = await api.detail(id)
    // Une pièce illisible ne doit pas cacher les autres.
    const read = await Promise.all(order.map(async kind => {
      const doc = data.report && data.item.documents.find(d => d.type === kind)
      return [kind, doc ? await api.extraction(doc.id).catch(() => null) : null] as const
    }))
    return { ...data, read: Object.fromEntries(read) }
  }, [api, id, revision])

  return <>
    <nav className="case-links nuit" aria-label="Autour du dossier">
      <Link to="/dossiers"><ArrowLeft size={16}/>Dossiers</Link>
      <Link to={'/dossiers/' + id + '/parcours'}><RouteIcon size={16}/>Parcours et pièces en 3D</Link>
      <Link to={'/journal?dossier_id=' + id}>Journal du dossier</Link>
    </nav>
    {notice}
    <Remote load={load} keep wait={preview && <Sketch id={id} preview={preview}/>}>{data => <Body {...{ api, account, data, busy }} refresh={() => refresh(n => n + 1)}
      change={(label, action) => run(label, async () => {
        try { await action() }
        finally { refresh(n => n + 1) }
      })}/>}</Remote>
  </>
}

function Body({ api, account, data, busy, refresh, change }: Props & {
  data: Loaded; busy: boolean; refresh: () => void; change: (label: string, action: () => Promise<unknown>) => void
}) {
  const { item, progress, history, report, read } = data
  const [chosenStep, setStep] = useState<StepKey>()
  const [reading, setReading] = useState<Piece>()
  const writer = account.permissions.includes('dossiers:traitement')
  const decider = account.permissions.includes('dossiers:decision')
  const step = report ? chosenStep ?? 'table' : 'pieces'
  const rows = useMemo(() => report ? controls(read, report, item.devise) : [], [read, report, item.devise])
  // La première ligne en écart s’ouvre d’elle-même.
  const [picked, setPicked] = useState<number>()
  const chosen = picked ?? Math.max(0, rows.findIndex(r => r.finding))
  const load = usePages(api)
  const ids = Object.fromEntries(order.map(k => [k, item.documents.find(d => d.type === k)?.id])) as Partial<Record<PageKey, string>>
  const contract = item.documents.find(d => d.type === 'contract')
  const text = (kind: PageKey, key: string) => (read[kind]?.document as Record<string, { value?: string | null } | undefined> | null | undefined)?.[key]?.value

  return <>
    {reading && <Reading api={api} piece={reading} close={() => setReading(undefined)}/>}
    <Head data={data} decider={decider} rows={rows} chosen={step === 'table' && rows.length ? chosen : undefined} go={setStep}
      choose={i => { setPicked(i); setStep('table') }}/>
    <div className="steps" role="group" aria-label="Contenu du dossier">{STEPS.map(s =>
      <button type="button" key={s.key} aria-current={step === s.key ? 'step' : undefined} disabled={!report && s.key !== 'pieces'}
        title={!report && s.key !== 'pieces' ? 'Disponible après le contrôle' : undefined} onClick={() => setStep(s.key)}>{s.label}</button>)}</div>

    {step === 'table' && report && (rows.length ? <AuditTable rows={rows} chosen={chosen} choose={setPicked} report={report} currency={item.devise} ids={ids} load={load}
      numbers={{ purchase_order: text('purchase_order', 'po_number'), goods_received_note: text('goods_received_note', 'grn_number'), invoice: text('invoice', 'invoice_number') }}
      open={contract && (c => <PdfModalButton api={api} id={contract.id} title="Ouvrir le contrat" page={c.page}/>)}>
      <Talk api={api} scope={{ dossier: item.id }} title="Demander au dossier"/>
    </AuditTable> : <div className="sheet"><h2>Aucune ligne à comparer</h2><p>Les pièces ne contiennent pas de ligne lisible. Ouvrez l’onglet Pièces pour vérifier leur lecture.</p></div>)}

    {step === 'pieces' && <div className="sheet">
      <div className="heading">
        <h2>Pièces du dossier <small>{progress.avancement.pieces} sur {progress.avancement.attendues}</small></h2>
        <button disabled={busy} onClick={refresh}>Actualiser</button>
      </div>
      {progress.avertissements.map(w => <p key={w} role="alert">{w}</p>)}
      <ul className="piece-list">
        {pieceOrder.map(kind => {
          const doc = item.documents.find(d => d.type === kind)
          const lines = doc && progress.lecture?.find(l => l.id === doc.id)
          return <li key={kind} data-piece={kind} data-absent={!doc || undefined}>
            <div><b>{pieces[kind]}</b><small>{doc?.nom ?? 'En attente'}</small></div>
            <p>{lines && lines.lues + lines.a_verifier > 0 && <span className={lines.a_verifier ? 'amber' : 'green'}>
              {plural(lines.lues, 'valeur lue', 'valeurs lues')}{lines.a_verifier > 0 && `, ${lines.a_verifier} à vérifier`}</span>}</p>
            <div className="flow">
              {doc && kind !== 'contract' && <button type="button" onClick={() => setReading(doc)}>Voir la lecture</button>}
              {doc && <PdfModalButton api={api} id={doc.id} title={doc.nom}/>}
              {writer && <label className="file">{doc ? 'Remplacer' : 'Importer'} le PDF
                <input type="file" name={kind} aria-label={`${doc ? 'Remplacer' : 'Importer'} : ${pieces[kind]}`} accept="application/pdf,.pdf" disabled={busy} onChange={e => {
                  const file = e.target.files?.[0]
                  e.target.value = ''
                  if (file) change('Lecture en cours : ' + pieces[kind], () => api.upload(item.id, kind, file))
                }}/></label>}
            </div>
          </li>
        })}
      </ul>
      {writer && <button className="primary" disabled={busy || progress.avancement.pieces !== progress.avancement.attendues}
        onClick={() => change('Contrôle en cours', () => api.audit(item.id))}>{report ? 'Relancer le contrôle' : 'Lancer le contrôle'}</button>}
    </div>}

    {step === 'rapport' && report && <Report api={api} item={item} report={report}/>}

    {step === 'decision' && <>
      {!decider && <div className="sheet" role="status">
        La personne qui prépare un dossier ne peut pas l’approuver. Choisissez le rôle <b>Approbateur</b> dans
        le menu pour enregistrer une décision.
      </div>}
      <ReviewPanel api={api} item={item} history={history} refresh={refresh}
        allowed={!!report && !busy && item.status !== 'Erreur de traitement' && decider && item.affectation_id === account.id}/>
    </>}
  </>
}

function PdfModalButton({ api, id, title, page }: { api: HttpApi; id: string; title: string; page?: number }) {
  const [blob, setBlob] = useState<Blob>()
  const { run, notice, busy } = useAction()
  return <>
    <button disabled={busy} onClick={() => run('Ouverture', async () => setBlob(await api.pdf(id)))}>
      {page == null ? 'Ouvrir le PDF' : `${title}, p. ${page}`}
    </button>
    {notice}
    {blob && <Viewer blob={blob} title={title} page={page} close={() => setBlob(undefined)}/>}
  </>
}

function Viewer({ blob, title, page, close }: { blob: Blob; title: string; page?: number; close: () => void }) {
  const [url, setUrl] = useState('')
  useEffect(() => {
    const source = URL.createObjectURL(blob)
    setUrl(source + (page == null ? '' : '#page=' + page))
    return () => URL.revokeObjectURL(source)
  }, [blob, page])
  return <dialog ref={el => { if (el && !el.open) el.showModal() }} onCancel={close}>
    <div className="heading"><b>{title}{page != null && `, page ${page}`}</b>
      <button onClick={close}>Fermer</button></div>
    {url && <iframe title={title} src={url}/>}
  </dialog>
}

/** La synthèse n'est attribuée à un modèle que si le rapport en nomme un vrai. */
export function Synthesis({ report }: { report: AuditReport }) {
  const model = String(report.metadata?.tolerance_config?.model_info ?? '')
  if (!report.executive_summary || !model.startsWith('ollama:')) return null
  return <section className="synthesis" aria-label="Synthèse">
    <h2>Synthèse</h2>
    <p>{summary(report)}</p>
    <small>Rédigée avec {model.slice(7)} à partir des écarts calculés par les règles. À relire avant toute décision.</small>
  </section>
}

/** Brouillon à relire : la plateforme n’envoie jamais de courrier. */
function Letter({ api, item, report }: { api: HttpApi; item: Detail; report: AuditReport }) {
  const [copied, setCopied] = useState(false)
  const load = useCallback(async () => {
    const read = async (kind: Kind) => {
      const doc = item.documents.find(d => d.type === kind)
      return doc ? (await api.extraction(doc.id).catch(() => null))?.document : null
    }
    const [invoice, order] = await Promise.all([read('invoice'), read('purchase_order')])
    return {
      invoice: (invoice as Invoice | null)?.invoice_number?.value,
      order: (order as PurchaseOrder | null)?.po_number?.value,
    }
  }, [api, item])
  if (!disputed(report).length) return null
  return <Remote load={load}>{numbers => {
    const text = letter(report, numbers, item.devise)
    return text && <section className="sheet letter">
      <div className="heading"><h2>Courrier proposé au fournisseur</h2>
        <button type="button" onClick={() => navigator.clipboard.writeText(text.subject + '\n\n' + text.body).then(() => setCopied(true), () => {})}>
          <Copy size={15}/>{copied ? 'Copié' : 'Copier'}</button></div>
      <p><b>Objet : {text.subject}</b></p>
      <div className="letter-body">{text.body}</div>
      <small>Brouillon écrit à partir des écarts calculés et des clauses citées. À relire : rien n’est envoyé.</small>
    </section>
  }}</Remote>
}

function Report({ api, item, report }: { api: HttpApi; item: Detail; report: AuditReport }) {
  const { run, notice, busy } = useAction()
  const contract = item.documents.find(d => d.type === 'contract')
  function download(format: 'json' | 'csv') {
    run('Téléchargement', async () => {
      const blob = await api.export(item.id, item.version, format)
      const link = document.createElement('a')
      link.download = 'rapport-' + item.id + '-v' + item.version + '.' + format
      link.href = URL.createObjectURL(blob)
      link.click()
      window.setTimeout(() => URL.revokeObjectURL(link.href), 1000)
    })
  }
  return <><section className="sheet" id="rapport">
    <div className="heading">
      <h2>Rapport <small>version {item.version}</small></h2>
      <div className="flow">{(['json', 'csv'] as const).map(f =>
        <button disabled={busy} key={f} onClick={() => download(f)}>Exporter {f.toUpperCase()}</button>)}</div>
    </div>
    {notice}
    <Synthesis report={report}/>
    {report.findings.map(f => <article key={f.discrepancy_id} data-finding={f.type}>
      <h2>{labels[f.type] ?? f.type}{f.line_reference && ', ' + f.line_reference}</h2>
      <p>{explain(f)}</p>
      {f.contract_analysis && <p><b>{verdicts[f.contract_analysis.status] ?? f.contract_analysis.status}</b></p>}
      <dl className="flow">{Object.entries(f.deltas).map(([k, v]) =>
        <div key={k}><dt>{labels[k] ?? k}</dt><dd>{shown(k, v, item.devise)}</dd></div>)}</dl>
      <div className="flow">{f.document_evidence.map((ref, i) => {
        const doc = item.documents.find(d => d.id === ref.document_id)
        return doc ? <PdfModalButton key={i} api={api} id={doc.id} title={pieces[doc.type]} page={ref.page}/> :
          <p key={i}>Pièce {missing}, p. {ref.page ?? missing}</p>
      })}</div>
      {f.contract_analysis?.citations.length ? f.contract_analysis.citations.map((c, i) =>
        <blockquote key={i}><b>Article {c.clause_number ?? missing}, page {c.page ?? missing}</b>
          <p>{c.quote ?? missing}</p>
          {contract && report.contract_id === item.contrat && <PdfModalButton api={api} id={contract.id} title="Contrat" page={c.page}/>}
        </blockquote>) : <p>Aucune clause applicable retrouvée.</p>}
    </article>)}
    {!!report.limitations.length && <div className="reserves"><h2>À vérifier</h2><ul>{[...new Set(report.limitations.map(l =>
      reserve(l, item.documents, report.findings, pieces, names)))].map(l => <li key={l}>{l}</li>)}</ul></div>}
  </section>
  <Letter api={api} item={item} report={report}/></>
}
