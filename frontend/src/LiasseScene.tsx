import { useEffect, useMemo, useRef, useState, type RefObject } from 'react'
import { Canvas, useFrame, useThree } from '@react-three/fiber'
import { CylinderGeometry, DoubleSide, Group, MathUtils, PlaneGeometry, Quaternion, Vector3, type Material, type Mesh, type MeshStandardMaterial } from 'three'
import { order, type Leaf, type PageKey, type Thread } from './liasse'
import { drawLeaf, fontsReady, place, type Drawn } from './drawing'

export type SceneProps = {
  leaves: Leaf[]
  threads: Thread[]
  /** Distance entre les pièces, 1 au départ. */
  spread: number
  focus: PageKey | null
  choose: (key: PageKey | null) => void
  still: boolean
  failed: () => void
}
type Sheets = Partial<Record<PageKey, Group>>
type Angle = { x: number; y: number }

const SIZE = 3.1, GAP = 1.75
const up = new Vector3(0, 1, 0), start = new Vector3(), end = new Vector3(), axis = new Vector3(), front = new Vector3(), turn = new Quaternion()
const rod = new CylinderGeometry(1, 1, 1, 8, 1)

function Sheet({ name, drawn, sheets, over, choose }: {
  name: PageKey; drawn: Drawn; sheets: RefObject<Sheets>; over: (key: PageKey | null) => void; choose: (key: PageKey) => void
}) {
  const geometry = useMemo(() => new PlaneGeometry(1, drawn.ratio), [drawn.ratio])
  useEffect(() => () => { geometry.dispose(); drawn.texture.dispose(); drawn.marks?.dispose() }, [geometry, drawn])
  return <group scale={SIZE} ref={group => { if (group) sheets.current[name] = group; else delete sheets.current[name] }}>
    <mesh args={[geometry]} castShadow receiveShadow onPointerOver={e => { e.stopPropagation(); over(name) }} onPointerOut={() => over(null)}
      onClick={e => { if (e.delta < 6) { e.stopPropagation(); choose(name) } }}>
      <meshStandardMaterial map={drawn.texture} side={DoubleSide} transparent alphaTest={.02} roughness={.92}/>
    </mesh>
    <mesh args={[geometry]} position-z={.004} raycast={() => null}>
      <meshBasicMaterial map={drawn.marks} transparent depthWrite={false} opacity={0}/>
    </mesh>
  </group>
}

function World({ leaves, threads, spread, focus, choose, still, drawn, main, tags, angle }: SceneProps & {
  drawn: Partial<Record<PageKey, Drawn>>; main?: Thread; tags: RefObject<HTMLDivElement | null>; angle: RefObject<Angle>
}) {
  const { invalidate, size, camera } = useThree()
  const sheets = useRef<Sheets>({})
  const root = useRef<Group>(null)
  const strings = useRef<Group>(null)
  const now = useRef<{ spread: number; focus: number; key: PageKey | null }>({ spread: .3, focus: 0, key: null })
  const [over, setOver] = useState<PageKey | null>(null)
  const byKey = useMemo(() => new Map(leaves.map(l => [l.key, l])), [leaves])
  const links = useMemo(() => threads.flatMap(t => t.stops.slice(1).map((to, i) => ({ id: t.id + i, off: t.off, from: t.stops[i], to }))), [threads])

  useEffect(() => {
    // Plus la vue est étroite, plus la caméra recule pour garder les pièces entières.
    camera.position.set(0, 1.1, 9.6 * Math.max(.82, .85 * size.height / size.width))
    camera.lookAt(0, .1, 0)
    invalidate()
  }, [camera, size, invalidate])
  useEffect(() => {
    document.body.style.cursor = over ? 'pointer' : ''
    return () => { document.body.style.cursor = '' }
  }, [over])
  useEffect(() => invalidate(), [focus, spread, drawn, invalidate])

  /** Place une valeur imprimée dans le repère des pièces. */
  function spot(stop: Thread['stops'][number], out: Vector3) {
    const sheet = sheets.current[stop.key], page = byKey.get(stop.key)
    if (!sheet || !page) return false
    const { x, y } = place(stop.mark, page)
    sheet.updateMatrix()
    out.set(x, y, .003).applyMatrix4(sheet.matrix)
    return true
  }

  useFrame((_, dt) => {
    const s = now.current, group = root.current!
    const reach = (a: number, b: number, speed: number) => still ? b : MathUtils.damp(a, b, speed, dt)
    s.spread = reach(s.spread, spread, 4)
    if (focus) s.key = focus
    s.focus = reach(s.focus, focus ? 1 : 0, 7)
    const x = focus ? 0 : angle.current.x, y = focus ? 0 : angle.current.y
    group.rotation.x = reach(group.rotation.x, x, 7)
    group.rotation.y = reach(group.rotation.y, y, 7)
    group.updateMatrixWorld()

    for (const [key, sheet] of Object.entries(sheets.current) as [PageKey, Group][]) {
      const picked = key === s.key ? s.focus : 0
      sheet.position.set(0, over === key && !focus ? .37 : .25, (order.indexOf(key) - 1) * GAP * s.spread)
      sheet.rotation.set(0, 0, 0)
      if (picked > .001) {
        // La pièce choisie vient se poser face au lecteur.
        front.set(0, .1, 2).applyAxisAngle(axis.set(1, 0, 0), -group.rotation.x).applyAxisAngle(up, -group.rotation.y)
        sheet.position.lerp(front, picked)
        sheet.rotation.set(-group.rotation.x * picked, -group.rotation.y * picked, 0)
      }
      const [page, marks] = sheet.children as Mesh[]
      ;(page.material as MeshStandardMaterial).opacity = focus && key !== s.key ? 1 - .72 * s.focus : 1
      ;(marks.material as Material).opacity = picked
    }

    // Les fils partent de l’endroit exact où la valeur est imprimée.
    const seen = 1 - s.focus
    strings.current!.children.forEach((child, i) => {
      const link = links[i], mesh = child as Mesh
      mesh.visible = seen > .01 && spot(link.from, start) && spot(link.to, end)
      if (!mesh.visible) return
      ;(mesh.material as Material).opacity = seen * (link.off ? 1 : .7)
      const width = link.off ? .02 : .007
      mesh.scale.set(width, start.distanceTo(end), width)
      mesh.position.copy(start).lerp(end, .5)
      mesh.quaternion.copy(turn.setFromUnitVectors(up, axis.copy(end).sub(start).normalize()))
    })
    // Les valeurs du fil rompu s’écrivent à côté de chaque pièce, en vrai texte.
    camera.updateMatrixWorld()
    main?.stops.forEach((stop, i) => {
      const tag = tags.current?.children[i] as HTMLElement | undefined
      if (!tag) return
      tag.style.opacity = String(seen > .7 && spot(stop, start) ? (seen - .7) / .3 : 0)
      start.applyMatrix4(group.matrixWorld).project(camera)
      tag.style.transform = `translate(${(start.x + 1) / 2 * size.width}px,${(1 - start.y) / 2 * size.height}px) translate(-50%,-170%)`
    })
    if (Math.abs(s.spread - spread) + Math.abs(s.focus - (focus ? 1 : 0)) + Math.abs(group.rotation.x - x) + Math.abs(group.rotation.y - y) > .001) invalidate()
  })

  return <>
    <hemisphereLight args={['#ffffff', '#c9d8d2', 2.7]}/>
    <directionalLight position={[3.5, 7, 6]} intensity={1.05} castShadow shadow-mapSize={[1024, 1024]} shadow-bias={-.0006} shadow-radius={6}
      shadow-camera-left={-6} shadow-camera-right={6} shadow-camera-top={6} shadow-camera-bottom={-6}/>
    <group ref={root} rotation={[.05, -.2, 0]}>
      {leaves.map(({ key }) => drawn[key] && <Sheet key={key} name={key} drawn={drawn[key]} sheets={sheets}
        over={k => { setOver(k); invalidate() }} choose={k => choose(focus === k ? null : k)}/>)}
      <group ref={strings}>{links.map(l => <mesh key={l.id} geometry={rod} renderOrder={3}>
        <meshBasicMaterial color={l.off ? '#ff4b36' : '#d3b066'} transparent opacity={0} depthWrite={false} toneMapped={false}/>
      </mesh>)}</group>
    </group>
  </>
}

