import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { HttpApi } from './api/http'
import LiasseViewer from './LiasseViewer'
import { Pieces } from './Pieces'
import { HealthView } from './System'

beforeEach(() => { URL.createObjectURL = vi.fn(() => 'blob:page'); URL.revokeObjectURL = vi.fn() })
afterEach(cleanup)

it('dit quelles pièces manquent, pas seulement par la couleur', () => {
  render(<Pieces types={['invoice', 'purchase_order']}/>)
  expect(screen.getByRole('img').getAttribute('aria-label')).toBe('Il manque : bon de réception, contrat')
  cleanup()
  render(<Pieces types={['invoice', 'purchase_order', 'goods_received_note', 'contract']}/>)
  expect(screen.getByRole('img', { name: 'Les quatre pièces sont là' })).toBeTruthy()
})

const value = (text: string) => ({ value: text, raw_text: text, status: 'ok', evidence: { page: 1, bbox: [100, 200, 140, 210] } })
const read = (['purchase_order', 'goods_received_note', 'invoice'] as const).map((type, i) => ({
  piece: { id: type, type, nom: type + '.pdf' },
  result: { pages: [{ number: 1, width: 600, height: 800, text_source: 'native' }], issues: [],
    document: { lines: [{ reference: value('JOINT-T40'), quantity: value(['100', '100', '110'][i]), quantity_received: value('100'), unit_price: value('2.35') }] } },
}))
const viewer = (pieces: unknown[], page = async () => new Blob()) =>
  render(<LiasseViewer api={{ page } as unknown as HttpApi} read={pieces as Parameters<typeof LiasseViewer>[0]['read']}/>)

it('montre les pièces à plat et l’écart en toutes lettres quand la 3D est impossible', async () => {
  viewer(read)
  const section = await screen.findByRole('region', { name: 'Pièces du dossier en 3D' })
  expect(section.textContent).toContain('Quantité · JOINT-T40')
  expect(section.textContent).toContain('100 → 100 → 110')
  expect(screen.getByRole('button', { name: 'Facture' }).getAttribute('aria-pressed')).toBe('false')
  expect(section.textContent).not.toContain('Glissez pour tourner')
})
it('le dit quand aucune valeur ne peut être reliée', async () => {
  viewer(read.map(r => ({ ...r, result: { ...r.result, document: { lines: [] } } })))
  expect(await screen.findByText(/Aucune valeur n’a pu être reliée/)).toBeTruthy()
})
it('ne montre rien s’il manque une pièce, et le dit si une image manque', async () => {
  expect(viewer(read.slice(1)).container.textContent).toBe('')
  viewer(read, async () => { throw Error('absente') })
  expect(await screen.findByText(/n’est pas disponible pour la vue en 3D/)).toBeTruthy()
})

it('affiche la base et la place libre, si le serveur les donne', async () => {
  const show = (health: object) => render(<MemoryRouter><HealthView api={{ health: async () => ({ services: [], ...health }) } as unknown as HttpApi}/></MemoryRouter>)
  show({ base: { disponible: true, delai_ms: 0 }, stockage: { disponible: true, libre_go: 31.5 } })
  expect(await screen.findByText('31,5 Go')).toBeTruthy()
  expect(screen.getByText('moins de 1 ms')).toBeTruthy()
  cleanup()
  show({})
  expect(await screen.findByRole('heading', { name: 'État du système' })).toBeTruthy()
  expect(screen.queryByText('Base et fichiers')).toBeNull()
})
