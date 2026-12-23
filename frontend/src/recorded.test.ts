import { expect, it, vi } from 'vitest'
import { replay } from './recorded'

const index = {
  'GET /api/v1/sante': { file: 'a.json', type: 'application/json' },
  'admin GET /api/v1/dossiers?page=1': { file: 'b.json', type: 'application/json' },
  'POST /api/v1/assistant abc Quel délai ?': { file: 'c.json', type: 'application/json' },
}
const open = vi.fn(async (path: unknown) => Response.json({ file: path }))
const ask = (path: string, init?: RequestInit) => replay(index, path, init, open as unknown as typeof fetch)
const question = (text: string) => ask('/api/v1/assistant', { method: 'POST', body: JSON.stringify({ question: text, dossier: 'abc', echanges: [] }) })

it('rejoue seulement ce qui a été enregistré, pour le bon rôle', async () => {
  expect(await (await ask('/api/v1/sante')).json()).toEqual({ file: '/reponses/a.json' })
  expect((await ask('/api/v1/dossiers?page=1', { headers: { 'X-Demo-Role': 'admin' } })).status).toBe(200)
  expect((await ask('/api/v1/dossiers?page=1', { headers: { 'X-Demo-Role': 'analyste' } })).status).toBe(409)
  expect((await question('Quel délai ?')).status).toBe(200)
})
it('refuse le reste au lieu de l’inventer', async () => {
  expect((await (await question('Autre chose ?')).json()).message).toContain('questions proposées')
  expect((await (await ask('/api/v1/dossiers', { method: 'POST', body: '{}' })).json()).message).toContain('plateforme installée')
})
