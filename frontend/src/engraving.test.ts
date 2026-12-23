import { expect, it } from 'vitest'
import { summaryPetals } from './controls'
import { MAX, petals, point, seed, type Petal } from './engraving'

const flat = (n: number): Petal[] => Array.from({ length: n }, () => ({ d: 0, h: 0 }))
const around = (list: Petal[]) => Array.from({ length: 360 }, (_, i) => point(list, seed('dossier'), 0, 0, i / 360))

it('grave toujours le même tracé pour un même dossier', () => {
  expect(seed('a-1')).toEqual(seed('a-1'))
  expect(new Set(['a-1', 'a-2', 'a-3', 'a-4', 'a-5'].map(id => JSON.stringify(seed(id)))).size).toBeGreaterThan(2)
})
it('garde une gravure régulière et sans rouge quand tout concorde', () => {
  const points = around(flat(6)), radius = (i: number) => Math.hypot(points[i].x, points[i].y)
  expect(points.every(p => p.red === 0)).toBe(true)
  for (let i = 0; i < 60; i++) expect(radius(i)).toBeCloseTo(radius(i + 60), 6)
})
it('déforme et colore seulement le pétale en écart', () => {
  const list = flat(6)
  list[2] = { d: 1.5, h: 1 }
  const before = around(flat(6)), after = around(list)
  const moved = after.map((p, i) => Math.hypot(p.x - before[i].x, p.y - before[i].y))
  expect(moved[120]).toBeGreaterThan(.1)
  expect(after[120].red).toBe(1)
  expect(moved[300]).toBeLessThan(.001)
  expect(after[300].red).toBeLessThan(.001)
})
it('regroupe les contrôles nombreux sans perdre un écart', () => {
  const many = flat(40)
  many[23] = { d: .8, h: 1, label: 'Prix' }
  const shown = petals(many)
  expect(shown).toHaveLength(MAX)
  expect(shown.filter(p => p.h)).toEqual([many[23]])
  expect(petals([])).toHaveLength(7)
  expect(petals(flat(1))).toHaveLength(3)
})
it('résume un dossier en trois pétales, prix, quantité et retard', () => {
  expect(summaryPetals([1, 0, 1], 'Écart non justifié détecté').map(p => p.h)).toEqual([1, 0, 1])
  expect(summaryPetals([1, 0, 0], 'Écart contractuellement justifié')[0]).toMatchObject({ h: 0 })
  expect(summaryPetals([0, 0, 0], 'Conforme — à approuver').every(p => !p.d)).toBe(true)
})
