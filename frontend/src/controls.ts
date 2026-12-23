import type { AuditReport, DateField, ExtractionResult, Finding, GoodsReceivedNote, Invoice, PurchaseOrder, TextField } from './api/schemas'
import { displayAmount } from './amount'
import { findingChip, labels } from './findings'
import type { Petal } from './engraving'
import type { PageKey } from './liasse'
import { date } from './model'

export type Pages = Partial<Record<PageKey, ExtractionResult | null>>
/** L’endroit imprimé d’une valeur, en pourcentage de sa page. */
export type Place = { piece: PageKey; page: number; left: number; top: number; width: number; height: number }
export type Cell = { text: string; place: Place | null }
export type Control = {
  id: string
  name: string
  detail: string
  cells: Partial<Record<PageKey, Cell>>
  gap: string
  verdict: string
  tone: 'green' | 'amber' | 'red' | 'grey'
  finding?: Finding
  petal: Petal
}

const n = (value: string) => value.replace('.', ',')
const short = (value: string) => n(value).replace(/,00$/, '')

/** La réponse du contrat en quelques mots, avec le seuil qu’il fixe. */
export function ruling(f: Finding, values?: Record<string, string>): Pick<Control, 'verdict' | 'tone'> {
  const limit = values?.contract_cap_percent ? `, plafond ${short(values.contract_cap_percent)} %`
    : values?.contract_qty_tolerance_percent ? `, tolérance ${short(values.contract_qty_tolerance_percent)} %` : ''
  switch (f.contract_analysis?.status) {
    case 'supported_by_clause': return { verdict: 'Admis' + limit, tone: 'green' }
    case 'contradicted_by_clause': return f.type === 'late_delivery' && values?.computed_penalty_percent
      ? { verdict: `Pénalité due, ${n(values.computed_penalty_percent)} %`, tone: 'red' } : { verdict: 'Refusé' + limit, tone: 'red' }
    case 'ambiguous': return { verdict: 'À trancher', tone: 'amber' }
    case 'no_relevant_clause': return { verdict: 'Le contrat n’en parle pas', tone: 'amber' }
    default: return { verdict: 'À régler', tone: 'red' }
  }
}

/** La force du relief : la taille de l’écart. La couleur : la réponse du contrat. */
export function relief(f: Finding, tone: Control['tone']): Pick<Petal, 'd' | 'h'> {
  const { delta_percent: percent, delay_days: days } = f.deltas
  const size = f.type === 'late_delivery' ? Number(days ?? 5) / 5 : Number(percent ?? 10) / (f.type === 'price_variance' ? 5 : 10)
  const d = Math.min(2.2, Math.max(.6, size))
  return tone === 'green' ? { d: d * .5, h: 0 } : { d, h: tone === 'amber' ? .45 : 1 }
}

function cell(pages: Pages, piece: PageKey, field: TextField | DateField | null | undefined, write: (v: string) => string): Cell | undefined {
  if (!field) return undefined
  const { bbox, page } = field.evidence ?? {}
  const size = pages[piece]?.pages.find(p => p.number === page)
  return {
    text: field.value == null ? 'Non lu' : write(field.value),
    place: bbox && page && size ? {
      piece, page, left: 100 * bbox[0] / size.width, top: 100 * bbox[1] / size.height,
      width: 100 * (bbox[2] - bbox[0]) / size.width, height: 100 * (bbox[3] - bbox[1]) / size.height,
    } : null,
  }
}

/** Tous les contrôles d’un dossier, y compris ceux qui concordent, dans l’ordre des lignes de la commande. */
export function controls(pages: Pages, report: Pick<AuditReport, 'findings' | 'contract_penalties'>, currency: string | null): Control[] {
  const po = pages.purchase_order?.document as PurchaseOrder | null | undefined
  const grn = pages.goods_received_note?.document as GoodsReceivedNote | null | undefined
  const invoice = pages.invoice?.document as Invoice | null | undefined
  const left = new Set(report.findings)
  const rows: Control[] = []

  function add(id: string, name: string, detail: string, cells: Control['cells'], expected: PageKey[], match: (f: Finding) => boolean) {
    const finding = [...left].find(match)
    if (finding) left.delete(finding)
    const complete = expected.every(k => cells[k] && cells[k].text !== 'Non lu')
    const answer = finding ? ruling(finding, report.contract_penalties?.[finding.discrepancy_id])
      : complete ? { verdict: 'Rien à signaler', tone: 'green' as const } : { verdict: 'Valeur absente', tone: 'grey' as const }
    const gap = finding ? findingChip(finding).replace(/^\S+ (?=\+)/, '') : complete ? '0' : ''
    rows.push({ id, name, detail, cells, gap, finding, ...answer,
      petal: { ...finding ? relief(finding, answer.tone) : { d: 0, h: 0 }, label: detail ? `${name}, ${detail[0].toLowerCase()}${detail.slice(1)}` : name, value: gap } })
  }

  const all = [...po?.lines ?? [], ...invoice?.lines ?? [], ...grn?.lines ?? []]
  const named = new Map<string, string>()
  for (const line of all) {
    const ref = line.reference?.value
    if (ref && !named.get(ref)) named.set(ref, line.description?.value ?? '')
  }
  const money = (v: string) => displayAmount(v, currency).replace(/\u00a0\D+$/, '')
  const find = <T extends { reference?: TextField | null }>(lines: T[] | undefined, ref: string) => lines?.find(l => l.reference?.value === ref)
  const kinds = [...named].map(([ref, text]) => ({ ref, text: text || ref, p: find(po?.lines, ref), r: find(grn?.lines, ref), i: find(invoice?.lines, ref) }))
  for (const { ref, text, p, i } of kinds) add('prix-' + ref, 'Prix', text, {
    purchase_order: cell(pages, 'purchase_order', p?.unit_price, money), invoice: cell(pages, 'invoice', i?.unit_price, money),
  }, ['purchase_order', 'invoice'], f => f.type === 'price_variance' && f.line_reference === ref)
  for (const { ref, text, p, r, i } of kinds) add('quantite-' + ref, 'Quantité', text, {
    purchase_order: cell(pages, 'purchase_order', p?.quantity, short), goods_received_note: cell(pages, 'goods_received_note', r?.quantity_received, short),
    invoice: cell(pages, 'invoice', i?.quantity, short),
  }, ['purchase_order', 'goods_received_note', 'invoice'], f => f.type === 'quantity_over_po' && f.line_reference === ref)
  if (po?.expected_delivery_date || grn?.receipt_date) add('livraison', 'Date de livraison', '', {
    purchase_order: cell(pages, 'purchase_order', po?.expected_delivery_date, date), goods_received_note: cell(pages, 'goods_received_note', grn?.receipt_date, date),
  }, ['purchase_order', 'goods_received_note'], f => f.type === 'late_delivery')
  // Doublon, total faux, ligne sans référence : un contrôle de plus par écart restant.
  for (const f of [...left]) add(f.discrepancy_id, labels[f.type] ?? f.type, f.line_reference ?? '', {}, [], x => x === f)
  return rows
}

/** Pour une liste, où seuls les totaux sont connus : trois pétales, prix, quantité et retard. */
export function summaryPetals(types: number[], status: string): Petal[] {
  const h = status.includes('non justifié') ? 1 : status.includes('justifié') ? 0 : .45
  return [0, 1, 2].map(i => ({ d: types[i] ? Math.min(2, .8 + .3 * types[i]) : 0, h: types[i] ? h : 0 }))
}
