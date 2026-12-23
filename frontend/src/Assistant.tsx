import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Copy, SendHorizontal } from 'lucide-react'
import type { Contract, HttpApi, Reply, Scope, Source, Summary } from './api/http'
import { Page, usePages } from './pages'
import { Remote, useAction } from './remote'

const seconds = (ms: number) => (ms / 1000).toLocaleString('fr-FR', { minimumFractionDigits: 1, maximumFractionDigits: 1 }) + '\u00a0s'
const tools: Record<string, string> = {
  lister_dossiers: 'Parcourt les dossiers', lire_dossier: 'Ouvre un dossier', chercher_clause: 'Cherche dans le contrat',
  relire_piece: 'Relit une pièce', historique_fournisseur: 'Remonte l’historique', expliquer_regle: 'Consulte une règle',
  calculer: 'Calcule', preparer_courrier: 'Prépare un courrier', relire: 'Relit sa réponse', repondre: 'Contrôle sa réponse',
  controler: 'Contrôle sa réponse', ne_pas_repondre: 'Renonce',
}
export const questionsFor = (scope: Scope) => scope.dossier
  ? ['Pourquoi ce dossier est-il en écart ?', 'Quelle pénalité de retard s’applique ?', 'Ce fournisseur a-t-il déjà livré en retard ?', 'Prépare le courrier de contestation']
  : scope.contrat ? ['Quel est le délai de paiement ?', 'De combien le prix peut-il augmenter ?', 'Quelle pénalité en cas de retard de livraison ?', 'Comment résilier le contrat ?']
  : ['Combien de dossiers sont à vérifier ?', 'Quel dossier a le montant le plus élevé ?', 'Combien a-t-on été facturé en trop au total ?', 'Comment détecte-t-on une facture en double ?']

type Turn = { question: string; answer?: Reply; failed?: boolean }

