"""Transforme les images de ``monde.py`` en film que le défilement peut parcourir, et en images fixes.

    python frontend/film/assembler.py <dossier>

Une image clé toutes les quatre images : le navigateur atteint n'importe quelle position sans attendre.
"""

import subprocess
import sys
from pathlib import Path

from PIL import Image

OUT = Path(__file__).resolve().parents[1] / "public" / "film"
STOPS = (1, 121, 241, 361, 481)


def main(frames: Path) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for source, name, quality in (("w1920", "ecran", 24), ("h720", "telephone", 25)):
        folder = frames / source
        missing = [f for f in range(1, 482) if not (folder / f"{f:04}.png").exists()]
        if missing:
            raise SystemExit(f"{source} : il manque {len(missing)} images")
        for i, stop in enumerate(STOPS):
            Image.open(folder / f"{stop:04}.png").convert("RGB").save(OUT / f"{name}-{i}.webp", quality=84, method=6)
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-framerate", "30", "-i", str(folder / "%04d.png")]
            + ["-vf", "format=yuv420p", "-c:v", "libx264", "-preset", "slow", "-crf", str(quality)]
            + ["-g", "4", "-keyint_min", "4", "-sc_threshold", "0", "-bf", "0", "-movflags", "+faststart"]
            + [str(OUT / f"{name}.mp4")],
            check=True,
        )
        print(name, round((OUT / f"{name}.mp4").stat().st_size / 1e6, 1), "Mo")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
