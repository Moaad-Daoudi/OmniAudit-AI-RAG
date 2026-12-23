import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import Assistant, { Talk, toolPetals } from './Assistant'
import type { HttpApi, Reply, Scope, Source } from './api/http'

beforeEach(() => { URL.createObjectURL = vi.fn(() => 'blob:page'); URL.revokeObjectURL = vi.fn() })
afterEach(cleanup)

const source = (change: Partial<Source>): Source => ({ id: 'S1', genre: 'contrat', titre: 'Contrat C-1, article 8.1', texte: '', extraits: [],
  dossier_id: null, piece_id: null, contrat: 'C-1', article: '8.1', page: null, zones: [], ...change })
const reply = (change: Partial<Reply>): Reply => ({ question: '', trouve: true, reponse: 'La pénalité est de 2,50 %.', motif: null, sources: [], consultees: [],
  courrier: null, etapes: [], modele: 'qwen2.5:7b', duree_ms: 6200, ...change })
const ask = (text: string) => {
  fireEvent.change(screen.getByLabelText('Votre question'), { target: { value: text } })
  fireEvent.click(screen.getByRole('button', { name: 'Demander' }))
}
function talk(assistant: unknown, scope: Scope = { dossier: 'abc' }, page = vi.fn(async () => new Blob())) {
  render(<MemoryRouter><Talk api={{ assistant, page } as unknown as HttpApi} scope={scope} title="Demander au dossier"/></MemoryRouter>)
  return page
}

it('montre la réponse, la page citée surlignée et le chemin suivi', async () => {
  const assistant = vi.fn(async () => reply({
    sources: [source({ extraits: ['Une pénalité de 0,5 % par jour de retard.'], piece_id: 'p1', page: 4, zones: [{ left: 10, top: 20, width: 30, height: 2 }] })],
    etapes: [{ outil: 'chercher_clause', demande: 'pénalité de retard', resultat: 'Article 8.1', refus: false, duree_ms: 40 },
      { outil: 'controler', demande: '', resultat: '9 % n’est dans aucune source', refus: true, duree_ms: 1 }],
  }))
  const page = talk(assistant)
  ask('Quelle pénalité s’applique ?')
  expect(await screen.findByText('La pénalité est de 2,50 %.')).toBeTruthy()
  expect(assistant).toHaveBeenCalledWith('Quelle pénalité s’applique ?', { dossier: 'abc' }, [])
  expect(screen.getByText('« Une pénalité de 0,5 % par jour de retard. »')).toBeTruthy()
  expect((await screen.findByAltText('Contrat C-1, article 8.1')).parentElement!.querySelector('.mark')).toBeTruthy()
  expect(page).toHaveBeenCalledWith('p1', 4)
  expect(screen.getByText('Cherche dans le contrat').closest('li')!.textContent).toContain('Article 8.1')
  expect(screen.getByText('Contrôle sa réponse').closest('li')!.dataset.refused).toBe('true')

  // La question suivante part avec l’échange précédent.
  ask('Et pour 10 jours ?')
  await waitFor(() => expect(assistant).toHaveBeenLastCalledWith('Et pour 10 jours ?', { dossier: 'abc' },
    [{ question: 'Quelle pénalité s’applique ?', reponse: 'La pénalité est de 2,50 %.' }]))
})
it('dit qu’il n’a pas de preuve et montre ce qu’il a consulté', async () => {
  talk(async () => reply({ trouve: false, reponse: 'Je n’ai pas trouvé de réponse.', motif: 'pas_dans_les_documents', consultees: [source({ texte: 'Article 9.' })] }))
  ask('Qui est le directeur ?')
  const answer = (await screen.findByText('Je n’ai pas trouvé de réponse.')).closest<HTMLElement>('.answer')!
  expect(answer.dataset.tone).toBe('amber')
  expect(screen.getByText('Consulté sans trouver de preuve')).toBeTruthy()
  expect(screen.queryByText('Preuves')).toBeNull()
})
it('rend la question quand le service ne répond pas', async () => {
  talk(async () => { throw Error('Le service de contrats ne répond pas.') })
  ask('Quel est le délai ?')
  expect((await screen.findByRole('alert')).textContent).toContain('Le service de contrats ne répond pas.')
  expect(screen.getByLabelText<HTMLInputElement>('Votre question').value).toBe('Quel est le délai ?')
})
it('prépare un courrier sans jamais l’envoyer', async () => {
  talk(async () => reply({ courrier: { dossier_id: 'abc', objet: 'Contestation', corps: 'Bonjour,' } }))
  ask('Prépare le courrier')
  expect((await screen.findByRole('region', { name: 'Brouillon de courrier' })).textContent).toContain('Rien n’est envoyé')
  expect(screen.queryByRole('button', { name: /[Ee]nvoyer/ })).toBeNull()
})
it('limite la question au contrat choisi dans l’adresse', async () => {
  const assistant = vi.fn(async () => reply({}))
  const api = { assistant, portfolio: async () => [], contracts: async () => [{ id: 'C-1', fournisseur: 'Test' }] }
  render(<MemoryRouter initialEntries={['/assistant?contrat=C-1']}><Assistant api={api as unknown as HttpApi}/></MemoryRouter>)
  expect((await screen.findByLabelText<HTMLSelectElement>('La question porte sur')).value).toBe('contrat=C-1')
  ask('Quel est le délai ?')
  await waitFor(() => expect(assistant).toHaveBeenCalledWith('Quel est le délai ?', { contrat: 'C-1' }, []))
})
it('lève un pétale par outil utilisé, rouge quand son dernier essai a été refusé', () => {
  const step = (outil: string, refus = false) => ({ outil, demande: '', resultat: '', refus, duree_ms: 1 })
  const found = toolPetals([step('calculer', true), step('calculer'), step('controler', true)])
  const named = (label: string) => found.find(p => p.label === label)!
  expect(named('Calcul')).toMatchObject({ h: 0, value: '2 fois' })
  expect(named('Contrôle').h).toBe(1)
  expect(named('Courrier').d).toBe(0)
})
