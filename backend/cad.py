import hashlib
import json
import subprocess
import sys
import tempfile
import threading
import time
from functools import lru_cache
from importlib.metadata import version
from pathlib import Path

from fastapi import HTTPException

ROOT = Path(__file__).resolve().parent
lock = threading.Lock()
ENGINE = (
    f"separation-1 / CadQuery {version('cadquery')} / OCP {version('cadquery-ocp')}"
)


def read_upload(file):
    name = (file.filename or "").replace(chr(92), "/").split("/")[-1]
    if (
        not name.lower().endswith((".step", ".stp"))
        or len(name) > 255
        or any(ord(c) < 32 for c in name)
    ):
        raise HTTPException(422, "Select a STEP or STP file with a valid name.")
    raw = file.file.read(5_000_001)
    if len(raw) > 5_000_000:
        raise HTTPException(413, "File exceeds 5 MB.")
    if not raw:
        raise HTTPException(422, "Empty STEP file.")
    return name, raw


def calculate(raw, minimum):
    if not lock.acquire(False):
        raise HTTPException(409, "Another calculation is running. Retry shortly.")
    start = time.monotonic()
    try:
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder) / "model.step"
            dest = Path(folder) / "results.json"
            src.write_bytes(raw)
            subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "geometry.py"),
                    str(src),
                    str(minimum),
                    str(dest),
                ],
                timeout=90,
                check=True,
                stdout=subprocess.DEVNULL,
            )
            data = json.loads(dest.read_text())
            if "error" in data:
                raise HTTPException(422, data["error"])
            data.update(
                digest=hashlib.sha256(raw).hexdigest(),
                engine=ENGINE,
                elapsed_ms=round((time.monotonic() - start) * 1000),
            )
            return data
    except subprocess.TimeoutExpired:
        raise HTTPException(
            408, "CAD processing exceeded 90 seconds. Try a smaller assembly."
        )
    except (subprocess.SubprocessError, OSError, ValueError):
        raise HTTPException(
            422,
            "CAD calculation incomplete. Check the STEP file or try a smaller assembly.",
        )
    finally:
        lock.release()


@lru_cache(maxsize=1)
def example():
    data = calculate((ROOT / "samples/gap_65.step").read_bytes(), 100.0)
    for part in data["parts"]:
        part.pop("identity", None)
    return data
