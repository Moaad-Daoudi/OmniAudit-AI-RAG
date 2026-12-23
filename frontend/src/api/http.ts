import type { AuditReport, ExtractionResult } from './schemas'
import type { Row } from './index'

export type Account = { id: string; email: string; role: 'admin' | 'analyste' | 'approbateur'; permissions: string[] }
export type Summary = Omit<Row, 'risk' | 'amount' | 'penalty'> & {
  risk: Row['risk'] | null
  amount: number | null
  penalty: number | null
  devise: string | null
  contrat: string | null
  affectation_id: string
  version: number
  obsolete: boolean
  pieces?: Kind[]
}
export type ServiceHealth = {
  service: 'documents' | 'rapprochement' | 'contrats'
  disponible: boolean
  delai_ms: number | null
  lecture?: 'off' | 'loading' | 'ready' | 'failed' | null
  ia: {
    mode: 'reelle' | 'simulee' | 'inconnue' | 'aucune'
    modele?: string | null
    embeddings?: string | null; reclassement?: boolean; affine?: boolean
    agent?: boolean
    tolerances?: {
      rounding_epsilon?: string
      price_tolerance_percent?: string
      qty_tolerance_percent?: string
      delivery_grace_days?: number
    }
  }
}
export type Health = {
  services: ServiceHealth[]
  base?: { disponible: boolean; delai_ms: number }
  stockage?: { disponible: boolean; libre_go: number | null }
}
export const pieces = {
  invoice: 'Facture', purchase_order: 'Bon de commande',
  goods_received_note: 'Bon de réception', contract: 'Contrat',
}
export type Kind = keyof typeof pieces
export type Piece = { id: string; type: Kind; nom: string }
export type Detail = Summary & { documents: Piece[] }
type Progress = {
  statut: Summary['status']
  avancement: { pieces: number; attendues: number; etape: string | null }
  avertissements: string[]
  lecture?: { id: string; lues: number; a_verifier: number; duree_ms: number | null }[]
  erreur: string | null
}
export const choices = {
  approuver: 'Approuver', rejeter: 'Rejeter', demander_verification: 'Demander une vérification',
}
export type Correction = { document_id: string; field_path: string; ancienne: string | null; nouvelle: string }
export type Review = { decision: keyof typeof choices; motif: string; corrections: Correction[] }
export type Precedent = { dossier_id: string; fournisseur: string; decision: Review['decision']; motif: string; date: string; points_communs: string[] }
/** Combien de décisions humaines vont dans le sens de l’audit. */
export type Agreement = { decisions: number; comparables: number; suivies: number
  contraires: { dossier_id: string; fournisseur: string; statut: Summary['status']; decision: Review['decision']; motif: string }[] }
type History = { decisions: (Review & { id: string; report_version: number; created_at: string; user_id: string })[] }
type Event = { id: string; action: string; dossier_id: string | null; user_id: string; created_at: string; fournisseur: string | null; contrat: string | null; personne: string | null }
type Page<T> = { items: T[]; page: number; page_size: number; total: number }
type Filters = Record<string, string>
const root = '/api/v1'
const dossier = (id: string) => root + '/dossiers/' + encodeURIComponent(id)
const documentPath = (id: string) => root + '/documents/' + encodeURIComponent(id)
const json = (body: unknown) => ({
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
})
const unavailable = 'Plateforme locale indisponible. Vérifiez les services puis réessayez.'
const expired = 'Session expirée ou invalide. Reconnectez-vous.'

export type Interval = [low: number, high: number]
export type Reading = {
  accuracy_pct: number; precision_pct: number; recall_pct: number; f1_pct: number; f1_interval_pct: Interval
  whole_invoice_pct: number; whole_invoice_interval_pct: Interval; wrong: number; flagged_wrong: number; invented: number
  by_field_pct: Record<string, number>; by_image_pct: Record<string, number>; by_known_pct: Record<string, number>
}
type SearchMode = Record<'recall_at_1_pct' | 'recall_at_3_pct' | 'recall_at_5_pct' | 'mrr' | 'evidence_pct', number>
type Count = { justes: number; total: number }
export type AgentScore = { verdict: Count; justifie_a_tort: number; article: Count; penalite: Count; duree_mediane_s: number; familles: Record<string, Count> }
export type AgentMeasure = { date: string; modele: string; contrats: number; dossiers: number; ecarts: number; scores: Record<'etapes_fixes' | 'agent', AgentScore>
  passages_agent: { verdict: Count; justifie_a_tort: number }[] }
