import type { AuditReport, Finding } from './api/schemas'
import { displayAmount } from './amount'
import { date } from './model'
import { missing } from './remote'

const day = (iso?: string) => iso ? date(iso) : missing
const days = (count: string) => `${count} jour${Number(count) > 1 ? 's' : ''}`

export const amounts = new Set(['invoiced_unit_price', 'ordered_unit_price', 'delta_unit_price', 'line_amount_impact', 'total_incl_tax'])
export const labels: Record<string, string> = {
  price_variance: 'Prix',
  quantity_over_po: 'Quantité',
  late_delivery: 'Retard',
  arithmetic_error: 'Arithmétique',
  duplicate_invoice: 'Doublon',
  missing_document: 'Pièce manquante',
  invoiced_unit_price: 'Prix facturé',
  ordered_unit_price: 'Prix commandé',
  delta_unit_price: 'Écart unitaire',
  delta_percent: 'Variation (%)',
  line_amount_impact: 'Impact HT',
  invoiced_quantity: 'Quantité facturée',
  ordered_quantity: 'Commandée',
  received_quantity: 'Reçue',
  admissible_quantity: 'Admissible',
  delta_quantity: 'Écart de quantité',
  expected_delivery_date: 'Date prévue',
  actual_delivery_date: 'Livraison',
  delay_days: 'Retard (jours)',
  invoice_number: 'Facture n°',
  total_incl_tax: 'Montant TTC',
  invoice_date: 'Date de facture',
  po_reference: 'Commande',
}

export const verdicts: Record<string, string> = {
  supported_by_clause: 'Justifié par le contrat',
  contradicted_by_clause: 'Non justifié par le contrat',
  ambiguous: 'Clause ambiguë, à vérifier',
  no_relevant_clause: 'Aucune clause applicable trouvée',
}

/** Phrase en français tirée des valeurs calculées ; à défaut, le texte du service. */
export function explain(f: Finding): string {
  const d = f.deltas
  const n = (value: string | null | undefined) => (value ?? '').replace('.', ',')
  const day = (value: string) => value.split('-').reverse().join('/')
  if (f.type === 'price_variance' && d.invoiced_unit_price && d.ordered_unit_price && d.delta_percent)
    return `Référence ${f.line_reference ?? missing} : prix unitaire facturé ${n(d.invoiced_unit_price)} au lieu de ${n(d.ordered_unit_price)} commandé, soit +${n(d.delta_percent)} %.`
  if (f.type === 'quantity_over_po' && d.invoiced_quantity && d.admissible_quantity && d.delta_quantity)
    return `Référence ${f.line_reference ?? missing} : ${n(d.invoiced_quantity)} unités facturées pour ${n(d.admissible_quantity)} admissibles, soit ${n(d.delta_quantity)} de trop.`
  if (f.type === 'late_delivery' && d.delay_days && d.expected_delivery_date && d.actual_delivery_date)
    return `Livraison reçue le ${day(d.actual_delivery_date)}, prévue le ${day(d.expected_delivery_date)} : ${days(d.delay_days)} de retard.`
  if (f.type === 'duplicate_invoice' && d.invoice_number)
    return f.rule_applied === 'duplicates.near_duplicate_signature'
      ? 'Une autre facture de ce fournisseur a le même montant, la même date et la même commande.'
      : `La facture n° ${d.invoice_number} a déjà été reçue dans un autre dossier.`
  return f.explanation ?? missing
}

export function findingChip(f: Finding): string {
  const base = labels[f.type] ?? f.type
  if (f.deltas.delta_percent) return `${base} +${f.deltas.delta_percent.replace('.', ',')} %`
  if (f.deltas.delay_days) return `${base} +${f.deltas.delay_days} jours`
  if (f.deltas.delta_quantity) return `${base} +${f.deltas.delta_quantity}`
  return base
}

