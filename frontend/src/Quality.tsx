import { useCallback, type ReactNode } from 'react'
import type { AgentScore, HttpApi, Interval, Quality as Measures } from './api/http'
import { names } from './fields'
import { date } from './model'
import { Remote } from './remote'

const pct = (v: number) => v.toLocaleString('fr-FR', { minimumFractionDigits: 1, maximumFractionDigits: 1 }) + '\u00a0%'
const range = ([low, high]: Interval) => `entre ${pct(low).slice(0, -2)} et ${pct(high)}`
const states: [string, string][] = [['clean', 'Image propre'], ['scan', 'Scan'], ['photo', 'Photo'], ['fax', 'Fax (7 factures)']]
const searches = [['vector', 'Par le sens'], ['keyword', 'Par les mots'], ['hybrid', 'Les deux ensemble (utilisée)']] as const

/** Les mesures enregistrées dans le dépôt, telles quelles, avec leur date et leurs limites. */
export default function Quality({ api }: { api: HttpApi }) {
  const load = useCallback(() => api.quality(), [api])
  return <>
    <div className="heading"><div><h1>Qualité de l’IA</h1>
      <p>Ce que chaque partie réussit et rate, mesuré sur des documents dont on connaît la bonne réponse.</p></div></div>
    <Remote load={load}>{data => <div className="quality">
      <Extraction data={data}/><Training data={data.entrainement}/><Search data={data.recherche}/><Agent data={data.agent}/><Answers data={data.reponses}/>
    </div>}</Remote>
  </>
}

const Block = ({ title, note, children }: { title: string; note: string; children: ReactNode }) =>
  <section className="sheet"><h2>{title}</h2><p>{note}</p>{children}</section>
const Absent = () => <p role="status">Mesure absente de ce poste.</p>

function Extraction({ data }: { data: Measures }) {
  const { lecture, lecture_depart: start } = data
  if (!lecture) return <Block title="Lecture des factures" note="Règles et modèle LiLT"><Absent/></Block>
  const { rules, both } = lecture
  const fields = Object.entries(both.by_field_pct).sort((a, b) => b[1] - a[1])
  const name = (path: string) => names[path.replace('document.', '')] ?? path
  return <Block title="Lecture des factures" note={`${lecture.documents} factures françaises synthétiques, jamais utilisées pour l’entraînement. Mesure du ${date(lecture.date)}.`}>
    <div className="headline"><div><strong>{pct(both.recall_pct)}</strong><span>des valeurs imprimées sont lues juste{start && <>, contre {pct(start.accuracy_pct)} au départ</>}.</span></div>
      <dl>
        <div><dt>Valeurs données qui sont justes</dt><dd>{pct(both.precision_pct)}</dd></div>
        <div><dt>Factures dont tous les champs sont justes</dt><dd>{pct(both.whole_invoice_pct)}</dd></div>
        <div><dt>Mises en page jamais vues</dt><dd>{pct(both.by_known_pct.unseen)}</dd></div>
        <div><dt>Valeurs inventées</dt><dd>{both.invented}</dd></div>
      </dl></div>
    <div className="pair">
      <figure><figcaption><b>Valeurs justes par champ</b>
        {start && <span className="legend"><span><i className="before"/>Règles au départ</span><span><i className="after"/>Règles et modèle</span></span>}</figcaption>
        {fields.map(([path, value]) => <div className="bar-row" key={path}
          title={`${name(path)} : ${start ? pct(start.by_field_pct[path]) + ' au départ, ' : ''}${pct(value)} maintenant`}>
          <span>{name(path)}</span>
          <div>{start && <i className="before" style={{ width: start.by_field_pct[path] + '%' }}/>}<i className="after" style={{ width: value + '%' }}/></div>
          <b>{pct(value)}</b></div>)}
      </figure>
      <figure><figcaption><b>Selon l’état de l’image</b></figcaption>
        {states.map(([key, label]) => <div className="bar-row" key={key} title={`${label} : ${pct(both.by_image_pct[key])}`}>
          <span>{label}</span><div><i className="after" style={{ width: both.by_image_pct[key] + '%' }}/></div><b>{pct(both.by_image_pct[key])}</b></div>)}
        <p>Un fax très dégradé reste mal lu : il faut demander l’original.</p>
      </figure>
    </div>
    <details><summary>Voir toutes les mesures</summary><div className="scroll"><table>
      <thead><tr><th>Mesure</th><th>Règles seules</th><th>Règles et modèle</th></tr></thead><tbody>
        <tr><td>Précision</td><td>{pct(rules.precision_pct)}</td><td>{pct(both.precision_pct)}</td></tr>
        <tr><td>Rappel</td><td>{pct(rules.recall_pct)}</td><td>{pct(both.recall_pct)}</td></tr>
        <tr><td>F1<small>intervalle de confiance à 95 %</small></td><td>{pct(rules.f1_pct)}<small>{range(rules.f1_interval_pct)}</small></td><td>{pct(both.f1_pct)}<small>{range(both.f1_interval_pct)}</small></td></tr>
        <tr><td>Factures entièrement justes</td><td>{pct(rules.whole_invoice_pct)}</td><td>{pct(both.whole_invoice_pct)}<small>{range(both.whole_invoice_interval_pct)}</small></td></tr>
        <tr><td>Valeurs fausses</td><td>{rules.wrong}, dont {rules.flagged_wrong} signalées</td><td>{both.wrong}, dont {both.flagged_wrong} signalées</td></tr>
        {fields.map(([path, value]) => <tr key={path}><td>{name(path)}</td><td>{pct(rules.by_field_pct[path])}</td><td>{pct(value)}</td></tr>)}
      </tbody></table></div></details>
    <p className="limit"><b>Limite.</b> Les factures d’entraînement et de test viennent du même générateur. Ces chiffres
      comparent bien les méthodes, mais ne prouvent pas la qualité sur de vraies factures.</p>
  </Block>
}

