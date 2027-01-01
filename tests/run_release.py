"""Windows verification using private, disposable PG16 instances and prebuilt outputs."""

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock

from f01 import ROOT, cluster, connect

PYTHON = sys.executable
OUT = Path(tempfile.mkdtemp(prefix="mechdex-release-"))
FRESH = OUT / "fresh"
FRESH.mkdir()
LOCK = Lock()
ENV = dict(
    os.environ,
    B03_EVIDENCE=str(FRESH),
    F03_EVIDENCE=str(OUT),
    F04_EVIDENCE=str(OUT),
    PYTHONPATH=str(ROOT / "tests"),
)
FINAL = ".venv/release-final"
DEMO = ".venv/release-demo"


def record(message):
    with LOCK:
        line = datetime.now(UTC).isoformat() + " " + message
        with (OUT / "commands.txt").open("a", encoding="utf8") as file:
            file.write(line + "\n")
        print(line, flush=True)


def run(name, args, directory=".", **extra):
    record(f"{directory} python {' '.join(args)} -> {name}.txt")
    start = time.monotonic()
    proc = subprocess.Popen(
        [PYTHON, "-u", *args],
        cwd=directory,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=dict(ENV, **extra),
    )
    while True:
        try:
            result = proc.communicate(timeout=35)[0].decode("utf8", "replace")
            break
        except subprocess.TimeoutExpired:
            record(name + " running")
    sensitive = r"(?i)password=|postgresql://|[\\/]Users[\\/]|mdx_session=|host=127\.0\.0\.1 port=|authorization:|set-cookie:"
    text = "\n".join(
        "[redacted]" if re.search(sensitive, line) else line
        for line in result.splitlines()
    )
    (OUT / (name + ".txt")).write_text(text, encoding="utf8")
    record(f"{name} exit {proc.returncode} {time.monotonic() - start:.2f}s")
    if proc.returncode:
        raise RuntimeError(name)
    return text


def backend():
    with cluster() as (url, _control, _directory):
        with connect(url("postgres"), autocommit=True) as db:
            db.execute("CREATE DATABASE audit_upgrade")
        result = run(
            "backend",
            ["-m", "unittest", "-v"],
            "backend",
            MECHDEX_TEST_URL=url("f01_test"),
            MECHDEX_UPGRADE_URL=url("audit_upgrade"),
        )
    records = json.loads((FRESH / "application.json").read_text("utf8"))
    match = re.search(r"Ran (\d+) tests", result)
    assert match and int(match.group(1)) >= 96 and result.strip().endswith("OK")
    assert "skipped=" not in result.splitlines()[-1]
    assert len(re.findall(r"test_T[01][0-9] .* ok", result)) == 15
    assert len(re.findall(r"\(test_startup\.[^)]+\) \.\.\. ok", result)) >= 8
    assert len(re.findall(r"\(test_ai\.[^)]+\) \.\.\. ok", result)) >= 10
    assert len(re.findall(r"\(test_g03\.[^)]+\) \.\.\. ok", result)) >= 8
    assert len(re.findall(r"\(test_g04\.[^)]+\) \.\.\. ok", result)) >= 4
    assert len(records) == 10 and all(x["result"]["obstacles"] for x in records)
    record(
        f"{match.group(1)} backend including 15 B04, startup/AI suites and ten fresh fixture readbacks verified"
    )


def restart():
    with cluster() as (url, control, directory):
        with connect(url("postgres"), autocommit=True) as db:
            db.execute("CREATE DATABASE restart_private_demo")
        for op in ("write", "read"):
            with connect(url("restart_private_demo")) as db:
                data = Path(db.execute("show data_directory").fetchone()[0])
                assert data.resolve() == (directory / "data").resolve()
            run(
                op,
                ["tests/persistence.py", op, str(OUT / "state.json")],
                MECHDEX_TEST_URL=url("restart_private_demo"),
            )
            if op == "write":
                record("Restart verified disposable PG16 directory")
                control("restart")


def sequence(names):
    for name in names.split():
        script, *args = {
            "f1": ["tests/f01.py", "protected", FINAL],
            "f2": ["tests/f02.py", FINAL],
            "extra": ["tests/f02_extra.py", FINAL],
            "f2dev": ["tests/f02.py", FINAL, "dev"],
            "demo": ["tests/f01.py", "demo", DEMO],
            **{
                k: ["f03.py", FINAL, k]
                for k in ("life", "engineering", "static", "dev")
            },
            **{k: ["f04.py", FINAL, k] for k in ("cases", "story", "guards", "race")},
            "storydev": ["f04.py", FINAL, "story", "dev"],
        }[name]
        if script in ("f03.py", "f04.py"):
            code = (ROOT / "tests" / script).read_text("utf8")
            dest = OUT / script
            dest.write_text(code.replace('"--enable-unsafe-swiftshader",', ""), "utf8")
            script = str(dest)
        run(name, [script, *args])


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    print(OUT, flush=True)
    assert all((ROOT / path / "index.html").is_file() for path in (FINAL, DEMO))
    backend()
    restart()
    groups = (
        "f1 f2 extra f2dev demo life",
        "engineering static dev storydev",
        "story cases guards race",
    )
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(sequence, groups))
    record("All browser modes returned zero")
