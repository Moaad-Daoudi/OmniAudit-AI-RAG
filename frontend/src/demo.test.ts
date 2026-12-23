import { expect, it } from 'vitest'
import { displayAmount } from './amount'
import { demoPortfolio, type Row } from './api'
import { matches } from './commands'
import { metrics } from './model'
import { controls } from './controls'

it('place chaque preuve du dossier de démonstration dans sa page', async () => {
  const { docs, report } = await demoPortfolio()
  expect(report.findings.map(f => f.type)).toEqual(['price_variance', 'quantity_over_po', 'late_delivery'])
  for (const f of report.findings) {
    expect(f.contract_analysis?.citations.length).toBeGreaterThan(0)
    for (const e of f.document_evidence) {
      const page = Object.values(docs).find(d => d.document_id === e.document_id)!.pages[e.page - 1]
      const [x, y, right, bottom] = e.bbox
      expect(x >= 0 && y >= 0 && x < right && right <= page.width && y < bottom && bottom <= page.height).toBe(true)
    }
  }
})
it('formate les montants sans modifier la précision ni inventer la devise', () => {
  expect(displayAmount('3562.20')).toBe('3\u202f562,20\u00a0€')
  expect(displayAmount('-2.5', 'MAD')).toBe('-2,50\u00a0MAD')
  expect(displayAmount('12.345', null)).toBe('12,345')
})
it('filtre les commandes sans tenir compte des accents ou de l’ordre des mots', () => {
  const choices = [['/qualite', 'Qualité de l’IA'], ['/regles', 'Règles et tolérances']] as const
  expect(matches([...choices], 'tolerances REGL')[0][0]).toBe('/regles')
  expect(matches([...choices], 'absent')).toEqual([])
  expect(matches([...choices], '')).toHaveLength(2)
})
it('garde la pénalité la plus forte au lieu d’additionner des taux', () => {
  const row = { risk: 'high', amount: 87550, penalty: 150, uncertain: 1, fields: 90, types: [2, 0, 1] } as Row
  expect(metrics([row, { ...row, risk: 'low', amount: 100, penalty: 250 }]))
    .toMatchObject({ amount: 87650, risk: 87550, penalty: 250, types: [4, 0, 2] })
  expect(metrics([])).toMatchObject({ amount: 0, risk: 0, penalty: 0, types: [0, 0, 0] })
})
it('présente les valeurs exactes des écarts de démonstration', async () => {
  const { docs, report } = await demoPortfolio()
  const rows = controls(docs, report, 'EUR')
  expect(rows.map(r => [r.name, r.detail, r.gap, r.verdict])).toEqual([
    ['Prix', 'Roulement à billes 6204', '+5,04 %', 'Refusé, plafond 3 %'],
    ['Prix', 'Joint torique 40 mm', '0', 'Rien à signaler'],
    ['Prix', 'Vis tête hexagonale M8x30', '0', 'Rien à signaler'],
    ['Quantité', 'Roulement à billes 6204', '0', 'Rien à signaler'],
    ['Quantité', 'Joint torique 40 mm', '+10,00 %', 'Refusé'],
    ['Quantité', 'Vis tête hexagonale M8x30', '0', 'Rien à signaler'],
    ['Date de livraison', '', '+5 jours', 'Pénalité due, 2,50 %'],
  ])
  expect(Object.values(rows[4].cells).map(c => c.text)).toEqual(['100', '100', '110'])
  expect(rows[0].cells.invoice!.text).toBe('12,50')
  // Chaque valeur garde sa place sur la page, et seuls les écarts déforment la gravure.
  for (const r of rows) for (const c of Object.values(r.cells)) expect(c.place!.left + c.place!.width).toBeLessThanOrEqual(100)
  expect(rows.map(r => r.petal.d > 0)).toEqual(rows.map(r => !!r.finding))
})
it('signale une valeur absente et garde un écart sans ligne', async () => {
  const { docs, report } = await demoPortfolio()
  const lonely = { ...report.findings[0], discrepancy_id: 'D-9', type: 'duplicate_invoice', line_reference: null, contract_analysis: null, deltas: {} } as never
  const rows = controls({ ...docs, goods_received_note: null }, { findings: [lonely], contract_penalties: {} }, 'EUR')
  expect(rows.find(r => r.id === 'quantite-VIS-M8-30')).toMatchObject({ verdict: 'Valeur absente', tone: 'grey', gap: '', petal: { d: 0 } })
  expect(rows.at(-1)).toMatchObject({ id: 'D-9', verdict: 'À régler', tone: 'red', petal: { h: 1 } })
})
