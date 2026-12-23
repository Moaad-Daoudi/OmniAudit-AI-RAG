"""Mesure la recherche et les réponses sur de vrais contrats commerciaux (CUAD, en anglais).

    python -m evaluation.search_real_contracts choisir   # fige les questions, une seule fois
    python -m evaluation.search_real_contracts noter     # environ 40 min, avec Ollama
    python -m evaluation.search_real_contracts repondre  # refait seulement les réponses, environ 30 min
    python -m evaluation.search_real_contracts calculer

CUAD : 510 contrats publics annotés par des juristes (The Atticus Project, CC BY 4.0). Les textes
restent hors du dépôt, dans <TRIVIUM_DATASETS>/cuad ; seuls les numéros, les empreintes et les
résultats sont enregistrés ici.

Chaque question est posée en anglais puis en français, car nos utilisateurs écrivent en français.
Un passage est juste s'il contient au moins huit mots de suite de la réponse des juristes.
Les réglages de ia/rerank.py ont été choisis sur la partie « reglage » (noter --partie reglage) ;
les résultats publiés viennent de la partie « mesure ». Les réponses rédigées ne sont notées qu'en
français, sur la citation : le bon passage est cité, ou la question est refusée à raison.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import statistics
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FROZEN = Path(__file__).resolve().parent / "cuad_questions.json"
OUT = Path(__file__).resolve().parent / "results" / "search_real_contracts.json"
MODEL = "qwen2.5:7b"
WORDS = 8  # suite de mots commune exigée
KINDS = ("supply", "distribut", "reseller", "manufactur", "maintenance", "service", "outsourc", "transport")
CONTRACTS = {"reglage": 15, "mesure": 45}
QUESTIONS = {
    "Expiration Date": ("When does the contract end?", "Quand le contrat se termine-t-il ?"),
    "Renewal Term": ("How is the contract renewed after the first term?", "Comment le contrat est-il renouvelé ?"),
    "Notice Period To Terminate Renewal": (
        "How much notice is needed to stop the renewal?",
        "Quel préavis faut-il donner pour refuser le renouvellement ?",
    ),
    "Governing Law": ("Which law governs the contract?", "Quelle loi s'applique au contrat ?"),
    "Termination For Convenience": (
        "Can a party end the contract without giving a reason?",
        "Une partie peut-elle résilier le contrat sans motif ?",
    ),
    "Anti-Assignment": (
        "Can the contract be assigned to another company?",
        "Le contrat peut-il être cédé à une autre société ?",
    ),
    "Exclusivity": ("Is there an exclusivity commitment?", "Y a-t-il un engagement d'exclusivité ?"),
    "Price Restrictions": ("Are price increases limited?", "Les hausses de prix sont-elles limitées ?"),
    "Minimum Commitment": ("Is there a minimum order or purchase?", "Y a-t-il un minimum de commande ou d'achat ?"),
    "Volume Restriction": (
        "What happens if the agreed volume is exceeded?",
        "Que se passe-t-il si le volume prévu est dépassé ?",
    ),
    "Cap On Liability": ("Is liability limited?", "La responsabilité est-elle plafonnée ?"),
    "Liquidated Damages": (
        "Are fixed damages or a termination fee due?",
        "Une indemnité forfaitaire ou des frais de résiliation sont-ils dus ?",
    ),
    "Warranty Duration": ("How long is the warranty?", "Quelle est la durée de la garantie ?"),
    "Insurance": ("What insurance must be kept?", "Quelle assurance faut-il souscrire ?"),
    "Audit Rights": (
        "Can a party audit the other's records?",
        "Une partie peut-elle contrôler les comptes de l'autre ?",
    ),
}


def cuad() -> list[dict]:
    folder = os.environ.get("TRIVIUM_DATASETS")
    if not folder:
        raise SystemExit("Définir TRIVIUM_DATASETS : le dossier qui contient cuad/CUAD_v1.json.")
    return json.loads((Path(folder) / "cuad" / "CUAD_v1.json").read_text(encoding="utf-8"))["data"]


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def words(text: str) -> list[str]:
    return re.findall(r"\w+", text.casefold())


def shingles(text: str) -> set[tuple[str, ...]]:
    found = words(text)
    return {tuple(found[i : i + WORDS]) for i in range(len(found) - WORDS + 1)}


def pick(data: list[dict]) -> dict:
    """Contrats d'achat ou de service, dans l'ordre de leur empreinte : aucun choix à la main."""
    usable = []
    for number, contract in enumerate(data):
        paragraph = contract["paragraphs"][0]
        kind = contract["title"].lower().split("ex-")[-1]
        if any(k in kind for k in KINDS) and 1500 <= len(paragraph["context"].split()) <= 12000:
            usable.append((digest(contract["title"]), number, paragraph))
    usable.sort(key=lambda row: row[0])
    rows, start = [], 0
    for part, size in CONTRACTS.items():
        for _, number, paragraph in usable[start : start + size]:
            answered, silent = [], []
            for qa in paragraph["qas"]:
                topic = qa["id"].split("__")[-1]
                if topic not in QUESTIONS:
                    continue
                if qa["is_impossible"]:
                    silent.append(topic)
                elif any(shingles(a["text"]) for a in qa["answers"]):
                    answered.append(topic)
            for topics, limit in ((answered, 3), (silent, 1)):
                topics.sort(key=lambda topic: digest(f"{number}:{topic}"))
                rows += [
                    {"part": part, "contract": number, "topic": t, "answered": topics is answered}
                    for t in topics[:limit]
                ]
        start += size
    texts = {str(r["contract"]): digest(data[r["contract"]]["paragraphs"][0]["context"]) for r in rows}
    return {"source": "CUAD v1, CC BY 4.0", "texts": texts, "questions": rows}


class OnePage:
    """CUAD donne le texte du contrat sans ses pages."""

    def __init__(self, text: str) -> None:
        self.text = text

    def load(self, contract_id):
        from rag_service.app.ingestion.loader import Page

        return [Page(number=1, text=self.text)]


def tools():
    from ia.rerank import Reranker, model_path
    from rag_service.app.config import Settings
    from rag_service.app.embeddings.fastembed_adapter import FastEmbedEmbedder

    cache = ROOT / ".model-cache"
    settings = Settings(EMBEDDING_CACHE_DIR=str(cache))
    embedder = FastEmbedEmbedder(
        settings.EMBEDDING_MODEL, settings.EMBEDDING_DIM, cache_dir=str(cache), local_files_only=True
    )
    path = model_path(cache, tuned=False)
    if path is None:
        raise SystemExit("Second modèle absent de .model-cache : voir docs/recherche.md.")
    return settings, embedder, Reranker(path)


class Memo:
    """Garde la dernière relecture : la recherche puis la réponse posent la même question."""

    def __init__(self, reranker) -> None:
        self.reranker, self.key, self.notes = reranker, None, []

    def scores(self, question: str, texts: list[str]) -> list[float]:
        if self.key != (question, texts):
            self.key, self.notes = (question, texts), self.reranker.scores(question, texts)
        return self.notes


def ask(pipeline, contract: str, question: str, right) -> dict:
    """La réponse complète, notée sur sa citation ; None si le modèle n'a rien rendu d'utilisable."""
    from rag_service.app.rag.pipeline import RagError

    start = time.perf_counter()
    try:
        answer = pipeline.answer(contract, question)
        found = answer.evidence_found
        cited = any(right(c.chunk_id) for c in answer.citations)
    except RagError:
        found, cited = None, False
    return {"found": found, "cited_right": cited, "seconds": round(time.perf_counter() - start, 2)}


def with_answer(row: dict, pipeline, contract: str, question: str, right) -> dict:
    """Une ligne déjà notée garde sa première réponse à côté de la nouvelle."""
    answer = ask(pipeline, contract, question, right)
    if "answer" in row:
        return {**row, "answer_before": row.get("answer_before", row["answer"]), "answer": answer}
    answer["seconds"] = round(answer["seconds"] + row["reranked"]["seconds"], 2)  # la relecture était déjà faite
    return {**row, "answer": answer}


def search(retriever, contract: str, question: str, right) -> dict:
    """La place des bons passages et le temps, pour chaque recherche."""
    row = {}
    for mode in ("vector", "keyword", "hybrid", "reranked"):
        start = time.perf_counter()
        if mode == "reranked":
            found, _ = retriever.search(contract, question, top_k=5)
        else:
            found, _ = retriever.first.search(contract, question, top_k=5, mode=mode)
        row[mode] = {"right": [right(c.chunk_id) for c in found], "seconds": round(time.perf_counter() - start, 3)}
    return row


def score(raw: Path, part: str, again: bool = False) -> None:
    from ia.quote_anchor import Anchored
    from ia.rerank import RerankingRetriever
    from rag_service.app.indexing import run_ingestion
    from rag_service.app.rag.ollama_client import OllamaClient
    from rag_service.app.rag.pipeline import RagPipeline
    from rag_service.app.retrieval.fulltext import InMemoryFullTextIndex
    from rag_service.app.retrieval.hybrid import HybridRetriever
    from rag_service.app.retrieval.vector_store import InMemoryVectorStore
    from rag_service.eval.run_eval import build_local_retriever, load_gold

    frozen, data = json.loads(FROZEN.read_text(encoding="utf-8")), cuad()
    settings, embedder, reranker = tools()
    reranker = Memo(reranker)
    llm = OllamaClient(settings.OLLAMA_BASE_URL, model_tag=MODEL, settings=settings)
    llm, rows = Anchored(llm), []
    # « repondre » reprend les lignes notées, dans le même ordre, et ne refait que les réponses.
    noted = iter(json.loads(raw.read_text(encoding="utf-8"))) if again else None

    def ready(base):
        retriever = RerankingRetriever(base, reranker)
        retriever.first = base
        return retriever, RagPipeline(retriever, llm, settings)

    team, pipeline = ready(build_local_retriever(settings, embedder))
    for entry in load_gold():
        contract, question = entry["contract_id"], entry["question"]
        good = set(entry["relevant_clause_numbers"])
        ids = {c.chunk_id for c in team.first.vector_store.get_clauses(contract) if c.clause_number in good}
        row = {"part": "equipe", "language": "fr", "answered": bool(entry["expected_evidence_found"])}
        row = next(noted) if again else row | search(team, contract, question, ids.__contains__)
        rows.append(with_answer(row, pipeline, contract, question, ids.__contains__))
    print("questions de l'équipe :", len(rows), flush=True)

    vectors, index = InMemoryVectorStore(), InMemoryFullTextIndex(settings)
    retriever, pipeline = ready(HybridRetriever(embedder, vectors, index, settings))
    indexed, questions = set(), [q for q in frozen["questions"] if q["part"] == part]
    for done, question in enumerate(questions, 1):
        number = str(question["contract"])
        paragraph = data[question["contract"]]["paragraphs"][0]
        if number not in indexed:
            if digest(paragraph["context"]) != frozen["texts"][number]:
                raise SystemExit(f"Le contrat {number} de CUAD a changé : mesure impossible.")
            source = OnePage(paragraph["context"])
            run_ingestion(number, None, source, embedder, vectors, index, settings, language="en")
            indexed.add(number)
        qa = next(q for q in paragraph["qas"] if q["id"].endswith("__" + question["topic"]))
        wanted = set().union(*(shingles(a["text"]) for a in qa["answers"])) if question["answered"] else set()
        ids = {c.chunk_id for c in vectors.get_clauses(number) if wanted & shingles(c.text)}
        for language, text in zip(("en", "fr"), QUESTIONS[question["topic"]], strict=True):
            row = {**question, "language": language, "reachable": bool(ids)}
            row = next(noted) if again else row | search(retriever, number, text, ids.__contains__)
            if language == "fr":
                row = with_answer(row, pipeline, number, text, ids.__contains__)
            rows.append(row)
        if done % 10 == 0:
            print(f"{done}/{len(questions)}", flush=True)
    raw.write_text(json.dumps(rows), encoding="utf-8")


def share(group: list[dict], test) -> float | None:
    return round(100 * sum(map(test, group)) / len(group), 1) if group else None


def median(values: list[float]) -> float | None:
    return round(statistics.median(values), 2) if values else None


def summary(rows: list[dict], mode: str) -> dict:
    """Seules les questions auxquelles le contrat répond ont un bon passage à trouver."""
    answered = [r for r in rows if r["answered"]]
    return {
        **{f"top_{k}_pct": share(answered, lambda r, k=k: any(r[mode]["right"][:k])) for k in (1, 3, 4)},
        "median_seconds": median([r[mode]["seconds"] for r in rows]),
    }


def answers(rows: list[dict], key: str = "answer") -> dict | None:
    rows = [r for r in rows if key in r]
    if not rows:
        return None
    answered, silent = [r for r in rows if r["answered"]], [r for r in rows if not r["answered"]]
    return {
        "right_passage_cited_pct": share(answered, lambda r: r[key]["cited_right"]),
        "other_passage_cited_pct": share(answered, lambda r: r[key]["found"] and not r[key]["cited_right"]),
        "wrongly_refused_pct": share(answered, lambda r: r[key]["found"] is False),
        "rightly_refused_pct": share(silent, lambda r: r[key]["found"] is False),
        "failed": sum(r[key]["found"] is None for r in rows),
        "median_seconds": median([r[key]["seconds"] for r in rows]),
    }


def compute(rows: list[dict]) -> dict:
    real = [r for r in rows if r["part"] == "mesure"]
    groups = {
        "vrais_contrats_en": [r for r in real if r["language"] == "en"],
        "vrais_contrats_fr": [r for r in real if r["language"] == "fr"],
        "equipe_fr": [r for r in rows if r["part"] == "equipe"],
    }
    result = {"date": date.today().isoformat(), "model": MODEL, "groups": {}}
    for name, group in groups.items():
        first = [[any(r[m]["right"][:1]) for m in ("hybrid", "reranked")] for r in group if r["answered"]]
        result["groups"][name] = {
            "questions": len(group),
            "answered": len(first),
            "contracts": len({r["contract"] for r in group if "contract" in r}) or None,
            "reranking_fixes": sum(after and not before for before, after in first),
            "reranking_breaks": sum(before and not after for before, after in first),
            "modes": {m: summary(group, m) for m in ("vector", "keyword", "hybrid", "reranked")},
            "answers": answers(group),
            "answers_before_anchoring": answers(group, "answer_before"),
        }
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=("choisir", "noter", "repondre", "calculer"))
    parser.add_argument("--raw", type=Path, default=ROOT / ".model-cache" / "search_real_contracts.raw.json")
    parser.add_argument("--partie", choices=tuple(CONTRACTS), default="mesure")
    args = parser.parse_args()
    if args.step == "choisir":
        if FROZEN.exists():
            raise SystemExit(f"{FROZEN.name} existe déjà : les questions sont figées.")
        FROZEN.write_text(json.dumps(pick(cuad()), indent=1) + "\n", encoding="utf-8", newline="\n")
    elif args.step in ("noter", "repondre"):
        score(args.raw, args.partie, again=args.step == "repondre")
    else:
        text = json.dumps(compute(json.loads(args.raw.read_text(encoding="utf-8"))), indent=1) + "\n"
        print(text)
        OUT.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
