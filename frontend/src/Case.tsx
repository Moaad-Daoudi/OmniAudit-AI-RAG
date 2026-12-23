import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeft, ArrowRight, ZoomIn } from 'lucide-react'
import { pieces, type Account, type Detail, type HttpApi, type Kind, type Piece } from './api/http'
import type { AuditReport, ExtractionResult, GoodsReceivedNote, Invoice, PurchaseOrder } from './api/schemas'
import { date, risks } from './model'
import { amount, missing, Remote, useAction } from './remote'
import { displayAmount } from './amount'
import Reading from './Reading'
import ReviewPanel from './ReviewPanel'

type Props = { api: HttpApi; account: Account }
type Data = Awaited<ReturnType<HttpApi['detail']>>
type StepKey = 'rapprochement' | 'preuves' | 'rapport' | 'decision'

const STEPS: readonly { key: StepKey; num: number; label: string }[] = [
  { key: 'rapprochement', num: 1, label: 'Rapprochement' },
  { key: 'preuves', num: 2, label: 'Preuves' },
  { key: 'rapport', num: 3, label: 'Rapport' },
  { key: 'decision', num: 4, label: 'Décision' },
]

const amounts = new Set(['invoiced_unit_price', 'ordered_unit_price', 'delta_unit_price', 'line_amount_impact'])
const labels: Record<string, string> = {
  price_variance: 'Prix',
  quantity_over_po: 'Quantité',
  late_delivery: 'Retard',
  arithmetic_error: 'Arithmétique',
  duplicate_invoice: 'Doublon',
  missing_document: 'Pièce manquante',
  invoiced_unit_price: 'Prix facturé',
  ordered_unit_price: 'Prix commandé',
  delta_unit_price: 'Écart unitaire',
  delta_percent: 'Variation (%)',
  line_amount_impact: 'Impact HT',
  invoiced_quantity: 'Quantité facturée',
  ordered_quantity: 'Commandée',
  received_quantity: 'Reçue',
  admissible_quantity: 'Admissible',
  delta_quantity: 'Écart de quantité',
  expected_delivery_date: 'Date prévue',
  actual_delivery_date: 'Livraison',
  delay_days: 'Retard (jours)',
}

const verdicts: Record<string, string> = {
  supported_by_clause: 'Justifié par le contrat',
  contradicted_by_clause: 'Non justifié par le contrat',
  ambiguous: 'Clause ambiguë, à vérifier',
  no_relevant_clause: 'Aucune clause applicable trouvée',
}

/** Phrase en français tirée des valeurs calculées ; à défaut, le texte du service. */
export function explain(f: AuditReport['findings'][number]): string {
  const d = f.deltas
  const n = (value: string | null | undefined) => (value ?? '').replace('.', ',')
  const day = (value: string) => value.split('-').reverse().join('/')
  if (f.type === 'price_variance' && d.invoiced_unit_price && d.ordered_unit_price && d.delta_percent)
    return `Article ${f.line_reference ?? missing} : prix unitaire facturé ${n(d.invoiced_unit_price)} au lieu de ${n(d.ordered_unit_price)} commandé, soit +${n(d.delta_percent)} %.`
  if (f.type === 'quantity_over_po' && d.invoiced_quantity && d.admissible_quantity && d.delta_quantity)
    return `Article ${f.line_reference ?? missing} : ${n(d.invoiced_quantity)} unités facturées pour ${n(d.admissible_quantity)} admissibles, soit ${n(d.delta_quantity)} de trop.`
  if (f.type === 'late_delivery' && d.delay_days && d.expected_delivery_date && d.actual_delivery_date)
    return `Livraison reçue le ${day(d.actual_delivery_date)}, prévue le ${day(d.expected_delivery_date)} : ${d.delay_days} jour(s) de retard.`
  return f.explanation ?? missing
}

function findingChip(f: AuditReport['findings'][number]): string {
  const base = labels[f.type] ?? f.type
  if (f.deltas.delta_percent) return `${base} +${f.deltas.delta_percent.replace('.', ',')} %`
  if (f.deltas.delay_days) return `${base} +${f.deltas.delay_days} jours`
  if (f.deltas.delta_quantity) return `${base} +${f.deltas.delta_quantity}`
  return base
}

