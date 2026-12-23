import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import type { HttpApi } from './api/http'
import type { ExtractionResult, TextField } from './api/schemas'
import Reading from './Reading'
import { readFields } from './fields'

afterEach(() => { cleanup(); vi.restoreAllMocks() })

const field = (raw: string | null, status: TextField['status'], bbox: [number, number, number, number] | null = null): TextField => ({
  value: raw, raw_text: raw, confidence: 0.9, status,
  evidence: raw ? { document_id: 'x', page: 1, bbox, source: 'ocr' } : null,
})
const result = {
  document_id: 'x', document_type: 'invoice', pages: [{ number: 1, width: 600, height: 800, text_source: 'ocr' }],
  document: {
    document_type: 'invoice',
    invoice_number: field('FAC-12', 'uncertain', [60, 80, 120, 96]),
    due_date: field(null, 'missing'),
    totals: { total_incl_tax: field('1 200,00', 'ok', [300, 400, 360, 416]) },
    lines: [{ line_number: 1, quantity: field('3', 'ok', [0, 0, 6, 8]) }],
  },
  issues: [
    { code: 'readings_disagree', severity: 'warning', field_path: 'document.invoice_number',
      message: "Invoice number read as 'FAC-12' by the layout model and as 'N° FAC-12' by the rules; please check." },
    { code: 'missing_field', severity: 'info', message: 'english', field_path: 'document.due_date' },
  ],
} as unknown as ExtractionResult

it('place chaque valeur sur la page et explique les doutes', () => {
  const [number, due, quantityOrTotal, last] = readFields(result)
  expect(number).toMatchObject({ label: 'N° de facture', shown: 'FAC-12', box: { left: 10, top: 10, width: 10, height: 2 } })
  expect(number.reason).toBe('Autre lecture : « N° FAC-12 ». Les règles et le modèle ne sont pas d’accord.')
  expect(due).toMatchObject({ shown: '—', status: 'missing', box: null, reason: null })
  expect([quantityOrTotal.label, last.label]).toEqual(['Total TTC', 'Ligne 1 · Quantité'])
})

it('relie la liste à la zone imprimée', async () => {
  URL.createObjectURL = vi.fn(() => 'blob:page')
  URL.revokeObjectURL = vi.fn()
  const api = { extraction: async () => result, page: vi.fn(async () => new Blob()) } as unknown as HttpApi
  render(<Reading api={api} piece={{ id: 'x', type: 'invoice', nom: 'facture.pdf' }} close={() => {}}/>)
  const zone = await screen.findByLabelText('N° de facture : FAC-12')
  expect(screen.getByText('1 à vérifier')).toBeTruthy()
  fireEvent.click(screen.getByText('FAC-12'))
  expect(zone.getAttribute('aria-pressed')).toBe('true')
  expect(document.body.textContent).not.toContain('english')
  expect(screen.getByText('Échéance')).toBeTruthy()
  expect(screen.queryByLabelText('Ligne 1 · Quantité : 3')).toBeNull()
  fireEvent.click(screen.getByText(/Lignes de la pièce/))
  expect(screen.getByLabelText('Ligne 1 · Quantité : 3')).toBeTruthy()
})

it('dit pourquoi un contrat n’a pas de champs', async () => {
  const api = {
    extraction: async () => ({ ...result, document_type: 'contract', document: null }), page: async () => new Blob(),
  } as unknown as HttpApi
  URL.createObjectURL = vi.fn(() => 'blob:page')
  URL.revokeObjectURL = vi.fn()
  render(<Reading api={api} piece={{ id: 'x', type: 'contract', nom: 'contrat.pdf' }} close={() => {}}/>)
  expect(await screen.findByText(/clause par clause/)).toBeTruthy()
})
