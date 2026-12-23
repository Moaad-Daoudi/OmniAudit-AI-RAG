"""Clients locaux et adaptation temporaire B1/B2."""

import hashlib
import hmac
import json
import os
import re
import time
from pathlib import Path

import httpx

from .models import utcnow

SAMPLES = Path(__file__).resolve().parents[1] / "rag_service/data/samples"
TYPES = ("invoice", "purchase_order", "goods_received_note", "contract")


RETRY_S = 0.5  # un service qui redémarre reprend la main en moins d'une seconde


class Failure(Exception):
    """Message public sans données de requête."""


def send(method, url, **kwargs):
    """Un seul nouvel essai, et seulement si la connexion n'a pas pu s'ouvrir : rien n'est envoyé deux fois."""
    try:
        return httpx.request(method, url, trust_env=False, **kwargs)
    except httpx.ConnectError:
        time.sleep(RETRY_S)
        return httpx.request(method, url, trust_env=False, **kwargs)


def call(service, port, path, *, key=None, method="POST", **kwargs):
    base = os.getenv(service + "_URL", f"http://127.0.0.1:{port}").rstrip("/")
    headers = {"X-API-Key": os.environ[key]} if key and os.getenv(key) else {}
    try:
        response = send(method, base + path, headers=headers, timeout=150, **kwargs)
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, list if method == "GET" else dict):
            raise Failure(f"{service} : format de réponse invalide.")
        return data
    except httpx.TimeoutException:
        raise Failure(f"{service} : pas de réponse dans le temps prévu.") from None
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
        status = (
            f" (HTTP {exc.response.status_code})"
            if isinstance(exc, httpx.HTTPStatusError)
            else ""
        )
        raise Failure(
            f"{service} : appel impossible ou réponse invalide{status}."
        ) from None


def extract(pdf, uid):
    result = call(
        "DOC_SERVICE",
        8001,
        "/documents/extract",
        key="DOC_SERVICE_API_KEY",
        files={"file": ("piece.pdf", pdf, "application/pdf")},
        data={"document_id": uid},
    )
    if (
        result.get("document_id") != uid
        or result.get("document_type") not in (*TYPES, "unknown")
        or not isinstance(result.get("issues"), list)
        or any(
            not isinstance(i, dict) or not {"code", "message"} <= i.keys()
            for i in result["issues"]
        )
        or (
            result.get("document") is not None
            and not isinstance(result["document"], dict)
        )
    ):
        raise Failure("Extraction invalide.")
    return result


def page_image(pdf, number):
    """Image PNG d'une page, dessinée par le service documents."""
    base = os.getenv("DOC_SERVICE_URL", "http://127.0.0.1:8001").rstrip("/")
    key = os.getenv("DOC_SERVICE_API_KEY")
    try:
        response = send(
            "POST",
            base + "/documents/page-image",
            headers={"X-API-Key": key} if key else {},
            files={"file": ("piece.pdf", pdf, "application/pdf")},
            data={"page": str(number)},
            timeout=30,
        )
    except (httpx.HTTPError, httpx.InvalidURL):
        raise Failure("DOC_SERVICE : appel impossible.") from None
    if response.status_code == 404:
        return None
    if response.status_code != 200 or not response.content.startswith(b"\x89PNG"):
        raise Failure("DOC_SERVICE : image de page indisponible.")
    return response.content


def adapt(result):
    if result.get("document_type") not in TYPES[:3] or not result.get("document"):
        return None
    return {
        **result,
        "issues": [f"{i['code']}: {i['message']}" for i in result["issues"]],
    }


def reconcile(uid, docs, history=(), contract=None):
    invoice, po, grn = (adapt(docs[t].extraction) for t in TYPES[:3])
    if not all((invoice, po, grn)):
        return None
    return call(
        "RECONCILIATION",
        8002,
        "/reconcile",
        key="RECON_API_KEY",
        json={
            "dossier_id": uid,
            "contract_id": contract,
            "purchase_order": po,
            "invoices": [invoice],
            "goods_received_notes": [grn],
            "historical_invoices": [h for x in history if (h := adapt(x))],
        },
    )


