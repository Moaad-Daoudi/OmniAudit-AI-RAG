import { CanvasTexture, SRGBColorSpace } from 'three'
import { tints, type Clause, type Leaf, type Mark } from './liasse'

/** Dessine les feuillets : la vraie page teintée, sous une bande perforée comme sur un carnet autocopiant. */
const WIDTH = 1240
export const STRIP = .09 // hauteur de la bande, en fraction de la largeur
export const INK = '#2a1038'

export type Drawn = { texture: CanvasTexture; ratio: number; marks?: CanvasTexture }

function sheet(ratio: number) {
  const canvas = document.createElement('canvas')
  canvas.width = WIDTH
  canvas.height = Math.round(WIDTH * ratio)
  return { canvas, ctx: canvas.getContext('2d')! }
}
function finish(canvas: HTMLCanvasElement) {
  const texture = new CanvasTexture(canvas)
  texture.colorSpace = SRGBColorSpace
  texture.anisotropy = 8
  return texture
}
function strip(ctx: CanvasRenderingContext2D, color: string, left: string, right: string, ink: string) {
  const h = STRIP * WIDTH
  ctx.fillStyle = color
  ctx.fillRect(0, 0, WIDTH, h)
  ctx.fillStyle = ink
  ctx.textBaseline = 'middle'
  ctx.font = '700 46px "Bricolage Grotesque", sans-serif'
  ctx.fillText(left, 84, h / 2 + 3)
  ctx.font = '500 32px Inter, sans-serif'
  ctx.textAlign = 'right'
  ctx.fillText(right, WIDTH - 84, h / 2 + 3)
  ctx.textAlign = 'left'
  ctx.globalCompositeOperation = 'destination-out'
  for (const x of [40, WIDTH - 40]) {
    ctx.beginPath()
    ctx.arc(x, h / 2, 17, 0, 7)
    ctx.fill()
  }
  ctx.globalCompositeOperation = 'source-over'
}
function wrap(ctx: CanvasRenderingContext2D, text: string, x: number, y: number, width: number, height: number) {
  let line = ''
  for (const word of text.split(' ')) {
    if (line && ctx.measureText(line + ' ' + word).width > width) {
      ctx.fillText(line, x, y)
      y += height
      line = word
    } else line = line ? line + ' ' + word : word
  }
  ctx.fillText(line, x, y)
  return y + height
}

const load = (src: string) => new Promise<HTMLImageElement>((resolve, reject) => {
  const image = new Image()
  image.onload = () => resolve(image)
  image.onerror = () => reject(Error('Image de la pièce indisponible'))
  image.src = src
})

export const ratioOf = (leaf: Leaf) => STRIP + leaf.crop / leaf.aspect

/** Position d’une zone sur le feuillet, l’origine étant au centre et la largeur valant 1. */
export function place(mark: Mark, leaf: Leaf) {
  return { x: mark.x + mark.w / 2 - .5, y: ratioOf(leaf) / 2 - STRIP - (mark.y + mark.h / 2) / leaf.aspect }
}

export async function drawLeaf(leaf: Leaf): Promise<Drawn> {
  const image = await load(leaf.src)
  const tint = tints[leaf.key]
  const ratio = ratioOf(leaf)
  const top = STRIP * WIDTH, pageHeight = WIDTH / leaf.aspect
  const { canvas, ctx } = sheet(ratio)
  ctx.drawImage(image, 0, top, WIDTH, pageHeight)
  // Le noir devient l’encre de la marque, le blanc devient la couleur du papier.
  ctx.globalCompositeOperation = 'lighten'
  ctx.fillStyle = INK
  ctx.fillRect(0, top, WIDTH, canvas.height)
  ctx.globalCompositeOperation = 'multiply'
  ctx.fillStyle = tint.paper
  ctx.fillRect(0, top, WIDTH, canvas.height)
  ctx.globalCompositeOperation = 'source-over'
  strip(ctx, tint.strip, leaf.title, leaf.number, INK)

  const over = sheet(ratio)
  over.ctx.strokeStyle = INK
  over.ctx.lineWidth = 2.5
  for (const b of leaf.boxes) {
    over.ctx.beginPath()
    over.ctx.roundRect(b.x * WIDTH - 7, top + b.y * pageHeight - 3, b.w * WIDTH + 14, b.h * pageHeight + 6, 6)
    over.ctx.stroke()
  }
  return { texture: finish(canvas), marks: finish(over.canvas), ratio }
}

export function drawContract(contract: string, clauses: Clause[], active: number): Drawn {
  const ratio = .8
  const { canvas, ctx } = sheet(ratio)
  ctx.fillStyle = tints.contract.paper
  ctx.fillRect(0, 0, WIDTH, canvas.height)
  strip(ctx, tints.contract.strip, 'Contrat', contract, '#ffffff')
  let y = 190
  clauses.slice(0, 4).forEach((clause, i) => {
    const on = i === active
    ctx.font = `${on ? 600 : 400} 34px Inter, sans-serif`
    if (on) {
      // Hauteur du passage retenu, mesurée avant de le surligner.
      const probe = document.createElement('canvas').getContext('2d')!
      probe.font = ctx.font
      const end = wrap(probe, `« ${clause.quote} »`, 0, 0, WIDTH - 200, 46)
      ctx.fillStyle = '#ffd94f'
      ctx.beginPath()
      ctx.roundRect(66, y - 42, WIDTH - 132, end + 92, 16)
      ctx.fill()
    }
    ctx.fillStyle = on ? INK : '#d9c3e6'
    ctx.font = '700 32px "Bricolage Grotesque", sans-serif'
    ctx.fillText(`Article ${clause.article}, page ${clause.page}`, 100, y)
    ctx.font = `${on ? 600 : 400} 34px Inter, sans-serif`
    y = wrap(ctx, `« ${clause.quote} »`, 100, y + 50, WIDTH - 200, 46) + 40
  })
  return { texture: finish(canvas), ratio }
}

export function drawReport(rows: { label: string; value: string }[]): Drawn {
  const ratio = .74
  const { canvas, ctx } = sheet(ratio)
  ctx.fillStyle = '#ffffff'
  ctx.fillRect(0, 0, WIDTH, canvas.height)
  strip(ctx, INK, 'Rapport d’audit', `${rows.length} écarts`, '#ffffff')
  rows.forEach(({ label, value }, i) => {
    const y = 210 + i * 110
    ctx.fillStyle = INK
    ctx.font = '500 40px Inter, sans-serif'
    ctx.fillText(label, 84, y)
    ctx.font = '700 50px "Bricolage Grotesque", sans-serif'
    ctx.textAlign = 'right'
    ctx.fillStyle = '#c22a22'
    ctx.fillText(value, WIDTH - 84, y)
    ctx.textAlign = 'left'
    ctx.fillStyle = '#e6dcec'
    ctx.fillRect(84, y + 48, WIDTH - 168, 3)
  })
  const y = canvas.height - 210
  ctx.strokeStyle = INK
  ctx.lineWidth = 4
  ctx.setLineDash([16, 12])
  ctx.beginPath()
  ctx.roundRect(84, y, WIDTH - 168, 140, 16)
  ctx.stroke()
  ctx.fillStyle = INK
  ctx.font = '700 42px "Bricolage Grotesque", sans-serif'
  ctx.fillText('Votre décision', 120, y + 72)
  return { texture: finish(canvas), ratio }
}

export const fontsReady = () => Promise.all(['700 46px "Bricolage Grotesque"', '400 34px Inter', '500 34px Inter', '600 34px Inter'].map(f => document.fonts?.load(f)))
