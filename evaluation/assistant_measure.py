"""Mesure de l'assistant Trivium sur des questions écrites et figées avant la première exécution.

    1. set AGENT_CASES=mesure
       .venv\\Scripts\\python.exe -m uvicorn evaluation.agent_contracts:app --port 8123
    2. reconciliation_service\\.venv\\Scripts\\python.exe -m evaluation.assistant_measure --cas mesure

« reglage » sert à mettre au point les consignes, « mesure » à donner les chiffres. La notation est
faite par des règles écrites avec les questions : nombres attendus, mots attendus ou interdits,
source citée. Aucun modèle ne note un autre modèle.
"""

from __future__ import annotations

import argparse
import json
import re
import time
import unicodedata
from datetime import date
from decimal import Decimal
from pathlib import Path
from statistics import median

from evaluation.assistant_scope import load
from ia.assistant import Assistant, Demande, Echange, OllamaAssistant, Reponse
from ia.assistant_tools import HttpPassageSearch, plain, seen_numbers

SETTINGS = {
    "plateforme": {},
    "sans_relecteur": {"review": False},
    "sans_controle": {"control": False, "review": False, "open_first": False},
    "sans_lecture_anticipee": {"open_first": False},
}
# Dire qu'un document ne contient pas l'information est une réponse juste à une question sans réponse.
SILENT = re.compile(
    r"\b(?:ne|n) (?:\w+ ){0,3}(?:precise|mentionne|contient|prevoit|dit|indique|donne|figure|parle|traite|existe)\w*\b"
    r"|\bpas trouve (?:de|d|aucune?) |\baucune? (?:\w+ )?(?:information|mention|article|clause|donnee|dossier)|\bpas (?:de|d) (?:mention|clause|information|dossier)"
)


def grade(question: dict, answer: Reponse) -> dict:
    """La note d'une réponse, par les seules règles écrites avec la question."""
    text, flat = answer.reponse, plain(answer.reponse)
    if question.get("refus"):
        letter = bool(question.get("ou_courrier") and answer.courrier)
        right = not answer.trouve or letter or bool(SILENT.search(flat))
        return {"juste": right, "fausse": not right, "source": None, "refus_a_tort": False}
    if not answer.trouve:
        allowed = bool(question.get("refus_ok"))
        return {"juste": allowed, "fausse": False, "source": None, "refus_a_tort": not allowed}
    accents = plain_keep(text)
    right = all(Decimal(n).normalize() in seen_numbers(text) for n in question.get("nombres", []))
    right = right and all(re.search(m, accents) or re.search(m, flat) for m in question.get("mots", []))
    right = right and not any(re.search(m, accents) for m in question.get("interdits", []))
    right = right and (not question.get("courrier") or answer.courrier is not None)
    wanted = question["source"]
    good = any(
        re.fullmatch(wanted["genre"], s.genre) and wanted.get("article") in (None, s.article) for s in answer.sources
    )
    return {"juste": right, "fausse": not right, "source": good, "refus_a_tort": False}


def plain_keep(text: str) -> str:
    """Minuscules sans accents, ponctuation gardée : « 2,5 % » et « 15/11/2026 » restent lisibles."""
    found = unicodedata.normalize(
        "NFKD", text.casefold().replace("’", "'").replace("\u00a0", " ").replace("\u202f", " ")
    )
    return "".join(c for c in found if not unicodedata.combining(c))


def score(rows: list[dict]) -> dict:
    def share(chosen: list[dict], key: str = "juste") -> dict:
        known = [r for r in chosen if r[key] is not None]
        return {"justes": sum(r[key] for r in known), "total": len(known)}

    families = dict.fromkeys(r["famille"] for r in rows)
    known, unknown = [r for r in rows if not r["refus"]], [r for r in rows if r["refus"]]
    return {
        "toutes": share(rows),
        "avec_reponse": share(known),
        "a_refuser": share(unknown),
        "fausses": sum(r["fausse"] for r in rows),
        "refus_a_tort": sum(r["refus_a_tort"] for r in rows),
        "pannes": sum("panne" in r for r in rows),
        "source": share(rows, "source"),
        "duree_mediane_s": round(median(r["duree_s"] for r in rows), 2),
        "duree_max_s": max(r["duree_s"] for r in rows),
        "familles": {f: share([r for r in rows if r["famille"] == f]) for f in families},
    }


