import { useEffect, useRef, useState, type ReactNode } from 'react'
import type { HttpApi, Zone } from './api/http'

/** Une page de pièce sous forme d’image, libérée quand l’écran n’en a plus besoin. */
export type PageImage = (piece: string, page: number) => Promise<string>

export function usePages(api: HttpApi): PageImage {
  const kept = useRef(new Map<string, Promise<string>>())
  useEffect(() => () => { kept.current.forEach(url => url.then(u => URL.revokeObjectURL(u), () => {})); kept.current.clear() }, [])
  return useRef<PageImage>((piece, page) => {
    const key = piece + '/' + page
    const known = kept.current.get(key)
    if (known) return known
    const url = api.page(piece, page).then(blob => URL.createObjectURL(blob))
    url.catch(() => kept.current.delete(key))
    kept.current.set(key, url)
    return url
  }).current
}

export function useImage(load: PageImage, piece: string | null, page: number) {
  const [found, setFound] = useState<{ key: string; url?: string; error?: string }>()
  const key = piece + '/' + page
  useEffect(() => {
    if (!piece) return
    let live = true
    load(piece, page).then(url => { if (live) setFound({ key, url }) }, e => { if (live) setFound({ key, error: e.message }) })
    return () => { live = false }
  }, [load, piece, page, key])
  return found?.key === key ? found : undefined
}

const percent = (z: Zone) => ({ left: z.left + '%', top: z.top + '%', width: z.width + '%', height: z.height + '%' })

/** La valeur telle qu’elle est imprimée, agrandie, avec ce qui l’entoure. */
export function Crop({ load, piece, page, zone, alt }: { load: PageImage; piece: string; page: number; zone: Zone; alt: string }) {
  const image = useImage(load, piece, page)
  const span = Math.min(100, Math.max(34, zone.width * 4))
  const from = Math.max(0, Math.min(100 - span, zone.left + zone.width / 2 - span / 2))
  return <span className="crop" role="img" aria-label={alt}>
    {image?.url ? <span style={{ width: 10000 / span + '%', left: -100 * from / span + '%', transform: `translateY(-${zone.top + zone.height / 2}%)` }}>
      <img src={image.url} alt=""/><i style={percent(zone)}/></span> : <small>{image?.error ? 'Image indisponible' : 'Chargement…'}</small>}
  </span>
}

/** La page entière, avec les passages surlignés. */
export function Page({ load, piece, page, zones, title, children }: {
  load: PageImage; piece: string; page: number; zones: Zone[]; title: string; children?: ReactNode
}) {
  const image = useImage(load, piece, page)
  return <figure className="page-view">
    <figcaption><b>{title}</b>{children}</figcaption>
    {image?.error ? <p role="alert">{image.error}</p> : !image?.url ? <p role="status">Chargement de la page…</p> :
      <div><img src={image.url} alt={title}/>{zones.map(z => <i key={z.top + '-' + z.left} className="mark" style={percent(z)}/>)}</div>}
  </figure>
}
