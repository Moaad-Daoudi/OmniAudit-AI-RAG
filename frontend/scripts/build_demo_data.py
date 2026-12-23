"""Générer la démo autonome depuis la racine, sans serveur ni accès réseau."""

import json
import os
import sys
import unicodedata
from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient

OUT = Path(__file__).resolve().parents[1]
ROOT = OUT.parent
DEMO = ROOT / "doc_service/data/demo"
sys.path.insert(0, str(ROOT))
os.environ["RECON_PROFILE"] = "local"


def normalize(text):
    return " ".join(unicodedata.normalize("NFKC", text).split())


def ts_type(node):
    """Convertir le sous-ensemble JSON Schema utilisé par les deux services."""
    if node is True:
        return "unknown"
    if "$ref" in node:
        return node["$ref"].split("/")[-1]
    if "const" in node:
        return json.dumps(node["const"], ensure_ascii=False)
    if "enum" in node:
        return " | ".join(json.dumps(v, ensure_ascii=False) for v in node["enum"])
    for union in ("oneOf", "anyOf"):
        if union in node:
            return " | ".join(ts_type(part) for part in node[union])
    kind = node.get("type")
    if kind == "array":
        if "prefixItems" in node:
            return "[" + ", ".join(map(ts_type, node["prefixItems"])) + "]"
        return f"Array<{ts_type(node['items'])}>"
    if kind == "object":
        if "properties" not in node:
            return (
                "Record<string, "
                + ts_type(node.get("additionalProperties") or {})
                + ">"
            )
        return (
            "{\n"
            + "".join(
                f"  {key}: {ts_type(value)}\n"
                for key, value in node["properties"].items()
            )
            + "}"
        )
    return {"integer": "number"}.get(kind, kind or "unknown")


INVESTIGATION = """export type Investigation = {
  discrepancy_id: string
  steps: Array<{ outil: string; demande: string; resultat: string; refus: boolean; duree_ms: number }>
  abstention: boolean
  duree_ms: number
}"""


def generate_types():
    from reconciliation_service.app.reporting.report_builder import AuditReport

    schemas = {
        "ExtractionResult": json.loads(
            (ROOT / "doc_service/docs/document_schema.json").read_text(encoding="utf8")
        ),
        "AuditReport": AuditReport.model_json_schema(mode="serialization"),
    }
    lines = [
        "// Généré par build_demo_data.py pour les réponses complètes des services."
    ]
    for name, schema in schemas.items():
        for key, node in {**schema["$defs"], name: schema}.items():
            lines.append(f"export type {key} = {ts_type(node)}")
            if (
                key == "AuditReport"
            ):  # Ajouté par l'agent d'audit (ia/audit_app.py), hors du schéma du service.
                lines[-1] = (
                    lines[-1][:-1] + "  investigations?: Array<Investigation>\n}"
                )
    lines.append(INVESTIGATION)
    (OUT / "src/api/schemas.ts").write_text(
        "\n".join(lines) + "\n", encoding="utf8", newline="\n"
    )


def main():
    from reconciliation_service.app.main import create_app

    docs = {}
    assets = OUT / "public/evidence"
    assets.mkdir(exist_ok=True)
    for key in ("invoice", "purchase_order", "goods_received_note"):
        file = DEMO / f"demo_{key}"
        docs[key] = json.loads(
            file.with_suffix(".result.json").read_text(encoding="utf8")
        )
        assert docs[key]["document_type"] == key
        with pymupdf.open(file.with_suffix(".pdf")) as pdf:
            for page in pdf:
                page.get_pixmap(matrix=pymupdf.Matrix(2.5, 2.5)).save(
                    assets / f"{key}-{page.number + 1}.png"
                )

    po = docs["purchase_order"]
    payload = {
        "dossier_id": po["document"]["po_number"]["value"],
        "purchase_order": po,
        "goods_received_notes": [docs["goods_received_note"]],
        "invoices": [docs["invoice"]],
    }
    with TestClient(create_app()) as client:
        response = client.post("/reconcile", json=payload)
        response.raise_for_status()
        report = response.json()
    findings = report["findings"]
    assert [f["type"] for f in findings] == [
        "price_variance",
        "quantity_over_po",
        "late_delivery",
    ]
    assert report["contract_id"] == "CTR-FR-001"
    with pymupdf.open(
        ROOT / "rag_service/data/samples/pdf/contract_fr_001.pdf"
    ) as contract:
        for citation in report["evidence"]["contract_citations"]:
            page = contract[citation["page"] - 1]
            assert normalize(citation["quote"]) in normalize(page.get_text())

    data = {"docs": docs, "report": report}
    text = json.dumps(data, ensure_ascii=False, indent=2)
    target = OUT / "src/data/demo.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text + "\n", encoding="utf8", newline="\n")
    generate_types()
    print(report["dossier_id"], "généré, citations vérifiées")


if __name__ == "__main__":
    main()