/** Une valeur du calcul telle qu’on l’écrit en français : montant, date ou nombre à virgule. */
export function shown(key: string, value: string | null | undefined, devise: string | null = null): string {
  if (value == null) return missing
  if (amounts.has(key)) return displayAmount(value, devise)
  if (/^\d{4}-\d\d-\d\d$/.test(value)) return date(value)
  return /^-?\d+\.\d+$/.test(value) ? value.replace('.', ',') : value
}

export function exactFormula(f: Finding, devise: string | null): string {
  const d = f.deltas
  if (f.type === 'price_variance' && d.invoiced_unit_price && d.ordered_unit_price) {
    const pct = d.delta_percent ? d.delta_percent.replace('.', ',') : '?'
    const impact = d.line_amount_impact ? displayAmount(d.line_amount_impact, devise) : ''
    return `(${d.invoiced_unit_price.replace('.', ',')} − ${d.ordered_unit_price.replace('.', ',')}) ÷ ${d.ordered_unit_price.replace('.', ',')} × 100 = ${pct} %` +
      (impact ? `\nImpact sur la ligne : ${impact} HT` : '')
  }
  if (f.type === 'quantity_over_po' && d.invoiced_quantity && d.admissible_quantity) {
    const pct = d.delta_percent ? d.delta_percent.replace('.', ',') : '?'
    const impact = d.line_amount_impact ? displayAmount(d.line_amount_impact, devise) : ''
    return `(${d.invoiced_quantity} − ${d.admissible_quantity}) ÷ ${d.admissible_quantity} × 100 = ${pct} %` +
      (impact ? `\nImpact sur la ligne : ${impact} HT` : '')
  }
  if (f.type === 'late_delivery' && d.delay_days) {
    return `Retard constaté : +${days(d.delay_days)}\nPrévue : ${day(d.expected_delivery_date)}, reçue : ${day(d.actual_delivery_date)}`
  }
  if (f.type === 'duplicate_invoice' && d.invoice_number)
    return ['invoice_number', 'total_incl_tax', 'invoice_date', 'po_reference'].filter(k => d[k])
      .map(k => `${labels[k]} : ${shown(k, d[k], devise)}`).join('\n')
  return Object.entries(d)
    .map(([k, v]) => `${labels[k] ?? k} : ${shown(k, v, devise)}`)
    .join('\n')
}

const unjustified = (f: Finding) => f.contract_analysis?.status !== 'supported_by_clause'
export const disputed = (report: AuditReport) => report.findings.filter(unjustified)

/** Montant facturé en trop, en centimes, sur les écarts que le contrat ne justifie pas.
 *  Prix et quantité trop élevés sur la même ligne : la part commune ne compte qu’une fois. */
export function overcharged(report: AuditReport): number {
  const cents = (value?: string | null) => Math.round(Number(value ?? 0) * 100)
  const found = disputed(report)
  const total = found.reduce((sum, f) => sum + cents(f.deltas.line_amount_impact), 0)
  const shared = found.filter(f => f.type === 'price_variance' && f.line_reference).reduce((sum, price) => {
    const quantity = found.find(f => f.type === 'quantity_over_po' && f.line_reference === price.line_reference)
    return sum + (quantity ? Math.round(cents(price.deltas.delta_unit_price) * Number(quantity.deltas.delta_quantity ?? 0)) : 0)
  }, 0)
  return total - shared
}

/** Pénalité de retard calculée à partir du contrat, en pourcentage. */
export function penalty(report: AuditReport): string | null {
  const rates = Object.values(report.contract_penalties ?? {}).map(p => p.computed_penalty_percent).filter(Boolean)
  return rates.length ? rates.sort((a, b) => Number(b) - Number(a))[0].replace('.', ',') : null
}