function Training({ data }: { data: Measures['entrainement'] }) {
  if (!data?.history.length) return <Block title="Entraînement du modèle" note="LiLT"><Absent/></Block>
  const points = data.history
  const low = Math.floor(Math.min(...points.map(p => p.exact_pct)) / 5) * 5
  const x = (i: number) => 40 + i * (440 / Math.max(1, points.length - 1))
  const y = (v: number) => 150 - 130 * (v - low) / (100 - low)
  const best = points.reduce((a, b) => b.exact_pct > a.exact_pct ? b : a)
  return <Block title="Entraînement du modèle" note={`LiLT, ${data.train_documents.toLocaleString('fr-FR')} factures pour apprendre, ${data.validation_documents} autres pour choisir la meilleure version.`}>
    <div className="pair"><figure><figcaption><b>Champs exacts sur la validation, à chaque passage</b></figcaption>
      <svg viewBox="0 0 520 180" role="img" aria-label={points.map(p => `Passage ${p.epoch} : ${pct(p.exact_pct)}`).join(', ')}>
        {[low, (low + 100) / 2, 100].map(v => <g key={v}><line x1="40" x2="480" y1={y(v)} y2={y(v)} className="grid"/>
          <text x="32" y={y(v) + 4} textAnchor="end">{v.toLocaleString('fr-FR')}</text></g>)}
        <polyline points={points.map((p, i) => x(i) + ',' + y(p.exact_pct)).join(' ')}/>
        {points.map((p, i) => <g key={p.epoch} className="point"><title>{`Passage ${p.epoch} : ${pct(p.exact_pct)}`}</title>
          <circle cx={x(i)} cy={y(p.exact_pct)} r="14" className="target"/><circle cx={x(i)} cy={y(p.exact_pct)} r="4.5"/>
          <text x={x(i)} y="172" textAnchor="middle">{p.epoch}</text>
          {p === best && <text x={x(i)} y={y(p.exact_pct) - 10} textAnchor="middle" className="value">{pct(p.exact_pct)}</text>}</g>)}
      </svg></figure>
    <div><p>Un passage relit toutes les factures d’entraînement. La version gardée est celle du passage {best.epoch},
      la plus juste sur la validation.</p>
      <p>Ces {data.validation_documents} factures servent à choisir la version, pas à la noter : la note vient des factures de test ci-dessus.</p></div></div>
  </Block>
}

function Search({ data }: { data: Measures['recherche'] }) {
  if (!data) return <Block title="Recherche dans les contrats" note="RAG"><Absent/></Block>
  const { modes } = data
  return <Block title="Recherche dans les contrats" note={`${data.questions} questions, dont ${data.answerable} ont une réponse dans le contrat. Mesure du ${date(data.date)}.`}>
    <div className="scroll"><table><thead><tr><th>Recherche</th><th>Bonne clause en premier</th><th>Dans les 3 premières</th><th>Sait si le contrat répond</th></tr></thead>
      <tbody>{searches.map(([key, label]) => <tr key={key}><td><b>{label}</b></td><td>{pct(modes[key].recall_at_1_pct)}</td>
        <td>{pct(modes[key].recall_at_3_pct)}</td><td>{pct(modes[key].evidence_pct)}</td></tr>)}</tbody></table></div>
    {modes.keyword.recall_at_1_pct > modes.hybrid.recall_at_1_pct && <p className="limit"><b>Constat.</b> Sur ces questions, la recherche
      par les mots fait un peu mieux que celle utilisée. Les questions reprennent souvent les mots du contrat : il en faut de plus difficiles avant de changer.</p>}
  </Block>
}

