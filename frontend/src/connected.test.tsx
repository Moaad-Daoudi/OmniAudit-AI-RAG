import { cleanup, configure, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import Connected, { totals } from './Connected'
import type { Health } from './api/http'
import { aiMode } from './System'
import { Synthesis } from './Case'
import { explain } from './findings'
import type { AuditReport } from './api/schemas'
import { amount } from './remote'

// Une machine chargée peut dépasser la seconde d’attente prévue par défaut.
configure({ asyncUtilTimeout: 4000 })

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  sessionStorage.clear()
})

const health = (mode: string) => ({ services: [
  { service: 'documents', disponible: true, delai_ms: 3, lecture: 'ready', ia: { mode: 'aucune' } },
  { service: 'rapprochement', disponible: true, delai_ms: 4, ia: { mode, modele: mode === 'reelle' ? 'qwen3:8b' : null,
    tolerances: { rounding_epsilon: '0.02', price_tolerance_percent: '0.00', qty_tolerance_percent: '0.00', delivery_grace_days: 0 } } },
  { service: 'contrats', disponible: true, delai_ms: 5, ia: { mode, modele: mode === 'reelle' ? 'qwen3:8b' : null } },
] }) as Health

function start(role: string, path: string, mode = 'reelle', change = {}) {
  const permissions = role === 'approbateur' ? ['dossiers:decision'] : ['dossiers:creation', 'dossiers:traitement']
  const item = { id: 'abc', supplier: 'Test', date: '2026-12-20', status: 'À traiter', version: 1,
    risk: null, amount: null, penalty: null, types: [0, 0, 0], fields: 0, uncertain: 0, affectation_id: 'user', documents: [{ id: 'x', type: 'invoice', nom: 'test.pdf' }], ...change }
  const responses: Record<string, unknown> = {
    '/api/v1/sante': health(mode),
    '/api/v1/utilisateurs/me': { id: 'user', email: 'test@local', role, permissions },
    '/api/v1/dossiers': { items: [item], total: 1 },
    '/api/v1/dossiers/abc': item,
    '/api/v1/dossiers/abc/statut': { avertissements: [], avancement: { pieces: 4, attendues: 4 } },
    '/api/v1/dossiers/abc/historique': { decisions: [] },
    '/api/v1/dossiers/abc/rapport': { findings: [], limitations: [] },
    '/api/v1/documents/x/extraction': { document: { lines: [{ quantity: { value: '9', status: 'ok' } }] } },
    '/api/v1/dossiers/abc/decisions': { id: 'd' },
    '/api/v1/dossiers/abc/precedents': { examines: 2, precedents: [{ dossier_id: 'xyz', fournisseur: 'Atlas', decision: 'rejeter',
      motif: 'Avoir demandé.', date: '2026-12-22', points_communs: ['même contrat CTR-1', 'hausse de prix, non admis par le contrat'] }] },
  }
  const request = vi.fn(async (path: string, _init: RequestInit) => {
    const data = responses[path.split('?')[0]]
    return data ? Response.json(data) : new Response(null, { status: 401 })
  })
  vi.stubGlobal('fetch', request)
  sessionStorage.setItem('connected_role', role)
  render(<MemoryRouter initialEntries={[path]}><Connected/></MemoryRouter>)
  return request
}
async function open(role: string) {
  const request = start(role, '/dossiers/abc')
  await screen.findByText('Test')
  return request
}

