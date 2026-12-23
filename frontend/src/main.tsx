import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import '@fontsource/bricolage-grotesque/latin-500.css'
import '@fontsource/inter/latin-400.css'
import '@fontsource/inter/latin-500.css'
import '@fontsource/inter/latin-600.css'
import './style.css'
import { lazy, Suspense } from 'react'

// La démonstration en ligne rejoue des réponses enregistrées : voir recorded.ts.
const Connected = lazy(async () => {
  if (import.meta.env.MODE === 'demo') await (await import('./recorded')).install()
  return import('./Connected')
})

createRoot(document.getElementById('root')!).render(
  <BrowserRouter useTransitions={false}><Suspense fallback={<main className="landing nuit" role="status">Chargement…</main>}><Connected/></Suspense></BrowserRouter>,
)
