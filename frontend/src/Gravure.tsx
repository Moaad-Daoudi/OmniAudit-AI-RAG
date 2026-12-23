import { useEffect, useMemo, useRef } from 'react'
import { useReducedMotion } from 'motion/react'
import { FRAGMENT, MAX, petals, point, seed, VERTEX, type Petal } from './engraving'

const INKS = ['--po', '--grn', '--inv', '--red'] as const
/** Les encres de l’endroit où la gravure est posée : une partie des pages reste de nuit. */
const read = (at: Element) => {
  const css = getComputedStyle(at)
  return INKS.map(name => css.getPropertyValue(name).trim())
}
const rgb = (hex: string) => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255)

/** Prévient quand le thème change : les encres ne sont pas les mêmes. */
function onTheme(change: () => void) {
  const watch = new MutationObserver(change)
  watch.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
  return () => watch.disconnect()
}

/** Petite gravure fixe, pour une ligne de tableau ou la marque. */
export function Mini({ list, id, size = 44, strands = 3 }: { list: Petal[]; id: string; size?: number; strands?: number }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const key = JSON.stringify(list)
  useEffect(() => {
    const ctx = canvas.current?.getContext?.('2d')
    if (!ctx) return
    const shown = petals(list), shape = seed(id)
    const draw = () => {
      const inks = read(canvas.current!), k = Math.min(devicePixelRatio || 1, 2), side = size * k, steps = shown.length * 70
      canvas.current!.width = canvas.current!.height = side
      ctx.lineWidth = Math.max(.55 * k, side / 190)
      ctx.globalAlpha = .8
      for (let family = 0; family < 3; family++) for (let s = 0; s < strands; s++) {
        let from = point(shown, shape, family, s / strands * 6.2832, 0)
        let red = from.red > .3
        ctx.beginPath()
        ctx.moveTo(side / 2 + from.x * side / 2.75, side / 2 + from.y * side / 2.75)
        for (let i = 1; i <= steps; i++) {
          from = point(shown, shape, family, s / strands * 6.2832, i / steps)
          const x = side / 2 + from.x * side / 2.75, y = side / 2 + from.y * side / 2.75
          ctx.lineTo(x, y)
          if (from.red > .3 !== red || i === steps) {
            ctx.strokeStyle = inks[red ? 3 : family]
            ctx.stroke()
            ctx.beginPath()
            ctx.moveTo(x, y)
            red = from.red > .3
          }
        }
      }
    }
    draw()
    return onTheme(draw)
  }, [key, id, size, strands])
  return <canvas ref={canvas} className="mini" style={{ width: size, height: size }} aria-hidden="true"/>
}

export type Pose = { open?: number; turn?: [number, number]; zoom?: number; shift?: [number, number]
  /** Tours par minute : la gravure tourne tant que quelque chose travaille. */
  spin?: number }
type Props = {
  list: Petal[]
  id: string
  label: string
  pose?: Pose
  strands?: number
  /** Écrit le nom de chaque contrôle autour de la gravure. */
  tags?: boolean
  /** Pétale mis en avant, par exemple la ligne choisie dans la table. */
  chosen?: number
  choose?: (index: number) => void
}
const POINTS = 1800

