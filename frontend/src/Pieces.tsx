import { pieces, type Kind } from './api/http'

/** L’ordre d’un achat : on commande, on reçoit, on est facturé ; le contrat tranche. */
export const pieceOrder: Kind[] = ['purchase_order', 'goods_received_note', 'invoice', 'contract']

/** La liasse d’un dossier en petit : un onglet par pièce, plein si elle est importée. */
export function Pieces({ types }: { types: string[] }) {
  const absent = pieceOrder.filter(kind => !types.includes(kind))
  const label = absent.length ? 'Il manque : ' + absent.map(kind => pieces[kind].toLowerCase()).join(', ') : 'Les quatre pièces sont là'
  return <span className="pieces-tabs" role="img" aria-label={label} title={label}>
    {pieceOrder.map(kind => <i key={kind} data-piece={kind} data-absent={absent.includes(kind) || undefined}/>)}</span>
}
