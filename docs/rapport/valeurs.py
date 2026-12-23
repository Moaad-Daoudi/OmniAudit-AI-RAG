"""Écrit valeurs.tex : chaque chiffre du rapport vient d'un fichier de evaluation/results, jamais du clavier."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parents[1] / "evaluation" / "results"
MONTHS = [
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
]


def read(name: str) -> dict:
    path = RESULTS / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def fr(value) -> str:
    """12.5 → 12,5 ; 1413 → 1 413."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return f"{value:,}".replace(",", "\\,").replace(".", ",")


def reading() -> dict:
    d, t = read("extraction_layout_fr"), read("training_lilt_fr")
    low, high = d["recall_gain_interval_pct"]
    found = {
        "LectureFactures": d["documents"],
        "LectureGain": d["recall_gain_pct"],
        "LectureGainBas": low,
        "LectureGainHaut": high,
        "LectureValeurs": d["both"]["values_scored"],
        "LectureEntiere": d["both"]["whole_invoice_pct"],
        "LectureEntiereRegles": d["rules"]["whole_invoice_pct"],
        "TrainFactures": t["train_documents"],
        "TrainEpoques": t["settings"]["epochs"],
    }
    for key, name in (("rules", "Regles"), ("model", "Modele"), ("both", "Double")):
        found |= {
            f"Lecture{name}": d[key]["recall_pct"],
            f"Precision{name}": d[key]["precision_pct"],
            f"Fun{name}": d[key]["f1_pct"],
        }
    return found


def search() -> dict:
    found = {}
    for group, short in (("vrais_contrats_en", "En"), ("vrais_contrats_fr", "Fr"), ("equipe_fr", "Equipe")):
        for mode, scores in read("search_real_contracts")["groups"][group]["modes"].items():
            found[f"Recherche{short}{mode.capitalize()}"] = scores["top_1_pct"]
    d = read("search_bilingual")
    for method, scores in d.get("methods", {}).items():
        name = "".join(word.capitalize() for word in method.split("_"))
        found |= {
            f"Bi{name}Un": scores["top_1_pct"],
            f"Bi{name}Quatre": scores["top_4_pct"],
            f"Bi{name}Reserves": scores["by_topic_pct"]["sujets_reserves"],
            f"Bi{name}Corrige": scores["fixes"],
            f"Bi{name}Abime": scores["breaks"],
        }
        for key, value in (scores.get("answers") or {}).items():
            found[f"Bi{name}{''.join(w.capitalize() for w in key.split('_'))}"] = value
    if d:
        found |= {"BiContrats": d["contracts"], "BiQuestions": d["questions"], "BiAvecReponse": d["answered"]}
    return found


def count(name: str, value: dict) -> dict:
    return {name: value["justes"], f"{name}Total": value["total"]}


def agent() -> dict:
    d = read("agent")
    found = {"AgentEcarts": d["ecarts"], "AgentContrats": d["contrats"], "AgentDossiers": d["dossiers"]}
    for key, name in (("etapes_fixes", "Fixe"), ("agent", "Agent")):
        s = d["scores"][key]
        found |= count(f"{name}Verdict", s["verdict"]) | count(f"{name}Article", s["article"])
        found |= count(f"{name}Penalite", s["penalite"])
        found |= {f"{name}Tort": s["justifie_a_tort"], f"{name}Duree": s["duree_mediane_s"]}
    return found


def second_agent() -> dict:
    """Le second jeu de l'agent, écrit après la première mesure : code actuel, puis code de cette mesure."""
    found = {}
    for file, prefix in (("agent_confirmation", "Neuf"), ("agent_confirmation_avant", "NeufAvant")):
        if d := read(file):
            found |= {"NeufEcarts": d["ecarts"], "NeufContrats": d["contrats"], "NeufDossiers": d["dossiers"]}
            for key, name in (("etapes_fixes", "Fixe"), ("agent", "Agent")):
                s = d["scores"][key]
                found |= count(f"{prefix}{name}Verdict", s["verdict"]) | count(f"{prefix}{name}Article", s["article"])
                found |= count(f"{prefix}{name}Penalite", s["penalite"])
                found |= {f"{prefix}{name}Tort": s["justifie_a_tort"]}
    return found


def tuning() -> dict:
    """L'affinage LoRA du second modèle de recherche."""
    d = read("training_reranker")
    if not d:
        return {}
    first, best = d["history"][0], max(d["history"], key=lambda h: h["mrr"])
    return {
        "LoraQuestions": d["train"]["questions"],
        "LoraContrats": d["train"]["contracts"],
        "LoraValidation": d["validation"]["contracts"],
        "LoraPoids": d["learned_weights"],
        "LoraPart": round(100 * d["learned_weights"] / d["all_weights"], 1),
        "LoraAvant": first["right_first_pct"],
        "LoraApres": best["right_first_pct"],
    }


def assistant() -> dict:
    found = {}
    for file, prefix in (("assistant", "Assistant"), ("assistant_avant", "Avant")):
        for key, s in read(file).get("configurations", {}).items():
            name = prefix + "".join(word.capitalize() for word in key.split("_"))
            found |= count(f"{name}Juste", s["toutes"]) | count(f"{name}Repond", s["avec_reponse"])
            found |= count(f"{name}Refus", s["a_refuser"]) | count(f"{name}Source", s["source"])
            found |= {f"{name}Fausses": s["fausses"], f"{name}RefusTort": s["refus_a_tort"]}
            found |= {f"{name}Duree": s["duree_mediane_s"]}
    return found


def study() -> dict:
    """Les cinq versions de l'agent, avec et sans les contrôles du code."""
    d = read("agent_study")
    found = {"EtudeEcarts": d["ecarts"]} if d else {}
    for key, version in d.get("configurations", {}).items():
        name = "Etude" + "".join(word.capitalize() for word in key.split("_"))
        for control, short in (("avec_controle", "Avec"), ("sans_controle", "Sans")):
            s = version[control]
            found |= {f"{name}{short}": s["verdict"]["justes"], f"{name}{short}Tort": s["justifie_a_tort"]}
        found[f"{name}Duree"] = version["avec_controle"]["duree_mediane_s"]
    return found


def portfolio() -> dict:
    """Les 24 questions sur l'ensemble des dossiers, avant et après correction."""
    found = {}
    for key, name in (("avant_correction", "PorteAvant"), ("plateforme", "Porte")):
        s = read("assistant_portefeuille")["configurations"][key]
        found |= count(f"{name}Juste", s["toutes"])
        found |= {f"{name}Fausses": s["fausses"], f"{name}RefusTort": s["refus_a_tort"]}
    return found


def main() -> None:
    today = date.today()
    values = reading() | search() | tuning() | agent() | second_agent() | study() | assistant() | portfolio()
    lines = ["% Écrit par valeurs.py : ne pas modifier à la main."]
    lines += [rf"\expandafter\def\csname val@{name}\endcsname{{{fr(value)}}}" for name, value in values.items()]
    # La même valeur avec un point décimal, pour les graphiques.
    lines += [rf"\expandafter\def\csname num@{name}\endcsname{{{value}}}" for name, value in values.items()]
    lines.append(rf"\newcommand{{\dateRapport}}{{{today.day} {MONTHS[today.month - 1]} {today.year}}}")
    (HERE / "valeurs.tex").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(values)} valeurs écrites")


if __name__ == "__main__":
    main()
