"""Question en français, contrat en anglais : faut-il traduire la question avant de chercher ?

    python -m evaluation.search_bilingual choisir                    # fige les nouvelles questions, une seule fois
    python -m evaluation.search_bilingual noter --partie reglage     # choisit la méthode
    python -m evaluation.search_bilingual noter --partie confirmation
    python -m evaluation.search_bilingual calculer

La partie « reglage » est celle de search_real_contracts (15 contrats). La partie « confirmation » réunit
les contrats CUAD jamais utilisés jusqu'ici, avec des questions écrites autrement : la méthode est choisie
sur la première, le résultat publié vient de la seconde. Les textes de CUAD restent hors du dépôt.
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import date
from pathlib import Path

from evaluation import search_real_contracts as real

FROZEN = Path(__file__).resolve().parent / "cuad_questions_confirmation.json"
OUT = Path(__file__).resolve().parent / "results" / "search_bilingual.json"
RAW = real.ROOT / ".model-cache"
FRESH = 200  # tous les contrats qui restent après « reglage » et « mesure »
WORDING = {
    "Expiration Date": "Jusqu'à quelle date ce contrat est-il valable ?",
    "Renewal Term": "Le contrat est-il reconduit automatiquement, et pour combien de temps ?",
    "Notice Period To Terminate Renewal": "Combien de temps à l'avance faut-il prévenir si on ne veut pas reconduire ?",
    "Governing Law": "Le contrat relève du droit de quel pays ou de quel État ?",
    "Termination For Convenience": "Peut-on mettre fin au contrat à tout moment, sans faute de l'autre partie ?",
    "Anti-Assignment": "Faut-il l'accord de l'autre partie pour transférer le contrat ?",
    "Exclusivity": "Une des parties s'engage-t-elle à ne travailler qu'avec l'autre ?",
    "Price Restrictions": "Le fournisseur peut-il augmenter ses prix librement ?",
    "Minimum Commitment": "Sommes-nous obligés d'acheter une quantité minimale ?",
    "Volume Restriction": "Y a-t-il un plafond de quantité ou d'utilisation, et que coûte un dépassement ?",
    "Cap On Liability": "Quel est le montant maximal dont une partie peut être redevable ?",
    "Liquidated Damages": "Quelle somme faut-il payer en cas de rupture anticipée ou de manquement ?",
    "Warranty Duration": "Pendant combien de temps les produits sont-ils garantis ?",
    "Insurance": "Quelles couvertures d'assurance le contrat exige-t-il ?",
    "Audit Rights": "A-t-on le droit de vérifier les livres et registres du partenaire ?",
}
METHODS = ("question_seule", "question_traduite", "question_humaine_en")


def fresh(data: list[dict]) -> dict:
    """Même tirage que search_real_contracts, à la suite des 60 contrats déjà utilisés."""
    known = set(json.loads(real.FROZEN.read_text(encoding="utf-8"))["texts"])
    sizes = dict(real.CONTRACTS)
    real.CONTRACTS["confirmation"] = FRESH
    try:
        found = real.pick(data)
    finally:
        real.CONTRACTS.clear()
        real.CONTRACTS.update(sizes)
    rows = [r for r in found["questions"] if r["part"] == "confirmation"]
    texts = {str(r["contract"]): found["texts"][str(r["contract"])] for r in rows}
    if known & set(texts):
        raise SystemExit("Un contrat déjà utilisé serait repris : mesure impossible.")
    return {"source": found["source"], "texts": texts, "questions": rows}


def score(part: str, answers: bool) -> None:
    from ia.bilingue import BilingualRetriever, Translator
    from ia.quote_anchor import Anchored
    from ia.rerank import RerankingRetriever
    from rag_service.app.indexing import run_ingestion
    from rag_service.app.rag.ollama_client import OllamaClient
    from rag_service.app.rag.pipeline import RagPipeline
    from rag_service.app.retrieval.fulltext import InMemoryFullTextIndex
    from rag_service.app.retrieval.hybrid import HybridRetriever
    from rag_service.app.retrieval.vector_store import InMemoryVectorStore

    frozen = json.loads((real.FROZEN if part == "reglage" else FROZEN).read_text(encoding="utf-8"))
    data, (settings, embedder, reranker) = real.cuad(), real.tools()
    vectors, index = InMemoryVectorStore(), InMemoryFullTextIndex(settings)
    first = HybridRetriever(embedder, vectors, index, settings)
    llm = OllamaClient(settings.OLLAMA_BASE_URL, model_tag=real.MODEL, settings=settings)
    alone = RerankingRetriever(first, real.Memo(reranker))
    both = BilingualRetriever(RerankingRetriever(first, real.Memo(reranker)), Translator(llm))
    pipelines = {
        "question_seule": RagPipeline(alone, Anchored(llm), settings),
        "question_traduite": RagPipeline(both, Anchored(llm), settings),
    }
    questions, indexed, rows = [q for q in frozen["questions"] if q["part"] == part], set(), []
    for done, question in enumerate(questions, 1):
        number, topic = str(question["contract"]), question["topic"]
        paragraph = data[question["contract"]]["paragraphs"][0]
        if number not in indexed:
            if real.digest(paragraph["context"]) != frozen["texts"][number]:
                raise SystemExit(f"Le contrat {number} de CUAD a changé : mesure impossible.")
            page = real.OnePage(paragraph["context"])
            run_ingestion(number, None, page, embedder, vectors, index, settings, language="en")
            indexed.add(number)
        qa = next(q for q in paragraph["qas"] if q["id"].endswith("__" + topic))
        wanted = set().union(*(real.shingles(a["text"]) for a in qa["answers"])) if question["answered"] else set()
        right = {c.chunk_id for c in vectors.get_clauses(number) if wanted & real.shingles(c.text)}.__contains__
        english, french = real.QUESTIONS[topic]
        french = french if part == "reglage" else WORDING[topic]
        row = {**question, "asked": both.wording(number, french)}
        for method in METHODS:
            retriever = both if method == "question_traduite" else alone
            text = english if method == "question_humaine_en" else french
            start = time.perf_counter()
            found, _ = retriever.search(number, text, top_k=5)
            row[method] = {
                "right": [right(c.chunk_id) for c in found],
                "seconds": round(time.perf_counter() - start, 3),
            }
            if answers and method in pipelines:
                row[method]["answer"] = real.ask(pipelines[method], number, text, right)
        rows.append(row)
        if done % 10 == 0:
            print(f"{done}/{len(questions)}", flush=True)
            (RAW / f"search_bilingual_{part}.json").write_text(json.dumps(rows), encoding="utf-8")
    (RAW / f"search_bilingual_{part}.json").write_text(json.dumps(rows), encoding="utf-8")


def compute(part: str) -> dict:
    rows = json.loads((RAW / f"search_bilingual_{part}.json").read_text(encoding="utf-8"))
    answered = [r for r in rows if r["answered"]]
    gains = [(any(r[m]["right"][:1]) for m in METHODS[:2]) for r in answered]
    pairs = [tuple(g) for g in gains]
    result = {
        "date": date.today().isoformat(),
        "model": real.MODEL,
        "contracts": len({r["contract"] for r in rows}),
        "questions": len(rows),
        "answered": len(answered),
        "translation_fixes": sum(after and not before for before, after in pairs),
        "translation_breaks": sum(before and not after for before, after in pairs),
        "methods": {},
    }
    for method in METHODS:
        replies = [{"answered": r["answered"], "answer": r[method]["answer"]} for r in rows if "answer" in r[method]]
        result["methods"][method] = {**real.summary(rows, method), "answers": real.answers(replies)}
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=("choisir", "noter", "calculer"))
    parser.add_argument("--partie", choices=("reglage", "confirmation"), default="confirmation")
    parser.add_argument("--sans-reponses", action="store_true")
    args = parser.parse_args()
    if args.step == "choisir":
        if FROZEN.exists():
            raise SystemExit(f"{FROZEN.name} existe déjà : les questions sont figées.")
        FROZEN.write_text(json.dumps(fresh(real.cuad()), indent=1) + "\n", encoding="utf-8", newline="\n")
    elif args.step == "noter":
        score(args.partie, not args.sans_reponses)
    else:
        text = json.dumps(compute(args.partie), indent=1) + "\n"
        print(text)
        if args.partie == "confirmation":
            OUT.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