function exactFormula(f: AuditReport['findings'][number], devise: string | null): string {
  const d = f.deltas
  if (f.type === 'price_variance' && d.invoiced_unit_price && d.ordered_unit_price) {
    const pct = d.delta_percent ? d.delta_percent.replace('.', ',') : '?'
    const impact = d.line_amount_impact ? displayAmount(d.line_amount_impact, devise) : ''
    return `(${d.invoiced_unit_price.replace('.', ',')} − ${d.ordered_unit_price.replace('.', ',')}) ÷ ${d.ordered_unit_price.replace('.', ',')} × 100 = ${pct} %` +
      (impact ? `\nImpact sur la ligne : ${impact} HT` : '')
  }
  if (f.type === 'quantity_over_po' && d.invoiced_quantity && d.admissible_quantity) {
    const pct = d.delta_percent ? d.delta_percent.replace('.', ',') : '?'
    const impact = d.line_amount_impact ? displayAmount(d.line_amount_impact, devise) : ''
    return `(${d.invoiced_quantity} − ${d.admissible_quantity}) ÷ ${d.admissible_quantity} × 100 = ${pct} %` +
      (impact ? `\nImpact sur la ligne : ${impact} HT` : '')
  }
  if (f.type === 'late_delivery' && d.delay_days) {
    return `Retard constaté : +${d.delay_days} jour(s)\nPrévue : ${d.expected_delivery_date ?? missing} · Reçue : ${d.actual_delivery_date ?? missing}`
  }
  return Object.entries(d)
    .map(([k, v]) => `${labels[k] ?? k} : ${v != null && amounts.has(k) ? displayAmount(v, devise) : v ?? missing}`)
    .join('\n')
}

export default function Case(props: Props) {
  const id = useParams().id!
  return <Dossier key={id} id={id} {...props}/>
}