it.each(['analyste', 'admin'])('autorise le traitement sans décision pour %s', async role => {
  await open(role)
  fireEvent.click(screen.getByRole('button', { name: 'Pièces' }))
  expect(screen.getByText('Relancer le contrôle')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Décision' }))
  expect(screen.queryByLabelText('Motif obligatoire')).toBeNull()
  // Dernière étape : rien ne ramène au début.
  expect(screen.getAllByRole('button', { name: /^(Table d’audit|Pièces|Rapport et courrier|Décision)$/ })).toHaveLength(4)
})
it('réserve la revue à l’approbateur et transmet le champ extrait avec sa valeur initiale', async () => {
  const request = await open('approbateur')
  expect(screen.queryByText(/ancer le contrôle/)).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Décision' }))
  fireEvent.click(screen.getByText('Ajouter des corrections'))
  fireEvent.change(await screen.findByPlaceholderText('Nouvelle valeur'), { target: { value: '10' } })
  expect((await screen.findByText('« Avoir demandé. »')).closest('li')!.textContent).toContain('hausse de prix, non admis par le contrat')
  fireEvent.click(screen.getByRole('radio', { name: /Demander une vérification/ }))
  fireEvent.change(screen.getByLabelText('Motif obligatoire'), { target: { value: 'À confirmer' } })
  fireEvent.click(screen.getByText(/Enregistrer la décision/))
  await waitFor(() => {
    const post = request.mock.calls.find(([url]) => url.endsWith('/decisions'))
    expect(JSON.parse(String(post?.[1].body))).toMatchObject({
      version: 1, motif: 'À confirmer', decision: 'demander_verification',
      corrections: [{ document_id: 'x', field_path: 'lines.0.quantity', ancienne: '9', nouvelle: '10' }],
    })
  })
})

it.each(['analyste', 'approbateur', 'admin'])('ne montre chaque page qu’une fois dans le menu de %s', async role => {
  start(role, '/cockpit')
  const menu = await screen.findByRole('navigation', { name: 'Menu principal' })
  const links = [...menu.querySelectorAll('a')].map(a => a.getAttribute('href'))
  expect(new Set(links).size).toBe(links.length)
  expect(links).toContain('/cockpit')
  // Le bouton attend les droits du compte, qui arrivent après le menu.
  await waitFor(() => expect(!!screen.queryByRole('link', { name: 'Nouveau dossier' })).toBe(role !== 'approbateur'))
})
it('garde le menu quand une page ne peut pas s’afficher', async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  start('analyste', '/cockpit', 'reelle', { types: undefined })
  expect((await screen.findByRole('alert')).textContent).toContain('Vos dossiers sont intacts')
  expect(screen.getByRole('link', { name: 'Nouveau dossier' })).toBeTruthy()
  vi.restoreAllMocks()
})
it('affiche les seuils communiqués par le service d’audit', async () => {
  start('approbateur', '/regles')
  expect(await screen.findByText('0,02')).toBeTruthy()
  expect(screen.queryByText(/3,00/)).toBeNull()
})
it('prévient quand l’IA est simulée', async () => {
  start('admin', '/sante', 'simulee')
  await screen.findByText('Règles + modèle LiLT entraîné')
  expect(await screen.findByText(/réponses de l’IA sont simulées/)).toBeTruthy()
  expect(screen.queryByText(/IA réelle/)).toBeNull()
})
it('n’annonce l’IA réelle que si tous les services le confirment', () => {
  expect(aiMode(health('reelle')).label).toBe('IA réelle, qwen3:8b')
  const mixed = health('reelle')
  mixed.services[2].ia.mode = 'inconnue'
  expect(aiMode(mixed).label).toBe('Mode IA inconnu')
  mixed.services[1].ia.mode = 'simulee'
  expect(aiMode(mixed).label).toBe('IA simulée')
  mixed.services[0].disponible = false
  expect(aiMode(mixed).label).toBe('Service arrêté')
})

it('affiche les euros sans remplacer les montants absents ou les autres devises', () => {
  const row = { amount: 356220, devise: 'EUR' }
  expect(amount(row, 'symbol')).toBe('3\u202f562,20\u00a0€')
  expect(amount({ ...row, amount: 0 }, 'symbol')).toBe('0,00\u00a0€')
  expect(amount({ ...row, amount: null }, 'symbol')).toBe('Non disponible')
  expect(amount({ ...row, devise: 'MAD' }, 'symbol')).toBe('3\u202f562,20 MAD')
})

it('totalise chaque devise séparément', () => {
  const rows = [{ amount: 10000, devise: 'EUR' }, { amount: 5000, devise: 'EUR' }, { amount: 20000, devise: 'MAD' }, { amount: null, devise: null }]
  expect(totals(rows)).toBe('150,00\u00a0€\n200,00 MAD')
  expect(totals([])).toBe('—')
})

it('explique les écarts en français et garde le texte du service sinon', () => {
  const f = (type: string, deltas: Record<string, string>) => ({ type, deltas, line_reference: 'A-1', explanation: 'Service text.' }) as never
  expect(explain(f('quantity_over_po', { invoiced_quantity: '110', admissible_quantity: '100', delta_quantity: '10' })))
    .toBe('Référence A-1 : 110 unités facturées pour 100 admissibles, soit 10 de trop.')
  expect(explain(f('late_delivery', { delay_days: '5', expected_delivery_date: '2026-11-23', actual_delivery_date: '2026-11-28' })))
    .toBe('Livraison reçue le 28/11/2026, prévue le 23/11/2026 : 5 jours de retard.')
  expect(explain(f('duplicate_invoice', {}))).toBe('Service text.')
})

