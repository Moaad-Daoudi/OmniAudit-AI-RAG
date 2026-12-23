import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import '@fontsource/bricolage-grotesque/latin-500.css'
import '@fontsource/bricolage-grotesque/latin-700.css'
import '@fontsource/bricolage-grotesque/latin-800.css'
import '@fontsource/inter/latin-400.css'
import '@fontsource/inter/latin-500.css'
import '@fontsource/inter/latin-600.css'
import '@fontsource/jetbrains-mono/latin-400.css'
import '@fontsource/jetbrains-mono/latin-500.css'
import '@fontsource/jetbrains-mono/latin-600.css'
import './style.css'
import { lazy, Suspense } from 'react'

const Connected = lazy(() => import('./Connected'))

createRoot(document.getElementById('root')!).render(
  <BrowserRouter><Suspense fallback="Chargement…"><Connected/></Suspense></BrowserRouter>,
)
