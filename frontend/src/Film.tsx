import { useEffect, useRef, useState, type RefObject } from 'react'

/** Le film compte 30 images par seconde et s’arrête toutes les 120 images : une étape, un arrêt. */
const FPS = 30, LEG = 120
/** Part d’un chapitre pendant laquelle la caméra attend que le texte soit lu. */
const REST = .3
const asks = (query: string) => typeof matchMedia === 'function' && matchMedia(query).matches
const clamp = (n: number) => Math.min(1, Math.max(0, n))

/** Où en est la lecture : le chapitre, et l’avancée dans ce chapitre. */
export function place(tops: number[], end: number, y: number) {
  const i = Math.max(0, tops.filter(top => top <= y + 1).length - 1)
  return { i, local: clamp((y - tops[i]) / ((tops[i + 1] ?? end) - tops[i] || 1)) }
}
/** L’image du film pour cette position : immobile pendant la lecture, puis en vol jusqu’à l’arrêt suivant. */
export const frame = (i: number, local: number, last: number) => LEG * Math.min(last, i + clamp((local - REST) / (1 - REST)))

/**
 * Un seul mouvement de caméra, calculé d’avance (voir frontend/film), que le défilement fait avancer et reculer.
 * Sans vidéo, ou si la personne préfère moins de mouvement, les cinq arrêts s’affichent en images fixes.
 */
export default function Film({ track, step, onStep }: { track: RefObject<HTMLElement | null>; step: number; onStep: (step: number) => void }) {
  const stage = useRef<HTMLDivElement>(null)
  const video = useRef<HTMLVideoElement>(null)
  const [tall] = useState(() => asks('(max-aspect-ratio: 4/5)'))
  const [still] = useState(() => asks('(prefers-reduced-motion: reduce)'))
  const [source, setSource] = useState<string>()
  const [ready, setReady] = useState(false)
  const name = tall ? 'telephone' : 'ecran'

  useEffect(() => {
    if (still || typeof fetch !== 'function' || !URL.createObjectURL) return
    // Le fichier entier en mémoire : on peut aller à n’importe quelle image, même sans serveur adapté.
    const stop = new AbortController()
    let url: string | undefined
    fetch(`/film/${name}.mp4`, { signal: stop.signal }).then(async r => {
      if (!r.ok || !r.headers.get('content-type')?.includes('video')) return
      url = URL.createObjectURL(await r.blob())
      setSource(url)
    }).catch(() => {})
    return () => { stop.abort(); if (url) URL.revokeObjectURL(url) }
  }, [name, still])

  useEffect(() => {
    const root = track.current!, chapters = [...root.querySelectorAll<HTMLElement>('.chapter')]
    let waiting = 0, target = 0, shown = -1, before = 0
    const tick = (now: number) => {
      // Le retard se rattrape au même rythme, quelle que soit la cadence de l’écran.
      const pull = 1 - Math.exp(-Math.min(now - before, 50) / 110)
      waiting = 0
      before = now
      const film = video.current
      if (!film?.duration) return
      shown = shown < 0 ? target : shown + (target - shown) * pull
      if (Math.abs(target - shown) < .05) shown = target
      // Pendant une recherche d’image, on attend : « seeked » relance la suite.
      const time = Math.min((shown + .5) / FPS, film.duration - .01)
      if (!film.seeking && Math.abs(film.currentTime - time) > .002) film.currentTime = time
      if (shown !== target) waiting = requestAnimationFrame(tick)
    }
    const wake = () => { waiting ||= requestAnimationFrame(tick) }
    const read = () => {
      const base = root.getBoundingClientRect().top, tops = chapters.map(c => c.getBoundingClientRect().top - base)
      const { i, local } = place(tops, root.offsetHeight - innerHeight, -base)
      const last = chapters.length - 1
      target = frame(i, local, last)
      root.style.setProperty('--avance', String(target / (LEG * last)))
      chapters.forEach((c, k) => {
        const seen = k === i ? k === last ? 1 : 1 - clamp((local - REST) / .2) : k === i + 1 ? clamp((local - .8) / .2) : 0
        c.style.setProperty('--vu', String(still ? 1 : seen))
        c.toggleAttribute('data-off', !still && seen < .5)
      })
      onStep(Math.min(last, Math.round(target / LEG)))
      wake()
    }
    /** La salle bouge à peine avec la souris : de quoi sentir la profondeur. */
    const lean = (e: PointerEvent) => {
      stage.current?.style.setProperty('--x', String(e.clientX / innerWidth - .5))
      stage.current?.style.setProperty('--y', String(e.clientY / innerHeight - .5))
    }
    const film = video.current
    read()
    film?.addEventListener('loadeddata', wake)
    film?.addEventListener('seeked', wake)
    addEventListener('scroll', read, { passive: true })
    addEventListener('resize', read)
    if (!still && asks('(pointer: fine)')) addEventListener('pointermove', lean, { passive: true })
    return () => {
      cancelAnimationFrame(waiting)
      film?.removeEventListener('loadeddata', wake)
      film?.removeEventListener('seeked', wake)
      removeEventListener('scroll', read)
      removeEventListener('resize', read)
      removeEventListener('pointermove', lean)
    }
  }, [track, onStep, still, source])

  return <div className="stage" ref={stage} aria-hidden="true">
    <div className="vue">
      {[0, 1, 2, 3, 4].map(i => <img key={i} src={`/film/${name}-${i}.webp`} alt="" data-on={step === i || undefined} fetchPriority={i ? 'low' : 'high'}/>)}
      {source && <video ref={video} src={source} muted playsInline preload="auto" data-on={ready || undefined}
        onLoadedData={e => {
          setReady(true)
          // Certains téléphones n’affichent une image qu’après un premier départ.
          e.currentTarget.play()?.then(() => video.current?.pause()).catch(() => {})
        }}/>}
    </div>
  </div>
}
