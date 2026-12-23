import type { ExtractionResult, Issue, TextField } from './api/schemas'

type Status = TextField['status']
export type ReadField = {
  path: string
  label: string
  shown: string
  status: Status
  reason: string | null
  page: number | null
  box: { left: number; top: number; width: number; height: number } | null
}

export const names: Record<string, string> = {
  invoice_number: 'N° de facture', invoice_date: 'Date de facture', due_date: 'Échéance',
  po_reference: 'Bon de commande', po_number: 'N° de commande', po_date: 'Date de commande',
  expected_delivery_date: 'Livraison prévue', grn_number: 'N° de réception', receipt_date: 'Date de réception',
  'supplier.name': 'Fournisseur', 'supplier.tax_id': 'Identifiant du fournisseur', 'supplier.address': 'Adresse du fournisseur',
  'buyer.name': 'Acheteur', 'buyer.tax_id': 'Identifiant de l’acheteur', 'buyer.address': 'Adresse de l’acheteur',
  currency: 'Devise', 'totals.total_excl_tax': 'Total HT', 'totals.total_tax': 'TVA', 'totals.total_incl_tax': 'Total TTC',
  reference: 'Référence', description: 'Désignation', quantity: 'Quantité', quantity_received: 'Quantité reçue', unit: 'Unité',
  unit_price: 'Prix unitaire', tax_rate_percent: 'Taux de TVA', line_total_excl_tax: 'Total de la ligne',
}

const reasons: Record<string, string> = {
  readings_disagree: 'Les règles et le modèle ont lu deux valeurs différentes.',
  low_confidence: 'Texte difficile à lire sur le document.',
  ocr_correction: 'Un caractère a été corrigé pendant la lecture.',
  ambiguous_value: 'Cette valeur peut se lire de deux façons.',
  model_proposed_value: 'Valeur proposée par le modèle de langage.',
  column_guessed: 'Le titre de la colonne n’est pas connu.',
  label_guessed: 'Le libellé imprimé n’est pas connu.',
  date_order: 'Cette date ne suit pas l’ordre attendu.',
  line_total_mismatch: 'Le total de la ligne ne correspond pas au calcul.',
  subtotal_mismatch: 'La somme des lignes ne donne pas ce total.',
  tax_mismatch: 'La TVA ne correspond pas aux lignes.',
  total_mismatch: 'HT + TVA ne donne pas le total TTC.',
  unparsable_amount: 'Ce texte n’est pas un montant lisible.',
  unparsable_date: 'Ce texte n’est pas une date lisible.',
  unknown_currency: 'Cette devise n’est pas reconnue.',
}

export const states: Record<Status, { label: string; tone: string }> = {
  ok: { label: 'Lu', tone: 'green' },
  uncertain: { label: 'À vérifier', tone: 'amber' },
  invalid: { label: 'Illisible', tone: 'red' },
  missing: { label: 'Non trouvé', tone: 'grey' },
}

const isField = (node: unknown): node is TextField =>
  !!node && typeof node === 'object' && 'status' in node && 'raw_text' in node

/** Champs dans l’ordre du document, avec leur zone en pourcentage de la page. */
export function readFields(result: ExtractionResult): ReadField[] {
  const fields: ReadField[] = []
  const why = (path: string) => {
    const issues = result.issues.filter((i: Issue) => i.field_path === path)
    const other = issues.find(i => i.code === 'readings_disagree')?.message.match(/ and as '(.*)' by the rules/)?.[1]
    if (other) return `Autre lecture : « ${other} ». Les règles et le modèle ne sont pas d’accord.`
    const codes = issues.map(i => i.code)
    return reasons[codes.find(c => c in reasons) ?? ''] ?? null
  }
  function visit(node: unknown, path: string, prefix: string) {
    if (Array.isArray(node)) {
      node.forEach((line, i) => visit(line, `${path}[${i}]`, `Ligne ${i + 1} · `))
    } else if (isField(node)) {
      const key = path.replace(/^document\./, '').replace(/^lines\[\d+\]\./, '')
      const box = node.evidence?.bbox
      const page = result.pages.find(p => p.number === node.evidence?.page)
      fields.push({
        path, label: prefix + (names[key] ?? key), status: node.status, reason: node.status === 'ok' ? null : why(path),
        shown: node.raw_text ?? node.value ?? '—', page: node.evidence?.page ?? null,
        box: box && page ? {
          left: 100 * box[0] / page.width, top: 100 * box[1] / page.height,
          width: 100 * (box[2] - box[0]) / page.width, height: 100 * (box[3] - box[1]) / page.height,
        } : null,
      })
    } else if (node && typeof node === 'object') {
      for (const [key, value] of Object.entries(node)) visit(value, `${path}.${key}`, prefix)
    }
  }
  visit(result.document, 'document', '')
  return fields
}
