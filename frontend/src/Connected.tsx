import { Component, lazy, Suspense, useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { Link, Navigate, NavLink, Route, Routes, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import {
  Activity, ArrowRight, BookOpen, ChartNoAxesColumn, CircleCheckBig, FolderOpen, FolderPlus, History,
  LayoutDashboard, MessageCircleQuestionMark, Scale, Users,
} from 'lucide-react'
import { api as demoApi, type Portfolio, type Role, type Row } from './api'
import { HttpApi, type Account, type Summary } from './api/http'
import { date, metrics, risks } from './model'
import { amount, missing, Remote, timestamp, useAction } from './remote'
import { visions, type Command } from './commands'
import Tools from './Tools'
import { Brand } from './Brand'
import Landing from './Landing'
import { AiStatus, HealthView, RulesView } from './System'
import Case from './Case'
import { Pieces } from './Pieces'
import type { Proposal } from './Vision'
import './experience.css'
import './controls.css'
import './connected.css'

const Story = lazy(() => import('./Story'))
const Vision = lazy(() => import('./Vision'))
const Charts = lazy(() => import('./Charts'))
const Parcours = lazy(() => import('./Parcours'))
const Quality = lazy(() => import('./Quality'))
const Questions = lazy(() => import('./Questions'))

const statuses = [
  'À traiter',
  'À vérifier',
  'Conforme — à approuver',
  'Écart contractuellement justifié',
  'Écart non justifié détecté',
  'Erreur de traitement',
] as const

type Entry = readonly [path: string, label: string, icon: typeof LayoutDashboard]
const audits: Entry = ['/cockpit', 'Tableau de bord', LayoutDashboard]
const dossiers: Entry = ['/dossiers', 'Dossiers', FolderOpen]
const contrats: Entry = ['/contrats', 'Fournisseurs et contrats', BookOpen]
const questions: Entry = ['/questions', 'Questions au contrat', MessageCircleQuestionMark]
const regles: Entry = ['/regles', 'Règles et tolérances', Scale]
const qualite: Entry = ['/qualite', 'Qualité de l’IA', ChartNoAxesColumn]
const sante: Entry = ['/sante', 'État du système', Activity]

/** Un groupe par question que se pose l'utilisateur ; chaque page n'apparaît qu'une fois. */
/** Maquettes devenues de vrais écrans. */
const built: Record<string, [string, string]> = {
  import: ['/nouveau', 'Nouveau dossier'],
}
const roleMenus: Record<Account['role'], readonly (readonly [string, readonly Entry[]])[]> = {
  analyste: [
    ['Audits', [audits, dossiers]],
    ['Références', [questions, contrats, regles, qualite]],
  ],
  approbateur: [
    ['Décisions', [['/approbations', 'À approuver', CircleCheckBig], audits, dossiers]],
    ['Contrôle', [questions, regles, qualite, ['/journal', 'Journal', History]]],
  ],
  admin: [
    ['Système', [sante, qualite, ['/utilisateurs', 'Utilisateurs et rôles', Users], ['/journal', 'Journal', History]]],
    ['Audits', [audits, dossiers]],
    ['Références', [questions, contrats, regles]],
  ],
}

function toChartRows(rows: Summary[]): Row[] {
  return rows.map(r => ({
    ...r,
    risk: r.risk ?? 'low',
    amount: r.amount ?? 0,
    penalty: r.penalty ?? 0,
  }))
}

function StatusBadge({ status }: { status: string }) {
  const tone = status.startsWith('Conforme')
    ? 'green'
    : status.includes('non justifié') || status.startsWith('Erreur')
      ? 'red'
      : status === 'À vérifier'
        ? 'amber'
        : 'blue'
  return <span className={'badge ' + tone}>{status}</span>
}

/** Avec `page`, seul le contenu est remplacé : le menu reste utilisable. */
class Boundary extends Component<{ children: ReactNode; page?: boolean }> {
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  render() {
    if (this.state.failed && this.props.page) return <div className="sheet stack empty" role="alert">
      <h1>Cette page n’a pas pu s’afficher</h1>
      <p>Vos dossiers sont intacts. Rechargez la page, ou ouvrez-en une autre dans le menu.</p>
      <button className="primary" onClick={() => location.reload()}>Recharger la page</button>
    </div>
    return this.state.failed
      ? <main><h1>Affichage impossible</h1><a href="/cockpit">Revenir au tableau de bord</a></main>
      : this.props.children
  }
}

export default function Connected() {
  const { pathname } = useLocation()
  const [role, setRole] = useState<Account['role']>(() => {
    const saved = sessionStorage.getItem('connected_role')
    return saved === 'admin' || saved === 'approbateur' ? saved : 'analyste'
  })
  const [account, setAccount] = useState<Account>()
  const [landingData, setLandingData] = useState<Portfolio>()
  const [proposals, setProposals] = useState<Proposal[]>([])
  const [edits, setEdits] = useState<Record<string, string>>({})
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const navigate = useNavigate()
  const [api] = useState(() => new HttpApi(setError))

  useEffect(() => {
    demoApi.portfolio().then(setLandingData).catch(() => {})
  }, [])

  useEffect(() => {
    let active = true
    setError('')
    api.switchRole(role).then(
      acc => { if (active) setAccount(acc) },
      e => { if (active) setError(e instanceof Error ? e.message : 'Plateforme locale indisponible.') },
    )
    return () => { active = false }
  }, [api, role, attempt])

  function changeRole(next: Account['role']) {
    sessionStorage.setItem('connected_role', next)
    setRole(next)
    if (pathname !== '/' && !pathname.startsWith('/dossiers/') && !pathname.startsWith('/atelier/')) {
      navigate(roleMenus[next][0][1][0][0], { replace: true })
    }
  }

  const displayRole: Role = role === 'admin' ? 'Admin' : role === 'approbateur' ? 'Approbateur' : 'Analyste'
  const items = useMemo(() => roleMenus[role].flatMap(([, entries]) => entries), [role])

  const commands: Command[] = useMemo(() => [
    ...items.map(([path, label]) => [path, label] as const),
    ...(role === 'approbateur' ? [] : [['/nouveau', 'Nouveau dossier'] as const]),
    ...(role === 'admin' ? [] : [['/sante', 'État du système'] as const]),
    ['/', 'Accueil · jumeau numérique'],
    ['/digitalisation', 'Présentation · avant / après'],
    // « Demander au contrat » n’est plus une maquette : l’écran existe.
    ...visions.filter(([key]) => key !== 'contrat').map(([key, name]) => ['/vision/' + key, 'Maquette · ' + name] as const),
  ], [items, role])

  const pageTitle = pathname === '/'
    ? 'Accueil'
    : pathname === '/digitalisation'
      ? 'Digitalisation'
      : pathname.startsWith('/vision/')
        ? 'Maquettes'
        : pathname.startsWith('/dossiers/') || pathname.startsWith('/atelier')
          ? pathname.endsWith('/parcours') ? 'Parcours du dossier' : 'Dossier'
          : commands.find(([p]) => p === pathname)?.[1] ?? 'Tableau de bord'

  useEffect(() => {
    document.title = pageTitle + ' · Trivium AI'
  }, [pageTitle])

  if (pathname === '/') {
    return landingData ? (
      <Landing
        data={landingData}
        home="/cockpit"
        tools={<Tools list={commands} landing />}
      />
    ) : <main role="status">Chargement…</main>
  }

  const create = account?.permissions.includes('dossiers:creation')

  return <Boundary><div className="connected">
    {!account ? (
      <main className="signin"><div className="sheet stack">
        <Brand/>
        {error ? <>
          <p role="alert">{error}</p>
          <button className="primary" onClick={() => setAttempt(a => a + 1)}>Réessayer</button>
        </> : <p role="status">Chargement de la plateforme locale…</p>}
      </div></main>
    ) : <>
      <aside>
        <Brand/>
        {create && <Link to="/nouveau" className="primary new-case"><FolderPlus size={17}/>Nouveau dossier</Link>}
        <nav aria-label="Menu principal">
          {roleMenus[role].map(([group, entries]) => <section key={group}>
            <small>{group}</small>
            {entries.map(([path, label, Icon]) => (
              <NavLink key={path} to={path} viewTransition><Icon size={18}/>{label}</NavLink>
            ))}
          </section>)}
        </nav>
        <details className="explore">
          <summary>Présentation du projet</summary>
          <Link to="/">Accueil en 3D</Link>
          <Link to="/digitalisation">Avant / après</Link>
          <Link className="vision-link" to="/vision/import">Maquettes des évolutions</Link>
        </details>
        <AiStatus api={api}/>
      </aside>
      <div className="workspace">
        <header>
          <span className="crumb"><b>{pageTitle}</b></span>
          <Tools list={commands} landing={false}/>
          <label className="role-switch">
            Rôle
            <select title={account.email} value={role} onChange={e => changeRole(e.target.value as Account['role'])}>
              <option value="analyste">Analyste</option>
              <option value="approbateur">Approbateur</option>
              <option value="admin">Admin</option>
            </select>
          </label>
        </header>
        <main><Boundary key={pathname} page><Suspense fallback={<p role="status">Chargement…</p>}><Routes>
          <Route path="/cockpit" element={<Dashboard key={role} api={api} create={!!create} overview title="Tableau de bord"/>}/>
          <Route path="/dossiers" element={<Dashboard key={role + '-d'} api={api} create={!!create} overview={false} title="Dossiers"/>}/>
          <Route path="/atelier" element={<AtelierRedirect key={role} api={api}/>}/>
          <Route path="/atelier/:id" element={<Case key={role + '-a'} api={api} account={account}/>}/>
          <Route path="/approbations" element={<Approvals key={role} api={api}/>}/>
          <Route path="/contrats" element={<ContractsView key={role} api={api} title="Fournisseurs et contrats"/>}/>
          <Route path="/fournisseurs" element={<ContractsView key={role + '-f'} api={api} title="Fournisseurs et contrats"/>}/>
          <Route path="/regles" element={<RulesView api={api}/>}/>
          <Route path="/sante" element={<HealthView api={api}/>}/>
          <Route path="/utilisateurs" element={<UsersView api={api} currentId={account.id}/>}/>
          {create && <Route path="/nouveau" element={<NewCase api={api}/>}/>}
          <Route path="/dossiers/:id" element={<Case key={role} api={api} account={account}/>}/>
          <Route path="/dossiers/:id/parcours" element={<Parcours api={api}/>}/>
          <Route path="/qualite" element={<Quality api={api}/>}/>
          <Route path="/questions" element={<Questions key={role} api={api}/>}/>
          <Route path="/journal" element={<Journal key={role} api={api} title="Journal"/>}/>
          <Route path="/digitalisation" element={landingData ? <Story data={landingData}/> : <p role="status">Chargement…</p>}/>
          <Route path="/vision/contrat" element={<Navigate to="/questions" replace/>}/>
          <Route path="/vision/:page" element={landingData ? <Vision built={built} data={landingData} role={displayRole} proposals={proposals} setProposals={setProposals} edits={edits} setEdits={setEdits}/> : <p role="status">Chargement…</p>}/>
          <Route path="*" element={<Navigate to="/cockpit" replace/>}/>
        </Routes></Suspense></Boundary></main>
      </div>
    </>}
  </div></Boundary>
}

function AtelierRedirect({ api }: { api: HttpApi }) {
  const load = useCallback(() => api.portfolio(), [api])
  return <Remote load={load}>{rows => {
    const featured = rows.find(r => r.status === 'Écart non justifié détecté')
      ?? rows.find(r => r.version > 0)
      ?? rows[0]
    if (!featured) {
      return <div className="sheet stack">
        <h1>Atelier d’audit</h1>
        <p>Aucun dossier disponible pour le moment.</p>
        <Link className="primary" to="/nouveau">Créer un dossier</Link>
      </div>
    }
    return <Navigate to={'/atelier/' + featured.id} replace/>
  }}</Remote>
}

function Filters({ journal = false }: { journal?: boolean }) {
  const [params, change] = useSearchParams()
  return <form key={params.toString()} className="sheet flow" onSubmit={e => {
    e.preventDefault()
    const query = new URLSearchParams()
    new FormData(e.currentTarget).forEach((v, k) => { if (String(v).trim()) query.set(k, String(v).trim()) })
    change(query)
  }}>
    {Object.entries(journal ? { dossier_id: 'Dossier', categorie: 'Action', acteur: 'Identifiant acteur' } :
      { fournisseur: 'Fournisseur' }).map(([key, label]) =>
      <label key={key}>{label}<input name={key} defaultValue={params.get(key) ?? ''}/></label>)}
    {!journal && <>
      <input type="hidden" name="statut" value={params.get('statut') ?? ''}/>
      <label>Risque<select name="risque" defaultValue={params.get('risque') ?? ''}>
        <option value="">Tous</option>{Object.entries(risks).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
    </>}
    {['debut', 'fin'].map(key => <label key={key}>{key === 'debut' ? 'Du' : 'Au'}
      <input type="date" name={key} defaultValue={params.get(key) ?? ''}/></label>)}
    <button className="primary">Filtrer</button><button type="button" onClick={() => change({})}>Effacer</button>
  </form>
}

/** Un total par devise : additionner des euros et des dirhams n'aurait pas de sens. */
export function totals(rows: Pick<Summary, 'amount' | 'devise'>[]): string {
  const sums = new Map<string | null, number>()
  for (const r of rows) if (r.amount != null) sums.set(r.devise, (sums.get(r.devise) ?? 0) + r.amount)
  return [...sums].map(([devise, sum]) => amount({ amount: sum, devise }, 'symbol')).join('\n') || '—'
}

/** Ce qui attend une personne : un écart non justifié, une pièce à vérifier, une erreur ou un risque élevé. */
const isRisky = (r: Summary) => r.risk === 'high' || r.risk === 'critical'
const needsAttention = (r: Summary) => isRisky(r)
  || ['Écart non justifié détecté', 'À vérifier', 'Erreur de traitement'].includes(r.status)

function DossierTable({ rows }: { rows: Summary[] }) {
  if (!rows.length) return <p>Aucun dossier pour ces critères.</p>
  return <table><thead><tr>{['Fournisseur et dossier', 'Pièces', 'Contrat', 'Création', 'Statut', 'Risque', 'Montant HT', 'Pénalité'].map(t =>
    <th key={t}>{t}</th>)}</tr></thead><tbody>
    {rows.map(row => <tr key={row.id}>
      <td><Link to={'/dossiers/' + row.id}><b>{row.supplier}</b><br/><small title={row.id}>N° {row.id.slice(0, 8)}</small></Link></td>
      <td>{row.pieces && <Pieces types={row.pieces}/>}</td>
      <td><code>{row.contrat ?? missing}</code></td>
      <td>{date(row.date)}</td>
      <td><StatusBadge status={row.status}/></td>
      <td>{row.risk ? <span className={row.risk}>{risks[row.risk]}</span> : missing}</td>
      <td>{amount(row, 'symbol')}</td>
      <td>{row.penalty == null ? missing : (row.penalty / 100).toLocaleString('fr-FR') + ' %'}</td>
    </tr>)}
  </tbody></table>
}

function Dashboard({ api, create, overview, title }: { api: HttpApi; create: boolean; overview: boolean; title: string }) {
  const [params, setParams] = useSearchParams()
  const [period, setPeriod] = useState('')
  const activeStatus = params.get('statut') ?? ''
  const load = useCallback(() => api.portfolio(Object.fromEntries(params)), [api, params])

  function toggleStatus(s: string) {
    const next = new URLSearchParams(params)
    if (activeStatus === s) next.delete('statut')
    else next.set('statut', s)
    setParams(next)
  }

  return <>
    <div className="heading">
      <div>
        <h1>{title}</h1>
        <p>{overview ? 'Ce qui demande votre attention, puis la situation générale.' : 'Recherchez un dossier et ouvrez-le pour voir ses preuves.'}</p>
      </div>
    </div>
    {!overview && <Filters/>}
    <Remote load={load}>{rows => {
      const visible = period ? rows.filter(r => r.date.startsWith(period)) : rows
      const chartRows = toChartRows(visible)
      const k = metrics(chartRows)
      if (!rows.length && !params.size) return <div className="sheet stack empty">
        <h2>Aucun dossier pour le moment</h2>
        <p>Un dossier réunit quatre PDF : la facture, le bon de commande, le bon de réception et le contrat.</p>
        {create && <Link className="primary" to="/nouveau">Créer le premier dossier</Link>}
      </div>
      const urgent = rows.filter(needsAttention).sort((a, b) => Number(isRisky(b)) - Number(isRisky(a)))
      return <>
        {overview && <section className="lead" aria-label="Indicateurs clés">
          <div>
            <h2>{urgent.length ? `${urgent.length} dossier${urgent.length > 1 ? 's' : ''} à regarder en premier` : 'Rien ne vous attend'}</h2>
            <p>{urgent.length ? `Sur ${rows.length} dossier${rows.length > 1 ? 's' : ''}. Un écart, un doute de lecture ou un risque élevé demande une personne.`
              : `${rows.length} dossier${rows.length > 1 ? 's' : ''} sans écart à régler.`}</p>
            <Link className="primary" to={urgent.length ? '/dossiers/' + urgent[0].id : '/dossiers'}>{urgent.length ? 'Ouvrir ' + urgent[0].supplier : 'Voir les dossiers'}<ArrowRight size={16}/></Link>
          </div>
          <dl>
            <div><dt>Montant à risque, HT</dt><dd>{totals(visible.filter(isRisky))}</dd></div>
            <div><dt>Montant cumulé, HT{period && ', mois choisi'}</dt><dd>{totals(visible)}</dd></div>
            <div><dt>Pénalité maximale par dossier</dt><dd>{(k.penalty / 100).toLocaleString('fr-FR')} %</dd></div>
            <div><dt>Valeurs lues à vérifier</dt><dd>{k.uncertain} <small>sur {k.fields}</small></dd></div>
          </dl>
        </section>}
        {overview && <div className="sheet scroll">
          <div className="line"><h2>À traiter en priorité <small>({urgent.length})</small></h2><Link to="/dossiers">Voir tous les dossiers</Link></div>
          {urgent.length ? <DossierTable rows={urgent.slice(0, 5)}/> : <p>Rien d’urgent : aucun écart ni pièce à vérifier.</p>}
        </div>}
        {!overview && <div className="statuses">
          {statuses.map(s => (
            <button key={s} aria-pressed={activeStatus === s} onClick={() => toggleStatus(s)}>
              <b>{rows.filter(r => r.status === s).length}</b> {s}
            </button>
          ))}
        </div>}
        {overview && chartRows.length > 0 && (
          <Suspense fallback={<p role="status">Chargement des graphiques…</p>}>
            <Charts rows={chartRows} period={period} choose={setPeriod}/>
          </Suspense>
        )}
        {!overview && <div className="sheet scroll">
          <h2>{rows.length} dossier{rows.length > 1 && 's'}</h2>
          <DossierTable rows={rows}/>
        </div>}
      </>
    }}</Remote>
  </>
}

function Approvals({ api }: { api: HttpApi }) {
  const load = useCallback(() => api.portfolio(), [api])
  return <>
    <div className="heading">
      <div>
        <h1>À approuver</h1>
        <p>Dossiers à risque élevé, critique ou nécessitant une décision financière.</p>
      </div>
    </div>
    <Remote load={load}>{rows => {
      const pending = rows.filter(needsAttention)
      return <>
        <div className="tiles indicators">
          <div className="sheet"><strong>{pending.length}</strong>À décider</div>
          <div className="sheet"><strong>{rows.filter(r => r.status === 'Écart non justifié détecté').length}</strong>Écarts non justifiés</div>
          <div className="sheet"><strong>{rows.filter(r => r.status === 'Écart contractuellement justifié').length}</strong>Justifiés contrat</div>
          <div className="sheet"><strong>{rows.filter(r => r.status === 'Conforme — à approuver').length}</strong>Conformes</div>
        </div>
        <div className="sheet scroll"><h2>File d’approbation prioritaire ({pending.length})</h2><DossierTable rows={pending}/></div>
      </>
    }}</Remote>
  </>
}

function ContractsView({ api, title }: { api: HttpApi; title: string }) {
  const load = useCallback(() => api.portfolio(), [api])
  return <>
    <div className="heading"><h1>{title}</h1></div>
    <Remote load={load}>{rows => {
      const grouped = new Map<string, { supplier: string; contrat: string; count: number; latest: string; status: string }>()
      for (const r of rows) {
        const key = `${r.supplier}::${r.contrat ?? 'N/A'}`
        const cur = grouped.get(key)
        if (!cur) grouped.set(key, { supplier: r.supplier, contrat: r.contrat ?? missing, count: 1, latest: r.id, status: r.status })
        else cur.count += 1
      }
      const list = [...grouped.values()]
      return <div className="sheet scroll">
        <h2>{list.length} couple(s) fournisseur / contrat actifs</h2>
        {!list.length ? <p>Aucun fournisseur ou contrat enregistré pour le moment.</p> : (
          <table><thead><tr><th>Fournisseur</th><th>Référence contrat</th><th>Dossiers liés</th><th>Dernier statut</th><th>Action</th></tr></thead><tbody>
            {list.map(item => <tr key={item.supplier + item.contrat}>
              <td><b>{item.supplier}</b></td>
              <td><code>{item.contrat}</code></td>
              <td>{item.count}</td>
              <td><StatusBadge status={item.status}/></td>
              <td><Link to={'/dossiers/' + item.latest}>Ouvrir le dossier</Link>{item.contrat !== missing && <> · <Link to={'/questions?contrat=' + item.contrat}>Poser une question</Link></>}</td>
            </tr>)}
          </tbody></table>
        )}
      </div>
    }}</Remote>
  </>
}

function UsersView({ api, currentId }: { api: HttpApi; currentId: string }) {
  const [refresh, setRefresh] = useState(0)
  const { run, busy, notice } = useAction()
  const load = useCallback(() => api.users(), [api, refresh])
  return <>
    <div className="heading"><h1>Utilisateurs et rôles</h1></div>
    {notice}
    <Remote load={load}>{data => <div className="sheet scroll">
      <h2>{data.total} compte(s) locaux enregistrés</h2>
      <table><thead><tr><th>E-mail</th><th>Rôle</th><th>Permissions</th><th>Statut</th></tr></thead><tbody>
        {data.items.map(u => <tr key={u.id}>
          <td><b>{u.email}</b>{u.id === currentId && <small> (actif)</small>}</td>
          <td>
            <select
              disabled={busy || u.id === currentId}
              value={u.role}
              onChange={e => run('Mise à jour du rôle', async () => {
                await api.updateUserRole(u.id, e.target.value as Account['role'])
                setRefresh(n => n + 1)
              })}
            >
              <option value="analyste">analyste</option>
              <option value="approbateur">approbateur</option>
              <option value="admin">admin</option>
            </select>
          </td>
          <td><small>{u.permissions.join(' · ')}</small></td>
          <td>{u.active ? 'Actif' : 'Désactivé'}</td>
        </tr>)}
      </tbody></table>
    </div>}</Remote>
  </>
}

function NewCase({ api }: { api: HttpApi }) {
  const navigate = useNavigate()
  const { run, busy, notice } = useAction()
  const [known, setKnown] = useState<Summary[]>([])
  useEffect(() => { api.portfolio().then(setKnown).catch(() => {}) }, [api])
  const options = (values: (string | null)[]) => [...new Set(values)].filter(Boolean).map(v => <option key={v} value={v!}/>)
  return <><h1>Nouveau dossier</h1>
    <p>Étape 1 sur 2. Vous ajouterez ensuite les quatre PDF : facture, commande, réception et contrat.</p>
    <form className="sheet stack" onSubmit={e => {
      e.preventDefault()
      const fields = new FormData(e.currentTarget)
      run('Création', async () => {
        const item = await api.create({
          fournisseur: String(fields.get('fournisseur')).trim(), contrat: String(fields.get('contrat')).trim(),
          affectation_id: String(fields.get('affectation_id')).trim() || undefined,
        })
        navigate('/dossiers/' + item.id, { replace: true })
      })
    }}>
      <label>Fournisseur<input name="fournisseur" list="fournisseurs" maxLength={200} required/></label>
      <datalist id="fournisseurs">{options(known.map(r => r.supplier))}</datalist>
      <label>Référence du contrat<input name="contrat" list="contrats" pattern="[A-Za-z0-9_\-]{1,64}"
        title="Lettres, chiffres, tirets, sans espace" placeholder="CTR-FR-001" required/></label>
      <datalist id="contrats">{options(known.map(r => r.contrat))}</datalist>
      <details><summary>Choisir l’approbateur</summary>
        <label>Identifiant de l’approbateur<input name="affectation_id"/>
          <small>Inutile s’il n’y a qu’un approbateur actif : il est choisi automatiquement.</small></label>
      </details>
      {notice}<button className="primary" disabled={busy}>Créer et ajouter les PDF</button>
    </form></>
}

function Journal({ api, title }: { api: HttpApi; title: string }) {
  const [params, change] = useSearchParams()
  const page = Number(params.get('page')) || 1
  const load = useCallback(() => api.journal(Object.fromEntries(params), page), [api, params, page])
  const go = (n: number) => change({ ...Object.fromEntries(params), page: String(n) })
  return <><h1>{title}</h1><Filters journal/>
    <Remote load={load}>{data => <div className="sheet scroll">
      <div className="flow"><h2>{data.total} événements</h2>
        <button disabled={page <= 1} onClick={() => go(page - 1)}>Précédent</button>
        <button disabled={page * data.page_size >= data.total} onClick={() => go(page + 1)}>Suivant</button>
      </div>
      <table><thead><tr><th>Date</th><th>Action</th><th>Dossier</th><th>Acteur</th></tr></thead>
        <tbody>{data.items.map(event => <tr key={event.id}><td>{timestamp(event.created_at)}</td><td>{event.action}</td>
          <td>{event.dossier_id ? <Link to={'/dossiers/' + event.dossier_id}>{event.dossier_id}</Link> : missing}</td>
          <td>{event.user_id ?? missing}</td></tr>)}</tbody></table>
    </div>}</Remote></>
}
