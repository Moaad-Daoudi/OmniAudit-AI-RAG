import { flushSync } from 'react-dom'
import { useNavigate } from 'react-router-dom'

/** Change de page en fondu. `from` est la petite gravure cliquée : elle grandit jusqu’à sa place dans le dossier. */
export function useGlide() {
  const navigate = useNavigate()
  return (to: string, state?: unknown, from?: HTMLElement | null) => {
    const go = () => { void navigate(to, { state }) }
    if (!document.startViewTransition || matchMedia('(prefers-reduced-motion:reduce)').matches) return go()
    if (from) from.style.viewTransitionName = 'gravure'
    document.startViewTransition(() => flushSync(go))
  }
}

/** Un clic simple sur un lien interne. Les autres (nouvel onglet, téléchargement) restent au navigateur,
 *  et `data-own` à celui qui l’a posé. */
export function innerLink(e: React.MouseEvent): string | null {
  if (e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return null
  const link = (e.target as Element).closest?.('a')
  const to = link?.getAttribute('href')
  return to?.startsWith('/') && !link!.target && link!.dataset.own === undefined && !link!.hasAttribute('download') ? to : null
}