function Bridge({ wake }: { wake: RefObject<() => void> }) {
  const invalidate = useThree(s => s.invalidate)
  useEffect(() => { wake.current = () => invalidate() }, [invalidate, wake])
  return null
}

/** Les trois vraies pages l’une derrière l’autre, que l’on tourne à la souris ou au doigt. */
export default function LiasseScene(props: SceneProps) {
  const { leaves, threads, choose, failed } = props
  const [drawn, setDrawn] = useState<Partial<Record<PageKey, Drawn>>>({})
  const drag = useRef<Angle | null>(null)
  const angle = useRef<Angle>({ x: .14, y: -.8 })
  const wake = useRef(() => {})
  const tags = useRef<HTMLDivElement>(null)
  const main = useMemo(() => threads.find(t => t.off && t.stops.length === 3) ?? threads.find(t => t.off) ?? threads[0], [threads])
  useEffect(() => {
    let live = true
    fontsReady().then(() => Promise.all(leaves.map(drawLeaf))).then(pages => {
      if (live) setDrawn(Object.fromEntries(leaves.map((l, i) => [l.key, pages[i]])))
      else pages.forEach(p => { p.texture.dispose(); p.marks?.dispose() })
    }, failed)
    return () => { live = false }
  }, [leaves, failed])
  return <div className="liasse-canvas"
    onPointerDown={e => { drag.current = { x: e.clientX, y: e.clientY } }} onPointerUp={() => { drag.current = null }} onPointerLeave={() => { drag.current = null }}
    onPointerMove={e => {
      if (!drag.current) return
      angle.current = { y: MathUtils.clamp(angle.current.y + (e.clientX - drag.current.x) * .006, -1.35, 1.35), x: MathUtils.clamp(angle.current.x + (e.clientY - drag.current.y) * .004, -.2, .7) }
      drag.current = { x: e.clientX, y: e.clientY }
      wake.current()
    }}>
    <Canvas flat shadows="percentage" frameloop="demand" dpr={[1, 1.75]} camera={{ fov: 34, near: .1, far: 60 }}
      gl={{ antialias: true, alpha: true, powerPreference: 'high-performance' }} onPointerMissed={() => choose(null)}
      onCreated={({ gl }) => gl.domElement.addEventListener('webglcontextlost', failed, { once: true })}>
      <Bridge wake={wake}/>
      <World {...props} {...{ drawn, main, tags, angle }}/>
    </Canvas>
    <div className="tags" ref={tags} aria-hidden="true">{main?.stops.map(s => <span className="tag" key={s.key} data-piece={s.key} data-off={main.off && s.key === 'invoice' || undefined}>{s.value.replace('.', ',')}</span>)}</div>
  </div>
}
