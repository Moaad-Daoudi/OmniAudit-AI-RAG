import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import extraction from '../../evaluation/results/extraction_layout_fr.json'
import agent from '../../evaluation/results/agent.json'
import real from '../../evaluation/results/search_real_contracts.json'
import search from '../../evaluation/results/search_modes.json'
import training from '../../evaluation/results/training_lilt_fr.json'
import type { HttpApi } from './api/http'
import Parcours from './Parcours'
import Quality from './Quality'

// L’étude de l’agent s’affiche dès que son résultat existe.
const [assistant] = Object.values(import.meta.glob('../../evaluation/results/assistant.json', { eager: true, import: 'default' }))
const [bilingual] = Object.values(import.meta.glob('../../evaluation/results/search_bilingual.json', { eager: true, import: 'default' }))
const [study] = Object.values(import.meta.glob('../../evaluation/results/agent_study.json', { eager: true, import: 'default' }))

afterEach(cleanup)

const show = (api: unknown, screenOf: (api: HttpApi) => React.ReactNode, path = '/') =>
  render(<MemoryRouter initialEntries={[path]}>{screenOf(api as HttpApi)}</MemoryRouter>)

it('affiche les mesures du dépôt sans les modifier', async () => {
  const model = { model: 'qwen2.5:7b', date: '2026-12-22', scores: { questions: 47, answered_with_right_clause_pct: 97.5, correct_refusals_pct: 100, failed_generations: 0, median_seconds: 2 } }
  const quality = async () => ({ lecture: extraction, entrainement: training, recherche: search, recherche_reelle: real, agent, etude_agent: study ?? null, assistant: assistant ?? null, recherche_traduite: bilingual ?? null, reponses: [model] })
  const agreement = async () => ({ decisions: 5, comparables: 4, suivies: 3, contraires: [{ dossier_id: 'abc', fournisseur: 'Atlas', statut: 'Écart non justifié détecté', decision: 'approuver', motif: 'Accord écrit du directeur.' }] })
  show({ quality, agreement }, api => <Quality api={api}/>)
  const fr = (n: number) => n.toLocaleString('fr-FR', { minimumFractionDigits: 1, maximumFractionDigits: 1 }) + ' %'
  expect((await screen.findAllByText(fr(extraction.both.recall_pct))).length).toBeGreaterThan(0)
  expect(screen.getByText(new RegExp('contre ' + fr(extraction.rules.recall_pct)))).toBeTruthy()
  expect(screen.getAllByText(fr(search.modes.hybrid.recall_at_1_pct)).length).toBeGreaterThan(0)
  expect(screen.getAllByText(fr(real.groups.vrais_contrats_fr.modes.reranked.top_1_pct)).length).toBeGreaterThan(0)
  expect(screen.getAllByText('qwen2.5:7b').length).toBeGreaterThan(0)
  expect(screen.getByRole('heading', { name: 'Étude de l’agent' })).toBeTruthy()
  expect(screen.getByRole('heading', { name: 'Assistant' })).toBeTruthy()
  expect(!!screen.queryByRole('heading', { name: 'Affinage et traduction de la question' })).toBe(!!bilingual)
  expect(await screen.findByText('« Accord écrit du directeur. »')).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Accord avec les personnes' }).getAttribute('href')).toBe('#accord')
  const { verdict } = agent.scores.agent
  expect(screen.getAllByText(`${verdict.justes} sur ${verdict.total}`).length).toBeGreaterThan(0)
})
it('dit qu’une mesure manque au lieu d’inventer un chiffre', async () => {
  const quality = async () => ({ lecture: null, entrainement: null, recherche: null, recherche_reelle: null, agent: null, etude_agent: null, assistant: null, recherche_traduite: null, reponses: [] })
  const agreement = async () => ({ decisions: 0, comparables: 0, suivies: 0, contraires: [] })
  const { container } = show({ quality, agreement }, api => <Quality api={api}/>)
  expect(await screen.findAllByText('Mesure absente de ce poste.')).toHaveLength(8)
  expect(await screen.findByText(/Aucune décision à comparer/)).toBeTruthy()
  expect(container.textContent).not.toMatch(/\d\s%/)
})