const list = (values: number[]) => new Set(values).size === 1 ? `${values[0]} à chaque fois` : new Intl.ListFormat('fr').format(values.map(String))

function Agent({ data }: { data: Measures['agent'] }) {
  if (!data) return <Block title="Agent d’audit" note="LangGraph"><Absent/></Block>
  const { agent, etapes_fixes: fixed } = data.scores
  const share = (c: { justes: number; total: number }) => 100 * c.justes / c.total
  const of = (c: { justes: number; total: number }) => `${c.justes} sur ${c.total}`
  const rows: [string, (s: AgentScore) => ReactNode][] = [
    ['Verdicts justes', s => of(s.verdict)],
    ['Écarts justifiés à tort', s => s.justifie_a_tort],
    ['Bon article cité', s => of(s.article)],
    ['Pénalités justes', s => of(s.penalite)],
    ['Temps médian par écart', s => s.duree_mediane_s < 0.1 ? '< 0,1 s' : s.duree_mediane_s.toLocaleString('fr-FR', { maximumFractionDigits: 1 }) + ' s'],
  ]
  return <Block title="Agent d’audit" note={`${data.ecarts} écarts, ${data.contrats} contrats d’essai. L’agent (LangGraph, ${data.modele}) face aux étapes fixes. Mesure du ${date(data.date)}.`}>
    <div className="pair">
      <figure><figcaption><b>Verdicts justes par situation</b>
        <span className="legend"><span><i className="before"/>Étapes fixes</span><span><i className="after"/>Agent</span></span></figcaption>
        {Object.entries(agent.familles).map(([name, count]) => <div className="bar-row" key={name}
          title={`${name} : étapes fixes ${of(fixed.familles[name])}, agent ${of(count)}`}>
          <span>{name[0].toUpperCase() + name.slice(1)}</span>
          <div><i className="before" style={{ width: share(fixed.familles[name]) + '%' }}/><i className="after" style={{ width: share(count) + '%' }}/></div>
          <b>{count.justes}/{count.total}</b></div>)}
      </figure>
      <div className="scroll"><table><thead><tr><th>Mesure</th><th>Étapes fixes</th><th>Agent</th></tr></thead>
        <tbody>{rows.map(([label, value]) => <tr key={label}><td>{label}</td><td>{value(fixed)}</td><td><b>{value(agent)}</b></td></tr>)}</tbody></table></div>
    </div>
    {data.passages_agent.length > 1 && <p>Mesure faite {data.passages_agent.length} fois. Verdicts justes de l’agent :{' '}
      {list(data.passages_agent.map(p => p.verdict.justes))}. Écarts justifiés à tort : {list(data.passages_agent.map(p => p.justifie_a_tort))}.</p>}
    <p className="limit"><b>Limite.</b> Contrats et réponses attendues écrits par l’équipe, avant la première exécution. Le jeu est petit :
      il compare deux méthodes, il ne prouve pas la qualité sur de vrais contrats.</p>
  </Block>
}

function Answers({ data }: { data: Measures['reponses'] }) {
  if (!data.length) return <Block title="Réponses du modèle de langage" note="Modèles locaux"><Absent/></Block>
  return <Block title="Réponses du modèle de langage" note={`Mêmes ${data[0].scores.questions} questions, modèles exécutés sur ce poste.`}>
    <div className="scroll"><table><thead><tr><th>Modèle</th><th>Bonne clause citée</th><th>Refuse quand il faut</th><th>Échecs</th><th>Temps médian</th></tr></thead>
      <tbody>{data.map(m => <tr key={m.model}><td><b>{m.model}</b></td><td>{pct(m.scores.answered_with_right_clause_pct)}</td>
        <td>{pct(m.scores.correct_refusals_pct)}</td><td>{m.scores.failed_generations}</td><td>{m.scores.median_seconds.toLocaleString('fr-FR')} s</td></tr>)}</tbody></table></div>
    <p className="limit"><b>Limite.</b> Questions écrites par l’équipe sur des contrats synthétiques. Elles sont trop faciles pour départager les modèles.</p>
  </Block>
}
