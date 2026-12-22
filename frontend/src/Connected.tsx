import { Component, lazy, Suspense, useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { Link, Navigate, NavLink, Route, Routes, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import {
  Activity, ArrowRight, BookOpen, Building2, ChevronRight, CircleCheckBig,
  FileSearch, FolderOpen, FolderPlus, History, LayoutDashboard, LockKeyhole,
  Scale, ShieldCheck, Users,
} from 'lucide-react'
import { api as demoApi, type Portfolio, type Role, type Row } from './api'
import { HttpApi, type Account, type Summary } from './api/http'
import { date, metrics, money, risks } from './model'
import { amount, missing, Remote, timestamp, useAction } from './remote'
import { visions, type Command } from './commands'
import Tools from './Tools'
import Landing from './Landing'
import Pipeline from './Pipeline'
import Case from './Case'
import type { Proposal } from './Vision'
import './experience.css'
import './controls.css'
import './connected.css'

const Story = lazy(() => import('./Story'))
const Vision = lazy(() => import('./Vision'))
const Charts = lazy(() => import('./Charts'))

const statuses = [
  'À traiter',
  'À vérifier',
  'Conforme — à approuver',
  'Écart contractuellement justifié',
  'Écart non justifié détecté',
  'Erreur de traitement',
] as const

const roleMenus: Record<Account['role'], readonly (readonly [string, string, typeof LayoutDashboard])[]> = {
  analyste: [
    ['/cockpit', 'Vue d’ensemble', LayoutDashboard],
    ['/dossiers', 'Dossiers d’audit', FolderOpen],
    ['/atelier', 'Atelier d’audit', FileSearch],
    ['/nouveau', 'Nouveau dossier', FolderPlus],
    ['/contrats', 'Bibliothèque de contrats', BookOpen],
  ],
  approbateur: [
    ['/cockpit', 'Vue finance', LayoutDashboard],
    ['/approbations', 'Approbations escaladées', CircleCheckBig],
    ['/atelier', 'Atelier d’audit', FileSearch],
    ['/regles', 'Règles et tolérances', Scale],
    ['/journal', 'Journal financier', History],
  ],
  admin: [
    ['/sante', 'Santé du pipeline', Activity],
    ['/utilisateurs', 'Utilisateurs et rôles', Users],
    ['/fournisseurs', 'Fournisseurs et contrats', Building2],
    ['/journal', 'Journal de sécurité', LockKeyhole],
    ['/cockpit', 'Vue d’ensemble', LayoutDashboard],
    ['/nouveau', 'Nouveau dossier', FolderPlus],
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

class Boundary extends Component<{ children: ReactNode }> {
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  render() {
    return this.state.failed
      ? <main><h1>Affichage impossible</h1><a href="/cockpit">Revenir au cockpit</a></main>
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
      const target = roleMenus[next][0][0]
      navigate(target, { replace: true })
    }
  }

  const displayRole: Role = role === 'admin' ? 'Admin' : role === 'approbateur' ? 'Approbateur' : 'Analyste'
  const items = roleMenus[role]

  const commands: Command[] = useMemo(() => [
    ...items.map(([path, label]) => [path, label] as const),
    ['/', 'Jumeau numérique'],
    ['/digitalisation', 'Digitalisation · avant / après'],
    ...visions.map(([key, name]) => ['/vision/' + key, 'Vision · ' + name] as const),
  ], [items])

  const pageTitle = pathname === '/'
    ? 'Jumeau numérique'
    : pathname === '/digitalisation'
      ? 'Digitalisation'
      : pathname.startsWith('/vision/')
        ? 'Vision'
        : pathname.startsWith('/dossiers/') || pathname.startsWith('/atelier')
          ? 'Atelier d’audit'
          : items.find(([p]) => p === pathname)?.[1] ?? 'Vue d’ensemble'

  useEffect(() => {
    document.title = pageTitle + ' · OmniAudit AI'
  }, [pageTitle])

  if (pathname === '/') {
    return landingData ? (
      <Landing
        data={landingData}
        home="/cockpit"
        role={displayRole}
        analyst={() => { sessionStorage.setItem('connected_role', 'analyste'); setRole('analyste') }}
        tools={<Tools list={commands} landing />}
      />
    ) : <main role="status">Chargement…</main>
  }

  const create = account?.permissions.includes('dossiers:creation')

  return <Boundary><div className="connected">
    {!account ? (
      <main className="signin"><div className="sheet stack">
        <div className="brand"><ShieldCheck/>OmniAudit <span>AI</span></div>
        {error ? <>
          <p role="alert">{error}</p>
          <button className="primary" onClick={() => setAttempt(a => a + 1)}>Réessayer</button>
        </> : <p role="status">Chargement de la plateforme locale…</p>}
      </div></main>
    ) : <>
      <aside>
        <Link to="/" className="brand" style={{ textDecoration: 'none', color: 'inherit' }}><ShieldCheck/>OmniAudit <span>AI</span></Link>
        <div className="cockpit-signature">Innovation &amp; Digitalisation</div>
        <small>Espace {account.role}</small>
        <nav>
          {items.map(([path, label, Icon]) => (
            <NavLink key={path} to={path} end={path === '/cockpit' || path === '/dossiers'}><Icon size={18}/>{label}</NavLink>
          ))}
        </nav>
        <div className="explore">
          <Link to="/">Jumeau numérique</Link>
          <Link to="/digitalisation">Digitalisation · avant / après</Link>
          <Link className="vision-link" to="/vision/import">Vision · parcours futurs</Link>
        </div>
        <div className="local"><ShieldCheck/>Connecté à la plateforme locale</div>
      </aside>
      <div className="workspace">
        <header>
          <span className="crumb">Audit fournisseur <span>/</span> <b>{pageTitle}</b></span>
          <Tools list={commands} landing={false}/>
          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
            <small>{account.email}</small>
            <select value={role} onChange={e => changeRole(e.target.value as Account['role'])}>
              <option value="analyste">Analyste</option>
              <option value="approbateur">Approbateur</option>
              <option value="admin">Admin</option>
            </select>
          </label>
        </header>
        <main><Suspense fallback={<p role="status">Chargement…</p>}><Routes>
          <Route path="/cockpit" element={<Dashboard key={role} api={api} create={!!create} overview title={role === 'approbateur' ? 'Vue finance' : 'Vue d’ensemble'}/>}/>
          <Route path="/dossiers" element={<Dashboard key={role + '-d'} api={api} create={!!create} overview={false} title="Dossiers d’audit"/>}/>
          <Route path="/atelier" element={<AtelierRedirect key={role} api={api}/>}/>
          <Route path="/atelier/:id" element={<Case key={role + '-a'} api={api} account={account}/>}/>
          <Route path="/approbations" element={<Approvals key={role} api={api}/>}/>
          <Route path="/contrats" element={<ContractsView key={role} api={api} title="Bibliothèque de contrats"/>}/>
          <Route path="/fournisseurs" element={<ContractsView key={role + '-f'} api={api} title="Fournisseurs et contrats"/>}/>
          <Route path="/regles" element={<RulesView/>}/>
          <Route path="/sante" element={<Pipeline/>}/>
          <Route path="/utilisateurs" element={<UsersView api={api} currentId={account.id}/>}/>
          {create && <Route path="/nouveau" element={<NewCase api={api}/>}/>}
          <Route path="/dossiers/:id" element={<Case key={role} api={api} account={account}/>}/>
          <Route path="/journal" element={<Journal key={role} api={api} title={role === 'admin' ? 'Journal de sécurité' : 'Journal financier'}/>}/>
          <Route path="/digitalisation" element={landingData ? <Story data={landingData}/> : <p role="status">Chargement…</p>}/>
          <Route path="/vision/:page" element={landingData ? <Vision data={landingData} role={displayRole} proposals={proposals} setProposals={setProposals} edits={edits} setEdits={setEdits}/> : <p role="status">Chargement…</p>}/>
          <Route path="*" element={<Navigate to="/cockpit" replace/>}/>
        </Routes></Suspense></main>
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
      <label>Statut<select name="statut" defaultValue={params.get('statut') ?? ''}>
        <option value="">Tous</option>{statuses.map(s => <option key={s}>{s}</option>)}</select></label>
      <label>Risque<select name="risque" defaultValue={params.get('risque') ?? ''}>
        <option value="">Tous</option>{Object.entries(risks).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
    </>}
    {['debut', 'fin'].map(key => <label key={key}>{key === 'debut' ? 'Du' : 'Au'}
      <input type="date" name={key} defaultValue={params.get(key) ?? ''}/></label>)}
    <button className="primary">Filtrer</button><button type="button" onClick={() => change({})}>Effacer</button>
  </form>
}

function DossierTable({ rows }: { rows: Summary[] }) {
  if (!rows.length) return <p>Aucun dossier pour ces critères.</p>
  return <table><thead><tr>{['Fournisseur et dossier', 'Contrat', 'Création', 'Statut', 'Risque', 'Montant HT', 'Pénalité max.', 'Accès'].map(t =>
    <th key={t}>{t}</th>)}</tr></thead><tbody>
    {rows.map(row => <tr key={row.id}>
      <td><Link to={'/dossiers/' + row.id}><b>{row.supplier}</b><br/><small>{row.id}</small></Link></td>
      <td><code>{row.contrat ?? missing}</code></td>
      <td>{date(row.date)}</td>
      <td><StatusBadge status={row.status}/></td>
      <td>{row.risk ? <span className={row.risk}>{risks[row.risk]}</span> : missing}</td>
      <td>{amount(row, 'symbol')}</td>
      <td>{row.penalty == null ? missing : (row.penalty / 100).toLocaleString('fr-FR') + ' %'}</td>
      <td><Link aria-label={'Ouvrir ' + row.id} to={'/dossiers/' + row.id}><ChevronRight size={18}/></Link></td>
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
        <p>Suivi en temps réel des contrôles sur les factures fournisseurs (plateforme locale).</p>
      </div>
      <div className="flow">
        <Link className="primary" to="/atelier">Ouvrir l’atelier <ArrowRight size={16}/></Link>
        {create && <Link className="primary" to="/nouveau">Nouveau dossier</Link>}
      </div>
    </div>
    <Filters/>
    <Remote load={load}>{rows => {
      const chartRows = toChartRows(period ? rows.filter(r => r.date.startsWith(period)) : rows)
      const k = metrics(chartRows)
      return <>
        {overview && (
          <section className="panel stats indicators" aria-label="Indicateurs clés">
            <div><span>Dossiers</span><strong style={{ whiteSpace: 'nowrap', fontSize: 'clamp(1.25rem, 1.7vw, 1.75rem)' }}>{rows.length}</strong><small>Données réelles PostgreSQL</small></div>
            <div><span>Montant cumulé HT</span><strong style={{ whiteSpace: 'nowrap', fontSize: 'clamp(1.25rem, 1.7vw, 1.75rem)' }}>{money(k.amount)}</strong><small>Dossiers filtrés</small></div>
            <div><span>Montant à risque</span><strong className="danger" style={{ whiteSpace: 'nowrap', fontSize: 'clamp(1.25rem, 1.7vw, 1.75rem)', color: '#991B1B' }}>{money(k.risk)}</strong><small>Risque élevé ou critique</small></div>
            <div><span>Pénalité maximale</span><strong style={{ whiteSpace: 'nowrap', fontSize: 'clamp(1.25rem, 1.7vw, 1.75rem)' }}>{(k.penalty / 100).toLocaleString('fr-FR')} %</strong><small>Taux par dossier</small></div>
            <div><span>Champs incertains</span><strong style={{ whiteSpace: 'nowrap', fontSize: 'clamp(1.25rem, 1.7vw, 1.75rem)' }}>{k.uncertain}</strong><small>Sur {k.fields} champs OCR</small></div>
          </section>
        )}
        <div className="statuses">
          {statuses.map(s => (
            <button key={s} aria-pressed={activeStatus === s} onClick={() => toggleStatus(s)}>
              <b>{rows.filter(r => r.status === s).length}</b> {s}
            </button>
          ))}
        </div>
        {overview && chartRows.length > 0 && (
          <Suspense fallback={<p role="status">Chargement des graphiques…</p>}>
            <Charts rows={chartRows} period={period} choose={setPeriod}/>
          </Suspense>
        )}
        <div className="sheet scroll">
          <h2>Dossiers d’audit <small>({rows.length})</small></h2>
          <DossierTable rows={rows}/>
        </div>
      </>
    }}</Remote>
  </>
}

function Approvals({ api }: { api: HttpApi }) {
  const load = useCallback(() => api.portfolio(), [api])
  return <>
    <div className="heading">
      <div>
        <h1>Approbations escaladées</h1>
        <p>Dossiers à risque élevé, critique ou nécessitant une décision financière.</p>
      </div>
      <Link className="primary" to="/atelier">Ouvrir l’atelier <ArrowRight size={16}/></Link>
    </div>
    <Remote load={load}>{rows => {
      const pending = rows.filter(r =>
        r.risk === 'high' || r.risk === 'critical' || r.status === 'Écart non justifié détecté' || r.status === 'À vérifier',
      )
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
              <td><Link to={'/dossiers/' + item.latest}>Ouvrir le dossier</Link></td>
            </tr>)}
          </tbody></table>
        )}
      </div>
    }}</Remote>
  </>
}

function RulesView() {
  return <>
    <div className="heading"><h1>Règles et tolérances</h1></div>
    <div className="sheet scroll">
      <h2>Paramètres de contrôle déterministe (Python Decimal)</h2>
      <table><thead><tr><th>Règle</th><th>Seuil actif</th><th>Application</th></tr></thead><tbody>
        <tr><td>Tolérance d’écart de prix unitaire</td><td><b>± 3,00 %</b> (Clause 4.2 par défaut)</td><td>Agent A2 + vérification contractuelle A3</td></tr>
        <tr><td>Tolérance de quantité reçue (GRN)</td><td><b>0 unité surfacturée</b> (facturé ≤ reçu)</td><td>Agent A2 (3-way matching)</td></tr>
        <tr><td>Tolérance arithmétique (HT / TVA / TTC)</td><td><b>0,02 EUR / MAD</b></td><td>Agent A2 (calcul exact Decimal)</td></tr>
        <tr><td>Détection de doublon de facture</td><td><b>Blocage critique immédiat</b></td><td>Agent A2 (risque critical)</td></tr>
        <tr><td>Validation humaine obligatoire (HITL)</td><td><b>Toujours activée</b> (<code>true</code>)</td><td>Invariant global — aucune approbation autonome</td></tr>
      </tbody></table>
    </div>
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
  return <><h1>Nouveau dossier</h1>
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
      <label>Fournisseur<input name="fournisseur" maxLength={200} required/></label>
      <label>Référence du contrat<input name="contrat" pattern="[A-Za-z0-9_\-]{1,64}" required/></label>
      <label>Identifiant de l’approbateur<input name="affectation_id" placeholder="Facultatif si un seul approbateur actif"/></label>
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
