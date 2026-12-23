import { expect, it } from 'vitest'
import { frame, place } from './Film'

const tops = [0, 1800, 3600, 5400, 7200], end = 7650

it('attend pendant la lecture, puis vole jusqu’à l’arrêt suivant', () => {
  const at = (y: number) => { const { i, local } = place(tops, end, y); return frame(i, local, 4) }
  expect(at(0)).toBe(0)
  expect(at(500)).toBe(0)
  expect(at(540 + 630)).toBeCloseTo(60)
  expect(at(1800)).toBe(120)
  expect(at(2300)).toBe(120)
  expect(at(7200)).toBe(480)
  expect(at(99999)).toBe(480)
  expect(at(-80)).toBe(0)
})
it('avance toujours dans le même sens que le défilement', () => {
  const all = Array.from({ length: 800 }, (_, k) => { const { i, local } = place(tops, end, k * 10); return frame(i, local, 4) })
  expect(all.every((f, k) => !k || f >= all[k - 1])).toBe(true)
})