export type RealMode = Record<'top_1_pct' | 'top_3_pct' | 'top_4_pct' | 'median_seconds', number>
export type RealAnswers = Record<'right_passage_cited_pct' | 'other_passage_cited_pct' | 'wrongly_refused_pct' | 'rightly_refused_pct' | 'failed' | 'median_seconds', number>
export type RealSearch = { date: string; model: string; groups: Record<'vrais_contrats_en' | 'vrais_contrats_fr' | 'equipe_fr', {
  questions: number; answered: number; contracts: number | null; reranking_fixes: number; reranking_breaks: number
  modes: Record<'vector' | 'keyword' | 'hybrid' | 'reranked', RealMode>; answers: RealAnswers | null }> }
export type AgentVariant = { modele: string; raisonnement: boolean; avec_controle: AgentScore; sans_controle: AgentScore
  effet_du_controle: { repares: number; abimes: number } }
export type AgentStudy = { date: string; dossiers: number; ecarts: number; configurations: Record<string, AgentVariant> }
/** L’assistant, avec puis sans ses contrôles, sur les mêmes questions. */
export type AssistantScore = { toutes: Count; avec_reponse: Count; a_refuser: Count; fausses: number; refus_a_tort: number; source: Count
  duree_mediane_s: number; duree_max_s: number; familles: Record<string, Count>; passages: { toutes: Count; fausses: number; refus_a_tort: number }[] }
export type AssistantMeasure = { date: string; modele: string; dossiers: number; contrats: number; questions: number
  configurations: Partial<Record<'plateforme' | 'sans_lecture_anticipee' | 'sans_relecteur' | 'sans_controle', AssistantScore>> }
export type Bilingual = { date: string; model: string; contracts: number; questions: number; answered: number
  methods: Record<string, RealMode & { fixes: number; breaks: number; by_topic_pct: Record<'sujets_appris' | 'sujets_reserves', number>; answers: RealAnswers | null }> }
export type Quality = {
  lecture: { date: string; documents: number; recall_gain_pct: number; recall_gain_interval_pct: Interval; model_median_seconds: number
    rules: Reading; both: Reading } | null
  entrainement: { train_documents: number; validation_documents: number; layouts: string[]
    history: { epoch: number; loss: number; exact_pct: number }[] } | null
  recherche: { date: string; questions: number; answerable: number; modes: Record<'vector' | 'keyword' | 'hybrid', SearchMode> } | null
  recherche_reelle: RealSearch | null
  agent: AgentMeasure | null
  /** Un second jeu, écrit après la première mesure : l’agent d’aujourd’hui, puis celui de la première mesure. */
  agent_verifie?: AgentMeasure | null
  agent_verifie_avant?: AgentMeasure | null
  etude_agent: AgentStudy | null
  recherche_traduite: Bilingual | null
  assistant: AssistantMeasure | null
  assistant_avant?: AssistantMeasure | null
  reponses: { model: string; date: string; scores: { questions: number; answered_with_right_clause_pct: number
    correct_refusals_pct: number; failed_generations: number; median_seconds: number } }[]
}

export type Contract = { id: string; fournisseur: string; document_id: string; nom: string }
export type Zone = { left: number; top: number; width: number; height: number }

/** Une preuve que l’assistant a ouverte, telle que la personne peut la relire. */
export type Source = {
  id: string; genre: 'contrat' | 'piece' | 'dossier' | 'liste' | 'historique' | 'calcul' | 'regle' | 'courrier'
  titre: string; texte: string; extraits: string[]; dossier_id: string | null; piece_id: string | null
  contrat: string | null; article: string | null; page: number | null; zones: Zone[]
}
export type Scope = { dossier?: string; contrat?: string }
export type Reply = {
  question: string; trouve: boolean; reponse: string; motif: string | null; sources: Source[]; consultees: Source[]
  courrier: { dossier_id: string; objet: string; corps: string } | null
  etapes: { outil: string; demande: string; resultat: string; refus: boolean; duree_ms: number }[]
  modele: string; duree_ms: number
}

/** La plateforme demande un compte : elle est ouverte depuis un autre poste. */
export class SignInNeeded extends Error {}

export class HttpApi {
  private token = ''
  private role: Account['role'] = 'analyste'
  private timer?: number
  constructor(private onExpire: (message: string) => void = () => {}) {}

  setRole(role: Account['role']) {
    this.role = role
  }

  async switchRole(role: Account['role']) {
    this.role = role
    return await this.read<Account>(root + '/utilisateurs/me')
  }

  logout() {
    window.clearTimeout(this.timer)
    this.token = ''
  }

  private expire() {
    this.logout()
    this.onExpire(expired)
  }

