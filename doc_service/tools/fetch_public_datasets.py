"""Télécharge les jeux publics de factures hors du dépôt, à une version figée.

    set TRIVIUM_DATASETS=D:\\jeux
    python -m doc_service.tools.fetch_public_datasets pt fatura2 fr

Relancer la commande reprend là où elle s'est arrêtée. Aucun fichier exécutable n'est accepté.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath

HUB = "https://huggingface.co"
ALLOWED = {".jpg", ".jpeg", ".png", ".json", ".jsonl", ".txt", ".csv", ".md", ".parquet"}
REPO = Path(__file__).resolve().parents[2]

# nom court -> (dépôt, version, licence)
DATASETS = {
    "pt": ("Francisco-Cruz/InvoicesReceiptsPT", "a3f7a8ad4b", "Apache-2.0"),
    "fatura2": ("mathieu1256/FATURA2-invoices", "bcbb2fbb3c", "CC BY 4.0"),
    "fr": ("Sowmipriya/french-invoices-synthetic", "3220e656f7", "CC BY 4.0"),
}

# Le site limite les téléchargements anonymes : une seule cadence pour tous les fils.
_PACE = threading.Lock()
_next_start = 0.0


def _wait_turn(per_second: float) -> None:
    global _next_start
    with _PACE:
        now = time.monotonic()
        start = max(now, _next_start)
        _next_start = start + 1 / per_second
    time.sleep(max(0.0, start - now))


def safe_target(root: Path, name: str) -> Path | None:
    """Where a listed file goes, or None when its name or its type is refused."""
    parts = PurePosixPath(name).parts
    if not parts or name.startswith("/") or "\\" in name or ":" in name or ".." in parts:
        return None
    return root.joinpath(*parts) if PurePosixPath(name).suffix.lower() in ALLOWED else None


def fetch(url: str, target: Path, size: int, per_second: float) -> None:
    if target.is_file() and target.stat().st_size == size:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    for attempt in range(8):
        _wait_turn(per_second)
        try:
            with urllib.request.urlopen(url, timeout=60) as response, partial.open("wb") as out:
                while block := response.read(1 << 20):
                    out.write(block)
            if partial.stat().st_size == size:
                partial.replace(target)
                return
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504):
                raise
            time.sleep(int(exc.headers.get("Retry-After") or 0) or 15 * (attempt + 1))
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"téléchargement impossible : {target.name}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("names", nargs="+", choices=sorted(DATASETS))
    parser.add_argument("--per-second", type=float, default=9.0)
    args = parser.parse_args()
    folder = os.environ.get("TRIVIUM_DATASETS")
    if not folder:
        parser.error("définis TRIVIUM_DATASETS : un dossier hors du dépôt")
    base = Path(folder).resolve()
    if base == REPO or REPO in base.parents:
        parser.error("TRIVIUM_DATASETS doit être hors du dépôt")

    for name in args.names:
        repo, revision, licence = DATASETS[name]
        with urllib.request.urlopen(
            f"{HUB}/api/datasets/{repo}/revision/{revision}?blobs=true", timeout=60
        ) as r:
            info = json.load(r)
        root = base / name
        jobs = []
        for item in info["siblings"]:
            target = safe_target(root, item["rfilename"])
            if target:
                quoted = urllib.parse.quote(item["rfilename"])
                jobs.append(
                    (f"{HUB}/datasets/{repo}/resolve/{info['sha']}/{quoted}", target, item["size"])
                )
        jobs.sort(
            key=lambda job: job[1].suffix.lower() in {".jpg", ".jpeg", ".png"}
        )  # annotations d'abord
        print(
            f"{name}: {len(jobs)} fichiers, {sum(j[2] for j in jobs) / 1e6:.0f} Mo, {licence}",
            flush=True,
        )
        with ThreadPoolExecutor(8) as pool:
            for done, _ in enumerate(pool.map(lambda job: fetch(*job, args.per_second), jobs), 1):
                if done % 1000 == 0:
                    print(f"{name}: {done}/{len(jobs)}", flush=True)
        source = {"repo": repo, "revision": info["sha"], "licence": licence, "files": len(jobs)}
        (root / "SOURCE.json").write_text(json.dumps(source, indent=2), encoding="utf-8")
        print(f"{name}: complet", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
