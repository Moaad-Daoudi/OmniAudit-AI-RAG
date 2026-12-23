import { useState, type Dispatch, type SetStateAction } from 'react'
import { Link, NavLink, Navigate, useParams, useSearchParams } from 'react-router-dom'
import { ArrowRight, Check, FileText, Files, UploadCloud, X } from 'lucide-react'
import type { Portfolio, Role } from './api'
import type { TextField } from './api/schemas'
import { displayAmount } from './amount'
import { visions } from './commands'
import { Ask, Privacy, Capture, ExportPreview, Roi } from './Scenarios'

export type Proposal={label:string,target:string,status:'À examiner'|'Accepté'|'Refusé'}
type Changes=Record<string,string>
type Props={data:Portfolio,role:Role,proposals:Proposal[],setProposals:Dispatch<SetStateAction<Proposal[]>>,
  edits:Changes,setEdits:Dispatch<SetStateAction<Changes>>,
  /** Écran réel qui a remplacé la maquette, dans la plateforme connectée. */
  built?:Record<string,[path:string,label:string]>}
const documents=['Facture','Bon de commande','Bon de réception','Contrat']
function Import(){
  const [names,setNames]=useState<string[]>([])
  const [error,setError]=useState('')
  const [hover,setHover]=useState(false)
  function add(files:FileList){
    setHover(false)
    const next=Array.from(files,f=>f.name)
    if(next.some(n=>!n.toLowerCase().endsWith('.pdf')))return setError('Sélectionnez uniquement des fichiers PDF.')
    if(next.length+names.length>4)return setError('Un dossier contient quatre PDF au maximum.')
    if(new Set([...names,...next]).size!==names.length+next.length)return setError('Un nom de fichier est déjà présent.')
    setError('');setNames([...names,...next])
  }
  return <div className="scenario">
    <section className="panel"><h2>Réunir les pièces</h2><p>Choisissez les documents dans l’ordre indiqué ou réorganisez-les dans la liste.</p>
      <label className={'dropzone'+(hover?' hovering':'')} onDragOver={e=>{e.preventDefault();setHover(true)}} onDragLeave={()=>setHover(false)}
        onDrop={e=>{e.preventDefault();add(e.dataTransfer.files)}}>
        <UploadCloud size={40}/><b>Déposez les PDF ici</b><span>ou parcourir les fichiers</span>
        <input className="sr-only" type="file" accept=".pdf,application/pdf" multiple onChange={e=>{
          if(e.target.files)add(e.target.files)
          e.target.value=''
        }}/>
      </label>
      <div className="actions"><button className="primary" onClick={()=>{setNames(documents.map(x=>x+'.pdf'));setError('')}}>Charger les quatre exemples</button>
        <button onClick={()=>{setNames([]);setError('')}}>Effacer</button></div>
      {error&&<p role="alert">{error}</p>}
      <p>Seuls les noms sont affichés. Aucun contenu lu ou envoyé.</p>
    </section>
    <section className="panel"><div className="line"><h2>Contenu du dossier</h2><b role="status">{names.length} / 4</b></div>
      {documents.map((d,i)=><div className="file-row" key={d}><FileText size={21}/><div><b>{d}</b><p>{names[i]||'En attente'}</p></div>
        {names[i]&&<div className="actions">
          {i>0&&<button aria-label={'Monter '+names[i]} onClick={()=>{
            const copy=[...names]
            copy.splice(i-1,0,...copy.splice(i,1));setNames(copy)
          }}>↑</button>}
          <button aria-label={'Retirer '+names[i]} onClick={()=>{setNames(names.filter((_,j)=>i!==j));setError('')}}><X size={16}/></button></div>}
      </div>)}
      <Link to="/vision/revue">Revoir les pièces de démonstration →</Link>
    </section>
  </div>
}

function reviewFields(data:Portfolio){
  const {invoice:inv,purchase_order:po,goods_received_note:gr}=data.docs
  const docs:[string,TextField,TextField][]=[
    ['invoice',inv.document.invoice_number,inv.document.invoice_date],
    ['purchase_order',po.document.po_number,po.document.po_date],
    ['goods_received_note',gr.document.grn_number,gr.document.receipt_date]
  ]
  return docs.map(([key,number,date],i)=>{
    const doc=data.docs[key as keyof Portfolio['docs']]
    const fields:[string,TextField][]=[['Numéro',number],['Date',date],['Fournisseur',doc.document.supplier.name]]
    for(const l of doc.document.lines){
      fields.push(['Quantité · '+l.reference.value,'quantity' in l?l.quantity:l.quantity_received])
      if('unit_price' in l)fields.push(['Prix unitaire · '+l.reference.value,l.unit_price])
    }
    return {key,doc,label:documents[i],fields:fields.filter(([,field])=>field.evidence?.bbox)}
  })
}