const item = { id: 'abc', supplier: 'Test', version: 1, devise: 'EUR', documents: [{ id: 'x', type: 'invoice', nom: 'f.pdf' }] }
const detail = (report: unknown) => ({
  detail: async () => ({ item, history: { decisions: [] }, progress: { lecture: [{ id: 'x', lues: 2, a_verifier: 0, duree_ms: 2300 }] }, report }),
  extraction: async () => ({ document: {}, issues: [], pages: [{ number: 1, width: 600, height: 800, text_source: 'ocr' }] }),
  page: vi.fn(async () => { throw Error('sans image') }),
})
const route = (api: HttpApi) => <Routes><Route path="/dossiers/:id/parcours" element={<Parcours api={api}/>}/></Routes>

it('montre les clauses trouvées, leur pertinence et la durée réelle des étapes', async () => {
  show(detail({
    findings: [{ discrepancy_id: 'D-1', type: 'late_delivery', line_reference: null, severity: 'medium', explanation: '',
      deltas: { delay_days: '5', expected_delivery_date: '2026-11-23', actual_delivery_date: '2026-11-28' },
      contract_analysis: { status: 'contradicted_by_clause', citations: [{ clause_number: '8.1', page: 4, quote: 'Pénalités de retard.', final_score: 0.49 }] } }],
    contract_penalties: {}, limitations: [], executive_summary: 'Un retard.',
    trace: [{ agent_name: 'A3_contract_auditor', status: 'ok', duration_ms: 21083 }],
    metadata: { generated_at: '2026-12-23T00:27:01Z', rules_version: '0.2.0', tolerance_config: { model_info: 'ollama:qwen2.5:7b' } },
  }), route, '/dossiers/abc/parcours')
  expect(await screen.findByText('« Pénalités de retard. »')).toBeTruthy()
  expect(screen.getByText('0,49')).toBeTruthy()
  expect(screen.getByText('21,1 s')).toBeTruthy()
  expect(screen.getByText('2,3 s')).toBeTruthy()
  expect(screen.getByText('Un retard.')).toBeTruthy()
  expect(screen.getByText('En attente de l’approbateur.')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Voir la lecture : Facture' }))
})
it('montre le chemin suivi par l’agent, refus compris', async () => {
  show(detail({
    findings: [{ discrepancy_id: 'D-1', type: 'quantity_over_po', line_reference: 'REF', severity: 'high', explanation: '', deltas: { delta_quantity: '6' },
      contract_analysis: { status: 'supported_by_clause', reasoning_summary: 'Dans la tolérance de 10 unités.', citations: [] } }],
    investigations: [{ discrepancy_id: 'D-1', abstention: false, duree_ms: 3000, steps: [
      { outil: 'chercher_clause', demande: 'tolérance de quantité', resultat: 'Article 3.1', refus: false, duree_ms: 20 },
      { outil: 'recalculer_ecart', demande: '', resultat: '5 % n’est écrit dans aucun article trouvé', refus: true, duree_ms: 1 }] }],
    contract_penalties: {}, limitations: [], executive_summary: '', trace: [{ agent_name: 'A3_agent', status: 'ok', duration_ms: 3000 }],
    metadata: { generated_at: '2026-12-23T00:27:01Z', tolerance_config: { model_info: 'ollama:qwen2.5:7b' } },
  }), route, '/dossiers/abc/parcours')
  expect((await screen.findByText('Cherche')).closest('li')!.textContent).toContain('« tolérance de quantité » → Article 3.1')
  expect(screen.getByText('Calcule').closest('li')!.dataset.refused).toBe('true')
  expect(screen.getByText(/Dans la tolérance de 10 unités/)).toBeTruthy()
})
it('ne montre aucun résultat avant le contrôle', async () => {
  show(detail(null), route, '/dossiers/abc/parcours')
  expect(await screen.findAllByText('Disponible après le contrôle du dossier.')).toHaveLength(3)
})
