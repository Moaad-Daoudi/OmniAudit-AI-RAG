import { useCallback } from 'react'
import { Link } from 'react-router-dom'
import { choices, type HttpApi } from './api/http'
import { date } from './model'
import { Remote } from './remote'

const tone = { approuver: 'green', rejeter: 'red', demander_verification: 'amber' } as const

/** Ce que des personnes ont décidé sur des dossiers semblables. Une aide à la décision, jamais un verdict. */
export default function Precedents({ api, id }: { api: HttpApi; id: string }) {
  const load = useCallback(() => api.precedents(id), [api, id])
  return <section className="sheet precedents"><h2>Décisions sur des dossiers semblables</h2>
    <Remote load={load}>{({ examines, precedents }) => precedents.length ? <>
      <ul>{precedents.map(p => <li key={p.dossier_id} data-tone={tone[p.decision]}>
        <b className={tone[p.decision]}>{choices[p.decision]}</b>
        <p>« {p.motif} »</p>
        <small><Link to={'/dossiers/' + p.dossier_id}>{p.fournisseur}</Link>, le {date(p.date)}. En commun : {p.points_communs.join(' ; ')}.</small>
      </li>)}</ul>
      <small>Rapprochés par une règle fixe : nature de l’écart, réponse du contrat, fournisseur, référence. Le verdict de ce dossier n’en dépend pas.</small>
    </> : <p>{examines ? `Aucun des ${examines} autres dossiers décidés ne ressemble à celui-ci.` : 'Aucun autre dossier n’a encore de décision. Les prochaines apparaîtront ici.'}</p>}</Remote>
  </section>
}
