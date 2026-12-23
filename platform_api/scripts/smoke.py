"""Contrôle de bout en bout sur les quatre ports locaux."""

import os
import secrets
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:"
DOC = Path("doc_service/.venv/Scripts/python.exe")
API = BASE + "8003/api/v1"


def stop(proc):
    if proc.poll() is None:
        proc.terminate()
        proc.wait(timeout=10)


def start(stack, client, port, entry, env, temporary=False):
    url = (
        BASE
        + str(port)
        + {
            8000: "/openapi.json",
            8001: "/health",
            8002: "/health",
            8003: "/api/v1/utilisateurs/me",
        }[port]
    )

    def ready():
        try:
            r = client.get(url, timeout=2)
            return r.status_code == (401 if port == 8003 else 200)
        except httpx.TransportError:
            return False

    if ready():
        if port == 8003 and temporary:
            raise RuntimeError(
                "PLATFORM_SEED_PASSWORD requis pour le serveur existant."
            )
        print(port, "déjà actif")
        return
    args = [
        sys.executable if port == 8003 else str(DOC),
        "-B",
        "-m",
        "uvicorn",
        entry,
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--no-access-log",
        "--log-level",
        "error",
    ]
    if ":" in entry and entry.startswith("platform_api"):
        args.append("--factory")
    proc = subprocess.Popen(
        args, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
    )
    stack.callback(stop, proc)
    for _ in range(120):
        if proc.poll() is not None:
            break
        if ready():
            print(port, "démarré")
            return
        time.sleep(0.5)
    raise RuntimeError(f"Service {port} indisponible.")


def run():
    with ExitStack() as stack:
        client = stack.enter_context(httpx.Client(timeout=180, trust_env=False))
        env = os.environ.copy()
        temporary = not env.get("PLATFORM_SEED_PASSWORD")
        if not env.get("PLATFORM_DATABASE_URL"):
            raise RuntimeError("PLATFORM_DATABASE_URL absente")
        if temporary:
            print("Session PostgreSQL temporaire, annulation à la fermeture.")
            env["PLATFORM_SEED_PASSWORD"] = secrets.token_urlsafe()
            env["PLATFORM_STORAGE_DIR"] = stack.enter_context(
                tempfile.TemporaryDirectory(dir="platform_api/storage")
            )
        env.setdefault("PLATFORM_JWT_SECRET", secrets.token_urlsafe(48))
        external = {k: v for k, v in env.items() if not k.startswith("PLATFORM_")}
        external.update(
            RAG_PROFILE="local",
            CELERY_TASK_ALWAYS_EAGER="true",
            CELERY_BROKER_URL="memory://",
            CELERY_RESULT_BACKEND="cache+memory://",
        )
        start(stack, client, 8000, "rag_service.app.main:app", external)
        start(stack, client, 8001, "doc_service.app.main:app", external)
        start(
            stack, client, 8002, "platform_api.scripts.local:reconciliation", external
        )
        start(
            stack,
            client,
            8003,
            "platform_api.scripts.local:ephemeral"
            if temporary
            else "platform_api.main:create_app",
            env,
            temporary,
        )

        def request(path, method="GET", **kwargs):
            response = client.request(method, API + path, **kwargs)
            if response.is_error:
                raise RuntimeError(
                    f"{path} : HTTP {response.status_code} "
                    + response.json().get("message", "")
                )
            return response.json()

        def login(role):
            result = request(
                "/auth/login",
                "POST",
                json={
                    "email": role + "@trivium.local",
                    "password": env["PLATFORM_SEED_PASSWORD"],
                },
            )
            client.headers["Authorization"] = "Bearer " + result["access_token"]

        login("analyste")
        uid = request(
            "/dossiers",
            "POST",
            json={"fournisseur": "SUP-001", "contrat": "CTR-FR-001"},
        )["id"]
        path = "/dossiers/" + uid
        for kind in ("invoice", "purchase_order", "goods_received_note", "contract"):
            file = Path(
                "rag_service/data/samples/pdf/contract_fr_001.pdf"
                if kind == "contract"
                else f"doc_service/data/demo/demo_{kind}.pdf"
            )
            result = request(
                path + "/documents",
                "POST",
                files={"file": (file.name, file.read_bytes(), "application/pdf")},
                data={"type_document": kind},
            )
            print(kind, result["statut"], result["source"] or "")
            if result["message"]:
                raise RuntimeError(result["message"])
            if (
                client.get(API + "/documents/" + result["id"] + "/pdf").content
                != file.read_bytes()
            ):
                raise RuntimeError("Original différent")
        clauses = request("/contrats/CTR-FR-001", params={"dossier_id": uid})["clauses"]
        audit = request(path + "/rapprochements", "POST")
        report = request(path + "/rapport")
        kinds = {f["type"] for f in report["findings"]}
        print("Audit", audit["statut"], sorted(kinds), "clauses", len(clauses))
        if (
            not clauses
            or not {"price_variance", "quantity_over_po", "late_delivery"} <= kinds
            or audit["avertissements"]
        ):
            raise RuntimeError("Résultat de démonstration incomplet")
        login("approbateur")
        request(
            path + "/decisions",
            "POST",
            json={
                "decision": "demander_verification",
                "motif": "Revoir les écarts de la démonstration.",
                "version": audit["version"],
                "idempotency_key": secrets.token_hex(16),
            },
        )
        events = request("/journal", params={"dossier_id": uid})
        if not {"creation", "import", "rapprochement", "decision"} <= {
            e["action"] for e in events["items"]
        }:
            raise RuntimeError("Journal incomplet")
        print("OK", uid, events["total"], "événements")


if __name__ == "__main__":
    Path("platform_api/storage").mkdir(exist_ok=True)
    run()
