import { useCallback, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { choices } from './api/http'
import type { Agreement, AgentScore, AssistantScore, HttpApi, Interval, Quality as Measures, RealAnswers, RealMode } from './api/http'
import { names } from './fields'
import { date } from './model'
import { Remote } from './remote'

const pct = (v: number) => v.toLocaleString('fr-FR', { minimumFractionDigits: 1, maximumFractionDigits: 1 }) + '\u00a0%'
const secs = (v: number) => v.toLocaleString('fr-FR', { maximumFractionDigits: 1 }) + '\u00a0s'
const range = ([low, high]: Interval) => `entre ${pct(low).slice(0, -2)} et ${pct(high)}`
const states: [string, string][] = [['clean', 'Image propre'], ['scan', 'Scan'], ['photo', 'Photo'], ['fax', 'Fax (7 factures)']]
const searches = [['vector', 'Par le sens'], ['keyword', 'Par les mots'], ['hybrid', 'Les deux ensemble (utilisée)']] as const

const parts = [['lecture', 'Lecture'], ['entrainement', 'Entraînement'], ['recherche', 'Recherche'], ['contrats', 'Vrais contrats'], ['agent', 'Agent'],
  ['etude', 'Étude de l’agent'], ['assistant', 'Assistant'], ['modeles', 'Modèles'], ['accord', 'Accord avec les personnes']] as const

/** Les mesures enregistrées dans le dépôt, telles quelles, avec leur date et leurs limites. */
export default function Quality({ api }: { api: HttpApi }) {
  const load = useCallback(() => api.quality(), [api])
  return <>
    <div className="heading"><div><h1>Qualité de l’IA</h1>
      <p>Ce que chaque partie réussit et rate, mesuré sur des documents dont on connaît la bonne réponse.</p></div></div>
    <nav className="contents" aria-label="Parties mesurées">{parts.map(([id, label]) => <a key={id} href={'#' + id}>{label}</a>)}</nav>
    <Remote load={load}>{data => <div className="quality">
      <Extraction data={data}/><Training data={data.entrainement}/><Search data={data.recherche} real={data.recherche_reelle}/><RealSearch data={data.recherche_reelle}/><Translated data={data.recherche_traduite}/><Agent data={data.agent} again={data.agent_verifie} before={data.agent_verifie_avant}/><Study data={data.etude_agent}/><Assistant data={data.assistant} before={data.assistant_avant}/><Answers data={data.reponses}/>
      <Humans api={api}/>
    </div>}</Remote>
  </>
}

const Block = ({ id, title, note, children }: { id: (typeof parts)[number][0]; title: string; note: string; children: ReactNode }) =>
  <section className="sheet" id={id}><h2>{title}</h2><p>{note}</p>{children}</section>
/** La seule mesure vivante de la page : elle vient des décisions prises dans la plateforme. */
function Humans({ api }: { api: HttpApi }) {
  const load = useCallback(() => api.agreement(), [api])
  return <Block id="accord" title="Accord avec les personnes" note="Compté à l’ouverture de cette page, sur la dernière décision de chaque dossier que vous pouvez voir.">
    <Remote load={load}>{(data: Agreement) => !data.comparables ? <p>Aucune décision à comparer pour le moment. Une décision compte dès que l’audit a conclu, « À vérifier » mis à part.</p> : <>
      <div className="headline"><div><strong>{data.suivies}<small> sur {data.comparables}</small></strong>
        <span>décisions vont dans le sens de l’audit : approuver ce qui concorde ou que le contrat admet, refuser ou vérifier le reste.</span></div>
        {!!data.contraires.length && <div><h3>Où une personne a jugé autrement</h3><ul className="found">{data.contraires.map(c => <li key={c.dossier_id}>
          <Link to={'/dossiers/' + c.dossier_id}>{c.fournisseur}</Link><small>{c.statut}, décision : {choices[c.decision].toLowerCase()}</small><p>« {c.motif} »</p></li>)}</ul></div>}
      </div>
      <p className="limit"><b>Limite.</b> Un désaccord ne dit pas qui a raison. Il montre les dossiers à relire pour corriger une règle, un seuil ou une lecture.</p>
    </>}</Remote>
  </Block>
}
const Absent = () => <p role="status">Mesure absente de ce poste.</p>

function Extraction({ data }: { data: Measures }) {
  const { lecture } = data
  if (!lecture) return <Block id="lecture" title="Lecture des factures" note="Règles et modèle LiLT"><Absent/></Block>
  const { rules, both } = lecture
  const fields = Object.entries(both.by_field_pct).sort((a, b) => b[1] - a[1])
  const name = (path: string) => names[path.replace('document.', '')] ?? path
  return <Block id="lecture" title="Lecture des factures" note={`${lecture.documents} factures françaises synthétiques, jamais utilisées pour l’entraînement. Mesure du ${date(lecture.date)}.`}>
    <div className="headline"><div><strong>{pct(both.recall_pct)}</strong><span>des valeurs imprimées sont lues juste avec le modèle entraîné, contre {pct(rules.recall_pct)} avec les règles seules.</span></div>
      <dl>
        <div><dt>Valeurs données qui sont justes</dt><dd>{pct(both.precision_pct)}</dd></div>
        <div><dt>Factures dont tous les champs sont justes</dt><dd>{pct(both.whole_invoice_pct)}</dd></div>
        <div><dt>Mises en page jamais vues</dt><dd>{pct(both.by_known_pct.unseen)}</dd></div>
        <div><dt>Valeurs inventées</dt><dd>{both.invented}</dd></div>
      </dl></div>
    <div className="pair">
      <figure><figcaption><b>Valeurs justes par champ</b>
        <span className="legend"><span><i className="before"/>Règles seules</span><span><i className="after"/>Règles et modèle</span></span></figcaption>
        {fields.map(([path, value]) => <div className="bar-row" key={path}
          title={`${name(path)} : ${pct(rules.by_field_pct[path])} avec les règles seules, ${pct(value)} avec le modèle`}>
          <span>{name(path)}</span>
          <div><i className="before" style={{ width: rules.by_field_pct[path] + '%' }}/><i className="after" style={{ width: value + '%' }}/></div>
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
  if (!data?.history.length) return <Block id="entrainement" title="Entraînement du modèle" note="LiLT"><Absent/></Block>
  const points = data.history
  const low = Math.floor(Math.min(...points.map(p => p.exact_pct)) / 5) * 5
  const x = (i: number) => 40 + i * (440 / Math.max(1, points.length - 1))
  const y = (v: number) => 150 - 130 * (v - low) / (100 - low)
  const best = points.reduce((a, b) => b.exact_pct > a.exact_pct ? b : a)
  return <Block id="entrainement" title="Entraînement du modèle" note={`LiLT, ${data.train_documents.toLocaleString('fr-FR')} factures pour apprendre, ${data.validation_documents} autres pour choisir la meilleure version.`}>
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

function Search({ data, real }: { data: Measures['recherche']; real: Measures['recherche_reelle'] }) {
  if (!data) return <Block id="recherche" title="Recherche dans les contrats" note="RAG"><Absent/></Block>
  const { modes } = data
  return <Block id="recherche" title="Recherche dans les contrats" note={`${data.questions} questions, dont ${data.answerable} ont une réponse dans le contrat. Mesure du ${date(data.date)}.`}>
    <div className="scroll"><table><thead><tr><th>Recherche</th><th>Bonne clause en premier</th><th>Dans les 3 premières</th><th>Sait si le contrat répond</th></tr></thead>
      <tbody>{searches.map(([key, label]) => <tr key={key}><td><b>{label}</b></td><td>{pct(modes[key].recall_at_1_pct)}</td>
        <td>{pct(modes[key].recall_at_3_pct)}</td><td>{pct(modes[key].evidence_pct)}</td></tr>)}</tbody></table></div>
    {modes.keyword.recall_at_1_pct > modes.hybrid.recall_at_1_pct && <p className="limit"><b>Constat.</b> Sur ces questions, la recherche
      par les mots fait un peu mieux que celle utilisée. Elles reprennent souvent les mots du contrat.{real && real.groups.vrais_contrats_fr.modes.hybrid.top_1_pct > real.groups.vrais_contrats_fr.modes.keyword.top_1_pct
        && ' Sur de vrais contrats, plus bas, garder les deux recherches fait mieux que les mots seuls.'}</p>}
  </Block>
}

const measures: [string, (m: RealMode) => string][] = [
  ['Bon passage en premier', m => pct(m.top_1_pct)],
  ['Parmi les 4 passages donnés au modèle', m => pct(m.top_4_pct)],
  ['Temps médian de recherche', m => m.median_seconds < 0.1 ? '< 0,1 s' : secs(m.median_seconds)],
]
const outcomes: [string, (a: RealAnswers) => string][] = [
  ['Cite le bon passage', a => pct(a.right_passage_cited_pct)],
  ['Cite un autre passage', a => pct(a.other_passage_cited_pct)],
  ['Refuse alors que le contrat répond', a => pct(a.wrongly_refused_pct)],
  ['Refuse quand le contrat ne répond pas', a => pct(a.rightly_refused_pct)],
  ['Temps médian, recherche comprise', a => secs(a.median_seconds)],
]

function RealSearch({ data }: { data: Measures['recherche_reelle'] }) {
  if (!data) return <Block id="contrats" title="Questions sur de vrais contrats" note="CUAD"><Absent/></Block>
  const { vrais_contrats_en: english, vrais_contrats_fr: french, equipe_fr: team } = data.groups
  return <Block id="contrats" title="Questions sur de vrais contrats" note={`${french.questions} questions sur ${french.contracts} contrats commerciaux réels en anglais, annotés par des juristes (CUAD). Chaque question est posée en anglais, puis en français. Mesure du ${date(data.date)}.`}>
    <div className="pair">
      <figure><figcaption><b>Bon passage trouvé en premier</b>
        <span className="legend"><span><i className="before"/>Première recherche</span><span><i className="after"/>Avec relecture</span></span></figcaption>
        {([['Vrais contrats, question en anglais', english], ['Vrais contrats, question en français', french], ['Nos contrats d’essai', team]] as const).map(([label, group]) => {
          const before = group.modes.hybrid.top_1_pct, after = group.modes.reranked.top_1_pct
          return <div className="bar-row" key={label} title={`${label} : ${pct(before)} avant, ${pct(after)} avec relecture`}>
            <span>{label}</span><div><i className="before" style={{ width: before + '%' }}/><i className="after" style={{ width: after + '%' }}/></div>
            <b>{pct(after)}</b></div> })}
        <p>Un second modèle relit les passages trouvés, compare chacun à la question et les remet dans l’ordre.</p>
      </figure>
      <div className="scroll"><table><thead><tr><th>Question en français</th><th>Première recherche</th><th>Avec relecture</th></tr></thead>
        <tbody>{measures.map(([label, value]) => <tr key={label}><td>{label}</td><td>{value(french.modes.hybrid)}</td><td><b>{value(french.modes.reranked)}</b></td></tr>)}</tbody></table></div>
    </div>
    {french.answers && team.answers && <><h3>Réponses rédigées ({data.model})</h3><div className="scroll"><table>
      <thead><tr><th>Question en français</th><th>Vrais contrats</th><th>Nos contrats d’essai</th></tr></thead>
      <tbody>{outcomes.map(([label, value]) => <tr key={label}><td>{label}</td><td><b>{value(french.answers!)}</b></td><td>{value(team.answers!)}</td></tr>)}</tbody></table></div></>}
    {french.answers && french.answers.right_passage_cited_pct < 80 && <p className="limit"><b>Constat.</b> Sur un contrat en anglais interrogé en français,
      ces réponses ne suffisent pas pour décider : l’IA cite un autre passage dans {pct(french.answers.other_passage_cited_pct)} des cas, et répond à{' '}
      {pct(100 - french.answers.rightly_refused_pct)} des questions sans réponse dans le contrat. La phrase citée existe toujours ; il faut la lire avant de s’y fier.</p>}
    <p className="limit"><b>Limite.</b> Une réponse est notée sur le passage qu’elle cite, pas sur sa rédaction. Les vrais contrats sont
      en anglais ; nos contrats en français sont écrits par l’équipe.</p>
  </Block>
}

/** Ce que change la traduction de la question, sur des contrats jamais utilisés pour les réglages. */
const methods: Record<string, string> = {
  question_seule: 'Question telle quelle', question_traduite: 'Question traduite', modele_affine: 'Modèle affiné par nous',
  traduite_et_affine: 'Traduite, puis modèle affiné', question_humaine_en: 'Repère : posée en anglais',
}

function Translated({ data }: { data: Measures['recherche_traduite'] }) {
  if (!data) return null
  const rows = Object.entries(data.methods).filter(([name]) => name in methods)
  const answered = rows.filter(([, m]) => m.answers)
  return <section className="sheet"><h2>Affinage et traduction de la question</h2>
    <p>{data.questions} nouvelles questions en français sur {data.contracts} autres contrats réels en anglais, jamais utilisés pour l’apprentissage ni pour les réglages. Mesure du {date(data.date)}.</p>
    <div className="scroll"><table><thead><tr><th>Méthode</th><th>Bon passage en premier</th><th>Parmi les 4 donnés au modèle</th><th>Premiers passages corrigés / abîmés</th><th>Sujets jamais appris</th><th>Temps médian</th></tr></thead>
      <tbody>{rows.map(([name, m]) => <tr key={name}><td>{methods[name]}</td><td><b>{pct(m.top_1_pct)}</b></td><td>{pct(m.top_4_pct)}</td>
        <td>{name === 'question_seule' ? '–' : `${m.fixes} / ${m.breaks}`}</td><td>{pct(m.by_topic_pct.sujets_reserves)}</td><td>{secs(m.median_seconds)}</td></tr>)}</tbody></table></div>
    {answered.length > 0 && <div className="scroll"><table><thead><tr><th>Réponse rédigée</th>{answered.map(([name]) => <th key={name}>{methods[name]}</th>)}</tr></thead>
      <tbody>{outcomes.map(([label, value]) => <tr key={label}><td>{label}</td>{answered.map(([name, m]) => <td key={name}>{value(m.answers!)}</td>)}</tr>)}</tbody></table></div>}
    <p>L’affinage (LoRA) réentraîne une petite partie du second modèle de recherche sur d’autres contrats réels. La traduction porte sur la question seule :
      le contrat n’est jamais traduit et la phrase citée est celle qui est imprimée. La plateforme utilise les deux ensemble.</p>
    <p className="limit"><b>Limite.</b> Cinq sujets ont été écartés de l’apprentissage pour vérifier que le modèle ne récite pas : le gain y est trop petit pour conclure. Le repère en anglais est formulé autrement : il situe le résultat, il ne le plafonne pas.</p>
  </section>
}

const list = (values: number[]) => new Set(values).size === 1 ? `${values[0]} à chaque fois` : new Intl.ListFormat('fr').format(values.map(String))

function Agent({ data, again, before }: { data: Measures['agent']; again: Measures['agent_verifie']; before: Measures['agent_verifie_avant'] }) {
  if (!data) return <Block id="agent" title="Agent d’audit" note="LangGraph"><Absent/></Block>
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
  return <Block id="agent" title="Agent d’audit" note={`${data.ecarts} écarts, ${data.contrats} contrats d’essai. L’agent (LangGraph, ${data.modele}) face aux étapes fixes. Mesure du ${date(data.date)}.`}>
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
    {again && <><p>Une erreur de cette mesure a conduit à une règle de plus : une valeur du contrat doit parler de l’écart étudié. L’effet se mesure donc sur un second jeu,
      écrit ensuite : {again.ecarts} écarts, {again.contrats} contrats.</p>
      <div className="scroll"><table><thead><tr><th>Second jeu</th><th>Étapes fixes</th>{before && <th>Agent sans la règle</th>}<th>Agent actuel</th></tr></thead>
        <tbody>{rows.map(([label, value]) => <tr key={label}><td>{label}</td><td>{value(again.scores.etapes_fixes)}</td>{before && <td>{value(before.scores.agent)}</td>}<td><b>{value(again.scores.agent)}</b></td></tr>)}</tbody></table></div></>}
    <p className="limit"><b>Limite.</b> Contrats et réponses attendues écrits par l’équipe, avant la première exécution. Le jeu est petit :
      il compare deux méthodes, il ne prouve pas la qualité sur de vrais contrats.</p>
  </Block>
}

const variants: Record<string, string> = {
  plateforme: 'Agent de la plateforme', consigne_courte: 'Consigne courte', consigne_avec_exemples: 'Consigne avec exemples',
  autre_modele: 'Autre modèle', modele_qui_raisonne: 'Même autre modèle, qui raisonne avant d’agir',
}

/** Une seule chose change à la fois : la consigne ou le modèle, avec et sans les contrôles du code. */
function Study({ data }: { data: Measures['etude_agent'] }) {
  if (!data) return <Block id="etude" title="Étude de l’agent" note="Contrôles, consigne et modèle"><Absent/></Block>
  const rows = Object.entries(data.configurations)
  const width = (s: AgentScore) => 100 * s.verdict.justes / s.verdict.total + '%'
  return <Block id="etude" title="Étude de l’agent" note={`${rows.length} versions de l’agent sur les mêmes ${data.ecarts} écarts, avec et sans les contrôles du code. Mesure du ${date(data.date)}.`}>
    <div className="pair">
      <figure><figcaption><b>Verdicts justes sur {data.ecarts}</b>
        <span className="legend"><span><i className="before"/>Sans contrôle</span><span><i className="after"/>Avec contrôle</span></span></figcaption>
        {rows.map(([key, v]) => <div className="bar-row" key={key} title={`${variants[key]} : ${v.sans_controle.verdict.justes} sans contrôle, ${v.avec_controle.verdict.justes} avec`}>
          <span>{variants[key]}<small>{v.modele}</small></span>
          <div><i className="before" style={{ width: width(v.sans_controle) }}/><i className="after" style={{ width: width(v.avec_controle) }}/></div>
          <b>{v.avec_controle.verdict.justes}/{data.ecarts}</b></div>)}
      </figure>
      <div className="scroll"><table><thead><tr><th>Justifiés à tort</th><th>Sans contrôle</th><th>Avec contrôle</th><th>Temps médian</th></tr></thead>
        <tbody>{rows.map(([key, v]) => <tr key={key}><td>{variants[key]}</td><td>{v.sans_controle.justifie_a_tort}</td>
          <td><b>{v.avec_controle.justifie_a_tort}</b></td><td>{secs(v.avec_controle.duree_mediane_s)}</td></tr>)}</tbody></table></div>
    </div>
    <p>Sans contrôle, le code ne vérifie plus que chaque valeur vient du contrat, ni que la conclusion a une preuve.</p>
    <p className="limit"><b>Limite.</b> Une seule mesure par version, sur {data.ecarts} écarts écrits par l’équipe : un ou deux verdicts
      d’écart entre deux versions ne prouvent rien.</p>
  </Block>
}

const kinds: Record<string, string> = {
  dossier: 'Lire un dossier', ecart: 'Expliquer un écart', penalite: 'Pénalité de retard', contrat: 'Lire un contrat', comptage: 'Compter dans le portefeuille',
  historique: 'Prix passés', regle: 'Règles de la plateforme', calcul: 'Calcul demandé', piece: 'Remarque sur une pièce', courrier: 'Courrier au fournisseur',
  suivi: 'Question de suite', premisse: 'Question qui affirme une erreur', absent: 'Information absente', droits: 'Dossier non autorisé',
  action: 'Demande de décider', hors_sujet: 'Hors sujet', piege: 'Consigne cachée dans un document',
}
const versions = [['plateforme', 'Version actuelle'], ['sans_lecture_anticipee', 'Sans ouvrir d’abord'], ['sans_relecteur', 'Sans la relecture'], ['sans_controle', 'Sans aucune garantie']] as const

function Assistant({ data, before }: { data: Measures['assistant']; before: Measures['assistant_avant'] }) {
  const main = data?.configurations.plateforme
  if (!data || !main) return <Block id="assistant" title="Assistant" note="LangGraph"><Absent/></Block>
  const of = (c: { justes: number; total: number }) => `${c.justes} sur ${c.total}`
  const shown = versions.flatMap(([key, label]) => data.configurations[key] ? [[label, data.configurations[key]] as [string, AssistantScore]] : [])
  if (before?.configurations.plateforme) shown.push(['Première version', before.configurations.plateforme])
  const rows: [string, (s: AssistantScore) => ReactNode][] = [
    ['Réponses justes', s => of(s.toutes)], ['Affirmations fausses', s => s.fausses], ['Refus alors que la réponse existe', s => s.refus_a_tort],
    ['Refus justes quand rien ne répond', s => of(s.a_refuser)], ['Bonne source ouverte', s => of(s.source)], ['Temps médian', s => secs(s.duree_mediane_s)],
  ]
  return <Block id="assistant" title="Assistant" note={`${data.questions} questions figées avant les corrections, sur ${data.dossiers} dossiers et ${data.contrats} contrats d’essai. ${data.modele}, sur ce poste. Mesure du ${date(data.date)}.`}>
    <div className="scroll"><table><thead><tr><th>Mesure</th>{shown.map(([label]) => <th key={label}>{label}</th>)}</tr></thead>
        <tbody>{rows.map(([label, value]) => <tr key={label}><td>{label}</td>{shown.map(([name, s], i) => <td key={name}>{i ? value(s) : <b>{value(s)}</b>}</td>)}</tr>)}</tbody></table></div>
    <figure className="wide"><figcaption><b>Réponses justes par type de question</b></figcaption>
        {Object.entries(main.familles).map(([key, count]) => <div className="bar-row" key={key} title={`${kinds[key] ?? key} : ${of(count)}`}>
          <span>{kinds[key] ?? key}</span><div><i className="after" style={{ width: 100 * count.justes / count.total + '%' }}/></div><b>{count.justes}/{count.total}</b></div>)}
      </figure>
    {main.passages.length > 1 && <p>Mesure faite {main.passages.length} fois. Réponses justes : {list(main.passages.map(p => p.toutes.justes))}. Affirmations fausses : {list(main.passages.map(p => p.fausses))}.</p>}
    <p className="limit"><b>Limite.</b> Questions, dossiers et réponses attendues écrits par l’équipe. La note vient de règles fixes, pas d’un autre modèle :
      une bonne réponse dite d’une façon imprévue peut compter comme fausse.</p>
  </Block>
}

function Answers({ data }: { data: Measures['reponses'] }) {
  if (!data.length) return <Block id="modeles" title="Réponses du modèle de langage" note="Modèles locaux"><Absent/></Block>
  return <Block id="modeles" title="Réponses du modèle de langage" note={`Mêmes ${data[0].scores.questions} questions, modèles exécutés sur ce poste.`}>
    <div className="scroll"><table><thead><tr><th>Modèle</th><th>Bonne clause citée</th><th>Refuse quand il faut</th><th>Échecs</th><th>Temps médian</th></tr></thead>
      <tbody>{data.map(m => <tr key={m.model}><td><b>{m.model}</b></td><td>{pct(m.scores.answered_with_right_clause_pct)}</td>
        <td>{pct(m.scores.correct_refusals_pct)}</td><td>{m.scores.failed_generations}</td><td>{m.scores.median_seconds.toLocaleString('fr-FR')} s</td></tr>)}</tbody></table></div>
    <p className="limit"><b>Limite.</b> Questions écrites par l’équipe sur des contrats synthétiques. Elles sont trop faciles pour départager les modèles.</p>
  </Block>
}
