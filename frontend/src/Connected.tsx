import { Component, lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Link, Navigate, NavLink, Route, Routes, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import {
  Activity, ArrowRight, BookOpen, ChartNoAxesColumn, ChevronDown, CircleCheckBig, FolderOpen, FolderPlus, History,
  LayoutDashboard, MessageCircleQuestionMark, Scale, Users, X,
} from 'lucide-react'
import { demoPortfolio, type Portfolio, type Row } from './api'
import { HttpApi, SignInNeeded, type Account, type Summary } from './api/http'
import { date, metrics, risks } from './model'
import { amount, missing, Remote, timestamp, useAction, Waiting } from './remote'
import { innerLink, useGlide } from './glide'
import type { Command } from './commands'
import Assistant from './Assistant'
import Head, { backdrop } from './Head'
import Tools from './Tools'
import { Brand } from './Brand'
import Landing from './Landing'
import { AiStatus, HealthView, RulesView } from './System'
import Case, { tones, type Preview } from './Case'
import { summaryPetals } from './controls'
import { petals } from './engraving'
import Gravure, { Mini } from './Gravure'
import { Pieces } from './Pieces'

const Charts = lazy(() => import('./Charts'))
const Parcours = lazy(() => import('./Parcours'))
const Quality = lazy(() => import('./Quality'))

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
const contrats: Entry = ['/contrats', 'Contrats', BookOpen]
const assistant: Entry = ['/assistant', 'Assistant', MessageCircleQuestionMark]
const regles: Entry = ['/regles', 'Règles et tolérances', Scale]
const qualite: Entry = ['/qualite', 'Qualité de l’IA', ChartNoAxesColumn]
const sante: Entry = ['/sante', 'État du système', Activity]

/** Un groupe par question que se pose l'utilisateur ; chaque page n'apparaît qu'une fois. */
const roleMenus: Record<Account['role'], readonly (readonly [string, readonly Entry[]])[]> = {
  analyste: [
    ['Audits', [audits, dossiers, assistant]],
    ['Références', [contrats, regles, qualite]],
  ],
  approbateur: [
    ['Décisions', [['/approbations', 'À approuver', CircleCheckBig], audits, dossiers, assistant]],
    ['Contrôle', [regles, qualite, ['/journal', 'Journal', History]]],
  ],
  admin: [
    ['Système', [sante, qualite, ['/utilisateurs', 'Utilisateurs et rôles', Users], ['/journal', 'Journal', History]]],
    ['Audits', [audits, dossiers, assistant]],
    ['Références', [contrats, regles]],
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

const StatusBadge = ({ status }: { status: string }) => <span className={'badge ' + tones(status)}>{status.replace(' — ', ', ')}</span>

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
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const navigate = useNavigate()
  const glide = useGlide()
  /** « Demandé » : la plateforme exige un compte ; « ouvert » : la personne s’est connectée. */
  const [session, setSession] = useState<'locale' | 'demandée' | 'ouverte'>('locale')
  const [api] = useState(() => new HttpApi(message => { setAccount(undefined); setSession('demandée'); setError(message) }))

  useEffect(() => {
    demoPortfolio().then(setLandingData).catch(() => {})
  }, [])

  useEffect(() => {
    let active = true
    setError('')
    api.switchRole(role).then(
      acc => { if (active) setAccount(acc) },
      e => {
        if (!active) return
        if (e instanceof SignInNeeded) setSession('demandée')
        else setError(e instanceof Error ? e.message : 'Plateforme locale indisponible.')
      },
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

  const items = useMemo(() => roleMenus[role].flatMap(([, entries]) => entries), [role])

  const commands: Command[] = useMemo(() => [
    ...items.map(([path, label]) => [path, label] as const),
    ...(role === 'approbateur' ? [] : [['/nouveau', 'Nouveau dossier'] as const]),
    ...(role === 'admin' ? [] : [['/sante', 'État du système'] as const]),
    ['/', 'Présentation'],
  ], [items, role])

  const pageTitle = pathname === '/'
    ? 'Accueil'
    : pathname.startsWith('/dossiers/') || pathname.startsWith('/atelier')
      ? pathname.endsWith('/parcours') ? 'Parcours du dossier' : 'Dossier'
      : commands.find(([p]) => p === pathname)?.[1] ?? 'Tableau de bord'

  useEffect(() => {
    document.title = pageTitle + ' · VeriDoc AI'
  }, [pageTitle])

  if (pathname === '/') {
    return landingData ? (
      <Landing
        data={landingData}
        home="/cockpit"
        tools={<Tools list={commands}/>}
      />
    ) : <main className="landing nuit" role="status">Chargement…</main>
  }

  const create = account?.permissions.includes('dossiers:creation')

  return <Boundary><div className="connected" onClickCapture={e => {
    const to = innerLink(e)
    if (to) { e.preventDefault(); if (to !== pathname) glide(to) }
  }}>
    {!account ? (
      <main className="signin nuit" style={backdrop(0)}><div className="sheet stack">
        <Brand/>
        {session === 'demandée' ? <SignIn message={error} enter={async (email, password) => {
          const found = await api.login(email, password)
          setError('')
          setSession('ouverte')
          setRole(found.role)
          setAccount(found)
        }}/> : error ? <>
          <p role="alert">{error}</p>
          <button className="primary" onClick={() => setAttempt(a => a + 1)}>Réessayer</button>
        </> : <p role="status">Chargement de la plateforme locale…</p>}
      </div></main>
    ) : <>
      <aside>
        <Brand/>
        <Tools list={commands}/>
        {create && <Link to="/nouveau" className="primary new-case"><FolderPlus size={17}/>Nouveau dossier</Link>}
        <nav aria-label="Menu principal">
          {roleMenus[role].map(([group, entries]) => <section key={group}>
            <small>{group}</small>
            {entries.map(([path, label, Icon]) => (
              <NavLink key={path} to={path}><Icon size={18}/>{label}</NavLink>
            ))}
          </section>)}
        </nav>
        <div className="aside-foot">
          {session === 'ouverte' ? <p className="role-switch">{account.email}
            <button type="button" onClick={() => { api.logout(); setAccount(undefined); setSession('demandée') }}>Se déconnecter</button></p>
          : <label className="role-switch">Rôle
            <select title={account.email} value={role} onChange={e => changeRole(e.target.value as Account['role'])}>
              <option value="analyste">Analyste</option>
              <option value="approbateur">Approbateur</option>
              <option value="admin">Admin</option>
            </select>
          </label>}
          <AiStatus api={api}/>
        </div>
      </aside>
      <div className="workspace">
        {import.meta.env.MODE === 'demo' && <p className="recorded" role="note">Démonstration : vous parcourez les réponses enregistrées de la vraie plateforme, sur des documents fictifs.</p>}
        <main><Boundary key={pathname} page><Suspense fallback={<Waiting/>}><Routes>
          <Route path="/cockpit" element={<Dashboard key={role} api={api} create={!!create} overview title="Tableau de bord"/>}/>
          <Route path="/dossiers" element={<Dashboard key={role + '-d'} api={api} create={!!create} overview={false} title="Dossiers"/>}/>
          <Route path="/atelier" element={<AtelierRedirect key={role} api={api}/>}/>
          <Route path="/atelier/:id" element={<Case key={role + '-a'} api={api} account={account}/>}/>
          <Route path="/approbations" element={<Approvals key={role} api={api}/>}/>
          <Route path="/contrats" element={<ContractsView key={role} api={api} title="Contrats fournisseurs"/>}/>
          <Route path="/fournisseurs" element={<ContractsView key={role + '-f'} api={api} title="Contrats fournisseurs"/>}/>
          <Route path="/regles" element={<RulesView api={api}/>}/>
          <Route path="/sante" element={<HealthView api={api}/>}/>
          <Route path="/utilisateurs" element={<UsersView api={api} currentId={account.id}/>}/>
          {create && <Route path="/nouveau" element={<NewCase api={api}/>}/>}
          <Route path="/dossiers/:id" element={<Case key={role} api={api} account={account}/>}/>
          <Route path="/dossiers/:id/parcours" element={<Parcours api={api}/>}/>
          <Route path="/qualite" element={<Quality api={api}/>}/>
          <Route path="/assistant" element={<Assistant key={role} api={api}/>}/>
          <Route path="/journal" element={<Journal key={role} api={api} title="Journal"/>}/>
          <Route path="*" element={<Navigate to="/cockpit" replace/>}/>
        </Routes></Suspense></Boundary></main>
      </div>
    </>}
  </div></Boundary>
}

/** Demandé seulement quand la plateforme est ouverte depuis un autre poste. */
function SignIn({ message, enter }: { message: string; enter: (email: string, password: string) => Promise<void> }) {
  const { run, busy, notice } = useAction()
  return <form className="stack" onSubmit={e => {
    e.preventDefault()
    const data = new FormData(e.currentTarget)
    run('Connexion', () => enter(String(data.get('email')), String(data.get('password'))))
  }}>
    <h1>Connexion</h1>
    {message && !notice && <p role="alert">{message}</p>}
    <label>E-mail<input name="email" type="email" autoComplete="username" required autoFocus/></label>
    <label>Mot de passe<input name="password" type="password" autoComplete="current-password" required/></label>
    {notice}
    <button className="primary" disabled={busy}>Se connecter</button>
  </form>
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

const actions: Record<string, string> = {
  creation: 'Dossier créé', import: 'Pièce importée', verification: 'Vérification demandée', rapprochement: 'Contrôle lancé',
  decision: 'Décision prise', question: 'Question au contrat', assistant: 'Question à l’assistant', erreur: 'Erreur de traitement',
  'utilisateur.role': 'Rôle modifié',
}

/** Les filtres s’appliquent dès qu’on y touche : pas de bouton à chercher. */
function Filters({ journal = false }: { journal?: boolean }) {
  const [params, change] = useSearchParams()
  const form = useRef<HTMLFormElement>(null)
  const timer = useRef<number>(undefined)
  const apply = () => {
    window.clearTimeout(timer.current)
    const query = new URLSearchParams(journal ? undefined : { statut: params.get('statut') ?? '' })
    new FormData(form.current!).forEach((v, k) => query.set(k, String(v).trim()))
    ;[...query].forEach(([k, v]) => { if (!v) query.delete(k) })
    change(query, { replace: true })
  }
  useEffect(() => () => window.clearTimeout(timer.current), [])
  useEffect(() => {
    // Un lien ou le bouton « Retour » change l’adresse : les champs suivent, sauf celui qu’on est en train d’écrire.
    for (const field of form.current!.querySelectorAll<HTMLInputElement>('[name]'))
      if (field !== document.activeElement) field.value = params.get(field.name) ?? ''
  }, [params])
  const active = [...params.keys()].some(k => k !== 'page')
  return <form ref={form} className="sheet flow filters" role="search" onSubmit={e => { e.preventDefault(); apply() }}
    onChange={e => {
      window.clearTimeout(timer.current)
      if ((e.target as unknown as HTMLInputElement).type === 'text') timer.current = window.setTimeout(apply, 300)
      else apply()
    }}>
    {journal ? <>
      <label>Action<select name="categorie" defaultValue={params.get('categorie') ?? ''}><option value="">Toutes</option>
        {Object.entries(actions).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
      <label>Dossier<input type="text" name="dossier_id" placeholder="Fournisseur" defaultValue={params.get('dossier_id') ?? ''}/></label>
      <label>Personne<input type="text" name="acteur" placeholder="Adresse" defaultValue={params.get('acteur') ?? ''}/></label>
    </> : <>
      <label>Fournisseur<input type="text" name="fournisseur" placeholder="Nom ou début du nom" autoComplete="off" defaultValue={params.get('fournisseur') ?? ''}/></label>
      <label>Risque<select name="risque" defaultValue={params.get('risque') ?? ''}>
        <option value="">Tous</option>{Object.entries(risks).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
    </>}
    {['debut', 'fin'].map(key => <label key={key}>{key === 'debut' ? 'Du' : 'Au'}
      <input type="date" name={key} defaultValue={params.get(key) ?? ''}/></label>)}
    {active && <button type="button" onClick={() => { (document.activeElement as HTMLElement | null)?.blur(); change({}) }}><X size={16}/>Tout effacer</button>}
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

const severity = ['low', 'medium', 'high', 'critical']
/** Les colonnes que l’on peut trier. Un montant ne se compare qu’à ceux de la même devise. */
const sorts: Record<string, (a: Summary, b: Summary) => number> = {
  'Fournisseur et contrat': (a, b) => a.supplier.localeCompare(b.supplier, 'fr'),
  Création: (a, b) => a.date.localeCompare(b.date),
  Statut: (a, b) => statuses.indexOf(a.status as never) - statuses.indexOf(b.status as never),
  Risque: (a, b) => severity.indexOf(a.risk ?? '') - severity.indexOf(b.risk ?? ''),
  'Montant HT': (a, b) => (a.devise ?? '').localeCompare(b.devise ?? '') || (a.amount ?? -1) - (b.amount ?? -1),
}

function DossierTable({ rows }: { rows: Summary[] }) {
  const glide = useGlide()
  const [sort, setSort] = useState<{ by: string; up: boolean }>()
  const list = useMemo(() => sort ? [...rows].sort((a, b) => sorts[sort.by](a, b) * (sort.up ? 1 : -1)) : rows, [rows, sort])
  if (!rows.length) return <p>Aucun dossier pour ces critères.</p>
  return <table className="cases"><thead><tr>{['Fournisseur et contrat', 'Pièces', 'Création', 'Statut', 'Risque', 'Montant HT', 'Pénalité'].map(t =>
    <th key={t} aria-sort={sort?.by === t ? sort.up ? 'ascending' : 'descending' : undefined}>{sorts[t]
      ? <button type="button" onClick={() => setSort(s => ({ by: t, up: s?.by === t ? !s.up : true }))}>{t}<ChevronDown size={14}/></button> : t}</th>)}</tr></thead><tbody>
    {list.map(row => {
      const petals = summaryPetals(row.types, row.status), preview: Preview = { supplier: row.supplier, contrat: row.contrat, status: row.status, list: petals }
      const open = (e: React.MouseEvent) => {
        if (e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || getSelection()?.toString()) return
        e.preventDefault()
        e.stopPropagation()
        glide('/dossiers/' + row.id, { preview }, (e.currentTarget.closest('tr') as HTMLElement).querySelector<HTMLElement>('.mini'))
      }
      return <tr key={row.id} onClick={open}>
        <td><Link className="case-link" data-own to={'/dossiers/' + row.id} state={{ preview }} onClick={open}><Mini id={row.id} size={42} list={petals}/>
          <span><b>{row.supplier}</b><small title={'Dossier ' + row.id}>{row.contrat ?? 'Sans contrat'}</small></span></Link></td>
        <td>{row.pieces && <Pieces types={row.pieces}/>}</td>
        <td className="once">{date(row.date)}</td>
        <td><StatusBadge status={row.status}/></td>
        <td className="once">{row.risk ? <span className={row.risk}>{risks[row.risk]}</span> : '–'}</td>
        <td className="once">{amount(row, 'symbol')}</td>
        <td className="once">{row.penalty == null ? '–' : (row.penalty / 100).toLocaleString('fr-FR') + ' %'}</td>
      </tr>
    })}
  </tbody></table>
}

/** Où en sont les dossiers : une bande dont chaque part est un statut, et sert de filtre. */
function Shares({ rows, active, choose }: { rows: Summary[]; active: string; choose: (status: string) => void }) {
  return <div className="shares" role="group" aria-label="Filtrer par statut">{statuses.map(s => {
    const count = rows.filter(r => r.status === s).length
    return (count > 0 || active === s) && <button type="button" key={s} data-tone={tones(s)} aria-pressed={active === s} style={{ flexGrow: count }} onClick={() => choose(s)}>
      <b>{count}</b><span>{s.replace(' — ', ', ')}</span></button>
  })}</div>
}

/** Tout le portefeuille en une gravure : un pétale par dossier, déformé et rouge là où il faut regarder. */
function Lead({ rows, urgent }: { rows: Summary[]; urgent: Summary[] }) {
  const navigate = useNavigate()
  const list = useMemo(() => petals(rows.map(r => {
    const count = r.types.reduce((a, b) => a + b, 0), refused = r.status.includes('non justifié')
    return { d: count ? Math.min(2, .6 + .35 * count) : needsAttention(r) ? .5 : 0, h: refused || isRisky(r) ? 1 : needsAttention(r) ? .45 : 0, label: r.supplier }
  })), [rows])
  const direct = rows.length <= 12
  return <section className="lead nuit" style={backdrop(0)} aria-label="Situation générale">
    <div>
      <h2>{urgent.length ? `${urgent.length} dossier${urgent.length > 1 ? 's' : ''} à regarder en premier` : 'Rien ne vous attend'}</h2>
      <p>{urgent.length ? `Sur ${rows.length} dossier${rows.length > 1 ? 's' : ''}. Un écart, un doute de lecture ou un risque élevé demande une personne.`
        : `${rows.length} dossier${rows.length > 1 ? 's' : ''} sans écart à régler.`}</p>
      <Link className="primary" to={urgent.length ? '/dossiers/' + urgent[0].id : '/dossiers'}>{urgent.length ? 'Ouvrir ' + urgent[0].supplier : 'Voir les dossiers'}<ArrowRight size={16}/></Link>
    </div>
    <Gravure id="portefeuille" list={list} strands={14} tags={direct && rows.length > 2} choose={direct ? i => { if (rows[i]) navigate('/dossiers/' + rows[i].id) } : undefined}
      label={`Gravure du portefeuille : ${urgent.length} dossier(s) en relief sur ${rows.length}`}/>
  </section>
}

function Dashboard({ api, create, overview, title }: { api: HttpApi; create: boolean; overview: boolean; title: string }) {
  const [params, setParams] = useSearchParams()
  const [period, setPeriod] = useState('')
  const activeStatus = params.get('statut') ?? ''
  // Le statut se filtre ici : la bande garde ainsi le compte de tous les autres.
  const asked = useMemo(() => { const q = new URLSearchParams(params); q.delete('statut'); return q.toString() }, [params])
  const load = useCallback(() => api.portfolio(Object.fromEntries(new URLSearchParams(asked))), [api, asked])

  function toggleStatus(s: string) {
    const next = new URLSearchParams(params)
    if (activeStatus === s) next.delete('statut')
    else next.set('statut', s)
    setParams(next)
  }

  return <>
    <Head title={title} shot={overview ? undefined : 2}
      text={overview ? 'Ce qui demande votre attention, puis la situation générale.' : 'Recherchez un dossier et ouvrez-le pour voir ses preuves.'}/>
    {!overview && <Filters/>}
    <Remote load={load} keep>{rows => {
      const shown = activeStatus ? rows.filter(r => r.status === activeStatus) : rows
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
        {overview && <Lead rows={rows} urgent={urgent}/>}
        {overview && <dl className="ledger">
          <div data-tone={visible.some(isRisky) ? 'red' : undefined}><dt>Montant à risque, HT</dt><dd>{totals(visible.filter(isRisky))}</dd></div>
          <div><dt>Montant cumulé, HT{period && ', mois choisi'}</dt><dd>{totals(visible)}</dd></div>
          <div><dt>Pénalité maximale par dossier</dt><dd>{(k.penalty / 100).toLocaleString('fr-FR')} %</dd></div>
          <div data-tone={k.uncertain ? 'amber' : undefined}><dt>Valeurs lues à vérifier</dt><dd>{k.uncertain} <small>sur {k.fields}</small></dd></div>
        </dl>}
        {overview && <div className="sheet scroll">
          <div className="line"><h2>À traiter en priorité <small>{urgent.length}</small></h2><Link to="/dossiers">Voir tous les dossiers</Link></div>
          {urgent.length ? <DossierTable rows={urgent.slice(0, 5)}/> : <p>Rien d’urgent : aucun écart ni pièce à vérifier.</p>}
        </div>}
        {!overview && rows.length > 0 && <Shares rows={rows} active={activeStatus} choose={toggleStatus}/>}
        {overview && chartRows.length > 0 && (
          <Suspense fallback={<Waiting label="Chargement des graphiques"/>}>
            <Charts rows={chartRows} period={period} choose={setPeriod}/>
          </Suspense>
        )}
        {!overview && <div className="sheet scroll">
          <h2 aria-live="polite">{shown.length} dossier{shown.length > 1 && 's'}</h2>
          <DossierTable rows={shown}/>
        </div>}
      </>
    }}</Remote>
  </>
}

function Approvals({ api }: { api: HttpApi }) {
  const load = useCallback(() => api.portfolio(), [api])
  return <>
    <Head title="À approuver" shot={4} text="Dossiers à risque élevé, critique ou nécessitant une décision financière."/>
    <Remote load={load}>{rows => {
      const pending = rows.filter(needsAttention)
      return <>
        <dl className="ledger">
          <div><dt>À décider</dt><dd>{pending.length}</dd></div>
          {([['Écarts non justifiés', 'Écart non justifié détecté'], ['Écarts admis par le contrat', 'Écart contractuellement justifié'], ['Conformes', 'Conforme — à approuver']] as const).map(([label, status]) =>
            <div key={status}><dt>{label}</dt><dd>{rows.filter(r => r.status === status).length}</dd></div>)}
        </dl>
        <div className="sheet scroll"><h2>File d’approbation</h2><DossierTable rows={pending}/></div>
      </>
    }}</Remote>
  </>
}

function ContractsView({ api, title }: { api: HttpApi; title: string }) {
  const load = useCallback(() => api.portfolio(), [api])
  return <>
    <Head title={title} shot={3} text="Chaque contrat, ses dossiers et leur dernier statut."/>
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
        <h2>{list.length} contrat{list.length > 1 && 's'} fournisseur</h2>
        {!list.length ? <p>Aucun fournisseur ou contrat enregistré pour le moment.</p> : (
          <table><thead><tr><th>Fournisseur</th><th>Référence contrat</th><th>Dossiers liés</th><th>Dernier statut</th><th>Action</th></tr></thead><tbody>
            {list.map(item => <tr key={item.supplier + item.contrat}>
              <td><b>{item.supplier}</b></td>
              <td>{item.contrat}</td>
              <td>{item.count}</td>
              <td><StatusBadge status={item.status}/></td>
              <td className="links"><Link to={'/dossiers/' + item.latest}>Ouvrir le dossier</Link>{item.contrat !== missing && <Link to={'/assistant?contrat=' + item.contrat}>Interroger le contrat</Link>}</td>
            </tr>)}
          </tbody></table>
        )}
      </div>
    }}</Remote>
  </>
}

const rights: Record<string, string> = {
  'dossiers:lecture': 'consulter', 'dossiers:creation': 'créer un dossier', 'dossiers:traitement': 'ajouter les pièces et lancer un contrôle',
  'dossiers:decision': 'décider', 'utilisateurs:gestion': 'gérer les comptes',
}

function UsersView({ api, currentId }: { api: HttpApi; currentId: string }) {
  const [refresh, setRefresh] = useState(0)
  const { run, busy, notice } = useAction()
  const load = useCallback(() => api.users(), [api, refresh])
  return <>
    <Head title="Utilisateurs et rôles" shot={0} text="Qui prépare, qui approuve, qui administre."/>
    {notice}
    <Remote load={load}>{data => <div className="sheet scroll">
      <h2>{data.total} compte{data.total > 1 && 's'}</h2>
      <table><thead><tr><th>E-mail</th><th>Rôle</th><th>Peut</th><th>Statut</th></tr></thead><tbody>
        {data.items.map(u => <tr key={u.id}>
          <td><b>{u.email}</b>{u.id === currentId && <small>Compte en cours</small>}</td>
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
          <td>{u.permissions.map(p => rights[p] ?? p).join(', ')}</td>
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
  return <><Head title="Nouveau dossier" shot={1} text="Étape 1 sur 2. Vous ajouterez ensuite les quatre PDF : facture, commande, réception et contrat."/>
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
        <label>Adresse de l’approbateur<input name="affectation_id" autoComplete="off"/>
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
  return <><Head title={title} shot={2} text="Chaque action, sa date et la personne qui l’a faite."/><Filters journal/>
    <Remote load={load} keep>{data => <div className="sheet scroll">
      <div className="heading"><h2>{data.total} événements</h2>
        <div className="flow"><button disabled={page <= 1} onClick={() => go(page - 1)}>Précédent</button>
          <button disabled={page * data.page_size >= data.total} onClick={() => go(page + 1)}>Suivant</button></div>
      </div>
      <table><thead><tr><th>Date</th><th>Action</th><th>Dossier</th><th>Personne</th></tr></thead>
        <tbody>{data.items.map(event => <tr key={event.id}><td className="once">{timestamp(event.created_at)}</td><td>{actions[event.action] ?? event.action}</td>
          <td>{event.dossier_id ? <Link to={'/dossiers/' + event.dossier_id} title={event.dossier_id}>{event.fournisseur ?? 'N° ' + event.dossier_id.slice(0, 8)}</Link> : missing}{event.contrat && <small>{event.contrat}</small>}</td>
          <td>{event.personne ?? event.user_id?.slice(0, 8) ?? missing}</td></tr>)}</tbody></table>
    </div>}</Remote></>
}
