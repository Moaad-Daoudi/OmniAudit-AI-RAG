"""Prépare les exemples pour affiner le second modèle de recherche (questions en français, contrats en anglais).

    .venv\\Scripts\\python.exe -m ia.training.pairs

Un exemple est une question, un passage qui y répond et sept passages du même contrat qui n'y répondent pas.
Les réponses viennent des juristes de CUAD. Trois précautions, vérifiées par les tests :
- aucun contrat des mesures, ni aucun autre contrat de la même société ;
- aucune question des mesures : elles sont formulées autrement ;
- cinq sujets des mesures ne sont jamais appris (RESERVED). Ils disent si le modèle a compris comment
  relier les deux langues, ou seulement retenu les sujets vus.
Les textes restent hors du dépôt, dans <TRIVIUM_DATASETS>/trivium/models/reranker.
"""

from __future__ import annotations

import json
import os
import random
import re
from pathlib import Path

from evaluation import search_bilingual, search_real_contracts
from evaluation.search_real_contracts import cuad, shingles
from ia.rerank import pieces

# Tirés au sort par empreinte, avant tout entraînement.
RESERVED = (
    "Warranty Duration",
    "Liquidated Damages",
    "Audit Rights",
    "Minimum Commitment",
    "Termination For Convenience",
)
NEGATIVES, KEYWORD_NEGATIVES, VALIDATION, SEED = 7, 5, 30, 0
QUESTIONS = {
    "Expiration Date": (
        "When does this agreement expire?",
        "Quelle est la durée du contrat ?",
        "À quel moment l'accord prend-il fin ?",
        "Le contrat est conclu pour combien d'années ?",
    ),
    "Renewal Term": (
        "Does the agreement renew automatically?",
        "Que se passe-t-il à la fin de la première période ?",
        "Pour quelle durée le contrat est-il prolongé ?",
        "Y a-t-il une tacite reconduction ?",
    ),
    "Notice Period To Terminate Renewal": (
        "When must a party give notice of non-renewal?",
        "Combien de jours avant l'échéance faut-il s'opposer à la prolongation ?",
        "Comment empêcher la tacite reconduction ?",
        "Quel est le délai pour dire qu'on ne prolonge pas ?",
    ),
    "Governing Law": (
        "What law applies to this agreement?",
        "Quel est le droit applicable ?",
        "Sous quelle législation le contrat est-il interprété ?",
        "Les lois de quel État régissent l'accord ?",
    ),
    "Anti-Assignment": (
        "Is assignment allowed without consent?",
        "La cession du contrat est-elle autorisée ?",
        "Puis-je transmettre mes droits à un tiers ?",
        "Une cession demande-t-elle un accord écrit ?",
    ),
    "Exclusivity": (
        "Does one party have exclusive rights?",
        "Le distributeur a-t-il l'exclusivité ?",
        "Est-il interdit d'acheter chez un concurrent ?",
        "Le contrat accorde-t-il des droits exclusifs ?",
    ),
    "Price Restrictions": (
        "Can prices be changed during the term?",
        "De combien le prix peut-il augmenter ?",
        "Le prix est-il bloqué pendant le contrat ?",
        "Quelles sont les limites à une révision de prix ?",
    ),
    "Volume Restriction": (
        "Is there a maximum quantity?",
        "Quelle quantité maximale peut-on commander ?",
        "Un supplément est-il dû au-delà d'un certain volume ?",
        "L'usage est-il limité à un nombre ?",
    ),
    "Cap On Liability": (
        "What is the liability cap?",
        "Quel plafond s'applique aux dommages ?",
        "Jusqu'à quel montant le fournisseur est-il responsable ?",
        "Les dommages indirects sont-ils exclus ?",
    ),
    "Insurance": (
        "Must a party carry insurance?",
        "Une assurance responsabilité est-elle obligatoire ?",
        "Quel montant d'assurance est demandé ?",
        "Faut-il fournir une attestation d'assurance ?",
    ),
    "License Grant": (
        "What licence is granted?",
        "Quelle licence est accordée ?",
        "Peut-on utiliser la marque de l'autre partie ?",
        "Quels droits d'utilisation sont donnés ?",
    ),
    "Post-Termination Services": (
        "What remains due after termination?",
        "Que faut-il faire après la fin du contrat ?",
        "Peut-on écouler le stock après la résiliation ?",
        "Quelles obligations continuent après l'échéance ?",
    ),
    "Revenue/Profit Sharing": (
        "Is revenue shared between the parties?",
        "Y a-t-il un partage des revenus ?",
        "Quel pourcentage des ventes est reversé ?",
        "Une commission ou une redevance est-elle prévue ?",
    ),
    "Non-Transferable License": (
        "Is the licence transferable?",
        "La licence peut-elle être transférée ?",
        "Peut-on céder la licence à quelqu'un d'autre ?",
        "La licence est-elle personnelle ?",
    ),
    "Ip Ownership Assignment": (
        "Who owns the intellectual property created?",
        "À qui appartiennent les créations ?",
        "La propriété intellectuelle est-elle cédée ?",
        "Qui possède les inventions faites pendant le contrat ?",
    ),
    "Change Of Control": (
        "What happens on a change of control?",
        "Que se passe-t-il si une société est rachetée ?",
        "Un changement d'actionnaire permet-il de résilier ?",
        "Une fusion a-t-elle un effet sur le contrat ?",
    ),
    "Non-Compete": (
        "Is competition restricted?",
        "Y a-t-il une clause de non-concurrence ?",
        "Peut-on vendre des produits concurrents ?",
        "Une partie s'interdit-elle de concurrencer l'autre ?",
    ),
    "Uncapped Liability": (
        "Which losses are not capped?",
        "Dans quels cas la responsabilité est-elle illimitée ?",
        "Qu'est-ce qui échappe au plafond de responsabilité ?",
        "La faute lourde est-elle plafonnée ?",
    ),
    "Covenant Not To Sue": (
        "Did a party agree not to challenge the other's rights?",
        "Une partie renonce-t-elle à contester les marques de l'autre ?",
        "Y a-t-il un engagement de ne pas poursuivre ?",
        "Peut-on contester la propriété de la marque ?",
    ),
    "Rofr/Rofo/Rofn": (
        "Is there a right of first refusal?",
        "Existe-t-il un droit de préférence ?",
        "Une partie est-elle prioritaire sur une nouvelle offre ?",
        "Faut-il proposer d'abord à l'autre partie ?",
    ),
    "Irrevocable Or Perpetual License": (
        "Is the licence perpetual?",
        "La licence est-elle perpétuelle ?",
        "La licence peut-elle être retirée ?",
        "Le droit d'utilisation dure-t-il pour toujours ?",
    ),
    "No-Solicit Of Employees": (
        "Can a party hire the other's employees?",
        "Peut-on embaucher les salariés de l'autre partie ?",
        "Le débauchage du personnel est-il interdit ?",
        "Y a-t-il une clause de non-sollicitation du personnel ?",
    ),
    "No-Solicit Of Customers": (
        "Can a party solicit the other's customers?",
        "Peut-on démarcher les clients de l'autre partie ?",
        "Est-il interdit de détourner la clientèle ?",
        "Les clients du partenaire sont-ils protégés ?",
    ),
    "Joint Ip Ownership": (
        "Is any intellectual property jointly owned?",
        "Y a-t-il une copropriété des résultats ?",
        "Les droits sont-ils détenus en commun ?",
        "Qui possède ce qui est développé ensemble ?",
    ),
    "Non-Disparagement": (
        "May a party criticise the other publicly?",
        "Peut-on dire du mal de l'autre partie ?",
        "Y a-t-il une clause de non-dénigrement ?",
        "Une partie doit-elle protéger la réputation de l'autre ?",
    ),
    "Third Party Beneficiary": (
        "Does a third party benefit from the agreement?",
        "Un tiers peut-il invoquer le contrat ?",
        "Le contrat profite-t-il à quelqu'un d'autre ?",
        "Qui, hors des parties, peut faire appliquer l'accord ?",
    ),
    "Most Favored Nation": (
        "Is the buyer promised the best price?",
        "Avons-nous droit au meilleur tarif ?",
        "Le fournisseur garantit-il le prix le plus bas accordé à ses clients ?",
        "Y a-t-il une clause du client le plus favorisé ?",
    ),
}


