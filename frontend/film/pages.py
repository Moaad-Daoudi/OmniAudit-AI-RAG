"""Prépare les vraies pages du dossier de démonstration pour ``monde.py``.

    doc_service/.venv/Scripts/python.exe frontend/film/pages.py <dossier>

Écrit ``tex/*.png`` (encre seule des trois pièces, page du contrat, facture papier) et ``champs.json`` : chaque
valeur lue par le service documentaire et sa place sur la page.
"""

import json
import sys
from pathlib import Path

import fitz
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[2]
PIECES = ("invoice", "purchase_order", "goods_received_note")


def fields(node, path=""):
    if isinstance(node, dict):
        if isinstance(node.get("evidence"), dict) and node["evidence"].get("bbox"):
            yield path, node["value"], node["evidence"]["bbox"]
        for name, child in node.items():
            if name != "evidence":
                yield from fields(child, f"{path}/{name}")
    elif isinstance(node, list):
        for i, child in enumerate(node):
            yield from fields(child, f"{path}/{i}")


def main(out: Path) -> None:
    sys.path.insert(0, str(ROOT))
    from doc_service.app.pipeline import process_pdf

    (out / "tex").mkdir(parents=True, exist_ok=True)
    found = {}
    for name in PIECES:
        pdf = ROOT / "doc_service" / "data" / "demo" / f"demo_{name}.pdf"
        shot = fitz.open(pdf)[0].get_pixmap(dpi=230)
        ink = ImageOps.invert(Image.frombytes("RGB", (shot.width, shot.height), shot.samples).convert("L"))
        Image.merge("RGB", (ink,) * 3).save(out / "tex" / f"{name}.png")
        found[name] = list(fields(process_pdf(pdf.read_bytes(), name).model_dump(mode="json")))
    contract = fitz.open(ROOT / "rag_service" / "data" / "samples" / "pdf" / "contract_fr_001.pdf")
    contract[1].get_pixmap(dpi=230).save(out / "tex" / "contrat1.png")
    paper = fitz.open(ROOT / "doc_service" / "data" / "demo" / "demo_invoice.pdf")[0]
    paper.get_pixmap(dpi=200).save(out / "tex" / "papier_invoice.png")
    (out / "champs.json").write_text(json.dumps(found, ensure_ascii=False), encoding="utf8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
