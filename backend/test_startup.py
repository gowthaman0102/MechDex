"""Unit and isolated PostgreSQL tests for read-only startup diagnostics."""

from __future__ import annotations

import json
import os
import secrets
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import psycopg
from psycopg.conninfo import conninfo_to_dict, make_conninfo

import startup_check
import store

URL = os.getenv("MECHDEX_TEST_URL")


def _unused_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class StartupDiagnosticsUnit(unittest.TestCase):
    def test_invalid_mode_and_conflicting_urls(self):
        rep = startup_check.run_diagnostics({"MECHDEX_MODE": "staging"}, check_ai=False)
        self.assertFalse(rep["ready"])
        self.assertEqual(rep["exit_code"], 2)
        self.assertEqual(rep["checks"]["mode"]["code"], "invalid_mode")

        rep = startup_check.run_diagnostics(
            {"MECHDEX_MODE": "demo", "DATABASE_URL": "dbname=prod"},
            check_ai=False,
        )
        self.assertFalse(rep["ready"])
        self.assertEqual(rep["exit_code"], 2)
        self.assertEqual(
            rep["checks"]["config_precedence"]["code"], "conflicting_database_urls"
        )

    def test_missing_or_malformed_connection_config(self):
        rep = startup_check.run_diagnostics(
            {"MECHDEX_MODE": "protected"}, check_ai=False
        )
        self.assertEqual(
            rep["checks"]["database_config"]["code"], "missing_database_url"
        )
        self.assertEqual(rep["exit_code"], 2)

        rep = startup_check.run_diagnostics(
            {"MECHDEX_MODE": "protected", "DATABASE_URL": "host=127.0.0.1 port=5432"},
            check_ai=False,
        )
        self.assertEqual(rep["checks"]["database_config"]["code"], "missing_dbname")

        rep = startup_check.run_diagnostics(
            {
                "MECHDEX_MODE": "protected",
                "DATABASE_URL": "host=127.0.0.1 port=99999 dbname=mdx_dev",
            },
            check_ai=False,
        )
        self.assertEqual(rep["checks"]["database_config"]["code"], "invalid_port")

        rep = startup_check.run_diagnostics(
            {"MECHDEX_MODE": "protected", "DATABASE_URL": "bad='unterminated"},
            check_ai=False,
        )
        self.assertEqual(
            rep["checks"]["database_config"]["code"], "invalid_connection_config"
        )

    def test_stopped_port_and_redacts_inline_password(self):
        port = _unused_port()
        secret_pw = "super_secret_" + secrets.token_hex(8)
        rep = startup_check.run_diagnostics(
            {
                "MECHDEX_MODE": "protected",
                "DATABASE_URL": f"host=127.0.0.1 port={port} dbname=mdx_dev user=mdx_dev password={secret_pw}",
            },
            connect_timeout=1,
            check_ai=False,
        )
        self.assertFalse(rep["ready"])
        self.assertEqual(rep["exit_code"], 3)
        self.assertEqual(rep["checks"]["database"]["code"], "db_stopped")
        self.assertEqual(
            rep["checks"]["credentials"]["code"], "inline_password_warning"
        )
        self.assertNotIn(secret_pw, json.dumps(rep))

    def test_missing_pgpassfile_and_pg_paths_with_spaces(self):
        with tempfile.TemporaryDirectory(prefix="mechdex diag ") as tmp:
            missing_pass = Path(tmp) / "missing.pgpass"
            missing_ctl = Path(tmp) / "pg_ctl.exe"
            missing_data = Path(tmp) / "data dir"
            rep = startup_check.run_diagnostics(
                {
                    "MECHDEX_MODE": "protected",
                    "DATABASE_URL": f"host=127.0.0.1 port={_unused_port()} dbname=mdx_dev user=mdx_dev",
                    "PGPASSFILE": str(missing_pass),
                },
                pg_ctl=missing_ctl,
                pgdata=missing_data,
                connect_timeout=1,
                check_ai=False,
            )
            self.assertEqual(rep["checks"]["credentials"]["code"], "pgpassfile_missing")
            self.assertEqual(rep["checks"]["pg_ctl"]["code"], "pg_ctl_missing")

    def test_unrelated_listener_on_port(self):
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]
        stop = threading.Event()

        def serve():
            srv.settimeout(0.2)
            while not stop.is_set():
                try:
                    conn, _ = srv.accept()
                except TimeoutError:
                    continue
                with conn:
                    conn.sendall(b"HTTP/1.1 200 OK\r\n\r\nnot-postgres")

        t = threading.Thread(target=serve, daemon=True)
        t.start()
        try:
            rep = startup_check.run_diagnostics(
                {
                    "MECHDEX_MODE": "protected",
                    "DATABASE_URL": f"host=127.0.0.1 port={port} dbname=mdx_dev user=mdx_dev",
                },
                connect_timeout=2,
                check_ai=False,
            )
        finally:
            stop.set()
            t.join(3)
            srv.close()
        self.assertFalse(rep["ready"])
        self.assertEqual(rep["exit_code"], 3)
        self.assertEqual(
            rep["checks"]["database"]["code"], "port_occupied_or_not_ready"
        )

    def test_ai_status_branches(self):
        port = _unused_port()
        rep = startup_check.run_diagnostics(
            {"MECHDEX_MODE": "protected"}, check_ai=True
        )
        self.assertEqual(rep["checks"]["ai"]["code"], "ai_disabled")

        rep = startup_check.run_diagnostics(
            {
                "MECHDEX_MODE": "protected",
                "MECHDEX_AI_ENABLED": "true",
                "MECHDEX_AI_ENDPOINT": "http://example.com:11434",
            },
            check_ai=True,
        )
        self.assertEqual(rep["checks"]["ai"]["code"], "ai_invalid_config")

        with patch(
            "ai_provider.OllamaProvider.health",
            return_value={"status": "unavailable", "reason_code": "model_missing"},
        ):
            rep = startup_check.run_diagnostics(
                {
                    "MECHDEX_MODE": "protected",
                    "MECHDEX_AI_ENABLED": "true",
                    "MECHDEX_AI_ENDPOINT": f"http://127.0.0.1:{port}",
                },
                check_ai=True,
            )
        self.assertEqual(rep["checks"]["ai"]["code"], "ai_model_missing")

        with patch(
            "ai_provider.OllamaProvider.health",
            return_value={"status": "ready", "reason_code": None},
        ):
            rep = startup_check.run_diagnostics(
                {
                    "MECHDEX_MODE": "protected",
                    "MECHDEX_AI_ENABLED": "true",
                },
                check_ai=True,
            )
        self.assertEqual(rep["checks"]["ai"]["code"], "ai_ready")


