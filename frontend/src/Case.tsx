import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeft, ArrowRight, Copy, Route as RouteIcon, ZoomIn } from 'lucide-react'
import { choices, pieces, type Account, type Detail, type HttpApi, type Kind, type Piece } from './api/http'
import type { AuditReport, ExtractionResult, GoodsReceivedNote, Invoice, PurchaseOrder } from './api/schemas'
import { names } from './fields'
import {
  contractCheck, disputed, exactFormula, explain, findingChip, labels, letter, overcharged, penalty, reserve, sentence, shown, summary, verdicts,
} from './findings'
import { date, risks } from './model'
import { amount, missing, Remote, useAction } from './remote'
import { pieceOrder } from './Pieces'
import { displayAmount } from './amount'
import Reading from './Reading'
import ReviewPanel from './ReviewPanel'

type Props = { api: HttpApi; account: Account }
type Data = Awaited<ReturnType<HttpApi['detail']>>
type StepKey = 'rapprochement' | 'preuves' | 'rapport' | 'decision'

const STEPS: readonly { key: StepKey; label: string }[] = [
  { key: 'rapprochement', label: 'Pièces' },
  { key: 'preuves', label: 'Preuves' },
  { key: 'rapport', label: 'Rapport' },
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
function outlook({ item, progress, history, report }: Data): { tone: string; title: string; text: string | string[]; step: StepKey; action: string } {
  const absent = (Object.keys(pieces) as Kind[]).filter(kind => !item.documents.some(d => d.type === kind))
  if (item.status === 'Erreur de traitement')
    return { tone: 'red', title: 'Le traitement n’a pas abouti', text: progress.erreur ?? 'Relancez le contrôle.', step: 'rapprochement', action: 'Voir les pièces' }
  if (absent.length)
    return { tone: 'blue', title: absent.length === 4 ? 'Ajoutez les quatre pièces' : `Il manque ${plural(absent.length, 'pièce')}`,
      text: 'À importer : ' + absent.map(kind => pieces[kind].toLowerCase()).join(', ') + '.', step: 'rapprochement', action: 'Ajouter les pièces' }
  if (!report)
    return { tone: 'blue', title: item.obsolete ? 'Une pièce a changé : le contrôle est à refaire' : 'Les quatre pièces sont là',
      text: 'Le contrôle compare les pièces, cherche les clauses du contrat et rédige la synthèse.', step: 'rapprochement', action: 'Aller au contrôle' }
  const doubtful = progress.lecture?.reduce((sum, l) => sum + l.a_verifier, 0) ?? 0
  const decided = history.decisions.filter(d => d.report_version === item.version).at(-1)
  if (decided)
    return { tone: 'green', title: 'Décision enregistrée : ' + choices[decided.decision].toLowerCase(), text: decided.motif, step: 'decision', action: 'Voir la décision' }
  const found = disputed(report)
  if (found.length)
    return { tone: 'red', title: plural(found.length, 'écart') + ' à régler avant de payer', text: found.map(explain), step: 'preuves', action: 'Vérifier les preuves' }
  if (report.findings.length)
    return { tone: 'amber', title: plural(report.findings.length, 'écart justifié', 'écarts justifiés') + ' par le contrat',
      text: report.findings.map(explain), step: 'preuves', action: 'Vérifier les preuves' }
  if (item.status === 'À vérifier')
    return { tone: 'amber', title: 'Une vérification est nécessaire', text: 'Aucun écart relevé, mais une information n’est pas assez sûre.', step: 'rapport', action: 'Lire les réserves' }
  return { tone: 'green', title: 'Commande, réception et facture concordent', text: 'Aucun écart relevé. Il reste à décider.' + (doubtful ? ` ${plural(doubtful, 'valeur lue reste', 'valeurs lues restent')} à vérifier dans les pièces.` : ''), step: 'decision', action: 'Passer à la décision' }
}

function Outlook({ data, go }: { data: Data; go: (step: StepKey) => void }) {
  const { item, report } = data
  const view = outlook(data)
  const extra = report ? overcharged(report) : 0
  const rate = report && penalty(report)
  return <section className="sheet outlook" data-tone={view.tone} aria-label="Résumé du dossier">
    <div><h2>{view.title}</h2>{typeof view.text === 'string' ? <p>{view.text}</p> : <ul>{view.text.map(t => <li key={t}>{t}</li>)}</ul>}</div>
    {report && <dl>
      {extra > 0 && <div><dt>Facturé en trop, HT</dt><dd>{amount({ amount: extra, devise: item.devise }, 'symbol')}</dd></div>}
      {rate && <div><dt>Pénalité de retard</dt><dd>{rate} %</dd></div>}
      <div><dt>Montant de la facture, HT</dt><dd>{amount(item, 'symbol')}</dd></div>
    </dl>}
    <button type="button" className="primary" onClick={() => go(view.step)}>{view.action}<ArrowRight size={15}/></button>
  </section>
}

function Dossier({ id, api, account }: Props & { id: string }) {
  const [revision, refresh] = useState(0)
  const [chosen, setStep] = useState<StepKey>()
  const [findingIdx, setFindingIdx] = useState(0)
  const [reading, setReading] = useState<Piece>()
  const load = useCallback(() => api.detail(id), [api, id, revision])
  const { run, busy, notice } = useAction()
  const writer = account.permissions.includes('dossiers:traitement')

  function change(label: string, action: () => Promise<unknown>) {
    run(label, async () => {
      try { await action() }
      finally { refresh(n => n + 1) }
    })
  }

  return <>
    <div className="heading case-links">
      <Link to="/dossiers"><ArrowLeft size={16}/> Retour aux dossiers</Link>
      <div>
        <Link to={'/dossiers/' + id + '/parcours'}><RouteIcon size={16}/> Voir le parcours en 3D</Link>
        <Link to={'/journal?dossier_id=' + id}>Journal du dossier</Link>
      </div>
    </div>
    {notice}
    {reading && <Reading api={api} piece={reading} close={() => setReading(undefined)}/>}
    <Remote load={load}>{data => {
      const { item, progress, history, report } = data
      const step = report ? chosen ?? (report.findings.length ? 'preuves' : 'rapprochement') : 'rapprochement'
      const next = STEPS[STEPS.findIndex(s => s.key === step) + 1]
      return <>
        <div className="heading">
          <div>
            <h1>{item.supplier}</h1>
            <p>Contrat <code>{item.contrat ?? missing}</code>{item.contrat && item.documents.some(d => d.type === 'contract') &&
                <> · <Link to={'/questions?contrat=' + item.contrat}>Poser une question au contrat</Link></>} · Créé le {date(item.date)}
              {item.risk && <> · Risque <span className={item.risk}>{risks[item.risk].toLowerCase()}</span></>}</p>
          </div>
          <span className={'badge ' + tones(item.status)}>{item.status}</span>
        </div>
        <Outlook data={data} go={setStep}/>

        <nav className="panel steps" aria-label="Étapes du dossier">
          <ol>{STEPS.map(s => <li key={s.key}>
            <button type="button" aria-current={step === s.key ? 'step' : undefined}
              disabled={!report && s.key !== 'rapprochement'}
              title={!report && s.key !== 'rapprochement' ? 'Disponible après le contrôle' : undefined}
              onClick={() => setStep(s.key)}>{s.label}</button>
          </li>)}</ol>
          {report && next && <button type="button" onClick={() => setStep(next.key)}>{next.label}<ArrowRight size={15}/></button>}
        </nav>

        {step === 'rapprochement' && <>
          {report && <ThreeWayTable api={api} item={item} report={report}
            onInspect={index => { setFindingIdx(index); setStep('preuves') }}/>}
          <div className="sheet">
            <div className="heading">
              <h2>Pièces du dossier <small>({progress.avancement.pieces} sur {progress.avancement.attendues})</small></h2>
              <button disabled={busy} onClick={() => refresh(n => n + 1)}>Actualiser</button>
            </div>
            {progress.avertissements.map(w => <p key={w} role="alert">{w}</p>)}
            <div className="tiles">
              {pieceOrder.map(kind => {
                const doc = item.documents.find(d => d.type === kind)
                const read = doc && progress.lecture?.find(l => l.id === doc.id)
                return <div key={kind} className="piece" data-piece={kind} data-absent={!doc || undefined}>
                  <b>{pieces[kind]}</b><p>{doc?.nom ?? 'En attente'}</p>
                  {read && read.lues + read.a_verifier > 0 && <p className={read.a_verifier ? 'amber' : 'green'}>
                    {plural(read.lues, 'valeur lue', 'valeurs lues')}{read.a_verifier > 0 && ` · ${read.a_verifier} à vérifier`}</p>}
                  {doc && <div className="flow">
                    {kind !== 'contract' && <button type="button" onClick={() => setReading(doc)}>Voir la lecture</button>}
                    <PdfModalButton api={api} id={doc.id} title={doc.nom}/>
                  </div>}
                  {writer && <label>{doc ? 'Remplacer' : 'Importer'} le PDF
                    <input type="file" name={kind} accept="application/pdf,.pdf" disabled={busy} onChange={e => {
                      const file = e.target.files?.[0]
                      e.target.value = ''
                      if (file) change('Lecture en cours · ' + pieces[kind], () => api.upload(id, kind, file))
                    }}/>
                  </label>}
                </div>
              })}
            </div>
            {writer && <button className="primary"
              disabled={busy || progress.avancement.pieces !== progress.avancement.attendues}
              onClick={() => change('Contrôle en cours', async () => { await api.audit(id); setStep(undefined) })}>
              {report ? 'Relancer le contrôle' : 'Lancer le contrôle'}
            </button>}
          </div>
        </>}

        {step === 'preuves' && report && <ProofWorkbench api={api} item={item} report={report}
          index={Math.min(findingIdx, Math.max(0, report.findings.length - 1))} onSelect={setFindingIdx}/>}

        {step === 'rapport' && report && <Report api={api} item={item} report={report}/>}

        {step === 'decision' && <>
          {!account.permissions.includes('dossiers:decision') && <div className="sheet" role="status">
            La personne qui prépare un dossier ne peut pas l’approuver. Choisissez le rôle <b>Approbateur</b> en
            haut à droite pour enregistrer une décision.
          </div>}
          <ReviewPanel api={api} item={item} history={history} refresh={() => refresh(n => n + 1)}
            allowed={!!report && !busy && item.status !== 'Erreur de traitement' &&
              account.permissions.includes('dossiers:decision') && item.affectation_id === account.id}/>
        </>}
      </>
    }}</Remote>
  </>
}

function ThreeWayTable({
  api, item, report, onInspect,
}: {
  api: HttpApi
  item: Detail
  report: AuditReport
  onInspect: (findingIdx: number) => void
}) {
  const [docs, setDocs] = useState<{
    po?: PurchaseOrder | null
    grn?: GoodsReceivedNote | null
    inv?: Invoice | null
  }>({})

  const poDoc = item.documents.find(d => d.type === 'purchase_order')
  const grnDoc = item.documents.find(d => d.type === 'goods_received_note')
  const invDoc = item.documents.find(d => d.type === 'invoice')

  useEffect(() => {
    let active = true
    const loadOne = (doc?: Detail['documents'][number]): Promise<ExtractionResult | null> =>
      doc ? api.extraction(doc.id).catch(() => null) : Promise.resolve(null)
    Promise.all([loadOne(poDoc), loadOne(grnDoc), loadOne(invDoc)]).then(([poEx, grnEx, invEx]) => {
      if (!active) return
      setDocs({
        po: poEx?.document as PurchaseOrder | null,
        grn: grnEx?.document as GoodsReceivedNote | null,
        inv: invEx?.document as Invoice | null,
      })
    })
    return () => { active = false }
  }, [api, poDoc?.id, grnDoc?.id, invDoc?.id])

  const poLines = docs.po?.lines ?? []
  const grnLines = docs.grn?.lines ?? []
  const invLines = docs.inv?.lines ?? []
  const devise = item.devise ?? docs.inv?.currency?.value ?? 'EUR'

  const refs: string[] = []
  for (const line of [...poLines, ...invLines, ...grnLines]) {
    const ref = line.reference?.value
    if (ref && !refs.includes(ref)) refs.push(ref)
  }

  const fmtQtyPrice = (qty?: string | null, price?: string | null) => {
    if (!qty && !price) return '—'
    if (qty && price) return `${qty} × ${displayAmount(price, devise)}`
    return qty ?? displayAmount(price ?? '', devise)
  }

  const lateIdx = report.findings.findIndex(f => f.type === 'late_delivery')
  const expectedDate = docs.po?.expected_delivery_date?.value
  const actualDate = docs.grn?.receipt_date?.value
  const ttc = docs.inv?.totals?.total_incl_tax?.value

  return <section className="sheet scroll three-way">
    <h2>Comparaison des trois pièces</h2>
    <p>Quantités et prix unitaires hors taxes.</p>
    <table>
      <thead>
        <tr>
          <th>Référence</th>
          <th>Commande<br/><small>{docs.po?.po_number?.value ?? '—'}</small></th>
          <th>Réception<br/><small>{docs.grn?.grn_number?.value ?? '—'}</small></th>
          <th>Facture<br/><small>{docs.inv?.invoice_number?.value ?? '—'}</small></th>
          <th>Écart</th>
        </tr>
      </thead>
      <tbody>
        {refs.map(ref => {
          const poL = poLines.find(l => l.reference?.value === ref)
          const grnL = grnLines.find(l => l.reference?.value === ref)
          const invL = invLines.find(l => l.reference?.value === ref)
          const desc = poL?.description?.value ?? invL?.description?.value ?? grnL?.description?.value ?? ''
          const found = report.findings.flatMap((f, i) => f.line_reference === ref ? [i] : [])
          return <tr key={ref}>
            <td><b>{ref}</b>{desc && <><br/><small>{desc}</small></>}</td>
            <td>{fmtQtyPrice(poL?.quantity?.value, poL?.unit_price?.value)}</td>
            <td>{grnL?.quantity_received?.value ?? '—'}</td>
            <td>{fmtQtyPrice(invL?.quantity?.value, invL?.unit_price?.value)}</td>
            <td>
              {found.length ? found.map(i => <button key={i} type="button" className="to-proof" onClick={() => onInspect(i)}>
                {findingChip(report.findings[i])}<ArrowRight size={14}/></button>) : <span className="badge green">Conforme</span>}
            </td>
          </tr>
        })}
        {(expectedDate || actualDate || lateIdx >= 0) && (
          <tr>
            <td><b>Date de livraison</b></td>
            <td>{expectedDate ? date(expectedDate) : '—'}</td>
            <td>{actualDate ? date(actualDate) : '—'}</td>
            <td>—</td>
            <td>
              {lateIdx >= 0 ? <button type="button" className="to-proof" onClick={() => onInspect(lateIdx)}>
                {findingChip(report.findings[lateIdx])}<ArrowRight size={14}/></button> : <span className="badge green">Conforme</span>}
            </td>
          </tr>
        )}
      </tbody>
    </table>

    {ttc && <p><b>Total de la facture, TTC : {displayAmount(ttc, devise)}</b></p>}
  </section>
}

function ProofWorkbench({
  api, item, report, index, onSelect,
}: {
  api: HttpApi
  item: Detail
  report: AuditReport
  index: number
  onSelect: (i: number) => void
}) {
  const [selectedDocId, setSelectedDocId] = useState<string>('')
  const [pdfUrl, setPdfUrl] = useState<string>('')
  const [zoomOpen, setZoomOpen] = useState(false)

  const finding = report.findings[index]
  const evidenceDocs = (finding?.document_evidence ?? [])
    .map(ev => {
      const doc = item.documents.find(d => d.id === ev.document_id)
      return doc ? { doc, page: ev.page ?? 1 } : null
    })
    .filter((x): x is { doc: Detail['documents'][number]; page: number } => x !== null)

  const fallbackDocs = item.documents
    .filter(d => d.type !== 'contract')
    .map(doc => ({ doc, page: 1 }))

  const docTabs = evidenceDocs.length ? evidenceDocs : fallbackDocs
  const activeTab = docTabs.find(t => t.doc.id === selectedDocId) ?? docTabs[0]

  useEffect(() => {
    if (!activeTab) { setPdfUrl(''); return }
    let cancelled = false
    let objectUrl = ''
    api.pdf(activeTab.doc.id).then(blob => {
      if (cancelled) return
      objectUrl = URL.createObjectURL(blob)
      setPdfUrl(`${objectUrl}#page=${activeTab.page}&toolbar=0`)
    }).catch(() => { if (!cancelled) setPdfUrl('') })
    return () => {
      cancelled = true
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [api, activeTab?.doc.id, activeTab?.page])

  if (!report.findings.length) return <div className="sheet">
    <h2>Aucun écart relevé</h2>
    <p>Prix, quantités et dates concordent entre la commande, la réception et la facture.</p>
  </div>

  const contractDoc = item.documents.find(d => d.type === 'contract')
  const [main, ...others] = finding.contract_analysis?.citations ?? []
  const clause = (c: NonNullable<typeof main>) => <div className="clause" key={c.clause_number + c.page + c.quote}>
    <b>Article {c.clause_number ?? missing} · page {c.page ?? missing}</b>
    <blockquote>« {c.quote ?? missing} »</blockquote>
    {contractDoc && <PdfModalButton api={api} id={contractDoc.id} title="Ouvrir le contrat" page={c.page}/>}
  </div>

  return <>
    <div className="choices" role="group" aria-label="Écarts relevés">{report.findings.map((f, i) =>
      <button key={f.discrepancy_id} type="button" aria-pressed={i === index}
        onClick={() => { onSelect(i); setSelectedDocId('') }}>{findingChip(f)}</button>)}</div>
    <div className="proof-grid">
      <section className="sheet">
        <div className="heading">
          <h2>Pièce justificative</h2>
          {activeTab && <button type="button" onClick={() => setZoomOpen(true)}><ZoomIn size={15}/> Agrandir</button>}
        </div>
        <div className="choices">{docTabs.map(t => <button key={t.doc.id + '-' + t.page} type="button"
          aria-pressed={activeTab?.doc.id === t.doc.id} onClick={() => setSelectedDocId(t.doc.id)}>{pieces[t.doc.type]}</button>)}</div>
        {pdfUrl ? <iframe title={activeTab?.doc.nom ?? 'PDF'} src={pdfUrl}/> : <p role="status">Chargement de la pièce…</p>}
        {zoomOpen && pdfUrl && <dialog ref={el => { if (el && !el.open) el.showModal() }} onCancel={() => setZoomOpen(false)}>
          <div className="heading"><b>{activeTab?.doc.nom} · Page {activeTab?.page}</b>
            <button onClick={() => setZoomOpen(false)}>Fermer</button></div>
          <iframe title="Pièce agrandie" src={pdfUrl}/>
        </dialog>}
      </section>
      <div>
        <section className="sheet">
          <h2>Ce qui ne va pas</h2>
          <p>{explain(finding)}</p>
          <pre>{exactFormula(finding, item.devise)}</pre>
          <small>Calcul exact fait par les règles, sans IA.</small>
        </section>
        <section className="sheet">
          <h2>Ce que dit le contrat</h2>
          <p><b>{finding.contract_analysis ? verdicts[finding.contract_analysis.status] ?? finding.contract_analysis.status : 'Contrat non consulté pour cet écart'}</b></p>
          {contractCheck(report.contract_penalties?.[finding.discrepancy_id]) && <p>{contractCheck(report.contract_penalties[finding.discrepancy_id])}</p>}
          {report.investigations && finding.contract_analysis?.status === 'ambiguous' && <p>{sentence(finding.contract_analysis.reasoning_summary)}</p>}
          {main ? clause(main) : <p>{finding.contract_analysis ? 'Aucune clause applicable retrouvée pour cet écart.' : 'Cet écart se constate sans le contrat.'}</p>}
          {!!others.length && <details><summary>{plural(others.length, 'autre clause retrouvée', 'autres clauses retrouvées')}</summary>{others.map(clause)}</details>}
        </section>
      </div>
    </div>
  </>
}

function PdfModalButton({ api, id, title, page }: { api: HttpApi; id: string; title: string; page?: number }) {
  const [blob, setBlob] = useState<Blob>()
  const { run, notice, busy } = useAction()
  return <>
    <button disabled={busy} onClick={() => run('Ouverture', async () => setBlob(await api.pdf(id)))}>
      {page == null ? 'Ouvrir le PDF' : `${title} · p. ${page}`}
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
    <div className="heading"><b>{title} · Page {page ?? missing}</b>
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
      <h2>{labels[f.type] ?? f.type}{f.line_reference && ' · ' + f.line_reference}</h2>
      <p>{explain(f)}</p>
      {f.contract_analysis && <p><b>{verdicts[f.contract_analysis.status] ?? f.contract_analysis.status}</b></p>}
      <dl className="flow">{Object.entries(f.deltas).map(([k, v]) =>
        <div key={k}><dt>{labels[k] ?? k}</dt><dd>{shown(k, v, item.devise)}</dd></div>)}</dl>
      <div className="flow">{f.document_evidence.map((ref, i) => {
        const doc = item.documents.find(d => d.id === ref.document_id)
        return doc ? <PdfModalButton key={i} api={api} id={doc.id} title={pieces[doc.type]} page={ref.page}/> :
          <p key={i}>Pièce {missing} · p. {ref.page ?? missing}</p>
      })}</div>
      {f.contract_analysis?.citations.length ? f.contract_analysis.citations.map((c, i) =>
        <blockquote key={i}><b>Article {c.clause_number ?? missing} · page {c.page ?? missing}</b>
          <p>{c.quote ?? missing}</p>
          {contract && report.contract_id === item.contrat && <PdfModalButton api={api} id={contract.id} title="Contrat" page={c.page}/>}
        </blockquote>) : <p>Aucune clause applicable retrouvée.</p>}
    </article>)}
    {!!report.limitations.length && <div className="reserves"><h2>À vérifier</h2><ul>{[...new Set(report.limitations.map(l =>
      reserve(l, item.documents, report.findings, pieces, names)))].map(l => <li key={l}>{l}</li>)}</ul></div>}
  </section>
  <Letter api={api} item={item} report={report}/></>
}
