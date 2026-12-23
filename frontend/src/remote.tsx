import { useEffect, useState, type ReactNode } from 'react'
import { money } from './model'
import type { Summary } from './api/http'

export const missing = 'Non disponible'
export const timestamp = (iso: string) => new Date(iso).toLocaleString('fr-FR')
export const amount = (row: Pick<Summary, 'amount' | 'devise'>, format: 'code' | 'symbol' = 'code') => row.amount == null ? missing :
  format === 'symbol' && row.devise === 'EUR' ? money(row.amount) :
  (row.amount / 100).toLocaleString('fr-FR', { minimumFractionDigits: 2 }) + (row.devise ? ' ' + row.devise : ' (devise non lue)')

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
  const notice = error ? <p role="alert">{error}</p> : busy ? <p role="status">{busy}…</p> : null
  return { run, busy: !!busy, notice }
}

export function Remote<T>({ load, children }: { load: () => Promise<T>; children: (value: T) => ReactNode }) {
  const [value, setValue] = useState<T>()
  const [error, setError] = useState('')
  const [attempt, retry] = useState(0)
  useEffect(() => {
    let active = true
    setError('')
    setValue(undefined)
    load().then(data => { if (active) setValue(data) }, e => { if (active) setError(e.message) })
    return () => { active = false }
  }, [load, attempt])
  if (error) return <p role="alert">{error} <button onClick={() => retry(attempt + 1)}>Réessayer</button></p>
  return value === undefined ? <p role="status">Chargement…</p> : children(value)
}
