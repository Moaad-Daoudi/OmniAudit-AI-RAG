import { useCallback, useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import type { Answer, Citation, Contract, HttpApi } from './api/http'
import { Remote, useAction } from './remote'

const examples = [
  'Quelle pénalité est due en cas de retard de livraison ?',
  'Quel est le délai de paiement ?',
  'Quel écart de quantité est accepté ?',
  'Le fournisseur peut-il augmenter ses prix ?',
  'Comment résilier le contrat ?',
]
const seconds = (ms: number) => (ms / 1000).toLocaleString('fr-FR', { minimumFractionDigits: 1, maximumFractionDigits: 1 }) + '\u00a0s'
/** Un passage hors d’un article numéroté se désigne par sa page seule. */
const where = (c: Citation) => (/^\d/.test(c.article) ? `Article ${c.article}, page ` : 'Page ') + c.page
type Shown = { document: string; citation?: Citation }

/** Une question, une réponse, et l'endroit exact du contrat qui la prouve. */
export default function Questions({ api }: { api: HttpApi }) {
  const load = useCallback(() => api.contracts(), [api])
  return <>
    <div className="heading"><div><h1>Questions au contrat</h1>
      <p>Posez une question. La réponse cite l’article et montre le passage sur la page du contrat.</p></div></div>
    <Remote load={load}>{contracts => contracts.length ? <Ask api={api} contracts={contracts}/> : <div className="sheet stack">
      <h2>Aucun contrat à interroger</h2>
      <p>Un contrat apparaît ici dès que son PDF est ajouté à un dossier.</p>
      <Link className="primary" to="/dossiers">Voir les dossiers</Link>
    </div>}</Remote>
  </>
}

function Ask({ api, contracts }: { api: HttpApi; contracts: Contract[] }) {
  const [params, setParams] = useSearchParams()
  const { run, busy, notice } = useAction()
  const [question, setQuestion] = useState('')
  const [answers, setAnswers] = useState<Answer[]>([])
  const [shown, setShown] = useState<Shown>()
  const contract = contracts.find(c => c.id === params.get('contrat')) ?? contracts[0]
  const list = answers.filter(a => a.contrat === contract.id)

  const send = (text: string) => run('Recherche dans le contrat', async () => {
    const answer = await api.ask(contract.id, text)
    setAnswers(all => [answer, ...all])
    setQuestion('')
    setShown(answer.citations.length ? { document: answer.document_id, citation: answer.citations[0] } : undefined)
  })

  return <>
    <form className="sheet question-form" onSubmit={e => { e.preventDefault(); if (question.trim().length > 2) send(question.trim()) }}>
      <label>Contrat
        <select value={contract.id} disabled={busy} onChange={e => { setParams({ contrat: e.target.value }); setShown(undefined) }}>
          {contracts.map(c => <option key={c.id} value={c.id}>{c.fournisseur} · {c.id}</option>)}
        </select></label>
      <label>Votre question
        <input value={question} maxLength={500} onChange={e => setQuestion(e.target.value)} placeholder="Exemple : quel est le délai de paiement ?"/></label>
      <button className="primary" disabled={busy || question.trim().length < 3}>Demander</button>
      <div className="examples"><small>Exemples</small>{examples.map(text =>
        <button key={text} type="button" disabled={busy} onClick={() => send(text)}>{text}</button>)}</div>
    </form>
    {notice}
    <div className="reading-grid answers">
      <div aria-live="polite">{!list.length && <section className="sheet">
        <h2>Ce que fait cet écran</h2>
        <ol><li>Il cherche les articles qui parlent de votre question.</li><li>Le modèle répond en citant l’un d’eux.</li>
          <li>Le code vérifie que la citation est bien dans le contrat, puis la surligne sur la page.</li></ol>
        <p>Sans citation vérifiée, il ne donne pas de réponse.</p>
      </section>}{list.map((answer, i) => <section className="sheet" key={list.length - i} data-tone={answer.trouve ? 'green' : 'amber'}>
        <h2>{answer.question}</h2>
        {answer.trouve ? <>
          <p className="answer">{answer.reponse}</p>
          {answer.citations.map(c => <button key={c.article + c.extrait} type="button" className="quote" aria-pressed={shown?.citation === c}
            onClick={() => setShown({ document: answer.document_id, citation: c })}>
            <b>{where(c)}</b><span>« {c.extrait} »</span></button>)}
        </> : <p className="answer">Aucun article trouvé ne répond à cette question, donc aucune réponse n’est donnée. Reformulez-la, ou vérifiez dans le contrat.</p>}
        <small>{answer.modele} · {seconds(answer.duree_ms)}{answer.trouve && ' · Citation retrouvée mot pour mot dans le contrat. L’interprétation reste à valider.'}</small>
      </section>)}</div>
      <Page api={api} shown={shown ?? { document: contract.document_id }}/>
    </div>
  </>
}

function Page({ api, shown: { document, citation } }: { api: HttpApi; shown: Shown }) {
  const [image, setImage] = useState('')
  const [error, setError] = useState('')
  const number = citation?.page ?? 1
  useEffect(() => {
    let live = true
    let url = ''
    setImage('')
    setError('')
    api.page(document, number).then(blob => {
      if (live) setImage(url = URL.createObjectURL(blob))
    }, e => { if (live) setError(e.message) })
    return () => { live = false; if (url) URL.revokeObjectURL(url) }
  }, [api, document, number])
  return <div className="reading contract-page">
    <p><b>Page {number} du contrat</b>{citation && !citation.zones.length && ' · Le passage n’a pas pu être surligné sur cette page.'}</p>
    {error ? <p role="alert">{error}</p> : <figure>
      {image ? <img src={image} alt={`Page ${number} du contrat` + (citation && /^\d/.test(citation.article) ? ', article ' + citation.article : '')}/> : <p role="status">Chargement de la page…</p>}
      {image && citation?.zones.map(z => <i key={z.top + '-' + z.left} className="mark"
        style={{ left: z.left + '%', top: z.top + '%', width: z.width + '%', height: z.height + '%' }}/>)}
    </figure>}
  </div>
}
