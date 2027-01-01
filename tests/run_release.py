"""Windows verification using private, disposable PG16 instances and prebuilt outputs."""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock

from f01 import ROOT, cluster, connect

PYTHON = sys.executable
FINAL = ".venv/release-final"
DEMO = ".venv/release-demo"
GROUPS = (
    "f1 f2 extra f2dev demo life",
    "engineering static dev storydev",
    "story cases guards race",
)
ALL_MODES = tuple(m for grp in GROUPS for m in grp.split())
SENSITIVE_RE = re.compile(
    r"(?i)password=|postgresql://|[\\/]Users[\\/]|mdx_session=|host=127\.0\.0\.1 port=|authorization:|set-cookie:"
)

OUT = Path()
FRESH = Path()
ENV: dict[str, str] = {}
LOCK = Lock()
RESULTS: dict[str, dict] = {}


def _init_out(out_dir: str | None) -> None:
    global OUT, FRESH, ENV
    OUT = (
        Path(out_dir).resolve()
        if out_dir
        else Path(tempfile.mkdtemp(prefix="mechdex-release-"))
    )
    OUT.mkdir(parents=True, exist_ok=True)
    FRESH = OUT / "fresh"
    FRESH.mkdir(exist_ok=True)
    ENV = dict(
        os.environ,
        B03_EVIDENCE=str(FRESH),
        F03_EVIDENCE=str(OUT),
        F04_EVIDENCE=str(OUT),
        PYTHONPATH=str(ROOT / "tests"),
    )


def record(message: str) -> None:
    with LOCK:
        line = datetime.now(UTC).isoformat() + " " + message
        with (OUT / "commands.txt").open("a", encoding="utf8") as file:
            file.write(line + "\n")
        print(line, flush=True)


def _set_result(name: str, **fields) -> None:
    with LOCK:
        RESULTS[name] = fields


def _redact(text: str) -> str:
    return "\n".join(
        "[redacted]" if SENSITIVE_RE.search(line) else line
        for line in text.splitlines()
    )


def _write_summary(
    started: str,
    stages: list[str],
    modes: list[str],
    partial: bool,
    exit_code: int,
    error: str | None = None,
) -> dict:
    summary = {
        "started_utc": started,
        "finished_utc": datetime.now(UTC).isoformat(),
        "partial": partial,
        "selected_stages": stages,
        "selected_modes": modes,
        "exit_code": exit_code,
        "error": error,
        "results": dict(sorted(RESULTS.items())),
        "unrun": sorted(k for k, v in RESULTS.items() if v.get("status") == "UNRUN"),
        "failed": sorted(k for k, v in RESULTS.items() if v.get("status") == "FAIL"),
    }
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf8")
    return summary


def run(name: str, args: list[str], directory: str = ".", **extra) -> str:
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
    elapsed = round(time.monotonic() - start, 2)
    text = _redact(result)
    (OUT / (name + ".txt")).write_text(text, encoding="utf8")
    record(f"{name} exit {proc.returncode} {elapsed:.2f}s")
    _set_result(
        name,
        status="PASS" if proc.returncode == 0 else "FAIL",
        exit_code=proc.returncode,
        elapsed_s=elapsed,
        log=name + ".txt",
    )
    if proc.returncode:
        raise RuntimeError(name)
    return text


def backend() -> None:
    initial_err: Exception | None = None
    cleanup_err: Exception | None = None
    result = ""
    try:
        with cluster() as (url, _control, _directory):
            with connect(url("postgres"), autocommit=True) as db:
                db.execute("CREATE DATABASE audit_upgrade")
            try:
                result = run(
                    "backend",
                    ["-m", "unittest", "-v"],
                    "backend",
                    MECHDEX_TEST_URL=url("f01_test"),
                    MECHDEX_UPGRADE_URL=url("audit_upgrade"),
                )
            except Exception as exc:  # noqa: BLE001 - preserve initial failure separately from cleanup
                initial_err = exc
    except Exception as exc:  # noqa: BLE001 - preserve initial failure separately from cleanup
        if initial_err is None:
            initial_err = exc
        else:
            cleanup_err = exc
            record(f"backend cleanup error: {type(exc).__name__}")
    if initial_err is not None:
        if cleanup_err is not None:
            with LOCK:
                RESULTS.setdefault("backend", {})["cleanup_error"] = type(
                    cleanup_err
                ).__name__
        raise initial_err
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
    with LOCK:
        RESULTS["backend"]["tests_ran"] = int(match.group(1))
        RESULTS["backend"]["fixtures_verified"] = len(records)
    record(
        f"{match.group(1)} backend including 15 B04, startup/AI suites and ten fresh fixture readbacks verified"
    )