@unittest.skipUnless(URL, "Set MECHDEX_TEST_URL for isolated PostgreSQL startup checks")
class StartupDiagnosticsLivePG(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with store.connect(URL) as db:
            if not db.info.dbname.endswith("_test"):
                raise RuntimeError("Use an isolated _test database")
        store.migrate(URL, "protected")
        cls.info = conninfo_to_dict(URL)

    def _admin_url(self) -> str:
        return make_conninfo(**{**self.info, "dbname": "postgres"})

    def test_ready_repeat_missing_db_auth_fail_and_mode_mismatch(self):
        # Healthy repeat checks leave database untouched and return exit 0.
        for _ in range(2):
            rep = startup_check.run_diagnostics(
                {"MECHDEX_MODE": "protected", "DATABASE_URL": URL},
                check_ai=False,
            )
            self.assertTrue(rep["ready"], rep)
            self.assertEqual(rep["exit_code"], 0)
            self.assertEqual(rep["checks"]["schema"]["code"], "schema_ready")
            self.assertIn(
                rep["checks"]["accounts"]["code"],
                ("accounts_configured", "account_setup_required"),
            )

        # Mode mismatch detected cleanly.
        rep = startup_check.run_diagnostics(
            {"MECHDEX_MODE": "demo", "MECHDEX_DEMO_URL": URL},
            check_ai=False,
        )
        self.assertFalse(rep["ready"])
        self.assertEqual(rep["exit_code"], 2)
        self.assertEqual(rep["checks"]["database"]["code"], "mode_mismatch")

        # Missing database detected cleanly.
        missing_db = "missing_" + uuid4().hex[:10]
        missing_url = make_conninfo(**{**self.info, "dbname": missing_db})
        rep = startup_check.run_diagnostics(
            {"MECHDEX_MODE": "protected", "DATABASE_URL": missing_url},
            check_ai=False,
        )
        self.assertFalse(rep["ready"])
        self.assertEqual(rep["exit_code"], 3)
        self.assertEqual(rep["checks"]["database"]["code"], "database_missing")

        # Auth failure detected cleanly without leaking secret password.
        bad_pw = "wrong_" + secrets.token_hex(6)
        bad_url = make_conninfo(**{**self.info, "password": bad_pw})
        rep = startup_check.run_diagnostics(
            {"MECHDEX_MODE": "protected", "DATABASE_URL": bad_url},
            check_ai=False,
        )
        self.assertFalse(rep["ready"])
        self.assertEqual(rep["exit_code"], 3)
        self.assertIn(
            rep["checks"]["database"]["code"],
            ("auth_failed", "auth_policy_denied"),
        )
        self.assertNotIn(bad_pw, json.dumps(rep))

    def test_uninitialized_pending_mismatch_and_zero_user_account_states(self):
        temp_db = "diag_" + uuid4().hex[:10] + "_test"
        temp_url = make_conninfo(**{**self.info, "dbname": temp_db})
        with psycopg.connect(self._admin_url(), autocommit=True) as admin:
            admin.execute(f'CREATE DATABASE "{temp_db}"')
        try:
            # Uninitialized empty database
            rep = startup_check.run_diagnostics(
                {"MECHDEX_MODE": "protected", "DATABASE_URL": temp_url},
                check_ai=False,
            )
            self.assertTrue(rep["ready"])
            self.assertEqual(rep["checks"]["schema"]["code"], "schema_uninitialized")
            self.assertEqual(
                rep["checks"]["accounts"]["code"], "account_status_unknown"
            )

            # Migrated empty database -> zero accounts
            store.migrate(temp_url, "protected")
            rep = startup_check.run_diagnostics(
                {"MECHDEX_MODE": "protected", "DATABASE_URL": temp_url},
                check_ai=False,
            )
            self.assertTrue(rep["ready"])
            self.assertEqual(rep["checks"]["schema"]["code"], "schema_ready")
            self.assertEqual(
                rep["checks"]["accounts"]["code"], "account_setup_required"
            )

            # Unknown newer migration detected
            with psycopg.connect(temp_url, autocommit=True) as db:
                db.execute("INSERT INTO md_migrations VALUES ('999_future.sql', 'abc')")
            rep = startup_check.run_diagnostics(
                {"MECHDEX_MODE": "protected", "DATABASE_URL": temp_url},
                check_ai=False,
            )
            self.assertFalse(rep["ready"])
            self.assertEqual(rep["checks"]["schema"]["code"], "schema_unsupported")

            # Applied checksum mismatch detected
            with psycopg.connect(temp_url, autocommit=True) as db:
                db.execute("DELETE FROM md_migrations WHERE name='999_future.sql'")
                db.execute(
                    "UPDATE md_migrations SET digest='deadbeef' WHERE name='001_workspace.sql'"
                )
            rep = startup_check.run_diagnostics(
                {"MECHDEX_MODE": "protected", "DATABASE_URL": temp_url},
                check_ai=False,
            )
            self.assertFalse(rep["ready"])
            self.assertEqual(rep["checks"]["schema"]["code"], "schema_mismatch")

            # Pending migration detected
            with psycopg.connect(temp_url, autocommit=True) as db:
                db.execute(
                    "DELETE FROM md_migrations WHERE name='009_designation_guard.sql'"
                )
            # Restore 001 digest before checking pending
            sql001 = (
                Path(__file__).resolve().with_name("migrations") / "001_workspace.sql"
            ).read_text(encoding="utf8")
            import hashlib

            dig001 = hashlib.sha256(sql001.encode()).hexdigest()
            with psycopg.connect(temp_url, autocommit=True) as db:
                db.execute(
                    "UPDATE md_migrations SET digest=%s WHERE name='001_workspace.sql'",
                    (dig001,),
                )
            rep = startup_check.run_diagnostics(
                {"MECHDEX_MODE": "protected", "DATABASE_URL": temp_url},
                check_ai=False,
            )
            self.assertTrue(rep["ready"])
            self.assertEqual(
                rep["checks"]["schema"]["code"], "schema_pending_migrations"
            )
        finally:
            with psycopg.connect(self._admin_url(), autocommit=True) as admin:
                admin.execute(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s AND pid <> pg_backend_pid()",
                    (temp_db,),
                )
                admin.execute(f'DROP DATABASE IF EXISTS "{temp_db}"')