def folder() -> Path:
    return Path(os.environ["TRIVIUM_DATASETS"]) / "trivium" / "models" / "reranker"


def company(title: str) -> str:
    """Le nom de la société, au début du titre CUAD, sans ponctuation : « ACMEINC »."""
    return re.sub(r"\W", "", re.split(r"[_\d]", title)[0]).upper()


def allowed(data: list[dict]) -> list[int]:
    """Les contrats qui n'ont servi, et ne serviront, à aucune mesure."""
    measured = {
        int(number)
        for frozen in (search_real_contracts.FROZEN, search_bilingual.FROZEN)
        for number in json.loads(frozen.read_text(encoding="utf-8"))["texts"]
    }
    companies = {company(data[n]["title"]) for n in measured}
    return [n for n, c in enumerate(data) if n not in measured and company(c["title"]) not in companies]


def passages(number: int, text: str, settings) -> list[tuple[int, str]]:
    """Le découpage de la plateforme, puis les morceaux que lit le second modèle."""
    from rag_service.app.ingestion.chunking import chunk_document
    from rag_service.app.ingestion.clauses import parse_clauses
    from rag_service.app.ingestion.loader import Page
    from rag_service.app.ingestion.normalize import normalize_pages

    pages = normalize_pages([Page(number=1, text=text)])
    chunks = chunk_document(str(number), None, pages, parse_clauses(pages), settings, language="en")
    return [(place, piece) for place, chunk in enumerate(chunks) for piece in pieces(chunk.text)]


