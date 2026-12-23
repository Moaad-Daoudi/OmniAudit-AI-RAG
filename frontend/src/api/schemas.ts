// Généré par build_demo_data.py pour les réponses complètes des services.
export type AmountField = {
  value: string | null
  raw_text: string | null
  confidence: number
  status: "ok" | "uncertain" | "missing" | "invalid"
  evidence: Evidence | null
}
export type CurrencyField = {
  value: string | null
  raw_text: string | null
  confidence: number
  status: "ok" | "uncertain" | "missing" | "invalid"
  evidence: Evidence | null
}
export type DateField = {
  value: string | null
  raw_text: string | null
  confidence: number
  status: "ok" | "uncertain" | "missing" | "invalid"
  evidence: Evidence | null
}
export type Evidence = {
  document_id: string
  page: number
  bbox: [number, number, number, number] | null
  source: "native_text" | "ocr"
}
export type GoodsReceivedNote = {
  document_type: "goods_received_note"
  grn_number: TextField
  receipt_date: DateField
  po_reference: TextField
  supplier: Party
  lines: Array<ReceivedLineItem>
}
export type Invoice = {
  document_type: "invoice"
  invoice_number: TextField
  invoice_date: DateField
  due_date: DateField
  po_reference: TextField
  supplier: Party
  buyer: Party
  currency: CurrencyField
  lines: Array<LineItem>
  totals: Totals
}
export type Issue = {
  code: string
  severity: "info" | "warning" | "error"
  message: string
  field_path: string | null
}
export type LineItem = {
  line_number: number
  reference: TextField
  description: TextField
  quantity: AmountField
  unit: TextField
  unit_price: AmountField
  tax_rate_percent: AmountField
  line_total_excl_tax: AmountField
}
export type PageInfo = {
  number: number
  width: number
  height: number
  text_source: "native_text" | "ocr"
}
export type Party = {
  name: TextField
  tax_id: TextField
  address: TextField
}
export type PurchaseOrder = {
  document_type: "purchase_order"
  po_number: TextField
  po_date: DateField
  expected_delivery_date: DateField
  supplier: Party
  buyer: Party
  currency: CurrencyField
  lines: Array<LineItem>
  totals: Totals
}
export type ReceivedLineItem = {
  line_number: number
  reference: TextField
  description: TextField
  quantity_received: AmountField
  unit: TextField
}
export type TextField = {
  value: string | null
  raw_text: string | null
  confidence: number
  status: "ok" | "uncertain" | "missing" | "invalid"
  evidence: Evidence | null
}
export type Totals = {
  total_excl_tax: AmountField
  total_tax: AmountField
  total_incl_tax: AmountField
}
export type ExtractionResult = {
  schema_version: "0.1"
  document_id: string
  document_type: "invoice" | "purchase_order" | "goods_received_note" | "contract" | "unknown"
  type_confidence: number
  pages: Array<PageInfo>
  document: Invoice | PurchaseOrder | GoodsReceivedNote | null
  issues: Array<Issue>
}
export type AgentTraceEntry = {
  agent_name: string
  status: "ok" | "skipped" | "warning" | "error"
  summary: string
  duration_ms: number
  timestamp: string
}
export type AggregatedEvidence = {
  document_refs: Array<DocumentEvidenceRef>
  contract_citations: Array<ContractCitation>
  unverified_finding_ids: Array<string>
  traceability_ratio: string
}
export type AuditMetadata = {
  rules_version: string
  tolerance_config: Record<string, unknown>
  generated_at: string
}
export type ContractAnalysisItem = {
  discrepancy_id: string
  type: string
  status: "supported_by_clause" | "contradicted_by_clause" | "ambiguous" | "no_relevant_clause"
  extracted_parameters: Record<string, string | number | number>
  citations: Array<ContractCitation>
  reasoning_summary: string
  missing_evidence: Array<string>
  human_validation_required: boolean
}
export type ContractCitation = {
  clause_number: string
  page: number
  quote: string
  chunk_id: string | null
  final_score: number | null
}
export type DocumentEvidenceRef = {
  document_id: string
  page: number
  bbox: Array<number>
}
export type DocumentsRef = {
  invoice_id: string | null
  purchase_order_id: string | null
  goods_received_note_ids: Array<string>
}
export type DraftDispute = {
  requires_human_approval: boolean
  subject: string
  body: string
}
export type Finding = {
  discrepancy_id: string
  type: string
  severity: "low" | "medium" | "high" | "critical"
  line_reference: string | null
  deltas: Record<string, string>
  rule_applied: string
  document_evidence: Array<DocumentEvidenceRef>
  contract_analysis: ContractAnalysisItem | null
  explanation: string
}
export type Investigation = {
  discrepancy_id: string
  steps: Array<{ outil: string; demande: string; resultat: string; refus: boolean; duree_ms: number }>
  abstention: boolean
  duree_ms: number
}
export type AuditReport = {
  schema_version: string
  dossier_id: string
  supplier_id: string | null
  supplier_name: string | null
  contract_id: string | null
  functional_status: "À traiter" | "À vérifier" | "Conforme — à approuver" | "Écart contractuellement justifié" | "Écart non justifié détecté" | "Erreur de traitement"
  risk_level: "low" | "medium" | "high" | "critical"
  assigned_role: "ap_analyst" | "finance_manager"
  human_validation_required: boolean
  executive_summary: string
  documents: DocumentsRef
  findings: Array<Finding>
  contract_penalties: Record<string, Record<string, string>>
  evidence: AggregatedEvidence
  limitations: Array<string>
  draft_dispute: DraftDispute | null
  trace: Array<AgentTraceEntry>
  metadata: AuditMetadata
  investigations?: Array<Investigation>
}
