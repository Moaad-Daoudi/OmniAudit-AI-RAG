import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { HttpApi, Piece } from './api/http'
import type { ExtractionResult } from './api/schemas'
import { readFields, states, type ReadField } from './fields'
import { Remote } from './remote'

/** Ce que la plateforme a lu sur une pièce : la page, chaque valeur à sa place, et ce qui reste à vérifier. */
export default function Reading({ api, piece, close }: { api: HttpApi; piece: Piece; close: () => void }) {
  const load = useCallback(() => api.extraction(piece.id), [api, piece.id])
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => { if (!dialog.current?.open) dialog.current?.showModal?.() }, [])
  return <dialog ref={dialog} className="reading" aria-label={'Lecture de ' + piece.nom} onCancel={close}>
    <div className="heading"><h2>{piece.nom}</h2><button onClick={close}>Fermer</button></div>
    <Remote load={load}>{result => <Sheet api={api} id={piece.id} result={result}/>}</Remote>
  </dialog>
}

function Sheet({ api, id, result }: { api: HttpApi; id: string; result: ExtractionResult }) {
  const fields = useMemo(() => readFields(result), [result])
  const [page, setPage] = useState(1)
  const [active, setActive] = useState('')
  const [withLines, setWithLines] = useState(false)
  const [image, setImage] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    let live = true
    let url = ''
    setImage('')
    setError('')
    api.page(id, page).then(blob => {
      if (!live) return
      url = URL.createObjectURL(blob)
      setImage(url)
    }, e => { if (live) setError(e.message) })
    return () => { live = false; if (url) URL.revokeObjectURL(url) }
  }, [api, id, page])

  if (!fields.length) return <p>Aucun champ n’est lu sur cette pièce : {result.document_type === 'contract'
    ? 'un contrat est analysé clause par clause.' : 'son type n’a pas été reconnu.'}</p>

  const count = (status: ReadField['status']) => fields.filter(f => f.status === status).length
  const header = fields.filter(f => !f.path.includes('['))
  const lines = fields.filter(f => f.path.includes('[') && f.status !== 'missing')
  const absent = header.filter(f => f.status === 'missing')
  const doubtful = count('uncertain') + count('invalid')
  const choose = (field: ReadField) => {
    setActive(field.path)
    if (field.page) setPage(field.page)
  }
  const list = (items: ReadField[]) => <ul>{items.map(f =>
    <li key={f.path}><button type="button" aria-pressed={active === f.path} data-tone={states[f.status].tone} onClick={() => choose(f)}>
      <span>{f.label}</span><b>{f.shown}</b>
      <small>{states[f.status].label}{f.reason && ' · ' + f.reason}</small>
    </button></li>)}</ul>

  return <>
    <p>{count('ok')} valeurs lues, {doubtful ? <b>{doubtful} à vérifier</b> : 'aucune à vérifier'}. Sélectionnez une
      valeur pour voir où elle est imprimée.</p>
    <div className="reading-grid">
      <div>
        {result.pages.length > 1 && <div className="flow">{result.pages.map(p =>
          <button key={p.number} aria-pressed={p.number === page} onClick={() => setPage(p.number)}>Page {p.number}</button>)}</div>}
        {error ? <p role="alert">{error}</p> : <figure>
          {image ? <img src={image} alt={'Page ' + page + ' de la pièce'}/> : <p role="status">Chargement de la page…</p>}
          {image && (withLines ? fields : header).filter(f => f.box && f.page === page).map(f =>
            <button key={f.path} type="button" className="zone" data-tone={states[f.status].tone} aria-label={f.label + ' : ' + f.shown}
              title={f.label} aria-pressed={active === f.path} onClick={() => choose(f)}
              style={{ left: f.box!.left + '%', top: f.box!.top + '%', width: f.box!.width + '%', height: f.box!.height + '%' }}/>)}
        </figure>}
      </div>
      <div className="reading-list">
        {list(header.filter(f => f.status !== 'missing'))}
        {!!absent.length && <div className="absent"><b>Non trouvés</b><p>{absent.map((f, i) =>
          <span key={f.path}>{i > 0 && ', '}<span>{f.label}</span></span>)}</p></div>}
        {!!lines.length && <>
          <button type="button" aria-expanded={withLines} onClick={() => setWithLines(!withLines)}>Lignes de la pièce ({lines.length} valeurs)</button>
          {withLines && list(lines)}
        </>}
      </div>
    </div>
  </>
}
