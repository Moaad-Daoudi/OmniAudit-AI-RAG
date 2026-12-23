/** La gravure d’un dossier : un guillochis calculé, comme sur un billet.
 *
 *  Un pétale par contrôle. Trois familles de traits, une par pièce : commande, réception, facture.
 *  `d` déforme le pétale selon la taille de l’écart, `h` le colore quand le contrat ne l’admet pas.
 *  Le même calcul existe ici pour les petites gravures et dans le shader pour la grande. */
export type Petal = { d: number; h: number; label?: string; value?: string }

export const MAX = 12
const TAU = Math.PI * 2
const WAVES = [[3, 4, 2], [4, 3, 2], [3, 5, 2], [5, 3, 2], [4, 5, 3]]

/** Le tracé propre à un dossier : toujours le même pour le même identifiant. */
export function seed(id: string) {
  let hash = 2166136261
  for (const c of id) hash = Math.imul(hash ^ c.charCodeAt(0), 16777619) >>> 0
  return { waves: WAVES[hash % WAVES.length], lobe: .055 + (hash >>> 8) % 40 / 1000 }
}

/** Au-delà de douze contrôles, des voisins partagent un pétale : le plus grave l’emporte. */
export function petals(all: Petal[]): Petal[] {
  if (!all.length) return Array.from({ length: 7 }, () => ({ d: 0, h: 0 }))
  if (all.length < 3) return [...all, ...Array.from({ length: 3 - all.length }, () => ({ d: 0, h: 0 }))]
  if (all.length <= MAX) return all
  return Array.from({ length: MAX }, (_, i) => all
    .slice(Math.floor(i * all.length / MAX), Math.floor((i + 1) * all.length / MAX))
    .reduce((worst, p) => p.h > worst.h || (p.h === worst.h && p.d > worst.d) ? p : worst))
}

const MID = [1.02, .74, .46], AMP = [.17, .19, .15]

/** Un point du tracé, à plat, dans un cercle de rayon 1,5 environ, avec la part d’écart à cet endroit. */
export function point(list: Petal[], { waves, lobe }: ReturnType<typeof seed>, family: number, phase: number, turn: number) {
  const n = list.length, th = turn * TAU, k = waves[family] * n
  const wave = Math.cos(n * th)
  let r = MID[family] + lobe * wave + AMP[family] * (.62 + .38 * wave) * Math.sin(k * th + phase)
  let red = 0
  list.forEach(({ d, h }, i) => {
    if (!d) return
    const x = ((th - TAU * i / n + Math.PI) % TAU + TAU) % TAU - Math.PI
    const g = Math.exp(-x * x * .7 * n * n) * Math.min(d, 2.2)
    r += g * (.08 + .1 * Math.sin(k * 1.5 * th + phase * 2))
    red += g * h
  })
  return { x: r * Math.sin(th), y: -r * Math.cos(th), red: Math.min(1, red * 1.5) }
}

export const VERTEX = `attribute vec3 a;
uniform float d[${MAX}],h[${MAX}];uniform float n,open,time,asp,zoom,lobe;uniform vec2 rot,shift;uniform vec3 waves;
varying float bad,depth,fam;
const float T=6.2831853;
void main(){
  float th=a.x*T,s=a.y*T,f=a.z;fam=f;
  float wave=cos(n*th);
  float mid=f<.5?1.02:(f<1.5?.74:.46),amp=f<.5?.17:(f<1.5?.19:.15);
  float k=n*(f<.5?waves.x:(f<1.5?waves.y:waves.z));
  float w=sin(k*th+s+time*.12*(f-1.));
  float r=mid+lobe*wave+amp*(.62+.38*wave)*w;
  float z=.17*cos(k*th+s)*(.6+.4*wave)+(1.-f)*(.05+open*.62);
  bad=0.;
  for(int i=0;i<${MAX};i++){
    if(float(i)>=n)break;
    float x=mod(th-T*float(i)/n+T*.5,T)-T*.5;
    float g=exp(-x*x*.7*n*n)*min(d[i],2.2);
    bad+=g*h[i];
    r+=g*(.08+.1*sin(k*1.5*th+s*2.));
    z+=g*.34*sin(s*2.+k*th);
  }
  vec3 p=vec3(r*sin(th),r*cos(th),z);
  float cy=cos(rot.x),sy=sin(rot.x),cx=cos(rot.y),sx=sin(rot.y);
  p=vec3(cy*p.x+sy*p.z,p.y,-sy*p.x+cy*p.z);
  p=vec3(p.x,cx*p.y-sx*p.z,sx*p.y+cx*p.z);
  depth=p.z;
  float w2=3.6-p.z;
  gl_Position=vec4((p.x+shift.x)*zoom*min(1.,1./asp),(p.y+shift.y)*zoom*min(asp,1.),0.,w2);
}`
export const FRAGMENT = `precision mediump float;
uniform vec3 c0,c1,c2,red;uniform float alpha;varying float bad,depth,fam;
void main(){
  vec3 c=fam<.5?c0:(fam<1.5?c1:c2);
  float b=clamp(bad*1.5,0.,1.);
  gl_FragColor=vec4(mix(c,red,b),1.)*clamp(alpha*(.72+.4*depth+b*.35),0.,1.);
}`
