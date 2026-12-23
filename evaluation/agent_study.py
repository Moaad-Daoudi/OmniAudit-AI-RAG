"""Étude de l'agent : ce que valent ses contrôles, sa consigne et son modèle.

    1. .venv\\Scripts\\python.exe -m uvicorn evaluation.agent_contracts:app --port 8123
    2. reconciliation_service\\.venv\\Scripts\\python.exe -m evaluation.agent_study --sortie evaluation\\results\\agent_study.json

Cinq configurations, chacune avec et sans les contrôles du code. On part de l'agent de la plateforme
et on change une seule chose à la fois. Les dossiers et la notation sont ceux de compare_agent.
Les consignes et les réglages ont été figés avant la première exécution sur « mesure ». L'étude
explique l'agent, elle ne sert pas à le régler.

Sans contrôle, le code ne vérifie plus que les valeurs viennent du contrat, ni que la conclusion a
une preuve. Il fait toujours les calculs. Le temps n'est pas limité ici ; dans la plateforme, ce qui
dépasse 100 secondes par dossier part à une personne.
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from evaluation.compare_agent import HERE, run_once, score
from ia.agent import SYSTEM, OllamaChat

SHORT = (
    "Tu es auditeur de factures. Dis si le contrat justifie l'écart. "
    "Utilise les outils pour trouver tes preuves, puis appelle conclure."
)
EXAMPLES = (
    SYSTEM
    + """

Exemple 1. Écart : hausse de prix de 6 %.
- chercher_clause(« révision des prix ») : l'article 8.1 dit « la hausse ne peut dépasser 4 % par an ».
- relire_piece(facture) : aucune remarque.
- recalculer_ecart(hausse_maximale_pourcent = 4) : hausse de 6 % pour 4 % autorisés.
- conclure(verdict = non_justifie, article = 8.1).

Exemple 2. Écart : 5 unités en trop.
- chercher_clause(« tolérance de quantité ») : l'article 6 admet 10 unités.
- relire_piece(facture) : « Supplément offert, à valider avec le service achats ».
- recalculer_ecart(tolerance = 10, unite = unites) : 5 unités en trop pour 10 tolérées.
- conclure(verdict = a_verifier, article = 6, mention = « Supplément offert, à valider avec le service achats »)."""
)

# (nom, modèle, consigne, raisonnement)
SETTINGS = [
    ("plateforme", "qwen2.5:7b", SYSTEM, False),
    ("consigne_courte", "qwen2.5:7b", SHORT, False),
    ("consigne_avec_exemples", "qwen2.5:7b", EXAMPLES, False),
    ("autre_modele", "qwen3:8b", SYSTEM, False),
    ("modele_qui_raisonne", "qwen3:8b", SYSTEM, True),
]


def compare(with_control: list[dict], without: list[dict]) -> dict:
    """Écart par écart, ce que les contrôles réparent et ce qu'ils abîment."""
    pairs = list(zip(with_control, without, strict=True))
    if any((a["dossier"], a["type"]) != (b["dossier"], b["type"]) for a, b in pairs):
        raise ValueError("Les deux passages ne portent pas sur les mêmes écarts.")
    return {
        "repares": sum(a["juste"] and not b["juste"] for a, b in pairs),
        "abimes": sum(b["juste"] and not a["juste"] for a, b in pairs),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cas", default="mesure", choices=["reglage", "mesure"])
    parser.add_argument("--contrats", default="http://127.0.0.1:8123")
    parser.add_argument("--ollama", default="http://127.0.0.1:11434")
    parser.add_argument("--configurations", nargs="*", default=[s[0] for s in SETTINGS])
    parser.add_argument("--dossiers", nargs="*", help="seulement ces dossiers (essai)")
    parser.add_argument("--detail", action="store_true")
    parser.add_argument("--sortie", type=Path, help="complété après chaque configuration")
    args = parser.parse_args()

    folder = HERE / "agent_cases" / args.cas
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    contracts = {c["contract_id"]: c for c in manifest["contracts"]}
    cases = json.loads((folder / "dossiers.json").read_text(encoding="utf-8"))
    cases = [c for c in cases if not args.dossiers or c["id"] in args.dossiers]
    result = {"cas": args.cas, "dossiers": len(cases), "configurations": {}}
    if args.sortie and args.sortie.exists():
        result = json.loads(args.sortie.read_text(encoding="utf-8"))  # reprise après une interruption
        if (result["cas"], result["dossiers"]) != (args.cas, len(cases)):
            raise SystemExit("Le fichier de sortie vient d'une autre mesure.")

    for name, model, system, think in SETTINGS:
        if name not in args.configurations or name in result["configurations"]:
            continue
        chat = OllamaChat(args.ollama, model, think, timeout=600)
        rows = {}
        for control in (True, False):
            print(f"\n== {name}, {'avec' if control else 'sans'} contrôle", flush=True)
            options = {"system": system, "control": control, "budget_s": float("inf")}
            rows[control] = run_once(cases, contracts, chat, args, **options)["agent"]
        result["configurations"][name] = {
            "modele": model,
            "raisonnement": think,
            "avec_controle": score(rows[True]),
            "sans_controle": score(rows[False]),
            "effet_du_controle": compare(rows[True], rows[False]),
            "details": {"avec_controle": rows[True], "sans_controle": rows[False]},
        }
        result |= {"date": date.today().isoformat(), "ecarts": len(rows[True])}
        if args.sortie:
            text = json.dumps(result, indent=1, ensure_ascii=False) + "\n"
            args.sortie.write_text(text, encoding="utf-8", newline="\n")
        for control in ("avec_controle", "sans_controle"):
            found = result["configurations"][name][control]
            print(control, found["verdict"], "à tort :", found["justifie_a_tort"], found["duree_mediane_s"], "s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
