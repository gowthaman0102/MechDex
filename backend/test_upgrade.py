"""Rehearse a populated B00 upgrade in a fresh schema of an isolated DB."""

import hashlib
import os
import secrets
import unittest
from pathlib import Path
from uuid import uuid4

from psycopg import sql
from psycopg.conninfo import make_conninfo

import access
import cad
import store
from app import create_app
from test_protected import client, login

URL = os.getenv("MECHDEX_UPGRADE_URL")


@unittest.skipUnless(URL, "Set MECHDEX_UPGRADE_URL to an isolated _upgrade database")
class Upgrade(unittest.TestCase):
    def test_clean_populated_repeat_and_operator(self):
        schema = "run_" + uuid4().hex
        with store.connect(URL) as db:
            if not db.info.dbname.endswith("_upgrade"):
                self.fail("Use a dedicated _upgrade database")
            db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        url = make_conninfo(URL, options="-c search_path=" + schema)
        script = Path("migrations/001_workspace.sql")
        raw = Path("samples/gap_65.step").read_bytes()
        data = cad.calculate(raw, 100)
        legacy = uuid4()
        with store.connect(url) as db:
            db.execute(
                "CREATE TABLE md_migrations(name text primary key,digest text NOT NULL)"
            )
            db.execute(script.read_text())
            db.execute(
                "INSERT INTO md_migrations VALUES(%s,%s)",
                (script.name, hashlib.sha256(script.read_text().encode()).hexdigest()),
            )
            db.execute(
                "INSERT INTO reviews(id,digest,data) VALUES(%s,%s,'{}')",
                (legacy, data["digest"]),
            )
            rev = store.save(db, "historic", "Cover", None, "gap_65.step", raw, data)
        with self.assertRaises(RuntimeError):
            store.migrate(url, "demo")
        credentials = {
            "username": "fixture_" + uuid4().hex,
            "password": secrets.token_urlsafe(24),
        }
        with client(create_app(url=url)) as c:
            with store.connect(url) as db:
                uid = access.provision(db, access.Credentials(**credentials))
            login(c, credentials)
            self.assertEqual(c.get("/api/projects").json(), [])
            self.assertEqual(c.get("/api/revisions").json()["items"], [])
            path = "/api/revisions/" + str(rev["id"])
            self.assertEqual(c.get(path).status_code, 404)
            same_name = c.post(
                "/api/projects", json={"name": "historic", "minimum": 100}
            )
            self.assertEqual(same_name.status_code, 201)
            self.assertNotEqual(same_name.json()["id"], str(rev["project_id"]))
            self.assertEqual(c.get("/api/revisions").json()["items"], [])
            self.assertEqual(c.get(path + "/source").status_code, 404)
            with store.connect(url) as db:
                access.assign_owner(db, rev["project_id"], uid)
            with self.assertRaises(ValueError), store.connect(url) as db:
                access.assign_owner(db, rev["project_id"], uid)
            self.assertEqual(c.get(path + "/source").content, raw)
            self.assertEqual(c.get("/history/" + str(legacy)).status_code, 404)
        with client(create_app(url=url)) as c:
            login(c, credentials)
            self.assertEqual(c.get(path).json()["pairs"][0]["deficit"], 35)
            with store.connect(url) as db:
                self.assertEqual(
                    db.execute("SELECT count(*) AS n FROM md_migrations").fetchone()[
                        "n"
                    ],
                    len(list(Path("migrations").glob("*.sql"))),
                )
                self.assertEqual(
                    db.execute("SELECT id FROM reviews").fetchone()["id"], legacy
                )
                self.assertEqual(
                    db.execute("SELECT count(*) AS n FROM revisions").fetchone()["n"], 1
                )
