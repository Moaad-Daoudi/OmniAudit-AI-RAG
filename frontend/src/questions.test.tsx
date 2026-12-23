import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { HttpApi } from './api/http'
import Questions from './Questions'

beforeEach(() => { URL.createObjectURL = vi.fn(() => 'blob:page'); URL.revokeObjectURL = vi.fn() })
afterEach(cleanup)

const contracts = [
  { id: 'CTR-1', fournisseur: 'Atlas', document_id: 'd1', nom: 'a.pdf' },
  { id: 'CTR-2', fournisseur: 'Rif', document_id: 'd2', nom: 'b.pdf' },
]
const citation = { article: '5.1', extrait: 'Les factures sont payables à 45 jours.', page: 3, zones: [{ left: 10, top: 20, width: 40, height: 2 }] }
const answer = { question: 'Quel est le délai de paiement ?', contrat: 'CTR-2', document_id: 'd2', trouve: true, reponse: '45 jours.', citations: [citation], modele: 'qwen2.5:7b', duree_ms: 5300 }
const show = (api: object, path = '/questions') => render(<MemoryRouter initialEntries={[path]}><Questions api={{ page: async () => new Blob(), ...api } as unknown as HttpApi}/></MemoryRouter>)

it('pose la question au contrat du lien et surligne le passage cité', async () => {
  const api = { contracts: async () => contracts, ask: vi.fn(async () => answer), page: vi.fn(async () => new Blob()) }
  const { container } = show(api, '/questions?contrat=CTR-2')
  fireEvent.change(await screen.findByLabelText('Votre question'), { target: { value: ' Quel est le délai de paiement ? ' } })
  fireEvent.click(screen.getByRole('button', { name: 'Demander' }))
  expect(await screen.findByText('45 jours.')).toBeTruthy()
  expect(api.ask).toHaveBeenCalledWith('CTR-2', 'Quel est le délai de paiement ?')
  expect(screen.getByRole('button', { name: /Article 5.1, page 3/ }).getAttribute('aria-pressed')).toBe('true')
  expect(await screen.findByAltText('Page 3 du contrat, article 5.1')).toBeTruthy()
  expect(api.page).toHaveBeenCalledWith('d2', 3)
  expect(container.querySelectorAll('.mark')).toHaveLength(1)
  fireEvent.change(screen.getByLabelText('Contrat'), { target: { value: 'CTR-1' } })
  expect(screen.queryByText('45 jours.')).toBeNull()
})
it('dit clairement qu’aucun article ne répond', async () => {
  const ask = async () => ({ ...answer, contrat: 'CTR-1', trouve: false, reponse: null, citations: [] })
  show({ contracts: async () => contracts, ask })
  fireEvent.click(await screen.findByRole('button', { name: 'Quel est le délai de paiement ?' }))
  expect(await screen.findByText(/Aucun article trouvé ne répond à cette question/)).toBeTruthy()
})
it('désigne par sa page un passage sans numéro d’article', async () => {
  const ask = async () => ({ ...answer, contrat: 'CTR-1', citations: [{ ...citation, article: 'page-3' }] })
  show({ contracts: async () => contracts, ask })
  fireEvent.click(await screen.findByRole('button', { name: 'Quel est le délai de paiement ?' }))
  expect((await screen.findByRole('button', { name: /^Page 3«/ })).textContent).not.toContain('page-3')
})
it('garde la question écrite quand le service ne répond pas', async () => {
  show({ contracts: async () => contracts, ask: async () => { throw Error('Le contrat n’a pas pu être interrogé.') } })
  const input = await screen.findByLabelText('Votre question') as HTMLInputElement
  fireEvent.change(input, { target: { value: 'Quel délai ?' } })
  fireEvent.submit(input.form!)
  expect((await screen.findByRole('alert')).textContent).toContain('interrogé')
  expect(input.value).toBe('Quel délai ?')
})
it('explique quoi faire sans contrat', async () => {
  show({ contracts: async () => [] })
  expect(await screen.findByText('Aucun contrat à interroger')).toBeTruthy()
})
