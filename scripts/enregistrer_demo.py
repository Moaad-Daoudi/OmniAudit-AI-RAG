"""Enregistre les réponses d'une plateforme en marche, pour la démonstration en ligne sans serveur.

    npm --prefix frontend run build:demo
    python scripts/enregistrer_demo.py            # tous les dossiers contrôlés
    python scripts/enregistrer_demo.py --dossiers <id> <id>

Écrit dans ``frontend/dist-demo/reponses``. Le dossier ``frontend/dist-demo`` se dépose ensuite tel
quel chez un hébergeur de fichiers. Ne garder que des dossiers fictifs : tout y est public.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
SORTIE = RACINE / "frontend" / "dist-demo" / "reponses"
ROLES = ("analyste", "approbateur", "admin")
API = "/api/v1"
SUFFIXES = {"application/json": ".json", "application/pdf": ".pdf", "image/png": ".png", "text/csv": ".csv"}


def questions() -> dict[str, list[str]]:
    """Les questions proposées à l'écran, lues dans l'interface pour ne pas les écrire deux fois."""
    code = (RACINE / "frontend" / "src" / "Assistant.tsx").read_text(encoding="utf-8")
    listes = re.findall(r"^\s*[?:].*?(\[.*\])$", code.split("questionsFor =")[1].split("type Turn")[0], re.MULTILINE)
    return dict(
        zip(("dossier", "contrat", "tout"), ([q for q in re.findall(r"'([^']+)'", x)] for x in listes), strict=True)
    )


class Enregistreur:
    def __init__(self, url: str) -> None:
        self.url, self.index = url.rstrip("/"), {}
        SORTIE.mkdir(parents=True, exist_ok=True)

    def appel(self, path: str, role: str = "analyste", corps: dict | None = None) -> tuple[bytes, str]:
        demande = urllib.request.Request(
            self.url + path,
            data=json.dumps(corps).encode() if corps else None,
            headers={"X-Demo-Role": role} | ({"Content-Type": "application/json"} if corps else {}),
        )
        with urllib.request.urlopen(demande, timeout=170) as reponse:
            return reponse.read(), reponse.headers.get_content_type()

    def garder(self, cle: str, contenu: bytes, genre: str) -> None:
        # Deux réponses identiques partagent un fichier.
        nom = hashlib.sha256(contenu).hexdigest()[:16] + SUFFIXES.get(genre, ".bin")
        (SORTIE / nom).write_bytes(contenu)
        self.index[cle] = {"file": nom, "type": genre}

    def lire(self, path: str, role: str | None = None):
        """``role`` absent : la réponse est la même pour tous ceux qui ont le droit de la voir."""
        contenu, genre = self.appel(path, role or "admin")
        self.garder((f"{role} " if role else "") + f"GET {path}", contenu, genre)
        return json.loads(contenu) if genre == "application/json" else None

    def demander(self, question: str, dossier: str = "", contrat: str = "") -> None:
        corps = {"question": question, "echanges": []}
        corps |= {"dossier": dossier} if dossier else {"contrat": contrat} if contrat else {}
        contenu, genre = self.appel(f"{API}/assistant", "analyste", corps)
        self.garder(f"POST {API}/assistant {dossier or contrat} {question}", contenu, genre)
        print("  " + question, "→", json.loads(contenu)["reponse"][:90].replace("\n", " "))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://127.0.0.1:8003")
    parser.add_argument("--dossiers", nargs="*", help="identifiants à garder ; par défaut, tous")
    parser.add_argument("--sans-assistant", action="store_true")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    sortie, a_poser = Enregistreur(args.url), questions()

    liste = f"{API}/dossiers?page=1&page_size=100"
    gardes: dict[str, dict] = {}
    for role in ROLES:
        for path in ("/utilisateurs/me", "/contrats", "/journal?page=1", "/qualite/accord"):
            sortie.lire(API + path, role)
        page = json.loads(sortie.appel(liste, role)[0])
        page["items"] = [d for d in page["items"] if not args.dossiers or d["id"] in args.dossiers]
        page["total"] = len(page["items"])
        sortie.garder(f"{role} GET {liste}", json.dumps(page, ensure_ascii=False).encode(), "application/json")
        gardes |= {d["id"]: d for d in page["items"]}
    for path in ("/sante", "/qualite", "/utilisateurs?page=1&page_size=50"):
        sortie.lire(API + path)

    for dossier in gardes:
        base = f"{API}/dossiers/{dossier}"
        detail = sortie.lire(base)
        for suite in ("/statut", "/historique", "/precedents"):
            sortie.lire(base + suite)
        if detail["version"]:
            sortie.lire(f"{base}/rapport?version={detail['version']}")
        for piece in detail["documents"]:
            url = f"{API}/documents/{piece['id']}"
            sortie.lire(url + "/pdf")
            if piece["type"] != "contract":
                sortie.lire(url + "/extraction")
            for page in range(1, 60):
                try:
                    sortie.lire(f"{url}/pages/{page}")
                except urllib.error.HTTPError:
                    break
        print(detail["supplier"], dossier)
        if not args.sans_assistant and detail["version"]:
            for question in a_poser["dossier"]:
                sortie.demander(question, dossier=dossier)
    if not args.sans_assistant:
        for contrat in sorted({d["contrat"] for d in gardes.values() if d.get("contrat")}):
            print("Contrat", contrat)
            for question in a_poser["contrat"]:
                sortie.demander(question, contrat=contrat)
        print("Portefeuille")
        for question in a_poser["tout"]:
            sortie.demander(question)

    (SORTIE / "index.json").write_text(json.dumps(sortie.index, ensure_ascii=False), encoding="utf-8")
    taille = sum(f.stat().st_size for f in SORTIE.iterdir()) / 1e6
    print(f"{len(sortie.index)} réponses, {taille:.1f} Mo dans {SORTIE}")


if __name__ == "__main__":
    main()
