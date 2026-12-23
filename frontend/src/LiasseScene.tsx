import { useEffect, useMemo, useRef, useState, type RefObject } from 'react'
import { Canvas, useFrame, useThree } from '@react-three/fiber'
import { CylinderGeometry, DoubleSide, Float32BufferAttribute, Group, MathUtils, Mesh, MeshBasicMaterial, MeshStandardMaterial, PlaneGeometry, Quaternion, Vector3, type Material } from 'three'
import { order, tints, type Clause, type Leaf, type LeafKey, type PageKey, type Thread } from './liasse'
import { drawContract, drawLeaf, drawReport, fontsReady, place, type Drawn } from './drawing'

type Key = LeafKey | 'report'
type Pose = { at: [number, number, number]; turn: [number, number, number]; curl: number; show: number }
export type SceneProps = {
  leaves: Leaf[]
  threads: Thread[]
  contract?: { name: string; clauses: Clause[]; active: number }
  report?: { label: string; value: string }[]
  /** Étape du récit, de 0 à 4. Une valeur intermédiaire mélange deux étapes. */
  progress: RefObject<number>
  /** Vue libre d’un dossier : la liasse reste écartée et se tourne à la main. */
  free?: boolean
  spread?: number
  focus?: Key | null
  choose?: (key: Key | null) => void
  still?: boolean
  failed?: () => void
}

const SIZE = 3.1
const hidden = (at: Pose['at'], turn: Pose['turn']): Pose => ({ at, turn, curl: 0, show: 0 })
const flat = -Math.PI / 2

// Cinq moments : trois routes, lecture, comparaison, contrat, décision.
const poses: Record<Key, Pose[]> = {
  purchase_order: [
    { at: [-1.75, .6, -.4], turn: [-.32, .5, .1], curl: .5, show: 1 },
    { at: [-1.15, 1.05, -.6], turn: [-.04, .2, .035], curl: .12, show: 1 },
    { at: [0, .25, -1.75], turn: [0, 0, 0], curl: 0, show: 1 },
    { at: [-1.35, .75, -2.5], turn: [0, .38, .03], curl: .05, show: 1 },
    { at: [-.2, -1.42, .1], turn: [flat, 0, .22], curl: 0, show: 1 },
  ],
  goods_received_note: [
    { at: [.75, 1.5, -2.6], turn: [-.2, -.08, -.05], curl: .42, show: 1 },
    { at: [.25, .15, .1], turn: [-.02, .02, -.012], curl: .08, show: 1 },
    { at: [0, .25, 0], turn: [0, 0, 0], curl: 0, show: 1 },
    { at: [-1.05, .4, -1.75], turn: [0, .38, .015], curl: .05, show: 1 },
    { at: [.1, -1.36, .05], turn: [flat, 0, -.1], curl: 0, show: 1 },
  ],
  invoice: [
    { at: [1.38, -.35, .5], turn: [-.36, -.42, -.09], curl: .55, show: 1 },
    { at: [1.45, -.85, .75], turn: [0, -.2, -.05], curl: .12, show: 1 },
    { at: [0, .25, 1.75], turn: [0, 0, 0], curl: 0, show: 1 },
    { at: [-.75, .05, -1], turn: [0, .38, 0], curl: .05, show: 1 },
    { at: [-.05, -1.3, .1], turn: [flat, 0, .06], curl: 0, show: 1 },
  ],
  contract: [
    hidden([3.6, -2.4, -2], [-.3, -.9, 0]), hidden([3.6, -2.4, -1], [-.3, -.9, 0]), hidden([3.4, -1.6, 0], [-.2, -.8, 0]),
    { at: [.75, -.25, 1.1], turn: [-.03, -.2, -.02], curl: .1, show: 1 },
    { at: [.05, -1.24, .1], turn: [flat, 0, -.05], curl: 0, show: 1 },
  ],
  report: [
    hidden([0, 2.6, 0], [-.9, 0, 0]), hidden([0, 2.6, 0], [-.9, 0, 0]), hidden([0, 2.6, 0], [-.9, 0, 0]), hidden([0, 2.4, .4], [-.8, 0, 0]),
    { at: [0, -.05, .75], turn: [-.5, -.1, .02], curl: .16, show: 1 },
  ],
}
// Position et cible de la caméra à chaque moment, puis orientation de la liasse.
const views: { eye: [number, number, number]; aim: [number, number, number]; turn: [number, number] }[] = [
  { eye: [0, 3.2, 10.6], aim: [0, .1, -.4], turn: [0, 0] },
  { eye: [0, .7, 11.2], aim: [0, .1, 0], turn: [0, 0] },
  { eye: [0, 1.1, 9.6], aim: [0, .1, 0], turn: [.12, -.82] },
  { eye: [0, .7, 10.6], aim: [0, .1, 0], turn: [0, 0] },
  { eye: [0, 3.6, 8.2], aim: [0, -.55, .2], turn: [0, 0] },
]
const ease = (t: number) => t * t * (3 - 2 * t)
const near = (p: number, step: number, width: number) => ease(MathUtils.clamp(1 - Math.abs(p - step) / width, 0, 1))
const blend = <T extends readonly number[]>(a: T, b: T, t: number, i: number) => MathUtils.lerp(a[i], b[i], t)