/** Ce que le contrat autorise face à ce qui est constaté. */
export function contractCheck(values?: Record<string, string>): string | null {
  if (!values) return null
  const n = (v: string) => v.replace('.', ',').replace(/,00$/, '')
  if (values.contract_cap_percent)
    return `Le contrat plafonne la hausse à ${n(values.contract_cap_percent)} % ; elle est de ${n(values.observed_delta_percent)} %.`
  if (values.contract_qty_tolerance_percent)
    return `Le contrat tolère ${n(values.contract_qty_tolerance_percent)} % d’écart ; il est de ${n(values.observed_qty_delta_percent)} %.`
  if (values.formule) return values.formule[0].toUpperCase() + values.formule.slice(1) + '.'
  if (values.computed_penalty_percent) {
    const capped = values.cap_percent && Number(values.delay_days) * Number(values.rate_percent_per_day) > Number(values.cap_percent)
    return `${days(values.delay_days)} à ${n(values.rate_percent_per_day)} % par jour : ${n(values.computed_penalty_percent)} % de pénalité` +
      (capped ? ', le plafond du contrat.' : values.cap_percent ? ` (plafond : ${n(values.cap_percent)} %).` : '.')
  }
  return null
}

/** Majuscule au début, et « % » jamais seul en début de ligne. */
export const sentence = (text: string) => (text.charAt(0).toUpperCase() + text.slice(1)).replace(/ %/g, '\u00a0%')
/** La synthèse sans les identifiants internes que le modèle recopie parfois. */
export const summary = (report: AuditReport) =>
  report.executive_summary.replace(/\s*\b[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}\b/gi, '').replace(/ \((D-\d+(, )?)+\)/g, '')

const lost: Record<string, string> = { missing: 'non trouvé', uncertain: 'à vérifier', invalid: 'illisible' }

/** Réserves du service d’audit, écrites en anglais avec des identifiants : traduites quand leur forme est connue. */
export function reserve(text: string, documents: { id: string; type: string }[], findings: Finding[],
  pieces: Record<string, string>, fields: Record<string, string>): string {
  const field = text.match(/^(.+)\.((?:supplier\.|totals\.)?\w+): (?:status=(\w+)|low_confidence=)/)
  if (field) {
    const piece = documents.find(d => d.id === field[1])
    return `${piece ? pieces[piece.type] : 'Pièce'} : ${fields[field[2]] ?? field[2]} ${lost[field[3]] ?? 'peu lisible'}.`
  }
  const same = findings.find(f => f.explanation === text)
  if (same) return explain(same)
  const ambiguous = text.match(/^(D-\d+) .*ambiguous/)
  if (ambiguous) {
    const found = findings.find(f => f.discrepancy_id === ambiguous[1])
    return `${found ? findingChip(found) : ambiguous[1]} : la clause du contrat est ambiguë, une personne doit trancher.`
  }
  if (/^No (relevant contract )?clause/.test(text)) return 'Aucune clause du contrat ne traite l’un des écarts.'
  if (text.startsWith('Primary invoice_number')) return 'Facture : le numéro est absent ou difficile à lire.'
  return text
}

/** Courrier au fournisseur, à partir des seules valeurs calculées et des clauses citées. Jamais envoyé. */
export function letter(report: AuditReport, numbers: { invoice?: string | null; order?: string | null }, devise: string | null) {
  const found = disputed(report)
  if (!found.length) return null
  const extra = overcharged(report)
  const rate = penalty(report)
  const invoice = numbers.invoice ? ` n° ${numbers.invoice}` : ''
  return {
    subject: `Réserve sur votre facture${invoice}`,
    body: [
      `Bonjour,`,
      `Après contrôle de votre facture${invoice}${numbers.order ? ` (commande ${numbers.order})` : ''}, nous relevons ${found.length > 1 ? 'les écarts suivants' : 'l’écart suivant'} :`,
      found.map(f => {
        const clause = f.contract_analysis?.citations[0]
        return `- ${explain(f)}${clause ? `\n  Article ${clause.clause_number} du contrat : « ${clause.quote} »` : ''}`
      }).join('\n'),
      [
        extra > 0 && `Montant facturé en trop : ${displayAmount((extra / 100).toFixed(2), devise)} HT.`,
        rate && `Pénalité de retard prévue au contrat : ${rate} %.`,
      ].filter(Boolean).join('\n'),
      `Merci de nous adresser un avoir ou vos justificatifs.`,
      `Cordialement,`,
    ].filter(Boolean).join('\n\n'),
  }
}
