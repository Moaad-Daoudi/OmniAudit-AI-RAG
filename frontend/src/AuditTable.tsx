import type { ReactNode } from 'react'
import type { AuditReport, ContractCitation } from './api/schemas'
import type { Control } from './controls'
import { contractCheck, exactFormula, explain, sentence } from './findings'
import { order, type PageKey } from './liasse'
import { Crop, type PageImage } from './pages'

const heads: Record<PageKey, string> = { purchase_order: 'Commande', goods_received_note: 'Réception', invoice: 'Facture' }

type Props = {
  rows: Control[]
  chosen: number
  choose: (index: number) => void
  report: Pick<AuditReport, 'contract_penalties'>
  currency: string | null
  numbers: Partial<Record<PageKey, string | null>>
  /** Identifiant de chaque pièce, pour montrer la valeur imprimée. */
  ids: Partial<Record<PageKey, string>>
  load: PageImage
  open?: (citation: ContractCitation) => ReactNode
  children?: ReactNode
}

/** Tout le contrôle sur une feuille : les trois pièces, l’écart, la réponse du contrat, et la preuve à droite. */
export default function AuditTable({ rows, chosen, choose, report, currency, numbers, ids, load, open, children }: Props) {
  const row = rows[Math.min(chosen, rows.length - 1)]
  return <div className="audit">
    <div className="scroll"><table>
      <thead><tr><th scope="col">Contrôle</th>{order.map(k => <th scope="col" key={k} data-piece={k}>{heads[k]}<small>{numbers[k] ?? '–'}</small></th>)}
        <th scope="col">Écart</th><th scope="col">Contrat</th></tr></thead>
      <tbody>{rows.map((r, i) => <tr key={r.id} data-tone={r.tone} aria-selected={r === row} onClick={() => choose(i)}>
        <th scope="row"><button type="button" aria-pressed={r === row} onClick={e => { e.stopPropagation(); choose(i) }}>{r.name}{r.detail && <small>{r.detail}</small>}</button></th>
        {order.map(k => <td key={k}>{r.cells[k]?.text ?? ''}</td>)}
        <td className="gap">{r.gap}</td><td className="verdict">{r.verdict}</td>
      </tr>)}</tbody>
    </table></div>
    {row && <aside className="proof" aria-live="polite" aria-label="Preuve de la ligne choisie"><Proof key={row.id} {...{ row, report, currency, ids, load, open }}/></aside>}
    {children && <div className="audit-foot">{children}</div>}
  </div>
}

function Proof({ row, report, currency, ids, load, open }: Pick<Props, 'report' | 'currency' | 'ids' | 'load' | 'open'> & { row: Control }) {
  const f = row.finding
  const check = f && contractCheck(report.contract_penalties?.[f.discrepancy_id])
  const [main, ...others] = f?.contract_analysis?.citations ?? []
  const quote = (c: ContractCitation) => <div key={c.clause_number + c.page + c.quote}><blockquote>« {c.quote} »</blockquote>
    <p className="where">Article {c.clause_number}, page {c.page} {open?.(c)}</p></div>
  return <>
    <h2>{row.name}{row.detail && <small>{row.detail}</small>}</h2>
    {f ? <p>{explain(f)}</p> : <p>{row.tone === 'grey' ? 'Une valeur manque sur une pièce : la comparaison n’a pas pu se faire.' : 'Les valeurs imprimées concordent.'}</p>}
    <dl className="printed">{order.map(k => {
      const cell = row.cells[k], id = ids[k]
      return cell?.place && id ? <div key={k} data-piece={k}><dt>{heads[k]}</dt><dd><Crop load={load} piece={id} page={cell.place.page} zone={cell.place}
        alt={`${heads[k]} : ${cell.text}, tel qu’imprimé`}/></dd></div> : null
    })}</dl>
    {f && <>
      <pre>{exactFormula(f, currency)}</pre>
      <h3>{row.verdict}</h3>
      {check && <p>{check}</p>}
      {f.contract_analysis?.status === 'ambiguous' && <p>{sentence(f.contract_analysis.reasoning_summary)}</p>}
      {main ? quote(main) : <p>{f.contract_analysis ? 'Aucun article applicable retrouvé.' : 'Cet écart se constate sans le contrat.'}</p>}
      {!!others.length && <details><summary>{others.length > 1 ? `${others.length} autres articles` : 'Un autre article'}</summary>{others.map(quote)}</details>}
    </>}
  </>
}
