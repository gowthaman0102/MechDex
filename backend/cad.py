import hashlib
import json
import logging
import subprocess
import sys
import tempfile
import threading
import time
from contextvars import ContextVar
from functools import lru_cache
from importlib.metadata import version
from pathlib import Path

from fastapi import HTTPException

ROOT = Path(__file__).resolve().parent
lock = threading.Lock()
logger = logging.getLogger(__name__)
request_id_var: ContextVar[str] = ContextVar("mechdex_request_id", default="-")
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


def calculate(raw, minimum, *, request_id=None):
    if not lock.acquire(False):
        raise HTTPException(409, "Another calculation is running. Retry shortly.")
    start = time.monotonic()
    req_tag = request_id or request_id_var.get()
    try:
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder) / "model.step"
            dest = Path(folder) / "results.json"
            src.write_bytes(raw)
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "geometry.py"),
                    str(src),
                    str(minimum),
                    str(dest),
                ],
                timeout=90,
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
            if proc.returncode != 0:
                logger.warning(
                    "CAD worker non-zero exit=%s req=%s", proc.returncode, req_tag
                )
                raise HTTPException(
                    503,
                    "CAD worker failed unexpectedly. Retry shortly; no revision was saved.",
                )
            if not dest.is_file():
                logger.warning("CAD worker missing output req=%s", req_tag)
                raise HTTPException(
                    503,
                    "CAD worker produced no output. Retry shortly; no revision was saved.",
                )
            data = json.loads(dest.read_text(encoding="utf-8"))
            if "error" in data:
                raise HTTPException(422, data["error"])
            data.update(
                digest=hashlib.sha256(raw).hexdigest(),
                engine=ENGINE,
                elapsed_ms=round((time.monotonic() - start) * 1000),
            )
            return data
    except HTTPException:
        raise
    except subprocess.TimeoutExpired:
        logger.warning("CAD worker timeout req=%s", req_tag)
        raise HTTPException(
            408, "CAD processing exceeded 90 seconds. Try a smaller assembly."
        )
    except (subprocess.SubprocessError, OSError, ValueError) as exc:
        logger.warning("CAD worker error=%s req=%s", type(exc).__name__, req_tag)
        raise HTTPException(
            503,
            "CAD worker unavailable or incomplete. Retry shortly; no revision was saved.",
        )
    finally:
        lock.release()


@lru_cache(maxsize=1)
def example():
    data = calculate((ROOT / "samples/gap_65.step").read_bytes(), 100.0)
    for part in data["parts"]:
        part.pop("identity", None)
    return data
