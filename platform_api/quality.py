"""Mesures enregistrées dans ``evaluation/results`` : ce que l'écran « Qualité de l'IA » affiche.

Rien n'est calculé ici. Une mesure absente ou illisible vaut ``None`` et l'écran le dit.
"""

import json
from pathlib import Path

from fastapi import APIRouter

from .security import Current

router = APIRouter(prefix="/api/v1")
RESULTS = Path(__file__).resolve().parents[1] / "evaluation" / "results"
FILES = {
    "lecture": "extraction_layout_fr.json",
    "entrainement": "training_lilt_fr.json",
    "recherche": "search_modes.json",
    "recherche_reelle": "search_real_contracts.json",
    "recherche_traduite": "search_bilingual.json",
}


def read(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def scores(measure: dict | None) -> dict | None:
    return {k: v for k, v in measure.items() if k != "details"} if measure else None


@router.get("/qualite")
def quality(user: Current) -> dict:
    agent, study = read(RESULTS / "agent.json"), read(RESULTS / "agent_study.json")
    assistant, before = (
        read(RESULTS / "assistant.json"),
        read(RESULTS / "assistant_avant.json"),
    )
    for measure in filter(None, (study, assistant, before)):
        for found in measure["configurations"].values():
            found.pop("details", None)
    answers = [read(p) for p in sorted(RESULTS.glob("llm_*.json"))]
    return {
        **{key: read(RESULTS / name) for key, name in FILES.items()},
        # Les réponses une par une restent dans les fichiers : l'écran n'a besoin que des scores.
        "agent": scores(agent),
        "agent_verifie": scores(read(RESULTS / "agent_confirmation.json")),
        "agent_verifie_avant": scores(read(RESULTS / "agent_confirmation_avant.json")),
        "etude_agent": study,
        "assistant": assistant,
        "assistant_avant": before,
        "reponses": [
            {k: a[k] for k in ("model", "date", "scores")}
            for a in answers
            if a and {"model", "date", "scores"} <= a.keys()
        ],
    }
