import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { HttpApi } from './http'
import { amount } from '../remote'

const request = vi.fn<typeof fetch>()
const expire = vi.fn()
const user = { id: '1', role: 'analyste', permissions: ['dossiers:lecture'] }
let api: HttpApi
beforeEach(() => {
  request.mockReset()
  expire.mockReset()
  vi.stubGlobal('fetch', request)
  api = new HttpApi(expire)
})
afterEach(() => {
  api.logout()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})
function login() {
  request.mockResolvedValueOnce(Response.json({ access_token: 'test', expires_in: 900 }))
    .mockResolvedValueOnce(Response.json(user))
  return api.login('test@local', 'fictif')
}

it('connecte puis consulte les droits avec un jeton limité à la session mémoire', async () => {
  expect(await login()).toEqual(user)
  expect(request.mock.calls[0][0]).toBe('/auth/login')
  expect(request.mock.calls[1][0]).toBe('/api/v1/utilisateurs/me')
  expect(new Headers(request.mock.calls[1][1]?.headers).get('Authorization')).toBe('Bearer test')
  expect(request.mock.calls[1][1]?.credentials).toBe('omit')
  api.logout()
  request.mockResolvedValueOnce(new Response(null, { status: 401 }))
  await expect(api.portfolio()).rejects.toThrow(/expirée/)
  expect(new Headers(request.mock.calls[2][1]?.headers).has('Authorization')).toBe(false)
})
it('distingue les identifiants refusés de la session expirée', async () => {
  request.mockResolvedValueOnce(new Response(null, { status: 401 }))
  await expect(api.login('test@local','fictif')).rejects.toThrow(/incorrect/)
  expect(expire).not.toHaveBeenCalled()
  await login()
  request.mockResolvedValueOnce(new Response(null, { status: 401 }))
  await expect(api.pdf('doc')).rejects.toThrow(/expirée/)
  expect(expire).toHaveBeenCalledOnce()
  request.mockResolvedValueOnce(new Response(null, { status: 401 }))
  await expect(api.journal({}, 1)).rejects.toThrow(/expirée/)
  expect(new Headers(request.mock.lastCall?.[1]?.headers).has('Authorization')).toBe(false)
})
it('expire aussi sans requête après la durée indiquée', async () => {
  vi.useFakeTimers()
  await login()
  vi.advanceTimersByTime(900000)
  expect(expire).toHaveBeenCalledOnce()
  request.mockResolvedValueOnce(new Response(null, { status: 401 }))
  await expect(api.portfolio()).rejects.toThrow(/expirée/)
  expect(new Headers(request.mock.lastCall?.[1]?.headers).has('Authorization')).toBe(false)
})
it('préserve les absences et le zéro en parcourant les pages', async () => {
  await login()
  const row = { risk: null, amount: null, penalty: null }
  request.mockResolvedValueOnce(Response.json({ items: [row], total: 2 }))
    .mockResolvedValueOnce(Response.json({ items: [{ amount: 0, devise: 'EUR' }], total: 2 }))
  const rows = await api.portfolio({ fournisseur: 'A & B' })
  expect(rows[0]).toEqual(row)
  expect(amount(rows[0])).toBe('Non disponible')
  expect(amount(rows[1])).toBe('0,00 EUR')
  expect(request.mock.calls[3][0]).toContain('fournisseur=A+%26+B&page=2')
})
it('explique une panne réseau, une erreur proxy et un conflit métier', async () => {
  await login()
  request.mockRejectedValueOnce(Error('réseau'))
    .mockResolvedValueOnce(new Response('', { status: 502 }))
    .mockResolvedValueOnce(Response.json({ message: 'Rapport obsolète' }, { status: 409 }))
  await expect(api.audit('x')).rejects.toThrow(/indisponible/)
  await expect(api.audit('x')).rejects.toThrow(/indisponible/)
  await expect(api.audit('x')).rejects.toThrow(/obsolète/)
})
it.each(['pdf', 'json', 'csv'] as const)('télécharge le fichier %s avec le jeton', async format => {
  await login()
  request.mockResolvedValueOnce(new Response('contenu'))
  const file = await (format === 'pdf' ? api.pdf('x') : api.export('x', 2, format))
  expect(await file.text()).toBe('contenu')
  const [path, init] = request.mock.calls[2]
  expect(path).toBe('/api/v1/' + (format === 'pdf' ? 'documents/x/pdf' : 'dossiers/x/export?format=' + format + '&version=2'))
  expect(new Headers(init?.headers).get('Authorization')).toBe('Bearer test')
})
