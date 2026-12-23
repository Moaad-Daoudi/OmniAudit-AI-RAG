import { useEffect, useRef, useState } from 'react'
import { ArrowUpRight, Moon, Search, Sun, X } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { matches, type Command } from './commands'

function useTheme() {
  const [choice,setChoice]=useState(()=>localStorage.getItem('veridoc.theme') ?? localStorage.getItem('trivium.theme'))
  const dark=choice==='dark'
  const changeTheme=()=>{
    const next=dark?'light':'dark'
    localStorage.setItem('veridoc.theme',next)
    setChoice(next)
  }
  useEffect(()=>{
    document.documentElement.dataset.theme=dark?'dark':'light'
  },[dark])
  const label=dark?'Activer le thème clair':'Activer le thème sombre'
  return {dark, label, changeTheme}
}

export default function Tools({list}:{list:Command[]}){
  const {dark, label, changeTheme} = useTheme()
  const dialog=useRef<HTMLDialogElement>(null)
  const input=useRef<HTMLInputElement>(null)
  const [query,setQuery]=useState('')
  const [index,setIndex]=useState(0)
  const navigate=useNavigate()
  const results=matches([...list,['theme',label]],query)
  function open(){
    setQuery('');setIndex(0)
    dialog.current?.showModal()
    input.current?.focus()
  }
  function run(path:string){
    dialog.current?.close()
    if(path==='theme')changeTheme()
    else navigate(path)
  }
  useEffect(()=>{
    function shortcut(e:KeyboardEvent){
      if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){
        e.preventDefault()
        if(dialog.current?.open)dialog.current.close()
        else open()
      }
    }
    document.addEventListener('keydown',shortcut)
    return ()=>document.removeEventListener('keydown',shortcut)
  },[])
  useEffect(()=>{if(dialog.current?.open)document.getElementById('cmd-'+index)?.scrollIntoView({block:'nearest'})},[index,query])
  return <div className="tools">
    <button aria-label="Rechercher une commande" aria-keyshortcuts="Control+k Meta+k" onClick={open}><Search size={16}/><span>Rechercher</span><kbd>Ctrl K</kbd></button>
    <button aria-label={label} title={label} onClick={changeTheme}>{dark?<Sun size={18}/>:<Moon size={18}/>}</button>
    <dialog ref={dialog} aria-label="Palette de commandes"
      onKeyDown={e=>{if(e.key==='Escape'){e.preventDefault();e.stopPropagation();dialog.current?.close()}}}
      onClick={e=>{if(e.target===dialog.current)dialog.current.close()}}>
      <div className="palette"><div className="searchline"><Search size={20}/>
        <input ref={input} role="combobox" aria-expanded="true" aria-controls="commands"
          aria-activedescendant={results.length?'cmd-'+index:undefined} aria-label="Rechercher" autoComplete="off"
          placeholder="Rechercher une page, un dossier…" value={query}
          onChange={e=>{setQuery(e.target.value);setIndex(0)}}
          onKeyDown={e=>{
            if(!results.length||e.nativeEvent.isComposing)return
            if(e.key==='Enter'){e.preventDefault();run(results[index][0])}
            if(['ArrowDown','ArrowUp'].includes(e.key)){
              e.preventDefault()
              setIndex((index+(e.key==='ArrowDown'?1:-1)+results.length)%results.length)
            }
          }}/>
        <button aria-label="Fermer" onClick={()=>dialog.current?.close()}><X size={18}/></button>
      </div>
      <ul role="listbox" id="commands" aria-label="Commandes">
        {results.map(([url,name],i)=><li id={'cmd-'+i} key={url} role="option" aria-selected={i===index}
          onMouseDown={e=>e.preventDefault()} onClick={()=>run(url)}>{name}<ArrowUpRight size={16}/></li>)}
      </ul>
      {!results.length&&<p role="status">Aucun résultat. Essayez « dossier » ou « thème ».</p>}
      <small>↑ ↓ pour parcourir, Entrée pour ouvrir, Échap pour fermer</small></div>
    </dialog>
  </div>
}
