import type { CSSProperties, ReactNode } from 'react'

/** Le haut de chaque page : la salle d’archives de l’accueil, vue de l’endroit qui correspond à la page. */
export const backdrop = (shot: 0 | 1 | 2 | 3 | 4) => ({ '--vue': `url(/film/ecran-${shot}.webp)` }) as CSSProperties

export default function Head({ title, text, shot, children }: { title: string; text?: ReactNode; shot?: 0 | 1 | 2 | 3 | 4; children?: ReactNode }) {
  return <header className="head nuit" style={shot == null ? undefined : backdrop(shot)}>
    <div><h1>{title}</h1>{text && <p>{text}</p>}</div>{children}
  </header>
}
