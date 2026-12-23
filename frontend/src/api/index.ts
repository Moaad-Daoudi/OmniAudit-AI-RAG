import type { AuditReport, ExtractionResult, GoodsReceivedNote, Invoice, PurchaseOrder } from './schemas'

export interface Row {
  id: string
  supplier: string
  date: string
  status: AuditReport['functional_status']
  risk: AuditReport['risk_level']
  amount: number // centimes HT
  penalty: number // points de base
  uncertain: number
  fields: number
  types: number[]
}
/** Dossier montré sur l'accueil : les vraies réponses des services, enregistrées par build_demo_data.py. */
export interface Portfolio {
  report: AuditReport
  docs: {
    invoice: ExtractionResult & { document: Invoice }
    purchase_order: ExtractionResult & { document: PurchaseOrder }
    goods_received_note: ExtractionResult & { document: GoodsReceivedNote }
  }
}

export async function demoPortfolio() {
  const data = (await import('../data/demo.json')).default
  if (Object.values(data.docs).some(d => !d.document || !d.pages.length)
    || data.report.findings.some(f => !f.contract_analysis?.citations.length || !f.document_evidence.length))
    throw Error('Dossier de démonstration incomplet. Régénérez les données.')
  // Le JSON importé élargit les unions littérales et les tuples de coordonnées.
  return data as unknown as Portfolio
}