it('demande un compte quand la plateforme est ouverte depuis un autre poste', async () => {
  const user = { id: 'user', email: 'approbateur@local', role: 'approbateur', permissions: ['dossiers:decision'] }
  let open = false
  vi.stubGlobal('fetch', vi.fn(async (path: string, init: RequestInit) => {
    if (path === '/auth/login') {
      open = JSON.parse(String(init.body)).password === 'fictif'
      return open ? Response.json({ access_token: 'test', expires_in: 3600 }) : new Response(null, { status: 401 })
    }
    if (!open || !new Headers(init.headers).has('Authorization')) return new Response(null, { status: 401 })
    return Response.json(path.endsWith('/me') ? user : path.endsWith('/sante') ? health('reelle') : { items: [], total: 0 })
  }))
  render(<MemoryRouter initialEntries={['/cockpit']}><Connected/></MemoryRouter>)
  const enter = (password: string) => {
    fireEvent.change(screen.getByLabelText('Mot de passe'), { target: { value: password } })
    fireEvent.click(screen.getByRole('button', { name: 'Se connecter' }))
  }
  fireEvent.change(await screen.findByLabelText('E-mail'), { target: { value: 'approbateur@local' } })
  expect(screen.queryByRole('navigation')).toBeNull()
  enter('faux')
  expect((await screen.findByRole('alert')).textContent).toContain('incorrect')
  enter('fictif')
  expect(await screen.findByRole('navigation', { name: 'Menu principal' })).toBeTruthy()
  // Le rôle vient du compte : il ne se choisit plus dans le menu.
  expect(screen.queryByLabelText('Rôle')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Se déconnecter' }))
  expect(await screen.findByLabelText('Mot de passe')).toBeTruthy()
})

it('n’attribue pas la synthèse simulée à une IA', () => {
  const report = (model_info: string) => ({ executive_summary: 'Trois écarts.', metadata: { tolerance_config: { model_info } } }) as unknown as AuditReport
  const { rerender, container } = render(<Synthesis report={report('fake-llm')}/>)
  expect(container.textContent).toBe('')
  rerender(<Synthesis report={report('ollama:qwen2.5:7b')}/>)
  expect(screen.getByText('Trois écarts.')).toBeTruthy()
  expect(screen.getByText(/Rédigée avec qwen2.5:7b/)).toBeTruthy()
})

it('filtre sans bouton, garde le compte des autres statuts et ouvre un dossier par sa ligne', async () => {
  const row = (id: string, supplier: string, status: string, amount: number) => ({ id, supplier, status, amount, date: '2026-12-20', devise: 'MAD', contrat: 'C-' + id,
    version: 1, risk: null, penalty: null, types: [0, 0, 0], fields: 0, uncertain: 0, affectation_id: 'user' })
  const rows = [row('a', 'Zellige', 'À vérifier', 900), row('b', 'Atlas', 'À traiter', 200), row('c', 'Cèdre', 'À vérifier', 500)]
  const request = vi.fn(async (path: string, _init: RequestInit) => Response.json(path.includes('/utilisateurs/me') ? { id: 'user', email: 't@local', role: 'analyste', permissions: [] }
    : path.includes('/sante') ? health('reelle') : { items: rows, total: 3 }))
  vi.stubGlobal('fetch', request)
  render(<MemoryRouter initialEntries={['/dossiers']}><Connected/></MemoryRouter>)
  const names = () => [...document.querySelectorAll('.case-link b')].map(b => b.textContent)
  await waitFor(() => expect(names()).toEqual(['Zellige', 'Atlas', 'Cèdre']))
  fireEvent.click(screen.getByRole('button', { name: 'Montant HT' }))
  expect(names()).toEqual(['Atlas', 'Cèdre', 'Zellige'])
  fireEvent.click(screen.getByRole('button', { name: /2 ?À vérifier/ }))
  expect(names()).toEqual(['Cèdre', 'Zellige'])
  expect(screen.getByRole('button', { name: /1 ?À traiter/ })).toBeTruthy()
  fireEvent.change(screen.getByLabelText('Fournisseur'), { target: { value: 'Atl' } })
  await waitFor(() => expect(request.mock.calls.some(([url]) => url.includes('fournisseur=Atl') && !url.includes('statut='))).toBe(true))
  fireEvent.click(screen.getByText('Cèdre').closest('tr')!.lastElementChild!)
  await waitFor(() => expect(request.mock.calls.some(([url]) => url.endsWith('/dossiers/c'))).toBe(true))
})
