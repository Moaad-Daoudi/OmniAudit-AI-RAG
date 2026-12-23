import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Cpu, RotateCcw } from 'lucide-react'
import type { Health, HttpApi, ServiceHealth } from './api/http'
import { missing, Remote } from './remote'

const services: Record<ServiceHealth['service'], { name: string; role: string }> = {
  documents: { name: 'Lecture des documents', role: 'Lit les PDF et extrait les champs' },
  rapprochement: { name: 'Audit', role: 'Compare commande, réception et facture, puis rédige la synthèse' },
  contrats: { name: 'Recherche dans les contrats', role: 'Retrouve la clause qui justifie ou non un écart' },
}
const modes: Record<ServiceHealth['ia']['mode'], { label: string; tone: string }> = {
  reelle: { label: 'IA réelle', tone: 'green' },
  simulee: { label: 'IA simulée', tone: 'amber' },
  inconnue: { label: 'Mode IA inconnu', tone: 'amber' },
  aucune: { label: 'Sans modèle de langage', tone: 'blue' },
}

const readers: Record<NonNullable<ServiceHealth['lecture']>, string> = {
  off: 'Règles seules', loading: 'Modèle LiLT en cours de chargement',
  ready: 'Règles + modèle LiLT entraîné', failed: 'Règles seules : le modèle LiLT ne démarre pas',
}

/** Le mode affiché partout : « réelle » seulement si tous les services à IA le confirment. */
export function aiMode({ services: list }: Health): { label: string; tone: string } {
  if (list.some(s => !s.disponible)) return { label: 'Service arrêté', tone: 'red' }
  const used = list.filter(s => s.ia.mode !== 'aucune')
  if (used.some(s => s.ia.mode === 'simulee')) return modes.simulee
  if (!used.length || used.some(s => s.ia.mode !== 'reelle')) return modes.inconnue
  const names = [...new Set(used.map(s => s.ia.modele))].join(', ')
  return { label: 'IA réelle, ' + names, tone: 'green' }
}

export function AiStatus({ api }: { api: HttpApi }) {
  const [mode, setMode] = useState<ReturnType<typeof aiMode>>()
  useEffect(() => {
    let active = true
    const read = () => api.health().then(
      h => { if (active) setMode(aiMode(h)) },
      () => { if (active) setMode({ label: 'État indisponible', tone: 'red' }) },
    )
    read()
    const timer = window.setInterval(read, 60000)
    return () => { active = false; window.clearInterval(timer) }
  }, [api])
  return <Link to="/sante" className="ai-status" data-tone={mode?.tone}>
    <Cpu size={18}/><span>{mode?.label ?? 'Vérification…'}<small>État du système</small></span>
  </Link>
}