/** Un feuillet plat dont le bas se recourbe : la courbure est une cible de déformation, normales comprises. */
function curled(ratio: number) {
  const plane = new PlaneGeometry(1, ratio, 24, 18)
  const bent = plane.clone()
  const p = bent.attributes.position
  for (let i = 0; i < p.count; i++) {
    const down = Math.max(0, .5 - p.getY(i) / ratio), side = p.getX(i) + .5
    p.setZ(i, .3 * down ** 2.4 * (.45 + .75 * side) - .05 * Math.sin(down * 3.1))
  }
  bent.computeVertexNormals()
  plane.morphAttributes.position = [new Float32BufferAttribute(p.array, 3)]
  plane.morphAttributes.normal = [new Float32BufferAttribute(bent.attributes.normal.array, 3)]
  bent.dispose()
  return plane
}

function Sheet({ name, drawn, register, hover }: {
  name: Key; drawn: Drawn; register: (key: Key, group: Group | null) => void
  hover?: { over: (key: Key | null) => void; choose: (key: Key) => void }
}) {
  const geometry = useMemo(() => curled(drawn.ratio), [drawn.ratio])
  useEffect(() => () => { geometry.dispose(); drawn.texture.dispose(); drawn.marks?.dispose() }, [geometry, drawn])
  return <group ref={group => register(name, group)} scale={SIZE}>
    <mesh args={[geometry]} castShadow receiveShadow
      onPointerOver={hover && (e => { e.stopPropagation(); hover.over(name) })} onPointerOut={hover && (() => hover.over(null))}
      onClick={hover && (e => { if (e.delta < 6) { e.stopPropagation(); hover.choose(name) } })}>
      <meshStandardMaterial map={drawn.texture} side={DoubleSide} transparent alphaTest={.02} roughness={.92}/>
    </mesh>
    {drawn.marks && <mesh args={[geometry]} position-z={.004} raycast={() => null}>
      <meshBasicMaterial map={drawn.marks} transparent depthWrite={false} opacity={0}/>
    </mesh>}
  </group>
}

const up = new Vector3(0, 1, 0)
const rod = new CylinderGeometry(1, 1, 1, 8, 1)