def put_minio(pdf, digest):
    """PUT S3 signé avec AWS Signature V4, objet adressé par son empreinte."""
    host = os.getenv("MINIO_ENDPOINT", "localhost:9000")
    bucket = os.getenv("MINIO_BUCKET", "contracts")
    scheme = (
        "https"
        if os.getenv("MINIO_SECURE", "").lower() in ("true", "1", "yes")
        else "http"
    )
    if not re.fullmatch(r"[a-zA-Z0-9.-]+(:[0-9]+)?", host) or not re.fullmatch(
        r"[a-z0-9.-]+", bucket
    ):
        raise Failure("Configuration MinIO invalide.")
    obj = f"platform/{digest}.pdf"
    path = f"/{bucket}/{obj}"
    stamp = utcnow().strftime("%Y%m%dT%H%M%SZ")
    day = stamp[:8]
    region = os.getenv("MINIO_REGION", "us-east-1")
    scope = f"{day}/{region}/s3/aws4_request"
    headers = {"host": host, "x-amz-content-sha256": digest, "x-amz-date": stamp}
    names = ";".join(headers)
    canonical = "".join(f"{k}:{v}\n" for k, v in headers.items())
    request = f"PUT\n{path}\n\n{canonical}\n{names}\n{digest}"
    message = (
        f"AWS4-HMAC-SHA256\n{stamp}\n{scope}\n"
        + hashlib.sha256(request.encode()).hexdigest()
    )
    key = ("AWS4" + os.environ["MINIO_SECRET_KEY"]).encode()
    for component in (day, region, "s3", "aws4_request"):
        key = hmac.digest(key, component.encode(), "sha256")
    signature = hmac.digest(key, message.encode(), "sha256").hex()
    headers["Authorization"] = (
        f"AWS4-HMAC-SHA256 Credential={os.environ['MINIO_ACCESS_KEY']}/{scope}, SignedHeaders={names}, Signature={signature}"
    )
    try:
        httpx.put(
            f"{scheme}://{host}{path}",
            headers=headers,
            content=pdf,
            trust_env=False,
            timeout=60,
        ).raise_for_status()
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        raise Failure("Dépôt MinIO impossible.") from None
    return obj


def ingest(contract, pdf, digest):
    if not contract:
        return None
    credentials = [os.getenv(k) for k in ("MINIO_ACCESS_KEY", "MINIO_SECRET_KEY")]
    if any(credentials):
        if not all(credentials):
            raise Failure("Identifiants MinIO incomplets.")
        source = {"source_type": "minio", "source_ref": put_minio(pdf, digest)}
    else:
        samples = json.loads((SAMPLES / "manifest.json").read_text(encoding="utf8"))[
            "contracts"
        ]
        entry = next((e for e in samples if e["contract_id"] == contract), None)
        if not entry:
            return None
        original = SAMPLES / "pdf" / Path(entry["file"]).with_suffix(".pdf")
        if not original.is_file() or original.read_bytes() != pdf:
            return None
        source = {
            "source_type": "sample",
            "source_ref": entry["file"],
            "language": entry["language"],
            "supplier_id": entry["supplier_id"],
        }
    result = call("RAG_SERVICE", 8000, f"/contracts/{contract}/ingest", json=source)
    if result.get("status") != "completed" or result.get("contract_id") != contract:
        raise Failure("Indexation RAG non confirmée. Vérifier le worker et relancer.")
    return source["source_type"]


def clauses(contract):
    return call("RAG_SERVICE", 8000, f"/contracts/{contract}/clauses", method="GET")


def ask(contract, question):
    data = call(
        "RAG_SERVICE", 8000, f"/contracts/{contract}/ask", json={"question": question}
    )
    if not isinstance(data.get("citations"), list) or "evidence_found" not in data:
        raise Failure("RAG_SERVICE : réponse invalide.")
    return data


def assistant(body):
    data = call("RECONCILIATION", 8002, "/assistant", key="RECON_API_KEY", json=body)
    if not {"trouve", "reponse", "motif", "modele", "duree_ms"} <= data.keys() or any(
        not isinstance(data.get(k), list) for k in ("sources", "consultees", "etapes")
    ):
        raise Failure("Assistant : réponse invalide.")
    return data


def position(pdf, page, quote):
    """Page exacte et zones de la citation ; à défaut, la page annoncée, sans zone."""
    try:
        return call(
            "RAG_SERVICE",
            8000,
            "/position",
            files={"file": ("contrat.pdf", pdf, "application/pdf")},
            data={"page": str(page), "quote": quote},
        )
    except Failure:
        return {"page": page, "zones": []}