function Dossier({ id, api, account }: Props & { id: string }) {
  const [revision, refresh] = useState(0)
  const [step, setStep] = useState<StepKey>('preuves')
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

  const curIdx = STEPS.findIndex(s => s.key === step)
  const nextStep = STEPS[(curIdx + 1) % STEPS.length]

  return <>
    <div className="heading" style={{ marginBottom: 8 }}>
      <Link to="/dossiers" style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
        <ArrowLeft size={16}/> Retour aux dossiers
      </Link>
      <Link to={'/journal?dossier_id=' + id}>Journal du dossier</Link>
    </div>
    {notice}
    {reading && <Reading api={api} piece={reading} close={() => setReading(undefined)}/>}
    <Remote load={load}>{({ item, progress, history, report }: Data) => {
      const tone = item.status.startsWith('Conforme')
        ? 'green'
        : item.status.includes('non justifié') || item.status.startsWith('Erreur')
          ? 'red'
          : item.status === 'À vérifier'
            ? 'amber'
            : 'blue'
      const activeStep: StepKey = !report && step === 'preuves' ? 'rapprochement' : step

      return <>
        <div className="heading">
          <div>
            <h1>{item.supplier}</h1>
            <p>
              Contrat <code>{item.contrat ?? missing}</code> · {date(item.date)} ·
              Risque {item.risk ? risks[item.risk] : missing} · {amount(item, 'symbol')}
            </p>
          </div>
          <span className={'badge ' + tone}>{item.status}</span>
        </div>

        {/* 4-step Atelier d'audit Stepper (matching Figma) */}
        <nav className="panel" aria-label="Étapes de l’atelier" style={{
          display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between',
          gap: 12, padding: '12px 18px', borderRadius: 14, marginBottom: 16,
        }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 14 }}>
            {STEPS.map((s, i) => {
              const active = activeStep === s.key
              return <div key={s.key} style={{ display: 'inline-flex', alignItems: 'center', gap: 10 }}>
                <button
                  type="button"
                  onClick={() => setStep(s.key)}
                  style={{
                    display: 'inline-flex', alignItems: 'center', gap: 8,
                    padding: '6px 14px', borderRadius: 999, cursor: 'pointer',
                    background: active ? '#EFF6FF' : 'transparent',
                    color: active ? '#1D4ED8' : 'inherit',
                    border: active ? '1px solid #BFDBFE' : '1px solid transparent',
                    fontWeight: active ? 600 : 400,
                  }}
                >
                  <span style={{
                    width: 22, height: 22, borderRadius: '50%', display: 'inline-flex',
                    alignItems: 'center', justifyContent: 'center', fontSize: 12, fontWeight: 700,
                    background: active ? '#2563EB' : 'transparent',
                    color: active ? '#FFFFFF' : 'inherit',
                    border: active ? 'none' : '1px solid currentColor',
                  }}>{s.num}</span>
                  {s.label}
                </button>
                {i < STEPS.length - 1 && <span aria-hidden style={{ opacity: 0.45 }}>→</span>}
              </div>
            })}
          </div>
          <button
            type="button"
            onClick={() => setStep(nextStep.key)}
            style={{
              display: 'inline-flex', alignItems: 'center', gap: 6,
              padding: '8px 16px', borderRadius: 10, border: 'none', cursor: 'pointer',
              background: '#F59E42', color: '#0F172A', fontWeight: 600,
            }}
          >
            Étape suivante <ArrowRight size={15}/>
          </button>
        </nav>

        {/* STEP 1: Rapprochement (3-Way Comparison Table + Documents + Live Upload + Launch Audit) */}
        {activeStep === 'rapprochement' && <>
          {report && (
            <ThreeWayTable
              api={api}
              item={item}
              report={report}
              onInspect={(idx) => { setFindingIdx(idx); setStep('preuves') }}
              onGoProofs={() => setStep('preuves')}
            />
          )}
          <div className="sheet">
            <div className="flow">
              <h2>Pièces justificatives &amp; Rapprochement</h2>
              <progress value={progress.avancement.pieces} max={progress.avancement.attendues}/>
              <span>{progress.avancement.pieces} / {progress.avancement.attendues} PDF</span>
              <button disabled={busy} onClick={() => refresh(n => n + 1)}>Actualiser</button>
            </div>
            {item.obsolete && <p role="alert">Pièce remplacée. Un nouvel audit est nécessaire avant la décision.</p>}
            {item.status === 'Erreur de traitement' && <p role="alert">{progress.erreur}</p>}
            {item.status === 'À vérifier' && <p role="alert">Contrôlez les originaux et remplacez toute pièce incorrecte ou manquante.</p>}
            {progress.avertissements.map(w => <p key={w}>{w}</p>)}
            <div className="tiles">
              {(Object.keys(pieces) as Kind[]).map(kind => {
                const doc = item.documents.find(d => d.type === kind)
                return <div key={kind} className="piece">
                  <b>{pieces[kind]}</b><p>{doc?.nom ?? 'En attente'}</p>
                  {doc && <div className="flow">
                    {kind !== 'contract' && <button type="button" onClick={() => setReading(doc)}>Voir la lecture</button>}
                    <PdfModalButton api={api} id={doc.id} title={doc.nom}/>
                  </div>}
                  {writer && <label>{doc ? 'Remplacer' : 'Importer'} le PDF
                    <input type="file" name={kind} accept="application/pdf,.pdf" disabled={busy} onChange={e => {
                      const file = e.target.files?.[0]
                      e.target.value = ''
                      if (file) change('Import en cours · ' + pieces[kind], () => api.upload(id, kind, file))
                    }}/>
                  </label>}
                </div>
              })}
            </div>
            {writer && (
              <button
                className="primary"
                disabled={busy || progress.avancement.pieces !== progress.avancement.attendues}
                onClick={() => change('Audit en cours', () => api.audit(id))}
              >
                Lancer l’audit (A1 → A4)
              </button>
            )}
          </div>
        </>}

        {/* STEP 2: Preuves (Side-by-side PDF + Explication + Contrat quote card — matching Figma!) */}
        {activeStep === 'preuves' && report && (
          <ProofWorkbench
            api={api}
            item={item}
            report={report}
            index={Math.min(findingIdx, Math.max(0, report.findings.length - 1))}
            onSelect={setFindingIdx}
          />
        )}

        {/* STEP 3: Rapport & Exports */}
        {activeStep === 'rapport' && (
          report ? <Report api={api} item={item} report={report}/> : (
            <div className="sheet">
              <h2>Rapport non encore généré</h2>
              <p>Importez les 4 pièces et lancez l’audit dans l’étape 1 (Rapprochement).</p>
            </div>
          )
        )}

        {/* STEP 4: Décision (Human-in-the-loop ReviewPanel) */}
        {activeStep === 'decision' && <>
          {!account.permissions.includes('dossiers:decision') && (
            <div className="sheet" role="status" style={{ marginBottom: 14, borderLeft: '4px solid #2563EB' }}>
              <b>Séparation des tâches (RBAC) :</b> seul le rôle <b>Approbateur</b> peut approuver ou rejeter un dossier.
              Changez le sélecteur <b>Rôle</b> en haut à droite sur <b>Approbateur</b> pour afficher le formulaire de décision.
            </div>
          )}
          <ReviewPanel
            api={api}
            item={item}
            history={history}
            refresh={() => refresh(n => n + 1)}
            allowed={!!report && !busy && item.status !== 'Erreur de traitement' &&
              account.permissions.includes('dossiers:decision') && item.affectation_id === account.id}
          />
        </>}
      </>
    }}</Remote>
  </>
}

