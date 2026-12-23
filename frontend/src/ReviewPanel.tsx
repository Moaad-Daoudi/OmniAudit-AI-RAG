import { useCallback, useRef, useState } from 'react'
import Precedents from './Precedents'
import { Seal } from './Seal'
import { choices, type Correction, type Detail, type HttpApi, type Review } from './api/http'
import { missing, Remote, timestamp, useAction } from './remote'

const meanings: Record<Review['decision'], string> = {
  approuver: 'La facture est acceptée telle quelle.',
  rejeter: 'La facture est refusée, le motif explique pourquoi.',
  demander_verification: 'Une information doit être confirmée avant de trancher.',
}

type Props = {
  api: HttpApi
  item: Detail
  history: Awaited<ReturnType<HttpApi['detail']>>['history']
  allowed: boolean
  refresh: () => void
}

function values(node: unknown, path = ''): { path: string; value: string | null }[] {
  if (!node || typeof node !== 'object') return []
  if ('value' in node && 'status' in node && (typeof node.value === 'string' || node.value === null))
    return [{ path, value: node.value }]
  return Object.entries(node).flatMap(([k,v]) => values(v, path ? path + '.' + k : k))
}

function Corrections({ api, item, update }: Pick<Props, 'api' | 'item'> & { update: (list: Correction[]) => void }) {
  const load = useCallback(async () => (await Promise.all(item.documents.filter(d => d.type !== 'contract').map(async doc =>
    values((await api.extraction(doc.id)).document).map(field => ({ ...field, doc }))))).flat(), [api, item])
  const [changes, setChanges] = useState<Record<string, Correction>>({})
  return <Remote load={load}>{fields => <div className="changes">
    <p>Renseignez uniquement les nouvelles valeurs à consigner. L’extraction originale reste intacte.</p>
    {fields.map(({ path, value, doc }) => {
      const key = doc.id + '/' + path
      return <label key={key}><span>{doc.nom}, {path}<br/>Valeur lue : <b>{value ?? missing}</b></span>
        <input placeholder="Nouvelle valeur" onChange={e => {
          const next = { ...changes }
          const replacement = e.target.value.trim()
          if (replacement && replacement !== value)
            next[key] = { document_id: doc.id, field_path: path, ancienne: value, nouvelle: replacement }
          else delete next[key]
          setChanges(next)
          update(Object.values(next))
        }}/>
      </label>
    })}
  </div>}</Remote>
}

export default function ReviewPanel({ api, item, history, allowed, refresh }: Props) {
  const { run, busy, notice } = useAction()
  const [edit, setEdit] = useState(false)
  const [corrections, update] = useState<Correction[]>([])
  const attempt = useRef({ payload: '', key: '' })
  const [saved, setSaved] = useState('')
  return <>
    {allowed && <form className="sheet stack review-decision" onSubmit={e => {
      e.preventDefault()
      const form = e.currentTarget, fields = new FormData(form)
      const review: Review = {
        decision: fields.get('decision') as Review['decision'],
        motif: String(fields.get('motif')).trim(), corrections,
      }
      run('Enregistrement', async () => {
        if (!review.motif) throw Error('Indiquez le motif de la décision.')
        const payload = JSON.stringify(review)
        if (payload !== attempt.current.payload) attempt.current = { payload, key: crypto.randomUUID() }
        setSaved((await api.decide(item.id, item.version, attempt.current.key, review)).id)
        form.reset()
        setEdit(false)
        update([])
        refresh()
      })
    }}>
      <h2>Décision de l’approbateur <small>rapport, version {item.version}</small></h2>
      <fieldset className="choices"><legend className="sr-only">Décision</legend>
        {(Object.keys(choices) as Review['decision'][]).map(k => <label key={k} data-choice={k}>
          <input type="radio" name="decision" value={k} required/><b>{choices[k]}</b><small>{meanings[k]}</small></label>)}</fieldset>
      <label>Motif obligatoire<textarea name="motif" required maxLength={4000}/></label>
      {!edit ? <button type="button" onClick={() => setEdit(true)}>Ajouter des corrections</button> :
        <Corrections api={api} item={item} update={update}/>}
      {notice}
      <button className="primary" disabled={busy}>Enregistrer la décision{corrections.length > 0 && ` et ${corrections.length} correction${corrections.length > 1 ? 's' : ''}`}</button>
    </form>}
    <Precedents api={api} id={item.id}/>
    <section className="sheet" id="historique"><h2>Historique des décisions</h2>
      {!history.decisions.length && <p>Aucune décision enregistrée.</p>}
      {history.decisions.map(d => <article key={d.id}><Seal decision={d.decision} fresh={d.id === saved}/><div><b>{choices[d.decision]}</b>
        <p>{timestamp(d.created_at)}, rapport version {d.report_version}</p><p>{d.motif}</p>
        {d.corrections.map(c => <p key={c.document_id + c.field_path}>{c.field_path} : {c.ancienne ?? missing} → {c.nouvelle ?? missing}</p>)}
      </div></article>)}
    </section>
  </>
}
