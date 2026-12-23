import { expect, it } from 'vitest'
import { MockApi } from './api'
import { demoLiasse, order } from './liasse'

const demo = async () => demoLiasse(await new MockApi().portfolio())

it('garde la place imprimée de la quantité facturée', async () => {
  const { threads } = await demo()
  const { mark, value } = threads.find(t => t.id === 'QuantitéJOINT-T40')!.stops[2]
  expect(value).toBe('110')
  expect(mark.x * 595.28).toBeCloseTo(314.99)
  expect(mark.y * 841.89).toBeCloseTo(304.33)
  expect((mark.x + mark.w) * 595.28).toBeCloseTo(330)
  expect((mark.y + mark.h) * 841.89).toBeCloseTo(316.69)
})
it('ne rompt un fil que si les valeurs lues diffèrent', async () => {
  const { threads } = await demo()
  expect(threads).toHaveLength(6)
  expect(threads.filter(t => t.off).map(t => [t.label, t.stops.map(s => s.value)])).toEqual([
    ['Prix unitaire · ROUL-6204', ['11.90', '12.50']],
    ['Quantité · JOINT-T40', ['100', '100', '110']],
  ])
})
it('montre les trois pièces dans l’ordre, sans couper une valeur lue', async () => {
  const { leaves, clauses } = await demo()
  expect(leaves.map(l => l.key)).toEqual(order)
  expect(leaves.map(l => l.number)).toEqual(['PO-2026-0081', 'BR-2026-0215', 'FA-2026-0342'])
  for (const { boxes, crop } of leaves) {
    expect(boxes.length).toBeGreaterThan(5)
    for (const b of boxes) expect(b.y + b.h).toBeLessThan(crop)
  }
  expect(clauses.map(c => c.article)).toContain('9')
})