def restart() -> None:
    initial_err: Exception | None = None
    cleanup_err: Exception | None = None
    try:
        with cluster() as (url, control, directory):
            with connect(url("postgres"), autocommit=True) as db:
                db.execute("CREATE DATABASE restart_private_demo")
            try:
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
            except Exception as exc:  # noqa: BLE001 - preserve initial failure separately from cleanup
                initial_err = exc
    except Exception as exc:  # noqa: BLE001 - preserve initial failure separately from cleanup
        if initial_err is None:
            initial_err = exc
        else:
            cleanup_err = exc
            record(f"restart cleanup error: {type(exc).__name__}")
    if initial_err is not None:
        if cleanup_err is not None:
            _set_result(
                "restart_cleanup",
                status="FAIL",
                error=type(cleanup_err).__name__,
            )
        raise initial_err


def _mode_command(name: str) -> tuple[str, list[str]]:
    script, *args = {
        "f1": ["tests/f01.py", "protected", FINAL],
        "f2": ["tests/f02.py", FINAL],
        "extra": ["tests/f02_extra.py", FINAL],
        "f2dev": ["tests/f02.py", FINAL, "dev"],
        "demo": ["tests/f01.py", "demo", DEMO],
        **{k: ["f03.py", FINAL, k] for k in ("life", "engineering", "static", "dev")},
        **{k: ["f04.py", FINAL, k] for k in ("cases", "story", "guards", "race")},
        "storydev": ["f04.py", FINAL, "story", "dev"],
    }[name]
    if script in ("f03.py", "f04.py"):
        code = (ROOT / "tests" / script).read_text("utf8")
        dest = OUT / script
        dest.write_text(code.replace('"--enable-unsafe-swiftshader",', ""), "utf8")
        script = str(dest)
    return script, args


def sequence(names: list[str]) -> list[str]:
    failures: list[str] = []
    for name in names:
        script, args = _mode_command(name)
        try:
            run(name, [script, *args])
        except RuntimeError:
            failures.append(name)
            break
    return failures


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="MechDex release verification harness (disposable PG16 + compiled builds)."
    )
    parser.add_argument(
        "--stage",
        default="all",
        help="Comma-separated stages to execute: all, backend, restart, browser (default: all).",
    )
    parser.add_argument(
        "--modes",
        default="",
        help=f"Optional comma-separated browser modes for targeted diagnosis ({','.join(ALL_MODES)}).",
    )
    parser.add_argument(
        "--out-dir",
        default="",
        help="Optional explicit private output directory for logs and summary.json.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    args = _parse_args(argv)
    raw_stages = [s.strip().lower() for s in args.stage.split(",") if s.strip()]
    if not raw_stages or raw_stages == ["all"]:
        stages = ["backend", "restart", "browser"]
    else:
        invalid = [s for s in raw_stages if s not in ("backend", "restart", "browser")]
        if invalid:
            raise ValueError(f"Unknown stage(s): {', '.join(invalid)}")
        stages = list(dict.fromkeys(raw_stages))

    if args.modes.strip():
        selected_modes = [m.strip() for m in args.modes.split(",") if m.strip()]
        unknown = [m for m in selected_modes if m not in ALL_MODES]
        if unknown:
            raise ValueError(f"Unknown browser mode(s): {', '.join(unknown)}")
        if "browser" not in stages:
            raise ValueError("--modes requires browser stage")
    else:
        selected_modes = list(ALL_MODES) if "browser" in stages else []

    partial = stages != ["backend", "restart", "browser"] or (
        "browser" in stages and set(selected_modes) != set(ALL_MODES)
    )
    _init_out(args.out_dir or None)
    started = datetime.now(UTC).isoformat()
    print(OUT, flush=True)
    if "backend" in stages:
        _set_result("backend", status="UNRUN")
    if "restart" in stages:
        _set_result("write", status="UNRUN")
        _set_result("read", status="UNRUN")
    for m in selected_modes:
        _set_result(m, status="UNRUN")

    if "browser" in stages:
        assert all((ROOT / path / "index.html").is_file() for path in (FINAL, DEMO))

    first_error: str | None = None
    try:
        if "backend" in stages:
            backend()
        if "restart" in stages:
            restart()
        if "browser" in stages:
            if set(selected_modes) == set(ALL_MODES):
                planned_groups = [grp.split() for grp in GROUPS]
            else:
                planned_groups = [selected_modes]
            group_failures: list[str] = []
            with ThreadPoolExecutor(min(3, len(planned_groups))) as pool:
                futures = [pool.submit(sequence, grp) for grp in planned_groups]
                for fut in as_completed(futures):
                    group_failures.extend(fut.result())
            if group_failures:
                raise RuntimeError("browser:" + ",".join(sorted(group_failures)))
    except Exception as exc:  # noqa: BLE001 - always persist summary.json before exiting nonzero
        first_error = str(exc) or type(exc).__name__
        _write_summary(started, stages, selected_modes, partial, 1, first_error)
        record(f"Run failed ({first_error}); see summary.json")
        return 1

    _write_summary(started, stages, selected_modes, partial, 0, None)
    if partial:
        record(
            f"Targeted run passed ({','.join(stages)}; modes={','.join(selected_modes) or 'none'}) — NOT a full release pass"
        )
    else:
        record("All browser modes returned zero")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