export function HealthView({ api }: { api: HttpApi }) {
  const [count, setCount] = useState(0)
  const load = useCallback(() => api.health(), [api, count])
  return <>
    <div className="heading">
      <div><h1>État du système</h1><p>Mesuré à l’ouverture de cette page, service par service.</p></div>
      <button onClick={() => setCount(n => n + 1)}><RotateCcw size={16}/>Vérifier à nouveau</button>
    </div>
    <Remote load={load}>{health => <>
      {health.services.some(s => s.ia.mode === 'simulee') && <p role="alert">
        Les réponses de l’IA sont simulées. Pour utiliser les vrais modèles, arrêtez la plateforme
        puis lancez <code>scripts\demarrer.ps1</code>.
      </p>}
      <div className="services">
        {health.base && health.stockage && <section className="sheet"><h2>Base et fichiers</h2><p>Garde les dossiers, le journal et les PDF d’origine</p>
          <div className="flow"><span className="badge green">Base en marche</span>
            <span className={'badge ' + (health.stockage.disponible ? 'green' : 'red')}>{health.stockage.disponible ? 'Fichiers accessibles' : 'Fichiers inaccessibles'}</span></div>
          <dl className="facts"><div><dt>Temps de réponse</dt><dd>{health.base.delai_ms < 1 ? 'moins de 1 ms' : health.base.delai_ms + ' ms'}</dd></div>
            <div><dt>Place libre</dt><dd>{health.stockage.libre_go == null ? missing : health.stockage.libre_go.toLocaleString('fr-FR') + ' Go'}</dd></div></dl>
        </section>}
        {health.services.map(s => {
        const text = services[s.service], mode = modes[s.ia.mode]
        return <section key={s.service} className="sheet">
          <h2>{text.name}</h2><p>{text.role}</p>
          <div className="flow">
            <span className={'badge ' + (s.disponible ? 'green' : 'red')}>{s.disponible ? 'En marche' : 'Arrêté'}</span>
            {s.disponible && <span className={'badge ' + mode.tone}>{mode.label}</span>}
          </div>
          {s.disponible && <dl className="facts">
            <div><dt>Temps de réponse</dt><dd>{s.delai_ms} ms</dd></div>
            {s.lecture && <div><dt>Lecture des factures</dt><dd>{readers[s.lecture]}</dd></div>}
            {s.ia.modele && <div><dt>Modèle de langage</dt><dd>{s.ia.modele}</dd></div>}
            {s.ia.agent != null && s.ia.mode === 'reelle' && <div><dt>Lecture du contrat</dt><dd>{s.ia.agent ? 'Agent qui choisit ses outils' : 'Étapes fixes'}</dd></div>}
            {s.ia.embeddings && <div><dt>Modèle de recherche</dt><dd>{s.ia.embeddings.split('/').pop()}</dd></div>}
            {s.ia.reclassement != null && <div><dt>Relecture des passages</dt><dd>{!s.ia.reclassement ? 'Absente' : s.ia.affine ? 'Modèle affiné sur des contrats' : 'Modèle d’origine'}</dd></div>}
          </dl>}
        </section>
      })}</div>
    </>}</Remote>
  </>
}

const percent = (v?: string) => v == null ? missing : v.replace('.', ',') + ' %'

export function RulesView({ api }: { api: HttpApi }) {
  const load = useCallback(() => api.health(), [api])
  return <>
    <div className="heading"><div><h1>Règles et tolérances</h1>
      <p>Seuils réellement appliqués par le service d’audit. Les calculs sont exacts et ne passent jamais par l’IA.</p></div></div>
    <Remote load={load}>{health => {
      const t = health.services.find(s => s.service === 'rapprochement')?.ia.tolerances
      if (!t) return <p role="alert">Le service d’audit ne communique pas ses seuils. Consultez l’<Link to="/sante">état du système</Link>.</p>
      const days = t.delivery_grace_days
      return <div className="sheet scroll"><table>
        <thead><tr><th>Contrôle</th><th>Seuil appliqué</th><th>Effet</th></tr></thead>
        <tbody>
          <tr><td>Écart de prix unitaire</td><td><b>{percent(t.price_tolerance_percent)}</b></td><td>Au-delà, la clause du contrat est recherchée</td></tr>
          <tr><td>Écart de quantité</td><td><b>{percent(t.qty_tolerance_percent)}</b></td><td>Facturé comparé au commandé et au reçu</td></tr>
          <tr><td>Arrondi HT / TVA / TTC</td><td><b>{t.rounding_epsilon?.replace('.', ',') ?? missing}</b></td><td>Dans la devise de la facture</td></tr>
          <tr><td>Retard de livraison</td><td><b>{days == null ? missing : days + (days > 1 ? ' jours' : ' jour')}</b></td><td>Délai admis avant de signaler un retard</td></tr>
          <tr><td>Décision finale</td><td><b>Toujours humaine</b></td><td>Aucun dossier n’est approuvé automatiquement</td></tr>
        </tbody>
      </table></div>
    }}</Remote>
  </>
}