function ThreeWayTable({
  api, item, report, onInspect, onGoProofs,
}: {
  api: HttpApi
  item: Detail
  report: AuditReport
  onInspect: (findingIdx: number) => void
  onGoProofs: () => void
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

  return <section className="sheet scroll" style={{ marginBottom: 18 }}>
    <div className="heading" style={{ marginBottom: 4 }}>
      <div>
        <h2 style={{ margin: 0 }}>Rapprochement à trois voies</h2>
        <p style={{ margin: '4px 0 0', fontSize: 12.5, opacity: 0.72 }}>Quantités et prix unitaires hors taxes</p>
      </div>
      <code style={{ fontWeight: 600 }}>{item.contrat ?? missing}</code>
    </div>

    <table>
      <thead>
        <tr>
          <th>Référence</th>
          <th>Commande<br/><small style={{ fontWeight: 400 }}>{docs.po?.po_number?.value ?? '—'}</small></th>
          <th>Réception<br/><small style={{ fontWeight: 400 }}>{docs.grn?.grn_number?.value ?? '—'}</small></th>
          <th>Facture<br/><small style={{ fontWeight: 400 }}>{docs.inv?.invoice_number?.value ?? '—'}</small></th>
          <th>Règle et écart</th>
        </tr>
      </thead>
      <tbody>
        {refs.map(ref => {
          const poL = poLines.find(l => l.reference?.value === ref)
          const grnL = grnLines.find(l => l.reference?.value === ref)
          const invL = invLines.find(l => l.reference?.value === ref)
          const desc = poL?.description?.value ?? invL?.description?.value ?? grnL?.description?.value ?? ''
          const fIdx = report.findings.findIndex(f => f.line_reference === ref)
          const finding = fIdx >= 0 ? report.findings[fIdx] : null
          return <tr key={ref}>
            <td><b>{ref}</b>{desc && <><br/><small>{desc}</small></>}</td>
            <td>{fmtQtyPrice(poL?.quantity?.value, poL?.unit_price?.value)}</td>
            <td>{grnL?.quantity_received?.value ?? '—'}</td>
            <td>{fmtQtyPrice(invL?.quantity?.value, invL?.unit_price?.value)}</td>
            <td>
              {finding ? (
                <button
                  type="button"
                  onClick={() => onInspect(fIdx)}
                  style={{
                    background: 'transparent', border: 'none', padding: 0, cursor: 'pointer',
                    color: finding.contract_analysis?.status === 'supported_by_clause' ? '#1D4ED8' : '#991B1B',
                    fontWeight: 600, fontSize: 13,
                  }}
                >
                  {findingChip(finding)} →
                </button>
              ) : (
                <span className="badge green">Conforme</span>
              )}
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
              {lateIdx >= 0 ? (
                <button
                  type="button"
                  onClick={() => onInspect(lateIdx)}
                  style={{
                    background: 'transparent', border: 'none', padding: 0, cursor: 'pointer',
                    color: '#991B1B', fontWeight: 600, fontSize: 13,
                  }}
                >
                  {findingChip(report.findings[lateIdx])} →
                </button>
              ) : (
                <span className="badge green">Conforme</span>
              )}
            </td>
          </tr>
        )}
      </tbody>
    </table>

    <div className="heading" style={{ marginTop: 16, marginBottom: 0 }}>
      <b>{ttc ? `Facture TTC · ${displayAmount(ttc, devise)}` : `Facture HT · ${amount(item, 'symbol')}`}</b>
      <button type="button" className="primary" onClick={onGoProofs} style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
        Vérifier les preuves <ArrowRight size={15}/>
      </button>
    </div>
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

  if (!report.findings.length) {
    return <div className="sheet">
      <h2>Aucun écart détecté — Dossier conforme</h2>
      <p>Les 3 pièces (Facture, Bon de commande, Bon de réception) concordent exactement.</p>
    </div>
  }

  const contractDoc = item.documents.find(d => d.type === 'contract')

  return <>
    {/* Discrepancy selector chips (Prix +5,04 % | Quantité +10,00 % | Retard +5 jours) */}
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, marginBottom: 16 }}>
      {report.findings.map((f, i) => {
        const active = i === index
        return <button
          key={f.discrepancy_id}
          type="button"
          onClick={() => { onSelect(i); setSelectedDocId('') }}
          style={{
            padding: '7px 14px', borderRadius: 10, cursor: 'pointer', fontWeight: 600, fontSize: 13,
            background: active ? '#EFF6FF' : '#FFFFFF',
            color: active ? '#1D4ED8' : '#0F172A',
            border: active ? '1.5px solid #2563EB' : '1px solid #E2E8F0',
          }}
        >
          {findingChip(f)}
        </button>
      })}
    </div>

    {/* 2-column Proof Grid (Left: Pièce justificative PDF | Right: Explication + Contrat) */}
    <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1.35fr) minmax(320px, 1fr)', gap: 20, alignItems: 'start' }}>
      {/* Left: Pièce justificative */}
      <section className="sheet" style={{ margin: 0 }}>
        <div className="heading" style={{ marginBottom: 10 }}>
          <h2 style={{ margin: 0 }}>Pièce justificative</h2>
          {activeTab && (
            <button type="button" onClick={() => setZoomOpen(true)} style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              <ZoomIn size={15}/> Agrandir
            </button>
          )}
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
          {docTabs.map(t => {
            const isAct = activeTab?.doc.id === t.doc.id
            return <button
              key={t.doc.id + '-' + t.page}
              type="button"
              onClick={() => setSelectedDocId(t.doc.id)}
              style={{
                padding: '6px 12px', borderRadius: 8, cursor: 'pointer', fontSize: 12.5,
                background: isAct ? '#EFF6FF' : '#FFFFFF',
                color: isAct ? '#1D4ED8' : '#475569',
                border: isAct ? '1px solid #2563EB' : '1px solid #CBD5E1',
                fontWeight: isAct ? 600 : 500,
              }}
            >
              {pieces[t.doc.type]}
            </button>
          })}
        </div>
        {activeTab && (
          <p style={{ fontSize: 12, marginBottom: 10 }}>
            <b>{activeTab.doc.nom}</b> — Page {activeTab.page}
          </p>
        )}
        {pdfUrl ? (
          <iframe
            title={activeTab?.doc.nom ?? 'PDF'}
            src={pdfUrl}
            style={{ width: '100%', height: 520, border: '1px solid #E2E8F0', borderRadius: 10, background: '#FFFFFF' }}
          />
        ) : (
          <p role="status">Chargement de la pièce PDF…</p>
        )}
        {zoomOpen && pdfUrl && (
          <dialog ref={el => { if (el && !el.open) el.showModal() }} onCancel={() => setZoomOpen(false)}>
            <div className="heading">
              <b>{activeTab?.doc.nom} · Page {activeTab?.page}</b>
              <button onClick={() => setZoomOpen(false)}>Fermer</button>
            </div>
            <iframe title="Agrandir" src={pdfUrl} style={{ width: '80vw', height: '80vh', border: 0 }}/>
          </dialog>
        )}
      </section>

      {/* Right column: Explication + Contrat */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
        <section className="sheet" style={{ margin: 0 }}>
          <div style={{ display: 'flex', alignItems: 'baseline', gap: 10, marginBottom: 8 }}>
            <h2 style={{ margin: 0 }}>Explication</h2>
            <small style={{ opacity: 0.65 }}>{finding.discrepancy_id}</small>
          </div>
          <p style={{ marginBottom: 12 }}>{explain(finding)}</p>
          <div style={{
            background: '#F1F5F9', border: '1px solid #E2E8F0', borderRadius: 10,
            padding: '12px 14px', fontFamily: 'JetBrains Mono, monospace', fontSize: 12.5,
            whiteSpace: 'pre-wrap', lineHeight: 1.55, marginBottom: 12,
          }}>
            <div style={{ fontFamily: 'Inter, sans-serif', fontSize: 11, fontWeight: 600, color: '#64748B', marginBottom: 6 }}>
              Calcul exact (Python Decimal, sans arrondi)
            </div>
            {exactFormula(finding, item.devise)}
          </div>
          <p style={{ fontSize: 12.5, margin: 0 }}>
            <b>Statut contractuel :</b> {finding.contract_analysis ? verdicts[finding.contract_analysis.status] ?? finding.contract_analysis.status : 'Non évalué'}
          </p>
        </section>

        <section className="sheet" style={{ margin: 0 }}>
          <h2 style={{ marginTop: 0 }}>Contrat {item.contrat ?? missing}</h2>
          {finding.contract_analysis?.citations.length ? finding.contract_analysis.citations.map((c, i) => (
            <div key={i} style={{ marginBottom: 12 }}>
              <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 6 }}>
                {labels[finding.type] ?? finding.type} · Article {c.clause_number ?? missing} · page {c.page ?? missing}
              </div>
              <blockquote style={{
                margin: 0, padding: '8px 14px', borderLeft: '3px solid #D97706',
                background: '#FFFBEB', borderRadius: '0 8px 8px 0', fontSize: 13, lineHeight: 1.5,
              }}>
                « {c.quote ?? missing} »
              </blockquote>
              {contractDoc && (
                <div style={{ marginTop: 8 }}>
                  <PdfModalButton api={api} id={contractDoc.id} title="Ouvrir le contrat" page={c.page}/>
                </div>
              )}
            </div>
          )) : (
            <p style={{ margin: 0 }}>Aucune clause applicable retrouvée pour cet écart.</p>
          )}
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
    <p>{report.executive_summary}</p>
    <small>Rédigée avec {model.slice(7)} à partir des écarts calculés par les règles. À relire avant toute décision.</small>
  </section>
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
  return <section className="sheet" id="rapport">
    <div className="heading">
      <h2>Rapport v{item.version} · {report.findings.length} écart(s) · HT {amount(item, 'symbol')}</h2>
      <div className="flow">{(['json', 'csv'] as const).map(f =>
        <button disabled={busy} key={f} onClick={() => download(f)}>Exporter {f.toUpperCase()}</button>)}</div>
    </div>
    {notice}
    <Synthesis report={report}/>
    {report.findings.map(f => <article key={f.discrepancy_id} data-finding={f.type}>
      <h2>{labels[f.type] ?? f.type} · {f.line_reference ?? missing}</h2>
      <p>{explain(f)}</p>
      {f.contract_analysis && <p><b>{verdicts[f.contract_analysis.status] ?? f.contract_analysis.status}</b></p>}
      <dl className="flow">{Object.entries(f.deltas).map(([k, v]) =>
        <div key={k}><dt>{labels[k] ?? k}</dt><dd>{v != null && amounts.has(k) ? displayAmount(v, item.devise ?? null) : v ?? missing}</dd></div>)}</dl>
      <div className="flow">{f.document_evidence.map((ref, i) => {
        const doc = item.documents.find(d => d.id === ref.document_id)
        return doc ? <PdfModalButton key={i} api={api} id={doc.id} title={pieces[doc.type]} page={ref.page}/> :
          <p key={i}>Pièce {missing} · p. {ref.page ?? missing}</p>
      })}</div>
      {f.contract_analysis?.citations.length ? f.contract_analysis.citations.map((c, i) =>
        <blockquote key={i}><b>Clause {c.clause_number ?? missing} · page {c.page ?? missing}</b>
          <p>{c.quote ?? missing}</p>
          {contract && report.contract_id === item.contrat && <PdfModalButton api={api} id={contract.id} title="Contrat" page={c.page}/>}
        </blockquote>) : <p>Clause · {missing}</p>}
    </article>)}
    {report.limitations.map((l, i) => <p key={i}>{l}</p>)}
  </section>
}
