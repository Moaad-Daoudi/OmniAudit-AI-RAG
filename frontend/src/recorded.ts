/** Démonstration en ligne, sans serveur : elle rejoue les réponses enregistrées d’une vraie plateforme.
 *  Écrites par scripts/enregistrer_demo.py. Rien n’est calculé ni inventé ici. */
type Entry = { file: string; type: string }

const locked = 'Démonstration enregistrée : cette action demande la plateforme installée.'
const refuse = (message: string) => Response.json({ message }, { status: 409 })

export async function replay(index: Record<string, Entry>, path: string, init: RequestInit = {}, open: typeof fetch = fetch) {
  const role = new Headers(init.headers).get('X-Demo-Role') ?? 'analyste'
  const asked = path.endsWith('/assistant') && init.body ? JSON.parse(String(init.body)) : null
  const key = asked ? ['POST', path, asked.dossier ?? asked.contrat ?? '', asked.question].join(' ') : `${init.method ?? 'GET'} ${path}`
  const found = index[`${role} ${key}`] ?? index[key]
  if (found) return new Response(await (await open('/reponses/' + found.file)).arrayBuffer(), { headers: { 'Content-Type': found.type } })
  return refuse(asked ? 'Démonstration enregistrée : l’assistant répond ici aux questions proposées. Les autres demandent la plateforme installée.' : locked)
}

export async function install() {
  const open = window.fetch.bind(window)
  const index = await (await open('/reponses/index.json')).json()
  window.fetch = (input, init) => {
    const path = String(input)
    return path.startsWith('/api/') ? replay(index, path, init, open) : open(input, init)
  }
}