def group(question: str, english: str, wanted: set, parts: list[tuple[int, str]], rng: random.Random) -> dict | None:
    """Un passage juste et sept faux : cinq qui partagent des mots avec la question, le reste au hasard."""
    right = [(place, piece) for place, piece in parts if wanted & shingles(piece)]
    if not right:
        return None
    places = {place for place, _ in right}
    others = [piece for place, piece in parts if place not in places and len(piece.split()) > 5]
    if len(others) < NEGATIVES:
        return None
    asked = {w for w in re.findall(r"\w+", english.lower()) if len(w) > 3}
    rng.shuffle(others)
    others.sort(key=lambda piece: -len(asked & set(re.findall(r"\w+", piece.lower()))))
    chosen = others[:KEYWORD_NEGATIVES] + rng.sample(others[KEYWORD_NEGATIVES:], NEGATIVES - KEYWORD_NEGATIVES)
    return {"question": question, "passages": [rng.choice(right)[1], *chosen]}


def main() -> int:
    from rag_service.app.config import Settings

    data, settings, rng = cuad(), Settings(), random.Random(SEED)
    numbers = allowed(data)
    rng.shuffle(numbers)
    counts = {}
    folder().mkdir(parents=True, exist_ok=True)
    for name, chosen in (("validation", numbers[:VALIDATION]), ("train", numbers[VALIDATION:])):
        rows = []
        for number in chosen:
            paragraph = data[number]["paragraphs"][0]
            parts = passages(number, paragraph["context"], settings)
            for qa in paragraph["qas"]:
                topic = qa["id"].split("__")[-1]
                if qa["is_impossible"] or topic not in QUESTIONS:
                    continue
                wanted = set().union(*(shingles(a["text"]) for a in qa["answers"]))
                english, *french = QUESTIONS[topic]
                # Une question sur quatre en anglais : le modèle ne doit pas perdre ce qu'il sait déjà.
                question = english if rng.random() < 0.25 else rng.choice(french)
                if wanted and (row := group(question, english, wanted, parts, rng)):
                    rows.append({"contract": number, "topic": topic, **row})
        lines = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
        (folder() / f"{name}.jsonl").write_text(lines, encoding="utf-8", newline="\n")
        counts[name] = {"contracts": len(chosen), "examples": len(rows)}
    print(json.dumps(counts))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
