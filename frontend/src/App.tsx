import { lazy, Suspense, useEffect, useState } from 'react'
import { Link, NavLink, Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { Activity, BookOpen, Building2, ChevronDown, CircleCheckBig, FileSearch, FolderOpen, History, LayoutDashboard, LockKeyhole, Menu, Monitor, Scale, ShieldCheck, Users, X } from 'lucide-react'
import { api, type Decision, type Portfolio, type Role } from './api'
import Dashboard from './Dashboard'
import Audit, { Clauses, Journal } from './Audit'
import Landing, { Brand } from './Landing'
import Pipeline from './Pipeline'
import './experience.css'
import './controls.css'
import Tools from './Tools'
import { visions, type Command } from './commands'
import type { Proposal } from './Vision'

const Vision = lazy(()=>import('./Vision'))
const Charts = lazy(() => import('./Charts'))
const Story = lazy(() => import('./Story'))
export const menus = {
  Analyste: [
    ['/ensemble', 'Vue d’ensemble', LayoutDashboard], ['/dossiers','Dossiers d’audit',FolderOpen],
    ['/atelier','Atelier d’audit',FileSearch], ['/contrats','Bibliothèque de contrats',BookOpen]
  ],
  Approbateur: [
    ['/finance','Vue finance',LayoutDashboard], ['/approbations','Approbations escaladées',CircleCheckBig],
    ['/atelier','Atelier d’audit',FileSearch], ['/regles','Règles et tolérances',Scale], ['/journal','Journal financier',History]
  ],
  Admin: [
    ['/sante','Santé du pipeline',Activity], ['/utilisateurs','Utilisateurs et rôles',Users],
    ['/fournisseurs','Fournisseurs et contrats',Building2], ['/securite','Journal de sécurité',LockKeyhole]
  ]
} as const

export function Navigation({role, close}: {role: Role, close: () => void}) {
  return <nav aria-label="Menu principal">{menus[role].map(([path,label,Icon]) =>
    <NavLink key={path} to={path} onClick={close}><Icon size={18}/>{label}</NavLink>)}</nav>
}

function Admin({data, path}: {data: Portfolio, path: string}) {
  if(path==='/sante') return <Pipeline/>
  if (path === '/fournisseurs') return <section className="panel"><h2>{data.report.supplier_name}</h2>
    <p>Contrat {data.report.contract_id} · Dossier {data.report.dossier_id}</p><Clauses data={data} readOnly/></section>
  if (path === '/utilisateurs') return <section className="panel"><h2>Accès en mode démo</h2>
    <p>Aucun compte connecté. Chaque rôle donne accès aux vues suivantes.</p>
    {Object.entries(menus).map(([role,items]) => <article key={role}><b>{role}</b><p>{items.map(x=>x[1]).join(' · ')}</p></article>)}</section>
  return <section className="panel"><h2>Aucun événement de sécurité disponible</h2>
    <p>Le mode démo ne collecte aucun événement de connexion.</p></section>
}

export default function App() {
  const {pathname} = useLocation()
  const navigate = useNavigate()
  const [role,setRole] = useState<Role>(() => {
    const saved = sessionStorage.getItem('role')
    return saved === 'Admin' || saved === 'Approbateur' ? saved : 'Analyste'
  })
  function selectRole(next: Role) {
    sessionStorage.setItem('role', next)
    setRole(next)
    setOpen(false)
  }
  const [open,setOpen] = useState(false)
  const [data,setData] = useState<Portfolio>()
  const [log,setLog] = useState<Decision[]>([])
  const [error,setError] = useState('')
  const [proposals,setProposals]=useState<Proposal[]>([])
  const [edits,setEdits]=useState<Record<string,string>>({})
  useEffect(()=>{
    if(open) document.querySelector<HTMLElement>('nav a')?.focus()
  },[open])
  useEffect(() => {
    Promise.all([api.portfolio(),api.journal()]).then(([p,l])=>{setData(p);setLog(l)})
      .catch(e => setError(e instanceof Error ? e.message : 'Données indisponibles'))
  },[])
  const title = pathname==='/' ? 'Jumeau numérique' : pathname==='/digitalisation' ? 'Digitalisation' :
    pathname.startsWith('/vision/')?'Vision':menus[role].find(([path])=>path===pathname)?.[1] ?? 'Atelier d’audit'
  useEffect(()=>{
    const screen=visions.find(([key])=>pathname==='/vision/'+key)
    document.title = (screen?'Vision · '+screen[1]:title) + ' · VeriDoc AI'
    window.scrollTo(0,0)
    document.querySelector('main')?.focus({preventScroll:true})
  },[pathname,title])
  const home = menus[role][0][0]
  const commands:Command[]=[
    ...menus[role].map(([path,name])=>[path,name] as const),
    ['/','Jumeau numérique'],['/digitalisation','Digitalisation · avant / après'],
    ...visions.map(([key,name])=>['/vision/'+key,'Vision · '+name] as const)
  ]
  if(data&&role!=='Admin'){
    const base='/atelier/'+data.report.dossier_id
    commands.push([base+'/preuve','Preuves et clauses'],[base+'/rapport','Rapport et courrier'],[base+'/decision','Décision et journal'],
      ...data.rows.map(r=>['/atelier/'+r.id,r.supplier+' · '+r.id+(r.simulated?' · Données simulées':'')] as const))
  }
  const tools=<Tools list={commands} landing={pathname==='/'}/>
  if(pathname==='/') return data ? <Landing data={data} home={home} role={role}
    tools={tools}
    analyst={()=>{sessionStorage.setItem('role','Analyste');setRole('Analyste')}}/> :
    <main role="status">{error || 'Chargement du dossier…'}</main>
  return <div className={open?'shell open':'shell'} onKeyDown={e=>{
    if(open && e.key==='Escape'){
      setOpen(false)
      document.querySelector<HTMLElement>('.mobile')?.focus()
    }
  }}>
    <a className="skip" href="#contenu">Aller au contenu</a>
    <aside id="navigation">
      <Brand close={()=>setOpen(false)}/>
      <div className="cockpit-signature">Innovation &amp; Digitalisation</div>
      <small>Espace {role.toLowerCase()}</small>
      <Navigation role={role} close={()=>setOpen(false)}/>
      <div className="explore" onClick={()=>setOpen(false)}><Link to="/">Jumeau numérique</Link><Link to="/digitalisation">Digitalisation · avant / après</Link>
        <Link className="vision-link" to="/vision/import">Vision · parcours futurs</Link></div>
      <div className="local"><ShieldCheck/><div>Traitement local<p>Données sur cet appareil</p></div></div>
    </aside>
    <div className="workspace">
      <header><button className="mobile" aria-label="Menu" aria-expanded={open} aria-controls="navigation" onClick={()=>setOpen(!open)}>{open?<X/>:<Menu/>}</button>
        <span className="crumb">Audit fournisseur <span>/</span> <b>{title}</b></span>
        {tools}
        <label className="role"><Monitor size={16}/> Mode démo
          <select value={role} onChange={e=>{
            const next = e.target.value as Role
            selectRole(next)
            if(!pathname.startsWith('/vision/'))navigate(menus[next][0][0])
          }}>{Object.keys(menus).map(r=><option key={r}>{r}</option>)}</select><ChevronDown size={15}/>
        </label>
      </header>
      <main tabIndex={-1} id="contenu" onFocus={()=>setOpen(false)} onClick={()=>setOpen(false)}>
        {error ? <p role="alert">{error}</p> : !data ? <p role="status">Chargement du dossier…</p> :
        <Routes>
          <Route path="/vision/:page" element={<Suspense fallback={<p>Chargement de la maquette…</p>}>
            <Vision data={data} role={role} proposals={proposals} setProposals={setProposals} edits={edits} setEdits={setEdits}/>
          </Suspense>}/>
          <Route path="/digitalisation" element={<Suspense fallback={<p>Chargement du récit…</p>}><Story data={data}/></Suspense>}/>
          {menus[role].map(([path,name])=><Route key={path} path={path} element={
            path==='/atelier' ? <Navigate to={'/atelier/'+data.report.dossier_id} replace/> :
            role==='Admin' ? <><h1>{name}</h1><Admin data={data} path={path}/></> :
            path==='/journal' ? <><h1>{name}</h1><Journal log={log}/></> :
            path==='/contrats'||path==='/regles' ? <><h1>{name}</h1><section className="panel"><h2>{data.report.contract_id} · {data.report.supplier_name}</h2><Clauses data={data}/></section></> :
            <Dashboard key={path} data={data} title={name} path={path} log={log}
              charts={props=><Suspense fallback={<p>Chargement des graphiques…</p>}><Charts {...props}/></Suspense>}/>
          }/>)}
          {role!=='Admin' && <Route path="/atelier/:id/:view?/:finding?" element={<Audit data={data} role={role} log={log} setLog={setLog}
            switchRole={import.meta.env.VITE_API_MODE === 'mock' ? () => selectRole('Approbateur') : undefined}/>}/>}
          <Route path="*" element={<Navigate to={home} replace/>}/>
        </Routes>}
      </main>
    </div>
  </div>
}
