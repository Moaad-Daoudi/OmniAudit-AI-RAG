import { lazy, Suspense, useCallback, useEffect, useState, type ReactNode } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeft } from 'lucide-react'
import { choices, pieces, type HttpApi, type Kind, type Piece } from './api/http'
import type { AgentTraceEntry, ExtractionResult, Investigation } from './api/schemas'
import { readFields, states, type ReadField } from './fields'
import { contractCheck, exactFormula, explain, findingChip, sentence, summary, verdicts } from './findings'
import { missing, Remote, timestamp } from './remote'
import Reading from './Reading'

const LiasseViewer = lazy(() => import('./LiasseViewer'))

const seconds = (ms?: number | null) => ms == null ? null : ms < 1000 ? '< 1 s' : (ms / 1000).toLocaleString('fr-FR', { maximumFractionDigits: 1 }) + ' s'
const decimal = (n: number) => n.toLocaleString('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const readable: Kind[] = ['purchase_order', 'goods_received_note', 'invoice']

const tools: Record<string, string> = {
  chercher_clause: 'Cherche', relire_piece: 'Relit', recalculer_ecart: 'Calcule', comparer_anciennes_factures: 'Compare', verifier: 'Se contrôle',
}

/** Tout ce que la plateforme a fait sur un dossier, dans l’ordre, avec le résultat réel de chaque étape. */
export default function Parcours({ api }: { api: HttpApi }) {
  const id = useParams().id!
  const [reading, setReading] = useState<Piece>()
  const load = useCallback(async () => {
    const data = await api.detail(id)
    const documents = readable.flatMap(kind => data.item.documents.filter(d => d.type === kind))
    const extractions = await Promise.all(documents.map(d => api.extraction(d.id)))
    return { ...data, read: documents.map((piece, i) => ({ piece, result: extractions[i] })) }
  }, [api, id])
  return <>
    <div className="heading case-links"><Link to={'/dossiers/' + id}><ArrowLeft size={16}/> Retour au dossier</Link></div>
    {reading && <Reading api={api} piece={reading} close={() => setReading(undefined)}/>}
    <Remote load={load}>{({ item, progress, history, report, read }) => {
      const trace = (name: string) => report?.trace?.find(t => t.agent_name.startsWith(name))
      const reader = progress.lecture?.map(l => l.duree_ms).filter(ms => ms != null) ?? []
      const model = String(report?.metadata?.tolerance_config?.model_info ?? '')
      const real = model.startsWith('ollama:')
      const paths = new Map(report?.investigations?.map(i => [i.discrepancy_id, i]))
      const checked = report?.findings.filter(f => f.contract_analysis) ?? []
      const decision = history.decisions.filter(d => d.report_version === item.version).at(-1)
      return <>
        <div className="heading"><div><h1>Parcours du dossier</h1>
          <p>{item.supplier} · Ce que la plateforme a fait, étape par étape, avec ses vrais résultats.</p></div></div>
        <ol className="parcours">
          <Stage title="Lire les pièces" how="Lecture du texte ou OCR, puis règles et modèle entraîné"
            time={reader.length ? seconds(reader.reduce((a, b) => a + b, 0)) : null} done={!!read.length}>
            {read.length ? <div className="shots">{read.map(({ piece, result }) =>
              <Shot key={piece.id} api={api} piece={piece} result={result} open={() => setReading(piece)}/>)}</div>
              : <p>Aucune pièce importée pour le moment.</p>}
          </Stage>

          <Stage title="Comparer commande, réception et facture" how="Calcul exact par des règles, sans IA" entry={trace('A2')} done={!!report}>
            {report && <Suspense fallback={null}><LiasseViewer api={api} read={read}/></Suspense>}
            {!report ? <Waiting/> : !report.findings.length ? <p>Prix, quantités et dates concordent.</p> :
              <ul className="found">{report.findings.map(f => <li key={f.discrepancy_id}>
                <b>{findingChip(f)}</b><p>{explain(f)}</p><code>{exactFormula(f, item.devise)}</code></li>)}</ul>}
          </Stage>

          <Stage title="Chercher la clause dans le contrat" how={paths.size ? 'Un agent choisit ses outils ; le code calcule et refuse une conclusion sans preuve'
            : 'Recherche par le sens et par les mots (RAG), puis règles de lecture'}
            entry={trace('A3')} done={!!checked.length || trace('A3')?.status === 'skipped'}>
            {!report ? <Waiting/> : !checked.length ? <p>Aucun écart à confronter au contrat.</p> : <>
              <ul className="searches">{checked.map(f => <li key={f.discrepancy_id}>
                <h3>{findingChip(f)}</h3>
                {paths.has(f.discrepancy_id) && <Trail path={paths.get(f.discrepancy_id)!}/>}
                {f.contract_analysis!.citations.map(c => <div className="hit" key={c.clause_number + c.page + c.quote}>
                  <span>Article {c.clause_number}<small>page {c.page}</small></span>
                  <p>« {c.quote} »</p>
                  {c.final_score != null && <div className="score" title={'Pertinence ' + decimal(c.final_score)}>
                    <i style={{ width: 108 * c.final_score }}/><small>{decimal(c.final_score)}</small></div>}
                </div>)}
                <p className="verdict"><b>{verdicts[f.contract_analysis!.status] ?? f.contract_analysis!.status}.</b>{' '}
                  {paths.has(f.discrepancy_id) ? sentence(f.contract_analysis!.reasoning_summary) : contractCheck(report.contract_penalties?.[f.discrepancy_id])}</p>
              </li>)}</ul>
              <small>Pertinence de 0 à 1, donnée par la recherche. Ce n’est pas un taux de certitude.</small>
            </>}
          </Stage>

          <Stage title="Rédiger la synthèse" how={real ? `Modèle local ${model.slice(7)}, puis contrôle de chaque nombre` : 'Modèle de langage'}
            entry={trace('A4')} done={!!report}>
            {!report ? <Waiting/> : real ? <><blockquote>{summary(report)}</blockquote>
              <small>Un texte qui contient un nombre absent des calculs est refusé, puis remplacé par un résumé sans modèle.</small></>
              : <p>La synthèse est simulée sur ce poste : elle n’est pas affichée.</p>}
          </Stage>

          <Stage title="Décider" how="Toujours une personne, jamais la plateforme" done={!!decision}>
            {decision ? <><p><b>{choices[decision.decision]}</b> · {timestamp(decision.created_at)}</p><blockquote>{decision.motif}</blockquote></>
              : <p>{report ? 'En attente de l’approbateur.' : 'Possible après le contrôle.'}</p>}
          </Stage>
        </ol>
        {report && <p>Contrôle du {timestamp(report.metadata.generated_at)} · règles version {report.metadata.rules_version ?? missing}</p>}
      </>
    }}</Remote>
  </>
}

/** Le chemin choisi par l’agent pour un écart, étape par étape. */
const Trail = ({ path }: { path: Investigation }) => <ol className="trail">{path.steps.map((step, i) =>
  <li key={i} data-refused={step.refus || undefined}><b>{tools[step.outil] ?? step.outil}</b>
    <span>{step.outil === 'chercher_clause' && step.demande && <>« {step.demande} » <i>→</i> </>}{sentence(step.resultat)}</span></li>)}</ol>

const Waiting = () => <p>Disponible après le contrôle du dossier.</p>

function Stage({ title, how, entry, time, done, children }: {
  title: string; how: string; entry?: AgentTraceEntry; time?: string | null; done: boolean; children: ReactNode
}) {
  const shown = time ?? seconds(entry?.duration_ms)
  return <li data-done={done || undefined}><section className="sheet">
    <div className="heading"><div><h2>{title}</h2><p>{how}</p></div>{shown && <span className="time" title="Durée de l’étape">{shown}</span>}</div>
    {children}
  </section></li>
}

/** Une page de la pièce, avec les zones lues dessus. */
function Shot({ api, piece, result, open }: { api: HttpApi; piece: Piece; result: ExtractionResult; open: () => void }) {
  const [image, setImage] = useState('')
  useEffect(() => {
    let live = true, url = ''
    api.page(piece.id, 1).then(blob => { if (live) setImage(url = URL.createObjectURL(blob)) }, () => {})
    return () => { live = false; if (url) URL.revokeObjectURL(url) }
  }, [api, piece.id])
  const fields = readFields(result)
  const count = (status: ReadField['status']) => fields.filter(f => f.status === status).length
  const doubtful = count('uncertain') + count('invalid')
  const conflicts = result.issues.filter(i => i.code === 'readings_disagree').length
  return <button type="button" className="shot" data-piece={piece.type} onClick={open} aria-label={'Voir la lecture : ' + pieces[piece.type]}>
    <span className="page">{image && <img src={image} alt=""/>}
      {image && fields.filter(f => f.box && f.page === 1).map(f => <i key={f.path} data-tone={states[f.status].tone}
        style={{ left: f.box!.left + '%', top: f.box!.top + '%', width: f.box!.width + '%', height: f.box!.height + '%' }}/>)}</span>
    <b>{pieces[piece.type]}</b>
    <small>{result.pages[0]?.text_source === 'ocr' ? 'Image lue par OCR' : 'Texte du PDF'}</small>
    <small>{count('ok')} valeurs lues{doubtful > 0 && `, ${doubtful} à vérifier`}</small>
    {conflicts > 0 && <small>{conflicts} désaccord{conflicts > 1 && 's'} entre règles et modèle</small>}
  </button>
}
