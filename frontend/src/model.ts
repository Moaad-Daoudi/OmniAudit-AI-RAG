import type { Row } from './api'

export const risks = { low: 'Faible', medium: 'Modéré', high: 'Élevé', critical: 'Critique' }
export const kinds = ['Prix', 'Quantité', 'Retard']
export const money = (cents: number) => (cents / 100).toLocaleString('fr-FR', {style:'currency', currency:'EUR'})
export const date = (iso: string) => new Date(iso + 'T12:00').toLocaleDateString('fr-FR')
export const month = (iso: string) => new Date(iso + '-01T12:00').toLocaleDateString('fr-FR',{month:'short',year:'numeric'})

export function metrics(rows: Row[]) {
  const sum = (get: (r: Row) => number) => rows.reduce((s,r) => s + get(r),0)
  return {
    amount: sum(r => r.amount),
    risk: sum(r => r.risk === 'high' || r.risk === 'critical' ? r.amount : 0),
    penalty: Math.max(0,...rows.map(r => r.penalty)),
    uncertain: sum(r => r.uncertain),
    fields: sum(r => r.fields),
    types: kinds.map((_,i) => sum(r => r.types[i])),
    count: (status: string) => sum(r => Number(r.status === status))
  }
}
