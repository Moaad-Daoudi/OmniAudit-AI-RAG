import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { demoPortfolio } from './api'
import Landing from './Landing'

beforeEach(() => vi.stubGlobal('IntersectionObserver', class { observe() {} disconnect() {} }))
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

it('part des écarts réels du dossier de démonstration, puis recalcule avec les seuils du contrat', async () => {
  const data = await demoPortfolio()
  render(<MemoryRouter><Landing data={data} home="/cockpit" tools={null}/></MemoryRouter>)
  const [price, quantity, late] = data.report.findings.map(f => f.deltas)
  const field = (label: string) => screen.getByLabelText<HTMLInputElement>(new RegExp(label))
  const shown = (label: string) => field(label).closest('label')!.querySelector('span')!.textContent
  expect(field('Prix facturé').value).toBe(String(Number(price.invoiced_unit_price)))
  expect(field('Quantité facturée').value).toBe(quantity.invoiced_quantity)
  expect(field('Retard').value).toBe(late.delay_days)
  expect(shown('Prix facturé')).toBe('+5,04 %refusé, plafond 3 %')
  expect(shown('Quantité facturée')).toBe('+10refusé, tolérance 5 %')
  expect(shown('Retard')).toBe('+5 jourspénalité de 2,5 %')

  fireEvent.change(field('Quantité facturée'), { target: { value: '104' } })
  expect(shown('Quantité facturée')).toBe('+4admis, tolérance 5 %')
  fireEvent.click(screen.getByRole('button', { name: 'Tout remettre d’accord' }))
  expect(['Prix facturé', 'Quantité facturée', 'Retard'].map(shown)).toEqual(['Concorde', 'Concorde', 'Concorde'])
})
it('montre la preuve de la ligne choisie dans la table', async () => {
  render(<MemoryRouter><Landing data={await demoPortfolio()} home="/cockpit" tools={null}/></MemoryRouter>)
  const proof = () => screen.getByRole('complementary', { name: 'Preuve de la ligne choisie' }).textContent
  expect(proof()).toContain('Article 4.2')
  fireEvent.click(screen.getByRole('button', { name: /Date de livraison/ }))
  expect(proof()).toContain('5 jours')
  expect(proof()).toContain('Article 8.1')
})
