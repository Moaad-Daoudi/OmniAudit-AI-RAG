import { expect, it } from 'vitest'
import type { AuditReport, Finding } from './api/schemas'
import { contractCheck, exactFormula, explain, letter, overcharged, penalty, reserve, sentence, shown, summary } from './findings'

const finding = (id: string, type: string, line: string | null, deltas: Record<string, string>, status = 'contradicted_by_clause') => ({
  discrepancy_id: id, type, severity: 'high', line_reference: line, deltas, rule_applied: '', document_evidence: [],
  explanation: 'Service text ' + id,
  contract_analysis: { status, citations: [{ clause_number: '4.2', page: 2, quote: 'Hausse plafonnée à 3 %.', chunk_id: null, final_score: 0.5 }] },
}) as unknown as Finding
const report = (...findings: Finding[]) => ({ findings, contract_penalties: {} }) as unknown as AuditReport

const price = (line: string, status?: string) =>
  finding('D-001', 'price_variance', line, { invoiced_unit_price: '12.50', ordered_unit_price: '11.90', delta_unit_price: '0.60', delta_percent: '5.04', line_amount_impact: '66.00' }, status)
const quantity = (line: string) =>
  finding('D-002', 'quantity_over_po', line, { invoiced_quantity: '110', admissible_quantity: '100', delta_quantity: '10', line_amount_impact: '125.00' })

it('ne compte pas deux fois un prix et une quantité trop élevés sur la même ligne', () => {
  // Facturé 110 × 12,50 = 1 375 ; dû 100 × 11,90 = 1 190.
  expect(overcharged(report(price('A'), quantity('A')))).toBe(18500)
  expect(overcharged(report(price('A'), quantity('B')))).toBe(19100)
})
it('laisse de côté un écart que le contrat justifie', () => {
  expect(overcharged(report(price('A', 'supported_by_clause'), quantity('B')))).toBe(12500)
  expect(overcharged(report())).toBe(0)
})

it('dit ce que le contrat autorise face à ce qui est constaté', () => {
  expect(contractCheck({ contract_cap_percent: '3.00', observed_delta_percent: '5.04' }))
    .toBe('Le contrat plafonne la hausse à 3 % ; elle est de 5,04 %.')
  const late = { delay_days: '5', rate_percent_per_day: '0.5', cap_percent: '10', computed_penalty_percent: '2.50' }
  expect(contractCheck(late)).toBe('5 jour(s) à 0,5 % par jour : 2,50 % de pénalité (plafond : 10 %).')
  expect(contractCheck({ ...late, delay_days: '30', computed_penalty_percent: '10.00' }))
    .toBe('30 jour(s) à 0,5 % par jour : 10 % de pénalité, le plafond du contrat.')
  expect(contractCheck(undefined)).toBeNull()
  expect(penalty({ contract_penalties: { 'D-003': late } } as unknown as AuditReport)).toBe('2,50')
})

it('écrit les valeurs du calcul en français', () => {
  expect(shown('line_amount_impact', '120.00', 'EUR')).toBe('120,00\u00a0€')
  expect(shown('delta_percent', '5.04')).toBe('5,04')
  expect(shown('expected_delivery_date', '2026-11-23')).toBe('23/11/2026')
  expect(shown('invoiced_quantity', '110')).toBe('110')
  expect(shown('delay_days', null)).toBe('Non disponible')
})
it('traduit les réserves connues et laisse les autres telles quelles', () => {
  const say = (text: string) => reserve(text, [{ id: 'x', type: 'invoice' }], [price('A')],
    { invoice: 'Facture' }, { po_reference: 'Commande citée' })
  expect(say('x.po_reference: status=missing')).toBe('Facture : Commande citée non trouvé.')
  expect(say('x.po_reference: low_confidence=0.72')).toBe('Facture : Commande citée peu lisible.')
  expect(say('Service text D-001')).toContain('A')
  expect(say('No relevant contract clause found for D-1 (price_variance).')).toBe('Aucune clause du contrat ne traite l’un des écarts.')
  expect(say('Unknown note')).toBe('Unknown note')
})

it('retire les identifiants internes de la synthèse', () => {
  const text = 'L’audit du dossier cbc33fb2-062f-417b-9aee-dd428a682d49 n’a révélé aucun écart de 5,04 %.'
  expect(summary({ executive_summary: 'Une facture en double (D-001). Deux prix (D-002, D-003).' } as AuditReport)).toBe('Une facture en double. Deux prix.')
  expect(summary({ executive_summary: text } as AuditReport)).toBe('L’audit du dossier n’a révélé aucun écart de 5,04 %.')
})

it('écrit un courrier avec les vrais numéros, sans identifiant interne', () => {
  const text = letter(report(price('A')), { invoice: 'FA-1', order: 'BC-2' }, 'EUR')!
  expect(text.subject).toBe('Réserve sur votre facture n° FA-1')
  expect(text.body).toContain('commande BC-2')
  expect(text.body).toContain('« Hausse plafonnée à 3 %. »')
  expect(text.body).toContain('Montant facturé en trop : 66,00\u00a0€ HT.')
  expect(text.body).not.toMatch(/D-001|Service text/)
  expect(letter(report(price('A', 'supported_by_clause')), {}, 'EUR')).toBeNull()
})
it('explique une facture déjà reçue, sans identifiant interne', () => {
  const twice = finding('D-003', 'duplicate_invoice', null, { invoice_number: 'FA-7', document_id: 'uuid-1', colliding_document_id: 'uuid-2' })
  expect(explain(twice)).toBe('La facture n° FA-7 a déjà été reçue dans un autre dossier.')
  expect(exactFormula(twice, 'EUR')).toBe('Facture n° : FA-7')
})
it('reprend le calcul exact de l’agent', () => {
  expect(contractCheck({ computed_penalty_percent: '4.00', formule: '2 semaine(s) entamée(s) × 2 % = 4 %' })).toBe('2 semaine(s) entamée(s) × 2 % = 4 %.')
})
it('garde le nombre et son « % » sur la même ligne', () => {
  expect(sentence('le plafond est de 3 %.')).toBe('Le plafond est de 3\u00a0%.')
})