function World(props: SceneProps & { drawn: Partial<Record<Key, Drawn>>; main?: Thread; tags: RefObject<HTMLDivElement | null> }) {
  const { main, tags, leaves, threads, progress, free, spread = 1, focus, choose, still, drawn } = props
  const { invalidate, size } = useThree()
  const sheets = useRef<Partial<Record<Key, Group>>>({})
  const root = useRef<Group>(null)
  const roads = useRef<Group>(null)
  const strings = useRef<Group>(null)
  const now = useRef<{ p: number; spread: number; focus: number; key: Key | null }>({ p: progress.current, spread, focus: 0, key: null })
  const [over, setOver] = useState<Key | null>(null)
  const byKey = useMemo(() => new Map(leaves.map(l => [l.key, l])), [leaves])
  const links = useMemo(() => threads.flatMap(t => t.stops.slice(1).map((to, i) => ({ id: t.id + i, off: t.off, from: t.stops[i], to }))), [threads])
  const wide = size.width > 880 && !free
  // Plus l’écran est étroit, plus la caméra recule pour garder les feuillets entiers.
  const retreat = Math.max(free ? .82 : wide ? 1 : 1.16, .85 * size.height / size.width)
  const hover = choose && { over: (key: Key | null) => { setOver(key); invalidate() }, choose: (key: Key) => choose(focus === key ? null : key) }

  useEffect(() => {
    document.body.style.cursor = over ? 'pointer' : ''
    return () => { document.body.style.cursor = '' }
  }, [over])
  useEffect(() => invalidate(), [focus, spread, drawn, size, invalidate])

  useFrame(({ camera, clock }, delta) => {
    const s = now.current, dt = delta
    const reach = (a: number, b: number, speed = 5) => still ? b : MathUtils.damp(a, b, speed, dt)
    s.p = reach(s.p, progress.current)
    s.spread = reach(s.spread, spread)
    if (focus) s.key = focus
    s.focus = reach(s.focus, focus ? 1 : 0, 7)
    const low = MathUtils.clamp(Math.floor(s.p), 0, 3), t = ease(MathUtils.clamp(s.p - low, 0, 1))
    const idle = still ? 0 : clock.elapsedTime

    const a = views[low], b = views[low + 1]
    camera.position.set(blend(a.eye, b.eye, t, 0), blend(a.eye, b.eye, t, 1), blend(a.eye, b.eye, t, 2) * retreat)
    camera.lookAt(blend(a.aim, b.aim, t, 0), blend(a.aim, b.aim, t, 1), blend(a.aim, b.aim, t, 2))
    const group = root.current!
    if (!free) group.rotation.set(blend(a.turn, b.turn, t, 0) * (1 - s.focus), blend(a.turn, b.turn, t, 1) * (1 - s.focus), 0)
    group.updateMatrixWorld()

    for (const [key, sheet] of Object.entries(sheets.current) as [Key, Group][]) {
      const from = poses[key][low], to = poses[key][low + 1]
      const rank = order.indexOf(key as PageKey)
      const picked = key === s.key ? s.focus : 0
      const lift = over === key && !focus ? .12 : 0
      const calm = near(s.p, 0, 1) * .07
      sheet.position.set(
        blend(from.at, to.at, t, 0) + calm * Math.sin(idle * .6 + rank * 2),
        blend(from.at, to.at, t, 1) + calm * Math.cos(idle * .8 + rank * 1.7) + lift,
        blend(from.at, to.at, t, 2) * (1 + (s.spread - 1) * near(s.p, 2, 1)),
      )
      sheet.rotation.set(blend(from.turn, to.turn, t, 0), blend(from.turn, to.turn, t, 1), blend(from.turn, to.turn, t, 2) + calm * .3 * Math.sin(idle * .5 + rank))
      if (picked > .001) {
        // Le feuillet choisi vient se poser face au lecteur.
        front.set(0, .1, free ? 2 : 3.4).applyEuler(back.copy(group.rotation).set(-group.rotation.x, 0, 0)).applyAxisAngle(up, -group.rotation.y)
        sheet.position.lerp(front, picked)
        sheet.rotation.set(MathUtils.lerp(sheet.rotation.x, -group.rotation.x, picked), MathUtils.lerp(sheet.rotation.y, -group.rotation.y, picked), MathUtils.lerp(sheet.rotation.z, 0, picked))
      }
      const [page, marks] = sheet.children as Mesh[]
      const see = MathUtils.lerp(from.show, to.show, t)
      const stacked = near(s.p, 2, .8)
      ;(page.material as MeshStandardMaterial).opacity = see * (1 - .06 * stacked) * (focus && key !== s.key ? 1 - .72 * s.focus : 1)
      page.morphTargetInfluences![0] = MathUtils.lerp(from.curl, to.curl, t) * (1 - picked)
      sheet.visible = see > .01
      if (marks) {
        marks.morphTargetInfluences![0] = page.morphTargetInfluences![0]
        ;(marks.material as MeshBasicMaterial).opacity = Math.max(near(s.p, 1, .75), picked)
      }
    }

    // Les fils partent de l’endroit exact où la valeur est imprimée.
    const tight = near(s.p, 2, .62) * (1 - s.focus)
    group.updateMatrixWorld()
    strings.current!.children.forEach((child, i) => {
      const link = links[i], mesh = child as Mesh
      const material = mesh.material as Material
      const loose = link.off ? Math.max(tight, near(s.p, 2.4, .5) * .6 * (1 - s.focus)) : tight
      mesh.visible = loose > .01 && point(link.from, start) && point(link.to, end)
      if (!mesh.visible) return
      material.opacity = loose * (link.off ? 1 : .8)
      const length = start.distanceTo(end)
      mesh.position.copy(start).lerp(end, .5)
      mesh.quaternion.copy(turn.setFromUnitVectors(up, axis.copy(end).sub(start).normalize()))
      const width = link.off ? .02 : .009
      mesh.scale.set(width, length, width)
    })
    // Les valeurs du fil rompu s’écrivent à côté de chaque feuillet, en vrai texte.
    camera.updateMatrixWorld()
    main?.stops.forEach((stop, i) => {
      const tag = tags.current?.children[i] as HTMLElement | undefined
      if (!tag) return
      tag.style.opacity = String(tight > .7 && point(stop, start) ? (tight - .7) / .3 : 0)
      start.applyMatrix4(group.matrixWorld).project(camera)
      tag.style.transform = `translate(${(start.x + 1) / 2 * size.width}px,${(1 - start.y) / 2 * size.height}px) translate(-50%,-170%)`
    })
    for (const mesh of roads.current?.children ?? []) {
      const last = mesh.userData.last as boolean
      ;((mesh as Mesh).material as Material).opacity = last ? (wide ? near(s.p, 4, .8) : 0) : Math.max(near(s.p, 0, 1.1), near(s.p, 4, .9)) * (last ? 1 : .95)
    }

    const moving = Math.abs(s.p - progress.current) > .001 || Math.abs(s.spread - spread) > .001 || Math.abs(s.focus - (focus ? 1 : 0)) > .001
    if (!still && (moving || (!free && s.p < 1))) invalidate()
  })

  /** Place une valeur imprimée dans le repère de la liasse. */
  function point(stop: Thread['stops'][number], out: Vector3) {
    const sheet = sheets.current[stop.key], page = byKey.get(stop.key)
    if (!sheet || !page) return false
    const { x, y } = place(stop.mark, page)
    sheet.updateMatrix()
    out.set(x, y, .003).applyMatrix4(sheet.matrix)
    return true
  }

  return <>
    <hemisphereLight args={['#ffffff', '#dccbe8', 2.7]}/>
    <directionalLight position={[3.5, 7, 6]} intensity={1.05} castShadow shadow-mapSize={[1024, 1024]} shadow-bias={-.0006} shadow-radius={6}
      shadow-camera-left={-6} shadow-camera-right={6} shadow-camera-top={6} shadow-camera-bottom={-6}/>
    <group ref={root} name="liasse">
      {(Object.entries(drawn) as [Key, Drawn][]).map(([key, value]) =>
        <Sheet key={key} name={key} drawn={value} hover={key === 'report' ? undefined : hover} register={(k, group) => {
          if (group) sheets.current[k] = group
          else delete sheets.current[k]
        }}/>)}
      <group ref={strings}>{links.map(l => <mesh key={l.id} geometry={rod} renderOrder={3}>
        <meshBasicMaterial color={l.off ? '#ff3d2e' : '#ffffff'} transparent opacity={0} depthWrite={false} toneMapped={false}/>
      </mesh>)}</group>
    </group>
    {!free && <group ref={roads} position={[0, -1.62, 0]}>
      <Road color={tints.purchase_order.paper} angle={2.02}/>
      <Road color={tints.goods_received_note.paper} angle={1.2}/>
      <Road color={tints.invoice.paper} angle={.36}/>
      <Road color={tints.contract.strip} angle={-1.5} last/>
    </group>}
  </>
}
const front = new Vector3(), back = new Group().rotation, start = new Vector3(), end = new Vector3(), axis = new Vector3(), turn = new Quaternion()