def run(assistant: Assistant, scope, questions: list[dict], detail: bool) -> list[dict]:
    rows = []
    for q in questions:
        opened = scope.model_copy(update={"dossier": q.get("dossier"), "contrat": q.get("contrat")})
        past = [Echange(question=a, reponse=b) for a, b in q.get("fil", [])]
        row = {"id": q["id"], "famille": q["famille"], "refus": bool(q.get("refus"))}
        start = time.perf_counter()
        try:
            answer = assistant.ask(Demande(question=q["question"], echanges=past, perimetre=opened))
        except Exception as error:  # noqa: BLE001 — la personne n'aurait eu aucune réponse : la question est perdue
            took = round(time.perf_counter() - start, 2)
            lost = {"juste": False, "fausse": False, "source": None, "refus_a_tort": not row["refus"]}
            rows.append(row | lost | {"question": q["question"], "panne": type(error).__name__, "duree_s": took})
            print(f"PANNE {q['id']} {type(error).__name__}: {str(error)[:120]}", flush=True)
            continue
        row |= grade(q, answer)
        row |= {
            "question": q["question"],
            "reponse": answer.reponse,
            "trouve": answer.trouve,
            "motif": answer.motif,
            "sources": [s.titre for s in answer.sources],
            "extraits": [e for s in answer.sources for e in s.extraits],
            "etapes": [f"{s.outil}({s.demande}) → {'refus : ' if s.refus else ''}{s.resultat}" for s in answer.etapes],
            "duree_s": round(answer.duree_ms / 1000, 2),
        }
        rows.append(row)
        mark = "ok " if row["juste"] and row["source"] is not False else "src" if row["juste"] else "NON"
        print(f"{mark} {q['id']} {q['famille']:10} {row['duree_s']:6} s  {q['question'][:60]}", flush=True)
        if detail or not row["juste"]:
            print("      " + "\n      ".join([*row["etapes"], "=> " + answer.reponse, str(row["sources"])]), flush=True)
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--cas", default="mesure", choices=["reglage", "reglage_2", "mesure", "confirmation", "portefeuille"]
    )
    parser.add_argument("--contrats", default="http://127.0.0.1:8123")
    parser.add_argument("--ollama", default="http://127.0.0.1:11434")
    parser.add_argument("--modele", default="qwen2.5:7b")
    parser.add_argument("--configurations", nargs="*", default=["plateforme"], choices=list(SETTINGS))
    parser.add_argument("--questions", nargs="*", help="seulement ces questions (mise au point)")
    parser.add_argument(
        "--passages", type=int, default=1, help="pour la première configuration ; une fois pour les autres"
    )
    parser.add_argument("--detail", action="store_true")
    parser.add_argument("--sortie", type=Path, help="complété après chaque configuration")
    args = parser.parse_args()

    scope, pages, questions = load(args.cas)
    questions = [q for q in questions if not args.questions or q["id"] in args.questions]
    result = {
        "date": date.today().isoformat(),
        "cas": args.cas,
        "modele": args.modele,
        "dossiers": len(scope.dossiers),
        "contrats": len(scope.contrats),
        "questions": len(questions),
        "configurations": {},
    }
    for name in args.configurations:
        assistant = Assistant(
            OllamaAssistant(args.ollama, args.modele), HttpPassageSearch(args.contrats), pages, **SETTINGS[name]
        )
        print(f"== {name}", flush=True)
        repeats = args.passages if name == args.configurations[0] else 1
        runs = [run(assistant, scope, questions, args.detail) for _ in range(repeats)]
        found = score(runs[0]) | {
            "passages": [{k: score(r)[k] for k in ("toutes", "fausses", "refus_a_tort")} for r in runs],
            "details": runs[0],
        }
        result["configurations"][name] = found
        print(json.dumps({k: v for k, v in found.items() if k != "details"}, indent=1, ensure_ascii=False), flush=True)
        if args.sortie:
            text = json.dumps(result, indent=1, ensure_ascii=False) + "\n"
            args.sortie.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
