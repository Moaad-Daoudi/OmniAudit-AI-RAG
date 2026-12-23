// Vérification locale du build dans un profil Chrome isolé.
import { spawn } from 'node:child_process'
import { writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { setTimeout as wait } from 'node:timers/promises'
import { preview } from 'vite'
import assert from 'node:assert/strict'

const server = await preview({preview:{host:'127.0.0.1',port:4173,strictPort:true}})
const origin = 'http://127.0.0.1:4173'
const browser = spawn(process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  ['--headless=new','--disable-background-networking','--no-first-run','--no-default-browser-check',
   '--user-data-dir='+resolve('.browser-phase1'),'--remote-debugging-pipe','about:blank'],
  {stdio:['ignore','ignore','ignore','pipe','pipe'],windowsHide:true})
let serial=0, buffer='', sessionId
const pending=new Map(), errors=[], external=[], visits=[], checks=[], contrast=[]
let requests=0
function send(method,params={}) {
  const id=++serial
  return new Promise((accept,reject)=>{
    const timeout=setTimeout(()=>reject(Error('Délai dépassé '+method)),12000)
    pending.set(id,msg=>{
      clearTimeout(timeout)
      if(msg.error) reject(Error(msg.error.message))
      else accept(msg.result)
    })
    browser.stdio[3].write(JSON.stringify({id,method,params,sessionId})+'\0')
  })
}
browser.stdio[4].setEncoding('utf8').on('data',chunk=>{
  buffer+=chunk
  while(buffer.includes('\0')){
    const end=buffer.indexOf('\0')
    const m=JSON.parse(buffer.slice(0,end))
    buffer=buffer.slice(end+1)
    if(m.id){pending.get(m.id)?.(m);pending.delete(m.id);continue}
    const p=m.params
    if(m.method==='Network.requestWillBeSent'||m.method==='Network.webSocketCreated'){
      const url=new URL(p.request?.url??p.url)
      requests++
      if(!['data:','blob:'].includes(url.protocol)&&url.origin!==origin)external.push(url.origin)
    }
    if(m.method==='Runtime.exceptionThrown')errors.push(p.exceptionDetails.exception?.description??p.exceptionDetails.text)
    if(m.method==='Runtime.consoleAPICalled'&&['error','warning'].includes(p.type))errors.push(p.args.map(x=>x.value).join(' '))
    if(m.method==='Log.entryAdded'&&p.entry.level==='error')errors.push(p.entry.text)
    if(m.method==='Network.responseReceived'&&p.response.status>=400)errors.push(p.response.status)
  }
})
async function evaluate(expression){
  const r=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true})
  if(r.exceptionDetails)throw Error(r.exceptionDetails.exception.description)
  return r.result.value
}
async function size(width,height){
  await send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false})
}
async function capture(name){
  if(!name.startsWith('p3-')){await wait(650);return}
  await evaluate('document.fonts.ready.then(()=>true)')
  await wait(650)
  const shot=await send('Page.captureScreenshot',{format:'png'})
  await writeFile('docs/captures/'+name+'.png',Buffer.from(shot.data,'base64'))
}
// Échantillon des textes sur fond uni opaque. Exclut images, dégradés et couleurs translucides.
function solidText(){
  function luminance(color){
    const rgb=color.match(/^rgb\((\d+), (\d+), (\d+)\)$/)
    if(!rgb)return null
    const [r,g,b]=rgb.slice(1).map(x=>Number(x)/255).map(c=>c<=.04045?c/12.92:((c+.055)/1.055)**2.4)
    return .2126*r+.7152*g+.0722*b
  }
  let count=0,min=22
  const failures=[]
  for(const el of document.querySelectorAll('body *')){
    if(!el.offsetWidth||!el.offsetHeight||el.closest('svg,.sr-only')||
      ![...el.childNodes].some(n=>n.nodeType===3&&n.textContent.trim()))continue
    const style=getComputedStyle(el)
    let parent=el,bg
    while(parent){
      const s=getComputedStyle(parent)
      if(s.backgroundImage!=='none')break
      if(s.backgroundColor!=='rgba(0, 0, 0, 0)'){bg=s.backgroundColor;break}
      parent=parent.parentElement
    }
    if(!bg)continue
    const a=luminance(style.color),b=luminance(bg)
    if(a===null||b===null)continue
    const ratio=(Math.max(a,b)+.05)/(Math.min(a,b)+.05)
    count++
    min=Math.min(min,ratio)
    if(ratio<(parseFloat(style.fontSize)>=(Number(style.fontWeight)>=700?18.67:24)?3:4.5))
      failures.push([el.tagName,el.className,style.color,bg])
  }
  return {path:location.pathname,theme:document.documentElement.dataset.theme,count,min,failures}
}
async function visit(path,role='Analyste',shot){
  await send('Page.addScriptToEvaluateOnNewDocument',{source:`sessionStorage.setItem('role',${JSON.stringify(role)})`})
  await send('Page.navigate',{url:origin+path})
  await wait(240)
  for(let i=0;i<50;i++){
    if(await evaluate('!!document.querySelector("main h1") && document.readyState==="complete"'))break
    await wait(100)
  }
  const state=await evaluate(`[location.pathname,document.querySelector("main h1")?.innerText,document.querySelector('.role select')?.value??sessionStorage.getItem('role'),document.documentElement.scrollWidth<=innerWidth,Array.from(document.images).every(i=>i.naturalWidth>0)]`)
  assert.ok(state[1]&&state[2]===role&&state[3]&&state[4],JSON.stringify({path,state}))
  assert.equal(state[0],path==='/atelier'?base:path)
  visits.push([role,path,state[1]])
  if(shot)await capture(shot)
  contrast.push(await evaluate('('+solidText.toString()+')()'))
}
const base='/atelier/PO-2026-0081'
const screens=['import','revue','contrat','confidentialite','apprentissage','mobile','erp','roi']
async function click(selector){
  await evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`)
  await wait(150)
}
async function key(key,modifiers=0){
  await send('Input.dispatchKeyEvent',{type:'keyDown',key,modifiers})
  await send('Input.dispatchKeyEvent',{type:'keyUp',key,modifiers})
  await wait(100)
}
async function vision(){
  for(const screen of screens){
    await visit('/vision/'+screen)
    assert.equal(await evaluate('document.querySelector(".ribbon").innerText.trim()'),'VISION — non implémenté')
    if(screen==='import'){
      await evaluate(`(()=>{
        const transfer=new DataTransfer()
        for(const name of ['Facture','Commande','Réception','Contrat'])
          transfer.items.add(new File([],name+'.pdf',{type:'application/pdf'}))
        document.querySelector('.dropzone').dispatchEvent(new DragEvent('drop',{bubbles:true,dataTransfer:transfer}))
      })()`)
      await wait(120)
      assert.equal(await evaluate('document.querySelector(".vision [role=status]").innerText'),'4 / 4')
    }
    if(screen==='revue'){
      await evaluate('document.querySelectorAll(".fields input")[5].focus()')
      await wait(180)
      assert.ok(await evaluate('document.querySelector(".review-grid mark").offsetWidth>0'))
    }
    if(screen==='contrat'){
      await click('.ask .choices button:last-child')
      assert.equal(await evaluate('document.querySelectorAll(".ask blockquote").length'),2)
    }
    if(screen==='confidentialite'){
      await click('.mask input')
      assert.ok(await evaluate('document.querySelector(".mask code").textContent.includes("Exemple")'))
    }
    if(screen==='apprentissage'){
      await evaluate('document.querySelector(".vision form input").focus()')
      await send('Input.insertText',{text:'Réf. pièce fournisseur'})
      await click('.vision form button')
      assert.ok(await evaluate('document.querySelector(".vision article").innerText.includes("À examiner")'))
    }
    if(screen==='mobile')await click('.phone button')
    if(screen==='erp')await click('.vision .primary')
    if(screen==='roi'){
      for(const [i,text] of ['100','5','30','1200','300'].entries()){
        await evaluate(`document.querySelectorAll(".hypothesis input")[${i}].focus()`)
        await send('Input.insertText',{text})
      }
      await wait(100)
      assert.equal(await evaluate('document.querySelector(".projection strong").innerText'),'100 %')
    }
    await capture('p3-'+screen)
  }
  await key('k',2)
  assert.ok(await evaluate('document.querySelector("dialog").open'))
  await send('Input.insertText',{text:'vision'})
  await key('ArrowDown')
  await capture('p3-commandes')
  await key('Enter')
  await wait(320)
  assert.equal(await evaluate('location.pathname'),'/vision/revue')
  await evaluate('document.querySelector(".fields input").focus()')
  await send('Input.insertText',{text:'A'})
  await click('.review-grid .primary')
  await click('.review-grid a')
  assert.ok(await evaluate('document.querySelector(".vision article").innerText.includes("Facture · Numéro")'))
  await evaluate('document.querySelector(".vision form input").focus()')
  await send('Input.insertText',{text:'Référence facture'})
  await click('.vision form button')
  assert.equal(await evaluate('document.querySelectorAll(".vision article").length'),2)
  await evaluate('document.querySelector(".role select").value="Admin";document.querySelector(".role select").dispatchEvent(new Event("change",{bubbles:true}))')
  await wait(160)
  await click('.vision article button')
  assert.ok(await evaluate('document.querySelector(".vision article").innerText.includes("Accepté")'))
  await click('.tools>button:nth-child(2)')
  await visit('/ensemble','Analyste','p3-sombre')
  assert.equal(await evaluate('document.documentElement.dataset.theme'),'dark')
  await evaluate('document.querySelector(".skip").focus()')
  assert.ok(await evaluate('document.activeElement.matches(".skip") && document.activeElement.getBoundingClientRect().top>=0'))
  for(const screen of screens)await visit('/vision/'+screen,'Analyste',screen==='contrat'?'p3-contrat-sombre':undefined)
  await visit(base+'/preuve/1')
  await visit('/sante','Admin')
  await visit('/digitalisation')
  await key('k',2)
  await key('Escape')
  assert.ok(await evaluate('!document.querySelector("dialog").open'))
  await click('.tools>button:nth-child(2)')
  assert.equal(await evaluate('document.documentElement.dataset.theme'),'light')
  await visit('/','Analyste','p3-accueil-clair')
  assert.equal(await evaluate('document.documentElement.dataset.theme'),'light')
  await evaluate('localStorage.removeItem("omniaudit.theme")')
  checks.push('Huit maquettes, dépôt, revue vers Admin, clauses, estimation, clavier, thème persistant')
}
try {
  const {targetId}=await send('Target.createTarget',{url:'about:blank'})
  sessionId=(await send('Target.attachToTarget',{targetId,flatten:true})).sessionId
  for(const name of ['Page','Runtime','Network','Log'])await send(name+'.enable')
  await send('Network.clearBrowserCache')
  await send('Storage.clearDataForOrigin',{origin,storageTypes:'all'})
  await size(1440,960)
  await vision()
  await visit('/')
  const drawn=()=>evaluate('!!document.querySelector(".liasse-canvas canvas")&&document.querySelectorAll(".tags .tag").length===3')
  for(let n=0;n<60 && !await drawn();n++)await wait(120)
  assert.ok(await drawn(),'Scène 3D indisponible')
  await wait(900)
  await capture('p2-accueil')
  for(const step of [1,2,3,4]){
    await evaluate(`document.querySelector('#etape-${step}').scrollIntoView()`)
    await wait(1600)
    assert.equal(await evaluate('[...document.querySelectorAll(".route a")].findIndex(a=>a.hasAttribute("aria-current"))'),step)
    if(step===2)assert.deepEqual(await evaluate('[...document.querySelectorAll(".tag")].map(t=>[t.textContent,Number(t.style.opacity)>.5])'),[['100',true],['100',true],['110',true]])
    await capture('p2-etape-'+step)
  }
  checks.push('Scène 3D, cinq étapes au défilement et quantités lues')
  await evaluate('document.querySelector("#etape-0").scrollIntoView()')
  await wait(1600)
  await click('.legend-pieces button:nth-child(3)')
  assert.equal(await evaluate('document.querySelector(".legend-pieces button:nth-child(3)").getAttribute("aria-pressed")'),'true')
  checks.push('Facture choisie au clavier ou au clic')
  await visit('/digitalisation','Analyste','p2-avant')
  await evaluate('document.querySelectorAll(".chapter")[2].scrollIntoView()')
  await capture('p2-apres')
  assert.ok(await evaluate('document.querySelector(".progression").style.transform.length>0'))
  checks.push('Progression ScrollTrigger')
  await visit('/ensemble','Analyste','01-vue-ensemble')
  const resources=await evaluate('performance.getEntriesByType("resource").map(e=>new URL(e.name).pathname)')
  assert.ok(resources.some(path=>path.includes('/Charts-')))
  assert.ok(!resources.some(path=>path.includes('/LiasseScene-')||path.includes('/Story-')))
  checks.push('Graphiques sans les modules de la scène et du récit')
  assert.equal(await evaluate('document.querySelectorAll(".charts .panel").length'),3)
  await evaluate('document.querySelector(".months button:last-child").click()')
  await wait(120)
  assert.ok(await evaluate('document.querySelector("main").innerText.includes("Variation des écarts")'))
  checks.push('Sélection du mois et comparaison')
  await evaluate(`let o=document.querySelectorAll('.filters select')[3];o.value='demo';o.dispatchEvent(new Event('change',{bubbles:true}))`)
  await wait(150)
  assert.equal(await evaluate('document.querySelectorAll("tbody tr").length'),1)
  checks.push('Filtre Démo seule')
  await visit('/dossiers')
  await visit('/atelier','Analyste','02-rapprochement')
  await visit('/contrats')
  await visit(base)
  await visit(base+'/preuve')
  for(const i of [0,1,2]){
    await visit(base+'/preuve/'+i,'Analyste','03-preuve-'+i)
    for(let j=0;j<(i===1?3:2);j++){
      await evaluate(`document.querySelectorAll('.proof .choices button')[${j}].click()`)
      await wait(150)
      assert.ok(await evaluate(`(()=>{
        const zone=document.querySelector("mark").getBoundingClientRect()
        const page=document.querySelector(".paper").getBoundingClientRect()
        return document.querySelector('.paper img').naturalWidth>0 && zone.width>0
          && zone.left>=page.left && zone.right<=page.right && zone.top>=page.top && zone.bottom<=page.bottom
      })()`))
      checks.push('Zone visible '+i+' / '+j)
    }
  }
  await visit(base+'/rapport','Analyste','04-rapport')
  await visit(base+'/decision')
  for(let id=80;id>=69;id--)await visit('/atelier/SIM-00'+id)
  for(const path of ['/finance','/approbations','/atelier','/regles'])await visit(path,'Approbateur')
  await visit(base+'/decision','Approbateur')
  assert.ok(await evaluate('!document.querySelector("form").checkValidity()'))
  await evaluate(`document.querySelectorAll('input')[2].click();document.querySelector('textarea').value='Confirmer les quantités facturées auprès du fournisseur.';document.querySelector('form').requestSubmit()`)
  await capture('05-decision')
  await visit('/journal','Approbateur')
  assert.ok(await evaluate('document.body.innerText.includes("Confirmer les quantités")'))
  checks.push('Motif obligatoire et journal après rechargement')
  await visit('/sante','Admin')
  await wait(1700)
  await capture('p2-pipeline')
  assert.equal(await evaluate('document.querySelectorAll(".pipeline li").length'),3)
  for(const path of ['/utilisateurs','/fournisseurs','/securite'])await visit(path,'Admin')
  await size(390,844)
  await send('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]})
  for(const screen of screens)await visit('/vision/'+screen,'Analyste',screen==='revue'?'p3-revue-mobile':undefined)
  await visit('/','Analyste','p2-mobile')
  assert.ok(await evaluate('!!document.querySelector(".liasse-canvas canvas")'))
  await visit('/digitalisation')
  await visit('/sante','Admin')
  await visit('/ensemble','Analyste','06-mobile')
  await evaluate('document.querySelector(".mobile").click()')
  await wait(120)
  assert.ok(await evaluate('document.activeElement.matches("nav a")'))
  await send('Input.dispatchKeyEvent',{type:'keyDown',key:'Escape',code:'Escape'})
  assert.ok(await evaluate('document.activeElement.matches(".mobile")'))
  checks.push('Focus du menu et fermeture au clavier')
  await visit(base+'/preuve/1','Analyste','07-mobile-preuve')
  await send('Page.addScriptToEvaluateOnNewDocument',{source:'HTMLCanvasElement.prototype.getContext=()=>null'})
  await visit('/','Analyste','p2-schema')
  assert.ok(await evaluate('document.querySelectorAll(".flat-liasse figure").length===3&&!document.querySelector("canvas")'))
  checks.push('Pièces à plat sans WebGL')
  assert.deepEqual(errors,[])
  assert.deepEqual(external,[])
  const result={visits,checks,contrast,resources,requests,errors,external}
  await writeFile('docs/verification.json',JSON.stringify(result,null,2)+'\n')
  assert.deepEqual(contrast.flatMap(c=>c.failures).slice(0,3),[])
  console.log({visites:visits.length,requests,errors,external})
} finally {
  if(errors.length)console.log(errors.slice(0,3))
  browser.kill()
  server.httpServer.close()
}