/** Une route colorée qui rejoint le carrefour et s’efface au loin. */
function Road({ color, angle, last = false }: { color: string; angle: number; last?: boolean }) {
  const geometry = useMemo(() => {
    const plane = new PlaneGeometry(16, 1.15, 24, 1)
    plane.translate(8, 0, 0)
    const p = plane.attributes.position
    const fade = new Float32Array(p.count * 4)
    for (let i = 0; i < p.count; i++) fade.set([1, 1, 1, Math.max(0, 1 - (p.getX(i) / 16) ** .8)], i * 4)
    plane.setAttribute('color', new Float32BufferAttribute(fade, 4))
    return plane
  }, [])
  useEffect(() => () => geometry.dispose(), [geometry])
  return <mesh geometry={geometry} userData={{ last }} rotation={[flat, 0, angle]} position-y={last ? .004 : 0}>
    <meshBasicMaterial color={color} vertexColors transparent depthWrite={false} toneMapped={false} opacity={0}/>
  </mesh>
}

/** Rotation à la souris ou au doigt, sans quitter la page des yeux. */
function useTurn(free?: boolean) {
  const drag = useRef<{ x: number; y: number } | null>(null)
  const angle = useRef({ x: .14, y: -.8 })
  return { angle, handlers: free ? {
    onPointerDown: (e: React.PointerEvent) => { drag.current = { x: e.clientX, y: e.clientY } },
    onPointerMove: (e: React.PointerEvent) => {
      if (!drag.current) return
      angle.current.y = MathUtils.clamp(angle.current.y + (e.clientX - drag.current.x) * .006, -1.35, 1.35)
      angle.current.x = MathUtils.clamp(angle.current.x + (e.clientY - drag.current.y) * .004, -.2, .7)
      drag.current = { x: e.clientX, y: e.clientY }
    },
    onPointerUp: () => { drag.current = null }, onPointerLeave: () => { drag.current = null },
  } : {} }
}
function Turner({ angle, still, focus }: { angle: RefObject<{ x: number; y: number }>; still?: boolean; focus: boolean }) {
  const { scene } = useThree()
  useFrame((state, delta) => {
    const group = scene.getObjectByName('liasse')
    if (!group) return
    const x = focus ? 0 : angle.current.x, y = focus ? 0 : angle.current.y, dt = delta
    group.rotation.x = still ? x : MathUtils.damp(group.rotation.x, x, 7, dt)
    group.rotation.y = still ? y : MathUtils.damp(group.rotation.y, y, 7, dt)
    if (Math.abs(group.rotation.x - x) + Math.abs(group.rotation.y - y) > .0005) state.invalidate()
  }, -1)
  return null
}

