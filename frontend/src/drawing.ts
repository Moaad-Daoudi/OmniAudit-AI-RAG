import { CanvasTexture, SRGBColorSpace } from 'three'
import { tints, type Leaf, type Mark } from './liasse'

/** Dessine les feuillets : la vraie page teintée, sous une bande perforée comme dans un classeur. */
const WIDTH = 1240
export const STRIP = .09 // hauteur de la bande, en fraction de la largeur
const INK = '#0f2f2b'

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
function strip(ctx: CanvasRenderingContext2D, color: string, left: string, right: string) {
  const h = STRIP * WIDTH
  ctx.fillStyle = color
  ctx.fillRect(0, 0, WIDTH, h)
  ctx.fillStyle = '#fff'
  ctx.textBaseline = 'middle'
  ctx.font = '500 46px "Bricolage Grotesque", sans-serif'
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
  strip(ctx, tint.strip, leaf.title, leaf.number)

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

export const fontsReady = () => Promise.all(['500 46px "Bricolage Grotesque"', '400 34px Inter', '500 34px Inter', '600 34px Inter'].map(f => document.fonts?.load(f)))