/** Le dialogue : chaque réponse montre ses sources et le chemin suivi. `scope` limite de quoi l’on parle. */
export function Talk({ api, scope, title }: { api: HttpApi; scope: Scope; title: string }) {
  const [turns, setTurns] = useState<Turn[]>([])
  const [text, setText] = useState('')
  const [source, setSource] = useState<Source>()
  const { run, busy, notice } = useAction()
  const end = useRef<HTMLDivElement>(null)
  const load = usePages(api)

  useEffect(() => { if (turns.length) end.current?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' }) }, [turns])

  const send = (question: string) => run('L’assistant cherche, calcule, puis se relit', async () => {
    const past = turns.flatMap(t => t.answer?.trouve ? [{ question: t.question, reponse: t.answer.reponse.slice(0, 2000) }] : []).slice(-4)
    setText('')
    setTurns(all => [...all.filter(t => !t.failed), { question }])
    try {
      const answer = await api.assistant(question, scope, past)
      setTurns(all => [...all.slice(0, -1), { question, answer }])
      setSource(answer.sources.find(s => s.page != null && s.piece_id) ?? answer.sources[0])
    } catch (e) {
      setTurns(all => [...all.slice(0, -1), { question, failed: true }])
      setText(question)
      throw e
    }
  })

  return <div className="talk" data-open={turns.length > 0 || undefined}>
    {!!turns.length && <div className="turns">
      <ol aria-live="polite">{turns.map((t, i) => <li key={i}><p className="question">{t.question}</p>
        {t.answer && <Answer answer={t.answer} chosen={source} choose={setSource}/>}</li>)}</ol>
      {source && <Evidence source={source} load={load}/>}
      <div ref={end}/>
    </div>}
    {notice}
    <form onSubmit={e => { e.preventDefault(); if (text.trim().length > 2) send(text.trim()) }}>
      <label><b>{title}</b><input value={text} maxLength={500} aria-label="Votre question" autoComplete="off" onChange={e => setText(e.target.value)}
        placeholder="Écrivez votre question"/></label>
      <button className="primary" disabled={busy || text.trim().length < 3}><SendHorizontal size={16}/>Demander</button>
    </form>
    {!turns.length && <div className="examples">{questionsFor(scope).map(q => <button key={q} type="button" disabled={busy} onClick={() => send(q)}>{q}</button>)}</div>}
  </div>
}

function Answer({ answer, chosen, choose }: { answer: Reply; chosen?: Source; choose: (s: Source) => void }) {
  const list = answer.trouve ? answer.sources : answer.consultees
  return <div className="answer" data-tone={answer.trouve ? 'green' : 'amber'}>
    {answer.reponse.split(/\n+/).map((p, i) => <p key={i}>{p}</p>)}
    {answer.courrier && <Draft {...answer.courrier}/>}
    {!!list.length && <div className="sources"><small>{answer.trouve ? 'Preuves' : 'Consulté sans trouver de preuve'}</small>
      {list.map(s => <button key={s.id} type="button" aria-pressed={chosen === s} onClick={() => choose(s)}>{s.titre}</button>)}</div>}
    <details><summary>Chemin suivi, {seconds(answer.duree_ms)}</summary>
      <ol className="trail">{answer.etapes.map((s, i) => <li key={i} data-refused={s.refus || undefined}>
        <b>{tools[s.outil] ?? s.outil}</b><span>{s.demande && <i>{s.demande} : </i>}{s.resultat}</span></li>)}</ol>
      <small>Modèle local {answer.modele}. Chaque nombre de la réponse se trouve dans une preuve citée.</small></details>
  </div>
}

function Draft({ objet, corps }: { objet: string; corps: string }) {
  const [copied, setCopied] = useState(false)
  return <section className="letter" aria-label="Brouillon de courrier">
    <div className="heading"><b>Objet : {objet}</b><button type="button" onClick={() => navigator.clipboard.writeText(objet + '\n\n' + corps).then(() => setCopied(true), () => {})}>
      <Copy size={15}/>{copied ? 'Copié' : 'Copier'}</button></div>
    <div className="letter-body">{corps}</div><small>Brouillon à relire. Rien n’est envoyé.</small>
  </section>
}

function Evidence({ source, load }: { source: Source; load: ReturnType<typeof usePages> }) {
  return <aside className="evidence" aria-label="Preuve choisie">
    {source.extraits.map(e => <blockquote key={e}>« {e} »</blockquote>)}
    {source.piece_id && source.page != null ? <Page load={load} piece={source.piece_id} page={source.page} zones={source.zones} title={source.titre}>
      {!source.zones.length && source.genre === 'contrat' && <small>Le passage n’a pas pu être surligné sur l’image.</small>}</Page>
      : <><b>{source.titre}</b>{!source.extraits.length && <p className="plain">{source.texte}</p>}</>}
    {source.dossier_id && <Link to={'/dossiers/' + source.dossier_id}>Ouvrir le dossier</Link>}
  </aside>
}

/** La page entière : on choisit de quoi parler, puis on demande. */
export default function Assistant({ api }: { api: HttpApi }) {
  const [params, change] = useSearchParams()
  const load = useCallback(() => Promise.all([api.portfolio(), api.contracts()]), [api])
  const scope: Scope = params.get('dossier') ? { dossier: params.get('dossier')! } : params.get('contrat') ? { contrat: params.get('contrat')! } : {}
  const value = scope.dossier ? 'dossier=' + scope.dossier : scope.contrat ? 'contrat=' + scope.contrat : ''
  return <>
    <div className="heading"><div><h1>Assistant</h1>
      <p>Il cherche dans vos dossiers et vos contrats, calcule avec du code et montre la preuve. Sans preuve, il le dit au lieu de deviner.</p></div></div>
    <Remote load={load}>{([cases, contracts]) => <>
      <label className="scope">La question porte sur
        <select value={value} onChange={e => change(new URLSearchParams(e.target.value))}>
          <option value="">Tous mes dossiers et contrats</option>
          <Options cases={cases} contracts={contracts}/>
        </select></label>
      <Talk key={value} api={api} scope={scope} title="Votre question"/>
    </>}</Remote>
  </>
}

const Options = ({ cases, contracts }: { cases: Summary[]; contracts: Contract[] }) => <>
  {!!cases.length && <optgroup label="Un dossier">{cases.map(c => <option key={c.id} value={'dossier=' + c.id}>{c.supplier}, n° {c.id.slice(0, 8)}</option>)}</optgroup>}
  {!!contracts.length && <optgroup label="Un contrat">{contracts.map(c => <option key={c.id} value={'contrat=' + c.id}>{c.fournisseur}, {c.id}</option>)}</optgroup>}
</>