/** La grande gravure, en relief : elle suit la souris, se tourne à la main et s’ouvre en trois couches. */
export default function Gravure({ list, id, label, pose = {}, strands = 18, tags = false, chosen, choose }: Props) {
  const still = !!useReducedMotion()
  const box = useRef<HTMLDivElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const names = useRef<HTMLDivElement>(null)
  const shown = useMemo(() => petals(list), [list])
  const wish = useRef({ shown, pose, chosen, shape: seed(id) })
  wish.current = { shown, pose, chosen, shape: useMemo(() => seed(id), [id]) }
  const hand = useRef<{ x: number; y: number; turn: [number, number]; moved: boolean } | null>(null)
  const free = useRef<[number, number]>([0, 0])

  useEffect(() => {
    const cv = canvas.current!
    let gl: WebGLRenderingContext | null = null
    try { gl = cv.getContext('webgl', { antialias: true, premultipliedAlpha: true }) } catch { /* sans WebGL : l’image fixe reste */ }
    if (!gl) return
    const g = gl
    const program = g.createProgram()!
    for (const [type, source] of [[g.VERTEX_SHADER, VERTEX], [g.FRAGMENT_SHADER, FRAGMENT]] as const) {
      const shader = g.createShader(type)!
      g.shaderSource(shader, source)
      g.compileShader(shader)
      g.attachShader(program, shader)
    }
    g.linkProgram(program)
    if (!g.getProgramParameter(program, g.LINK_STATUS)) return
    g.useProgram(program)
    box.current!.dataset.live = 'true'
    const data = new Float32Array(3 * strands * (POINTS + 1) * 3)
    let at = 0
    for (let f = 0; f < 3; f++) for (let s = 0; s < strands; s++) for (let i = 0; i <= POINTS; i++) {
      data[at++] = i / POINTS
      data[at++] = s / strands
      data[at++] = f
    }
    g.bindBuffer(g.ARRAY_BUFFER, g.createBuffer())
    g.bufferData(g.ARRAY_BUFFER, data, g.STATIC_DRAW)
    const where = g.getAttribLocation(program, 'a')
    g.enableVertexAttribArray(where)
    g.vertexAttribPointer(where, 3, g.FLOAT, false, 0, 0)
    g.enable(g.BLEND)
    g.blendFunc(g.ONE, g.ONE_MINUS_SRC_ALPHA)
    const cache: Record<string, WebGLUniformLocation | null> = {}
    const u = (name: string) => cache[name] ??= g.getUniformLocation(program, name)
    const paint = () => read(box.current!).forEach((hex, i) => g.uniform3fv(u(['c0', 'c1', 'c2', 'red'][i]), rgb(hex)))
    paint()

    const now = { d: new Float32Array(MAX), h: new Float32Array(MAX), open: still ? 0 : 1.3, x: still ? -.3 : -1.1, y: .26, zoom: 2.2, sx: 0, sy: 0, t: 0, spin: 0 }
    let frame = 0, last = 0, visible = true
    function draw(ms: number) {
      frame = 0
      const dt = Math.min(.05, (ms - last) / 1000)
      last = ms
      const { shown: list, pose, chosen, shape } = wish.current
      const go = (a: number, b: number, speed: number) => still ? b : a + (b - a) * (1 - Math.exp(-speed * dt))
      for (let i = 0; i < MAX; i++) {
        now.d[i] = go(now.d[i], (list[i]?.d ?? 0) + (i === chosen ? .25 : 0), 5)
        now.h[i] = go(now.h[i], list[i]?.h ?? 0, 5)
      }
      now.open = go(now.open, pose.open ?? 0, 2)
      if (!still && pose.spin) now.spin += pose.spin * dt * Math.PI / 30
      else if (now.spin) {
        // À l’arrêt, elle rejoint sa place par le plus court chemin.
        now.x += now.spin % (Math.PI * 2) - Math.PI * 2 * Math.round(now.spin / (Math.PI * 2) % 1)
        now.spin = 0
      }
      now.x = go(now.x, (pose.turn?.[0] ?? -.3) + free.current[0], 3)
      now.y = go(now.y, (pose.turn?.[1] ?? .26) + free.current[1], 3)
      now.zoom = go(now.zoom, pose.zoom ?? 2.2, 2.4)
      now.sx = go(now.sx, pose.shift?.[0] ?? 0, 2.4)
      now.sy = go(now.sy, pose.shift?.[1] ?? 0, 2.4)
      if (!still) now.t += dt
      const r = cv.getBoundingClientRect(), k = Math.min(devicePixelRatio || 1, 2)
      const w = Math.max(1, Math.round(r.width * k)), h = Math.max(1, Math.round(r.height * k))
      if (cv.width !== w || cv.height !== h) {
        cv.width = w
        cv.height = h
        g.viewport(0, 0, w, h)
      }
      const asp = w / h
      g.clearColor(0, 0, 0, 0)
      g.clear(g.COLOR_BUFFER_BIT)
      g.uniform1fv(u('d[0]'), now.d)
      g.uniform1fv(u('h[0]'), now.h)
      g.uniform3fv(u('waves'), shape.waves)
      for (const [name, value] of Object.entries({ n: list.length, open: now.open, time: now.t, asp, zoom: now.zoom, lobe: shape.lobe, alpha: r.width < 330 ? .5 : .62 }))
        g.uniform1f(u(name), value)
      const turn = now.x + now.spin
      g.uniform2f(u('rot'), turn, now.y)
      g.uniform2f(u('shift'), now.sx, now.sy)
      for (let i = 0; i < 3 * strands; i++) g.drawArrays(g.LINE_STRIP, i * (POINTS + 1), POINTS + 1)
      const tagsShown: { tag: HTMLElement; left: number; top: number; width: number }[] = []
      ;[...names.current?.children ?? []].forEach((node, i) => {
        const th = i / list.length * Math.PI * 2, tag = node as HTMLElement, width = tag.offsetWidth
        if (!width) return
        let x = 1.46 * Math.sin(th), y = 1.46 * Math.cos(th), z = 0
        ;[x, z] = [Math.cos(turn) * x, -Math.sin(turn) * x]
        ;[y, z] = [Math.cos(now.y) * y - Math.sin(now.y) * z, Math.sin(now.y) * y + Math.cos(now.y) * z]
        const q = now.zoom / (3.6 - z)
        const left = ((x + now.sx) * q * Math.min(1, 1 / asp) + 1) / 2 * r.width - width * (.5 - .5 * Math.sin(th))
        const top = (1 - (y + now.sy) * q * Math.min(asp, 1)) / 2 * r.height - 10
        tagsShown.push({ tag, left: Math.max(0, Math.min(r.width - width, left)), top, width })
      })
      // De haut en bas, chaque nom descend juste assez pour ne pas couvrir ceux déjà posés.
      const placed: typeof tagsShown = []
      for (const next of tagsShown.sort((a, b) => a.top - b.top)) {
        for (const p of placed) if (next.top < p.top + 23 && next.left < p.left + p.width && p.left < next.left + next.width) next.top = p.top + 23
        placed.push(next)
        next.tag.style.transform = `translate(${next.left}px,${Math.min(next.top, r.height - 22)}px)`
      }
      if (!still) wake()
    }
    const wake = () => { if (!frame && visible && !document.hidden) frame = requestAnimationFrame(draw) }
    wakes.current = wake
    const seen = new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; wake() })
    const sized = new ResizeObserver(wake)
    seen.observe(cv)
    sized.observe(cv)
    document.addEventListener('visibilitychange', wake)
    const theme = onTheme(() => { paint(); wake() })
    const lost = (e: Event) => { e.preventDefault(); delete box.current?.dataset.live; cancelAnimationFrame(frame); visible = false }
    cv.addEventListener('webglcontextlost', lost)
    wake()
    return () => {
      cancelAnimationFrame(frame)
      seen.disconnect()
      sized.disconnect()
      theme()
      document.removeEventListener('visibilitychange', wake)
      cv.removeEventListener('webglcontextlost', lost)
      g.deleteProgram(program)
    }
  }, [strands, still])
  const wakes = useRef(() => {})
  useEffect(() => wakes.current(), [shown, pose, chosen])

  return <div ref={box} className="gravure"
    onPointerDown={e => { hand.current = { x: e.clientX, y: e.clientY, turn: [...free.current], moved: false } }}
    onPointerMove={e => {
      const r = e.currentTarget.getBoundingClientRect(), held = hand.current
      if (held && e.buttons) {
        held.moved ||= Math.abs(e.clientX - held.x) + Math.abs(e.clientY - held.y) > 5
        free.current = [held.turn[0] + (e.clientX - held.x) / 220, Math.max(-1.2, Math.min(1.2, held.turn[1] + (e.clientY - held.y) / 220))]
      } else free.current = [((e.clientX - r.left) / r.width - .5) * .5, ((e.clientY - r.top) / r.height - .5) * .4]
      if (still) wakes.current()
    }}
    onPointerLeave={() => { free.current = [0, 0]; hand.current = null }}
    onClick={e => {
      if (!choose || hand.current?.moved) return
      const r = e.currentTarget.getBoundingClientRect()
      const turn = Math.atan2(e.clientX - r.left - r.width / 2, r.top + r.height / 2 - e.clientY) / (Math.PI * 2)
      choose(Math.round((turn + 1) * shown.length) % shown.length)
    }}>
    <canvas ref={canvas} role="img" aria-label={label}/>
    <Mini list={shown} id={id} size={300} strands={5}/>
    {tags && <div ref={names} className="petal-names" aria-hidden="true">{shown.map((p, i) =>
      <span key={i} data-on={p.h > 0 || undefined}>{p.label}{p.d > 0 && p.value && <b>{p.value}</b>}</span>)}</div>}
  </div>
}