  private async request(path: string, init: RequestInit = {}) {
    const login = path === '/auth/login'
    const token = this.token
    const headers = new Headers(init.headers)
    if (!login && token) headers.set('Authorization', 'Bearer ' + token)
    else if (!login) headers.set('X-Demo-Role', this.role)
    let response: Response
    try {
      response = await fetch(path, { ...init, headers, credentials: 'omit', cache: 'no-store', redirect: 'error' })
    } catch {
      throw Error(unavailable)
    }
    if (!login && token && token !== this.token) throw Error(expired)
    if (response.status === 401) {
      if (!login && token) this.expire()
      if (login) throw Error('E-mail ou mot de passe incorrect.')
      throw new SignInNeeded(expired)
    }
    if (!response.ok) {
      const data = await response.json().catch(() => null)
      throw Error(data?.message || unavailable)
    }
    return response
  }

  private async read<T>(path: string, init?: RequestInit): Promise<T> {
    const response = await this.request(path, init)
    return response.json().catch(() => { throw Error('Réponse illisible. Réessayez.') })
  }

  async login(email: string, password: string) {
    this.logout()
    const auth = await this.read<{ access_token: string; expires_in: number }>('/auth/login', json({ email, password }))
    this.token = auth.access_token
    this.timer = window.setTimeout(() => this.expire(), auth.expires_in * 1000)
    try {
      return await this.read<Account>(root + '/utilisateurs/me')
    } catch (error) {
      this.logout()
      throw error
    }
  }

  async portfolio(filters: Filters = {}) {
    const rows: Summary[] = []
    for (let page = 1; ; page++) {
      const query = new URLSearchParams({ ...filters, page: String(page), page_size: '100' })
      const result = await this.read<Page<Summary>>(root + '/dossiers?' + query)
      rows.push(...result.items)
      if (!result.items.length || rows.length >= result.total) return rows
    }
  }

  health() {
    return this.read<Health>(root + '/sante')
  }

  quality() {
    return this.read<Quality>(root + '/qualite')
  }

  agreement() {
    return this.read<Agreement>(root + '/qualite/accord')
  }

  precedents(id: string) {
    return this.read<{ examines: number; precedents: Precedent[] }>(dossier(id) + '/precedents')
  }

  contracts() {
    return this.read<Contract[]>(root + '/contrats')
  }

  assistant(question: string, scope: Scope, echanges: { question: string; reponse: string }[]) {
    return this.read<Reply>(root + '/assistant', json({ question, ...scope, echanges }))
  }

  journal(filters: Filters, page: number) {
    const query = new URLSearchParams({ ...filters, page: String(page) })
    return this.read<Page<Event>>(root + '/journal?' + query)
  }

  create(body: { fournisseur: string; contrat: string; affectation_id?: string }) {
    return this.read<{ id: string }>(root + '/dossiers', json(body))
  }

  upload(id: string, kind: Kind, file: File) {
    const body = new FormData()
    body.set('type_document', kind)
    body.set('file', file)
    return this.read<{ message: string | null }>(dossier(id) + '/documents', { method: 'POST', body })
  }

  audit(id: string) {
    return this.read<{ id: string | null; avertissements: string[] }>(dossier(id) + '/rapprochements', { method: 'POST' })
  }

  async detail(id: string) {
    const [item, progress, history] = await Promise.all([
      this.read<Detail>(dossier(id)),
      this.read<Progress>(dossier(id) + '/statut'),
      this.read<History>(dossier(id) + '/historique'),
    ])
    const report = item.version && !item.obsolete
      ? await this.read<AuditReport>(dossier(id) + '/rapport?version=' + item.version) : null
    return { item, progress, history, report }
  }

  extraction(id: string) {
    return this.read<ExtractionResult>(documentPath(id) + '/extraction')
  }

  decide(id: string, version: number, key: string, review: Review) {
    return this.read<{ id: string }>(dossier(id) + '/decisions', json({
      ...review, version, idempotency_key: key,
    }))
  }

  async pdf(id: string) {
    return (await this.request(documentPath(id) + '/pdf')).blob()
  }

  async page(id: string, number: number) {
    return (await this.request(documentPath(id) + '/pages/' + number)).blob()
  }

  async export(id: string, version: number, format: 'json' | 'csv') {
    return (await this.request(dossier(id) + '/export?format=' + format + '&version=' + version)).blob()
  }

  users(page = 1, pageSize = 50) {
    return this.read<Page<Account & { active: boolean }>>(
      root + `/utilisateurs?page=${page}&page_size=${pageSize}`,
    )
  }

  updateUserRole(userId: string, role: Account['role']) {
    return this.read<Account & { active: boolean }>(
      root + `/utilisateurs/${encodeURIComponent(userId)}/roles`,
      { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ role }) },
    )
  }
}