function Review({data,edits,setEdits,setProposals}:Props){
  const [params,setParams]=useSearchParams()
  const pages=reviewFields(data)
  const {key,doc,fields,label}=pages.find(p=>p.key===params.get('piece'))??pages[0]
  const [index,select]=useState(0)
  const [draft,update]=useState(edits)
  const [message,tell]=useState('')
  const current=fields[index]??fields[0]
  const proof=current[1].evidence!
  const page=doc.pages[proof.page-1]
  const [x,y,r,b]=proof.bbox!
  const left=x/page.width*100,top=y/page.height*100
  function save(){
    const items:Proposal[]=[]
    for(const p of pages)for(const [title,field] of p.fields){
      const id=p.key+title
      if(draft[id]!==undefined&&draft[id]!== (edits[id]??field.value)){
        if(!draft[id].trim()){tell('Renseignez le champ « '+title+' » de la pièce '+p.label+'.');return}
        items.push({label:p.label+' · '+title,target:'Libellé à préciser',status:'À examiner'})
      }
    }
    setEdits(draft)
    setProposals(prev=>[...prev,...items])
    tell(items.length?'Revue enregistrée pour cette session. Suggestions à examiner dans Apprentissage.':'Aucune modification à enregistrer.')
  }
  return <>
    <div className="choices">{pages.map(p=><button key={p.key} aria-pressed={key===p.key} onClick={()=>{select(0);setParams({piece:p.key},{replace:true})}}>{p.label}</button>)}</div>
    <div className="scenario review-grid">
      <section className="panel"><h2>{fields[0][1].value} · page {page.number}</h2>
        <details className="coordinates"><summary>Zone surlignée sur la page {page.number}</summary>
          <code>{doc.document_id} · zone en points [{proof.bbox!.join(', ')}]</code>
        </details><p>{current[0]} · Valeur source {current[0].startsWith('Prix unitaire') && current[1].value ? displayAmount(current[1].value) : current[1].value}</p>
        <div className="paper" tabIndex={0} role="region" aria-label="Aperçu de la pièce" ref={el=>{
          if(el){el.scrollTop=el.scrollHeight*top/100-el.clientHeight*.4;el.scrollLeft=el.scrollWidth*left/100-el.clientWidth*.5}
        }}>
          <div style={{width:'100%',aspectRatio:page.width/page.height}}>
            <img src={`/evidence/${key}-${page.number}.png`} alt={label+' · '+current[0]}/>
            <mark key={key+index} style={{left:left+'%',top:top+'%',width:(r-x)/page.width*100+'%',height:(b-y)/page.height*100+'%'}}/>
          </div>
        </div>
      </section>
      <section className="panel"><h2>Vérifier les champs</h2>
        <p>Choisissez un champ pour localiser la valeur d’origine. Le rapport reste inchangé.</p>
        <div className="fields">{fields.map(([name,field],i)=>{
          const id=key+name
          return <label key={id}>{name}<input value={draft[id]??field.value??''} onFocus={()=>select(i)}
            onChange={e=>{update({...draft,[id]:e.target.value});tell('')}} maxLength={100}/></label>
        })}</div>
        <div className="actions"><button className="primary" onClick={save}>Valider dans la session</button><Link to="/vision/apprentissage">Apprentissage →</Link></div>
        <p role="status">{message}</p>
      </section>
    </div>
  </>
}

function Learning({role,proposals,setProposals}:Props){
  return <div className="scenario">
    <form className="panel" onSubmit={e=>{
      e.preventDefault()
      const form=new FormData(e.currentTarget)
      setProposals(prev=>[...prev,{label:String(form.get('label')).trim(),target:String(form.get('target')),status:'À examiner'}])
      e.currentTarget.reset()
    }}>
      <h2>Proposer une correspondance</h2><p>Les corrections de la revue apparaissent dans la file. Précisez le libellé à reconnaître sur une prochaine facture.</p>
      <label>Libellé du fournisseur<input name="label" required pattern=".*\S.*" maxLength={70} placeholder="Réf. pièce fournisseur"/></label>
      <label>Champ attendu<select name="target">{['Numéro de facture','Date de facture','Commande','Quantité','Prix unitaire'].map(t=><option key={t}>{t}</option>)}</select></label>
      <button className="primary">Proposer le libellé</button>
    </form>
    <section className="panel"><h2>Validation par l’Admin</h2><p>Les propositions restent en mémoire. Aucune règle d’extraction ne change.</p>
      {role!=='Admin'&&<p>Pour arbitrer, choisissez Admin en mode démo.</p>}
      <div aria-live="polite">{!proposals.length&&<p>Aucune proposition pour le moment.</p>}
      {proposals.map((p,i)=><article key={i}><b>{p.label}</b><p>{p.target}</p>
        {p.status==='À examiner'&&role==='Admin'?<div className="actions">
          {(['Accepté','Refusé'] as const).map((status,j)=><button key={status} onClick={()=>setProposals(prev=>prev.map((item,k)=>i===k?{...item,status}:item))}>
            {j?<X size={16}/>:<Check size={16}/>}{j?'Refuser':'Accepter'}</button>)}
        </div>:<span className="badge blue">{p.status}</span>}
      </article>)}</div>
    </section>
  </div>
}

export default function Vision(props:Props){
  const {page}=useParams()
  const i=visions.findIndex(v=>v[0]===page)
  if(i<0)return <Navigate to="/vision/import" replace/>
  const screens=[<Import/>,<Review {...props}/>,<Ask data={props.data}/>,<Privacy/>,<Learning {...props}/>,
    <Capture data={props.data}/>,<ExportPreview data={props.data}/>,<Roi/>]
  return <div className="vision">
    <div className="ribbon"><Files size={18}/>{props.built?.[page!]
      ?<>Ancienne maquette. Cet écran existe maintenant : <Link to={props.built[page!][0]}>{props.built[page!][1]}</Link></>
      :'VISION — non implémenté'}</div>
    <div className="vision-tabs" role="navigation" aria-label="Écrans Vision">{visions.map(([key,title,label])=>
      <NavLink key={key} to={'/vision/'+key} title={title}>{label}</NavLink>)}</div>
    <div className="line"><h1>{visions[i][1]}</h1>
      {i<visions.length-1&&<Link to={'/vision/'+visions[i+1][0]}>{visions[i+1][2]} <ArrowRight size={15}/></Link>}</div>
    {screens[i]}
  </div>
}
