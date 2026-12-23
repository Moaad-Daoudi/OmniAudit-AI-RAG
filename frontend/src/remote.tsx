import { useEffect, useState, type ReactNode } from 'react'
import { money } from './model'
import type { Summary } from './api/http'
import { Mark } from './Brand'

export const missing = 'Non disponible'
export const timestamp = (iso: string) => new Date(iso).toLocaleString('fr-FR')
export const amount = (row: Pick<Summary, 'amount' | 'devise'>, format: 'code' | 'symbol' = 'code') => row.amount == null ? missing :
  format === 'symbol' && row.devise === 'EUR' ? money(row.amount) :
  (row.amount / 100).toLocaleString('fr-FR', { minimumFractionDigits: 2 }) + (row.devise ? ' ' + row.devise : ' (devise non lue)')

/** Une attente : la marque se grave, et le temps écoulé s’affiche quand il devient long. */
export function Waiting({ label = 'Chargement' }: { label?: string }) {
  const [seconds, tick] = useState(0)
  useEffect(() => {
    const timer = window.setInterval(() => tick(n => n + 1), 1000)
    return () => window.clearInterval(timer)
  }, [])
  return <div className="waiting"><Mark size={30}/><p role="status">{label}…</p>{seconds > 2 && <small aria-hidden="true">{seconds} s</small>}</div>
}

export function useAction() {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')
  async function run(label: string, action: () => Promise<void>) {
    setBusy(label)
    setError('')
    try { await action() }
    catch (e) { setError(e instanceof Error ? e.message : 'Opération impossible. Réessayez.') }
    finally { setBusy('') }
  }
  const notice = error ? <p role="alert">{error}</p> : busy ? <Waiting key={busy} label={busy}/> : null
  return { run, busy: !!busy, notice }
}

/** `wait` remplace l’attente ordinaire quand on sait déjà une partie de ce qui va s’afficher.
 *  `keep` garde l’écran en place pendant une relecture : rien de ce qui était ouvert ne se referme. */
export function Remote<T>({ load, children, wait, keep }: { load: () => Promise<T>; children: (value: T) => ReactNode; wait?: ReactNode; keep?: boolean }) {
  const [value, setValue] = useState<T>()
  const [error, setError] = useState('')
  const [attempt, retry] = useState(0)
  useEffect(() => {
    let active = true
    setError('')
    if (!keep) setValue(undefined)
    load().then(data => { if (active) setValue(data) }, e => { if (active) setError(e.message) })
    return () => { active = false }
  }, [load, attempt, keep])
  if (error) return <p role="alert">{error} <button onClick={() => retry(attempt + 1)}>Réessayer</button></p>
  return value === undefined ? wait ?? <Waiting/> : children(value)
}
