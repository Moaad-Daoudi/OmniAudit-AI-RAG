import type { Portfolio } from './api'
import type { ExtractionResult, GoodsReceivedNote, Invoice, PurchaseOrder, TextField } from './api/schemas'
import { readFields } from './fields'

/** Chaque pièce garde la même couleur partout, comme les feuillets d’une liasse autocopiante. */
export const tints = {
  purchase_order: { paper: '#ffd94f', strip: '#f0b400' },
  goods_received_note: { paper: '#93e6cf', strip: '#2fbf9c' },
  invoice: { paper: '#ffa9c2', strip: '#f2648d' },
  contract: { paper: '#5b2277', strip: '#7d3a9e' },
} as const
export type LeafKey = keyof typeof tints
export type PageKey = Exclude<LeafKey, 'contract'>
export const order: PageKey[] = ['purchase_order', 'goods_received_note', 'invoice']

/** Une zone de la page, en fractions de sa largeur et de sa hauteur. */
export type Mark = { x: number; y: number; w: number; h: number }
export type Leaf = { key: PageKey; title: string; number: string; src: string; aspect: number; crop: number; boxes: Mark[] }
export type Thread = { id: string; label: string; off: boolean; stops: { key: PageKey; mark: Mark; value: string }[] }
export type Clause = { article: string; page: number; quote: string }
export type Read = {
  purchase_order: ExtractionResult & { document: PurchaseOrder }
  goods_received_note: ExtractionResult & { document: GoodsReceivedNote }
  invoice: ExtractionResult & { document: Invoice }
}

const titles: Record<PageKey, string> = { purchase_order: 'Bon de commande', goods_received_note: 'Bon de réception', invoice: 'Facture' }
const numbers = { purchase_order: 'po_number', goods_received_note: 'grn_number', invoice: 'invoice_number' } as const

export function markOf(field: TextField | null | undefined, result: ExtractionResult): Mark | null {
  const { bbox, page } = field?.evidence ?? {}
  const size = result.pages[0]
  if (!bbox || page !== 1 || !size) return null
  return { x: bbox[0] / size.width, y: bbox[1] / size.height, w: (bbox[2] - bbox[0]) / size.width, h: (bbox[3] - bbox[1]) / size.height }
}

/** La page est coupée sous la dernière valeur lue : le bas d’une facture est souvent vide. */
export function leaf(key: PageKey, result: Read[PageKey], src: string): Leaf {
  const boxes = readFields(result).filter(f => f.box && f.page === 1).map(({ box }) =>
    ({ x: box!.left / 100, y: box!.top / 100, w: box!.width / 100, h: box!.height / 100 }))
  const { width, height } = result.pages[0]
  const document = result.document as unknown as Record<string, TextField | undefined>
  return {
    key, src, boxes, title: titles[key], number: document[numbers[key]]?.value ?? '',
    aspect: width / height, crop: Math.min(1, Math.max(.4, ...boxes.map(b => b.y + b.h + .035))),
  }
}

/** Relie la même valeur d’une pièce à l’autre. Un fil est « rompu » quand les valeurs lues diffèrent. */
export function threads(read: Read): Thread[] {
  const find = <T extends { reference?: TextField | null }>(lines: T[], reference: string) => lines.find(l => l.reference?.value === reference)
  const { purchase_order: po, goods_received_note: grn, invoice } = read
  return invoice.document.lines.flatMap(line => {
    const reference = line.reference?.value
    if (!reference) return []
    const ordered = find(po.document.lines, reference), received = find(grn.document.lines, reference)
    const build = (label: string, fields: [PageKey, TextField | null | undefined][]) => {
      const stops = fields.flatMap(([key, field]) => {
        const mark = markOf(field, read[key])
        return mark && field?.value != null ? [{ key, mark, value: field.value }] : []
      })
      if (stops.length < 2) return []
      return [{ id: label + reference, label: `${label} · ${reference}`, stops, off: new Set(stops.map(s => Number(s.value))).size > 1 }]
    }
    return [
      ...build('Quantité', [['purchase_order', ordered?.quantity], ['goods_received_note', received?.quantity_received], ['invoice', line.quantity]]),
      ...build('Prix unitaire', [['purchase_order', ordered?.unit_price], ['invoice', line.unit_price]]),
    ]
  })
}

export function demoLiasse({ docs, report }: Portfolio) {
  const clauses: Clause[] = report.findings.flatMap(f => f.contract_analysis!.citations.map(c => ({ article: c.clause_number, page: c.page, quote: c.quote })))
  return {
    leaves: order.map(key => leaf(key, docs[key], `/evidence/${key}-1.png`)),
    threads: threads(docs), clauses, contract: report.contract_id ?? '',
  }
}
