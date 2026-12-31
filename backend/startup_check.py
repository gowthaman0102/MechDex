"""Read-only startup diagnostics for MechDex configuration, PostgreSQL and AI runtime.

Never starts, stops, initializes, resets or modifies databases, lock files, accounts
or secrets. Outputs sanitized status codes and actionable next steps only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any

import psycopg
from psycopg.conninfo import conninfo_to_dict

import ai_config
import ai_provider

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS_DIR = Path(__file__).resolve().with_name("migrations")


def _status(
    code: str, ok: bool, message: str, next_step: str | None = None
) -> dict[str, Any]:
    out: dict[str, Any] = {"code": code, "ok": ok, "message": message}
    if next_step:
        out["next_step"] = next_step
    return out


def _check_python() -> dict[str, Any]:
    v = sys.version_info
    ok = v.major == 3 and v.minor == 12
    msg = f"Python {v.major}.{v.minor}.{v.micro}"
    if ok:
        return _status("python_ok", True, msg)
    return _status(
        "python_version_warning",
        v >= (3, 11),
        f"{msg} detected; Python 3.12 x64 is the documented runtime.",
        "Use the repository .venv built with Python 3.12 x64.",
    )


def _check_pg_control(
    pg_ctl: Path | None, pgdata: Path | None
) -> dict[str, Any] | None:
    if pg_ctl is None and pgdata is None:
        return None
    if pg_ctl is not None and not pg_ctl.is_file():
        return _status(
            "pg_ctl_missing",
            False,
            f"Configured pg_ctl executable not found at {pg_ctl.name}.",
            "Verify your PostgreSQL 16 installation path and .venv/pg16/bin/pg_ctl.exe.",
        )
    if pgdata is not None and not pgdata.is_dir():
        return _status(
            "pgdata_missing",
            False,
            "Configured PostgreSQL data directory does not exist.",
            "Confirm the existing cluster directory path without initializing over user data.",
        )
    if pg_ctl is not None and pgdata is not None:
        try:
            proc = subprocess.run(
                [str(pg_ctl), "status", "-D", str(pgdata)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return _status(
                "pg_ctl_check_failed",
                False,
                "Could not execute pg_ctl status check.",
                "Verify executable permissions and local PostgreSQL binaries.",
            )
        if proc.returncode == 0:
            return _status("pg_ctl_running", True, "Local cluster reports running.")
        if proc.returncode == 3:
            return _status(
                "pg_ctl_stopped",
                False,
                "Local cluster reports no server running.",
                "Start the configured PostgreSQL 16 cluster before launching MechDex.",
            )
        return _status(
            "pg_ctl_unknown",
            False,
            f"pg_ctl status returned exit code {proc.returncode}.",
            "Inspect cluster server logs and data directory permissions without deleting lock files.",
        )
    return _status("pg_ctl_present", True, "pg_ctl executable located.")


def _parse_conninfo(url: str) -> tuple[dict[str, str] | None, str | None, bool]:
    try:
        info = conninfo_to_dict(url)
    except (psycopg.Error, ValueError, TypeError):
        return None, "invalid_connection_config", False
    has_inline_password = bool(info.get("password"))
    return info, None, has_inline_password


def _tcp_listening(
    host: str, port: int, timeout: float = 2.0
) -> tuple[bool, str | None]:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True, None
    except TimeoutError:
        return False, "timeout"
    except ConnectionRefusedError:
        return False, "refused"
    except OSError:
        return False, "os_error"


def _classify_connect_error(exc: Exception) -> tuple[str, str, str]:
    name = type(exc).__name__
    raw = str(exc).lower()
    sqlstate = getattr(exc, "sqlstate", None)
    if (
        sqlstate == "28P01"
        or "password authentication failed" in raw
        or "no password supplied" in raw
        or "fe_sendauth" in raw
    ):
        return (
            "auth_failed",
            "PostgreSQL rejected authentication for the configured role.",
            "Verify PGPASSFILE points to the readable private passfile and matches host, port, database and role.",
        )
    if sqlstate == "28000" or "pg_hba.conf" in raw:
        return (
            "auth_policy_denied",
            "PostgreSQL authentication policy denied this connection.",
            "Check pg_hba.conf and configured role/host settings.",
        )
    if sqlstate == "3D000" or "does not exist" in raw and "database" in raw:
        return (
            "database_missing",
            "Configured database does not exist on the listening server.",
            "Verify the database name and host/port, or provision the isolated database before startup.",
        )
    if (
        sqlstate == "57P03"
        or "starting up" in raw
        or "in recovery" in raw
        or "not yet accepting connections" in raw
    ):
        return (
            "db_not_ready",
            "PostgreSQL is listening but not yet accepting connections.",
            "Wait for recovery/startup to finish and re-run startup_check.py.",
        )
    if (
        "invalid response" in raw
        or "protocol" in raw
        or "unexpected eof" in raw
        or "closed the connection unexpectedly" in raw
        or "timeout expired" in raw
    ):
        return (
            "port_occupied_or_not_ready",
            "A service is listening on the configured port, but it did not speak PostgreSQL or timed out.",
            "Confirm the configured port belongs to your PostgreSQL 16 instance and not an unrelated process.",
        )
    return (
        "db_connect_failed",
        f"PostgreSQL connection failed ({name}).",
        "Check server logs, network configuration and libpq settings.",
    )


def _check_migrations(db: psycopg.Connection) -> dict[str, Any]:
    disk_files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    expected = {
        f.name: hashlib.sha256(f.read_text(encoding="utf8").encode()).hexdigest()
        for f in disk_files
    }
    has_table = db.execute("SELECT to_regclass('md_migrations') AS t").fetchone()[0]
    if not has_table:
        return _status(
            "schema_uninitialized",
            True,
            f"Migration table not initialized ({len(expected)} migrations ready to apply on startup).",
            "Launch MechDex to initialize and apply numbered migrations on this dedicated database.",
        )
    rows = db.execute("SELECT name, digest FROM md_migrations ORDER BY name").fetchall()
    applied = {name: digest for name, digest in rows}
    mismatched = [
        name
        for name, digest in applied.items()
        if name in expected and expected[name] != digest
    ]
    if mismatched:
        return _status(
            "schema_mismatch",
            False,
            f"Applied migration checksum mismatch ({', '.join(mismatched)}).",
            "Stop startup; inspect deployed migration history instead of modifying applied files.",
        )
    unknown = [name for name in applied if name not in expected]
    if unknown:
        return _status(
            "schema_unsupported",
            False,
            f"Database contains unrecognized newer migration(s): {', '.join(unknown)}.",
            "Check that you are connecting to the intended database and matching application version.",
        )
    pending = [name for name in expected if name not in applied]
    if pending:
        return _status(
            "schema_pending_migrations",
            True,
            f"{len(pending)} pending migration(s) ready to apply on startup ({len(applied)}/{len(expected)} applied).",
            "Start MechDex to apply pending migrations transactionally.",
        )
    return _status(
        "schema_ready",
        True,
        f"Schema up to date ({len(applied)}/{len(expected)} migrations verified).",
    )


def _check_accounts(db: psycopg.Connection, mode: str) -> dict[str, Any]:
    if mode != "protected":
        return _status(
            "account_not_applicable", True, "Demo mode does not use protected accounts."
        )
    has_users = db.execute("SELECT to_regclass('users') AS t").fetchone()[0]
    if not has_users:
        return _status(
            "account_status_unknown",
            True,
            "Account table does not exist yet (database not initialized).",
            "Start MechDex on this dedicated database, then create an operator account with backend/bootstrap.py create-user <username>.",
        )
    try:
        exists = bool(db.execute("SELECT EXISTS (SELECT 1 FROM users)").fetchone()[0])
    except psycopg.Error:
        return _status(
            "account_status_unknown",
            True,
            "Account setup status could not be checked read-only.",
            "Confirm the database role has SELECT privilege on users or inspect with an authorized operator.",
        )
    if not exists:
        return _status(
            "account_setup_required",
            True,
            "No protected operator account is configured yet.",
            "Run backend/bootstrap.py create-user <username> interactively (hidden password prompt).",
        )
    return _status(
        "accounts_configured", True, "At least one protected account is configured."
    )


def _check_ai(env: dict[str, str] | None = None) -> dict[str, Any]:
    cfg, err = ai_config.load_config(env)
    if err is not None:
        return _status(
            "ai_invalid_config",
            True,
            "AI runtime configuration is invalid; deterministic validation remains available.",
            "Review MECHDEX_AI_* environment variables (provider, model, loopback endpoint, numeric bounds).",
        )
    if not cfg.enabled:
        return _status(
            "ai_disabled",
            True,
            "AI advisory explanations are disabled (MECHDEX_AI_ENABLED is false); deterministic validation remains active.",
        )
    provider = ai_provider.build_provider(cfg)
    if provider is None:
        return _status(
            "ai_unavailable",
            True,
            "Configured AI provider is unavailable.",
            "Verify MECHDEX_AI_PROVIDER matches an approved runtime.",
        )
    health = provider.health()
    if health["status"] == "ready":
        return _status(
            "ai_ready",
            True,
            f"AI provider {cfg.provider} ready with model {cfg.model}.",
        )
    if health["reason_code"] == "model_missing":
        return _status(
            "ai_model_missing",
            True,
            f"AI provider {cfg.provider} is reachable, but configured model '{cfg.model}' is not installed.",
            "Install the configured model locally or update MECHDEX_AI_MODEL; deterministic validation remains active.",
        )
    return _status(
        "ai_unreachable",
        True,
        f"AI provider {cfg.provider} is not reachable; deterministic fallback remains active.",
        "Start the local AI service or set MECHDEX_AI_ENABLED=false.",
    )


def run_diagnostics(
    env: dict[str, str] | None = None,
    *,
    pg_ctl: Path | None = None,
    pgdata: Path | None = None,
    connect_timeout: int = 3,
    check_ai: bool = True,
) -> dict[str, Any]:
    """Run non-destructive startup checks and return a sanitized report dict."""
    source = os.environ if env is None else env
    checks: dict[str, Any] = {"python": _check_python()}
    exit_code = 0

    mode = source.get("MECHDEX_MODE", "protected").strip()
    if mode not in ("protected", "demo"):
        checks["mode"] = _status(
            "invalid_mode",
            False,
            "MECHDEX_MODE must be 'protected' or 'demo'.",
            "Set MECHDEX_MODE to protected or demo.",
        )
        return {"ready": False, "exit_code": 2, "mode": "invalid", "checks": checks}
    checks["mode"] = _status("mode_ok", True, f"Mode: {mode}")

    if mode == "demo" and source.get("DATABASE_URL"):
        checks["config_precedence"] = _status(
            "conflicting_database_urls",
            False,
            "DATABASE_URL is set while MECHDEX_MODE=demo.",
            "Unset DATABASE_URL in demo mode and use MECHDEX_DEMO_URL pointing to a dedicated *_demo database.",
        )
        exit_code = 2

    url_var = "MECHDEX_DEMO_URL" if mode == "demo" else "DATABASE_URL"
    url = source.get(url_var, "").strip()
    if not url:
        checks["database_config"] = _status(
            "missing_database_url",
            False,
            f"{url_var} is not configured.",
            f"Set {url_var} to a password-free libpq connection string and configure PGPASSFILE.",
        )
        pgctl_status = _check_pg_control(pg_ctl, pgdata)
        if pgctl_status is not None:
            checks["pg_ctl"] = pgctl_status
        if check_ai:
            checks["ai"] = _check_ai(source)
        return {"ready": False, "exit_code": 2, "mode": mode, "checks": checks}

    info, parse_err, has_inline_password = _parse_conninfo(url)
    if parse_err or info is None:
        checks["database_config"] = _status(
            "invalid_connection_config",
            False,
            f"{url_var} could not be parsed as a valid libpq connection string.",
            "Use key=value format such as 'host=127.0.0.1 port=5432 dbname=mechdex_dev user=mechdex_dev'.",
        )
        if check_ai:
            checks["ai"] = _check_ai(source)
        return {"ready": False, "exit_code": 2, "mode": mode, "checks": checks}

    host = info.get("host") or ""
    port_raw = info.get("port") or "5432"
    dbname = info.get("dbname") or ""
    if not dbname:
        checks["database_config"] = _status(
            "missing_dbname",
            False,
            f"{url_var} does not specify dbname.",
            "Explicitly set dbname in the connection string to prevent connecting to a default database.",
        )
        return {"ready": False, "exit_code": 2, "mode": mode, "checks": checks}
    try:
        port = int(port_raw)
        if not (1 <= port <= 65535):
            raise ValueError
    except ValueError:
        checks["database_config"] = _status(
            "invalid_port",
            False,
            "Configured PostgreSQL port is not a valid TCP port (1–65535).",
            "Correct the port setting in your connection string.",
        )
        return {"ready": False, "exit_code": 2, "mode": mode, "checks": checks}

    if has_inline_password:
        checks["credentials"] = _status(
            "inline_password_warning",
            True,
            "Inline password detected in connection string (value redacted).",
            "Prefer a restricted external PGPASSFILE outside the repository.",
        )
    else:
        pgpass = source.get("PGPASSFILE", "").strip()
        if pgpass and not Path(pgpass).is_file():
            checks["credentials"] = _status(
                "pgpassfile_missing",
                False,
                "PGPASSFILE points to a file that does not exist.",
                "Verify PGPASSFILE path and permissions.",
            )
            exit_code = max(exit_code, 2)
        elif pgpass:
            checks["credentials"] = _status(
                "pgpassfile_present", True, "PGPASSFILE located."
            )
        else:
            checks["credentials"] = _status(
                "pgpassfile_unset",
                True,
                "PGPASSFILE is not set; libpq defaults or ambient auth will be used.",
            )

    checks["database_config"] = _status(
        "database_config_ok",
        True,
        f"Target configured: {host or 'local'}:{port} dbname={dbname}",
    )

    pgctl_status = _check_pg_control(pg_ctl, pgdata)
    if pgctl_status is not None:
        checks["pg_ctl"] = pgctl_status

    if host and not host.startswith("/"):
        listening, listen_err = _tcp_listening(
            host, port, timeout=min(float(connect_timeout), 2.5)
        )
        if not listening:
            checks["database"] = _status(
                "db_stopped",
                False,
                f"No service accepted TCP connections on {host}:{port} ({listen_err}).",
                "Start the configured PostgreSQL 16 service or verify the port (check Windows excluded TCP port ranges if bind fails).",
            )
            if check_ai:
                checks["ai"] = _check_ai(source)
            return {"ready": False, "exit_code": 3, "mode": mode, "checks": checks}

    try:
        with psycopg.connect(
            url, connect_timeout=max(1, min(connect_timeout, 5))
        ) as db:
            actual_db = db.execute("SELECT current_database()").fetchone()[0]
            if actual_db != dbname:
                checks["database"] = _status(
                    "wrong_database",
                    False,
                    f"Connected database '{actual_db}' does not match configured '{dbname}'.",
                    "Check connection parameters and server routing.",
                )
                if check_ai:
                    checks["ai"] = _check_ai(source)
                return {"ready": False, "exit_code": 2, "mode": mode, "checks": checks}

            ver_num = int(db.execute("SHOW server_version_num").fetchone()[0])
            major = ver_num // 10000
            if major != 16:
                checks["server_version"] = _status(
                    "server_version_mismatch",
                    True,
                    f"Connected PostgreSQL major version is {major}; PostgreSQL 16 is documented.",
                    "Confirm you are not accidentally targeting an unrelated PostgreSQL installation.",
                )
            else:
                checks["server_version"] = _status(
                    "server_version_ok",
                    True,
                    f"PostgreSQL {major} ({ver_num}).",
                )

            marker = db.execute("SELECT to_regclass('md_instance') AS t").fetchone()[0]
            if marker:
                row = db.execute("SELECT mode FROM md_instance").fetchone()
                actual_mode = row[0] if row else None
                if actual_mode != mode:
                    checks["database"] = _status(
                        "mode_mismatch",
                        False,
                        f"Database mode marker '{actual_mode}' does not match MECHDEX_MODE='{mode}'.",
                        "Do not mix protected and demo databases; point to the matching database.",
                    )
                    if check_ai:
                        checks["ai"] = _check_ai(source)
                    return {
                        "ready": False,
                        "exit_code": 2,
                        "mode": mode,
                        "checks": checks,
                    }
            elif mode == "demo":
                has_tables = db.execute(
                    "SELECT EXISTS (SELECT 1 FROM pg_tables WHERE schemaname=current_schema())"
                ).fetchone()[0]
                if has_tables:
                    checks["database"] = _status(
                        "demo_database_not_empty",
                        False,
                        "Demo mode requires an empty database ending in _demo.",
                        "Create a new empty database ending in _demo.",
                    )
                    return {
                        "ready": False,
                        "exit_code": 2,
                        "mode": mode,
                        "checks": checks,
                    }
                if not actual_db.endswith("_demo"):
                    checks["database"] = _status(
                        "demo_dbname_invalid",
                        False,
                        "Demo database name must end in '_demo'.",
                        "Choose a dedicated demo database ending in _demo.",
                    )
                    return {
                        "ready": False,
                        "exit_code": 2,
                        "mode": mode,
                        "checks": checks,
                    }

            checks["database"] = _status(
                "database_reachable", True, f"Connected to '{actual_db}'."
            )
            mig = _check_migrations(db)
            checks["schema"] = mig
            if not mig["ok"]:
                exit_code = max(exit_code, 4)
            checks["accounts"] = _check_accounts(db, mode)
    except (psycopg.Error, OSError, ValueError) as exc:
        code, msg, step = _classify_connect_error(exc)
        checks["database"] = _status(code, False, msg, step)
        if check_ai:
            checks["ai"] = _check_ai(source)
        return {"ready": False, "exit_code": 3, "mode": mode, "checks": checks}

    if check_ai:
        checks["ai"] = _check_ai(source)

    ready = exit_code == 0 and all(
        c["ok"]
        for key, c in checks.items()
        if key != "credentials" or c["code"] != "pgpassfile_missing"
    )
    if not ready and exit_code == 0:
        exit_code = 2
    return {"ready": ready, "exit_code": exit_code, "mode": mode, "checks": checks}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only MechDex startup diagnostics."
    )
    parser.add_argument(
        "--json", action="store_true", help="Emit sanitized JSON output."
    )
    parser.add_argument(
        "--pg-ctl", type=Path, default=None, help="Optional pg_ctl executable path."
    )
    parser.add_argument(
        "--pgdata", type=Path, default=None, help="Optional PostgreSQL data directory."
    )
    parser.add_argument(
        "--skip-ai", action="store_true", help="Skip AI runtime reachability check."
    )
    args = parser.parse_args(argv)
    report = run_diagnostics(
        pg_ctl=args.pg_ctl, pgdata=args.pgdata, check_ai=not args.skip_ai
    )
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"MechDex startup check ({report['mode']}): {'READY' if report['ready'] else 'ATTENTION REQUIRED'}"
        )
        for name, item in report["checks"].items():
            mark = "OK" if item["ok"] else "FAIL"
            print(f"  [{mark}] {name}: {item['code']} - {item['message']}")
            if item.get("next_step"):
                print(f"       next: {item['next_step']}")
    return report["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