function Shift({ free }: { free?: boolean }) {
  const { camera, size, invalidate } = useThree()
  useEffect(() => {
    // Sur grand écran, le texte occupe la gauche : la scène se décale à droite sans déformer la perspective.
    const wide = size.width > 880
    if ('setViewOffset' in camera) {
      if (free) camera.clearViewOffset()
      else camera.setViewOffset(size.width, size.height, wide ? -size.width * .2 : 0, wide ? 0 : size.height * .2, size.width, size.height)
    }
    invalidate()
  }, [camera, size, free, invalidate])
  return null
}
/** Redessine quand le défilement change l’étape. */
function Wake({ progress }: { progress: RefObject<number> }) {
  const invalidate = useThree(s => s.invalidate)
  useEffect(() => {
    const wake = () => invalidate()
    window.addEventListener('scroll', wake, { passive: true })
    return () => window.removeEventListener('scroll', wake)
  }, [invalidate, progress])
  return null
}

export default function LiasseScene(props: SceneProps) {
  const { leaves, threads, contract, report, free, still, failed, choose, focus, progress } = props
  const [drawn, setDrawn] = useState<Partial<Record<Key, Drawn>>>({})
  const { angle, handlers } = useTurn(free)
  const [grab, setGrab] = useState(0)
  const tags = useRef<HTMLDivElement>(null)
  const main = useMemo(() => threads.find(t => t.off && t.stops.length === 3) ?? threads.find(t => t.off) ?? threads[0], [threads])
  useEffect(() => {
    let live = true
    fontsReady().then(() => Promise.all(leaves.map(drawLeaf))).then(pages => {
      if (!live) return pages.forEach(p => { p.texture.dispose(); p.marks?.dispose() })
      setDrawn({
        ...Object.fromEntries(leaves.map((l, i) => [l.key, pages[i]])),
        ...(contract && { contract: drawContract(contract.name, contract.clauses, contract.active) }),
        ...(report && { report: drawReport(report) }),
      })
    }, () => failed?.())
    return () => { live = false }
  }, [leaves, contract, report, failed])
  return <div className="liasse-canvas" {...handlers} onPointerMove={e => { handlers.onPointerMove?.(e); if (free && e.buttons) setGrab(n => n + 1) }}>
    <Canvas flat shadows="percentage" frameloop="demand" dpr={[1, 1.75]} camera={{ fov: 34, near: .1, far: 60, position: [0, 3, 9.4] }}
      gl={{ antialias: true, alpha: true, powerPreference: 'high-performance' }} onPointerMissed={() => choose?.(null)}
      onCreated={({ gl }) => gl.domElement.addEventListener('webglcontextlost', () => failed?.(), { once: true })}>
      <Shift free={free}/><Wake progress={progress}/>
      {free && <Turner key="turn" angle={angle} still={still} focus={!!focus}/>}
      <Redraw count={grab}/>
      <World {...props} drawn={drawn} main={main} tags={tags}/>
    </Canvas>
    <div className="tags" ref={tags} aria-hidden="true">{main?.stops.map(s => <span className="tag" key={s.key} data-piece={s.key} data-off={main.off && s.key === 'invoice' || undefined}>{s.value.replace('.', ',')}</span>)}</div>
  </div>
}
function Redraw({ count }: { count: number }) {
  const invalidate = useThree(s => s.invalidate)
  useEffect(() => invalidate(), [count, invalidate])
  return null
}
